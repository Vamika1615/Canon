"""Two suppliers' sheets for the same hotels and rooms, written differently, end up as one catalogue entry each.

Lapwing (CSV) writes every room its own way ("Sup. Room, Double (King), City View"), rows shuffled; Curlew (XLSX) uses short codes ("SUP KG CV"), other headers, another phone
format and coordinates a few metres off. Two of the hotels are new to the catalogue: Lapwing adds them, and Curlew
must land on those same hotels and rooms.
"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from samesame.api.app import app
from samesame.ingest import layouts

SHEETS = Path(__file__).resolve().parents[2] / "example_sheets"
A, B = "Lapwing_Dubai_net_rates_2027_SYNTHETIC.csv", "Curlew_hotel_contract_2027_SYNTHETIC.xlsx"


def test_excel_numbers_keep_their_decimals():
    assert layouts._cell(25.2688123) == "25.2688123"          # coordinates were cut to 2 decimals (~400 m off)
    assert layouts._cell(6900.0) == "6900"


@pytest.mark.skipif(not (SHEETS / B).exists(), reason="sample sheets not present")
def test_two_differently_written_sheets_make_one_catalogue():
    c = TestClient(app)

    def up(fn):
        r = c.post("/api/imports", files={"file": (fn, (SHEETS / fn).read_bytes())})
        r.raise_for_status()
        return r.json()["import"]

    a = up(A)
    assert a["summary"]["matched"] == 4 and a["summary"]["new"] == 2
    assert c.post(f"/api/imports/{a['meta']['id']}/apply").status_code == 200
    b = up(B)
    s = b["summary"]
    assert s["new"] == 0 and s["matched"] + s["review"] == 6           # every hotel lands on one already in the catalogue
    assert s["rooms_new"] == 0                                         # and no room becomes a second copy
    added = {h["final"]["name"] for h in a["hotels"] if h["final"]["kind"] == "new"}
    for h in b["hotels"]:
        if h["decision"] != "review":
            assert all(r["status"] == "mapped" for r in h["rooms"]), h["name"]
    assert {h["candidates"][0]["name"] for h in b["hotels"] if h["candidates"][0]["kind"] == "imported"} == added
