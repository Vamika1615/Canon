"""Things to do: the learned ranking for one client (market, party, hotel zone), with the reasons behind each place.

Reasons come from LightGBM's own per-feature contributions (pred_contrib), grouped into a few readable lines,
so every "why" is what the model actually used, not a story written afterwards.
"""
import json
from datetime import timedelta
from functools import lru_cache

import lightgbm as lgb
import numpy as np

from samesame import city, store
from samesame.data.booking_log import ANCHOR, MARKETS
from samesame.data.world import SUPPLIERS
from samesame.discover import features as F
from samesame.discover import model as M
from samesame.schemas import DiscoverItem, DiscoverListing, DiscoverMethod, DiscoverProduct, DiscoverModel, DiscoverReason, DiscoverResult, WhyChip

TOP = 10
PER_ATTRACTION_IN_TOP = 2
MARKET_NAMES = {"IN": "Indian", "TH": "Thai", "MY": "Malaysian", "SG": "Singaporean", "AE": "UAE", "GB": "British",
                "AU": "Australian", "CN": "Chinese"}
PARTY_NAMES = {"family": "families", "couple": "couples", "friends": "groups of friends", "solo": "solo travellers"}
METHOD_LABELS = {"canon": "Canon (learned ranking)", "cheapest_first": "Cheapest first", "most_booked": "Most booked",
                 "best_rated": "Best rated"}
# feature -> reason group
GROUP = {"demand": "demand", "attraction_demand": "demand", "market_demand": "market", "party_lift": "party", "party": "party",
         "rating": "rating", "log_reviews": "rating", "log_price": "price", "price_vs_attraction": "price", "hours": "day",
         "long_day": "day", "pickup": "pickup", "meals": "extras", "premium": "extras", "evening": "extras", "log_km": "distance",
         "honour": "promise", "category": "kind"}
KIND = {"demand": "popularity", "market": "popularity", "party": "relevance", "rating": "content", "price": "price", "day": "relevance",
        "pickup": "relevance", "extras": "relevance", "distance": "relevance", "promise": "promise", "kind": "relevance"}


@lru_cache
def _booster() -> lgb.Booster:
    return lgb.Booster(model_file=str(M.MODEL_PATH))


@lru_cache
def _report() -> dict:
    return json.loads(M.REPORT_PATH.read_text(encoding="utf-8"))


@lru_cache
def _base(cid: str = city.ID):
    """One city's rankable products and its booking counts over the serving window."""
    s = store.get()
    prods, sess = F.of_city(F.products(s), F.sessions(), cid)
    st = F.window_stats(sess, s, ANCHOR - timedelta(days=M.SERVE_DAYS), ANCHOR + timedelta(days=1))
    return prods, st


def _label(group: str, p: dict, ctx: dict, st: dict, positive: bool) -> str:
    b = st["product"].get(p["product_id"], 0)
    if group == "demand":
        return f"Booked {b}× in the last 60 days" if b else "Part of a top-selling attraction"
    if group == "market":
        return f"Popular with {MARKET_NAMES.get(ctx['market'], ctx['market'])} agents" if positive else \
            f"Rarely booked by {MARKET_NAMES.get(ctx['market'], ctx['market'])} agents"
    if group == "party":
        return f"Popular with {PARTY_NAMES[ctx['party']]}" if positive else f"Less chosen by {PARTY_NAMES[ctx['party']]}"
    if group == "rating":
        return f"Rated {p['rating']:.1f} ({p['reviews']:,} reviews)"
    if group == "price":
        return f"Good value at ₹{p['price_pp']:,.0f} pp" if positive else f"Pricey at ₹{p['price_pp']:,.0f} pp"
    if group == "day":
        h = p["hours"]
        return "Duration not stated" if h is None else f"{h:g} h fits the day" if positive else f"Long day ({h:g} h)"
    if group == "pickup":
        return "Hotel pickup included" if p["pickup"] else "No hotel pickup"
    if group == "extras":
        bits = [x for x, on in (("evening", p["evening"]), ("meal included", p["meals"]), ("VIP / private", p["premium"])) if on]
        return (", ".join(bits) or "Standard experience").capitalize()
    if group == "distance":
        zone = next(z[1] for z in city.all_zones() if z[0] == ctx["zone"])
        km = F.km_from(ctx["zone"], p)
        if positive:
            return f"{km:.0f} km from {zone}"
        return f"{km:.0f} km from {zone}, hotel pickup included" if p["pickup"] else f"{km:.0f} km from {zone}: a long drive"
    if group == "promise":
        return f"{SUPPLIERS[p['supplier_id']]} {p['honour']:.0%} honoured"
    return p["category"].capitalize()


