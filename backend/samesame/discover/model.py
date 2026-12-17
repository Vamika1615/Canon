"""Train and evaluate the Things-to-do ranker (LightGBM LambdaRank) on the agents' browsing sessions.

    python -m samesame.discover.model        (the pipeline runs it after the matcher)

Time split, so the model is always judged on sessions after everything it learned from:
    train: features from days [-120, -60), labels = what was booked in days [-60, -25)
    test:  features from days  [-85, -25), labels = what was booked in days [-25, 0]
    serve: features from the last 60 days.
Each session is one query: every product in the destination is a candidate, the one booked is relevant.
Baselines on the same test sessions: cheapest first, most booked (last 60 days), best rated.
"""
import json
from datetime import timedelta

import lightgbm as lgb
import numpy as np

from samesame import config, store
from samesame.data.booking_log import ANCHOR
from samesame.discover import features as F

MODEL_PATH = config.BUILD / "discover_ranker.txt"
REPORT_PATH = config.BUILD / "discover.json"
SERVE_DAYS = 60
TRAIN = {"features": (-120, -60), "labels": (-60, -25)}
TEST = {"features": (-85, -25), "labels": (-25, 1)}
PARAMS = dict(objective="lambdarank", n_estimators=300, learning_rate=0.05, num_leaves=15, min_child_samples=40,
              subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0, random_state=config.SEED, verbose=-1)


def _day(d: int):
    return ANCHOR + timedelta(days=d)


def build(s, sess, prods, feat_win, label_win):
    """X, y, group sizes and per-session contexts for sessions whose booking maps to a rankable product."""
    st = F.window_stats(sess, s, _day(feat_win[0]), _day(feat_win[1]))
    index = {p["product_id"]: i for i, p in enumerate(prods)}
    lab = sess.filter((sess["ts"] >= _day(label_win[0])) & (sess["ts"] < _day(label_win[1])) & sess["booked_listing_id"].is_not_null())
    cache: dict = {}
    X, y, groups, ctx = [], [], [], []
    skipped = 0
    for r in lab.iter_rows(named=True):
        pid = s.variant_of.get(r["booked_listing_id"])
        if pid not in index:
            skipped += 1                     # booked a listing that is in review, not yet a product
            continue
        key = (r["source_market"], r["party"], r["zone"])
        if key not in cache:
            cache[key] = F.matrix(prods, st, *key)
        X.append(cache[key])
        lbl = np.zeros(len(prods))
        lbl[index[pid]] = 1
        y.append(lbl)
        groups.append(len(prods))
        ctx.append({"market": key[0], "party": key[1], "zone": key[2], "booked": index[pid]})
    return np.vstack(X), np.concatenate(y), groups, ctx, skipped


def _ranks(scores: np.ndarray, j: int) -> int:
    """1-based rank of item j when sorted by score descending (ties broken by index, as the page does)."""
    order = np.lexsort((np.arange(len(scores)), -scores))
    return int(np.where(order == j)[0][0]) + 1


def _metrics(rank_list: list[int]) -> dict:
    r = np.array(rank_list)
    return {"ndcg_at_10": float(np.mean(np.where(r <= 10, 1 / np.log2(r + 1), 0))), "hit_at_10": float(np.mean(r <= 10)),
            "hit_at_3": float(np.mean(r <= 3)), "mrr": float(np.mean(1 / r)), "median_rank": float(np.median(r))}


def evaluate(model, X, groups, ctx, prods) -> dict:
    price = -np.array([p["price_pp"] for p in prods])            # cheapest first
    rating = np.array([(p["rating"] * p["reviews"] + F.PRIOR_RATING * F.PRIOR_REVIEWS) / (p["reviews"] + F.PRIOR_REVIEWS) for p in prods])
    demand_col = F.FEATURES.index("demand")
    out = {k: [] for k in ("canon", "cheapest_first", "most_booked", "best_rated")}
    by_party = {p: {"canon": [], "cheapest_first": [], "most_booked": []} for p in F.PARTIES}
    start = 0
    for g, c in zip(groups, ctx):
        Xg = X[start:start + g]
        start += g
        ranks = {"canon": _ranks(model.booster_.predict(Xg), c["booked"]), "cheapest_first": _ranks(price, c["booked"]),
                 "most_booked": _ranks(Xg[:, demand_col], c["booked"]), "best_rated": _ranks(rating, c["booked"])}
        for k, v in ranks.items():
            out[k].append(v)
            if k in by_party[c["party"]]:
                by_party[c["party"]][k].append(v)
    return {"overall": {k: _metrics(v) for k, v in out.items()},
            "by_party": {p: {k: _metrics(v)["ndcg_at_10"] for k, v in d.items() if v} for p, d in by_party.items()}}


def main() -> dict:
    s = store.get()
    sess = F.sessions()
    prods = F.products(s)
    Xtr, ytr, gtr, _, skip_tr = build(s, sess, prods, TRAIN["features"], TRAIN["labels"])
    Xte, _, gte, cte, skip_te = build(s, sess, prods, TEST["features"], TEST["labels"])
    cat = [F.FEATURES.index(c) for c in F.CATEGORICAL]
    model = lgb.LGBMRanker(**PARAMS)
    model.fit(Xtr, ytr, group=gtr, feature_name=F.FEATURES, categorical_feature=cat)
    report = evaluate(model, Xte, gte, cte, prods)
    gain = model.booster_.feature_importance(importance_type="gain")
    report.update({
        "products": len(prods), "train_sessions": len(gtr), "test_sessions": len(gte), "skipped_in_review": skip_tr + skip_te,
        "sessions_total": sess.height, "booked_share": float(sess["booked_listing_id"].is_not_null().mean()),
        "windows": {"train": TRAIN, "test": TEST, "serve_days": SERVE_DAYS},
        "importance": sorted(({"feature": f, "gain": round(float(g) / float(gain.sum()), 4)} for f, g in zip(F.FEATURES, gain)),
                             key=lambda x: -x["gain"]),
        "params": {k: v for k, v in PARAMS.items() if k != "verbose"}, "features": F.FEATURES,
    })
    # the served model is retrained on everything up to the last label window, with features from the 60 days before it
    Xall, yall, gall, _, _ = build(s, sess, prods, (-85, -25), (-25, 1))
    served = lgb.LGBMRanker(**PARAMS)
    served.fit(np.vstack([Xtr, Xall]), np.concatenate([ytr, yall]), group=gtr + gall, feature_name=F.FEATURES, categorical_feature=cat)
    served.booster_.save_model(str(MODEL_PATH))
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    o = report["overall"]
    print("discover:", json.dumps({k: round(v["ndcg_at_10"], 3) for k, v in o.items()}), f"test sessions {len(gte)}")
    return report


if __name__ == "__main__":
    main()
