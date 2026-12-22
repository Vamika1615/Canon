"""Everything that is specific to a city, in one place. This module is Dubai, United Arab Emirates (the home city);
other cities live in samesame/cities/<id>.py with the same names, and the registry at the bottom switches between them.

Dubai because it is where TBO is headquartered and one of the top destinations Indian agents sell
(see PROGRESS.md). The persona is unchanged: Meera, a travel agent in Surat, prices in INR.
Nothing else in the code should name a place; it reads it from here.
"""
NAME = "Dubai"
COUNTRY = "United Arab Emirates"
BBOX = (24.95, 55.05, 25.36, 55.45)          # south, west, north, east: Dubai's built-up area (OSM pull + basemap)
CORE = (25.2048, 55.2708)                     # Sheikh Zayed Road / Downtown; hotels further out are less likely to be kept

# The search the demo runs: an Indian agent's client wants a 4★+ hotel near Baniyas Square, Deira
DEMO_AREA = ("Baniyas Square Metro · Deira", 25.2697, 55.3078)   # densest hotel cluster in OSM; popular with Indian travellers
DEMO_RADIUS_M = 500
DEMO_KEEP_M = 900                              # curation always keeps every hotel this close to the demo area
DEMO_HOTEL_NAME = "Hyatt Place Dubai Baniyas Square"   # where the brief's golden-case offers live (found by name, like an agent would)

# Phones: +971 4 xxx xxxx landlines (Dubai area code 4), +971 5x mobiles
COUNTRY_CODE = "971"
LANDLINE_PREFIX = "4"

# How suppliers mangle names here (feeds.py) and how the matcher undoes it (matching/hotels.py)
CITY_ABBR = "DXB"
NAME_ABBR = [(NAME, CITY_ABBR), ("Hotel", "HTL"), ("Residence", "RESI"), ("Suites", "STES"), ("Apartments", "APTS")]
SUPPLIER_NAME_RULE = (r"\bAl (\w)", r"Al-\1", "al_hyphenated")         # one supplier writes "Al-Barsha" for "Al Barsha"
# corruption family only held-out families get, never seen in training: alternative transliterations
HOLDOUT_SPELLINGS = [("Jumeirah", "Jumeira"), ("Deira", "Dayra"), ("Dubai", "Dubayy"), ("Sheikh", "Shaikh"), ("Barsha", "Barshaa")]
MATCH_ABBR = {"dxb": "dubai", "dubayy": "dubai", "jumeira": "jumeirah", "dayra": "deira", "shaikh": "sheikh", "barshaa": "barsha"}
GENERIC_WORDS = {"dubai", "uae"}
LOCAL_CONTEXT = r"dubai|\buae\b|united arab emirates|emirates|[؀-ۿ]"   # a photo title placing it here
TRANSIT = "the Metro"
SHOPPING = "Dubai's malls"
MEETING_POINT = "Dubai Mall"

# Nightly rates for a standard room, 2 adults, INR (synthetic; Dubai runs pricier than Bangkok)
BASE_RATE = {2: 3200, 3: 5200, 4: 7200, 5: 15000}
BREAKFAST_PP = {2: 450, 3: 750, 4: 1050, 5: 1900}
WATER = ("Dubai Creek", "Creek")               # OSM waterway for the basemap; room view near it

# Wikimedia / Wikipedia lookups (backend/scripts/pull_wiki.py)
WIKIDATA_CITY = "Q612"
COMMONS_HOTELS = "Category:Hotels in Dubai"

# Sightseeing: the three products the demo walks through (hand-written variants in data/activities.py)
DEMO_QUERIES = [("desert safari", "Desert Safari"), ("burj khalifa", "Burj Khalifa"), ("dhow cruise", "Dhow Cruise")]
DEFAULT_ATTRACTION = "desert-safari"

# OpenStreetMap snapshot (backend/scripts/pull_osm.py)
OSM_AREA = 'area["admin_level"="4"]["name:en"~"^Dubai"]->.a;'   # Dubai Emirate (reference; the pull uses BBOX, Overpass is faster)
OSM_DISTRICT_LEVEL = "10"                                        # Dubai's communities: Al Barsha, Deira, Jumeirah, ...
# OSM's community polygons don't cover all of Dubai, so neighbours caught by BBOX are excluded explicitly
EXCLUDE_BOXES = [(25.29, 55.36, 25.40, 55.50, "Sharjah")]      # south, west, north, east
# One hotel mapped twice in OSM too far apart for the automatic rules; found because the matcher kept merging
# them, then checked by hand. Each pair is collapsed like any other OSM duplicate (listed in osm_duplicates).
OSM_KNOWN_DUPLICATES = [("Address Dubai Mall", "The Address - Dubai Mall"),
                        ("Sofitel Dubai The Palm Resort & Spa", "Sofitel The Palm Jumeirah"),
                        ("ibis One Central", "Ibis World Trade Centre"),
                        ("ibis hotel al Rigga", "IBIS Hotel Dubai Al Rigga")]
OSM_WATER = 'way["waterway"~"^(canal|river)$"]["name:en"~"Dubai Creek|Dubai Water Canal"]'