def _diversify(order: list[int], prods: list[dict]) -> list[int]:
    """At most PER_ATTRACTION_IN_TOP products of one attraction in the top TOP; the rest keep their order below."""
    top, rest, count = [], [], {}
    for i in order:
        a = prods[i]["attraction_id"]
        if len(top) < TOP and count.get(a, 0) < PER_ATTRACTION_IN_TOP:
            top.append(i)
            count[a] = count.get(a, 0) + 1
        else:
            rest.append(i)
    return top + rest


def model_card(cid: str | None = None) -> DiscoverModel:
    """The ranker's report card; `products` is one city's count when a city is given (the model ranks one city at a time)."""
    r = _report()
    return DiscoverModel(
        methods=[DiscoverMethod(method=k, label=METHOD_LABELS[k], **v) for k, v in r["overall"].items()],
        by_party=r["by_party"], importance=r["importance"], train_sessions=r["train_sessions"], test_sessions=r["test_sessions"],
        products=r.get("products_by_city", {}).get(cid, r["products"]) if cid else r["products"],
        note=("Scored on later sessions the model never saw. The sessions are synthetic: this shows the method learns what "
              "drives bookings from noisy logs, not what real agents prefer."))


def things_to_do(market: str = "IN", party: str = "family", zone: str | None = None, sort: str = "canon",
                 city_id: str | None = None) -> DiscoverResult:
    """The ranked list for a client staying in `zone` (or the city's demo zone). A zone belongs to one city."""
    if party not in F.PARTIES:
        raise ValueError(f"party must be one of {F.PARTIES}")
    cid = city.zone_city(zone) if zone else (city_id or city.ID)
    if cid is None or cid not in city.CITY_IDS or (city_id and city_id != cid):
        raise ValueError("unknown zone")
    zone = zone or city.profile(cid).DEMO_ZONE
    if market not in MARKET_NAMES:
        raise ValueError("unknown market")
    prods, st = _base(cid)
    ctx = {"market": market, "party": party, "zone": zone}
    X = F.matrix(prods, st, market, party, zone)
    booster = _booster()
    score = booster.predict(X)
    contrib = booster.predict(X, pred_contrib=True)[:, :-1]          # last column is the bias
    price = np.array([p["price_pp"] for p in prods])
    price_order = list(np.lexsort((np.arange(len(prods)), price)))
    price_rank = {int(i): k + 1 for k, i in enumerate(price_order)}
    if sort == "cheapest_first":
        order = price_order
    elif sort == "most_booked":
        order = list(np.lexsort((np.arange(len(prods)), -X[:, F.FEATURES.index("demand")])))
    else:
        sort = "canon"
        order = _diversify(list(np.lexsort((np.arange(len(prods)), -score))), prods)
    s = store.get()
    from samesame.service import _img
    items = []
    for rank, i in enumerate(order, 1):
        p = prods[int(i)]
        groups: dict[str, float] = {}
        for f, c in zip(F.FEATURES, contrib[i]):
            groups[GROUP[f]] = groups.get(GROUP[f], 0.0) + float(c)
        reasons = [DiscoverReason(key=g, label=_label(g, p, ctx, st, c > 0), contribution=round(c, 3))
                   for g, c in sorted(groups.items(), key=lambda kv: -abs(kv[1]))]
        why = [WhyChip(label=r.label, kind=KIND[r.key]) for r in sorted(reasons, key=lambda r: -r.contribution) if r.contribution > 0.05][:3]
        worst = min(reasons, key=lambda r: r.contribution)
        if worst.contribution < -0.15 and not (worst.key == "distance" and p["pickup"]):
            why.append(WhyChip(label=worst.label, kind="warning"))
        img = next((s.images_of[l][0] for l in p["listings"] if s.images_of.get(l)), None)
        items.append(DiscoverItem(rank=rank, product_id=p["product_id"], attraction_id=p["attraction_id"], attraction=p["attraction"],
                                  name=p["name"], category=p["category"], price_pp=p["price_pp"], rating=round(p["rating"], 2),
                                  reviews=p["reviews"], hours=p["hours"], bookings_60d=st["product"].get(p["product_id"], 0),
                                  suppliers=[SUPPLIERS[x] for x in p["suppliers"]], listings=len(p["listings"]),
                                  distance_km=round(F.km_from(zone, p), 1), pickup=p["pickup"], score=round(float(score[i]), 3),
                                  price_rank=price_rank[int(i)], moved=price_rank[int(i)] - rank, why=why, reasons=reasons,
                                  image=_img(img["path"]) if img else None))
    return DiscoverResult(market=market, party=party, zone=zone, sort=sort, items=items, parties=F.PARTIES,
                          zones=[{"id": z[0], "name": z[1]} for z in city.profile(cid).ZONES], markets=[m for m, _ in MARKETS],
                          diversity_note=f"At most {PER_ATTRACTION_IN_TOP} products per attraction in the top {TOP}, so the list isn't five safaris in a row.",
                          model=model_card(cid))


