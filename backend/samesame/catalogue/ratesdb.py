"""The daily source: every supplier's rates, from every uploaded sheet, in two SQLite tables.

  data/imports/rates.db
    hotel_rates         one row per hotel rate          (who, which day, which hotel, which room, how much)
    sightseeing_rates   one row per tour option

Rows hold the supplier's own words. Matching to the catalogue happens later and never changes them, so duplicates can
always be traced back to the sheet they came from.

SQLite has no partitions; every row carries snapshot_date (the day it was uploaded) and the indexes start with
city + supplier + date, which does the same job. Nothing is overwritten: a corrected sheet adds rows, and current() picks
the newest quote of each rate. Uploading the same file again on a later day records that day too ("still the same rates").

  python -m samesame.catalogue.ratesdb        fill the tables from sheets imported before they existed (safe to repeat)
"""
import sqlite3
from contextlib import contextmanager
from datetime import date

from samesame import city, config, store
from samesame.catalogue import imports as I

NEAR_CITY_KM = 100            # coordinates further than this from every city we cover are not in any of them
UNKNOWN = "Unknown"

COMMON = [("id", "INTEGER PRIMARY KEY"), ("snapshot_date", "TEXT NOT NULL"), ("loaded_at", "TEXT NOT NULL"),
          ("supplier", "TEXT NOT NULL"), ("import_id", "TEXT NOT NULL"), ("source_row", "TEXT"), ("city", "TEXT NOT NULL")]
HOTEL = [("hotel_name", "TEXT NOT NULL"), ("address", "TEXT"), ("latitude", "REAL"), ("longitude", "REAL"), ("phone", "TEXT"),
         ("stars", "REAL"), ("room_name", "TEXT NOT NULL"), ("room_code", "TEXT"), ("rate_plan", "TEXT"), ("board", "TEXT"),
         ("occupancy", "TEXT"), ("days", "TEXT"), ("valid_from", "TEXT"), ("valid_to", "TEXT"), ("net_rate", "REAL NOT NULL"),
         ("currency", "TEXT"), ("cancellation", "TEXT")]
TOUR = [("product_code", "TEXT"), ("tour_name", "TEXT NOT NULL"), ("inclusions", "TEXT"), ("pickup", "TEXT"), ("start_time", "TEXT"),
        ("duration", "TEXT"), ("meals", "TEXT"), ("valid_from", "TEXT"), ("valid_to", "TEXT"), ("adult_net", "REAL NOT NULL"),
        ("child_net", "REAL"), ("currency", "TEXT"), ("cancellation", "TEXT")]
TABLES = {"hotels": ("hotel_rates", COMMON + HOTEL), "tours": ("sightseeing_rates", COMMON + TOUR)}
# what makes two rows quotes of the same rate: everything the supplier wrote except the money
SAME_RATE = {"hotels": ["hotel_name", "room_name", "room_code", "rate_plan", "board", "occupancy", "days", "valid_from", "valid_to",
                        "cancellation"],
             "tours": ["product_code", "tour_name", "pickup", "start_time", "duration", "meals", "valid_from", "valid_to", "cancellation"]}

# the common sheet format, offered as an empty CSV on the import pages. The importer reads these headers exactly.
TEMPLATES = {
    "hotels": ["hotel_name", "city", "address", "latitude", "longitude", "phone", "stars", "room_name", "board", "adults", "valid_from",
               "valid_to", "net_rate", "currency", "cancellation"],
    "tours": ["product_code", "tour_name", "city", "inclusions", "pickup", "start_time", "duration", "meals", "valid_from", "valid_to",
              "adult_net", "child_net", "currency", "cancellation"]}


def path():
    return config.IMPORTS / "rates.db"


def schema() -> str:
    out = []
    for kind, (table, cols) in TABLES.items():
        name = "hotel_name" if kind == "hotels" else "tour_name"
        out.append(f"CREATE TABLE IF NOT EXISTS {table} (\n  " + ",\n  ".join(f"{c} {t}" for c, t in cols) + "\n);")
        out.append(f"CREATE INDEX IF NOT EXISTS ix_{table}_day ON {table} (city, supplier, snapshot_date, {name});")
        out.append(f"CREATE INDEX IF NOT EXISTS ix_{table}_import ON {table} (import_id, snapshot_date);")
    return "\n".join(out)


