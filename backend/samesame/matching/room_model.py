"""Room mapping v2: a learned "same room?" model on top of the room parser.

The parser (rooms.py) reads tier / bed / view from a name and groups rooms that state the same ones. It is exact
when a name spells those out, and helpless when it doesn't ("RBR Room", "Rihab Rotana Room"). The model scores every
pair of supplier rooms inside one hotel from signals a person would use:

  name     tier / bed / view agreement (same, unstated, different); fuzzy token similarity of the expanded names;
           character 3-gram TF-IDF similarity (catches "DLX KG" ~ "Deluxe King" style overlap)
  price    Rate DNA puts both rooms on room-only terms, divided by each supplier's own price level, so a room's price
           position is comparable across suppliers; plus whether each is its listing's cheapest room
  context  same supplier (a supplier never sells one room twice), how many suppliers carry the other room

LightGBM, no LLM: ~30k pairs score in well under a second on a CPU. Hard rule on top: two names that both state a
different tier, bed or view are never merged, whatever the score. Scores are out-of-fold, grouped by hotel, so every
room is judged by a model that never saw that hotel's answers.

How the scores are used (precision first): the parser's groups stand. A room the parser could not read is attached to
a room only when the model is sure (p >= AUTO) and no other room comes close; otherwise it goes to a person with the
model's best suggestion attached.
"""
import math
import re
import statistics
import time

import lightgbm as lgb
import numpy as np
from rapidfuzz import fuzz
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import GroupKFold

from samesame import config
from samesame.matching import rooms as rp

FEATURES = ["tier_rel", "bed_rel", "view_rel", "either_unread", "name_fuzz", "char_sim", "price_gap", "rel_price_gap",
            "both_cheapest", "same_supplier", "carried_share"]
AUTO, REVIEW = 0.90, 0.30
FOLDS = 5
PARAMS = dict(objective="binary", learning_rate=0.05, num_leaves=15, min_data_in_leaf=20, feature_fraction=0.9,
              bagging_fraction=0.9, bagging_freq=1, lambda_l2=1.0, verbose=-1, seed=config.SEED)
ROUNDS = 200
EXPAND = {"dlx": "deluxe", "sup": "superior", "std": "standard", "prem": "premier", "exec": "executive", "ste": "suite",
          "jr": "junior", "fam": "family", "kg": "king", "1kg": "king", "twn": "twin", "dbl": "double", "rm": "room",
          "cv": "city view", "pv": "pool view", "gv": "garden view", "rv": "river view", "ck": "creek view", "sgl": "single"}


def _expand(s: str) -> str:
    return " ".join(EXPAND.get(w, w) for w in rp._norm(s).split())


def _rel(a, b):
    if a is None or b is None or a == "Unknown" or b == "Unknown":
        return 0
    return 1 if a == b else -1


def room_prices(offers: list[dict]) -> dict[str, float]:
    """One room-only-equivalent nightly price per supplier room (Rate DNA board; breakfast rates scaled down)."""
    best: dict = {}
    for o in offers:
        p = o["nightly"] * (1.0 if o["board"] == "RO" else 0.93)
        best[o["supplier_room_id"]] = min(best.get(o["supplier_room_id"], math.inf), p)
    return best


def supplier_levels(groups: dict[str, list[dict]], price: dict) -> dict[str, float]:
    """Each supplier's price level vs the market, from rooms the parser grouped across >= 2 suppliers (no truth used)."""
    ratios: dict = {}
    for rows in groups.values():
        ps = [(r["supplier_id"], price[r["supplier_room_id"]]) for r in rows if r["supplier_room_id"] in price]
        if len({s for s, _ in ps}) < 2:
            continue
        med = statistics.median(p for _, p in ps)
        for s, p in ps:
            ratios.setdefault(s, []).append(p / med)
    return {s: statistics.median(v) for s, v in ratios.items()}


