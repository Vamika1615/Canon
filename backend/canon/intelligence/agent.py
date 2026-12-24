"""Canon Intelligence: one conversation turn, streamed as events.

With LLM_API_KEY set, Claude (config.LLM_MODEL, through the Anthropic SDK) reads the question, calls the tools in
tools.py and writes the answer; the tables, charts and files it shows are the tools' own output, so every number on
screen comes straight from Canon's data. Without a key (the offline demo) a small router picks the same tools from the
question and the answer is written from their numbers. Either way nothing is invented: a supplier Canon doesn't have, or
a history it hasn't recorded, is said so.

Events: {"type": "status", "text"} · {"type": "delta", "text"} · {"type": "block", "block"} · {"type": "sources", "sources"}
        {"type": "followups", "items"} · {"type": "done", "message"} · {"type": "error", "text"}
"""
import json
import re
import time
import uuid
from datetime import datetime
from pathlib import Path

from canon import config
from canon.intelligence import tools as T

STREAM_DELAY = 0.006          # offline answers are streamed word by word, like the model's
MAX_STEPS = 8                 # tool rounds per question
MAX_TOKENS = 16000


# ------------------------------------------------------------------ chats on disk
def _dir() -> Path:
    d = config.INTELLIGENCE / "chats"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe(chat_id: str) -> str:
    if not re.fullmatch(r"[a-f0-9]{12}", chat_id or ""):
        raise KeyError(chat_id)
    return chat_id


def load(chat_id: str) -> dict:
    p = _dir() / f"{_safe(chat_id)}.json"
    if not p.exists():
        raise KeyError(chat_id)
    return json.loads(p.read_text())


def save(chat: dict) -> None:
    chat["updated"] = datetime.now().isoformat(timespec="seconds")
    (_dir() / f"{_safe(chat['id'])}.json").write_text(json.dumps(chat, default=str))


def new(city_id: str | None = None) -> dict:
    now = datetime.now().isoformat(timespec="seconds")
    chat = {"id": uuid.uuid4().hex[:12], "title": "New chat", "created": now, "updated": now, "city": city_id,
            "messages": [], "llm": [], "context": {}, "attachment": None}
    save(chat)
    return chat


def listing() -> list[dict]:
    out = []
    for p in _dir().glob("*.json"):
        c = json.loads(p.read_text())
        if c["messages"]:
            out.append({"id": c["id"], "title": c["title"], "updated": c["updated"], "n": len(c["messages"])})
    return sorted(out, key=lambda c: c["updated"], reverse=True)


def delete(chat_id: str) -> None:
    p = _dir() / f"{_safe(chat_id)}.json"
    if p.exists():
        p.unlink()


def public(chat: dict) -> dict:
    return {k: chat[k] for k in ("id", "title", "created", "updated", "city", "messages", "context")} | \
        {"attachment": chat["attachment"] and {"filename": chat["attachment"]["filename"]}}


def attach(chat: dict, data: bytes, filename: str) -> dict:
    name = re.sub(r"[^\w.\- ]", "_", Path(filename).name)[:120] or "sheet"
    d = config.INTELLIGENCE / "uploads" / chat["id"]
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_bytes(data)
    chat["attachment"] = {"filename": name, "path": str(d / name), "bytes": len(data)}
    save(chat)
    return chat["attachment"]


def detach(chat: dict) -> None:
    a = chat.get("attachment")
    if a:
        Path(a["path"]).unlink(missing_ok=True)
        chat["attachment"] = None
        save(chat)


def _att(chat: dict) -> dict | None:
    a = chat.get("attachment")
    return a and {"filename": a["filename"], "path": Path(a["path"])}


