"""Hotel Twin Finder, part 1: normalisation, blocking and pair features.

Reads only what a supplier feed contains (listing fields + listing images). No truth, no base table.
"""
import re
import unicodedata

from functools import lru_cache

import numpy as np
from rapidfuzz import fuzz

from canon import city, config
from canon.data.osm_base import family as brand_family
from canon.ranking.score import haversine_m

BLOCK_RADIUS_M = 2000
NEAR_EVIDENCE_M = 300        # renamed listings: no shared name word, but the same phone or street this close
FAR_NAME_M = 3000            # the same distinctive name (2+ words) a little further away: a supplier's pin off by a block
ABBR = {"htl": "hotel", "resi": "residence", "stes": "suites", "apts": "apartments", "intl": "international", "apt": "apartment",
        "rd": "road", "st": "street", "&": "and", **city.union("MATCH_ABBR")}      # every city's spellings
STOP = {"hotel", "the", "by", "and", "a", "an", "at", "of", "road", "street", "sha", "plus"} | city.union("GENERIC_WORDS")


def norm(s: str | None) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\(sha\+?\)", " ", s)
    s = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", s)          # BARSHA2 -> barsha 2
    toks = re.findall(r"[a-z0-9@&]+", s)
    return " ".join(ABBR.get(t, t) for t in toks)


# short words that are names in their own right, never read as a short code ("Al Rigga" is not "Arabian Lodge")
NOT_CODES = {"al", "el", "le", "la", "de", "du", "inn", "spa", "bay", "sea", "sun", "new", "one", "two", "top", "city", "park",
             "palm", "view", "gold", "star", "blue", "red", "the", "and", "by", "of", "at", "an"}


def initial_runs(n: str) -> dict[str, list[str]]:
    """Every way a short code could abbreviate this name: initials of 2-4 consecutive words -> those words."""
    toks = n.split()
    out: dict[str, list[str]] = {}
    for i in range(len(toks)):
        for k in (2, 3, 4):
            run = toks[i:i + k]
            if len(run) < k or not all(t.isalpha() for t in run):
                break
            out.setdefault("".join(t[0] for t in run), run)
    return out


def short_code(a: dict, b: dict) -> tuple[str, list[str]] | None:
    """('hgi', ['hilton', 'garden', 'inn']) if a word of a's name spells the initials of consecutive words in b's."""
    words_b = set(b["_n"].split())
    for t in a["_n"].split():
        if 2 <= len(t) <= 4 and t.isalpha() and t not in NOT_CODES and t not in words_b and t in b["_runs"]:
            return t, b["_runs"][t]
    return None


def expand(a: dict, b: dict) -> tuple[str, str, str | None]:
    """Both names with a short code written out in full (taken from the other name), and what was expanded."""
    for x, y in ((a, b), (b, a)):
        hit = short_code(x, y)
        if hit:
            code, words = hit
            full = " ".join(" ".join(words) if t == code else t for t in x["_n"].split())
            note = f"{code.upper()} = {' '.join(w.title() for w in words)}"
            return (full, b["_n"], note) if x is a else (a["_n"], full, note)
    return a["_n"], b["_n"], None


def core(n: str) -> set[str]:
    return {t for t in n.split() if t not in STOP}


def numbers(n: str) -> set[str]:
    return {t for t in n.split() if t.isdigit() and len(t) <= 3}


def digits(p: str | None) -> str | None:
    return re.sub(r"\D", "", p)[-8:] if p else None


CHAIN_LINE_M = 600   # a number listed at places this far apart is a central reservations line, not the hotel's


def spans_sites(points: list[tuple[float, float]]) -> bool:
    """True if the points form 3+ separate sites (600 m single linkage), or 2 sites with 2+ listings each.
    One misplaced pin of the hotel's own listing makes a lone extra site and is not enough."""
    sites: list[list] = []
    for p in points:
        hit = [s for s in sites if any(haversine_m(*p, *q) <= CHAIN_LINE_M for q in s)]
        merged = [p] + [q for s in hit for q in s]
        sites = [s for s in sites if s not in hit] + [merged]
    return len(sites) >= 3 or sum(len(s) >= 2 for s in sites) >= 2


