"""Canon Intelligence: answers come from Canon's data (never invented), SQL is read-only, follow-ups keep their context,
an attached sheet is read without being imported, and the Claude tool loop shows the tools' own tables."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from canon import config, negotiation, service
from canon.api.app import app
from canon.intelligence import agent, data
from canon.intelligence import tools as T

SHEETS = Path(__file__).resolve().parents[2] / "example_sheets"


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    monkeypatch.setattr(agent, "STREAM_DELAY", 0)
    monkeypatch.setattr(config, "LLM_ENABLED", False)


@pytest.mark.parametrize("status", [200, 429])
def test_groq_router(tmp_path, monkeypatch, status):
    import httpx
    monkeypatch.setattr(config, "INTELLIGENCE", tmp_path)
    monkeypatch.setattr(config, "GROQ_API_KEY", "test-only")
    monkeypatch.setattr(config, "LLM_ENABLED", True)
    requests = []

    def post(url, **kw):
        requests.append(kw["json"])
        fn = {"name": "suggest_packages", "arguments": json.dumps({"city": "dubai", "highlights": True})}
        return httpx.Response(status, request=httpx.Request("POST", url),
                              json={"choices": [{"message": {"tool_calls": [{"function": fn}]}}]})

    monkeypatch.setattr(httpx, "post", post)
    c = TestClient(app)
    chat = c.post("/api/intelligence/chats?city=dubai").json()
    msg = _done(_ask(c, chat["id"], "Suggest a must-visit package in Dubai"))
    assert msg["mode"] == ("llm" if status == 200 else "offline")
    assert msg["blocks"] and len(requests) == 1
    assert "run_sql" not in [t["function"]["name"] for t in requests[0]["tools"]]


def _ask(c: TestClient, chat_id: str, text: str) -> list[dict]:
    r = c.post(f"/api/intelligence/chats/{chat_id}/messages", json={"text": text})
    assert r.status_code == 200
    return [json.loads(line[6:]) for line in r.text.split("\n\n") if line.startswith("data: ")]


def _done(evs):
    return next(e["message"] for e in evs if e["type"] == "done")


# ------------------------------------------------------------------ data access
@pytest.mark.parametrize("q", ["DROP TABLE bookings", "SELECT 1; SELECT 2", "COPY bookings TO 'x.csv'", "SELECT * FROM read_csv('/etc/hosts')",
                               "INSERT INTO bookings VALUES (1)", "ATTACH 'x.db'", "SELECT getenv('HOME')"])
def test_sql_is_one_read_only_select(q):
    with pytest.raises(data.SqlError):
        data.run_sql(q)


def test_sql_cannot_reach_files_even_past_the_filter_and_caps_rows():
    with pytest.raises(Exception):
        data.connection().cursor().execute("SELECT * FROM 'data/imports/rates.db'").fetchall()
    r = data.run_sql("SELECT * FROM hotel_offers")
    assert len(r["rows"]) == data.ROW_LIMIT and r["truncated"]


def test_tables_agree_with_the_negotiation_lines():
    n = sum(len(v) for c in T.CITIES for v in negotiation.lines(c).values())
    assert data.query("SELECT count(*) n FROM price_vs_market")[0]["n"] == n


# ------------------------------------------------------------------ grounded answers
def test_unknown_suppliers_get_no_numbers():
    r = T.compare_suppliers("Plover", "Weaver")
    assert r.blocks == [] and "no supplier called Plover or Weaver" in r.text
    assert all(n in r.text for n in service.SUPPLIERS.values())
    assert "₹" not in r.text and "%" not in r.text


def test_overpriced_table_is_the_negotiation_overview():
    r = T.overpriced_suppliers("dubai")
    rows = {row[0]: row for row in r.blocks[0]["rows"]}
    for s in negotiation.overview("dubai")["suppliers"]:
        assert rows[s["supplier"]][3] == s["overpriced"] and rows[s["supplier"]][7] == s["at_stake"]


def test_compare_counts_only_shared_identical_products():
    r = T.compare_suppliers("Mynah", "Kestrel", "dubai")
    f = r.facts["by_city"][0]
    assert f["Mynah_cheaper"] + f["Kestrel_cheaper"] + f["tied"] == f["shared_identical_products"] > 0


def test_price_changes_say_when_there_is_no_history():
    r = T.price_changes("dubai")
    assert r.facts["list_prices_changed"] is False and "no supplier has uploaded" in r.text


def test_email_to_a_supplier_never_names_another_supplier():
    r = T.draft_email("Mynah", "dubai")
    body = next(b for b in r.blocks if b["type"] == "email")["body"]
    assert all(n not in body for k, n in service.SUPPLIERS.items() if n != "Mynah")
    assert any(b["type"] == "download" and b["label"].endswith(".csv") for b in r.blocks)


# ------------------------------------------------------------------ the chat API (offline mode)
def test_must_visit_packages():
    question = "suggest a good bundle that includes must visit places when in dubai at cheapest prices"
    plan = agent.route(question, {}, False)
    assert plan != agent.route("suggest bundles in dubai", {}, False)
    name, args = plan[0]
    picks = T.call(name, args).facts["packages"]
    assert len(picks) == 2 and picks[0]["total"] < picks[1]["total"]
    for p in picks:
        assert len({t["attraction_id"] for t in p["stops"]}) == 3
        assert p["total"] == p["stay"] + 2 * sum(t["price_pp_inr"] for t in p["stops"])
    assert not T.call(name, dict(args, max_inr=picks[0]["total"] - 1)).blocks


def test_room_and_sightseeing_packages(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "INTELLIGENCE", tmp_path)
    c = TestClient(app)
    chat = c.post("/api/intelligence/chats?city=paris").json()
    m = _done(_ask(c, chat["id"], "Suggest bundles in Dubai for 3 nights and 2 guests with breakfast"))
    rows = m["blocks"][0]["rows"]
    assert rows and all(r[0] == "Dubai" and "breakfast" in r[2] and r[4] and r[6] == r[3] + r[5] for r in rows)
    assert not _done(_ask(c, chat["id"], "Suggest packages under ₹1"))["blocks"]
    p = T.call("suggest_packages", {"city": "paris", "nights": 3, "guests": 2}).facts["packages"][0]
    assert p["city"] == "Paris" and p["total"] == 3 * p["nightly_inr"] + 2 * p["price_pp_inr"]
    assert not T.suggest_packages("dubai", guests=99).blocks


def test_bundle_chat_filters_and_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "INTELLIGENCE", tmp_path)
    c = TestClient(app)
    chat = c.post("/api/intelligence/chats?city=paris").json()
    m = _done(_ask(c, chat["id"], "Suggest sightseeing bundles in Dubai"))
    rows = m["blocks"][0]["rows"]
    assert rows and all(row[0] == "Dubai" for row in rows)
    assert [row[3] for row in rows] == sorted(row[3] for row in rows)
    assert "unconfirmed" in m["text"]
    empty = _done(_ask(c, chat["id"], "Suggest sightseeing bundles under ₹1"))
    assert "No qualifying sightseeing bundles in Dubai" in empty["text"]
    assert not empty["blocks"]
    assert T.validate("suggest_bundles", {"city": "paris", "objective": "reliable"}) is None


def test_chat_streams_saves_and_keeps_context_for_follow_ups():
    c = TestClient(app)
    chat = c.post("/api/intelligence/chats?city=dubai").json()
    evs = _ask(c, chat["id"], "Compare Mynah and Kestrel in Dubai")
    kinds = [e["type"] for e in evs]
    assert "delta" in kinds and "block" in kinds and kinds[-1] == "done"
    assert any(e["type"] == "sources" for e in evs) and any(e["type"] == "followups" for e in evs)
    m = _done(evs)
    assert "identical products" in m["text"]
    # "them" is the last supplier the conversation was about
    m2 = _done(_ask(c, chat["id"], "Draft an email requesting better rates from them"))
    email = next(b for b in m2["blocks"] if b["type"] == "email")
    assert email["body"].startswith("Dear Kestrel team")
    saved = c.get(f"/api/intelligence/chats/{chat['id']}").json()
    assert [x["role"] for x in saved["messages"]] == ["user", "assistant", "user", "assistant"]
    assert saved["title"].startswith("Compare Mynah")
    assert c.get("/api/intelligence/chats").json()["chats"][0]["id"] == chat["id"]
    href = next(b for b in m2["blocks"] if b["type"] == "download")["href"]
    f = c.get(href)
    assert f.status_code == 200 and "Target rate (INR)" in f.text
    assert c.delete(f"/api/intelligence/chats/{chat['id']}").json()["ok"]
    assert c.get(f"/api/intelligence/chats/{chat['id']}").status_code == 404


def test_attached_sheet_is_analysed_not_imported():
    c = TestClient(app)
    chat = c.post("/api/intelligence/chats").json()
    p = SHEETS / "Lapwing_Dubai_net_rates_2027_SYNTHETIC.csv"
    r = c.post(f"/api/intelligence/chats/{chat['id']}/attachment", files={"file": (p.name, p.read_bytes(), "text/csv")})
    assert r.status_code == 200
    m = _done(_ask(c, chat["id"], "Analyze this sheet"))
    assert "96 rows" in m["text"] and m["blocks"][0]["title"].startswith("Sheet rates vs Canon market")
    assert not (config.IMPORTS / "rates.db").exists() and not list(config.IMPORTS.glob("imp-*"))
    assert c.delete(f"/api/intelligence/chats/{chat['id']}/attachment").json()["ok"]
    assert c.get(f"/api/intelligence/chats/{chat['id']}").json()["attachment"] is None


def test_bad_requests():
    c = TestClient(app)
    assert c.get("/api/intelligence/chats/../../etc").status_code == 404
    assert c.get("/api/intelligence/chats/abcdefabcdef").status_code == 404
    assert c.get("/api/intelligence/files/000000000000").status_code == 404
    chat = c.post("/api/intelligence/chats").json()
    assert c.post(f"/api/intelligence/chats/{chat['id']}/messages", json={"text": "  "}).status_code == 400
    help_ = _done(_ask(c, chat["id"], "hello"))
    assert help_["text"].startswith("Hi!") and "Which suppliers are consistently overpriced?" in help_["followups"] and not help_["blocks"]


# ------------------------------------------------------------------ with a model (a stand-in for the API)
class _Block(SimpleNamespace):
    def to_dict(self):
        return {k: v for k, v in vars(self).items()}


class _Stream:
    def __init__(self, msg):
        self.msg = msg

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        for b in self.msg.content:
            if b.type == "text":
                yield SimpleNamespace(type="text", text=b.text)

    def get_final_message(self):
        return self.msg


class _Client:
    def __init__(self):
        self.calls = []
        self.messages = self

    def stream(self, **kw):
        self.calls.append(json.loads(json.dumps(kw["messages"], default=str)))
        if len(self.calls) == 1:
            return _Stream(SimpleNamespace(stop_reason="tool_use", content=[
                _Block(type="text", text="Let me check. "),
                _Block(type="tool_use", id="tu_1", name="overpriced_suppliers", input={"city": "paris"}),
                _Block(type="tool_use", id="tu_2", name="compare_suppliers", input={"a": "Mynah"})]))   # missing b: rejected
        return _Stream(SimpleNamespace(stop_reason="end_turn", content=[_Block(type="text", text="Bulbul is the most consistent.")]))


def test_model_loop_runs_valid_tools_and_shows_their_tables(monkeypatch):
    fake = _Client()
    monkeypatch.setattr(config, "LLM_ENABLED", True)
    monkeypatch.setattr(agent, "_client", lambda: fake)
    chat = agent.new("paris")
    evs = list(agent.turn(chat, "Which suppliers are consistently overpriced?"))
    m = _done(evs)
    assert m["mode"] == "llm" and m["text"] == "Let me check. Bulbul is the most consistent."
    assert m["blocks"][0]["title"] == "Supplier pricing vs market"
    results = fake.calls[1][-1]["content"]
    ok = next(r for r in results if r["tool_use_id"] == "tu_1")
    bad = next(r for r in results if r["tool_use_id"] == "tu_2")
    assert "facts" in json.loads(ok["content"]) and bad["is_error"] and "missing b" in bad["content"]


def test_model_unavailable_falls_back_to_rules(monkeypatch):
    monkeypatch.setattr(config, "LLM_ENABLED", True)

    def boom():
        raise ConnectionError("offline")
    monkeypatch.setattr(agent, "_client", boom)
    m = _done(list(agent.turn(agent.new(), "Which suppliers are consistently overpriced?")))
    assert m["mode"] == "offline" and m["blocks"][0]["type"] == "table"


def _turn(q):
    from canon.intelligence import agent
    agent.STREAM_DELAY = 0
    c = agent.new()
    return [e for e in agent.turn(c, q) if e["type"] == "done"][0]["message"]


def test_small_talk_gets_a_short_reply_not_the_help_list():
    for q, word in [("hi", "Hi"), ("hello there", "Hi"), ("bye", "Bye"), ("thanks!", "Glad")]:
        m = _turn(q)
        assert m["text"].startswith(word) and "Try one of these" not in m["text"] and not m["blocks"]


def test_bundles_and_reliability_are_answered_from_data():
    m = _turn("what bundles to buy?")
    assert [b["type"] for b in m["blocks"]] == ["table", "table"] and "bookings" in m["text"]
    r = _turn("can you generate a report for assessing the supplier reliability")
    assert r["blocks"][0]["type"] == "download" and "honours" in r["text"]


def test_unknown_question_says_so_and_offers_starting_points():
    m = _turn("what's the weather in Dubai")
    assert m["text"].startswith("I couldn't tie that") and m["followups"]
