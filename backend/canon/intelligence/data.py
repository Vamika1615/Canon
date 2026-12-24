"""Read-only analytical copy of Canon's data, for Text-to-SQL and the assistant's tools.

Built once per process (and again when an import changes the rates database) into an in-memory DuckDB:

  hotel_offers          every supplier offer for a catalogue room (prices in INR per night)
  tour_offers           every supplier listing of a sightseeing product (INR per person)
  bookings              the 180-day booking log (synthetic), with each attempt's city and product
  supplier_reliability  the Promise model: how often each supplier honours a booking, by product and lead time
  price_vs_market       each supplier offer against the median of other suppliers for the identical product
  hotel_rates           imported supplier sheets, one row per rate, as the supplier wrote it (SQLite daily source)
  sightseeing_rates     imported sightseeing sheets, the same
  imports               the uploaded sheets themselves

After the tables are filled the connection drops external access and locks its configuration, so a query can read these
tables and nothing else: no files, no network, no writes that survive (and run_sql only accepts one SELECT).
"""
import re
import sqlite3
import threading

import duckdb
import polars as pl

from canon import config, negotiation, service, store
from canon.catalogue import imports as cat_imports
from canon.catalogue import ratesdb
from canon.data.booking_log import ANCHOR

ROW_LIMIT = 200
_lock = threading.Lock()
_db: dict = {"con": None, "stamp": None}

SCHEMA = {
    "hotel_offers": "offer_id, city ('dubai'|'paris'), hotel_id, hotel, star, room_id, room, board ('BB' breakfast | 'RO' room only), "
                    "supplier, nightly_inr, free_cancel_days (NULL = non-refundable; N = free cancellation until N days before), "
                    "pay_due_days (NULL = pay at booking), availability, max_occupancy",
    "tour_offers": "listing_id, city, attraction_id, attraction, variant_id (identical product group), product, supplier, price_pp_inr, "
                   "cancellation, pickup, meals, duration, rating, reviews",
    "bookings": "attempt_id, ts (DATE), city, product_type ('hotel'|'activity'|'ticket'|'transfer'), supplier, product_key "
                "(room_id|board for hotels, variant_id for tours), product_name, outcome ('confirmed'|'price_changed'|'sold_out'|'error'), "
                "quoted_inr, final_inr (NULL when not booked), lead_days, source_market, agent_id",
    "supplier_reliability": "supplier, product_type, lead_bucket, attempts, honour_rate, p_price_change, p_sold_out, p_error, avg_increase_pct",
    "price_vs_market": "city, supplier, ref (offer or listing id), kind ('hotel'|'sightseeing'), product, option, price_inr, "
                       "market_median_inr, cheapest_peer_inr, peers, premium (0.08 = 8% above market), overpriced (premium >= 5%), "
                       "target_inr, bookings_90d, spend_90d_inr, at_stake_inr",
    "hotel_rates": "imported hotel sheets: id, snapshot_date, supplier, import_id, city, hotel_name, room_name, board, valid_from, valid_to, "
                   "net_rate, currency, cancellation (supplier's own words)",
    "sightseeing_rates": "imported sightseeing sheets: id, snapshot_date, supplier, import_id, city, product_code, tour_name, pickup, "
                         "duration, meals, adult_net, child_net, currency, cancellation",
    "imports": "import_id, supplier, kind ('hotels'|'tours'), file, status ('draft'|'applied'|'removed'), uploaded_at",
}


def _hotel_offers() -> pl.DataFrame:
    s = store.get()
    rows = []
    for hid, offs in s.offers_of.items():
        g = service.golden(hid)
        cid = service.city_of(hid)
        rooms = {r["room_id"]: r for r in s.rooms_of.get(hid, [])}
        for o in offs:
            room = rooms.get(o["room_id"], {})
            rows.append({"offer_id": o["offer_id"], "city": cid, "hotel_id": hid, "hotel": g["name"], "star": g["star"],
                         "room_id": o["room_id"], "room": room.get("name"), "max_occupancy": room.get("max_occupancy"),
                         "board": o["board"], "supplier": service.SUPPLIERS[o["supplier_id"]],
                         "nightly_inr": o["nightly"], "free_cancel_days": o["refundable_days"], "pay_due_days": o["pay_due_days"],
                         "availability": o["availability"]})
    return pl.DataFrame(rows, infer_schema_length=None)


