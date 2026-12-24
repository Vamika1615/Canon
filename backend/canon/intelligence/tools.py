"""The assistant's tools. Every number an answer shows comes out of one of these, computed from Canon's own data.

Each tool returns a Result:
  facts   compact JSON the language model reads (when one is configured)
  text    a plain-English answer written from the same numbers (used when no model is configured)
  blocks  what the chat shows: tables, charts, downloadable files, an email draft, the SQL that ran
  sources where the numbers came from
  context the supplier / city the answer was about, so follow-ups ("draft an email to them") resolve

Equivalence is Canon's: two offers are the same product only when the matcher put them in the same canonical room and
board (or the same sightseeing Variant DNA group), and a price is compared only with offers at least as flexible to cancel.
"""
import json
import re
import statistics
import uuid
from dataclasses import dataclass, field

from canon import city, config, negotiation, service
from canon.data.booking_log import ANCHOR
from canon.intelligence import data
from canon.pricing.true_price import inr

CITIES = {c: city.profile(c).NAME for c in city.CITY_IDS}
SRC_EQUIV = {"label": "Canon mappings", "detail": "identical product = same canonical room + board, or same sightseeing Variant DNA; "
                                                 "compared only with offers at least as flexible to cancel"}
SRC_OFFERS = {"label": "Supplier offers", "detail": "every supplier's current rate for each catalogue room and tour (synthetic)"}
SRC_LOG = {"label": "Booking log", "detail": f"180 days of TBO booking attempts to {ANCHOR.isoformat()} (synthetic)"}
SRC_PROMISE = {"label": "Supplier reliability", "detail": "the Promise model: share of bookings each supplier honours at the quoted price"}
SRC_SHEETS = {"label": "Imported rate sheets", "detail": "data/imports/rates.db - hotel_rates and sightseeing_rates, one row per rate per upload day"}


@dataclass
class Result:
    facts: dict
    text: str
    blocks: list = field(default_factory=list)
    sources: list = field(default_factory=list)
    context: dict = field(default_factory=dict)


def pct(x, signed=True) -> str:
    return f"{x:+.1%}" if signed else f"{x:.0%}"


def _cities(cid: str | None) -> list[str]:
    return [cid] if cid in CITIES else list(CITIES)


def _cname(cid: str | None) -> str:
    return CITIES.get(cid, "Dubai and Paris")


def table(title: str, columns: list[str], rows: list[list], fmt: dict | None = None, note: str | None = None) -> dict:
    return {"type": "table", "title": title, "columns": columns, "rows": rows, "format": fmt or {}, "note": note}


def bar(title: str, labels: list[str], values: list[float], fmt: str = "inr", series: str = "") -> dict:
    return {"type": "chart", "kind": "bar", "title": title, "labels": labels, "series": [{"name": series, "values": values}], "format": fmt}


def save_file(content: str, filename: str, mime: str) -> dict:
    """A downloadable file kept with the chats; the block links to it."""
    fid = uuid.uuid4().hex[:12]
    d = config.INTELLIGENCE / "files"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{fid}.json").write_text(json.dumps({"filename": filename, "mime": mime}))
    (d / f"{fid}.bin").write_text(content)
    return {"type": "download", "label": filename, "href": f"/api/intelligence/files/{fid}", "mime": mime}


# ------------------------------------------------------------------ suppliers by name
def suppliers_known() -> dict[str, dict]:
    """lower-case name -> {name, id (catalogue supplier) or None, sheet (has imported sheets)}"""
    out = {n.lower(): {"name": n, "id": sid, "sheet": False} for sid, n in service.SUPPLIERS.items()}
    for r in data.query("SELECT DISTINCT supplier FROM imports WHERE supplier IS NOT NULL"):
        k = r["supplier"].lower()
        out.setdefault(k, {"name": r["supplier"], "id": None, "sheet": True})["sheet"] = True
    return out


def find_supplier(name: str) -> dict | None:
    k = (name or "").strip().lower()
    if not k:
        return None
    known = suppliers_known()
    if k in known:
        return known[k]
    hits = [v for kk, v in known.items() if kk.startswith(k) or k in kk.split()]
    return hits[0] if len(hits) == 1 else None


def _unknown(names: list[str]) -> Result:
    known = suppliers_known()
    cat = sorted(v["name"] for v in known.values() if v["id"])
    sheets = sorted(v["name"] for v in known.values() if not v["id"])
    text = (f"Canon has no supplier called {' or '.join(names)}. I won't guess numbers for a supplier that isn't in the data.\n\n"
            f"Suppliers with catalogue offers and bookings: {', '.join(cat)}."
            + (f"\nSuppliers known only from imported rate sheets: {', '.join(sheets)}." if sheets else ""))
    return Result({"error": "unknown supplier", "asked": names, "catalogue_suppliers": cat, "sheet_suppliers": sheets}, text, [], [SRC_OFFERS])


# ------------------------------------------------------------------ 1. who is overpriced
def overpriced_suppliers(city_id: str | None = None) -> Result:
    rows, facts = [], []
    for cid in _cities(city_id):
        for s in negotiation.overview(cid)["suppliers"]:
            facts.append({"supplier": s["supplier"], "city": cid, "comparable": s["compared"], "overpriced": s["overpriced"],
                          "share_overpriced": s["consistency"], "median_premium_when_overpriced": s["median_premium"],
                          "median_vs_market_all": s["median_premium_all"], "spend_90d_on_overpriced": s["spend"],
                          "at_stake_90d": s["at_stake"]})
    facts.sort(key=lambda f: -f["share_overpriced"])
    for f in facts:
        rows.append([f["supplier"], CITIES[f["city"]], f["comparable"], f["overpriced"], f["share_overpriced"],
                     f["median_vs_market_all"], f["median_premium_when_overpriced"], f["at_stake_90d"]])
    top = [f for f in facts if f["comparable"] >= 20][:3]
    lines = [f"Ranked by how consistently each supplier is priced {negotiation.OVERPRICED:.0%}+ above the market median for the identical "
             f"product ({_cname(city_id)}, data as of {ANCHOR.isoformat()}):", ""]
    for f in top:
        lines.append(f"- **{f['supplier']} ({CITIES[f['city']]})**: {f['overpriced']} of {f['comparable']} comparable products overpriced "
                     f"({pct(f['share_overpriced'], False)}), a median {pct(f['median_premium_when_overpriced'])} above market on those; "
                     f"{inr(f['at_stake_90d'])} of the last 90 days' spend was above target.")
    low = min(facts, key=lambda f: f["median_vs_market_all"])
    lines += ["", f"At the other end, {low['supplier']} ({CITIES[low['city']]}) sits a median {pct(low['median_vs_market_all'])} against "
              "market across everything it sells, so it is usually the price to benchmark against."]
    by_sup = {}
    for f in facts:
        by_sup[f["supplier"]] = by_sup.get(f["supplier"], 0) + f["at_stake_90d"]
    chart_rows = sorted(by_sup.items(), key=lambda x: -x[1])
    return Result({"suppliers": facts, "overpriced_threshold": negotiation.OVERPRICED}, "\n".join(lines),
                  [table("Supplier pricing vs market", ["Supplier", "City", "Comparable", "Overpriced", "Share overpriced", "Median vs market",
                                                        "Median premium (overpriced)", "At stake (90 days)"], rows,
                         {"Share overpriced": "pct0", "Median vs market": "pct", "Median premium (overpriced)": "pct", "At stake (90 days)": "inr"}),
                   bar("Spend above target, last 90 days", [k for k, _ in chart_rows], [v for _, v in chart_rows])],
                  [SRC_EQUIV, SRC_OFFERS, SRC_LOG], {"city": city_id})


