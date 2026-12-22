"""Which column is which, for headers no one wrote down for us. No LLM.

  1. exact      the header is a spelling we know ("Room Type", "Net Rate")
  2. learned    a person confirmed this header before (any supplier): data/imports/column_memory.json
  3. similar    the closest known spelling by character n-grams ("PROP_NM" ~ "property name", "RM_CAT" ~ "room category"),
                kept only if the column's values look right for the field (prices are numbers, boards look like RO/BB...)

Every guess carries a confidence and how it was made, so the import page can show it and a person can correct it;
a correction goes into the memory and is used for every later sheet.
"""
import json
import re
import threading

import numpy as np

from samesame import config

LOCK = threading.Lock()
SIMILAR_MIN = 0.45            # cosine on char 2-4-grams: below this the header is left unused (a person can map it)

# field -> spellings seen in supplier sheets (lower-case, units in brackets dropped). Exact spellings decide on their own;
# all of them, plus their short forms, teach the similarity step.
SPELLINGS = {
    "name": ["hotel", "hotel name", "property", "property name", "name", "hotelname", "accommodation", "prop nm", "htl", "htl nm",
             "hotel nm", "prop name", "property nm", "hotel desc"],
    "address": ["address", "addr", "street address", "location", "street", "hotel address"],
    "lat": ["lat", "latitude", "geo lat"],
    "lng": ["lng", "lon", "long", "longitude", "geo lon", "geo lng"],
    "phone": ["phone", "tel", "telephone", "contact", "phone number", "tel no", "phone no", "contact no"],
    "star": ["star", "stars", "star rating", "rating", "category", "class", "htl cat", "star cat", "stars cat"],
    "room": ["room", "room type", "room name", "roomtype", "room category", "room description", "rm cat", "rm type", "rm typ",
             "rm nm", "room cat", "room desc", "accom type", "unit type"],
    "meal": ["meal", "meal plan", "board", "board basis", "boarding", "brd", "board cd", "meal cd", "mp", "meals", "board code"],
    "price": ["price", "rate", "net", "net rate", "amount", "cost", "net price", "nightly", "nett", "net amt", "rate amt", "net cost",
              "sell", "contract rate", "room rate"],
    "cancel": ["cancellation", "cancel", "cancellation policy", "refundable", "policy", "cxl", "cxl policy", "canx", "cancel policy"],
    "code": ["room code", "code", "opera code", "rm code", "rm cd", "room cd"],
    "adults": ["adults", "adult", "adt", "max adults", "pax", "occupancy", "occ", "max occupancy", "max pax", "no of adults"],
    "children": ["children", "child", "chd", "kids", "max children", "no of children", "cnn"],
    "smoking": ["smoking", "smoking policy", "smoke", "smk"],
    "tax": ["tax", "taxes", "vat", "tax included", "taxes included", "incl tax", "tax incl", "tax status"],
    "plan": ["rate plan", "rate code", "plan", "offer", "rate type", "rate plan code", "rp", "promo"],
    "currency": ["currency", "cur", "ccy", "curr", "currency code"],
    "valid_from": ["valid from", "from", "start", "start date", "from date", "season from", "valid frm", "eff from", "effective from"],
    "valid_to": ["valid to", "to", "end", "end date", "to date", "season to", "valid till", "valid until", "eff to", "expiry"],
    "destination": ["destination", "dest", "dest cd", "city", "city code", "area", "region"],
}
# spellings that decide on their own (the long-standing list); every other spelling only teaches the similarity step
N_EXACT = {"name": 7, "address": 4, "lat": 2, "lng": 4, "phone": 5, "star": 6, "room": 6, "meal": 5, "price": 8, "cancel": 5,
           "code": 3, "adults": 8, "children": 5, "smoking": 3, "tax": 6, "plan": 5, "currency": 3, "valid_from": 1, "valid_to": 1,
           "destination": 1}
EXACT = {f: set(v[:N_EXACT[f]]) for f, v in SPELLINGS.items()}

MEALS = re.compile(r"^(ro|bb|hb|fb|ai|ep|cp|map|ap|room only|bed (and|&) breakfast|half board|full board|all inclusive|b&b|breakfast)", re.I)