@contextmanager
def connect():
    """One transaction: all of a sheet is saved, or none of it."""
    config.IMPORTS.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path(), timeout=30)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(schema())
        with con:
            yield con
    finally:
        con.close()


# ------------------------------------------------------------------ sheet -> rows
def _city(lat, lng, *texts) -> str:
    """The city a row is in, from what the sheet says. A city we don't cover keeps the sheet's own word for it."""
    if lat is not None and lng is not None:
        from samesame.ranking.score import haversine_m
        c = city.profile(city.of_point(lat, lng))
        if haversine_m(lat, lng, *c.CORE) <= NEAR_CITY_KM * 1000:
            return c.NAME
    stated = str(texts[0] or "").strip() if texts else ""
    if stated:
        cid = city.find(stated)
        return city.profile(cid).NAME if cid else stated.title()
    cid = city.find(" ".join(str(t or "") for t in texts))
    return city.profile(cid).NAME if cid else UNKNOWN


def _hotel_rows(res: dict) -> list[dict]:
    out = []
    for h in res["hotels"]:
        where = _city(h.get("lat"), h.get("lng"), h.get("city_text"), h.get("address"), h["name"])
        for r in h["rates"]:
            if r.get("price") is None:
                continue
            plan = r.get("plan")
            out.append({"source_row": str(r.get("row")), "city": where, "hotel_name": h["name"], "address": h.get("address"),
                        "latitude": h.get("lat"), "longitude": h.get("lng"), "phone": h.get("phone"), "stars": h.get("star"),
                        "room_name": r["room"], "room_code": r.get("code"),
                        "rate_plan": None if plan in (r.get("meal"), "Rate") else plan,      # the importer's stand-in, not the sheet's words
                        "board": r.get("meal"), "occupancy": r.get("occupancy"), "days": r.get("days"), "valid_from": r.get("season_from"),
                        "valid_to": r.get("season_to"), "net_rate": r["price"], "currency": r.get("currency") or res.get("currency"),
                        "cancellation": r.get("cancel")})
    return out


def _tour_rows(res: dict) -> list[dict]:
    st = store.get()
    out = []
    for t in res["tours"]:
        if t.get("price") is None:
            continue
        w = t["as_written"]
        a = st.attractions.get(t.get("attraction_id") or "")
        where = _city(w["lat"], w["lng"], w["city"], t["title"], t.get("description"), res.get("file"))
        if where == UNKNOWN and a:
            where = _city(a["lat"], a["lng"])
        out.append({"source_row": str(t["row"]), "city": where, "product_code": t.get("code"), "tour_name": t["title"],
                    "inclusions": t.get("description"), "pickup": w["pickup"], "start_time": w["slot"], "duration": w["duration"],
                    "meals": w["meals"], "valid_from": w["valid_from"], "valid_to": w["valid_to"], "adult_net": t["price"],
                    "child_net": t.get("child_price"), "currency": t.get("currency"), "cancellation": w["cancel"]})
    return out


# ------------------------------------------------------------------ writing
def save(meta: dict, res: dict, day: str | None = None) -> int:
    """Record one sheet's rates for a day (today unless given). Saving the same import for the same day again replaces it."""
    kind = meta.get("kind", "hotels")
    table, _ = TABLES[kind]
    if kind == "tours" and any("as_written" not in t for t in res["tours"]):      # read before the tables existed
        from samesame.ingest import tours as T
        res = T.ingest(*I.source(meta["id"]))
    day = day or date.today().isoformat()
    rows = (_hotel_rows if kind == "hotels" else _tour_rows)({**res, "file": meta["file"]})
    fixed = {"snapshot_date": day, "loaded_at": I._now(), "supplier": meta["supplier"], "import_id": meta["id"]}
    cols = [c for c, _ in TABLES[kind][1] if c != "id"]
    with connect() as con:
        con.execute(f"DELETE FROM {table} WHERE import_id = ? AND snapshot_date = ?", (meta["id"], day))
        con.executemany(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})", [{**fixed, **r} for r in rows])
    return len(rows)


