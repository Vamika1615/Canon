"""A supplier's new sheet replaces its old rates without deleting them; rates past their end date are marked expired."""
from samesame.catalogue.view import versioned

APPLIED = [{"id": "jan"}, {"id": "feb"}]


def _r(imp, price, frm=None, to=None, room="r1", sup="Curlew"):
    return {"import_id": imp, "source_supplier": sup, "room_id": room, "plan": "BB", "meal": "BB", "occupancy": None,
            "season_from": frm, "season_to": to, "days": None, "price": price}


def test_a_later_sheet_supersedes_the_same_rate_and_keeps_the_old_one():
    out = versioned([_r("jan", 100), _r("feb", 105)], APPLIED, today="2026-12-21")
    assert [(r["price"], r["status"]) for r in out] == [(100, "superseded"), (105, "current")]
    assert out[0]["superseded_by"] == "feb"


def test_other_dates_or_another_supplier_supersede_nothing():
    out = versioned([_r("jan", 100, "2027-01-01", "2027-01-31"), _r("feb", 110, "2027-02-01", "2027-02-28"),
                     _r("feb", 90, sup="Lapwing")], APPLIED, today="2026-12-21")
    assert all(r["status"] == "current" for r in out)


def test_past_end_date_is_expired():
    out = versioned([_r("jan", 100, "2026-01-01", "2026-03-31")], APPLIED, today="2026-12-21")
    assert out[0]["status"] == "expired"