DNA_LABELS = [("pickup", "Pickup"), ("meals", "Meals"), ("access", "Access"), ("option", "Option"), ("group", "Group"),
              ("slot", "Departure"), ("duration", "Duration"), ("cancel", "Cancellation"), ("language", "Guide")]
DNA_HIDE = {"pickup": "No transfer", "meals": "No meals", "access": "Standard"}


def product(product_id: str) -> DiscoverProduct:
    """One product: the supplier listings Canon merged into it, cheapest first."""
    from samesame import service
    from samesame.service import _img
    s = store.get()
    members = s.act_listings_of.get(product_id)
    if not members:
        raise ValueError(f"unknown product {product_id!r}")
    aid = members[0].get("attraction_id") or next(a for a, vs in s.variants_of.items() if any(v["variant_id"] == product_id for v in vs))
    v = next(v for v in s.variants_of[aid] if v["variant_id"] == product_id)
    att = s.attractions[aid]
    lo = min(m["price_pp"] for m in members)
    rows = [DiscoverListing(listing_id=m["listing_id"], supplier=SUPPLIERS[m["supplier_id"]], title=m["title"], description=m["description"],
                            price_pp=m["price_pp"], rating=m.get("rating"), reviews=m.get("reviews"),
                            honour_rate=service.promise(m["supplier_id"], "activity").honour_rate, cheapest=m["price_pp"] == lo)
            for m in sorted(members, key=lambda m: (m["price_pp"], m["listing_id"]))]
    dna = [{"label": lab, "value": v["dna"][k]} for k, lab in DNA_LABELS if v["dna"].get(k) and DNA_HIDE.get(k) != v["dna"][k]
           and not (k == "option" and v["dna"][k] == v["dna"].get("group"))]
    img = next((s.images_of[m["listing_id"]][0] for m in members if s.images_of.get(m["listing_id"])), None)
    return DiscoverProduct(product_id=product_id, attraction=att["name"], name=v["name"], about=s.descriptions.get(aid), dna=dna, hours=v["hours"],
                           listings=rows, price_from=lo, price_to=max(m["price_pp"] for m in members),
                           other_variants=[{"product_id": x["variant_id"], "name": x["name"]} for x in s.variants_of[aid] if x["variant_id"] != product_id],
                           image=_img(img["path"]) if img else None, sheet_offers=_sheet_offers(product_id))


def _sheet_offers(product_id: str) -> list[dict]:
    from samesame.catalogue import tour_imports
    try:
        return tour_imports.sheet_offers(product_id)
    except Exception:          # imports are optional; a broken import must not break the Tours page
        return []