def _tour_offers() -> pl.DataFrame:
    s = store.get()
    rows = []
    for aid, variants in s.variants_of.items():
        a = s.attractions.get(aid) or {}
        for v in variants:
            for li in s.act_listings_of.get(v["variant_id"], []):
                d = v["dna"]
                rows.append({"listing_id": li["listing_id"], "city": a.get("city"), "attraction_id": aid, "attraction": a.get("name"),
                             "variant_id": v["variant_id"], "product": v["name"], "supplier": service.SUPPLIERS[li["supplier_id"]],
                             "price_pp_inr": li["price_pp"], "cancellation": d.get("cancel"), "pickup": d.get("pickup"), "meals": d.get("meals"),
                             "duration": d.get("duration"), "rating": li.get("rating"), "reviews": li.get("reviews")})
    return pl.DataFrame(rows, infer_schema_length=None)


def _bookings() -> pl.DataFrame:
    s = store.get()
    names, cities = {}, {}
    for hid in s.offers_of:
        names[hid], cities[hid] = service.golden(hid)["name"], service.city_of(hid)
    out = []
    for r in s.log.iter_rows(named=True):
        lid, oid = r["listing_id"], r["offer_id"]
        cid, key, name = None, None, None
        if r["product_type"] == "hotel" and oid in s.offer:
            o = s.offer[oid]
            hid = o["hotel_id"]
            cid, key, name = cities.get(hid), f"{o['room_id']}|{o['board']}", names.get(hid)
        elif lid in s.variant_of:
            v = s.variant_of[lid]
            aid = next((a for a, vs in s.variants_of.items() if any(x["variant_id"] == v for x in vs)), None)
            a = s.attractions.get(aid) or {}
            cid, key, name = a.get("city"), v, a.get("name")
        out.append({"attempt_id": r["attempt_id"], "ts": r["ts"], "city": cid, "product_type": r["product_type"],
                    "supplier": service.SUPPLIERS.get(r["supplier_id"], r["supplier_id"]), "product_key": key, "product_name": name,
                    "outcome": r["outcome"], "quoted_inr": r["quoted"], "final_inr": r["final_price"], "lead_days": r["lead_days"],
                    "source_market": r["source_market"], "agent_id": r["agent_id"]})
    return pl.DataFrame(out, infer_schema_length=None)


def _reliability() -> pl.DataFrame:
    from canon.pricing import promise as promise_model
    rows = []
    for (sup, product, bucket), r in store.get().promise.items():
        m = promise_model.summarise(r)
        rows.append({"supplier": service.SUPPLIERS[sup], "product_type": product, "lead_bucket": bucket, "attempts": r["n"],
                     "honour_rate": round(m["honour_rate"], 4), "p_price_change": round(m["p_price_change"], 4),
                     "p_sold_out": round(m["p_sold_out"], 4), "p_error": round(m["p_error"], 4), "avg_increase_pct": r["exp_increase_pct"]})
    return pl.DataFrame(rows)


def _price_vs_market() -> pl.DataFrame:
    rows = []
    for cid in ("dubai", "paris"):
        for sup, ls in negotiation.lines(cid).items():
            for x in ls:
                rows.append({"city": cid, "supplier": service.SUPPLIERS[sup], "ref": x["ref"], "kind": x["kind"], "product": x["title"],
                             "option": x["detail"], "price_inr": x["price"], "market_median_inr": x["market"], "cheapest_peer_inr": x["cheapest"],
                             "peers": x["peers"], "premium": x["premium"], "overpriced": x["overpriced"], "target_inr": x["target"],
                             "bookings_90d": x["bookings"], "spend_90d_inr": x["spend"], "at_stake_inr": x["at_stake"]})
    return pl.DataFrame(rows, infer_schema_length=None)


_SQLTYPE = {"INTEGER": "BIGINT", "TEXT": "VARCHAR", "REAL": "DOUBLE"}
IMPORT_COLS = "import_id VARCHAR, supplier VARCHAR, kind VARCHAR, file VARCHAR, status VARCHAR, uploaded_at VARCHAR"


def _sheet_tables(con: duckdb.DuckDBPyConnection) -> None:
    """Copy the imported-sheet tables (read-only open of the SQLite file) and the import list into the analytical database."""
    for _kind, (t, cols) in ratesdb.TABLES.items():
        con.execute(f"CREATE TABLE {t} (" + ", ".join(f"{c} {_SQLTYPE[ty.split()[0]]}" for c, ty in cols) + ")")
    p = ratesdb.path()
    if p.exists():
        src = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        try:
            for _kind, (t, cols) in ratesdb.TABLES.items():
                names = [c for c, _ in cols]
                rows = src.execute(f"SELECT {', '.join(names)} FROM {t}").fetchall()
                if rows:
                    con.executemany(f"INSERT INTO {t} VALUES ({', '.join('?' * len(names))})", rows)
        except sqlite3.Error:
            pass
        finally:
            src.close()
    con.execute(f"CREATE TABLE imports ({IMPORT_COLS})")
    imps = [(m["id"], m.get("supplier"), m.get("kind") or k, m.get("file"), m.get("status"), m.get("uploaded_at"))
            for k in ("hotels", "tours") for m in cat_imports.list_meta(k)]
    if imps:
        con.executemany("INSERT INTO imports VALUES (?, ?, ?, ?, ?, ?)", imps)


