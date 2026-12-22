"""Paris, France: the second city. Same names as samesame/city.py (Dubai); read through city.profile("paris").

Paris because it is one of the top long-haul destinations TBO's Indian agents sell, and it is unlike Dubai in
every way the matcher cares about: French names with accents and articles ("Hôtel de la Paix"), arrondissements
instead of communities, a Métro, a river, and 9-digit phone numbers. Attraction names and coordinates are real;
prices, suppliers and logs are synthetic, exactly as for Dubai.
"""
NAME = "Paris"
COUNTRY = "France"
BBOX = (48.815, 2.225, 48.903, 2.470)          # south, west, north, east: inside the Périphérique, roughly
CORE = (48.8640, 2.3360)                         # Louvre / Palais-Royal

DEMO_AREA = ("Opéra Garnier · 9th arrondissement", 48.8719, 2.3316)
DEMO_RADIUS_M = 500
DEMO_KEEP_M = 600
DEMO_HOTEL_NAME = "Hôtel Scribe"                 # the default hotel in Paris (set to one that is in the OSM snapshot)

COUNTRY_CODE = "33"
LANDLINE_PREFIX = "1"                            # +33 1 = Île-de-France landlines

CITY_ABBR = "PAR"
NAME_ABBR = [(NAME, CITY_ABBR), ("Hôtel", "HTL"), ("Hotel", "HTL"), ("Résidence", "RESI"), ("Suites", "STES"), ("Appartements", "APTS")]
SUPPLIER_NAME_RULE = (r"Hôtel\b", "Hotel", "accent_dropped")       # one supplier's system can't store accents
HOLDOUT_SPELLINGS = [("Paris", "Parigi"), ("Opéra", "Opera"), ("Élysées", "Elysees"), ("Montmartre", "Montmatre"), ("Saint", "St")]
MATCH_ABBR = {"par": "paris", "parigi": "paris", "montmatre": "montmartre"}
GENERIC_WORDS = {"paris", "france"}
LOCAL_CONTEXT = r"paris|france"
TRANSIT = "the Métro"
SHOPPING = "the grands magasins"
MEETING_POINT = "Place des Pyramides"

# Nightly rates for a standard room, 2 adults, INR (synthetic; Paris runs well above Dubai)
BASE_RATE = {2: 7400, 3: 11800, 4: 17500, 5: 42000}
BREAKFAST_PP = {2: 950, 3: 1400, 4: 2300, 5: 4200}
WATER = ("Seine", "River")

WIKIDATA_CITY = "Q90"
COMMONS_HOTELS = "Category:Hotels in Paris"

DEMO_QUERIES = [("eiffel tower", "Eiffel Tower"), ("louvre", "Louvre"), ("seine cruise", "Seine Cruise")]
DEFAULT_ATTRACTION = "eiffel-tower"

OSM_AREA = 'area["admin_level"="8"]["name"="Paris"]->.a;'
OSM_DISTRICT_LEVEL = "9"                         # the 20 arrondissements
EXCLUDE_BOXES = []
# One hotel mapped twice in OSM, 550 m apart (one pin is on the wrong block); found because the matcher kept merging them
OSM_KNOWN_DUPLICATES = [("Hôtel Ibis Paris Ornano Montmartre Nord 18ème", "Ibis Paris Ornano Montmartre Nord 18ème")]
OSM_WATER = 'way["waterway"="river"]["name"~"Seine"]'

ZONES = [("opera", "Opéra", 48.8719, 2.3316), ("marais", "Le Marais", 48.8590, 2.3620),
         ("saint-germain", "Saint-Germain", 48.8539, 2.3338), ("champs-elysees", "Champs-Élysées", 48.8698, 2.3076),
         ("montmartre", "Montmartre", 48.8867, 2.3431), ("cdg", "CDG Airport", 49.0097, 2.5479)]
DEMO_ZONE = "opera"
AIRPORT_ZONE = "cdg"
ROAD_FACTOR = 1.4
CITY_KMH, HIGHWAY_KMH = 18, 55                   # Paris traffic
MEETING_POINTS = {"eiffel-tower": ("Eiffel Tower, south pillar entrance", 48.8574, 2.2937),
                  "seine-cruise": ("Port de la Bourdonnais pier", 48.8600, 2.2930),
                  "dinner-cruise": ("Port Henri IV pier", 48.8483, 2.3660),
                  "louvre": ("Louvre Pyramid entrance", 48.8611, 2.3358)}
COACH_BAY = ("Place des Pyramides coach stop", 48.8635, 2.3322)
AIRPORT_POINT = ("CDG Terminal 2E arrivals", 49.0040, 2.5710)

