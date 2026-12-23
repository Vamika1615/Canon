"""Supplier negotiation assistant: find suppliers that are consistently dearer than the market for identical
products, recommend target rates, write the procurement team's brief, and measure the supplier's revised rates.

Identical means the matcher's SAME rule: the same canonical room and board in the same hotel, or the same
sightseeing Variant DNA group (inclusions, duration, access and cancellation all equal). A supplier's line is only
compared with other suppliers' offers that are at least as flexible to cancel, so a premium is never one that a
better cancellation policy explains.

For each line (one supplier offer):
- market = the median of the other suppliers' prices for that product (each supplier's cheapest qualifying offer);
- premium = price / market - 1; a line is overpriced when the premium is at least OVERPRICED;
- target = the market rate (the median, not the cheapest: a fair ask the supplier can accept);
- at stake = the supplier's last-90-day booking spend on the line x (1 - target / price).

No LLM writes or prices anything here: the brief is a template filled from these numbers.
Rounds: the supplier fills in the rate request CSV (Ref + Revised rate) and the reply is imported; each round is
kept in config.NEGOTIATIONS and measured against the price and target it answered.
"""
import csv
import io
import json
import statistics
import time
from collections import defaultdict
from datetime import timedelta
from functools import lru_cache

import polars as pl

from canon import city, config, service, store
from canon.data.booking_log import ANCHOR
from canon.ingest import layouts
from canon.ingest import sheet as sheet_reader
from canon.pricing.true_price import inr

OVERPRICED = 0.05            # 5% or more above the market median for the identical product
WINDOW_DAYS = 90
BOOKED = ("confirmed", "price_changed")
BOARD = {"BB": "Breakfast", "RO": "Room only", "HB": "Half board", "FB": "Full board", "AI": "All inclusive"}


def _cancel(days) -> str:
    return "Non-refundable" if days is None else f"Free cancellation until {days} days before"


# ------------------------------------------------------------------ products: groups of identical offers
@lru_cache(maxsize=4)
def _groups(cid: str) -> dict:
    """product key -> {kind, title, detail, offers: [{id, supplier, price, cancel_rank, cancel, as_listed}]}"""
    s = store.get()
    out = {}
    for hid, offs in s.offers_of.items():
        if service.city_of(hid) != cid:
            continue
        hotel = service.golden(hid)["name"]
        rooms = {r["room_id"]: r["name"] for r in s.rooms_of.get(hid, [])}
        for o in offs:
            k = f"{o['room_id']}|{o['board']}"
            g = out.setdefault(k, {"kind": "hotel", "product_id": hid, "title": hotel, "link": f"/hotels/{hid}", "product": "hotel",
                                   "detail": f"{rooms.get(o['room_id'], 'Room')} · {BOARD.get(o['board'], o['board'])}", "offers": []})
            raw = s.supplier_rooms.get(o["supplier_room_id"], {}).get("raw_name") or ""
            g["offers"].append({"id": o["offer_id"], "supplier": o["supplier_id"], "price": o["nightly"], "unit": "per night",
                                "cancel_rank": service.CANCEL_RANK(o["refundable_days"]), "cancel": _cancel(o["refundable_days"]),
                                "as_listed": f"{raw} {o['raw_rate'] or ''}".strip()})
    for aid, variants in s.variants_of.items():
        a = s.attractions.get(aid)
        if not a or a.get("city") != cid:
            continue
        for v in variants:
            g = out.setdefault(v["variant_id"], {"kind": "sightseeing", "product_id": aid, "title": a["name"], "detail": v["name"],
                                                 "link": f"/things-to-do?find={aid}", "product": "activity", "offers": []})
            for li in s.act_listings_of.get(v["variant_id"], []):
                g["offers"].append({"id": li["listing_id"], "supplier": li["supplier_id"], "price": li["price_pp"], "unit": "per person",
                                    "cancel_rank": 0, "cancel": v["dna"].get("cancel", ""), "as_listed": li["title"]})
    return out