def prep(listings: list[dict]) -> list[dict]:
    out = []
    for l in listings:
        n = norm(l["name"])
        out.append({**l, "_n": n, "_core": core(n), "_num": numbers(n), "_fam": brand_family(n, None), "_runs": initial_runs(n),
                    "_phone": digits(l["phone"]), "_addr": norm(l["address"]), "_amen": set(l["amenities"] or [])})
    # suppliers list a chain's central number for every branch: such a phone says nothing about which building it is
    at: dict = {}
    for p in out:
        if p["_phone"]:
            at.setdefault(p["_phone"], []).append((p["lat"], p["lng"]))
    shared = {ph for ph, pts in at.items() if spans_sites(pts)}
    for p in out:
        p["_chain_phone"] = p["_phone"] in shared
    return out


def street(addr: str) -> str:
    """The street name in a normalised address, up to and including 'street' / 'road' ("baniyas road"); '' if there is none."""
    words = addr.split()
    for i, w in enumerate(words[:6]):
        if w in ("street", "road", "st", "rd", "roaf", "avenue", "boulevard"):
            return " ".join(words[:i + 1]) if i >= 1 else ""
    return ""


def block(P: list[dict]) -> list[tuple[int, int]]:
    """Candidate pairs. Within 2 km AND (a shared distinctive name token, the same brand family, a short code that spells
    the other's initials, or within 100 m); OR within 300 m with the same (non-chain) phone or the same street, which
    catches listings a supplier renamed; OR within 3 km sharing 2+ distinctive name words."""
    lat = np.array([p["lat"] for p in P]); lng = np.array([p["lng"] for p in P])
    for p in P:
        p.setdefault("_street", street(p["_addr"]))
    pairs = []
    for i in range(len(P)):
        d = haversine_vec(lat[i], lng[i], lat[i + 1:], lng[i + 1:])
        for k in np.nonzero(d <= FAR_NAME_M)[0]:
            j = i + 1 + int(k)
            a, b = P[i], P[j]
            shared = a["_core"] & b["_core"]
            if d[k] <= BLOCK_RADIUS_M and (shared or (a["_fam"] and a["_fam"] == b["_fam"]) or d[k] <= 100 or short_code(a, b) or short_code(b, a)):
                pairs.append((i, j))
            elif d[k] <= NEAR_EVIDENCE_M and ((a["_phone"] and a["_phone"] == b["_phone"] and not a["_chain_phone"])
                                             or (a["_street"] and a["_street"] == b["_street"])):
                pairs.append((i, j))
            elif len(shared) >= 2:
                pairs.append((i, j))
    return pairs


def haversine_vec(lat1, lng1, lat2, lng2):
    r = 6_371_000
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lng2 - lng1) / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


FEATURES = ["name_set", "name_sort", "name_partial", "core_jaccard", "num_match", "family_match", "dist_log", "phone_match",
            "star_delta", "addr_sort", "postcode_match", "emb_cos", "img_min_ham", "img_close", "same_supplier", "amen_jaccard",
            "checkin_eq", "short_code"]


def _tri(a, b):
    """1 equal, -1 both present and different, 0 one side missing."""
    if not a or not b:
        return 0
    return 1 if a == b else -1


def pair_features(a: dict, b: dict, emb_cos: float, img: tuple[float, int]) -> dict:
    """Name features are computed with short codes written out ("HGI Dubai Deira" vs "Hilton Garden Inn Dubai Deira")."""
    fa, fb, code = expand(a, b)
    ca, cb = core(fa), core(fb)
    na, nb = " ".join(sorted(ca)), " ".join(sorted(cb))
    u = ca | cb
    num = 0 if not (a["_num"] and b["_num"]) else (1 if a["_num"] == b["_num"] else -1)
    fam = 0 if not (a["_fam"] and b["_fam"]) else (1 if a["_fam"] == b["_fam"] else -1)
    am = a["_amen"] | b["_amen"]
    return {
        "name_set": fuzz.token_set_ratio(na, nb) / 100, "name_sort": fuzz.token_sort_ratio(fa, fb) / 100,
        "name_partial": fuzz.partial_ratio(na, nb) / 100, "core_jaccard": len(ca & cb) / len(u) if u else 0.0,
        "num_match": num, "family_match": fam,
        "dist_log": float(np.log1p(haversine_m(a["lat"], a["lng"], b["lat"], b["lng"]))),
        "phone_match": 0 if a["_chain_phone"] or b["_chain_phone"] else _tri(a["_phone"], b["_phone"]),
        "star_delta": abs(a["star"] - b["star"]) if a["star"] is not None and b["star"] is not None else np.nan,
        "addr_sort": fuzz.token_sort_ratio(a["_addr"], b["_addr"]) / 100, "postcode_match": _tri(a["postcode"], b["postcode"]),
        "emb_cos": emb_cos, "img_min_ham": img[0], "img_close": img[1],
        "same_supplier": float(a["supplier_id"] == b["supplier_id"]),
        "amen_jaccard": len(a["_amen"] & b["_amen"]) / len(am) if am else np.nan,
        "checkin_eq": float(a["checkin_time"] == b["checkin_time"]),
        "short_code": float(code is not None),
    }


