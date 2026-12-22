"""Sightseeing sheets are imported on their own: rows become tour products by Tour DNA; ambiguous rows go to a person;
applied rows show up on the product; and hotel / sightseeing sheets sent to the wrong importer are refused plainly."""
from fastapi.testclient import TestClient

from samesame import config
from samesame.api.app import app

KITE = config.ROOT / "example_sheets" / "Kite_Tours_Dubai_sightseeing_2027_SYNTHETIC.csv"
HOTEL = (config.ROOT / "example_sheets" / "Lapwing_Dubai_net_rates_2027_SYNTHETIC.csv").read_bytes()


def test_kite_sheet_resolves_to_products():
    c = TestClient(app)
    v = c.post("/api/tour-imports/samples/kite").json()["import"]
    by = {t["title"]: t for t in v["tours"]}
    assert v["currency"] == "AED"
    assert by["Desert Safari PRIVATE 4x4"]["variant_id"] == "desert-safari-g2"
    assert by["Red Dunes Desert Safari - Evening"]["variant_id"] == "desert-safari-g3"
    assert by["Helicopter Tour 12 min Shared"]["variant_id"] == "helicopter-g2"
    assert by["Burj Khalifa At The Top"]["status"] == "review"          # doesn't say which slot: a person decides
    assert by["Global Village Evening with private transfer"]["status"] == "new"
    assert by["Dubai Butterfly Garden Entry"]["status"] == "review" and by["Dubai Butterfly Garden Entry"]["attraction_id"] is None
    # tour imports never appear among hotel imports
    assert all(m["id"] != v["id"] for m in c.get("/api/imports").json()["imports"])
    assert c.get(f"/api/imports/{v['id']}").status_code == 404


def test_a_person_decides_and_applied_rows_appear_on_the_product():
    c = TestClient(app)
    v = c.post("/api/tour-imports/samples/kite").json()["import"]
    # the row that says no slot waits for a person ("- Sunset" names its slot and matches on its own)
    row = next(t for t in v["tours"] if t["title"] == "Burj Khalifa At The Top")
    assert row["status"] == "review"
    v = c.post(f"/api/tour-imports/{v['id']}/decide", json={"row_id": row["id"], "value": "burj-khalifa-g1"}).json()
    row = next(t for t in v["tours"] if t["id"] == row["id"])
    assert row["status"] == "matched" and row["decided"]
    assert c.get("/api/discover/burj-khalifa-g1").json()["sheet_offers"] == []          # draft: not on the product yet
    c.post(f"/api/tour-imports/{v['id']}/apply")
    offers = c.get("/api/discover/burj-khalifa-g1").json()["sheet_offers"]
    assert [o["price"] for o in offers] == [170.0] and offers[0]["supplier"] == "Kite Tours"
    c.post(f"/api/tour-imports/decisions/undo/{row['audit_id']}")
    assert c.get("/api/discover/burj-khalifa-g1").json()["sheet_offers"] == []


def test_wrong_importer_is_refused_plainly():
    c = TestClient(app)
    r = c.post("/api/tour-imports", files={"file": ("lapwing.csv", HOTEL)})
    assert r.status_code == 400 and "hotel rate sheet" in r.json()["detail"]
    r = c.post("/api/imports", files={"file": ("kite.csv", KITE.read_bytes())})
    assert r.status_code == 400 and "sightseeing sheet" in r.json()["detail"]
