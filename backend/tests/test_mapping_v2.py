"""Mapping v2: Rate DNA, the room model and the tour model (built by the pipeline into data/build)."""
import json

import numpy as np
import pytest

from samesame import config, store
from samesame.matching import rate_dna, room_model
from samesame.variants import dna, tour_model


@pytest.mark.parametrize("text,board,days,source", [
    ("RO NRF", "RO", None, None),
    ("Incl. ABF cxl free till 72h", "BB", 3, "stated"),
    ("ROOM W/ ABF REFUNDABLE", "BB", 7, "contract"),
    ("HB free cxl 48 hrs", "HB", 2, "stated"),
    ("All Inclusive non-refundable", "AI", None, None),
    ("Bed and Breakfast Free Cancellation", "BB", 7, "contract"),
])
def test_rate_dna_reads_board_and_cancellation(text, board, days, source):
    d = rate_dna.parse(text, "mynah")
    assert (d["board"], d["refundable_days"], d["window_source"]) == (board, days, source)


def test_rate_dna_flags_what_it_cannot_read():
    assert rate_dna.parse("Special rate", "kestrel")["confidence"] < 1


def _json(name):
    return json.loads((config.BUILD / f"{name}.json").read_text(encoding="utf-8"))


def test_rate_dna_matches_the_feed_and_drives_the_app():
    rd = _json("rooms")["rate_dna"]
    assert rd["board"] == rd["refundable"] == rd["window"] == 1.0
    assert all("window_source" in o for o in store.get().offer.values())


def test_room_model_never_adds_a_wrong_merge():
    r = _json("rooms")
    assert r["combined"]["false_merges"] == 0
    assert r["combined"]["recall"] >= r["parser"]["recall"]
    assert r["suggested_right"] >= 0.8 * r["suggested"]


def test_room_never_merge_rule():
    x = np.zeros((4, len(room_model.FEATURES)))
    x[0, 1] = -1                                      # both state a different bed
    x[1, 2] = -1                                      # different view
    x[2, room_model.FEATURES.index("same_supplier")] = 1
    assert room_model.never_merge(x).tolist() == [True, True, True, False]


def test_unread_room_reaches_review_with_the_models_pick():
    from samesame import review
    items, _ = review._items()
    rooms = [i for i in items if i.entity_type == "room" and any("room model" in r.lower() for r in i.reasons)]
    assert rooms, "rooms named only after the hotel should be in the queue with the model's suggestion"


def test_tour_dna_v2_fields():
    d = dna.extract("Hatta Mountain Day Trip | Private Car With Lunch", "Refundable to 24h. Lunch included.")
    assert d["pickup"] == "Private hotel pickup" and d["group"] == "Private"
    assert dna.extract("Desert safari (SIC)", "Shared 4x4, evening")["group"] == "Shared"
    assert dna.extract("City walk", "English-speaking guide")["language"] == "English"


def test_tour_model_precision_and_blocking():
    t = _json("tours")
    assert t["combined"]["false_merges"] == 0
    assert t["pairs_compared"] < t["pairs_without_blocking"] / 10
    assert t["benchmark"]["pairs_scored"] < t["benchmark"]["pairs_without_blocking"] / 100
    x = np.zeros((2, len(tour_model.FEATURES)))
    x[0, 0] = -1                                      # different pickup
    assert tour_model.never_merge(x).tolist() == [True, False]