# ------------------------------------------------------------------ 2. where to negotiate
def negotiation_targets(city_id: str | None = None, supplier: str | None = None, limit: int = 15) -> Result:
    sup = find_supplier(supplier) if supplier else None
    if supplier and not (sup and sup["id"]):
        return _unknown([supplier])
    items = []
    for cid in _cities(city_id):
        for sid, ls in negotiation.lines(cid).items():
            if sup and sid != sup["id"]:
                continue
            for x in ls:
                if x["overpriced"] and x["at_stake"] > 0:
                    items.append({**x, "city": cid, "supplier": service.SUPPLIERS[sid]})
    items.sort(key=lambda x: -x["at_stake"])
    total = sum(x["at_stake"] for x in items)
    who = sup["name"] if sup else "all suppliers"
    if not items:
        return Result({"lines": [], "total_at_stake": 0}, f"No booked product from {who} in {_cname(city_id)} is priced "
                      f"{negotiation.OVERPRICED:.0%}+ above market, so there is nothing to renegotiate on current volume.",
                      [], [SRC_EQUIV, SRC_LOG], {"supplier": sup and sup["name"], "city": city_id})
    top = items[:limit]
    per_sup = {}
    for x in items:
        per_sup[x["supplier"]] = per_sup.get(x["supplier"], 0) + x["at_stake"]
    text = [f"TBO paid {inr(total)} more than the market median in the last {negotiation.WINDOW_DAYS} days on {len(items)} products "
            f"from {who} in {_cname(city_id)} (target = median of the other suppliers' price for the identical product).", ""]
    if not sup:
        text += ["By supplier: " + ", ".join(f"{k} {inr(v)}" for k, v in sorted(per_sup.items(), key=lambda kv: -kv[1])) + ".", ""]
    text += ["The biggest single asks:"]
    for x in top[:5]:
        text.append(f"- {x['supplier']}: {x['title']} · {x['detail']} at {inr(x['price'])} vs market {inr(x['market'])} "
                    f"({pct(x['premium'])}, {x['bookings']} bookings, {inr(x['at_stake'])} at stake)")
    rows = [[x["supplier"], CITIES[x["city"]], f"{x['title']} · {x['detail']}", x["price"], x["market"], x["premium"], x["bookings"], x["at_stake"]]
            for x in top]
    blocks = [table(f"Top {len(top)} rates to renegotiate", ["Supplier", "City", "Product", "Their rate", "Market median", "Premium",
                                                              "Bookings (90d)", "At stake"], rows,
                    {"Their rate": "inr", "Market median": "inr", "Premium": "pct", "At stake": "inr"},
                    f"{len(items)} lines in all; {inr(total)} at stake.")]
    if not sup:
        k = sorted(per_sup.items(), key=lambda kv: -kv[1])
        blocks.append(bar("At stake by supplier (90 days)", [a for a, _ in k], [b for _, b in k]))
    facts = {"total_at_stake": total, "lines": len(items), "by_supplier": per_sup,
             "top": [{k: x[k] for k in ("supplier", "city", "title", "detail", "price", "market", "premium", "bookings", "at_stake")} for x in top]}
    return Result(facts, "\n".join(text), blocks, [SRC_EQUIV, SRC_OFFERS, SRC_LOG], {"supplier": sup and sup["name"], "city": city_id})


# ------------------------------------------------------------------ 3. supplier vs supplier
def _terms(sid: str, cid: str) -> dict:
    name = service.SUPPLIERS[sid]
    r = data.query("""SELECT count(*) n, avg(CASE WHEN free_cancel_days IS NOT NULL THEN 1 ELSE 0 END) refundable,
                      median(free_cancel_days) cancel_days, avg(CASE WHEN pay_due_days IS NOT NULL THEN 1 ELSE 0 END) pay_later
                      FROM hotel_offers WHERE supplier = ? AND city = ?""", name, cid)[0]
    b = data.query(f"""SELECT count(*) attempts, sum(CASE WHEN outcome IN ('confirmed','price_changed') THEN 1 ELSE 0 END) booked,
                       sum(CASE WHEN outcome IN ('confirmed','price_changed') THEN final_inr ELSE 0 END) spend
                       FROM bookings WHERE supplier = ? AND city = ? AND ts > DATE '{ANCHOR.isoformat()}' - INTERVAL 90 DAY""", name, cid)[0]
    return {"hotel_offers": r["n"], "refundable_share": r["refundable"], "median_free_cancel_days": r["cancel_days"],
            "pay_later_share": r["pay_later"], "attempts_90d": b["attempts"], "bookings_90d": b["booked"] or 0, "spend_90d": b["spend"] or 0,
            "honour_hotel": service.promise(sid, "hotel").honour_rate, "honour_activity": service.promise(sid, "activity").honour_rate}


def compare_suppliers(a: str, b: str, city_id: str | None = None) -> Result:
    A, B = find_supplier(a), find_supplier(b)
    missing = [n for n, s in ((a, A), (b, B)) if not (s and s["id"])]
    if missing:
        return _unknown(missing)
    if A["id"] == B["id"]:
        return Result({"error": "same supplier"}, f"Both names point to {A['name']}; name two different suppliers to compare.")
    blocks, facts_c, text = [], [], []
    for cid in _cities(city_id):
        a_cheaper = b_cheaper = tie = 0
        diffs = []
        for g in negotiation._groups(cid).values():
            pa = [o for o in g["offers"] if o["supplier"] == A["id"]]
            pb = [o for o in g["offers"] if o["supplier"] == B["id"]]
            if not pa or not pb:
                continue
            # same flexibility only: each side's cheapest offer at the cancellation level both of them sell
            levels = {o["cancel_rank"] for o in pa} & {o["cancel_rank"] for o in pb}
            if not levels:
                continue
            lv = max(levels)
            x = min(o["price"] for o in pa if o["cancel_rank"] == lv)
            y = min(o["price"] for o in pb if o["cancel_rank"] == lv)
            d = y / x - 1
            diffs.append(d)
            if abs(d) < 0.005:
                tie += 1
            elif d > 0:
                a_cheaper += 1
            else:
                b_cheaper += 1
        ta, tb = _terms(A["id"], cid), _terms(B["id"], cid)
        n = len(diffs)
        f = {"city": cid, "shared_identical_products": n, f"{A['name']}_cheaper": a_cheaper, f"{B['name']}_cheaper": b_cheaper, "tied": tie,
             f"median_{B['name']}_vs_{A['name']}": round(statistics.median(diffs), 4) if diffs else None, A["name"]: ta, B["name"]: tb}
        facts_c.append(f)
        if not n:
            text.append(f"**{CITIES[cid]}**: {A['name']} and {B['name']} sell no identical product here at the same cancellation terms.")
            continue
        med = statistics.median(diffs)
        cheaper = A["name"] if med > 0 else B["name"]
        text.append(f"**{CITIES[cid]}**: on {n} identical products at the same cancellation terms, {A['name']} is cheaper on {a_cheaper}, "
                    f"{B['name']} on {b_cheaper} ({tie} tied). Typically {cheaper} is cheaper by {abs(med):.1%}. "
                    f"Reliability: {A['name']} honours {ta['honour_hotel']:.0%} of hotel bookings, {B['name']} {tb['honour_hotel']:.0%}. "
                    f"Last 90 days: {ta['bookings_90d']} bookings ({inr(ta['spend_90d'])}) with {A['name']}, "
                    f"{tb['bookings_90d']} ({inr(tb['spend_90d'])}) with {B['name']}.")
        def row(label, k, fmt=lambda v: v):  # noqa: E306
            return [label, fmt(ta[k]), fmt(tb[k])]
        blocks.append(table(f"{A['name']} vs {B['name']} · {CITIES[cid]}", ["", A["name"], B["name"]], [
            ["Identical products cheaper", a_cheaper, b_cheaper],
            row("Hotel bookings honoured", "honour_hotel", lambda v: f"{v:.1%}"),
            row("Sightseeing bookings honoured", "honour_activity", lambda v: f"{v:.1%}"),
            row("Hotel offers refundable", "refundable_share", lambda v: f"{(v or 0):.0%}"),
            row("Median free-cancel window", "median_free_cancel_days", lambda v: "—" if v is None else f"{v:.0f} days"),
            row("Offers with pay-later", "pay_later_share", lambda v: f"{(v or 0):.0%}"),
            row("Bookings (90 days)", "bookings_90d"),
            row("Spend (90 days)", "spend_90d", inr)], note=f"{n} shared identical products; {B['name']} vs {A['name']} median "
                                                           f"{pct(statistics.median(diffs))}."))
    return Result({"a": A["name"], "b": B["name"], "by_city": facts_c}, "\n\n".join(text), blocks,
                  [SRC_EQUIV, SRC_OFFERS, SRC_PROMISE, SRC_LOG], {"supplier": B["name"], "suppliers": [A["name"], B["name"]], "city": city_id})