ID = "paris"
AIRPORT_CODE = "CDG"
CURRENCY_LOCAL = "EUR"
GOLDEN = False
TARGET_HOTELS = 160
# id, name, lat, lng, category, base price per person (INR, synthetic), typical hours
ATTRACTIONS = [
    ("eiffel-tower", "Eiffel Tower: Summit Access", 48.8584, 2.2945, "observation", 4200, 2),
    ("louvre", "Louvre Museum", 48.8606, 2.3376, "museum", 2400, 3),
    ("seine-cruise", "Seine River Cruise", 48.8600, 2.2930, "cruise", 1800, 1),
    ("versailles", "Palace of Versailles Day Trip", 48.8049, 2.1204, "daytrip", 6500, 7),
    ("disneyland", "Disneyland Paris", 48.8722, 2.7758, "park", 9800, 9),
    ("orsay", "Musée d'Orsay", 48.8600, 2.3266, "museum", 1900, 2.5),
    ("montmartre-walk", "Montmartre & Sacré-Cœur Walking Tour", 48.8867, 2.3431, "tour", 2600, 2.5),
    ("arc-triomphe", "Arc de Triomphe Rooftop", 48.8738, 2.2950, "observation", 1700, 1),
    ("notre-dame", "Notre-Dame & Île de la Cité Walk", 48.8530, 2.3499, "tour", 2200, 2),
    ("moulin-rouge", "Moulin Rouge Show", 48.8841, 2.3322, "show", 13500, 2),
    ("crazy-horse", "Crazy Horse Cabaret", 48.8667, 2.3014, "show", 11000, 2),
    ("montparnasse", "Montparnasse Tower Observation Deck", 48.8421, 2.3220, "observation", 1900, 1),
    ("catacombs", "Paris Catacombs", 48.8338, 2.3324, "museum", 3100, 1.5),
    ("sainte-chapelle", "Sainte-Chapelle", 48.8554, 2.3450, "museum", 1400, 1),
    ("giverny", "Giverny & Monet's Garden Day Trip", 49.0754, 1.5332, "daytrip", 8400, 6),
    ("loire", "Loire Valley Châteaux Day Trip", 47.4113, 1.1855, "daytrip", 14500, 11),
    ("marais-food-tour", "Le Marais Food Tour", 48.8590, 2.3620, "tour", 6200, 3),
    ("pompidou", "Centre Pompidou", 48.8607, 2.3522, "museum", 1500, 2),
    ("dinner-cruise", "Seine Dinner Cruise", 48.8483, 2.3660, "cruise", 9500, 2.5),
    ("parc-asterix", "Parc Astérix", 49.1340, 2.5714, "park", 6100, 8),
    ("bike-tour", "Paris Highlights Bike Tour", 48.8556, 2.2986, "tour", 3200, 3.5),
]
FAME = {"eiffel-tower": 1.0, "louvre": 0.95, "seine-cruise": 0.8, "versailles": 0.8, "disneyland": 0.75, "orsay": 0.6,
        "montmartre-walk": 0.6, "arc-triomphe": 0.55, "notre-dame": 0.5, "moulin-rouge": 0.5, "dinner-cruise": 0.45,
        "catacombs": 0.45, "montparnasse": 0.35, "sainte-chapelle": 0.35, "giverny": 0.35, "parc-asterix": 0.35,
        "crazy-horse": 0.3, "marais-food-tour": 0.3, "pompidou": 0.3, "bike-tour": 0.3, "loire": 0.25}
TASTE = {
    "family": {"likes": {"disneyland", "parc-asterix", "eiffel-tower", "seine-cruise", "montparnasse", "arc-triomphe", "versailles", "bike-tour"},
               "dislikes": {"moulin-rouge", "crazy-horse", "catacombs", "marais-food-tour"}},
    "couple": {"likes": {"dinner-cruise", "moulin-rouge", "seine-cruise", "eiffel-tower", "montmartre-walk", "giverny", "sainte-chapelle", "crazy-horse"},
               "dislikes": {"disneyland", "parc-asterix"}},
    "friends": {"likes": {"catacombs", "bike-tour", "montmartre-walk", "moulin-rouge", "marais-food-tour", "disneyland", "versailles"},
                "dislikes": {"sainte-chapelle", "giverny"}},
    "solo": {"likes": {"louvre", "orsay", "pompidou", "sainte-chapelle", "notre-dame", "catacombs", "marais-food-tour", "montmartre-walk"},
             "dislikes": {"disneyland", "parc-asterix", "dinner-cruise"}},
}
N_SESSIONS = 9_000
N_ATTEMPTS = 11_000