# ------------------------------------------------------------------ follow-up suggestions
def followups(tool: str, ctx: dict) -> list[str]:
    s = ctx.get("supplier")
    c = T.CITIES.get(ctx.get("city") or "", "")
    inn = f" in {c}" if c else ""
    m = {
        "overpriced_suppliers": [f"Where can TBO negotiate better rates{inn}?", "Generate a supplier performance and negotiation report",
                                 "Compare Mynah and Kestrel"],
        "negotiation_targets": [f"Generate a negotiation brief for {s}" if s else "Which suppliers are consistently overpriced?",
                                f"Draft an email requesting better rates from {s or 'Hornbill'}"],
        "compare_suppliers": [f"Where can TBO negotiate with {s}?" if s else "Which suppliers are consistently overpriced?",
                              f"Draft an email requesting better rates from {s}" if s else "Generate a supplier performance and negotiation report"],
        "supplier_profile": [f"Where can TBO negotiate with {s}?", f"Draft an email requesting better rates from {s}"],
        "price_changes": ["Which suppliers are consistently overpriced?", f"Where can TBO negotiate better rates{inn}?"],
        "latest_sheet": ["Which hotels have become more expensive since last month?", "Which suppliers are consistently overpriced?"],
        "analyze_attachment": ["Which suppliers are consistently overpriced?", "Where can TBO negotiate better rates?"],
        "supplier_report": [f"Draft an email requesting better rates from {s}" if s else "Where can TBO negotiate better rates?"],
        "draft_email": [f"Generate a negotiation brief for {s}", "Which suppliers are consistently overpriced?"],
        "run_sql": ["Which suppliers are consistently overpriced?"],
        "supplier_reliability": ["Which suppliers are consistently overpriced?", "What should TBO buy? What's in demand?"],
        "in_demand": [f"Where can TBO negotiate better rates{inn}?", "Which suppliers are most reliable?"],
        "_start": ["Which suppliers are consistently overpriced?", "What should TBO buy? What's in demand?", "Generate a supplier reliability report"],
    }
    return [q for q in m.get(tool, []) if q][:3]


# ------------------------------------------------------------------ offline: pick the tool from the question
def _names_in(text: str) -> list[str]:
    known = T.suppliers_known()
    t = text.lower()
    hits = []
    for k, v in known.items():
        m = re.search(rf"\b{re.escape(k)}\b", t)
        if m:
            hits.append((m.start(), v["name"]))
    return [n for _, n in sorted(hits)]


SMALL_TALK = [
    (r"^(hi+|hey+|hello+|hiya|good (morning|afternoon|evening)|namaste|yo)\b", "Hi! Ask me anything about TBO's suppliers, rates, "
     "hotels, sightseeing or rate sheets. A few places to start are below."),
    (r"^(thanks?|thank you|thx|ty|great|nice|cool|ok(ay)?|perfect)\b", "Glad that helped. Anything else you'd like to check?"),
    (r"^(bye+|goodbye|see you|cya|that'?s all)\b", "Bye! Your conversation is saved on the left whenever you want to come back to it."),
    (r"^(who|what) are you|what can you do|^help\b|how do(es)? (this|it) work", None),
]


