"""Features for ranking sightseeing products for one client.

A product is one Variant DNA group from the catalogue (the same tour merged across suppliers), so its demand is the
sum of every supplier's bookings of it: ranking on raw supplier listings would split a top seller into small pieces.
Demand features come only from sessions inside a time window that ends before the sessions being ranked.
"""
from datetime import date

import numpy as np
import polars as pl

from samesame import city, config
from samesame.data import world
from samesame.pricing import promise as promise_model
from samesame.ranking.score import haversine_m

FEATURES = ["demand", "attraction_demand", "market_demand", "party_lift", "rating", "log_reviews", "log_price",
            "price_vs_attraction", "hours", "long_day", "pickup", "meals", "premium", "evening", "log_km", "honour",
            "party", "category"]
CATEGORICAL = ["party", "category"]
PARTIES = ["family", "couple", "friends", "solo"]
CATEGORIES = ["fixed", "park", "observation", "museum", "daytrip", "tour", "show", "cruise", "temple"]
LEAD_DAYS = 21
PRIOR_REVIEWS = 200          # a 5.0 with 10 reviews is pulled towards the catalogue mean
PRIOR_RATING = 4.4
PARTY_PRIOR = 20             # pseudo-bookings that pull a product's party mix towards its overall share


def sessions() -> pl.DataFrame:
    return pl.read_parquet(config.BUILD / "discovery_sessions.parquet")


def _flag(d: dict, *words) -> bool:
    text = " ".join(str(x) for x in d.values()).lower()
    return any(w in text for w in words)


def products(s) -> list[dict]:
    """Every rankable product: one row per Variant DNA group. Groups still in review (ambiguous) are left out."""
    bucket = world.lead_bucket(LEAD_DAYS)[0]
    out = []
    for aid in sorted(s.variants_of):
        a = s.attractions[aid]
        for v in sorted(s.variants_of[aid], key=lambda v: v["variant_id"]):
            ms = s.act_listings_of.get(v["variant_id"], [])
            if not ms or v["ambiguous"]:
                continue
            cheapest = min(ms, key=lambda m: m["price_pp"])
            reviews = sum(m["reviews"] for m in ms)
            honour = promise_model.summarise(s.promise[(cheapest["supplier_id"], "activity", bucket)])["honour_rate"]
            d = v["dna"]
            out.append({"product_id": v["variant_id"], "attraction_id": aid, "attraction": a["name"], "category": a["category"],
                        "name": v["name"], "tags": v["tags"], "hours": v["hours"], "price_pp": cheapest["price_pp"],
                        "supplier_id": cheapest["supplier_id"], "suppliers": sorted({m["supplier_id"] for m in ms}),
                        "listings": [m["listing_id"] for m in ms], "rating": sum(m["rating"] * m["reviews"] for m in ms) / reviews,
                        "reviews": reviews, "honour": honour, "lat": a["lat"], "lng": a["lng"],
                        "city": a.get("city") or city.of_point(a["lat"], a["lng"]),
                        "pickup": "pickup" in v["tags"], "meals": d.get("meals", "No meals") != "No meals",
                        "premium": _flag({"a": d.get("access", ""), "o": d.get("option", "")}, "vip", "private"),
                        "evening": _flag(d, "sunset", "evening", "dinner")})
    return out


def of_city(prods: list[dict], sess: pl.DataFrame, cid: str) -> tuple[list[dict], pl.DataFrame]:
    """One city's products and browsing sessions: a client in Paris is never offered a Dubai tour."""
    zones = [z[0] for z in city.all_zones() if z[4] == cid]
    return [p for p in prods if p["city"] == cid], sess.filter(pl.col("zone").is_in(zones))


def _zone(zone: str) -> tuple:
    return next(x for x in city.all_zones() if x[0] == zone)


def window_stats(sess: pl.DataFrame, s, start: date, end: date) -> dict:
    """Booking counts per product inside [start, end): overall, by market and by party (a top seller is the sum of
    its suppliers' bookings, read through the catalogue's Variant DNA groups)."""
    w = sess.filter((pl.col("ts") >= start) & (pl.col("ts") < end) & pl.col("booked_listing_id").is_not_null())
    st = {"n": 0, "product": {}, "attraction": {}, "market": {}, "party": {}, "party_total": {}}
    aid_of = {v["variant_id"]: a for a, vs in s.variants_of.items() for v in vs}
    for r in w.iter_rows(named=True):
        pid = s.variant_of.get(r["booked_listing_id"])
        if pid is None:
            continue
        aid = aid_of[pid]
        st["n"] += 1
        st["product"][pid] = st["product"].get(pid, 0) + 1
        st["attraction"][aid] = st["attraction"].get(aid, 0) + 1
        st["market"][(r["source_market"], pid)] = st["market"].get((r["source_market"], pid), 0) + 1
        st["party"][(r["party"], pid)] = st["party"].get((r["party"], pid), 0) + 1
        st["party_total"][r["party"]] = st["party_total"].get(r["party"], 0) + 1
    return st


def matrix(prods: list[dict], st: dict, market: str, party: str, zone: str) -> np.ndarray:
    """Feature rows (len(prods) x len(FEATURES)) for one client context."""
    z = _zone(zone)
    med = {}
    for p in prods:
        med.setdefault(p["attraction_id"], []).append(p["price_pp"])
    n_prod = max(len(prods), 1)
    pt = st["party_total"].get(party, 0)
    rows = []
    for p in prods:
        b = st["product"].get(p["product_id"], 0)
        share = (b + 1) / (st["n"] + n_prod)
        party_rate = (st["party"].get((party, p["product_id"]), 0) + PARTY_PRIOR * share) / (pt + PARTY_PRIOR)
        km = haversine_m(z[2], z[3], p["lat"], p["lng"]) / 1000
        rows.append([np.log1p(b), np.log1p(st["attraction"].get(p["attraction_id"], 0)),
                     np.log1p(st["market"].get((market, p["product_id"]), 0)), np.log(party_rate / share),
                     (p["rating"] * p["reviews"] + PRIOR_RATING * PRIOR_REVIEWS) / (p["reviews"] + PRIOR_REVIEWS),
                     np.log1p(p["reviews"]), np.log(p["price_pp"]), p["price_pp"] / float(np.median(med[p["attraction_id"]])),
                     p["hours"] if p["hours"] is not None else np.nan, float((p["hours"] or 0) > 6), float(p["pickup"]),
                     float(p["meals"]), float(p["premium"]), float(p["evening"]), np.log1p(km), p["honour"],
                     PARTIES.index(party), CATEGORIES.index(p["category"]) if p["category"] in CATEGORIES else len(CATEGORIES)])
    return np.array(rows, dtype=float)


def km_from(zone: str, p: dict) -> float:
    z = _zone(zone)
    return haversine_m(z[2], z[3], p["lat"], p["lng"]) / 1000