@lru_cache(maxsize=1)
def _embedder():
    """Load MiniLM once per process. Once it is in the local cache, never ask the Hugging Face Hub again:
    on a slow or captive network that check can hang an import for minutes, and the demo must work offline."""
    import os
    if (config.MODELS / ("models--" + config.EMBED_MODEL.replace("/", "--"))).exists():
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(config.EMBED_MODEL, cache_folder=str(config.MODELS), device="cpu")


def embed(texts: list[str]) -> np.ndarray | None:
    """MiniLM sentence embeddings (normalised). None if the model can't be loaded (feature becomes missing)."""
    try:
        if config.LOW_MEMORY:
            return None
        m = _embedder()
        return m.encode(texts, normalize_embeddings=True, batch_size=128, show_progress_bar=False)
    except Exception as e:                                   # offline first run: keep going without the feature
        print("matcher: embeddings unavailable, feature left missing:", type(e).__name__, e)
        return None


GENERIC_IMAGE_HAM = 6          # copies of one photo sit within this many bits of each other


def image_hashes(image_rows: list[dict], P: list[dict]) -> dict[str, list]:
    """Perceptual hashes per listing, minus generic images.

    Like a chain's phone number, an image that shows up (near-identically) at several separate sites (spans_sites)
    is a stock / placeholder picture: it says nothing about which building a listing is, so it is dropped here.
    """
    import imagehash
    from PIL import Image
    pos = {p["listing_id"]: (p["lat"], p["lng"]) for p in P}
    rows = [im for im in image_rows if im["owner_kind"] == "listing" and im["owner_id"] in pos]    # hotel listings only
    hs = []
    for im in rows:
        with Image.open(config.BUILD / "images" / im["path"]) as f:
            hs.append(imagehash.phash(f))
    bits = np.array([int(str(h), 16) for h in hs], dtype=np.uint64)
    lat = np.array([pos[im["owner_id"]][0] for im in rows]); lng = np.array([pos[im["owner_id"]][1] for im in rows])
    popcount = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)
    generic = np.zeros(len(rows), dtype=bool)
    for i in range(len(rows)):
        x = (bits ^ bits[i]).view(np.uint8).reshape(-1, 8)
        near = popcount[x].sum(1) <= GENERIC_IMAGE_HAM
        if near.sum() > 2 and spans_sites(list(zip(lat[near], lng[near]))):
            generic[i] = True
    out: dict[str, list] = {}
    for im, h, g in zip(rows, hs, generic):
        if not g:
            out.setdefault(im["owner_id"], []).append(h)
    return out


def img_sim(ha: list, hb: list) -> tuple[float, int]:
    if not ha or not hb:
        return (np.nan, 0)
    d = [x - y for x in ha for y in hb]
    return (float(min(d)), int(sum(v <= 10 for v in d)))


# ------------------------------------------------------------------ never-merge constraints
# Neighbourhoods and landmarks a hotel name uses to say WHICH branch it is ("Hilton Garden Inn Dubai Mall" vs "... Al Mina").
# Longest first, so "dubai mall" is read before "mall" could be and "palm jumeirah" before "jumeirah".
AREAS = sorted({"deira", "al mina", "dubai mall", "downtown", "marina", "jbr", "jumeirah beach", "business bay", "al barsha", "barsha",
                "mall of the emirates", "festival city", "palm jumeirah", "the palm", "airport", "bur dubai", "al rigga", "rigga", "al nahda",
                "karama", "sheikh zayed road", "szr", "silicon oasis", "jlt", "jumeirah lake towers", "media city", "internet city",
                "garhoud", "al garhoud", "port saeed", "naif", "al quoz", "oud metha", "difc", "financial centre", "international city",
                "motor city", "sports city", "dubai south", "al sufouh", "creek", "dubai creek", "al jaddaf", "jaddaf", "mirdif",
                "al karama", "bur juman", "burjuman", "city walk", "al wasl", "umm suqeim", "al satwa", "satwa", "dubai investments park"},
               key=len, reverse=True)