def route(text: str, ctx: dict, has_attachment: bool) -> list[tuple[str, dict]]:
    t = text.lower().strip()
    for pat, reply in SMALL_TALK:
        if re.search(pat, t) and len(t.split()) <= 6:
            return [("clarify", {"text": reply or HELP, "suggest": reply is not None})]
    names = _names_in(text)
    refers = bool(re.search(r"\b(this|that|the same) supplier\b|\b(them|they|their|it)\b", t))
    sup = names[0] if names else (ctx.get("supplier") if refers or not names else None)
    cid = T.city_in(text) or ctx.get("city")
    c = {"city": cid} if cid else {}
    if re.match(r"^\s*(select|with)\b", t) or t.startswith("sql:"):
        return [("run_sql", {"query": re.sub(r"^\s*sql:\s*", "", text, flags=re.I)})]
    if has_attachment and (re.search(r"\b(attach|this sheet|this file|uploaded|analy[sz]e|the sheet)\b", t) or not t):
        return [("analyze_attachment", {})]
    if re.search(r"\b(email|e-mail|mail|draft|write to|letter)\b", t):
        if not sup:
            return [("clarify", {"text": "Which supplier should the email go to? For example: draft an email requesting better rates from Hornbill."})]
        return [("draft_email", {"supplier": sup, **c})]
    if not re.search(r"\b(?:bundles?|remix(?:es)?)\b", t) and re.search(r"(reliab|honou?r|trustworth|dependab|sold[ -]?out|fail|cancel(l)?ed booking)", t):
        return [("supplier_reliability", {**c, "report": bool(re.search(r"\b(report|download|document)\b", t))})]
    if re.search(r"((?:bundles?|packages?) (?:to buy|should (?:we|i) buy)|what (to|should we|should i|can we) buy|in demand|popular|best[- ]?sell|most booked|top (hotels|tours|products))", t):
        return [("in_demand", c)]
    stay = re.search(r"\b(hotels?|rooms?|stay|accommodation|nights?)\b", t)
    highlights = re.search(r"\b(must[ -]?(visit|see|do)|iconic|top attractions|highlights|first[ -]time)\b", t)
    if highlights or re.search(r"\b(bundles?|packages?|remixes|remix|combos?)\b", t) or (
            stay and re.search(r"\b(sightseeing|sight seeing|tours?|activities|attractions?)\b", t)):
        args = dict(c)
        budget = re.search(r"\b(under|below|within|up to|budget(?: of)?|max)\s*(?:₹|inr|rs\.?)?\s*(\d[\d,]*\d|\d)(k?)\b", t)
        if budget:
            amount = int(budget[2].replace(",", "")) * (1000 if budget[3] else 1)
            args["max_inr"] = amount - 0.01 if budget[1] in ("under", "below") else amount
        from canon import store
        for attraction in store.get().attractions.values():
            if attraction["name"].casefold() in t:
                args["keyword"] = attraction["name"]
                break
        if highlights:
            args["highlights"] = True
        if highlights or stay or not re.search(r"\b(remix(?:es)?|sightseeing|tours?|activities|activity)\b", t):
            for key, pattern in (("nights", r"(\d+)[ -]*(?:nights?|n)\b"),
                                 ("guests", r"(\d+)\s*(?:people|persons?|guests?|adults?|pax|travell?ers?)\b"),
                                 ("stars", r"([1-5])[ -]*stars?\b")):
                match = re.search(pattern, t)
                if match:
                    args[key] = int(match[1])
            if "breakfast" in t and "without breakfast" not in t:
                args["breakfast"] = True
            return [("suggest_packages", args)]
        if "margin" in t:
            args["objective"] = "margin"
        elif "reliab" in t:
            args["objective"] = "reliable"
        return [("suggest_bundles", args)]
    if re.search(r"\b(report|brief)\b", t):
        one = sup if (names or re.search(r"\b(this|that) supplier\b|\bfor (them|it)\b", t)) else None
        return [("supplier_report", {**({"supplier": one} if one else {}), **c})]
    m = re.search(r"compare\s+([\w&\- ]+?)\s+(?:and|with|vs\.?|versus|to)\s+([\w&\-]+(?: [\w&\-]+)?)", text, re.I) or \
        re.search(r"([\w&\-]+)\s+(?:vs\.?|versus)\s+([\w&\-]+)", text, re.I)
    if m or re.search(r"\b(compare|versus|vs)\b", t):
        if len(names) >= 2:
            return [("compare_suppliers", {"a": names[0], "b": names[1], **c})]
        if m:
            return [("compare_suppliers", {"a": m.group(1).strip(), "b": m.group(2).strip(), **c})]
    if re.search(r"(more expensive|price[sd]? (rise|rose|increase|went up|change)|since last month|gone up|went up|increased)", t):
        days = 30 if "month" in t or not re.search(r"\bweek", t) else 7
        return [("price_changes", {**c, "days": days})]
    if re.search(r"(overpric|dearer|too expensive|expensive supplier|above market|consistently)", t):
        return [("overpriced_suppliers", c)]
    if re.search(r"(negotiat|savings?|save|target rate|better rate|renegotiat|leverage)", t):
        return [("negotiation_targets", {**({"supplier": sup} if names or refers else {}), **c})]
    if re.search(r"\b(rate sheet|sheet|upload|import)", t) and not has_attachment:
        return [("latest_sheet", {"supplier": sup or ""})]
    if has_attachment and re.search(r"\b(sheet|file|rates?)\b", t):
        return [("analyze_attachment", {})]
    if sup and (names or refers):
        return [("supplier_profile", {"supplier": sup, **c})]
    return []


