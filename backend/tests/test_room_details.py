"""Room details beyond type, bed and view: who fits, smoking, and the sheet's tax and rate-plan columns."""
from samesame.ingest import sheet as S
from samesame.matching import rooms as R


def test_occupancy_and_smoking_from_the_name():
    assert R.details("Family Room 2A+2C") == {"adults": 2, "children": 2, "max_occupancy": 4, "smoking": None}
    assert R.details("FAMILY ROOM (2 Adults + 2 Kids)")["max_occupancy"] == 4
    assert R.details("Triple Room")["max_occupancy"] == 3
    assert R.details("DLX KG NS")["smoking"] is False
    assert R.details("Superior King Smoking")["smoking"] is True
    assert R.details("Standard Twin") == {"adults": None, "children": None, "max_occupancy": None, "smoking": None}   # unknown, not assumed


def test_sheet_columns_for_occupancy_tax_and_rate_plan():
    csv = ("PROP_NM,LAT,LON,RM_CAT,BRD,ADT,CHD,Smoking,Taxes,Rate Plan,NETT\n"
           "Gulf Inn Hotel,25.2711,55.3189,Superior King,BB,2,1,Non-smoking,Included,Early Bird,7000\n").encode()
    rows, info = S.parse_rows(csv, "x.csv")
    assert {"adults", "children", "smoking", "tax", "plan"} <= set(info["columns"])
    r = rows[0]
    assert (r["adults"], r["children"], r["smoking"], r["tax"], r["plan"]) == (2, 1, "Non-smoking", "Included", "Early Bird")


def test_footnotes_and_validity_dates_on_a_flat_sheet():
    csv = ("HTL_NM,LAT,LON,RM_CAT,BRD,NETT,Valid From,Valid To\n"
           "Gulf Inn Hotel,25.2711,55.3189,Superior King,BB,7000,01/01/2027,31/03/2027\n"
           "Gulf Inn Hotel,25.2711,55.3189,Standard Twin,RO,5000,,\n"
           "Rates valid for minimum 3 nights.\n"
           "All prices subject to 5% tax.\n"
           "Extra bed charge AED 150 per night\n"
           "Rates valid 01 Jan 2027 - 30 Apr 2027\n").encode()
    rows, info = S.parse_rows(csv, "x.csv")
    assert len(rows) == 2 and len(info["notes"]) == 4                    # footnotes are not hotels
    L = S._flat_listings(rows, "AED", info["notes"])
    kinds = {c["kind"] for c in L[0]["conditions"]}
    assert {"min_stay", "tax", "extra_bed", "validity"} <= kinds
    r = {x["room"]: x for x in L[0]["rates"]}
    assert (r["Superior King"]["season_from"], r["Superior King"]["season_to"]) == ("2027-01-01", "2027-03-31")   # its own dates
    assert (r["Standard Twin"]["season_from"], r["Standard Twin"]["season_to"]) == ("2027-01-01", "2027-04-30")   # the sheet's note