# ------------------------------------------------------------------ 4. price movements
def price_changes(city_id: str | None = None, days: int = 30) -> Result:
    """Two honest signals: rate sheets uploaded on more than one day, and suppliers raising the price at booking."""
    cs = [CITIES[c] for c in _cities(city_id)]
    ph = ",".join("?" * len(cs))
    # (a) the same rate quoted on two different upload days
    sheet = data.query(f"""
        WITH r AS (SELECT supplier, city, hotel_name, room_name, board, valid_from, valid_to, currency, snapshot_date, net_rate FROM hotel_rates
                   WHERE city IN ({ph})),
             d AS (SELECT supplier, city, hotel_name, room_name, board, valid_from, valid_to, currency,
                          arg_min(net_rate, snapshot_date) first_rate, arg_max(net_rate, snapshot_date) last_rate,
                          min(snapshot_date) first_day, max(snapshot_date) last_day FROM r
                   GROUP BY ALL HAVING count(DISTINCT snapshot_date) > 1)
        SELECT supplier, city, hotel_name, count(*) rates, median(last_rate / first_rate - 1) median_change, min(first_day) first_day,
               max(last_day) last_day, any_value(currency) currency
        FROM d WHERE last_rate <> first_rate GROUP BY ALL ORDER BY median_change DESC LIMIT 20""", *cs) if cs else []
    # (b) month on month: how often, and by how much, each hotel's suppliers raised the quoted price at booking
    end = ANCHOR.isoformat()
    jumps = data.query(f"""
        WITH b AS (SELECT product_name hotel, city, supplier, outcome, quoted_inr, final_inr,
                          CASE WHEN ts > DATE '{end}' - INTERVAL {days} DAY THEN 'now' WHEN ts > DATE '{end}' - INTERVAL {2 * days} DAY THEN 'before' END w
                   FROM bookings WHERE product_type = 'hotel' AND city IN ({",".join("?" * len(_cities(city_id)))}))
        SELECT hotel, city,
               count(*) FILTER (WHERE w='now') n_now, count(*) FILTER (WHERE w='before') n_before,
               avg(CASE WHEN outcome='price_changed' THEN 1.0 ELSE 0 END) FILTER (WHERE w='now') jump_rate_now,
               avg(CASE WHEN outcome='price_changed' THEN 1.0 ELSE 0 END) FILTER (WHERE w='before') jump_rate_before,
               avg(final_inr / quoted_inr - 1) FILTER (WHERE w='now' AND outcome='price_changed') avg_jump_now
        FROM b WHERE w IS NOT NULL GROUP BY ALL HAVING n_now >= 15 AND n_before >= 15
        ORDER BY jump_rate_now - jump_rate_before DESC LIMIT 10""", *_cities(city_id))
    flat = data.query(f"""SELECT count(DISTINCT snapshot_date) n_days, count(DISTINCT supplier) sups FROM hotel_rates WHERE city IN ({ph})""", *cs)[0] \
        if cs else {"n_days": 0, "sups": 0}
    text, blocks = [], []
    if sheet:
        text.append(f"**Rate sheets**: {len(sheet)} hotels have rates quoted on more than one upload day with a change. The biggest rise: "
                    f"{sheet[0]['hotel_name']} from {sheet[0]['supplier']}, median {pct(sheet[0]['median_change'])} "
                    f"({sheet[0]['first_day']} → {sheet[0]['last_day']}).")
        blocks.append(table("Rate-sheet changes between upload days", ["Supplier", "City", "Hotel", "Rates changed", "Median change", "From", "To"],
                            [[r["supplier"], r["city"], r["hotel_name"], r["rates"], r["median_change"], r["first_day"], r["last_day"]] for r in sheet],
                            {"Median change": "pct"}))
    else:
        text.append(f"**Rate sheets**: no supplier has uploaded the same rates on two different days yet "
                    f"({flat['sups'] or 0} suppliers, {flat['n_days'] or 0} upload days in {_cname(city_id)}), so there is no sheet-to-sheet history "
                    "to compare. Re-uploading a supplier's next sheet will start one.")
    text.append(f"**Contracted list prices** in the booking log did not change over the window: every quote matches the offer's "
                "current rate, so no hotel's listed price rose month on month.")
    rising = [j for j in jumps if (j["jump_rate_now"] or 0) > (j["jump_rate_before"] or 0)]
    if rising:
        j = rising[0]
        text.append(f"**Price jumps at booking** (supplier raised the quote when TBO tried to confirm) did rise. Last {days} days vs the "
                    f"{days} before: {j['hotel']} went from {j['jump_rate_before']:.0%} to {j['jump_rate_now']:.0%} of attempts, "
                    f"averaging {pct(j['avg_jump_now'] or 0)} when it happened.")
        blocks.append(table(f"Hotels where price jumps at booking rose (last {days} days vs previous {days})",
                            ["Hotel", "City", "Jump rate before", "Jump rate now", "Avg jump now", "Attempts now"],
                            [[j["hotel"], CITIES.get(j["city"], j["city"]), j["jump_rate_before"], j["jump_rate_now"], j["avg_jump_now"], j["n_now"]]
                             for j in rising], {"Jump rate before": "pct0", "Jump rate now": "pct0", "Avg jump now": "pct"}))
    else:
        text.append(f"Price jumps at booking did not rise for any hotel with enough attempts in the last {days} days.")
    return Result({"sheet_changes": sheet, "booking_jumps": rising, "list_prices_changed": False, "window_days": days},
                  "\n\n".join(text), blocks, [SRC_SHEETS, SRC_LOG], {"city": city_id})


# ------------------------------------------------------------------ 5. one supplier's latest sheet, or an attached sheet
def sheets_overview() -> Result:
    imps = data.query("SELECT * FROM imports ORDER BY uploaded_at DESC")
    if not imps:
        return Result({"imports": []}, "No rate sheet has been imported into Canon yet. Attach one here and I'll analyse it.", [], [SRC_SHEETS])
    cnt = {r["import_id"]: r["n"] for r in data.query("SELECT import_id, count(*) n FROM hotel_rates GROUP BY 1 UNION ALL "
                                                      "SELECT import_id, count(*) FROM sightseeing_rates GROUP BY 1")}
    rows = [[m["supplier"], m["kind"], m["file"], str(m["uploaded_at"])[:10], m["status"], cnt.get(m["import_id"], 0)] for m in imps]
    return Result({"imports": imps}, f"Canon holds {len(imps)} imported rate sheets. Which supplier's should I analyse? "
                  f"The latest is {imps[0]['supplier']}'s ({imps[0]['file']}, {str(imps[0]['uploaded_at'])[:10]}).",
                  [table("Imported rate sheets", ["Supplier", "Kind", "File", "Uploaded", "Status", "Rates"], rows)], [SRC_SHEETS])


