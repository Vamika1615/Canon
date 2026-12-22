"""Agents browsing "Things to do in Dubai" (synthetic, disclosed in DATA.md): who browsed, for which client, and what they booked.

Each session is one agent planning one client's day out: the agent's market, the party (family, couple, friends,
solo), the zone the client stays in, and the one tour they booked (or none). The choice is drawn from a hidden
utility: how much of a must-see the attraction is (FAME), how well the product fits the party (PARTY_TASTE, tags,
day length), price, rating and travel time, plus noise. The ranking model (discover/model.py) never reads this
file's parameters; it only sees the sessions and the catalogue, the way a platform sees its own logs.

So the ranking numbers check that the method recovers what drives bookings from noisy logs. They do not show
what real agents prefer; that needs TBO's own logs.
"""
from datetime import timedelta

import numpy as np

from samesame import city
from samesame.data.booking_log import ANCHOR, MARKETS
from samesame.ranking.score import haversine_m

N_SESSIONS = 16_000
DAYS = 120

# How much of a must-see each attraction is for a first-time Dubai visitor (hidden; never a model feature)
FAME = {"burj-khalifa": 1.0, "desert-safari": 0.95, "museum-future": 0.8, "dubai-aquarium": 0.75, "dhow-cruise": 0.7,
        "dubai-frame": 0.7, "aquaventure": 0.7, "abu-dhabi": 0.7, "global-village": 0.65, "dubai-fountain": 0.65,
        "miracle-garden": 0.6, "ski-dubai": 0.6, "img-worlds": 0.55, "old-dubai": 0.5, "la-perle": 0.5, "view-palm": 0.45,
        "dolphinarium": 0.45, "sky-views": 0.4, "hatta": 0.35, "al-fahidi": 0.35, "helicopter": 0.35, "jumeirah-mosque": 0.3,
        "balloon": 0.3, "dubai-opera": 0.3, "food-tour": 0.3}

PARTIES = ["family", "couple", "friends", "solo"]
PARTY_MIX = {"IN": [0.45, 0.25, 0.20, 0.10], "default": [0.30, 0.30, 0.25, 0.15]}

# Which attractions each party leans towards, and how price- and day-length-sensitive it is (hidden)
PARTY_TASTE = {
    "family": {"likes": {"dubai-aquarium", "img-worlds", "aquaventure", "ski-dubai", "dolphinarium", "global-village",
                         "miracle-garden", "dubai-fountain", "dubai-frame", "desert-safari"},
               "dislikes": {"food-tour", "dubai-opera", "helicopter", "balloon", "jumeirah-mosque"},
               "price": 1.4, "long_day": -0.9, "pickup": 0.6, "premium": -0.4, "evening": 0.0},
    "couple": {"likes": {"dhow-cruise", "balloon", "helicopter", "la-perle", "dubai-opera", "dubai-fountain", "sky-views",
                         "view-palm", "burj-khalifa"},
               "dislikes": {"img-worlds", "dolphinarium", "ski-dubai"},
               "price": 0.8, "long_day": -0.3, "pickup": 0.2, "premium": 0.5, "evening": 0.6},
    "friends": {"likes": {"desert-safari", "img-worlds", "aquaventure", "ski-dubai", "hatta", "global-village", "food-tour"},
                "dislikes": {"dubai-opera", "miracle-garden", "dolphinarium"},
                "price": 1.1, "long_day": 0.1, "pickup": 0.3, "premium": -0.1, "evening": 0.3},
    "solo": {"likes": {"museum-future", "al-fahidi", "old-dubai", "food-tour", "jumeirah-mosque", "dubai-frame", "abu-dhabi"},
             "dislikes": {"dolphinarium", "img-worlds", "ski-dubai", "aquaventure"},
             "price": 1.5, "long_day": -0.2, "pickup": 0.1, "premium": -0.6, "evening": 0.0},
}
NO_BOOKING = 4.4          # utility of booking nothing today (about a fifth of sessions book nothing)
NOISE = 1.0               # Gumbel scale: how much individual agents differ


def _is_premium(v):
    return any(w in (v["dna"].get("access", "") + " " + v["dna"].get("option", "")).lower() for w in ("vip", "private"))


def _is_evening(v):
    text = " ".join(str(x) for x in v["dna"].values()).lower()
    return any(w in text for w in ("sunset", "evening", "dinner"))