@lru_cache(maxsize=4)
def _volume(cid: str) -> dict:
    """offer / listing id -> (bookings, spend) in the WINDOW_DAYS to ANCHOR."""
    log = store.get().log.filter((pl.col("ts") > ANCHOR - timedelta(days=WINDOW_DAYS)) & pl.col("outcome").is_in(list(BOOKED)))
    out: dict = defaultdict(lambda: [0, 0.0])
    for oid, lid, final in log.select(["offer_id", "listing_id", "final_price"]).iter_rows():
        for k in {oid, lid}:
            if k:
                out[k][0] += 1
                out[k][1] += final or 0.0
    return dict(out)


@lru_cache(maxsize=4)
def lines(cid: str = city.ID) -> dict:
    """supplier -> every comparable line: its price, the market for the identical product, premium and target."""
    vol = _volume(cid)
    out = defaultdict(list)
    for k, g in _groups(cid).items():
        for o in g["offers"]:
            peers: dict[str, float] = {}
            for p in g["offers"]:
                if p["supplier"] != o["supplier"] and p["cancel_rank"] >= o["cancel_rank"]:
                    peers[p["supplier"]] = min(peers.get(p["supplier"], p["price"]), p["price"])
            if not peers:
                continue
            market = statistics.median(peers.values())
            premium = o["price"] / market - 1
            n, spend = vol.get(o["id"], (0, 0.0))
            target = market if premium >= OVERPRICED else None
            out[o["supplier"]].append({
                "ref": o["id"], "key": k, "kind": g["kind"], "product_id": g["product_id"], "title": g["title"], "detail": g["detail"],
                "link": g["link"], "as_listed": o["as_listed"], "cancel": o["cancel"], "unit": o["unit"],
                "price": o["price"], "market": round(market, 2), "cheapest": min(peers.values()), "peers": len(peers),
                "premium": round(premium, 4), "overpriced": premium >= OVERPRICED, "target": target,
                "bookings": n, "spend": round(spend), "at_stake": round(spend * (1 - target / o["price"])) if target else 0,
                "product": g["product"]})
    return {s: sorted(v, key=lambda x: (-x["at_stake"], -x["premium"])) for s, v in out.items()}


def _honour(supplier: str, product: str) -> float:
    return service.promise(supplier, product).honour_rate


def _summary(sup: str, ls: list[dict], cid: str) -> dict:
    over = [x for x in ls if x["overpriced"]]
    honour = {p: _honour(sup, p) for p in {x["product"] for x in ls}}
    market_honour = {p: statistics.median(_honour(o, p) for o in service.SUPPLIERS if o != sup) for p in honour}
    rounds = history(cid, sup)
    return {
        "supplier_id": sup, "supplier": service.SUPPLIERS[sup],
        "compared": len(ls), "overpriced": len(over), "consistency": round(len(over) / len(ls), 3) if ls else 0,
        "median_premium": round(statistics.median(x["premium"] for x in over), 4) if over else 0,
        "median_premium_all": round(statistics.median(x["premium"] for x in ls), 4) if ls else 0,
        "hotels": len({x["product_id"] for x in over if x["kind"] == "hotel"}),
        "tours": len({x["product_id"] for x in over if x["kind"] == "sightseeing"}),
        "spend": sum(x["spend"] for x in over), "at_stake": sum(x["at_stake"] for x in over),
        "bookings": sum(x["bookings"] for x in over),
        "honour": {p: round(v, 3) for p, v in honour.items()}, "market_honour": {p: round(v, 3) for p, v in market_honour.items()},
        "rounds": len(rounds), "last_round": rounds[-1]["measure"] if rounds else None,
    }


def overview(cid: str = city.ID) -> dict:
    L = lines(cid)
    sups = sorted((_summary(s, ls, cid) for s, ls in L.items()), key=lambda x: -x["at_stake"])
    return {"city": cid, "window_days": WINDOW_DAYS, "as_of": ANCHOR.isoformat(), "overpriced_at": OVERPRICED,
            "suppliers": sups, "at_stake": sum(x["at_stake"] for x in sups),
            "source": "Synthetic supplier offers and a synthetic 180-day booking log. Values in INR."}