def latest_sheet(supplier: str = "") -> Result:
    if not supplier:
        return sheets_overview()
    sup = find_supplier(supplier)
    if not sup:
        return _unknown([supplier])
    imps = data.query("SELECT * FROM imports WHERE lower(supplier) = lower(?) ORDER BY uploaded_at DESC", sup["name"])
    if not imps:
        return Result({"supplier": sup["name"], "imports": 0}, f"{sup['name']} has no imported rate sheet in Canon. "
                      "Attach one here (the paperclip) and I'll analyse it without importing it.", [], [SRC_SHEETS], {"supplier": sup["name"]})
    m = imps[0]
    t = "hotel_rates" if m["kind"] == "hotels" else "sightseeing_rates"
    price = "net_rate" if t == "hotel_rates" else "adult_net"
    name = "hotel_name" if t == "hotel_rates" else "tour_name"
    agg = data.query(f"""SELECT city, count(*) rates, count(DISTINCT {name}) products, any_value(currency) currency, min({price}) lo,
                         median({price}) med, max({price}) hi, min(valid_from) frm, max(valid_to) til, max(snapshot_date) AS last_day
                         FROM {t} WHERE import_id = ? GROUP BY city ORDER BY rates DESC""", m["import_id"])
    top = data.query(f"""SELECT {name} product, count(*) rates, min({price}) lo, max({price}) hi, any_value(currency) cur
                         FROM {t} WHERE import_id = ? GROUP BY 1 ORDER BY rates DESC LIMIT 12""", m["import_id"])
    tot = sum(a["rates"] for a in agg)
    text = [f"{sup['name']}'s latest sheet is **{m['file']}**, uploaded {str(m['uploaded_at'])[:10]} ({m['status']}): {tot} rates for "
            f"{sum(a['products'] for a in agg)} {'hotels' if t == 'hotel_rates' else 'tours'}."]
    for a in agg:
        text.append(f"- {a['city']}: {a['rates']} rates, {a['currency'] or '?'} {a['lo']:,.0f}–{a['hi']:,.0f} (median {a['med']:,.0f})"
                    + (f", valid {a['frm']} to {a['til']}" if a["frm"] else ""))
    if any(a["city"] == "Unknown" for a in agg):
        text.append("Some rows are in no city Canon covers (their coordinates are far from Dubai and Paris), so they can't be compared with the catalogue.")
    if len(imps) > 1:
        text.append(f"There are {len(imps)} sheets from {sup['name']} in all; ask for a price change check to compare upload days.")
    return Result({"import": m, "by_city": agg, "top_products": top}, "\n".join(text),
                  [table(f"{m['file']} by product", ["Product", "Rates", "Lowest", "Highest", "Currency"],
                         [[r["product"], r["rates"], r["lo"], r["hi"], r["cur"]] for r in top], {"Lowest": "num", "Highest": "num"})],
                  [SRC_SHEETS], {"supplier": sup["name"]})


def _to_inr(v, cur):
    if v is None:
        return None
    return v if cur in (None, "INR") else v * config.USD_INR if cur == "USD" else None


def _board(meal) -> str | None:
    m = (meal or "").lower()
    if re.search(r"b\s*&\s*b|\bbb\b|breakfast|\bcp\b", m):
        return "BB"
    if re.search(r"room only|\bro\b|\bep\b|no meals", m):
        return "RO"
    return None


def analyze_attachment(att: dict) -> Result:
    """Read an attached sheet the same way the importer does, without importing it, and price its rooms against Canon's market."""
    from canon.catalogue import view as catalogue
    from canon.ingest import sheet as sheet_reader
    from canon.ingest import tours as tour_reader
    raw = att["path"].read_bytes()
    fname = att["filename"]
    try:
        res = sheet_reader.ingest(raw, fname, catalogue.for_matching())
        kind = "hotels"
        if not res.get("hotels"):
            raise ValueError("no hotels")
    except Exception:  # noqa: BLE001 - not a hotel sheet: try sightseeing
        try:
            res = tour_reader.ingest(raw, fname)
            kind = "tours"
        except Exception as e:  # noqa: BLE001
            return Result({"error": str(e)}, f"I couldn't read **{fname}** as a hotel or sightseeing rate sheet: {e}", [], [])
    cur = res.get("currency")
    if kind == "tours":
        sm = res.get("summary", {})
        return Result({"file": fname, "kind": "tours", "summary": sm, "currency": cur},
                      f"**{fname}** reads as a sightseeing sheet in {cur}: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in sm.items()
                                                                                          if isinstance(v, (int, float))) + ".",
                      [], [{"label": "Attached sheet", "detail": f"{fname}, read with Canon's sightseeing importer (not imported)"}])
    sm = res["summary"]
    # market for every catalogue room + board the sheet matched (the same equivalence the catalogue uses)
    comp, rows = [], []
    for h in res["hotels"]:
        for r in h.get("rooms", []):
            rid = r.get("room_id")
            if not rid or r.get("status") != "mapped":
                continue
            best: dict[str, float] = {}
            for p in r.get("prices", []):
                b, v = _board(p.get("meal")), _to_inr(p.get("price"), cur)
                if b and v:
                    best[b] = min(best.get(b, v), v)
            for b, theirs in best.items():
                mk = data.query("SELECT median(nightly_inr) med, min(nightly_inr) lo, count(DISTINCT supplier) n FROM hotel_offers "
                                "WHERE room_id = ? AND board = ?", rid, b)[0]
                if not mk["n"]:
                    continue
                d = theirs / mk["med"] - 1
                comp.append(d)
                rows.append([h["name"], f"{r.get('room') or r['raw']} · {negotiation.BOARD.get(b, b)}", theirs, mk["med"], mk["lo"], mk["n"], d])
    rows.sort(key=lambda r: -r[-1])
    text = [f"**{fname}**: {sm['rows']} rows, {sm['hotels']} hotels in {cur}. Canon matched {sm['matched']} to catalogue hotels, "
            f"{sm['new']} are new and {sm['review']} need a person to check. {sm['rooms_mapped']} of {sm['room_names']} room names map "
            "to a catalogue room."]
    if comp:
        above = sum(1 for d in comp if d >= negotiation.OVERPRICED)
        text.append(f"On {len(comp)} room-and-board combinations Canon also sells, this sheet's best rate is a median "
                    f"{pct(statistics.median(comp))} against the current market median for the same room and board; {above} are "
                    f"{negotiation.OVERPRICED:.0%}+ above it. (Cancellation terms differ by rate, so treat it as a first read.)")
    elif cur not in ("INR", "USD"):
        text.append(f"I didn't price it against the market: Canon has no {cur} exchange rate, so I won't convert.")
    warn = res.get("warnings") or []
    if warn:
        text.append("Importer warnings: " + "; ".join(str(w) for w in warn[:3]))
    blocks = []
    if rows:
        blocks.append(table("Sheet rates vs Canon market (same room and board)", ["Hotel", "Room · board", "Sheet from (INR)", "Market median", "Cheapest",
                                                                           "Suppliers", "vs market"], rows[:20],
                            {"Sheet from (INR)": "inr", "Market median": "inr", "Cheapest": "inr", "vs market": "pct"}))
    return Result({"file": fname, "summary": sm, "currency": cur, "compared": len(comp),
                   "median_vs_market": statistics.median(comp) if comp else None, "rows": rows[:20]}, "\n\n".join(text), blocks,
                  [{"label": "Attached sheet", "detail": f"{fname}, read with Canon's importer (not imported)"}, SRC_EQUIV, SRC_OFFERS])


