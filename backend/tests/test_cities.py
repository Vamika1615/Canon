"""Several cities in one catalogue: each page asks for one city, Find searches all of them, one import door takes any
sheet, and a sheet covering several cities is split by city."""
from fastapi.testclient import TestClient

from samesame import config
from samesame.api.app import app

c = TestClient(app)
STORK = (config.ROOT / "example_sheets" / "Stork_Dubai_Paris_net_rates_2027_SYNTHETIC.csv").read_bytes()
KITE = (config.ROOT / "example_sheets" / "Kite_Tours_Dubai_sightseeing_2027_SYNTHETIC.csv").read_bytes()


def test_meta_lists_both_cities():
    ids = [x["id"] for x in c.get("/api/meta").json()["cities"]]
    assert ids == ["dubai", "paris"]


def test_pages_stay_in_their_city():
    paris = c.get("/api/hotels/search", params={"city": "paris"}).json()
    assert paris["params"]["city"] == "Paris" and paris["samesame"]
    dubai_ids = {h["hotel_id"] for h in c.get("/api/trips/hotels", params={"city": "dubai"}).json()}
    assert not dubai_ids & {h["hotel_id"] for h in c.get("/api/trips/hotels", params={"city": "paris"}).json()}
    r = c.get("/api/discover", params={"city": "paris", "party": "couple"}).json()
    assert r["zone"] == "opera" and r["model"]["products"] == len(r["items"])
    assert c.get("/api/discover", params={"city": "dubai", "zone": "opera"}).status_code in (400, 422)   # zone of the other city


def test_paris_bundle_finds_its_must_do_from_bookings():
    hid = next(h["hotel_id"] for h in c.get("/api/trips/hotels", params={"city": "paris"}).json() if h["default"])
    p = c.get("/api/trips/plan", params={"hotel": hid, "nights": 4, "party": "couple"}).json()
    sights = [s["activity"]["attraction_id"] for d in p["days"] for s in d.get("stops", [])]
    assert "eiffel-tower" in sights and p["city"] == "paris"
    assert [b["step"] for b in p["basis"]][:2] == ["Must-dos", "Which tour of each sight"]
    assert [m["rank"] for m in p["more"]] == sorted(m["rank"] for m in p["more"])         # ranker's order


def test_find_reads_hotels_cities_and_trips():
    r = c.get("/api/find", params={"q": "marriott"}).json()
    assert r["hotels"] and all("marriott" in h["name"].lower() for h in r["hotels"][:3]) and not r["sights"]
    r = c.get("/api/find", params={"q": "family 5 nights paris disneyland"}).json()
    assert r["trip"]["city"] == "paris" and r["trip"]["nights"] == 5 and r["trip"]["party"] == "family"
    assert "disneyland" in r["trip"]["add"]
    r = c.get("/api/find", params={"q": "5 star paris"}).json()
    assert r["hotels"] and all(h["city"] == "paris" and h["star"] >= 5 for h in r["hotels"])


def test_one_import_door_tells_hotels_from_tours():
    assert c.post("/api/import", files={"file": ("kite.csv", KITE)}).json()["kind"] == "tours"
    r = c.post("/api/import", files={"file": ("stork.csv", STORK)}, data={"supplier": "Stork"}).json()
    assert r["kind"] == "hotels"
    v = c.get(f"/api/imports/{r['id']}").json()
    assert {x["id"]: x["hotels"] for x in v["cities"]} == {"dubai": 3, "paris": 3}
    # rows without coordinates are placed by the City column, and matched only against that city
    assert all(h["city"] == "paris" for h in v["hotels"] if h["lat"] is None)
