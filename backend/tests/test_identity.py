"""Hotel identity: renamed listings reach the model, branch names in a different place never auto-merge, and a reviewer
can say "not sure" without teaching the matcher anything."""
import json

from samesame import config
from samesame.matching import hotels as H


def _p(*names, lat=25.2, lng=55.3, phone=None, address=""):
    return H.prep([dict(listing_id=str(i), supplier_id="x", name=n, lat=lat, lng=lng + i * 0.001, address=address, phone=phone,
                        star=4, amenities=[], postcode=None) for i, n in enumerate(names)])


def test_same_brand_different_branch_never_merges():
    P = _p("Hilton Garden Inn Dubai Mall", "Hilton Garden Inn Al Mina", "Ibis Al Barsha", "Ibis Deira")
    assert "different branch location" in H.conflict(P[0], P[1])
    assert "different branch location" in H.conflict(P[2], P[3])


def test_same_place_written_differently_is_no_conflict():
    P = _p("SHERATON DXB MALL OF THE EMIRATES HOTEL", "Sheraton Mall of the Emirates Hotel", "Marriott Marquis Dubai Creek",
           "Marriott Marquis Creek", "Pullman Deira City Centre", "Pullman Port Saeed", "HGI Dubai", "Hilton Garden Inn Dubai Mall")
    for i in (0, 2, 4, 6):
        assert H.conflict(P[i], P[i + 1]) is None, P[i]["name"]


def test_renamed_listing_on_the_same_street_is_compared():
    P = _p("Pullman - Deira City Centre", "Baniyas Residence Royal Hotel", address="Baniyas Road, Port Saeed, Dubai")
    assert (0, 1) in H.block(P)


def test_not_sure_is_kept_apart_and_teaches_nothing(tmp_path, monkeypatch):
    from samesame.matching import cluster
    f = tmp_path / "labels.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in [
        {"action": "label", "audit_id": "au-1", "left": "a", "right": "b", "label": "N"},
        {"action": "label", "audit_id": "au-2", "left": "c", "right": "d", "label": "D"}]), encoding="utf-8")
    monkeypatch.setattr(config, "LABELS_PATH", f)
    assert cluster.human_links() == {frozenset(("c", "d")): False}


def test_review_items_show_evidence():
    from samesame import review
    hotel = [it for it in review.queue() if it.entity_type == "hotel"]
    assert hotel and all(set(it.evidence) == {"for", "against", "missing"} for it in hotel)