HELP = ("I answer from Canon's own data: supplier offers, the booking log, reliability, the canonical hotel, room and tour mappings, "
        "and every imported rate sheet. Try one of these:\n\n"
        "- Suggest bundles in Dubai\n- Which suppliers are consistently overpriced?\n- Where can TBO negotiate better rates?\n- Compare Mynah and Kestrel\n"
        "- Which hotels have become more expensive since last month?\n- Analyze Stork's latest rate sheet (or attach a sheet)\n"
        "- Generate a supplier performance and negotiation report\n- Draft an email requesting better rates from Hornbill\n\n"
        "You can also ask in SQL: start with SELECT.")


def _stream_text(text: str):
    for piece in re.findall(r"\S+\s*|\n+", text):
        yield {"type": "delta", "text": piece}
        if STREAM_DELAY:
            time.sleep(STREAM_DELAY)


def _offline(chat: dict, text: str):
    return (yield from _execute(chat, route(text, chat["context"], bool(chat.get("attachment")))))


def _execute(chat, plan):
    if not plan:
        msg = ("I couldn't tie that to Canon's data. I can answer questions about suppliers' prices against the market, reliability, "
               "what's in demand, price changes, rate sheets, reports and rate-request emails. Try one of these:")
        yield from _stream_text(msg)
        return {"text": msg, "blocks": [], "sources": [], "tool": "_start"}
    parts, blocks, sources, tool = [], [], [], None
    if plan[0][0] == "clarify":
        yield from _stream_text(plan[0][1]["text"])
        return {"text": plan[0][1]["text"], "blocks": [], "sources": [], "tool": "_start" if plan[0][1].get("suggest") else None}
    for name, args in plan:
        yield {"type": "status", "text": _label(name)}
        r = T.call(name, args, _att(chat))
        tool = name
        chat["context"].update({k: v for k, v in r.context.items() if v})
        parts.append(r.text)
        blocks += r.blocks
        sources += r.sources
    full = "\n\n".join(parts)
    yield from _stream_text(full)
    return {"text": full, "blocks": blocks, "sources": sources, "tool": tool}


LABELS = {"suggest_packages": "Combining hotel rooms and sightseeing in the same city",
          "suggest_bundles": "Checking sightseeing bundles with Remix",
          "overpriced_suppliers": "Comparing every supplier with the market", "negotiation_targets": "Finding rates above market",
          "compare_suppliers": "Comparing identical products", "supplier_profile": "Reading the supplier's data",
          "price_changes": "Checking price history", "latest_sheet": "Reading the latest rate sheet",
          "analyze_attachment": "Reading the attached sheet", "supplier_report": "Writing the report", "draft_email": "Drafting the email",
          "run_sql": "Running a read-only query", "supplier_reliability": "Reading reliability", "in_demand": "Ranking demand"}


def _label(name: str) -> str:
    return LABELS.get(name, "Working")


# ------------------------------------------------------------------ with Claude
SYSTEM = """You are Canon Intelligence, the assistant for TBO's internal inventory and supplier-management teams (procurement,
contracting, supplier partnerships). Canon is TBO's multi-supplier catalogue for Dubai and Paris hotels and sightseeing.

How to answer:
- Use suggest_packages for general bundles, holiday packages and hotel plus sightseeing requests. Use suggest_bundles
  only for sightseeing-only bundles or Remix. State the quote assumptions and unconfirmed availability.
- For must-visit, iconic or first-time highlights set highlights=true. Explain the cheapest curated combination first.
- Every price, percentage, count or saving you state must come from a tool result in this conversation. Never estimate, round
  up or invent a number, and never fill a gap with typical industry figures. If the data doesn't cover something, say so plainly.
- Compare suppliers only on equivalent inventory: the tools already apply Canon's mapping (same canonical room and board, or the
  same sightseeing Variant DNA, at least as flexible to cancel). Don't compare raw averages across different products.
- If a supplier name isn't in Canon, say so and list the suppliers that are (the tools return them). Don't guess.
- The tables, charts and files the tools return are shown to the user under your answer. Don't repeat whole tables: write a
  short, direct answer (2-6 sentences or a few bullets) with the key numbers and what to do next.
- Rate requests and emails to suppliers must never reveal another supplier's price; internal briefs may.
- All supplier data is synthetic (fictional suppliers); money is INR unless a sheet's currency says otherwise.
- Use run_sql only when no other tool answers the question; write DuckDB SQL against the tables below.
- For greetings, thanks or goodbyes, reply in one friendly sentence without calling a tool.
- For procurement questions like "what bundles to buy?", use in_demand to show what agents book most
  and which reliable suppliers sell it.

Tables (read-only):
{schema}
"""