def _has_pickup(v):
    return "hotel pickup" in v["dna"].get("pickup", "").lower()


def generate(attractions: list[dict], variants: list[dict], listings: list[dict], truth: list[dict], rng: np.random.Generator) -> list[dict]:
    """Sessions for the active city: pass that city's attractions, variants and listings only."""
    att = {a["attraction_id"]: a for a in attractions}
    lst = {l["listing_id"]: l for l in listings}
    members: dict[str, list[dict]] = {}
    for t in truth:
        members.setdefault(t["variant_id"], []).append(lst[t["listing_id"]])
    vs = [v for v in variants if members.get(v["variant_id"])]
    price = np.array([min(m["price_pp"] for m in members[v["variant_id"]]) for v in vs])
    rating = np.array([np.average([m["rating"] for m in members[v["variant_id"]]], weights=[m["reviews"] for m in members[v["variant_id"]]]) for v in vs])
    fame_of = city.FAME or FAME
    fame = np.array([fame_of.get(v["attraction_id"], 0.4) for v in vs])
    hours = np.array([v["hours"] or 3 for v in vs])
    premium = np.array([_is_premium(v) for v in vs], dtype=float)
    evening = np.array([_is_evening(v) for v in vs], dtype=float)
    pickup = np.array([_has_pickup(v) for v in vs], dtype=float)
    km = {z: np.array([haversine_m(lat, lng, att[v["attraction_id"]]["lat"], att[v["attraction_id"]]["lng"]) / 1000 for v in vs])
          for z, _, lat, lng in city.ZONES}
    # each attraction's base product (its cheapest) is what most people buy; upgrades are a minority taste
    cheapest_in_att: dict[str, float] = {}
    for v, p in zip(vs, price):
        cheapest_in_att[v["attraction_id"]] = min(p, cheapest_in_att.get(v["attraction_id"], np.inf))
    upgrade = np.log(price / np.array([cheapest_in_att[v["attraction_id"]] for v in vs]))

    base = 3.2 * fame + 0.8 * (rating - 4.4)
    taste = {}
    for party, t in PARTY_TASTE.items():
        t = {**t, **(city.TASTE or {}).get(party, {})}        # the city's own likes / dislikes, same sensitivities
        like = np.array([1.0 if v["attraction_id"] in t["likes"] else -1.0 if v["attraction_id"] in t["dislikes"] else 0.0 for v in vs])
        taste[party] = (base + 1.1 * like - 0.7 * t["price"] * np.log(price / 2000) - 0.6 * upgrade + t["long_day"] * (hours > 6)
                        + t["pickup"] * pickup + t["premium"] * premium + t["evening"] * evening)

    markets, mw = [m for m, _ in MARKETS], np.array([x for _, x in MARKETS])
    zones = [z for z, *_ in city.ZONES]
    zw = np.array([0.30, 0.20, 0.20, 0.15, 0.10, 0.05][:len(zones)])
    prefix = "ds-" if city.ID == "dubai" else f"ds-{city.ID[:2]}-"
    rows = []
    for i in range(city.N_SESSIONS):
        market = markets[int(rng.choice(len(markets), p=mw / mw.sum()))]
        mix = np.array(PARTY_MIX.get(market, PARTY_MIX["default"]))
        party = PARTIES[int(rng.choice(4, p=mix))]
        zone = zones[int(rng.choice(len(zones), p=zw / zw.sum()))]
        # travel time matters unless the product picks the client up
        u = taste[party] - 0.55 * np.log1p(km[zone]) * (1 - 0.7 * pickup) + rng.gumbel(0, NOISE, len(vs))
        best = int(np.argmax(u))
        booked = None
        if u[best] > NO_BOOKING + rng.gumbel(0, NOISE):
            ms = members[vs[best]["variant_id"]]
            pr = np.array([m["price_pp"] for m in ms])
            w = np.exp(-(pr - pr.min()) / max(pr.min() * 0.05, 1))      # agents mostly take the cheapest supplier of that product
            booked = ms[int(rng.choice(len(ms), p=w / w.sum()))]["listing_id"]
        rows.append({"session_id": f"{prefix}{i:05d}", "ts": ANCHOR - timedelta(days=int(rng.integers(0, DAYS))), "source_market": market,
                     "party": party, "zone": zone, "booked_listing_id": booked})
    return rows