def days_of(import_id: str, kind: str) -> list[str]:
    with connect() as con:
        return [r[0] for r in con.execute(f"SELECT DISTINCT snapshot_date FROM {TABLES[kind][0]} WHERE import_id = ? ORDER BY 1", (import_id,))]


def reread(meta: dict, res: dict):
    """The stored file was read again (a person corrected a column): correct every day it was recorded for."""
    for day in days_of(meta["id"], meta.get("kind", "hotels")) or [meta["uploaded_at"][:10]]:
        save(meta, res, day)


# ------------------------------------------------------------------ reading
def _removed(kind: str) -> list[str]:
    return [m["id"] for m in I.list_meta(kind) if m["status"] == "removed"]


def _where(kind: str, city_name: str | None, supplier: str | None) -> tuple[str, list]:
    gone = _removed(kind)
    sql, args = [f"import_id NOT IN ({','.join('?' * len(gone))})"], list(gone)
    if city_name:
        sql.append("city = ? COLLATE NOCASE")
        args.append(city_name)
    if supplier:
        sql.append("supplier = ? COLLATE NOCASE")
        args.append(supplier)
    return " AND ".join(sql), args


def current(kind: str, city_name: str | None = None, supplier: str | None = None, as_of: str | None = None) -> list[dict]:
    """What every supplier offers on a day: the newest quote of each rate up to then, leaving out rates whose dates have
    passed and sheets a person removed. A supplier that sent nothing that day still counts, with its last sheet."""
    table, _ = TABLES[kind]
    day = as_of or date.today().isoformat()
    where, args = _where(kind, city_name, supplier)
    same = ", ".join(["lower(supplier)", "city", *SAME_RATE[kind]])
    with connect() as con:
        rows = con.execute(
            f"""SELECT * FROM (SELECT *, RANK() OVER (PARTITION BY {same} ORDER BY snapshot_date DESC, loaded_at DESC) AS newest
                               FROM {table} WHERE {where} AND snapshot_date <= ?)
                WHERE newest = 1 AND (valid_to IS NULL OR valid_to >= ?) ORDER BY id""", [*args, day, day]).fetchall()
    return [{k: r[k] for k in r.keys() if k != "newest"} for r in rows]


def on_day(kind: str, day: str, city_name: str | None = None, supplier: str | None = None) -> list[dict]:
    """Exactly what was uploaded on one day."""
    where, args = _where(kind, city_name, supplier)
    with connect() as con:
        return [dict(r) for r in con.execute(f"SELECT * FROM {TABLES[kind][0]} WHERE {where} AND snapshot_date = ? ORDER BY id", [*args, day])]


def summary() -> dict:
    out = {}
    with connect() as con:
        for kind, (table, _) in TABLES.items():
            where, args = _where(kind, None, None)
            r = con.execute(f"""SELECT COUNT(*) AS n, COUNT(DISTINCT lower(supplier)) AS suppliers, COUNT(DISTINCT snapshot_date) AS days,
                                MAX(snapshot_date) AS latest FROM {table} WHERE {where}""", args).fetchone()
            out[kind] = {"rows": r["n"], "suppliers": r["suppliers"], "days": r["days"], "latest": r["latest"]}
    return out


def backfill() -> dict[str, int]:
    """Sheets imported before the tables existed, filed under the day they were uploaded."""
    out = {}
    for kind in TABLES:
        for m in I.list_meta(kind):
            if days_of(m["id"], kind):
                continue
            out[m["id"]] = save(m, I.result(m["id"]), m["uploaded_at"][:10])
    return out


if __name__ == "__main__":
    for import_id, n in backfill().items():
        print(f"{import_id}: {n} rows")
    print(summary())