def key(h) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\(.*?\)|[_\-./:#]", " ", str(h or ""))).strip().lower()


def _memory_path():
    return config.IMPORTS / "column_memory.json"


def memory() -> dict[str, str]:
    p = _memory_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def remember(header: str, field: str | None) -> dict[str, str]:
    """A person says this header is this field (None: it is nothing we use). Used for every later sheet."""
    if field is not None and field not in SPELLINGS:
        raise ValueError(f"unknown field {field!r}")
    with LOCK:
        m = memory()
        m[key(header)] = field or ""
        config.IMPORTS.mkdir(parents=True, exist_ok=True)
        _memory_path().write_text(json.dumps(m, indent=1, sort_keys=True), encoding="utf-8")
    return m


_VEC = None


def _vectoriser():
    global _VEC
    if _VEC is None:
        from sklearn.feature_extraction.text import TfidfVectorizer
        labels, texts = [], []
        for f, spellings in SPELLINGS.items():
            for s in spellings:
                labels.append(f)
                texts.append(s)
        v = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4)).fit(texts)
        _VEC = (v, v.transform(texts), labels)
    return _VEC


def _num(x):
    try:
        return float(str(x).replace(",", "").strip())
    except ValueError:
        return None


def values_fit(field: str, values: list) -> float:
    """1.0 the values look right for the field, 0.0 they can't be it, 0.5 can't tell (empty column)."""
    vs = [str(v).strip() for v in values if v is not None and str(v).strip()]
    if not vs:
        return 0.5
    nums = [_num(v) for v in vs]
    share_num = sum(n is not None for n in nums) / len(vs)
    if field == "price":
        return 1.0 if share_num >= 0.8 and all(n is None or n > 0 for n in nums) else 0.0
    if field in ("lat", "lng"):
        lim = 90 if field == "lat" else 180
        return 1.0 if share_num >= 0.9 and all(n is None or (abs(n) <= lim and n != int(n)) for n in nums) else 0.0
    if field in ("adults", "children"):
        return 1.0 if share_num >= 0.9 and all(n is None or 0 <= n <= 12 for n in nums) else 0.0
    if field == "star":
        return 1.0 if all(re.match(r"^\d(\.\d)?\s*\*?$|^\*+$", v) for v in vs) else 0.0
    if field == "meal":
        return 1.0 if sum(bool(MEALS.match(v)) for v in vs) / len(vs) >= 0.6 else 0.2
    if field == "currency":
        return 1.0 if all(re.fullmatch(r"[A-Za-z]{3}|[$€£₹]", v) for v in vs) else 0.0
    if field in ("name", "room", "address"):
        return 1.0 if share_num <= 0.2 else 0.0
    return 0.7


def map_columns(headers: list, sample: list[list] | None = None) -> tuple[dict[str, int], list[str], dict[str, dict]]:
    """field -> column index, the headers left unused, and how each field was found:
    {field: {header, how: exact|learned|similar, confidence}}."""
    keys = [key(h) for h in headers]
    found: dict[str, int] = {}
    how: dict[str, dict] = {}
    taken: set[int] = set()

    def take(f, i, kind, conf):
        found[f] = i
        taken.add(i)
        how[f] = {"header": str(headers[i]), "how": kind, "confidence": round(conf, 2)}

    for prefix in (False, True):                                         # 1. exact: whole spellings first, then "Net Rate EUR"
        for f in SPELLINGS:
            if f in found:
                continue
            for i, k in enumerate(keys):
                if i not in taken and (any(k.startswith(n + " ") for n in EXACT[f] if len(n) > 3) if prefix else k in EXACT[f]):
                    take(f, i, "exact", 1.0)
                    break
    mem = memory()                                                       # 2. a person said so before
    for i, k in enumerate(keys):
        f = mem.get(k)
        if i not in taken and f and f not in found:
            take(f, i, "learned", 1.0)
    col = lambda i: [r[i] for r in (sample or []) if i < len(r)]         # noqa: E731
    left = [i for i, k in enumerate(keys) if i not in taken and k and mem.get(k) != ""]
    if left:                                                             # 3. the closest spelling, if the values agree
        v, X, labels = _vectoriser()
        S = (v.transform([keys[i] for i in left]) @ X.T).toarray()
        cands = []
        for a, i in enumerate(left):
            best: dict[str, float] = {}
            for j, f in enumerate(labels):
                best[f] = max(best.get(f, 0.0), float(S[a, j]))
            for f, sim in best.items():
                if sim >= SIMILAR_MIN and f not in found:
                    fit = values_fit(f, col(i)) if sample else 0.7
                    if fit > 0:
                        cands.append((sim * (0.6 + 0.4 * fit), i, f))
        for conf, i, f in sorted(cands, reverse=True):
            if i not in taken and f not in found:
                take(f, i, "similar", min(conf, 0.99))
    unused = [str(headers[i]) for i in range(len(headers)) if i not in taken and str(headers[i] or "").strip()]
    return found, unused, how
