"""Tour DNA v2, part 2: a learned "same tour product?" model for listings the DNA rules can't place.

The rules (dna.py) group listings of one attraction whose DNA is compatible. A listing that says too little
("BURJ KHALIFA AT THE TOP TICKET") fits two groups, and the rules keep it apart for a person. The model scores pairs
of listings of the same attraction from:

  DNA      per field: same / one unstated / different (pickup, meals, access, option, cancellation, duration, slot, group)
  text     fuzzy similarity of the titles with the attraction's name removed; character 3-gram TF-IDF of the full text
  price    gap in per-person price (log ratio), and the same gap after each supplier's own price level
  context  same supplier (a supplier never lists one product twice)

LightGBM, no LLM. Only listings of the same attraction are compared (blocking), each text is vectorised once, and
a new listing is scored only against its own attraction, so cost grows with listings per attraction, not the
catalogue squared. Out-of-fold scores, grouped by attraction. A listing the rules kept apart joins a group only if
the model is sure (p >= AUTO) and no other group comes close; otherwise a person decides, with the suggestion shown.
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
from samesame.variants import dna

DNA_FIELDS = ["pickup", "meals", "access", "option", "cancel", "duration", "slot", "group"]
FEATURES = [f"{k}_rel" for k in DNA_FIELDS] + ["title_fuzz", "text_sim", "price_gap", "level_price_gap", "same_supplier"]
AUTO, REVIEW = 0.90, 0.30
FOLDS = 4
PARAMS = dict(objective="binary", learning_rate=0.05, num_leaves=7, min_data_in_leaf=5, feature_fraction=0.9,
              bagging_fraction=0.9, bagging_freq=1, lambda_l2=1.0, verbose=-1, seed=config.SEED)
ROUNDS = 150


def _rel(k, a, b):
    if k not in a or k not in b:
        return 0
    return 1 if dna._family(k, a[k]) == dna._family(k, b[k]) else -1


def _title(listing: dict, att_name: str) -> str:
    t = listing["title"].lower()
    for w in re.split(r"[^a-z0-9]+", att_name.lower().split(" (")[0]):
        if len(w) > 2:
            t = re.sub(rf"\b{re.escape(w)}\b", " ", t)
    return re.sub(r"[^a-z0-9 ]+", " ", t)


def supplier_levels(acts: list[dict], group_of: dict) -> dict:
    by: dict = {}
    for a in acts:
        by.setdefault(group_of[a["listing_id"]], []).append(a)
    ratios: dict = {}
    for ms in by.values():
        if len({m["supplier_id"] for m in ms}) < 2:
            continue
        med = statistics.median(m["price_pp"] for m in ms)
        for m in ms:
            ratios.setdefault(m["supplier_id"], []).append(m["price_pp"] / med)
    return {s: statistics.median(v) for s, v in ratios.items()}


def pairs_for(ms: list[dict], att_name: str, vec, level: dict):
    M = vec.transform([f"{m['title']} {m['description']}".lower() for m in ms])
    S = (M @ M.T).toarray()
    titles = [_title(m, att_name) for m in ms]
    P, X = [], []
    for i in range(len(ms)):
        for j in range(i + 1, len(ms)):
            a, b = ms[i], ms[j]
            lv = level.get(a["supplier_id"], 1.0) / level.get(b["supplier_id"], 1.0)
            X.append([_rel(k, a["dna"], b["dna"]) for k in DNA_FIELDS] + [
                fuzz.token_set_ratio(titles[i], titles[j]) / 100, float(S[i, j]),
                abs(math.log(a["price_pp"] / b["price_pp"])), abs(math.log(a["price_pp"] / b["price_pp"] / lv)),
                float(a["supplier_id"] == b["supplier_id"])])
            P.append((a["listing_id"], b["listing_id"]))
    return P, np.array(X, dtype=float).reshape(-1, len(FEATURES))


def never_merge(X: np.ndarray) -> np.ndarray:
    """Different inclusions (pickup, meals, access) or one supplier listing both: never the same product."""
    return (X[:, 0] < 0) | (X[:, 1] < 0) | (X[:, 2] < 0) | (X[:, -1] > 0)


def run(acts: list[dict], atts: list[dict], amap: list[dict], truth_variant: dict):
    """acts carry dna and attraction_id; amap is the rules' grouping. Returns (updated amap, info, booster)."""
    t0 = time.time()
    names = {a["attraction_id"]: a["name"] for a in atts}
    group_of = {r["listing_id"]: r["group_id"] for r in amap}
    level = supplier_levels(acts, group_of)
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 3)).fit([f"{a['title']} {a['description']}".lower() for a in acts])
    by: dict = {}
    for a in acts:
        by.setdefault(a["attraction_id"], []).append(a)
    P, Xs, grp = [], [], []
    for aid, ms in sorted(by.items()):
        ps, X = pairs_for(ms, names.get(aid, aid), vec, level)
        P += ps
        Xs.append(X)
        grp += [aid] * len(ps)
    X = np.vstack(Xs)
    y = np.array([truth_variant[a] == truth_variant[b] for a, b in P], dtype=int)
    grp = np.array(grp)
    oof = np.zeros(len(P))
    for tr, te in GroupKFold(n_splits=FOLDS).split(X, y, grp):
        b = lgb.train(PARAMS, lgb.Dataset(X[tr], y[tr], feature_name=FEATURES), num_boost_round=ROUNDS)
        oof[te] = b.predict(X[te])
    blocked = never_merge(X)
    oof[blocked] = 0.0
    booster = lgb.train(PARAMS, lgb.Dataset(X, y, feature_name=FEATURES), num_boost_round=ROUNDS)

    p_of: dict = {}
    for (a, b), p in zip(P, oof):
        p_of.setdefault(a, {}).setdefault(group_of[b], []).append(p)
        p_of.setdefault(b, {}).setdefault(group_of[a], []).append(p)
    out, attached, suggested, right = [], 0, 0, 0
    members: dict = {}
    for r in amap:
        members.setdefault(r["group_id"], []).append(truth_variant[r["listing_id"]])
    for r in amap:
        r = dict(r)
        r["suggestion"], r["suggested_group"], r["model_p"] = None, None, None
        if r["ambiguous"]:
            cands = sorted(((statistics.mean(v), g) for g, v in p_of.get(r["listing_id"], {}).items() if g != r["group_id"]), reverse=True)
            if cands:
                best, g = cands[0]
                second = cands[1][0] if len(cands) > 1 else 0.0
                if best >= AUTO and second < REVIEW:
                    r.update(group_id=g, ambiguous=False, suggestion=f"joined by the tour model (p = {best:.2f})")
                    attached += 1
                    right += statistics.mode(members[g]) == truth_variant[r["listing_id"]]
                elif best >= REVIEW:
                    r["suggestion"] = f"tour model suggests {g} (p = {best:.2f})"
                    r["suggested_group"], r["model_p"] = g, round(best, 3)
                    suggested += 1
                    right += statistics.mode(members[g]) == truth_variant[r["listing_id"]]
        out.append(r)

    rules = np.array([group_of[a] == group_of[b] for a, b in P])
    final = {r["listing_id"]: r["group_id"] for r in out}
    comb = np.array([final[a] == final[b] for a, b in P])

    def pr(pred):
        tp, fp, fn = int((pred & (y == 1)).sum()), int((pred & (y == 0)).sum()), int((~pred & (y == 1)).sum())
        return {"precision": round(tp / (tp + fp), 4) if tp + fp else None, "recall": round(tp / (tp + fn), 4) if tp + fn else None,
                "false_merges": fp, "missed": fn}

    gain = booster.feature_importance("gain")
    info = {"pairs_compared": len(P), "pairs_without_blocking": len(acts) * (len(acts) - 1) // 2, "true_pairs": int(y.sum()),
            "hard_rule_blocked": int(blocked.sum()), "rules": pr(rules), "model": pr(oof >= AUTO), "combined": pr(comb),
            "kept_apart_by_rules": sum(r["ambiguous"] for r in amap), "attached": attached, "suggested": suggested,
            "decided_right": right, "importance": {f: round(float(g / gain.sum()), 3) for f, g in sorted(zip(FEATURES, gain), key=lambda t: -t[1])},
            "thresholds": {"auto": AUTO, "review": REVIEW}, "seconds": round(time.time() - t0, 2)}
    return out, info, booster


