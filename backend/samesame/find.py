"""Find: one box for cities, hotels and sights, and a trip described in plain words.

No LLM. A query like "family 5 nights paris disneyland" is read with plain rules (a city, a kind of party, a number of
nights, a star rating); what's left is looked up:
  hotels  by name (rapidfuzz), across every city unless the query names one
  sights  by name, and by meaning: MiniLM sentence embeddings (the same small model the importer uses, offline) put
          "romantic evening" near a dinner cruise and a cabaret, and "theme park" near Disneyland, without a keyword list
If the query reads like a trip (a party, nights, or "trip / holiday / package"), it also returns a ready trip to open.
"""
import re
from functools import lru_cache

import numpy as np
from rapidfuzz import fuzz

from samesame import city, store

PARTY_WORDS = {"family": ["family", "kids", "kid", "children", "child", "parents"],
               "couple": ["couple", "honeymoon", "romantic", "anniversary", "wife", "husband", "partner"],
               "friends": ["friends", "group", "gang", "bachelor", "bachelorette", "college"],
               "solo": ["solo", "alone", "myself", "single"]}
TRIP_WORDS = {"trip", "holiday", "holidays", "vacation", "package", "bundle", "tour", "itinerary", "plan", "getaway"}
FILLER = {"in", "to", "for", "a", "an", "the", "of", "with", "and", "at", "near", "hotel", "hotels", "days", "day", "nights",
          "night", "star", "stars", "show", "me", "find", "want", "need", "my", "our", "best", "good", "cheap"}
SEMANTIC_MIN = 0.40          # MiniLM cosine below this is not about the query
NAME_MIN = 72                # fuzzy name score (0-100) for a hotel or sight to count as named


def _words(q: str) -> list[str]:
    return re.sub(r"[^a-z0-9★*]+", " ", q.lower()).split()


def parse(q: str) -> dict:
    """What the query asks for, read with rules. Returns the parts it found and the words left over."""
    ws = _words(q)
    cid = city.find(q)
    party = next((p for p, kw in PARTY_WORDS.items() if any(w in kw for w in ws)), None)
    nights = None
    m = re.search(r"(\d{1,2})\s*(n|nts?|nights?)\b", q.lower())
    d = re.search(r"(\d{1,2})\s*(d|days?)\b", q.lower())
    if m:
        nights = int(m.group(1))
    elif d:
        nights = max(int(d.group(1)) - 1, 1)
    star = re.search(r"([2-5])\s*(\*|★|-?stars?)", q.lower())
    known = set()
    if cid:
        c = city.profile(cid)
        known |= {c.NAME.lower(), c.CITY_ABBR.lower(), c.AIRPORT_CODE.lower(), c.ID} | set(c.GENERIC_WORDS)
    about = [w for w in ws if w not in known and w not in FILLER and w not in TRIP_WORDS and not w.isdigit() and not re.fullmatch(r"\d+(n|d|nts?)", w)]
    rest = [w for w in about if not party or w not in PARTY_WORDS[party]]
    return {"city": cid, "party": party, "nights": nights if nights and 1 <= nights <= 14 else None,
            "star": int(star.group(1)) if star else None, "trip": bool(party or nights or TRIP_WORDS & set(ws)),
            "rest": " ".join(rest),          # for names: what's left once the city, party and nights are read
            "about": " ".join(about)}        # for meaning: "romantic evening" keeps "romantic"


@lru_cache
def _sights() -> tuple[list[dict], np.ndarray | None]:
    """Every attraction with the text its meaning is read from (name, kind, its products), embedded once."""
    s = store.get()
    rows = []
    for aid, a in s.attractions.items():
        vs = s.variants_of.get(aid, [])
        text = f"{a['name']}. {a['category']}. " + "; ".join(v["name"] for v in vs[:6])
        rows.append({"attraction_id": aid, "name": a["name"], "category": a["category"],
                     "city": a.get("city") or city.of_point(a["lat"], a["lng"]), "text": text,
                     "product_id": min((v["variant_id"] for v in vs), default=None)})
    from samesame.ingest.sheet import _embed
    emb = _embed([r["text"] for r in rows])
    return rows, emb


