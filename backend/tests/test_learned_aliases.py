"""People's decisions become per-supplier aliases: the next sheet from the same supplier doesn't ask again, and
undoing the decision forgets it."""
from fastapi.testclient import TestClient

from samesame.api.app import app

HEAD = "Hotel Name,Address,Latitude,Longitude,Tel,Stars,Room Type,Board,Net Rate (INR),Cancellation\n"
LEVA = "LEVA H&S DT,\"Al Wasl, Dubai\",25.19845,55.26502,,4.0,{room},RO,{price},NRF\n"


def _sheet(price: int) -> bytes:
    rows = [LEVA.format(room=r, price=price + i * 900) for i, r in enumerate(["CAT A1", "CAT B2", "Superior 1 King Bed"])]
    return (HEAD + "".join(rows)).encode()


def _up(c, data, fn):
    r = c.post("/api/imports", files={"file": (fn, data)}, data={"supplier": "Wagtail"})
    r.raise_for_status()
    return r.json()["import"]


def _get(c, iid):
    j = c.get(f"/api/imports/{iid}").json()
    return j.get("import", j)


def test_a_decision_is_remembered_for_the_next_sheet_and_forgotten_on_undo():
    c = TestClient(app)
    a = _up(c, _sheet(9000), "wagtail_jan.csv")
    h = a["hotels"][0]
    leva = next(x for x in h["candidates"] if "Leva" in (x["name"] or "")) if h["candidates"] else None
    assert leva, "Leva should be among the candidates"
    h = c.post(f"/api/imports/{a['meta']['id']}/decide", json={"sheet_id": h["sheet_id"], "kind": "hotel", "value": leva["cluster_id"]}).json()["hotels"][0]
    hotel_audit = h["audit_id"]
    odd = [r for r in h["rooms"] if r["status"] == "person"]
    assert odd, "CAT A1 can't be read: a person maps it"
    room = h["options"][0]
    c.post(f"/api/imports/{a['meta']['id']}/decide", json={"sheet_id": h["sheet_id"], "kind": "room", "value": room["room_id"], "room": odd[0]["raw"]})

    b = _up(c, _sheet(9400), "wagtail_feb.csv")
    hb = b["hotels"][0]
    assert hb["final"] and hb["final"]["id"] == leva["cluster_id"] and hb["learned"]
    rb = next(r for r in hb["rooms"] if r["raw"] == odd[0]["raw"])
    assert rb["status"] == "mapped" and rb["room_id"] == room["room_id"] and rb.get("learned")

    assert c.post(f"/api/imports/decisions/undo/{hotel_audit}").status_code == 200
    hb = _get(c, b["meta"]["id"])["hotels"][0]
    assert not hb.get("learned")                       # the hotel decision is gone, so is what it taught
