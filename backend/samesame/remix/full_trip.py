"""Full trip bundles: hotel + airport cars + the city's must-do activities + a transfer for every leg, sold as one trip.

Must-do is read from bookings, never from a hand-made list: an attraction is a must-do when it is at least
MUST_DO_SHARE of the city's sightseeing bookings for this kind of party. In Dubai that's Desert Safari, Global
Village, Burj Khalifa...; fed Paris sheets, the same rule surfaces the Eiffel Tower.

Which product of each attraction: the learned sightseeing ranker's top pick for this client (party, market, hotel zone).
Days: arrival day, then full days packed with must-dos (DAY_HOURS each, activity + transfers), then departure day.

Price, the same rule as every bundle:
- Booked separately = hotel True Price + every activity and car at its listed price + friction per extra booking.
- TBO's cost = the same parts at their listed prices (the hotel's cancellation risk is TBO's to pool, as in trip.py).
- The agent keeps agent_share of the gap, TBO keeps the rest. Guardrails: agent saving, TBO margin, Promise.
Promise: each part is secured if its supplier, or another supplier selling the identical part, honours it.
"""
from dataclasses import asdict
from datetime import timedelta
from functools import lru_cache

from samesame import city, config, service, store
from samesame.discover import features as F
from samesame.discover import service as D
from samesame.pricing import true_price as tp
import time
import uuid

from samesame.remix import approvals as A
from samesame.remix import engine as E
from samesame.remix import trip as T

MUST_DO_SHARE = 0.05       # at least 1 in 20 of the city's sightseeing bookings
DAY_HOURS = 9.0            # a full sightseeing day, transfers included
MAX_PER_DAY = 2
FRICTION = config.FAILOVER_FRICTION_INR
NIGHTS = (2, 3, 4, 5, 6, 7)


def hotels(cid: str = city.ID) -> list[dict]:
    """The city's searchable hotels; `default` marks the one the page opens on (the city's demo hotel)."""
    from rapidfuzz import fuzz
    out = []
    for h in service.candidates(cid):
        g = service.golden(h)
        out.append({"hotel_id": h, "name": g["name"], "star": g["star"], "zone": T.hotel_zone(h), "default": False})
    if out:
        want = service.norm(city.profile(cid).DEMO_HOTEL_NAME)
        max(out, key=lambda x: fuzz.token_sort_ratio(service.norm(x["name"]), want))["default"] = True
    return sorted(out, key=lambda x: x["name"])


