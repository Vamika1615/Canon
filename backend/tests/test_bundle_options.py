"""Bundles: the best feasible bundle per objective, and an honest 'keep the package' / 'no bundle' when nothing passes."""
from samesame.remix import engine as E


def test_every_package_gets_an_honest_recommendation():
    rs = [r for r in E.run_all() if r["status"] != "single_part" and not r.get("reasons", [""])[0].startswith("the package's own DNA")]
    assert rs
    for r in rs:
        rec = r["recommendation"]["verdict"]
        assert rec == ("remix" if r["status"] == "ready" else rec)
        if r["status"] != "ready":
            assert rec in ("package", "none") and not r["options"]      # never force a bundle that breaks a rule
        assert r["availability"] == "quoted"


def test_options_are_the_best_of_the_feasible_bundles_for_each_goal():
    ready = [r for r in E.run_all() if r["status"] == "ready"]
    assert ready
    for r in ready:
        wins = {w for o in r["options"] for w in o["wins"]}
        assert wins == {lab for _, lab, _ in E.OBJECTIVES}
        cheapest = next(o for o in r["options"] if "Cheapest for the agent" in o["wins"])
        reliable = next(o for o in r["options"] if "Most reliable" in o["wins"])
        assert cheapest["sell"] <= reliable["sell"] and reliable["promise"] >= cheapest["promise"]