_AREA_RE = re.compile(r"\b(" + "|".join(re.escape(a) for a in AREAS) + r")\b")


# a smaller area inside a bigger one names the same place for this rule ("Pullman Port Saeed" can be "Pullman Deira")
AREA_PARENT = {"port saeed": "deira", "rigga": "deira", "naif": "deira", "garhoud": "deira", "festival city": "deira",
               "jbr": "marina", "jumeirah beach": "marina", "jlt": "marina", "jumeirah lake towers": "marina",
               "financial centre": "difc", "dubai mall": "downtown", "burjuman": "karama", "bur juman": "karama"}


def area_words(n: str) -> set[str]:
    """The neighbourhoods a normalised name mentions, prefixes folded ("al barsha" = "barsha"), with the area each sits in."""
    out = set()
    for m in _AREA_RE.findall(n):
        w = re.sub(r"^(al|the) ", "", m)
        w2 = re.sub(r"^dubai ", "", w)
        out |= {w, w2, AREA_PARENT.get(w, w), AREA_PARENT.get(w2, w2)}
    return out


def _mentions(words: set[str], n: str) -> bool:
    return any(re.search(r"\b" + re.escape(w) + r"\b", n) for w in words)


APARTMENT_WORDS = {"apartment", "apartments"}      # "apts" is written out by ABBR first


def needs_person(a: dict, b: dict) -> str | None:
    """A pair the model may score high that still goes to a person rather than auto-merging, or None.

    Not a never-merge rule (each case below is sometimes the same hotel), just not one to settle without a look:
    - one name says apartments and the other doesn't: hotels and their serviced-apartment towers stand side by side
      (Andaz The Palm and Andaz The Palm Apartments are 4 m apart);
    - the names agree on nothing and no phone confirms it: a renamed hotel looks like this, but so do two hotels on one
      street (Sunset Hotel and Season, 34 m apart on Al Mussalla Road).
    """
    if bool(set(a["_n"].split()) & APARTMENT_WORDS) != bool(set(b["_n"].split()) & APARTMENT_WORDS):
        return "one name says apartments, the other doesn't"
    fa, fb, _ = expand(a, b)
    if max(fuzz.token_set_ratio(fa, fb), fuzz.partial_ratio(fa, fb)) < 60:
        if not (a["_phone"] and a["_phone"] == b["_phone"] and not (a["_chain_phone"] or b["_chain_phone"])):
            return "the names agree on nothing and no phone confirms it"
    return None


def conflict(a: dict, b: dict) -> str | None:
    """A reason two listings can never be the same hotel, or None."""
    fam_a, fam_b = a["_fam"], b["_fam"]
    fa, fb, code = expand(a, b)
    if code:                                     # "FP by Sheraton" is Four Points once the code is written out
        fam_a, fam_b = brand_family(fa, None), brand_family(fb, None)
    if fam_a and fam_b and fam_a != fam_b:
        return f"different brand family ({fam_a} vs {fam_b})"
    if a["_num"] and b["_num"] and not (a["_num"] & b["_num"]):
        return f"different branch number ({'/'.join(sorted(a['_num']))} vs {'/'.join(sorted(b['_num']))})"
    wa, wb = area_words(a["_n"]), area_words(b["_n"])
    if wa and wb and not (wa & wb) and not _mentions(wa, b["_n"]) and not _mentions(wb, a["_n"]) and (a["_core"] - set(" ".join(wa).split())) & (b["_core"] - set(" ".join(wb).split())):
        return f"same name, different branch location ({' / '.join(_AREA_RE.findall(a['_n']))} vs {' / '.join(_AREA_RE.findall(b['_n']))})"
    d = haversine_m(a["lat"], a["lng"], b["lat"], b["lng"])
    if d > config.NEVER_MERGE_DISTANCE_M:
        return f"{d:,.0f} m apart (over the {config.NEVER_MERGE_DISTANCE_M:,} m rule)"
    return None