def _client():
    import anthropic
    return anthropic.Anthropic(api_key=config.LLM_API_KEY, max_retries=2)


def _model() -> str:
    return config.LLM_MODEL.split("/", 1)[1] if config.LLM_MODEL.startswith("anthropic/") else config.LLM_MODEL


def _groq_plan(chat, text):
    """One remote tool selection per question. Files, tool output and history stay local."""
    import httpx

    definitions = {d["name"]: d for d in T.tool_defs(bool(chat.get("attachment")))
                   if d["name"] != "run_sql"}
    tools = [{"type": "function", "function": {"name": name, "description": d["description"],
              "parameters": d["input_schema"]}} for name, d in definitions.items()]
    ctx = chat["context"]
    prompt = ("Select one Canon travel inventory tool. Use suggest_packages for stays and general bundles, "
              "highlights=true for must-see places, suggest_bundles for sightseeing-only, and in_demand for "
              "procurement demand. Use INR totals. Omit unknown optional fields. For greetings or unrelated "
              "questions return no calls. Defaults for follow-ups: " +
              json.dumps({"city": ctx.get("city") or chat.get("city"), "supplier": ctx.get("supplier")}))
    response = httpx.post("https://api.groq.com/openai/v1/chat/completions",
                          headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"}, timeout=12,
                          json={"model": config.LLM_MODEL, "tools": tools, "tool_choice": "auto",
                                "max_completion_tokens": 1024, "messages": [
                                    {"role": "system", "content": prompt},
                                    {"role": "user", "content": text or "Analyse the attached sheet"}]})
    response.raise_for_status()
    calls = response.json()["choices"][0]["message"].get("tool_calls") or []
    if not calls:
        return None
    call, = calls
    fn = call["function"]
    name, args = fn["name"], json.loads(fn["arguments"])
    if name not in definitions or not isinstance(args, dict) or T.validate(name, args):
        raise ValueError("Invalid tool selection")
    return [(name, args)]