def build_pairs(rows: list[dict], parsed: dict, price: dict, level: dict, group_of: dict, vec) -> tuple[list, np.ndarray]:
    """rows: supplier rooms of ONE hotel cluster (with listing_id, supplier_id, raw_name, stripped)."""
    n_sup = len({r["supplier_id"] for r in rows}) or 1
    carried = {}
    for r in rows:
        carried.setdefault(group_of[r["supplier_room_id"]], set()).add(r["supplier_id"])
    cheapest = {}
    for r in rows:
        p = price.get(r["supplier_room_id"])
        if p is not None:
            cheapest[r["listing_id"]] = min(cheapest.get(r["listing_id"], math.inf), p)
    norm = {r["supplier_room_id"]: price[r["supplier_room_id"]] / level.get(r["supplier_id"], 1.0)
            for r in rows if r["supplier_room_id"] in price}
    rel = {k: norm[k] / (cheapest[r["listing_id"]] / level.get(r["supplier_id"], 1.0)) for r in rows
           if (k := r["supplier_room_id"]) in norm}
    texts = [r["expanded"] for r in rows]
    M = vec.transform(texts)
    S = (M @ M.T).toarray()
    pairs, X = [], []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            ka, kb = a["supplier_room_id"], b["supplier_room_id"]
            pa, pb = parsed[ka], parsed[kb]
            unread = (pa["tier"] is None and pa["bed"] is None) or (pb["tier"] is None and pb["bed"] is None)
            pg = abs(math.log(norm[ka] / norm[kb])) if ka in norm and kb in norm else np.nan
            rg = abs(math.log(rel[ka] / rel[kb])) if ka in rel and kb in rel else np.nan
            bc = float(ka in norm and kb in norm and price[ka] <= cheapest[a["listing_id"]] + 1 and price[kb] <= cheapest[b["listing_id"]] + 1)
            share = max(len(carried[group_of[ka]]), len(carried[group_of[kb]])) / n_sup
            X.append([_rel(pa["tier"], pb["tier"]), _rel(pa["bed"], pb["bed"]), _rel(pa["view"], pb["view"]), float(unread),
                      fuzz.token_set_ratio(a["expanded"], b["expanded"]) / 100, float(S[i, j]), pg, rg, bc,
                      float(a["supplier_id"] == b["supplier_id"]), share])
            pairs.append((ka, kb))
    return pairs, np.array(X, dtype=float).reshape(-1, len(FEATURES))


def never_merge(x: np.ndarray) -> np.ndarray:
    """Both names state a different tier, bed or view, or one supplier lists both: never the same room."""
    return (x[:, 0] < 0) | (x[:, 1] < 0) | (x[:, 2] < 0) | (x[:, 9] > 0)