def benchmark(acts: list[dict], atts: list[dict], booster, copies: int = 60) -> dict:
    """Time the whole tour pipeline (DNA extraction, attraction assignment, grouping, pair scoring) on the catalogue
    copied `copies` times as separate cities, to show cost per 1,000 listings."""
    big, big_atts = [], []
    for c in range(copies):
        big_atts += [{**a, "attraction_id": f"{a['attraction_id']}#{c}", "lat": a["lat"] + c, "lng": a["lng"]} for a in atts]
        big += [{**a, "listing_id": f"{a['listing_id']}#{c}", "lat": a["lat"] + c} for a in acts]
    t0 = time.time()
    for a in big:
        a["dna"] = dna.extract(a["title"], a["description"])
    by_city: dict = {}
    for a in big_atts:
        by_city.setdefault(a["attraction_id"].split("#")[1], []).append(a)
    for a in big:
        a["attraction_id"] = dna.assign_attraction(a, by_city[a["listing_id"].split("#")[1]])
    by: dict = {}
    for a in big:
        by.setdefault(a["attraction_id"], []).append(a)
    for ms in by.values():
        dna.group(ms)
    t_rules = time.time() - t0
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 3)).fit([f"{a['title']} {a['description']}".lower() for a in big])
    names = {a["attraction_id"]: a["name"] for a in big_atts}
    t1 = time.time()
    n_pairs = 0
    for aid, ms in by.items():
        _, X = pairs_for(ms, names[aid], vec, {})
        if len(X):
            booster.predict(X)
        n_pairs += len(X)
    t_model = time.time() - t1
    n = len(big)
    return {"listings": n, "pairs_scored": n_pairs, "pairs_without_blocking": n * (n - 1) // 2,
            "rules_ms_per_1000": round(1000 * t_rules / n * 1000, 1), "model_ms_per_1000": round(1000 * t_model / n * 1000, 1),
            "total_seconds": round(t_rules + t_model, 2)}
