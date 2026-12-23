"""Import a supplier's sightseeing sheet (CSV / XLSX, one row per tour) and resolve each row to a tour product. No LLM.

  row -> Tour DNA (variants/dna.py: pickup, meals, access, option, cancellation, duration, slot, group, language)
      -> attraction: by coordinates when the sheet has them, else by the attraction or tour name
      -> product:    the one product of that attraction whose DNA is compatible  -> matched
                     several compatible products (the row doesn't say which)     -> a person decides
                     none                                                        -> a new product of that attraction

Hotel sheets and sightseeing sheets are imported separately: a hotel sheet sent here (or a tour sheet sent to the hotel
importer) is refused with a plain message instead of being half-read.
"""
import re

from rapidfuzz import fuzz

from samesame import store
from samesame.ingest import layouts
from samesame.ingest.layouts import SheetError
from samesame.variants.dna import assign_attraction, compatible, extract

MAX_ROWS = 5000
ATTRACTION_MIN = 95           # partial-ratio between a short attraction name and the row's text

SPELLINGS = {
    "title": ["tour", "tour name", "product", "product name", "activity", "activity name", "excursion", "service", "service name",
              "title", "sightseeing", "experience", "tour title", "item"],
    "description": ["description", "details", "inclusions", "includes", "what's included", "remarks", "notes", "desc", "itinerary"],
    "attraction": ["attraction", "venue", "place", "landmark", "site", "location"],
    "price": ["price", "adult price", "adult rate", "rate", "net", "net rate", "nett", "cost", "adult", "price per person",
              "per person", "pp", "adult net", "price pp", "amount"],
    "child_price": ["child price", "child rate", "child", "chd", "child net", "kid price"],
    "currency": ["currency", "cur", "ccy", "curr"],
    "pickup": ["pickup", "pick up", "transfer", "transfer type", "transfers", "pickup type", "pick-up"],
    "duration": ["duration", "hours", "length", "duration hours", "duration h", "hrs"],
    "slot": ["start time", "time", "slot", "departure", "session", "departure time", "timing"],
    "cancel": ["cancellation", "cancel", "cxl", "cancellation policy", "cancel policy", "canx", "refundable"],
    "meals": ["meals", "meal", "food", "dining"],
    "group": ["group", "group type", "sharing", "private or shared", "basis"],
    "language": ["language", "guide language", "lang"],
    "lat": ["lat", "latitude"],
    "lng": ["lng", "lon", "long", "longitude"],
    "city": ["city", "destination"],
    "valid_from": ["valid from", "start date", "from date"],
    "valid_to": ["valid to", "end date", "to date", "valid until", "valid till"],
    "code": ["code", "product code", "tour code", "sku", "ref", "reference"],
}
HOTEL_WORDS = {"room", "room type", "room name", "hotel", "hotel name", "board", "meal plan", "rm type", "property"}


