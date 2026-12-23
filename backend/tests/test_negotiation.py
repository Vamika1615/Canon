"""Negotiation assistant: premiums are measured against identical products only, the supplier's file hides peer
prices, and a filled-in reply is measured against the price and target it answered."""
import csv
import io
import statistics

from fastapi.testclient import TestClient

from canon import negotiation as N
from canon.api.app import app


def _top(cid="dubai"):
    return N.overview(cid)["suppliers"][0]["supplier_id"]


def test_premium_is_against_identical_offers_at_least_as_flexible():
    G = N._groups("dubai")
    sup = _top()
    for x in N.lines("dubai")[sup][:200]:
        g = G[x["key"]]
        me = next(o for o in g["offers"] if o["id"] == x["ref"])
        peers = {}
        for o in g["offers"]:
            if o["supplier"] != sup and o["cancel_rank"] >= me["cancel_rank"]:
                peers[o["supplier"]] = min(peers.get(o["supplier"], o["price"]), o["price"])
        assert abs(x["market"] - statistics.median(peers.values())) < 0.01
        assert x["overpriced"] == (x["price"] / x["market"] - 1 >= N.OVERPRICED)
        assert (x["target"] == x["market"]) if x["overpriced"] else x["target"] is None


def test_overview_ranks_suppliers_by_money_at_stake():
    o = N.overview("paris")
    stakes = [s["at_stake"] for s in o["suppliers"]]
    assert stakes == sorted(stakes, reverse=True) and o["at_stake"] == sum(stakes)
    for s in o["suppliers"]:
        assert 0 <= s["overpriced"] <= s["compared"]


def test_rate_request_shows_target_but_never_peer_prices():
    sup = _top()
    rows = list(csv.reader(io.StringIO(N.rate_request("dubai", sup))))
    assert rows[1] == N.REQUEST_HEADERS
    over = [x for x in N.lines("dubai")[sup] if x["overpriced"]]
    assert len(rows) - 2 == len(over)
    assert not any("market" in h.lower() or "cheapest" in h.lower() or "peer" in h.lower() for h in rows[1])


def test_reply_round_is_measured_and_kept():
    sup = _top()
    rows = list(csv.reader(io.StringIO(N.rate_request("dubai", sup))))
    head, body = rows[1], rows[2:6]
    i_cur, i_tgt, i_new = head.index("Current rate (INR)"), head.index("Target rate (INR)"), head.index("Revised rate (INR)")
    body[0][i_new] = body[0][i_tgt]                                        # meets the target
    body[1][i_new] = str((float(body[1][i_cur]) + float(body[1][i_tgt])) / 2)  # meets half the ask
    body[2][i_new] = body[2][i_cur]                                        # holds its price
    buf = io.StringIO()
    csv.writer(buf).writerows([head, *body])
    c = TestClient(app)
    r = c.post(f"/api/negotiation/{sup}/reply", data={"city": "dubai"}, files={"file": ("reply.csv", buf.getvalue().encode())})
    assert r.status_code == 200, r.text
    m = r.json()["measure"]
    assert m["answered"] == 3 and m["met_target"] == 1 and m["cut"] == 2 and m["raised"] == 0
    asked = [float(b[i_cur]) - float(b[i_tgt]) for b in body[:3]]
    assert abs(m["ask_achieved"] - (asked[0] + asked[1] / 2) / sum(asked)) < 0.01
    assert len(c.get(f"/api/negotiation/{sup}?city=dubai").json()["history"]) == 1
    assert c.delete(f"/api/negotiation/{sup}/rounds?city=dubai").json()["ok"]
    assert c.get(f"/api/negotiation/{sup}?city=dubai").json()["history"] == []


def test_bad_replies_and_unknown_suppliers_are_refused():
    c = TestClient(app)
    sup = _top()
    assert c.post(f"/api/negotiation/{sup}/reply", data={"city": "dubai"}, files={"file": ("x.csv", b"a,b\n1,2\n")}).status_code == 400
    assert c.get("/api/negotiation/nobody?city=dubai").status_code == 404
    assert c.get(f"/api/negotiation/{sup}/brief.md?city=dubai").text.startswith("# Negotiation brief")
