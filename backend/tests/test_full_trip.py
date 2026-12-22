"""Full trip bundles: must-dos come from bookings, every leg has a way there, and the price follows the bundle rule."""
import pytest
from fastapi.testclient import TestClient

from samesame import service
from samesame.api.app import app
from samesame.remix import full_trip as FT


def test_must_dos_are_read_from_bookings():
    md = FT.must_dos("family")
    assert md == sorted(md, key=lambda m: -m["share"])
    assert all(m["must_do"] == (m["share"] >= FT.MUST_DO_SHARE) for m in md)
    assert md[0]["must_do"] and abs(sum(m["share"] for m in md) - 1) < 0.01


def test_plan_has_arrival_days_and_departure_and_every_leg_covered():
    r = FT.plan(service.demo_hotel(), nights=3)
    assert [d["label"] for d in (r["days"][0], r["days"][-1])] == ["Arrive", "Depart"] and len(r["days"]) == 4
    stops = [e for d in r["days"] for e in d.get("stops", [])]
    assert stops and all(e["activity"]["must_do"] for e in stops)
    for e in stops:
        a = e["activity"]
        assert a["pickup"] or (e["out"] and e["back"]) or a["own_way"]   # pickup included, a car each way, or said plainly
    for d in r["days"]:
        assert len(d.get("stops", [])) <= FT.MAX_PER_DAY


def test_price_follows_the_bundle_rule():
    r = FT.plan(service.demo_hotel(), nights=3)
    assert r["tbo_cost"] < r["sell"] < r["separate"]
    assert r["agent_saving_inr"] == pytest.approx(r["separate"] - r["sell"], abs=0.02)
    assert (r["status"] == "ready") == (r["reasons"] == ["passes every guardrail"])


def test_add_and_drop_and_bad_input():
    h = service.demo_hotel()
    base = FT.plan(h, nights=3)
    first = base["days"][1]["stops"][0]["activity"]["attraction_id"]
    dropped = FT.plan(h, nights=3, drop=(first,))
    assert first not in {e["activity"]["attraction_id"] for d in dropped["days"] for e in d.get("stops", [])}
    extra = base["more"][0]["attraction_id"]
    added = FT.plan(h, nights=3, add=(extra,))
    assert extra in {e["activity"]["attraction_id"] for d in added["days"] for e in d.get("stops", [])}
    c = TestClient(app)
    assert c.get("/api/trips/plan", params={"hotel": "nope"}).status_code == 404
    assert c.get("/api/trips/plan", params={"hotel": h, "nights": 30}).status_code == 400
    assert c.get("/api/trips/hotels").json()


def test_approve_undo_and_lapse_when_the_trip_changes():
    c = TestClient(app)
    h = service.demo_hotel()
    body = {"hotel": h, "nights": 3, "party": "family", "decision": "approve"}
    assert FT.plan(h, nights=3)["status"] == "ready"
    row = c.post("/api/trips/decide", json=body).json()
    r = FT.plan(h, nights=3)
    assert r["decision"]["decision"] == "approve" and r["decision"]["audit_id"] == row["audit_id"]
    other = FT.plan(h, nights=3, drop=(r["days"][1]["stops"][0]["activity"]["attraction_id"],))
    assert other["trip_id"] != r["trip_id"] and other["decision"] is None          # a different trip is a different approval
    c.post(f"/api/remix/approvals/undo/{row['audit_id']}")
    assert FT.plan(h, nights=3)["decision"] is None
    assert c.post("/api/trips/decide", json={**body, "nights": 5}).status_code == 400   # blocked trips can't be approved
    assert c.post("/api/trips/decide", json={**body, "decision": "maybe"}).status_code == 400