def _key(h) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\(.*?\)|[_\-./:#]", " ", str(h or ""))).strip().lower()


def map_columns(headers: list) -> dict[str, int]:
    """field -> column: exact spellings first, then a header that starts with a spelling ("Adult Price (AED)")."""
    keys = [_key(h) for h in headers]
    found: dict[str, int] = {}
    for exact in (True, False):
        for f, sp in SPELLINGS.items():
            if f in found:
                continue
            for i, k in enumerate(keys):
                if i in found.values() or not k:
                    continue
                if (k in sp) if exact else any(k.startswith(s + " ") for s in sp if len(s) > 3):
                    found[f] = i
                    break
    return found


def looks_like_tours(headers: list) -> bool:
    keys = {_key(h) for h in headers}
    return bool(keys & set(SPELLINGS["title"])) and not (keys & HOTEL_WORDS)


def sheet_kind(data: bytes, filename: str) -> str:
    """"tours" or "hotels", from the sheet's own headers: a tour-name column and no hotel or room column means tours."""
    try:
        tables = layouts.read_tables(data, filename)
    except Exception:                     # unreadable: let the hotel importer say why
        return "hotels"
    rows = [r for r in tables[0][1] if any(str(c).strip() for c in r)][:12] if tables else []
    return "tours" if any(looks_like_tours(r) for r in rows) else "hotels"


def _attractions() -> list[dict]:
    return list(store.get().attractions.values())


def _short(a: dict) -> str:
    return a["name"].lower().split(" (")[0].split(",")[0].split(":")[0].strip()


STOP = {"dubai", "tour", "tours", "the", "at", "of", "and", "over", "top", "visit", "guided", "by", "with", "entry", "ticket", "day", "trip"}


def _words(s: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z]+", s.lower()) if len(w) > 2 and w not in STOP}


def find_attraction(text: str, lat: float | None, lng: float | None) -> tuple[str | None, str]:
    """By location when the sheet gives one. Otherwise by name: the attraction's short name inside the text, or more than
    half of its distinctive words ("Helicopter", "Abu Dhabi … Grand Mosque"). Anything weaker goes to a person."""
    atts = _attractions()
    if lat is not None and lng is not None:
        return assign_attraction({"title": text, "lat": lat, "lng": lng}, atts), "by location"
    t, tw = text.lower(), _words(text)

    def score(a):
        aw = _words(a["name"])
        named = 1.0 if fuzz.partial_ratio(_short(a), t) >= ATTRACTION_MIN and len(_short(a)) >= 8 else 0.0   # "burj khalifa" in the text
        return max(named, len(aw & tw) / len(aw) if aw else 0)
    ranked = sorted(atts, key=lambda a: (-score(a), -len(_short(a))))
    best = ranked[0]
    if score(best) > 0.5:
        return best["attraction_id"], "by name"
    return None, "|".join(a["attraction_id"] for a in ranked[:3] if score(a) > 0)     # weak hints for the person


def _row_text(get) -> tuple[str, str]:
    """Title, and everything else that describes the tour, written the way Tour DNA reads it."""
    extra = [get("description")]
    if get("pickup"):
        p = get("pickup")
        extra.append(p if re.search(r"pick|transfer|meet|pier|hotel", p, re.I) else f"{p} transfer")
    if get("meals"):
        extra.append(get("meals"))
    if get("duration"):
        d = get("duration")
        extra.append(f"duration {d}" + ("" if re.search(r"h|hour", d, re.I) else " h"))
    if get("slot"):
        s = get("slot")
        m = re.match(r"(\d{1,2})[:.]?(\d\d)?", s)
        if m:
            h = int(m[1])
            extra.append("morning" if h < 12 else "afternoon" if h < 15 else "evening" if h < 21 else "night")
        else:
            extra.append(s)
    if get("cancel"):
        extra.append(re.sub(r"\bnon[\s_]+refundable", "non-refundable", get("cancel"), flags=re.I))
    if get("group"):
        extra.append(get("group"))
    if get("language"):
        extra.append(f"{get('language')} guide")
    return get("title"), " . ".join(x for x in extra if x)


def ingest(data: bytes, filename: str) -> dict:
    tables = layouts.read_tables(data, filename)
    table = [r for r in tables[0][1] if any(str(c).strip() for c in r)]
    hi = next((i for i, r in enumerate(table[:12]) if "title" in map_columns(r)), None)
    if hi is None:
        heads = table[0] if table else []
        if {_key(h) for h in heads} & HOTEL_WORDS:
            raise SheetError("This looks like a hotel rate sheet (it has hotel / room columns). Use Import hotel sheet instead.")
        raise SheetError("Couldn't find a tour name column (e.g. 'Tour', 'Product', 'Activity'). Headers seen: "
                         + ", ".join(map(str, heads)) + ".")
    headers, body = table[hi], table[hi + 1:hi + 1 + MAX_ROWS]
    cols = map_columns(headers)
    if {_key(h) for h in headers} & {"room", "room type", "room name"}:
        raise SheetError("This looks like a hotel rate sheet (it has a room column). Use Import hotel sheet instead.")
    st = store.get()
    m = re.search(r"\b(AED|USD|INR|EUR|GBP)\b", " ".join(map(str, headers)) + " " + " ".join(" ".join(map(str, r)) for r in table[:hi]), re.I)
    header_cur = m[1].upper() if m else None
    sheet_currency = None
    out, notes = [], []
    for i, r in enumerate(body, start=hi + 1):
        def get(f, r=r):
            return str(r[cols[f]]).strip() if f in cols and cols[f] < len(r) and r[cols[f]] is not None else ""
        cells = [str(c).strip() for c in r if c is not None and str(c).strip()]
        if len(cells) == 1 and len(cells[0]) > 12 and " " in cells[0]:
            notes.append(cells[0])
            continue
        if not get("title"):
            continue
        title, rest = _row_text(get)
        dna = extract(title, rest)
        lat, lng = layouts.num(get("lat")), layouts.num(get("lng"))
        aid, how = find_attraction(f"{get('attraction')} {title} {get('description')}".strip(), lat, lng)
        cur = get("currency") or header_cur
        sheet_currency = sheet_currency or cur
        row = {"id": f"t{i}", "row": i, "title": title, "description": get("description") or None, "code": get("code") or None,
               "price": layouts.num(get("price")), "child_price": layouts.num(get("child_price")), "currency": cur,
               "dna": dna, "attraction_id": aid, "attraction": st.attractions[aid]["name"] if aid else (get("attraction") or None),
               "attraction_how": how, "candidates": [],
               "as_written": {**{f: get(f) or None for f in ("city", "pickup", "meals", "duration", "slot", "cancel")}, "lat": lat, "lng": lng,
                              "valid_from": layouts.one_date(get("valid_from")), "valid_to": layouts.one_date(get("valid_to"))}}
        if aid is None:
            hints = [a for a in how.split("|") if a in st.attractions]
            row["attraction_how"] = "not sure"
            row["candidates"] = [{"variant_id": v["variant_id"], "name": f"{st.attractions[a]['name'].split(',')[0]} · {v['name']}"}
                                 for a in hints for v in st.variants_of.get(a, []) if compatible(v["dna"], dna)]
            row.update(status="review", why="The sheet doesn't clearly name an attraction in the catalogue. A person picks the "
                       "product, or says it's new.")
        else:
            fits = [v for v in st.variants_of.get(aid, []) if compatible(v["dna"], dna)]
            row["candidates"] = [{"variant_id": v["variant_id"], "name": v["name"]} for v in fits]
            if len(fits) == 1:
                row.update(status="matched", variant_id=fits[0]["variant_id"], variant_name=fits[0]["name"],
                           why="Same attraction and the same Tour DNA as this product.")
            elif fits:
                row.update(status="review", why=f"Fits {len(fits)} products of this attraction (the sheet doesn't say which "
                           "option, slot or group). A person decides.")
            else:
                row.update(status="new", why="No product of this attraction has this Tour DNA: a new product.")
        out.append(row)
    if not out:
        raise SheetError("No tours found under the header row.")
    counts = {k: sum(1 for t in out if t["status"] == k) for k in ("matched", "review", "new")}
    return {"kind": "tours", "layout": "flat", "currency": sheet_currency, "tours": out, "notes": notes,
            "conditions": layouts.conditions(notes) if notes else [],
            "sheet": {"columns": {f: str(headers[i]) for f, i in cols.items()},
                      "unused_columns": [str(h) for j, h in enumerate(headers) if j not in cols.values() and str(h).strip()]},
            "summary": {"tours": len(out), **counts}}