def detail(cid: str, sup: str) -> dict:
    L = lines(cid)
    if sup not in L:
        raise KeyError(sup)
    s = _summary(sup, L[sup], cid)
    return {**s, "city": cid, "window_days": WINDOW_DAYS, "overpriced_at": OVERPRICED, "brief": brief(cid, sup),
            "lines": [x for x in L[sup] if x["overpriced"]], "fair": [x for x in L[sup] if not x["overpriced"]][:20],
            "history": history(cid, sup)}


# ------------------------------------------------------------------ the brief and the rate request
def brief(cid: str, sup: str) -> str:
    """The procurement team's negotiation brief (Markdown). Internal: it names peer prices."""
    L = lines(cid)[sup]
    s = _summary(sup, L, cid)
    over = [x for x in L if x["overpriced"]]
    name, cname = s["supplier"], city.profile(cid).NAME
    rel = []
    for p, h in s["honour"].items():
        m = s["market_honour"][p]
        word = "more" if h > m + 0.01 else "less" if h < m - 0.01 else "about as"
        rel.append(f"{'hotel' if p == 'hotel' else 'sightseeing'} bookings: honours {h:.0%} vs {m:.0%} for the other suppliers ({word} reliable)")
    out = [f"# Negotiation brief: {name}, {cname}", "",
           f"Prepared by Canon for TBO procurement. Data as of {ANCHOR.isoformat()}; bookings from the last {WINDOW_DAYS} days. "
           "Suppliers and data are synthetic.", "", "## Finding", ""]
    if not over:
        out += [f"{name} is priced in line with the market: none of its {s['compared']} comparable products is "
                f"{OVERPRICED:.0%} or more above the other suppliers' median for the identical product. No renegotiation needed."]
        return "\n".join(out)
    out += [f"{name} is a median **{s['median_premium']:.0%} above market** on **{s['overpriced']} of {s['compared']}** products "
            f"that other suppliers sell identically ({s['consistency']:.0%} of the overlap): "
            f"{s['hotels']} hotels and {s['tours']} sightseeing products.",
            "",
            f"TBO spent {inr(s['spend'])} with {name} on these products in {WINDOW_DAYS} days ({s['bookings']} bookings). "
            f"At the target rates below that spend would have cost **{inr(s['at_stake'])} less**.", "",
            "Identical means the same room and board (or the same tour inclusions, duration and access), compared only with "
            "offers that are at least as flexible to cancel, so the premium is not explained by a better cancellation policy.", "",
            "## Reliability", "", *[f"- {r}" for r in rel], "",
            "If they are more reliable, part of the premium may be worth paying; the targets below still ask for the market rate.", "",
            "## Ask", "",
            f"Bring these {len(over)} rates to the market median (the target). Start with the products TBO books most.", "",
            "| # | Product | As they list it | Their rate | Market median | Cheapest peer | Target | Premium | Bookings | At stake |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for i, x in enumerate(over[:40], 1):
        out.append(f"| {i} | {x['title']} · {x['detail']} | {x['as_listed']} | {inr(x['price'])} | {inr(x['market'])} | {inr(x['cheapest'])} | "
                   f"{inr(x['target'])} | +{x['premium']:.0%} | {x['bookings']} | {inr(x['at_stake'])} |")
    if len(over) > 40:
        out.append(f"\n…and {len(over) - 40} more in the rate request file.")
    out += ["", "## Next step", "",
            f"Send {name} the rate request file (it shows their rate and the target, not other suppliers' prices). "
            "When they return it with the Revised rate column filled in, import it on Canon's Negotiate page to measure the improvement."]
    return "\n".join(out)


REQUEST_HEADERS = ["Ref", "Product", "Option", "Your listing", "Cancellation", "Unit", "Current rate (INR)", "Target rate (INR)",
                   "TBO bookings (90 days)", "Revised rate (INR)"]


def rate_request(cid: str, sup: str) -> str:
    """The CSV sent to the supplier: their rate and TBO's target per product. No peer prices."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([f"Rate review request from TBO for {service.SUPPLIERS[sup]} - {city.profile(cid).NAME} (SYNTHETIC)"])
    w.writerow(REQUEST_HEADERS)
    for x in (x for x in lines(cid)[sup] if x["overpriced"]):
        w.writerow([x["ref"], x["title"], x["detail"], x["as_listed"], x["cancel"], x["unit"], round(x["price"]), round(x["target"]),
                    x["bookings"], ""])
    return buf.getvalue()


# ------------------------------------------------------------------ the supplier's reply
def _path(cid: str, sup: str):
    return config.NEGOTIATIONS / f"{cid}_{sup}.json"


def history(cid: str, sup: str) -> list[dict]:
    p = _path(cid, sup)
    return json.loads(p.read_text()) if p.exists() else []


def import_reply(cid: str, sup: str, data: bytes, filename: str) -> dict:
    """Read a filled-in rate request (Ref + Revised rate), measure it against the price and target it answered, keep it."""
    by_ref = {x["ref"]: x for x in lines(cid).get(sup, [])}
    if not by_ref:
        raise layouts.SheetError(f"Nothing to negotiate with {service.SUPPLIERS.get(sup, sup)} in this city.")
    table = sheet_reader.read_table(data, filename)
    norm = lambda c: str(c or "").strip().lower()  # noqa: E731
    hi = next((i for i, r in enumerate(table[:10]) if "ref" in map(norm, r) and any("revised" in norm(c) for c in r)), None)
    if hi is None:
        raise layouts.SheetError("Couldn't find the Ref and Revised rate columns. Send back the rate request file with Revised rate filled in.")
    head = list(map(norm, table[hi]))
    i_ref, i_new = head.index("ref"), next(i for i, c in enumerate(head) if "revised" in c)
    got, unknown, blank = [], [], 0
    for r in table[hi + 1:]:
        ref = str(r[i_ref]).strip() if i_ref < len(r) else ""
        if not ref:
            continue
        if ref not in by_ref:
            unknown.append(ref)
            continue
        new = layouts.num(r[i_new]) if i_new < len(r) else None
        if new is None:
            blank += 1
            continue
        x = by_ref[ref]
        # each round answers the latest agreed rate for the line, else today's offer
        before = next((ln["after"] for rd in reversed(history(cid, sup)) for ln in rd["lines"] if ln["ref"] == ref), x["price"])
        got.append({"ref": ref, "title": x["title"], "detail": x["detail"], "before": before, "target": x["target"] or x["market"],
                    "after": float(new), "market": x["market"], "spend": x["spend"]})
    if not got:
        raise layouts.SheetError("No revised rates found: the Revised rate column is empty or the Refs don't match this supplier.")
    rnd = {"ts": time.strftime("%Y-%m-%d %H:%M"), "filename": filename, "lines": got, "unknown": unknown[:20], "blank": blank,
           "measure": measure(got)}
    rounds = history(cid, sup) + [rnd]
    config.NEGOTIATIONS.mkdir(parents=True, exist_ok=True)
    _path(cid, sup).write_text(json.dumps(rounds, indent=1))
    return rnd


def measure(got: list[dict]) -> dict:
    """How far the supplier came: rates cut, targets met, share of the ask achieved, and the 90-day saving it would bring."""
    ask = sum(max(g["before"] - g["target"], 0) for g in got)
    cut = sum(g["before"] - g["after"] for g in got)
    saving = sum(g["spend"] * (g["before"] - g["after"]) / g["before"] for g in got if g["before"])
    return {"answered": len(got), "cut": sum(1 for g in got if g["after"] < g["before"]),
            "met_target": sum(1 for g in got if g["after"] <= g["target"]),
            "raised": sum(1 for g in got if g["after"] > g["before"]),
            "avg_cut_pct": round(statistics.mean((g["before"] - g["after"]) / g["before"] for g in got), 4),
            "ask_achieved": round(cut / ask, 4) if ask else None,
            "still_above_market": sum(1 for g in got if g["after"] >= g["market"] * (1 + OVERPRICED)),
            "saving_90d": round(saving)}


def clear(cid: str, sup: str) -> None:
    _path(cid, sup).unlink(missing_ok=True)