@lru_cache(maxsize=16)
def must_dos(party: str, cid: str = city.ID) -> list[dict]:
    """Attractions by their share of the city's sightseeing bookings for this party; must-do above MUST_DO_SHARE."""
    _, st = D._base(cid)
    aid_of = {v["variant_id"]: a for a, vs in store.get().variants_of.items() for v in vs}
    counts: dict[str, int] = {}
    for (p, pid), c in st["party"].items():
        if p == party and pid in aid_of:
            counts[aid_of[pid]] = counts.get(aid_of[pid], 0) + c
    n = sum(counts.values()) or 1
    attr = store.get().attractions
    return [{"attraction_id": a, "attraction": attr[a]["name"], "share": round(c / n, 4), "must_do": c / n >= MUST_DO_SHARE}
            for a, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


@lru_cache(maxsize=1)
def _reports() -> tuple[dict, dict]:
    import json
    read = lambda n: json.loads((config.BUILD / n).read_text()) if (config.BUILD / n).exists() else {}
    return read("discover.json"), read("promise.json")


def _basis(cid: str, party: str, market: str, zone_name: str, picked: int, skipped: list, s) -> list[dict]:
    """How this trip was put together, step by step, with the evidence behind each step. Learned models, no LLM."""
    disc, prom = _reports()
    _, st = D._base(cid)
    n = sum(c for (p, _), c in st["party"].items() if p == party)
    ov = disc.get("overall", {})
    lift = (ov["canon"]["hit_at_3"] / ov["most_booked"]["hit_at_3"] - 1) if ov.get("canon") and ov.get("most_booked") else None
    name = city.profile(cid).NAME
    return [
        {"step": "Must-dos", "how": "booking share",
         "text": f"Read from {n:,} {name} sightseeing bookings by {party} travellers in the last 60 days: any sight with "
                 f"at least {MUST_DO_SHARE:.0%} of them is a must-do. No hand-made list."},
        {"step": "Which tour of each sight", "how": "LightGBM LambdaRank",
         "text": f"The sightseeing ranker picks the product a {party} party from {market} staying in {zone_name} is most likely to book"
                 + (f"; on held-out sessions it puts the booked tour in the top 3 {lift:.0%} more often than most-booked-first." if lift else ".")},
        {"step": "Days", "how": "packing by hours",
         "text": f"{picked} sights packed into full days of up to {DAY_HOURS:g} hours, transfers included, at most {MAX_PER_DAY} a day"
                 + (f"; {len(skipped)} didn't fit." if skipped else ".")},
        {"step": "Price", "how": "guardrails",
         "text": f"The agent keeps {s.agent_share:.0%} of what bundling saves. It's sold only if the agent saves at least {s.min_saving:.0%} "
                 f"and TBO's margin is at least {s.min_margin:.0%}."},
        {"step": "Will it hold", "how": prom.get("model", "Promise model").split(" (")[0],
         "text": f"Each part's chance of being honoured is learned from {prom.get('attempts', 0):,} booking attempts; a twin from another "
                 f"supplier counts as a backup. The trip needs {s.min_promise:.0%} overall."},
    ]


def _secure(honours: list[float]) -> float:
    """The part goes ahead if any supplier of the identical part honours it (failover, as the sandbox router does)."""
    miss = 1.0
    for h in honours:
        miss *= 1 - h
    return 1 - miss


def _transfer(zone: str, aid: str, direction: str, pax: int) -> dict | None:
    """Cheapest bundleable car for the party between the hotel's zone and the attraction, with its twins' honour rates."""
    fits = [c for c in store.get().components.values()
            if c["role"] == "transfer" and c["zone_id"] == zone and c["attraction_id"] == aid and c["direction"] == direction
            and c["max_pax"] >= pax and c["bundleable"]]
    if not fits:
        return None
    best = min(fits, key=lambda c: (c["price"], c["component_id"]))
    sups = {c["supplier_id"] for c in fits}
    return {"kind": "transfer", "title": best["title"], "supplier": service.SUPPLIERS[best["supplier_id"]],
            "price": float(best["price"]), "separate": float(best["price"]), "cancel": best["cancel"],
            "minutes": int(best["travel_min"] or 30),
            "secure": _secure([service.promise(x, "transfer").honour_rate for x in sups])}


def _activity(p: dict, item, pax: int) -> dict:
    hon = [service.promise(x, "activity").honour_rate for x in p["suppliers"]]
    return {"kind": "activity", "attraction_id": p["attraction_id"], "product_id": p["product_id"], "title": p["attraction"],
            "option": p["name"], "supplier": service.SUPPLIERS[p["supplier_id"]], "suppliers": [service.SUPPLIERS[x] for x in p["suppliers"]],
            "price": round(p["price_pp"] * pax, 2), "separate": round(p["price_pp"] * pax, 2), "hours": p["hours"],
            "pickup": p["pickup"], "rating": round(item.rating, 2), "image": item.image.model_dump(mode="json") if item.image else None,
            "cancel": "Free cancellation" if "free_cancel" in p["tags"] else "Non-refundable", "secure": _secure(hon)}


def _plan(hid: str, nights: int = 3, party: str = "family", market: str = "IN", add: tuple = (), drop: tuple = ()) -> dict:
    if party not in F.PARTIES:
        raise ValueError(f"party must be one of {F.PARTIES}")
    if nights not in NIGHTS:
        raise ValueError(f"nights must be one of {NIGHTS}")
    cid = service.city_of(hid) if hid in store.get().listings_of else None
    if cid is None or hid not in set(service.candidates(cid)):
        raise KeyError(hid)
    zone = T.hotel_zone(hid)
    s = E.with_zone(E.Settings(), zone)
    pax = service.PARAMS.adults + service.PARAMS.children

    # Hotel: the best offer on True Price, for the nights asked (the nightly rate × nights).
    offers = service.priced_offers(hid)
    hotel = min(offers, key=lambda o: (o.true_price.total, o.offer_id))
    f = nights / service.PARAMS.nights
    terms = {t.key: t.amount for t in hotel.true_price.terms}
    h_sep = hotel.true_price.total * f
    h_cost = (hotel.true_price.total - terms.get("cancel_risk", 0.0)) * f
    pool = [service._bookable(o) for o in store.get().offers_of[hid]]
    me = next(b for b in pool if b.offer_id == hotel.offer_id)
    h_twins = [service.NAME_TO_ID[t.supplier] for t in service.sandbox.same_twins(me, pool)]
    h_secure = _secure([service.promise(x, "hotel").honour_rate for x in [hotel.supplier_id, *h_twins]])
    hotel_part = {"kind": "hotel", "title": service.golden(hid)["name"], "option": f"{hotel.room_name} · {hotel.board}",
                  "supplier": hotel.supplier, "price": round(h_cost, 2), "separate": round(h_sep, 2), "cancel": hotel.cancel_text,
                  "secure": h_secure, "nights": nights}

    # Airport cars: the same pick as the connected trip.
    arr, dep = T._airport_part(zone, "from", 14 * 60, s), T._airport_part(zone, "to", 10 * 60, s)
    cars = []
    for x, label in ((arr, "Airport to hotel"), (dep, "Hotel to airport")):
        if x:
            cars.append({"kind": "airport", "title": label, "option": x[0].title, "supplier": service.SUPPLIERS[x[0].supplier_id],
                         "price": round(x[1]["cost"], 2), "separate": round(x[1]["parts"][0]["true_price"].total, 2),
                         "cancel": x[0].cancel, "secure": x[1]["p_all"]})

    # Activities: the ranker's top product per attraction for this client, must-dos first.
    ranked = D.things_to_do(market=market, party=party, zone=zone).items
    prods = {p["product_id"]: p for p in D._base(cid)[0]}
    top: dict[str, tuple] = {}
    rank_of: dict[str, int] = {}                  # the attraction's place in the ranker's list for this client
    for it in ranked:
        top.setdefault(it.attraction_id, (prods[it.product_id], it))
        rank_of.setdefault(it.attraction_id, len(rank_of) + 1)
    md = must_dos(party, cid)
    share = {m["attraction_id"]: m for m in md}
    order = [m["attraction_id"] for m in md if m["must_do"] and m["attraction_id"] not in drop]
    order = [a for a in add if a in top and a not in drop] + [a for a in order if a not in add]

    days_free = max(nights - 1, 1)
    days: list[list[dict]] = [[] for _ in range(days_free)]
    used = [0.0] * days_free
    skipped = []
    for aid in order:
        if aid not in top:
            continue
        p, it = top[aid]
        act = _activity(p, it, pax)
        legs = [] if p["pickup"] else [_transfer(zone, aid, "to", pax), _transfer(zone, aid, "from", pax)]
        legs = [x for x in legs if x]
        need = (p["hours"] or 3) + sum(x["minutes"] for x in legs) / 60
        slot = next((i for i in range(days_free) if len(days[i]) < MAX_PER_DAY and used[i] + need <= DAY_HOURS), None)
        if slot is None:
            skipped.append({"attraction_id": aid, "attraction": p["attraction"], "reason": "no room left in the days you have"})
            continue
        act["must_do"] = share.get(aid, {}).get("must_do", False)
        act["share"] = share.get(aid, {}).get("share", 0.0)
        act["own_way"] = not p["pickup"] and not legs
        days[slot].append({"activity": act, "out": legs[0] if legs else None, "back": legs[1] if len(legs) > 1 else None})
        used[slot] += need

    # Price it.
    parts = [hotel_part, *cars] + [x for d in days for e in d for x in (e["activity"], e["out"], e["back"]) if x]
    cost = sum(x["price"] for x in parts)
    separate = sum(x["separate"] for x in parts) + FRICTION * (len(parts) - 1)
    gap = separate - cost
    sell = cost + (1 - s.agent_share) * gap if gap > 0 else separate
    saving_inr = separate - sell
    saving, margin = saving_inr / separate, (sell - cost) / sell
    promise = 1.0
    for x in parts:
        promise *= x["secure"]
    blocks = []
    if gap <= 0:
        blocks.append(f"booking the pieces separately is cheaper by {tp.inr(-gap)}")
    else:
        if saving < s.min_saving:
            blocks.append(f"agent saves {saving:.1%}, below the {s.min_saving:.0%} guardrail")
        if margin < s.min_margin:
            blocks.append(f"TBO margin {margin:.1%}, below the {s.min_margin:.0%} guardrail")
    if promise < s.min_promise:
        blocks.append(f"Trip Promise {promise:.1%}, below the {s.min_promise:.0%} guardrail")

    checkin = service.CHECKIN
    day_out = [{"day": 1, "date": str(checkin), "label": "Arrive", "items": [c for c in cars if c["title"] == "Airport to hotel"] + [hotel_part]}]
    for i, d in enumerate(days):
        day_out.append({"day": i + 2, "date": str(checkin + timedelta(days=i + 1)), "label": "Free day" if not d else "Sightseeing", "stops": d})
    day_out.append({"day": nights + 1, "date": str(checkin + timedelta(days=nights)), "label": "Depart",
                    "items": [c for c in cars if c["title"] == "Hotel to airport"]})
    chosen = {e["activity"]["attraction_id"] for d in days for e in d}
    # "Add to the trip": in the ranker's order for this client (party, market, hotel area), not raw popularity
    more = sorted(({**m, "price_pp": top[m["attraction_id"]][0]["price_pp"], "option": top[m["attraction_id"]][0]["name"],
                    "rank": rank_of[m["attraction_id"]]} for m in md if m["attraction_id"] in top and m["attraction_id"] not in chosen),
                  key=lambda x: x["rank"])[:10]
    zone_name = dict((z[0], z[1]) for z in city.all_zones())[zone]
    basis = _basis(cid, party, market, zone_name, len(chosen), skipped, s)
    return {"hotel_id": hid, "hotel": hotel_part["title"], "zone": zone, "zone_name": zone_name, "city": cid, "basis": basis,
            "nights": nights, "party": party, "market": market, "pax": pax, "days": day_out, "skipped": skipped, "more": more,
            "status": "blocked" if blocks else "ready", "reasons": blocks or ["passes every guardrail"],
            "bookings": len(parts), "tbo_cost": round(cost, 2), "separate": round(separate, 2), "friction": FRICTION * (len(parts) - 1),
            "sell": round(sell, 2), "agent_saving": round(saving, 4), "agent_saving_inr": round(saving_inr, 2),
            "margin": round(margin, 4), "margin_inr": round(sell - cost, 2), "promise": round(promise, 4),
            "must_do_rule": f"At least {MUST_DO_SHARE:.0%} of {city.profile(cid).NAME}'s sightseeing bookings by {party} travellers",
            "settings": asdict(s)}


# ------------------------------------------------------------------ approval
# Trips go in the same append-only log as tour bundles (approvals.py), keyed by a trip id. The snapshot is what the
# approver saw; if a rebuild changes the parts or the numbers, the approval lapses and the trip waits again.
def trip_id(r: dict) -> str:
    acts = sorted(e["activity"]["attraction_id"] for d in r["days"] for e in d.get("stops", []))
    return f"trip:{r['hotel_id']}:{r['nights']}n:{r['party']}:{'+'.join(acts) or 'none'}"


def snapshot(r: dict) -> dict:
    parts = [f"{x['kind']}|{x['title']}|{x['supplier']}" for d in r["days"] for x in d.get("items", [])]
    parts += [f"{x['kind']}|{x['title']}|{x['supplier']}" for d in r["days"] for e in d.get("stops", []) for x in (e["activity"], e["out"], e["back"]) if x]
    return {"recipe": parts, "sell": r["sell"], "margin": r["margin"], "promise": r["promise"]}


def plan(hid: str, nights: int = 3, party: str = "family", market: str = "IN", add: tuple = (), drop: tuple = ()) -> dict:
    r = _plan(hid, nights, party, market, add, drop)
    r["trip_id"] = trip_id(r)
    d = A.state().get(r["trip_id"])
    live = d is not None and d.get("snapshot") == snapshot(r)
    r["decision"] = {"decision": d["decision"], "audit_id": d["audit_id"], "ts": d["ts"], "approver": d["approver"]} if live else None
    r["decision_stale"] = d is not None and not live
    return r


def decide(hid: str, nights: int, party: str, market: str, add: tuple, drop: tuple, decision: str, approver: str = "product team") -> dict:
    if decision not in ("approve", "reject"):
        raise ValueError("decision must be approve or reject")
    r = plan(hid, nights, party, market, add, drop)
    if decision == "approve" and r["status"] != "ready":
        raise ValueError("only a trip that passes every guardrail can be approved: " + "; ".join(r["reasons"]))
    row = {"audit_id": uuid.uuid4().hex[:12], "action": "decide", "variant_id": r["trip_id"], "decision": decision, "approver": approver,
           "note": f"{r['hotel']}, {nights} nights, {party}", "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "snapshot": snapshot(r)}
    A._append(row)
    return row
