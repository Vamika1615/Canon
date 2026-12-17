"""Rate DNA: read a supplier's free-text rate plan ("Incl. ABF cxl free till 72h", "RO NRF", "ROOM W/ ABF REFUNDABLE")
into the terms that decide what a rate is really worth: board, cancellation and its window.

Rules only, no LLM: rate text is a small closed vocabulary, so a word table reads it in microseconds and is fully
auditable. The same room is then compared across suppliers on the same terms (True Price), never sticker vs sticker.

A rate that says "refundable" without a window takes the window from the supplier's contract (a platform keeps one
per supplier); `window_source` records which it was, so the UI can say "window from contract".
"""
import re

BOARDS = [  # most specific first
    ("AI", r"\ball[- ]?inc(lusive)?\b|\bai\b"),
    ("FB", r"\bfull[- ]?board\b|\bfb\b"),
    ("HB", r"\bhalf[- ]?board\b|\bhb\b|\bbreakfast (and|&|\+) dinner\b|\bmap\b"),
    ("BB", r"\bbb\b|\bb&b\b|\bbed (and|&) breakfast\b|\babf\b|\bbreakfast\b|\bbkfst\b|\bcp\b|\bw/ ?bf\b"),
    ("RO", r"\bro\b|\broom[- ]?only\b|\bep\b|\bno meals?\b|\bwithout breakfast\b|\bbed only\b"),
]
BOARD_NAMES = {"RO": "Room only", "BB": "Breakfast", "HB": "Half board", "FB": "Full board", "AI": "All inclusive"}
NRF = r"\bnrf\b|non[- ]?ref(undable)?\b|\bno refunds?\b|\bnon[- ]?cancell?able\b"
FREE = r"\bfc\b|\bfree (cancell?ation|cxl|cancel)\b|\bcxl free\b|\bcancel free\b|\brefundable\b|\bflex(ible)?\b"
HOURS = r"(\d+)\s*(h|hrs?|hours?)\b"
DAYS = r"(\d+)\s*(d|days?)\b"

# What each supplier's contract says when a rate is refundable but its text gives no window (days before arrival).
CONTRACT_CANCEL_DAYS = {"mynah": 7, "hornbill": 7, "heron": 7, "sunbird": 3, "kestrel": 3, "bulbul": 3}
CONTRACT_PAY_DAYS = {"bulbul": 3}          # pay-later terms come from the contract, not the rate text


def parse(text: str, supplier_id: str | None = None) -> dict:
    """{board, board_name, refundable, refundable_days, window_source, pay_due_days, confidence}."""
    t = re.sub(r"\s+", " ", (text or "").lower().replace("_", " ")).strip()
    board = next((code for code, pat in BOARDS if re.search(pat, t)), None)
    nrf = bool(re.search(NRF, t))
    free = not nrf and bool(re.search(FREE, t))
    days, source = None, None
    if free:
        if m := re.search(HOURS, t):
            days, source = max(1, round(int(m.group(1)) / 24)), "stated"
        elif m := re.search(DAYS, t):
            days, source = int(m.group(1)), "stated"
        else:
            days, source = CONTRACT_CANCEL_DAYS.get(supplier_id or "", 7), "contract"
    conf = 1.0
    if board is None:
        conf -= 0.4                       # unknown board: priced as room only, flagged
    if not nrf and not free:
        conf -= 0.4                       # cancellation not stated: treated as non-refundable, flagged
    return {"board": board or "RO", "board_name": BOARD_NAMES[board or "RO"], "refundable": free,
            "refundable_days": days, "window_source": source,
            "pay_due_days": CONTRACT_PAY_DAYS.get(supplier_id or ""), "confidence": round(conf, 2)}


def apply(offers: list[dict]) -> list[dict]:
    """Offer rows with board / refundable_days / pay_due_days re-read from raw_rate (the feed's own structured fields,
    where a supplier sends them, are kept only for evaluation as feed_*)."""
    out = []
    for o in offers:
        d = parse(o["raw_rate"], o["supplier_id"])
        out.append({"offer_id": o["offer_id"], "board": d["board"], "refundable_days": d["refundable_days"],
                    "pay_due_days": d["pay_due_days"], "window_source": d["window_source"], "rate_confidence": d["confidence"]})
    return out


def accuracy(offers: list[dict], parsed: list[dict]) -> dict:
    by = {p["offer_id"]: p for p in parsed}
    n = len(offers)
    board = sum(by[o["offer_id"]]["board"] == o["board"] for o in offers)
    refund = sum((by[o["offer_id"]]["refundable_days"] is None) == (o["refundable_days"] is None) for o in offers)
    window = sum(by[o["offer_id"]]["refundable_days"] == o["refundable_days"] for o in offers)
    stated = sum(by[o["offer_id"]]["window_source"] == "stated" for o in offers)
    contract = sum(by[o["offer_id"]]["window_source"] == "contract" for o in offers)
    return {"offers": n, "distinct_texts": len({o["raw_rate"] for o in offers}), "board": round(board / n, 4),
            "refundable": round(refund / n, 4), "window": round(window / n, 4), "window_stated": stated, "window_from_contract": contract,
            "low_confidence": sum(p["rate_confidence"] < 1 for p in parsed)}