def _llm(chat: dict, text: str):
    if config.GROQ_API_KEY:
        plan = _groq_plan(chat, text)
        if plan:
            return (yield from _execute(chat, plan))
        return None
    import anthropic
    client = _client()
    att = _att(chat)
    user = text or "Analyse the attached sheet."
    if att:
        user += f"\n\n[Attached to this conversation: {att['filename']} - use analyze_attachment to read it.]"
    ctx = chat["context"]
    if ctx or chat.get("city"):
        user += f"\n\n[Context: city in the app = {chat.get('city') or 'both'}; last supplier discussed = {ctx.get('supplier') or 'none'}]"
    msgs = chat["llm"] + [{"role": "user", "content": user}]
    system = [{"type": "text", "text": SYSTEM.format(schema=T.schema_hint()), "cache_control": {"type": "ephemeral"}}]
    tools = T.tool_defs(bool(att))
    out_text, blocks, sources, last_tool, json_retries = [], [], [], None, 0
    for _ in range(MAX_STEPS):
        try:
            with client.messages.stream(model=_model(), max_tokens=MAX_TOKENS, system=system, tools=tools, messages=msgs) as stream:
                for ev in stream:
                    if ev.type == "text":
                        out_text.append(ev.text)
                        yield {"type": "delta", "text": ev.text}
                final = stream.get_final_message()
            json_retries = 0
        except ValueError:          # tool input the SDK could not parse at all: re-issue the turn (bounded)
            json_retries += 1
            if json_retries > 2:
                raise
            continue
        msgs.append({"role": "assistant", "content": [b.to_dict() for b in final.content]})
        if final.stop_reason == "refusal":
            note = "I can't help with that request."
            out_text.append(note)
            yield {"type": "delta", "text": note}
            break
        uses = [b for b in final.content if b.type == "tool_use"]
        if final.stop_reason != "tool_use" or not uses:
            break
        results = []
        for u in uses:
            err = T.validate(u.name, u.input)
            if err:
                results.append({"type": "tool_result", "tool_use_id": u.id, "is_error": True, "content": f"INVALID_INPUT: {err}"})
                continue
            yield {"type": "status", "text": _label(u.name)}
            try:
                r = T.call(u.name, dict(u.input), att)
            except Exception as e:  # noqa: BLE001 - a tool failure is the model's to explain, not a crash
                results.append({"type": "tool_result", "tool_use_id": u.id, "is_error": True, "content": str(e)[:500]})
                continue
            last_tool = u.name
            ctx.update({k: v for k, v in r.context.items() if v})
            for b in r.blocks:
                if b["type"] != "sql" or u.name == "run_sql":
                    blocks.append(b)
                    yield {"type": "block", "block": b}
            sources += [s for s in r.sources if s not in sources]
            results.append({"type": "tool_result", "tool_use_id": u.id,
                            "content": json.dumps({"answer_draft": r.text, "facts": r.facts}, default=str)[:60000]})
        msgs.append({"role": "user", "content": results})
    chat["llm"] = msgs
    return {"text": "".join(out_text), "blocks": blocks, "sources": sources, "tool": last_tool}


# ------------------------------------------------------------------ one turn
def turn(chat: dict, text: str):
    """Generator of events; saves the chat when the answer is complete."""
    text = (text or "").strip()
    if chat["title"] == "New chat":
        chat["title"] = (text or (chat.get("attachment") or {}).get("filename") or "New chat")[:60]
    now = datetime.now().isoformat(timespec="seconds")
    att = chat.get("attachment")
    shown = att["filename"] if att and not att.get("shown") else None
    if att:
        att["shown"] = True
    chat["messages"].append({"role": "user", "text": text, "at": now, "attachment": shown})
    mode = "llm" if config.LLM_ENABLED else "offline"
    res = None
    if mode == "llm":
        try:
            res = yield from _llm(chat, text)
        except Exception as e:  # noqa: BLE001 - no network / bad key: answer from the rules instead of failing
            yield {"type": "status", "text": f"Model unavailable ({type(e).__name__}); answering from Canon's rules"}
            mode = "offline"
    if res is None:
        mode = "offline"
        res = yield from _offline(chat, text)
        for b in res["blocks"]:
            yield {"type": "block", "block": b}
    if res["sources"]:
        yield {"type": "sources", "sources": res["sources"]}
    fu = followups(res["tool"], chat["context"]) if res["tool"] else []
    if res["tool"] == "_start":
        res["tool"] = None
    if fu:
        yield {"type": "followups", "items": fu}
    msg = {"role": "assistant", "text": res["text"], "blocks": res["blocks"], "sources": res["sources"], "followups": fu, "mode": mode,
           "at": datetime.now().isoformat(timespec="seconds")}
    chat["messages"].append(msg)
    if mode == "offline":   # keep the model's history consistent if a key is added later
        chat["llm"] += [{"role": "user", "content": text or "(attached a sheet)"}, {"role": "assistant", "content": res["text"] or "(no answer)"}]
    save(chat)
    yield {"type": "done", "message": msg}


def file(fid: str) -> tuple[bytes, str, str]:
    if not re.fullmatch(r"[a-f0-9]{12}", fid or ""):
        raise KeyError(fid)
    d = config.INTELLIGENCE / "files"
    meta = json.loads((d / f"{fid}.json").read_text())
    return (d / f"{fid}.bin").read_bytes(), meta["filename"], meta["mime"]