def warm():
    _sights()


def _sight_hits(text: str, cid: str | None, k: int = 5, name_text: str | None = None) -> list[dict]:
    """Sights by meaning (`text`, all the query's own words) or by name (`name_text`, without the party words)."""
    rows, emb = _sights()
    if not text:
        return []
    name_text = text if name_text is None else name_text
    from samesame.ingest.sheet import _embed
    qe = _embed([text])
    sem = (emb @ qe[0]) if emb is not None and qe is not None else np.zeros(len(rows))
    out = []
    for r, cos in zip(rows, sem):
        if cid and r["city"] != cid:
            continue
        name = fuzz.partial_ratio(name_text, r["name"].lower()) if len(name_text) >= 4 else 0
        by_name = name >= NAME_MIN + 10
        if by_name or cos >= SEMANTIC_MIN:
            out.append({**{k2: v for k2, v in r.items() if k2 != "text"}, "score": round(max(name / 100, float(cos)), 3),
                        "how": "name" if by_name else "meaning"})
    return sorted(out, key=lambda x: -x["score"])[:k]


def _hotel_hits(text: str, cid: str | None, star: int | None, k: int = 6) -> list[dict]:
    from samesame.catalogue import view as catalogue
    if len(text) < 3:
        if not star:
            return []
        # "5 star paris": no name to match, so the city's hotels at that rating, best covered first
        out = [{"id": h["id"], "kind": h["kind"], "name": h["name"], "star": h["star"], "city": h["city"],
                "suppliers": len(h["suppliers"]) + len(h["sheets"]), "score": 80}
               for h in catalogue.hotels()["items"] if (not cid or h["city"] == cid) and (h["star"] or 0) >= star]
        return sorted(out, key=lambda x: (-x["suppliers"], x["name"]))[:k]
    out = []
    for h in catalogue.hotels()["items"]:
        if cid and h["city"] != cid:
            continue
        if star and (h["star"] or 0) < star:
            continue
        n = h["name"].lower()
        sc = max(fuzz.partial_ratio(text, n), fuzz.token_set_ratio(text, n)) if len(text) >= 4 else (100 if n.startswith(text) else 0)
        if sc >= NAME_MIN:
            out.append({"id": h["id"], "kind": h["kind"], "name": h["name"], "star": h["star"], "city": h["city"],
                        "suppliers": len(h["suppliers"]) + len(h["sheets"]), "score": sc})
    return sorted(out, key=lambda x: (-x["score"], x["name"]))[:k]


def find(q: str) -> dict:
    q = (q or "").strip()
    if not q:
        return {"query": q, "intent": parse(""), "cities": [], "hotels": [], "sights": [], "trip": None}
    it = parse(q)
    text = it["rest"]
    cities = [{"id": c.ID, "name": c.NAME, "country": c.COUNTRY} for c in city.all_cities()
              if c.ID == it["city"] or (len(q) >= 2 and (c.NAME.lower().startswith(q.lower()) or c.COUNTRY.lower().startswith(q.lower())))]
    hotels = _hotel_hits(text, it["city"], it["star"])
    sights = _sight_hits(it["about"], it["city"], name_text=it["rest"])
    if any(h["score"] >= 90 for h in hotels) and not any(x["how"] == "name" for x in sights):
        sights = []                  # "marriott" is a hotel name: don't pad it with sights that merely sound related
    trip = None
    trip_city = it["city"] or (sights[0]["city"] if sights else None) or (hotels[0]["city"] if hotels else None)
    if it["trip"] or (it["city"] and sights):
        c = city.profile(trip_city or city.ID)
        add = [x["attraction_id"] for x in sights if x["city"] == c.ID][:2]
        trip = {"city": c.ID, "city_name": c.NAME, "party": it["party"] or "family", "nights": min(max(it["nights"] or 3, 2), 7),
                "add": add, "add_names": [x["name"] for x in sights if x["attraction_id"] in add]}
    return {"query": q, "intent": {k: v for k, v in it.items() if k not in ("rest", "about")}, "cities": cities, "hotels": hotels,
            "sights": sights, "trip": trip}