def run(by_cluster: dict, hotel_names: dict, offers: list[dict], room_map: list[dict], truth_room: dict, truth_hotel: dict):
    """Returns (updated room_map rows, info dict, booster). truth_* are used ONLY as training labels and to score."""
    t0 = time.time()
    rmap = {r["supplier_room_id"]: r for r in room_map}
    group_of = {k: r["room_id"] for k, r in rmap.items()}
    price = room_prices(offers)
    by_group: dict = {}
    for rows in by_cluster.values():
        for r in rows:
            by_group.setdefault(group_of[r["supplier_room_id"]], []).append(r)
    level = supplier_levels(by_group, price)
    parsed, allrows = {}, []
    for cid, rows in by_cluster.items():
        for r in rows:
            text, _ = rp.strip_hotel(r["raw_name"], hotel_names.get(cid, []))
            parsed[r["supplier_room_id"]] = rp.parse(text)
            r["expanded"] = _expand(text) or _expand(r["raw_name"])
            allrows.append(r)
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 3), min_df=1).fit([r["expanded"] for r in allrows])
    P, Xs, cid_of = [], [], []
    for cid, rows in by_cluster.items():
        ps, X = build_pairs(rows, parsed, price, level, group_of, vec)
        P += ps
        Xs.append(X)
        cid_of += [cid] * len(ps)
    X = np.vstack(Xs)
    y = np.array([truth_room[a] == truth_room[b] for a, b in P], dtype=int)
    hotel = np.array([truth_hotel[a] for a, _ in P])
    oof = np.zeros(len(P))
    for tr, te in GroupKFold(n_splits=FOLDS).split(X, y, hotel):
        b = lgb.train(PARAMS, lgb.Dataset(X[tr], y[tr], feature_name=FEATURES), num_boost_round=ROUNDS)
        oof[te] = b.predict(X[te])
    blocked = never_merge(X)
    oof[blocked] = 0.0
    booster = lgb.train(PARAMS, lgb.Dataset(X, y, feature_name=FEATURES), num_boost_round=ROUNDS)
    t_score = time.time()
    booster.predict(X)
    score_seconds = time.time() - t_score

    # decisions: attach rooms the parser could not read, only when the model is sure and unambiguous
    p_of = {}
    for (a, b), p in zip(P, oof):
        p_of.setdefault(a, {}).setdefault(group_of[b], []).append(p)
        p_of.setdefault(b, {}).setdefault(group_of[a], []).append(p)
    attached, suggested, right = 0, 0, 0
    members: dict = {}
    for x in room_map:
        members.setdefault(x["room_id"], []).append(truth_room[x["supplier_room_id"]])
    out = []
    for r in room_map:
        r = dict(r)
        r["suggested_room_id"], r["model_p"] = None, None
        k = r["supplier_room_id"]
        if r["room_id"].split(":", 1)[1].startswith("unmapped-"):
            cands = sorted(((statistics.mean(v), g) for g, v in p_of.get(k, {}).items() if g != r["room_id"]), reverse=True)
            if cands:
                best, g = cands[0]
                second = cands[1][0] if len(cands) > 1 else 0.0
                target = next(x for x in room_map if x["room_id"] == g)
                if best >= AUTO and second < REVIEW:
                    r.update(room_id=g, name=target["name"], tier=target["tier"], bed=target["bed"], view=target["view"],
                             confidence=round(best, 2), note=f"matched by the room model (p = {best:.2f}): price and position fit '{target['name']}'")
                    attached += 1
                elif best >= REVIEW:
                    right += statistics.mode(members[g]) == truth_room[k]
                    r["suggested_room_id"], r["model_p"] = g, round(best, 3)
                    alt = next(x for x in room_map if x["room_id"] == cands[1][1])["name"] if len(cands) > 1 and second >= REVIEW else None
                    r["note"] = (f"{r['note']}; room model suggests '{target['name']}' (p = {best:.2f})"
                                 + (f" or '{alt}' (p = {second:.2f})" if alt else ""))
                    suggested += 1
        out.append(r)

    # evaluation: model alone (out-of-fold, threshold AUTO) vs the parser alone vs the combined map, all pairs in-cluster
    rules = np.array([group_of[a] == group_of[b] for a, b in P])
    final = {r["supplier_room_id"]: r["room_id"] for r in out}
    comb = np.array([final[a] == final[b] for a, b in P])

    def pr(pred):
        tp = int((pred & (y == 1)).sum())
        fp = int((pred & (y == 0)).sum())
        fn = int((~pred & (y == 1)).sum())
        return {"precision": round(tp / (tp + fp), 4) if tp + fp else None, "recall": round(tp / (tp + fn), 4) if tp + fn else None,
                "false_merges": fp, "missed": fn}

    gain = booster.feature_importance("gain")
    info = {"pairs": len(P), "true_pairs": int(y.sum()), "hard_rule_blocked": int(blocked.sum()),
            "parser": pr(rules), "model": pr(oof >= AUTO), "combined": pr(comb),
            "gray_pairs": int(((oof >= REVIEW) & (oof < AUTO)).sum()),
            "unread_rooms": sum(r["room_id"].split(":", 1)[1].startswith("unmapped-") for r in room_map),
            "attached": attached, "suggested": suggested, "suggested_right": right,
            "importance": {f: round(float(g / gain.sum()), 3) for f, g in sorted(zip(FEATURES, gain), key=lambda t: -t[1])},
            "supplier_levels": {s: round(v, 3) for s, v in sorted(level.items())},
            "thresholds": {"auto": AUTO, "review": REVIEW},
            "score_us_per_pair": round(1e6 * score_seconds / max(len(P), 1), 2), "seconds": round(time.time() - t0, 1)}
    return out, info, booster