# ------------------------------------------------------------------ 6. reports and emails
def supplier_report(supplier: str | None = None, city_id: str | None = None) -> Result:
    if supplier:
        sup = find_supplier(supplier)
        if not (sup and sup["id"]):
            return _unknown([supplier])
        parts = [negotiation.brief(c, sup["id"]) for c in _cities(city_id) if sup["id"] in negotiation.lines(c)]
        body = "\n\n---\n\n".join(parts)
        f = save_file(body, f"Canon_negotiation_brief_{sup['name']}_{(city_id or 'all')}.md", "text/markdown")
        s = [negotiation._summary(sup["id"], negotiation.lines(c)[sup["id"]], c) for c in _cities(city_id) if sup["id"] in negotiation.lines(c)]
        text = (f"Here is the negotiation brief for **{sup['name']}** ({_cname(city_id)}): "
                + "; ".join(f"{CITIES[c]} {x['overpriced']} of {x['compared']} products overpriced, {inr(x['at_stake'])} at stake"
                            for c, x in zip([c for c in _cities(city_id) if sup["id"] in negotiation.lines(c)], s))
                + ". It includes peer prices, so it is for TBO procurement only.")
        return Result({"supplier": sup["name"], "summaries": s}, text, [f], [SRC_EQUIV, SRC_OFFERS, SRC_LOG, SRC_PROMISE],
                      {"supplier": sup["name"], "city": city_id})
    ov = overpriced_suppliers(city_id)
    lines = [f"# Supplier performance and negotiation report: {_cname(city_id)}", "",
             f"Prepared by Canon for TBO procurement. Data as of {ANCHOR.isoformat()}. Suppliers and data are synthetic.", "",
             "## Pricing against the market", "", "| Supplier | City | Comparable | Overpriced | Median vs market | At stake (90d) | Hotel honour rate |",
             "|---|---|---|---|---|---|---|"]
    for f in ov.facts["suppliers"]:
        sid = next(k for k, v in service.SUPPLIERS.items() if v == f["supplier"])
        lines.append(f"| {f['supplier']} | {CITIES[f['city']]} | {f['comparable']} | {f['overpriced']} ({f['share_overpriced']:.0%}) | "
                     f"{pct(f['median_vs_market_all'])} | {inr(f['at_stake_90d'])} | {service.promise(sid, 'hotel').honour_rate:.1%} |")
    tg = negotiation_targets(city_id, limit=20)
    lines += ["", "## Where to negotiate first", "", tg.text, "", "## Method", "",
              "A product is compared only with other suppliers' offers for the identical canonical room and board (or sightseeing Variant DNA) "
              "that are at least as flexible to cancel. Market = the median of those suppliers' cheapest qualifying offers; target = market."]
    f = save_file("\n".join(lines), f"Canon_supplier_report_{city_id or 'all'}.md", "text/markdown")
    return Result({"suppliers": ov.facts["suppliers"], "targets": tg.facts}, ov.text + "\n\nThe full report is ready to download.",
                  [f] + ov.blocks, ov.sources + [SRC_PROMISE], {"city": city_id})


def draft_email(supplier: str, city_id: str | None = None) -> Result:
    sup = find_supplier(supplier)
    if not (sup and sup["id"]):
        return _unknown([supplier])
    cs = [c for c in _cities(city_id) if sup["id"] in negotiation.lines(c)]
    over = [x for c in cs for x in negotiation.lines(c)[sup["id"]] if x["overpriced"]]
    if not over:
        return Result({"supplier": sup["name"], "overpriced": 0}, f"{sup['name']} has no product priced {negotiation.OVERPRICED:.0%}+ above market in "
                      f"{_cname(city_id)}, so there is no rate request to send.", [], [SRC_EQUIV], {"supplier": sup["name"]})
    booked = [x for x in over if x["bookings"]]
    top = sorted(booked or over, key=lambda x: -x["at_stake"])[:5]
    n_book = sum(x["bookings"] for x in over)
    body = "\n".join([
        f"Dear {sup['name']} team,", "",
        f"Thank you for the partnership. TBO's agents booked {n_book} of your {'rooms and tours' if any(x['kind'] == 'sightseeing' for x in over) else 'rooms'} "
        f"in {_cname(city_id if len(cs) == 1 else None)} over the last {negotiation.WINDOW_DAYS} days, and we would like to grow that volume with you.", "",
        f"In our latest review, {len(over)} of your rates are above the level we can sell competitively. We have attached a rate review file "
        "with your current rate and our target rate for each of them. The ones we book most:", "",
        *[f"- {x['title']}, {x['detail']}: current {inr(x['price'])} {x['unit']}, target {inr(x['target'])}" for x in top], "",
        "Could you fill in the Revised rate column and send the file back by [date]? Rates at or near target will help us feature your "
        "inventory more prominently to our agents.", "",
        "Kind regards,", "[Name]", "TBO Supplier Partnerships"])
    subject = f"Rate review: {len(over)} rates for {_cname(city_id if len(cs) == 1 else None)}"
    csv_files = [save_file(negotiation.rate_request(c, sup["id"]), f"TBO_rate_review_{sup['name']}_{c}.csv", "text/csv") for c in cs]
    text = (f"Here's a draft to {sup['name']}. It quotes only their own rate and TBO's target, never another supplier's price, and the attached "
            f"rate review file lists all {len(over)} rates. Their reply can be imported on the Negotiate page to measure the cut.")
    return Result({"supplier": sup["name"], "subject": subject, "rates_in_request": len(over), "body": body}, text,
                  [{"type": "email", "subject": subject, "body": body}, *csv_files], [SRC_EQUIV, SRC_LOG], {"supplier": sup["name"], "city": city_id})


# ------------------------------------------------------------------ 7. ad-hoc questions
def sql(query: str) -> Result:
    try:
        r = data.run_sql(query)
    except data.SqlError as e:
        return Result({"error": str(e), "sql": query}, f"That query didn't run: {e}", [{"type": "sql", "sql": query, "error": str(e)}], [])
    note = "First 200 rows." if r["truncated"] else None
    return Result({"columns": r["columns"], "rows": r["rows"][:60], "row_count": len(r["rows"]), "truncated": r["truncated"]},
                  f"{len(r['rows'])} rows.", [{"type": "sql", "sql": r["sql"]}, table("Query result", r["columns"], r["rows"], {}, note)],
                  [{"label": "Canon data (read-only SQL)", "detail": "tables: " + ", ".join(data.SCHEMA)}])


def supplier_profile(supplier: str, city_id: str | None = None) -> Result:
    sup = find_supplier(supplier)
    if not sup:
        return _unknown([supplier])
    if not sup["id"]:
        return latest_sheet(sup["name"])
    rows, facts = [], []
    for c in _cities(city_id):
        L = negotiation.lines(c).get(sup["id"])
        if not L:
            continue
        s = negotiation._summary(sup["id"], L, c)
        t = _terms(sup["id"], c)
        facts.append({"city": c, **{k: s[k] for k in ("compared", "overpriced", "consistency", "median_premium_all", "at_stake")}, **t})
        rows.append([CITIES[c], s["compared"], s["overpriced"], s["median_premium_all"], s["at_stake"], t["honour_hotel"], t["bookings_90d"], t["spend_90d"]])
    text = "\n".join(f"- **{CITIES[f['city']]}**: {f['compared']} comparable products, {f['overpriced']} overpriced; median {pct(f['median_premium_all'])} "
                     f"vs market; honours {f['honour_hotel']:.0%} of hotel bookings; {f['bookings_90d']} bookings ({inr(f['spend_90d'])}) in 90 days; "
                     f"{inr(f['at_stake'])} at stake." for f in facts)
    return Result({"supplier": sup["name"], "by_city": facts}, f"**{sup['name']}**\n\n{text}",
                  [table(f"{sup['name']} at a glance", ["City", "Comparable", "Overpriced", "Median vs market", "At stake", "Hotel honour", "Bookings (90d)",
                                                        "Spend (90d)"], rows,
                         {"Median vs market": "pct", "At stake": "inr", "Hotel honour": "pct", "Spend (90d)": "inr"})],
                  [SRC_EQUIV, SRC_OFFERS, SRC_PROMISE, SRC_LOG], {"supplier": sup["name"], "city": city_id})