# Remix: where clients stay and how long the roads take (data/components.py). Zone centroids are real places.
ZONES = [("deira", "Deira", 25.2697, 55.3078), ("bur-dubai", "Bur Dubai", 25.2532, 55.2960),
         ("downtown", "Downtown", 25.1972, 55.2744), ("marina", "Dubai Marina", 25.0805, 55.1403),
         ("palm", "Palm Jumeirah", 25.1124, 55.1390), ("dxb", "DXB Airport", 25.2532, 55.3657)]
DEMO_ZONE = "deira"                     # the demo search is in Deira
AIRPORT_ZONE = "dxb"
ROAD_FACTOR = 1.35                      # road km per straight-line km (assumption)
CITY_KMH, HIGHWAY_KMH = 25, 65          # first 15 km at city speed, the rest at highway speed (assumption)
# Meeting points that differ from the attraction's own pin
MEETING_POINTS = {"burj-khalifa": ("Dubai Mall, At the Top entrance", 25.1975, 55.2796),
                  "dhow-cruise": ("Al Seef dhow pier", 25.2550, 55.3030),
                  "desert-safari": ("Lahbab desert camp meeting point", 24.8300, 55.6200),
                  "dubai-fountain": ("Dubai Mall, Fountain boardwalk", 25.1959, 55.2758)}
COACH_BAY = ("Dubai Mall coach bay", 25.1990, 55.2790)   # where "meet at Dubai Mall" day trips leave from
AIRPORT_POINT = ("DXB Terminal 3 arrivals", 25.2490, 55.3530)

# ------------------------------------------------------------------ the city registry
ID = "dubai"
AIRPORT_CODE = "DXB"
CURRENCY_LOCAL = "AED"
GOLDEN = True                  # the brief's golden-case offers live in this city's DEMO_HOTEL_NAME
TARGET_HOTELS = 300            # how many OSM hotels curation keeps
ATTRACTIONS = None             # None: data/activities.py's list (Dubai's own); other cities bring their own
FAME = None                    # None: data/discovery_log.py's (Dubai's)
TASTE = None
N_SESSIONS = 16_000            # browsing sessions in the discovery log
N_ATTEMPTS = 24_000            # hotel / activity booking attempts in the booking log

import contextlib as _contextlib       # noqa: E402  (stdlib only: scripts/pull_osm.py imports this before the venv exists)
import importlib as _importlib         # noqa: E402
import math as _math                   # noqa: E402
import re as _re                       # noqa: E402
from types import SimpleNamespace as _NS   # noqa: E402

CITY_IDS = ("dubai", "paris")
_PROFILES = {"dubai": _NS(**{k: v for k, v in globals().items() if k.isupper() and k[0] != "_" and k != "CITY_IDS"})}


def profile(cid: str) -> _NS:
    """A city's constants, whichever city is active."""
    if cid not in _PROFILES:
        if cid not in CITY_IDS:
            raise KeyError(f"unknown city {cid!r}")
        m = _importlib.import_module(f"samesame.cities.{cid}")
        _PROFILES[cid] = _NS(**{k: getattr(m, k) for k in dir(m) if k.isupper()})
        missing = set(vars(_PROFILES["dubai"])) - set(vars(_PROFILES[cid]))
        assert not missing, f"city {cid} is missing {sorted(missing)}"
    return _PROFILES[cid]


@_contextlib.contextmanager
def use(cid: str):
    """Make another city this module's constants for a while (the data pipeline builds one city at a time).
    Not for request handlers: they read profile(cid) explicitly."""
    g = globals()
    saved = {k: v for k, v in g.items() if k.isupper() and k[0] != "_" and k != "CITY_IDS"}
    g.update(vars(profile(cid)))
    try:
        yield profile(cid)
    finally:
        for k in [k for k in g if k.isupper() and k[0] != "_" and k != "CITY_IDS"]:
            del g[k]
        g.update(saved)


def all_cities() -> list[_NS]:
    return [profile(c) for c in CITY_IDS]


def all_zones() -> list[tuple]:
    """Every city's zones: (zone_id, name, lat, lng, city_id)."""
    return [(*z, c.ID) for c in all_cities() for z in c.ZONES]


def zone_city(zid: str) -> str | None:
    return next((z[4] for z in all_zones() if z[0] == zid), None)


def of_point(lat: float, lng: float) -> str:
    """The city a point belongs to: the nearest city centre (cities are thousands of km apart)."""
    return min(all_cities(), key=lambda c: (lat - c.CORE[0]) ** 2 + ((lng - c.CORE[1]) * _math.cos(_math.radians(lat))) ** 2).ID


def union(attr: str):
    """One constant merged over every city (sets and dicts), for code that serves all cities at once (the matcher)."""
    vals = [getattr(c, attr) for c in all_cities()]
    if isinstance(vals[0], dict):
        return {k: v for d in vals for k, v in d.items()}
    return set().union(*vals)


def find(text: str) -> str | None:
    """A city named in free text ("Paris", "DXB", "paris france"), or None."""
    t = " " + _re.sub(r"[^a-z0-9]+", " ", text.lower()) + " "
    for c in all_cities():
        words = {c.NAME.lower(), c.CITY_ABBR.lower(), c.AIRPORT_CODE.lower(), c.ID} | {g for g in c.GENERIC_WORDS if len(g) > 3}
        if any(f" {w} " in t for w in words):
            return c.ID
    return None
