"""The daily source: every upload lands in two SQLite tables, by day, in the supplier's own words, and history stays."""
import sqlite3
from datetime import date, timedelta

from fastapi.testclient import TestClient

from samesame import config
from samesame.api.app import app
from samesame.catalogue import imports as I
from samesame.catalogue import ratesdb

HOTEL_HEAD = ",".join(ratesdb.TEMPLATES["hotels"])
TOUR_HEAD = ",".join(ratesdb.TEMPLATES["tours"])
TODAY = date.today().isoformat()


def hotel_sheet(dubai_price, paris_price, room="Superior King"):
    return "\n".join([HOTEL_HEAD,
        f"Hyatt Place Baniyas Sq.,Dubai,Baniyas Square,25.2688,55.30547,,4,{room},BB,2,2027-01-01,2027-12-31,{dubai_price},AED,Free until 7 days",
        f"Ibis Gare de l'Est,Paris,197 Rue La Fayette,48.8795,2.3625,,3,Std Dbl,RO,2,2027-01-01,2027-12-31,{paris_price},EUR,Non-refundable"])


def tour_sheet(dubai_price, paris_price):
    return "\n".join([TOUR_HEAD,
        f"D1,Evening Desert Safari,Dubai,Dune bashing,Shared hotel pickup,15:30,6 hrs,BBQ dinner,2027-01-01,2027-12-31,{dubai_price},90,AED,Free until 24 h",
        f"P1,Eiffel Tower Summit Ticket,Paris,Summit access,,10:00,2 hrs,,2027-01-01,2027-12-31,{paris_price},20,EUR,Non-refundable"])


def send(c, text, supplier):
    r = c.post("/api/import", files={"file": (f"{supplier}.csv", text.encode())}, data={"supplier": supplier})
    assert r.status_code == 200, r.text
    return r.json()


def test_two_suppliers_two_cities_one_hotels_table_and_one_tours_table():
    c = TestClient(app)
    for s, p in (("Supplier A", 100), ("Supplier B", 110)):
        assert send(c, hotel_sheet(p, p + 1), s)["kind"] == "hotels"
        assert send(c, tour_sheet(p, p + 1), s)["kind"] == "tours"
    con = sqlite3.connect(ratesdb.path())
    assert con.execute("SELECT supplier, city, snapshot_date, net_rate, currency FROM hotel_rates ORDER BY id").fetchall() == [
        ("Supplier A", "Dubai", TODAY, 100, "AED"), ("Supplier A", "Paris", TODAY, 101, "EUR"),
        ("Supplier B", "Dubai", TODAY, 110, "AED"), ("Supplier B", "Paris", TODAY, 111, "EUR")]
    assert con.execute("SELECT supplier, city, tour_name, pickup, start_time, adult_net, child_net, currency, valid_to FROM sightseeing_rates "
                       "WHERE supplier = 'Supplier A' ORDER BY id").fetchall() == [
        ("Supplier A", "Dubai", "Evening Desert Safari", "Shared hotel pickup", "15:30", 100, 90, "AED", "2027-12-31"),
        ("Supplier A", "Paris", "Eiffel Tower Summit Ticket", None, "10:00", 101, 20, "EUR", "2027-12-31")]
    con.close()
    # every template column is read, none left over
    v = c.get(f"/api/imports/{I.list_meta()[0]['id']}").json()
    assert v["sheet"]["unused_columns"] == []
    row = c.get("/api/rates/hotels?city=dubai&supplier=supplier a").json()["rows"][0]
    assert (row["hotel_name"], row["room_name"], row["board"], row["occupancy"], row["valid_from"], row["cancellation"], row["rate_plan"]) == (
        "Hyatt Place Baniyas Sq.", "Superior King", "BB", "2", "2027-01-01", "Free until 7 days", None)
    assert c.get("/api/rates/summary").json()["tours"] == {"rows": 4, "suppliers": 2, "days": 1, "latest": TODAY}


def test_history_stays_and_current_takes_the_newest_quote():
    c = TestClient(app)
    old = (date.today() - timedelta(days=3)).isoformat()
    a = send(c, hotel_sheet(100, 200), "Supplier A")
    con = sqlite3.connect(ratesdb.path())
    con.execute("UPDATE hotel_rates SET snapshot_date = ?", (old,))
    con.commit()
    con.close()
    price = lambda **q: [r["net_rate"] for r in c.get("/api/rates/hotels", params={"city": "dubai", **q}).json()["rows"]]  # noqa: E731
    assert price() == [100]                                             # nothing sent today: the last sheet still counts
    b = send(c, hotel_sheet(120, 210), "Supplier A")
    assert price() == [120] and price(as_of=old) == [100] and price(uploaded_on=old) == [100]
    fixed = send(c, hotel_sheet(125, 210), "Supplier A")                # corrected the same day
    assert price() == [125] and sorted(price(uploaded_on=TODAY)) == [120, 125]
    c.post(f"/api/imports/{fixed['id']}/remove")
    assert price() == [120]                                             # taking a sheet out brings back the one before it
    c.post(f"/api/imports/{b['id']}/remove")
    assert price() == [100]
    # the very same file again: no second import, but today is on record too
    assert send(c, hotel_sheet(100, 200), "Supplier A") == {"kind": "hotels", "created": False, "id": a["id"]}
    assert ratesdb.days_of(a["id"], "hotels") == [old, TODAY]


def test_one_contract_never_hides_another_from_the_same_supplier():
    c = TestClient(app)
    send(c, hotel_sheet(100, 200, room="Superior King"), "Supplier A")
    send(c, hotel_sheet(150, 200, room="Deluxe King"), "Supplier A")
    assert len(c.get("/api/rates/hotels?city=dubai").json()["rows"]) == 2


def test_real_layouts_keep_every_rate_and_backfill_is_repeatable():
    c = TestClient(app)
    p = config.ROOT / "example_sheets" / "Egret_group_contract_2027_SYNTHETIC.xlsx"
    r = c.post("/api/import", files={"file": (p.name, p.read_bytes())}).json()
    c.post("/api/tour-imports/samples/kite")
    n = I.meta(r["id"])["summary"]["rates"]
    assert len(ratesdb.on_day("hotels", TODAY)) == n and len(ratesdb.current("hotels", as_of="2027-01-01")) > 0
    c.post(f"/api/imports/{r['id']}/recheck")
    assert len(ratesdb.on_day("hotels", TODAY)) == n
    ratesdb.path().unlink()
    filled = ratesdb.backfill()
    assert filled[r["id"]] == n and len(filled) == 2 and ratesdb.backfill() == {}


def test_a_city_we_do_not_cover_keeps_its_own_name():
    assert ratesdb._city(21.16, -86.85, "cancun") == "Cancun"           # not "Paris", the nearest city we have
    assert ratesdb._city(None, None, None, None, "AVA RESORT CANCUN") == ratesdb.UNKNOWN
    assert ratesdb._city(None, None, "DXB") == "Dubai"


def test_templates_download():
    c = TestClient(app)
    for kind in ("hotels", "tours"):
        r = c.get(f"/api/rates/template/{kind}")
        assert r.text.strip().split(",") == ratesdb.TEMPLATES[kind]
    assert c.get("/api/rates/template/boats").status_code == 422