def _stamp():
    p = ratesdb.path()
    return (p.stat().st_mtime if p.exists() else None, str(config.IMPORTS))


_BUILDERS = {"hotel_offers": _hotel_offers, "tour_offers": _tour_offers, "bookings": _bookings,
             "supplier_reliability": _reliability, "price_vs_market": _price_vs_market}


def build_snapshot():
    """Bake only the fixed catalogue into the image. Uploaded rates stay dynamic."""
    for name, build in _BUILDERS.items():
        build().write_parquet(config.BUILD / f"analytics_{name}.parquet")


def connection() -> duckdb.DuckDBPyConnection:
    """The locked, read-only analytical database (rebuilt when the imported-rates database changes)."""
    with _lock:
        if _db["con"] is not None and _db["stamp"] == _stamp():
            return _db["con"]
        con = duckdb.connect(":memory:")
        if config.LOW_MEMORY:
            con.execute("SET threads=1")
            con.execute("SET memory_limit='64MB'")
            con.execute("SET preserve_insertion_order=false")
        elif _db.get("store") is not store.get():
            _db["frames"] = {name: build() for name, build in _BUILDERS.items()}
            _db["store"] = store.get()
        for name, build in _BUILDERS.items():
            snapshot = config.BUILD / f"analytics_{name}.parquet"
            if config.LOW_MEMORY and snapshot.is_file():
                con.execute(f"CREATE TABLE {name} AS SELECT * FROM read_parquet(?)", [str(snapshot)])
                continue
            df = build() if config.LOW_MEMORY else _db["frames"][name]
            if df.width == 0:
                con.execute(f"CREATE TABLE {name} (empty INTEGER)")
                continue
            con.register("_tmp", df.to_arrow())
            con.execute(f"CREATE TABLE {name} AS SELECT * FROM _tmp")
            con.unregister("_tmp")
        _sheet_tables(con)
        con.execute("SET enable_external_access = false")
        con.execute("SET lock_configuration = true")
        _db.update(con=con, stamp=_stamp())
        return con


def schema_text() -> str:
    con = connection()
    lines = [f"Data as of {ANCHOR.isoformat()} (booking log) - all supplier data is SYNTHETIC. Money in INR unless a column says currency."]
    for t, desc in SCHEMA.items():
        n = con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
        lines.append(f"- {t} ({n} rows): {desc}")
    return "\n".join(lines)


_FORBIDDEN = re.compile(r"\b(attach|detach|copy|install|load|pragma|export|import|create|insert|update|delete|drop|alter|call|set|reset|"
                        r"checkpoint|vacuum|use|read_\w+|glob|http\w*|parquet_\w+|sniff_csv|getenv)\b", re.I)


class SqlError(ValueError):
    pass


def run_sql(sql: str, limit: int = ROW_LIMIT) -> dict:
    """Run one read-only SELECT. Returns {columns, rows, truncated, sql}."""
    q = sql.strip().rstrip(";").strip()
    if not re.match(r"^(select|with)\b", q, re.I):
        raise SqlError("Only a single SELECT (or WITH ... SELECT) query is allowed.")
    if ";" in q:
        raise SqlError("Only one statement is allowed.")
    bad = _FORBIDDEN.search(re.sub(r"'[^']*'", "''", q))
    if bad:
        raise SqlError(f"'{bad.group(0)}' is not allowed in a read-only query.")
    con = connection().cursor()
    try:
        cur = con.execute(f"SELECT * FROM ({q}) AS q LIMIT {int(limit) + 1}")
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
    except duckdb.Error as e:
        raise SqlError(str(e).split("\n")[0]) from None
    finally:
        con.close()
    return {"columns": cols, "rows": [[_plain(v) for v in r] for r in rows[:limit]], "truncated": len(rows) > limit, "sql": q}


def _plain(v):
    if isinstance(v, float):
        return round(v, 4)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def query(sql: str, *params) -> list[dict]:
    """Internal helper for the tools: parameterised read on the same database."""
    cur = connection().cursor()
    try:
        cur.execute(sql, list(params))
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        cur.close()


if __name__ == "__main__":
    build_snapshot()