# ------------------------------------------------------------------ 8. reliability, and what is in demand
def supplier_reliability(city_id: str | None = None, report: bool = False) -> Result:
    """The Promise model per supplier and product, with each supplier's real booking outcomes in the log."""
    cs = _cities(city_id)
    ph = ",".join("?" * len(cs))
    got = {(r["supplier"], r["product_type"]): r for r in data.query(f"""
        SELECT supplier, product_type, count(*) attempts,
               avg(CASE WHEN outcome = 'confirmed' THEN 1.0 ELSE 0 END) confirmed,
               avg(CASE WHEN outcome = 'price_changed' THEN 1.0 ELSE 0 END) price_changed,
               avg(CASE WHEN outcome = 'sold_out' THEN 1.0 ELSE 0 END) sold_out,
               avg(CASE WHEN outcome = 'error' THEN 1.0 ELSE 0 END) error,
               avg(final_inr / quoted_inr - 1) FILTER (WHERE outcome = 'price_changed') avg_jump
        FROM bookings WHERE city IN ({ph}) AND product_type IN ('hotel', 'activity') GROUP BY ALL""", *cs)}
    rows, facts = [], []
    for sid, name in service.SUPPLIERS.items():
        for prod, label in (("hotel", "Hotels"), ("activity", "Sightseeing")):
            p = service.promise(sid, prod)
            g = got.get((name, prod))
            if not g:
                continue
            f = {"supplier": name, "product": label, "honour_rate": p.honour_rate, "ci_low": p.ci_low, "ci_high": p.ci_high,
                 "attempts": g["attempts"], "price_changed": g["price_changed"], "sold_out": g["sold_out"], "error": g["error"],
                 "avg_price_jump": g["avg_jump"]}
            facts.append(f)
            rows.append([name, label, p.honour_rate, f"{p.ci_low:.0%}–{p.ci_high:.0%}", g["attempts"], g["price_changed"], g["sold_out"],
                         g["error"], g["avg_jump"]])
    rows.sort(key=lambda r: (r[1], -r[2]))
    hot = sorted((f for f in facts if f["product"] == "Hotels"), key=lambda f: -f["honour_rate"])
    text = [f"Supplier reliability: the share of bookings each supplier honours at the quoted price (Canon's Promise model, fitted on "
            f"every booking attempt in both cities to {ANCHOR.isoformat()}). The price-change, sold-out and error shares are from the "
            f"{sum(f['attempts'] for f in facts):,} hotel and sightseeing attempts in {_cname(city_id)}.", ""]
    if hot:
        b, w = hot[0], hot[-1]
        text += [f"- **Most reliable for hotels: {b['supplier']}**, honours {b['honour_rate']:.0%} (95% interval {b['ci_low']:.0%}–{b['ci_high']:.0%}).",
                 f"- **Least reliable for hotels: {w['supplier']}**, honours {w['honour_rate']:.0%}; {w['price_changed']:.0%} of its attempts changed "
                 f"price at booking (avg {pct(w['avg_price_jump'] or 0)}), {w['sold_out']:.0%} sold out and {w['error']:.0%} errored."]
    act = sorted((f for f in facts if f["product"] == "Sightseeing"), key=lambda f: -f["honour_rate"])
    if act:
        text.append(f"- Sightseeing: {act[0]['supplier']} is the most reliable ({act[0]['honour_rate']:.0%}), {act[-1]['supplier']} the least "
                    f"({act[-1]['honour_rate']:.0%}).")
    blocks = [table("Supplier reliability", ["Supplier", "Product", "Honour rate", "95% interval", "Attempts", "Price changed", "Sold out",
                                             "Error", "Avg price jump"], rows,
                    {"Honour rate": "pct0", "Price changed": "pct0", "Sold out": "pct0", "Error": "pct0", "Avg price jump": "pct"}),
              bar("Hotel bookings honoured", [f["supplier"] for f in hot], [f["honour_rate"] for f in hot], "pct0")]
    if report:
        md = [f"# Supplier reliability report: {_cname(city_id)}", "",
              f"Prepared by Canon for TBO. Data as of {ANCHOR.isoformat()}. Suppliers and data are synthetic.", "", *text[2:], "",
              "| Supplier | Product | Honour rate | 95% interval | Attempts | Price changed | Sold out | Error | Avg price jump |",
              "|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            md.append(f"| {r[0]} | {r[1]} | {r[2]:.1%} | {r[3]} | {r[4]:,} | {r[5]:.1%} | {r[6]:.1%} | {r[7]:.1%} | "
                      f"{'—' if r[8] is None else pct(r[8])} |")
        md += ["", "## Method", "", "Honour rate = the Promise model's posterior mean share of booking attempts confirmed at the quoted price, "
               "by supplier, product and lead time (shown at the default lead time). The outcome columns are the raw shares in the booking log."]
        blocks.insert(0, save_file("\n".join(md), f"Canon_supplier_reliability_{city_id or 'all'}.md", "text/markdown"))
        text.append("\nThe full report is ready to download.")
    return Result({"suppliers": facts}, "\n".join(text), blocks, [SRC_PROMISE, SRC_LOG], {"city": city_id})


def in_demand(city_id: str | None = None, limit: int = 8) -> Result:
    """What TBO's agents book most (last 90 days vs the 90 before), and which reliable supplier sells it cheapest."""
    cs = _cities(city_id)
    ph = ",".join("?" * len(cs))
    end = ANCHOR.isoformat()
    honour = {n: service.promise(sid, "hotel").honour_rate for sid, n in service.SUPPLIERS.items()}
    honour_a = {n: service.promise(sid, "activity").honour_rate for sid, n in service.SUPPLIERS.items()}
    bar_h, bar_a = statistics.median(honour.values()), statistics.median(honour_a.values())
    out = {}
    for kind, ptype in (("hotel", "hotel"), ("tour", "activity")):
        demand = data.query(f"""
            SELECT product_name name, city,
                   count(*) FILTER (WHERE ts > DATE '{end}' - INTERVAL 90 DAY) now,
                   count(*) FILTER (WHERE ts <= DATE '{end}' - INTERVAL 90 DAY) before
            FROM bookings WHERE product_type = ? AND outcome IN ('confirmed','price_changed') AND city IN ({ph}) AND product_name IS NOT NULL
            GROUP BY ALL ORDER BY now DESC LIMIT {int(limit)}""", ptype, *cs)
        rows = []
        for d in demand:
            if kind == "hotel":
                offers = data.query("SELECT supplier, min(nightly_inr) p FROM hotel_offers WHERE hotel = ? AND city = ? GROUP BY 1", d["name"], d["city"])
                ok = [o for o in offers if honour.get(o["supplier"], 0) >= bar_h] or offers
            else:
                offers = data.query("SELECT supplier, min(price_pp_inr) p FROM tour_offers WHERE attraction = ? AND city = ? GROUP BY 1", d["name"], d["city"])
                ok = [o for o in offers if honour_a.get(o["supplier"], 0) >= bar_a] or offers
            best = min(ok, key=lambda o: o["p"]) if ok else None
            growth = (d["now"] / d["before"] - 1) if d["before"] else None
            rows.append([d["name"], CITIES[d["city"]], d["now"], growth, best and best["supplier"], best and best["p"], len(offers)])
        out[kind] = rows
    text = [f"What TBO's agents book most in {_cname(city_id)} (confirmed bookings, last 90 days to {end}), with the cheapest supplier "
            "among those at least as reliable as the median supplier:", ""]
    for kind, label, unit in (("hotel", "Hotels", "per night from"), ("tour", "Sightseeing", "per person from")):
        if out[kind]:
            r = out[kind][0]
            text.append(f"- **{label}**: {r[0]} leads with {r[2]} bookings" + (f" ({pct(r[3])} vs the 90 days before)" if r[3] is not None else "")
                        + (f"; {r[4]} sells it cheapest among reliable suppliers, {unit} {inr(r[5])}." if r[4] else "."))
    text += ["", "Canon doesn't assemble packages, and the booking log shows too few hotel-and-tour pairs booked together to say which "
             "go together. These are the products in demand to buy or contract, with the supplier to buy them from."]
    cols = ["Product", "City", "Bookings (90d)", "vs previous 90d", "Best reliable supplier", "Price from", "Suppliers"]
    fmt = {"vs previous 90d": "pct", "Price from": "inr"}
    blocks = [table("Most-booked hotels", cols, out["hotel"], fmt, "Price from = cheapest room per night."),
              table("Most-booked sightseeing", cols, out["tour"], fmt, "Price from = cheapest option per person.")]
    return Result({"hotels": out["hotel"], "tours": out["tour"], "reliability_bar": {"hotel": bar_h, "activity": bar_a}}, "\n".join(text),
                  blocks, [SRC_LOG, SRC_OFFERS, SRC_PROMISE], {"city": city_id})


