"""Things to do: the learned sightseeing ranking (discover/)."""
import json

from fastapi.testclient import TestClient

from samesame.api.app import app
from samesame.discover import features as F
from samesame.discover import model as M

c = TestClient(app)


def test_every_product_ranked_once():
    r = c.get("/api/discover?party=family&zone=deira").json()
    ids = [i["product_id"] for i in r["items"]]
    assert len(ids) == len(set(ids)) == r["model"]["products"]
    assert [i["rank"] for i in r["items"]] == list(range(1, len(ids) + 1))
    assert all(i["why"] and i["reasons"] for i in r["items"][:10])


def test_top_ten_is_varied():
    for party in F.PARTIES:
        top = c.get(f"/api/discover?party={party}").json()["items"][:10]
        per = {}
        for i in top:
            per[i["attraction_id"]] = per.get(i["attraction_id"], 0) + 1
        assert max(per.values()) <= 2


def test_ranking_depends_on_the_client():
    fam = [i["product_id"] for i in c.get("/api/discover?party=family").json()["items"][:5]]
    cpl = [i["product_id"] for i in c.get("/api/discover?party=couple").json()["items"][:5]]
    assert fam != cpl


def test_cheapest_first_is_sorted_by_price():
    items = c.get("/api/discover?sort=cheapest_first").json()["items"]
    prices = [i["price_pp"] for i in items]
    assert prices == sorted(prices)


def test_bad_inputs_are_400():
    assert c.get("/api/discover?party=pets").status_code == 400
    assert c.get("/api/discover?zone=mars").status_code == 400


def test_model_beats_baselines_on_later_sessions():
    r = json.loads(M.REPORT_PATH.read_text())
    o = r["overall"]
    assert o["canon"]["ndcg_at_10"] > o["cheapest_first"]["ndcg_at_10"]
    assert o["canon"]["ndcg_at_10"] > o["most_booked"]["ndcg_at_10"]
    assert r["test_sessions"] > 1000


def test_time_split_has_no_leak():
    # every window that feeds features ends before the labels it is judged on start
    assert M.TRAIN["features"][1] <= M.TRAIN["labels"][0]
    assert M.TEST["features"][1] <= M.TEST["labels"][0]
    assert M.TRAIN["labels"][1] <= M.TEST["labels"][0]


def test_product_page_lists_every_supplier_listing():
    from fastapi.testclient import TestClient
    from samesame.api.app import app
    c = TestClient(app)
    top = c.get("/api/discover").json()["items"][0]
    p = c.get(f"/api/discover/{top['product_id']}").json()
    assert len(p["listings"]) == top["listings"]
    assert p["price_from"] == top["price_pp"] and sum(l["cheapest"] for l in p["listings"]) >= 1
    assert c.get("/api/discover/no-such-product").status_code == 404