# Editorial first-visit shortlists, not rankings inferred from synthetic reviews.
HIGHLIGHTS = {
    "dubai": (("al-fahidi", "desert-safari"), ("dubai-frame", "burj-khalifa")),
    "paris": (("louvre", "seine-cruise"), ("arc-triomphe", "eiffel-tower")),
}


def suggest_packages(city_id=None, nights=2, guests=2, max_inr=None, keyword="", stars=None, breakfast=False,
                     highlights=False) -> Result:
    """Pair distinct hotels and attractions in ascending cost order for a varied shortlist."""
    if not 1 <= nights <= 365 or not 1 <= guests <= 100:
        return Result({"error": "invalid stay"}, "Please specify 1–365 nights and 1–100 guests.")
    picks = []
    for cid in _cities(city_id):
        hotels = data.query("""
            SELECT hotel, room, board, star, supplier AS hotel_supplier, offer_id, nightly_inr
            FROM hotel_offers WHERE city = ? AND max_occupancy >= ? AND nightly_inr > 0
              AND availability IN ('available','limited') AND (? IS NULL OR star = ?) AND (NOT ? OR board = 'BB')
            QUALIFY row_number() OVER (PARTITION BY hotel_id ORDER BY nightly_inr, offer_id) = 1
            ORDER BY nightly_inr, offer_id LIMIT 3""", cid, guests, stars, stars, breakfast)
        tours = data.query("""
            SELECT attraction_id, attraction, product, supplier AS tour_supplier, listing_id, price_pp_inr, pickup
            FROM tour_offers WHERE city = ? AND price_pp_inr > 0
              AND contains(lower(attraction || ' ' || product), lower(?))
            QUALIFY row_number() OVER (PARTITION BY attraction_id ORDER BY price_pp_inr, listing_id) = 1
            ORDER BY price_pp_inr, listing_id LIMIT ?""", cid, "" if highlights else keyword, 1000 if highlights else 3)
        if not hotels or not tours:
            continue
        if highlights:
            base, viewpoints = HIGHLIGHTS[cid]
            by_id = {t["attraction_id"]: t for t in tours}
            for viewpoint in viewpoints:
                ids = (*base, viewpoint)
                if not all(key in by_id for key in ids):
                    continue
                stops = [by_id[key] for key in ids]
                if keyword and not any(keyword.casefold() in t["attraction"].casefold() for t in stops):
                    continue
                stay = round(hotels[0]["nightly_inr"] * nights, 2)
                activity = round(sum(t["price_pp_inr"] for t in stops) * guests, 2)
                total = round(stay + activity, 2)
                if max_inr is None or total <= max_inr:
                    picks.append(dict(city=CITIES[cid], **hotels[0], stops=stops,
                                      attraction=" + ".join(t["attraction"] for t in stops),
                                      stay=stay, activity=activity, total=total))
            continue
        for i in range(max(len(hotels), len(tours))):
            h, t = hotels[i % len(hotels)], tours[i % len(tours)]
            stay = round(h["nightly_inr"] * nights, 2)
            activity = round(t["price_pp_inr"] * guests, 2)
            total = round(stay + activity, 2)
            if max_inr is None or total <= max_inr:
                picks.append(dict(city=CITIES[cid], **h, **t, stay=stay, activity=activity, total=total))
    picks.sort(key=lambda p: p["total"])
    inclusion = "three curated stops per person" if highlights else "one sightseeing activity per person"
    note = (f"One room for {guests} guest(s), {nights} night(s), plus {inclusion}. "
            "Catalogue estimates in INR. Dates, pickup coverage and availability are unconfirmed.")
    facts = dict(packages=picks, terms=note, guests=guests, nights=nights)
    sources = [{"label": "Canon catalogue", "detail": "Synthetic nightly room rates and per-person sightseeing prices."}]
    ctx = {"city": city_id}
    if not picks:
        return Result(facts, f"No matching room and sightseeing packages in {_cname(city_id)}. {note}",
                      sources=sources, context=ctx)
    top = picks[0]
    text = (f"**{top['hotel']} + {top['attraction']}** in {top['city']} costs an estimated **{inr(top['total'])}** "
            f"({inr(top['stay'])} stay + {inr(top['activity'])} sightseeing). {note}")
    def experience(p):
        if highlights:
            return " · ".join(f"{t['attraction']} ({t['tour_supplier']}, {inr(t['price_pp_inr'])} each)" for t in p["stops"])
        return f"{p['attraction']} — {p['product']} ({p['tour_supplier']}) · {p['pickup']}"

    if highlights:
        text = "Lowest total on the first-visit shortlist: " + text
        if len(picks) == 2 and picks[1]["city"] == top["city"]:
            text += f" Choosing {picks[1]['stops'][-1]['attraction']} instead of {top['stops'][-1]['attraction']} adds {inr(picks[1]['total'] - top['total'])}."
    rows = [[p["city"], f"{p['hotel']} ({p['hotel_supplier']})",
             p["room"] + (" · breakfast" if p["board"] == "BB" else " · room only"), p["stay"],
             experience(p), p["activity"], p["total"]]
            for p in picks]
    block = table("Room + sightseeing packages", ["City", "Hotel", "Room", "Stay", "Experience", "Sightseeing", "Total"],
                  rows, {"Stay": "inr", "Sightseeing": "inr", "Total": "inr"})
    return Result(facts, text, [block], sources, ctx)


def suggest_bundles(city_id=None, max_inr=None, objective="cheapest", keyword="") -> Result:
    from canon import store
    from canon.remix import service as remix

    settings = remix.settings()
    attractions = store.get().attractions
    picks = []
    for r in remix.all_results(settings):
        if r["status"] != "ready":
            continue
        cid = attractions[r["attraction_id"]]["city"]
        if cid not in _cities(city_id):
            continue
        for o in r["options"]:
            if max_inr is not None and o["sell"] > max_inr:
                continue
            name = f"{r['attraction']} — {r['name']}"
            parts = " + ".join(f"{p['title']} ({p['supplier_id']})" for p in o["parts"])
            if keyword.casefold() not in f"{name} {parts}".casefold():
                continue
            picks.append(dict(city=CITIES[cid], bundle=name, parts=parts, sell=o["sell"],
                              saving=o["agent_saving_inr"], reliability=o["promise"], margin=o["margin_inr"]))
    rank = {"cheapest": "sell", "reliable": "reliability", "margin": "margin"}[objective]
    picks.sort(key=lambda p: p[rank], reverse=rank != "sell")
    note = (f"Quoted for {settings.pax} travellers, {settings.lead_days} days ahead. "
            f"Transfer zone where applicable: {settings.zone.title()}. Availability is unconfirmed.")
    facts = dict(options=picks, terms=note, currency="INR", ranked_by=rank)
    sources = [{"label": "Canon Remix", "detail": "Synthetic catalogue. Only options passing Remix checks."}]
    scope = _cname(city_id)
    if not picks:
        return Result(facts, f"No qualifying sightseeing bundles in {scope} match those filters. {note}",
                      sources=sources, context={"city": city_id})
    first = picks[0]
    text = f"Top pick in {scope}: **{first['bundle']}** for {inr(first['sell'])}. {note}"
    rows = [list(p.values()) for p in picks]
    block = table("Sightseeing bundles", ["City", "Bundle", "Parts and suppliers", "Price", "Agent saving", "Reliability", "Margin"],
                  rows, {"Price": "inr", "Agent saving": "inr", "Reliability": "pct", "Margin": "inr"})
    return Result(facts, text, [block], sources, {"city": city_id})


# ------------------------------------------------------------------ the catalogue the model sees
SPECS = [
    ("suggest_packages", suggest_packages, "Default for bundles and packages. Combine a hotel stay and sightseeing. "
     "Defaults to two nights and two guests. Keyword is a literal attraction or activity name.",
     {"city": {"type": "string", "enum": list(CITIES)}, "nights": {"type": "integer"}, "guests": {"type": "integer"},
      "max_inr": {"type": "integer"}, "keyword": {"type": "string"}, "stars": {"type": "integer"},
      "highlights": {"type": "boolean", "description": "Three curated must-visit attractions instead of one activity"},
      "breakfast": {"type": "boolean"}}, []),
    ("suggest_bundles", suggest_bundles, "Recommend quoted sightseeing bundles from Remix. Optional keyword is a literal attraction or component substring.",
     {"city": {"type": "string", "enum": list(CITIES)}, "max_inr": {"type": "integer", "description": "Inclusive total budget"},
      "objective": {"type": "string", "enum": ["cheapest", "reliable", "margin"]}, "keyword": {"type": "string"}}, []),
    ("overpriced_suppliers", overpriced_suppliers, "Rank suppliers by how consistently they are priced above the market median for identical "
     "products (share of comparable products 5%+ above), with median premium and 90-day spend at stake.",
     {"city": {"type": "string", "enum": list(CITIES), "description": "Omit for both cities"}}, []),
    ("negotiation_targets", negotiation_targets, "Products where TBO pays above the market median, ranked by 90-day money at stake, with "
     "the target (market median) rate. Optionally for one supplier.",
     {"city": {"type": "string", "enum": list(CITIES)}, "supplier": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 50}}, []),
    ("compare_suppliers", compare_suppliers, "Head-to-head of two suppliers on identical products at the same cancellation terms, plus "
     "reliability, commercial terms (refundability, pay-later) and TBO volume.",
     {"a": {"type": "string"}, "b": {"type": "string"}, "city": {"type": "string", "enum": list(CITIES)}}, ["a", "b"]),
    ("supplier_profile", supplier_profile, "One supplier at a glance: pricing vs market, reliability, terms, volume.",
     {"supplier": {"type": "string"}, "city": {"type": "string", "enum": list(CITIES)}}, ["supplier"]),
    ("price_changes", price_changes, "What got more expensive: rate-sheet changes between upload days, and hotels where suppliers raised "
     "prices at booking more often in the last N days than the N days before.",
     {"city": {"type": "string", "enum": list(CITIES)}, "days": {"type": "integer", "minimum": 7, "maximum": 90}}, []),
    ("latest_sheet", latest_sheet, "Summarise the most recent imported rate sheet of a supplier (rows, products, currency, validity, price range).",
     {"supplier": {"type": "string", "description": "Omit to list every imported sheet"}}, []),
    ("supplier_report", supplier_report, "Generate a downloadable report: a negotiation brief for one supplier, or the supplier performance "
     "and negotiation report for all suppliers if supplier is omitted.",
     {"supplier": {"type": "string"}, "city": {"type": "string", "enum": list(CITIES)}}, []),
    ("draft_email", draft_email, "Draft an email to a supplier asking for better rates, with the rate review file (their rate and TBO's "
     "target; no competitor prices).", {"supplier": {"type": "string"}, "city": {"type": "string", "enum": list(CITIES)}}, ["supplier"]),
    ("supplier_reliability", supplier_reliability, "Rank suppliers by reliability: the share of bookings honoured at the quoted price "
     "(Promise model) and their price-change, sold-out and error rates. report=true also produces a downloadable report.",
     {"city": {"type": "string", "enum": list(CITIES)}, "report": {"type": "boolean"}}, []),
    ("in_demand", in_demand, "What agents book most (hotels and sightseeing, last 90 days vs the 90 before) and the cheapest supplier among the "
     "reliable ones for each: what to buy or contract. Use for questions about bundles, what to buy or what is popular.",
     {"city": {"type": "string", "enum": list(CITIES)}, "limit": {"type": "integer", "minimum": 1, "maximum": 30}}, []),
    ("run_sql", sql, "Run one read-only DuckDB SELECT over Canon's tables for anything the other tools don't cover. Max 200 rows.",
     {"query": {"type": "string", "description": "One SELECT or WITH ... SELECT"}}, ["query"]),
]
ARGMAP = {"city": "city_id"}


def tool_defs(with_attachment: bool) -> list[dict]:
    out = []
    for name, _fn, desc, props, req in SPECS:
        out.append({"name": name, "description": desc, "eager_input_streaming": True,
                    "input_schema": {"type": "object", "properties": props, "required": req, "additionalProperties": False}})
    if with_attachment:
        out.append({"name": "analyze_attachment", "description": "Analyse the rate sheet the user attached to this conversation: what the importer "
                    "reads, how it maps to the catalogue, and its rates against Canon's market.", "eager_input_streaming": True,
                    "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False}})
    return out


def validate(name: str, args) -> str | None:
    """Check a model-supplied input against the tool's schema (inputs stream, so the server does not)."""
    spec = next((s for s in SPECS if s[0] == name), None)
    if name == "analyze_attachment":
        return None
    if spec is None:
        return f"unknown tool {name}"
    if not isinstance(args, dict):
        return "input must be an object"
    props, req = spec[3], spec[4]
    for k in req:
        if k not in args:
            return f"missing {k}"
    for k, v in args.items():
        if k not in props:
            return f"unexpected {k}"
        p = props[k]
        if p["type"] == "string" and not isinstance(v, str) or p["type"] == "integer" and not (isinstance(v, int) and not isinstance(v, bool)) \
                or p["type"] == "boolean" and not isinstance(v, bool):
            return f"{k} must be a {p['type']}"
        if "enum" in p and v not in p["enum"]:
            return f"{k} must be one of {p['enum']}"
    return None


def call(name: str, args: dict, attachment: dict | None = None) -> Result:
    if name == "analyze_attachment":
        if not attachment:
            return Result({"error": "no attachment"}, "There is no sheet attached to this conversation.")
        return analyze_attachment(attachment)
    fn = next(s[1] for s in SPECS if s[0] == name)
    kw = {ARGMAP.get(k, k): v for k, v in args.items()}
    return fn(**kw)


def schema_hint() -> str:
    return data.schema_text()


def city_in(text: str) -> str | None:
    t = text.lower()
    hits = [c for c, n in CITIES.items() if re.search(rf"\b({c}|{n.lower()})\b", t)]
    return hits[0] if len(hits) == 1 else None
