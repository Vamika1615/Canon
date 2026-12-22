"""Sightseeing-sheet imports: stored like hotel imports (catalogue/imports.py, kind "tours"), with their own decision log.

A person settles rows the importer couldn't: which product a tour is, or that it's a new product. Applied imports add
their rows to the products on the Tours page as sheet offers. Every decision can be undone.
"""
import json
from pathlib import Path

from samesame import store
from samesame.catalogue import imports as I
from samesame.ingest import tours as T


def _log() -> Path:
    return I._root() / "tour_decisions.jsonl"


def create(data: bytes, filename: str, supplier: str | None) -> tuple[dict, bool]:
    return I.create(data, filename, supplier, T.ingest, kind="tours")


def recheck(import_id: str) -> dict:
    return I.recheck(import_id, T.ingest)


def _rows() -> list[dict]:
    p = _log()
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def decisions() -> dict[tuple, dict]:
    undone = {r["audit_id"] for r in _rows() if r["action"] == "undo"}
    return {(r["import_id"], r["row_id"]): r for r in _rows() if r["action"] == "decide" and r["audit_id"] not in undone}


def decide(import_id: str, row_id: str, value: str, who: str = "ops") -> dict:
    """value: a product (variant) id of the row's attraction, or 'new'."""
    res = I.result(import_id)
    t = next((t for t in res.get("tours", []) if t["id"] == row_id), None)
    if t is None:
        raise I.ImportError_("No such tour in this import.")
    if value != "new" and value not in {v["variant_id"] for vs in store.get().variants_of.values() for v in vs}:
        raise I.ImportError_("No such product.")
    with I.LOCK:
        row = {"audit_id": f"t-{len(_rows()) + 1}", "import_id": import_id, "row_id": row_id, "value": value, "who": who,
               "ts": I._now(), "action": "decide"}
        with _log().open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    return row


def undo(audit_id: str) -> dict:
    with I.LOCK:
        if not any(r["audit_id"] == audit_id and r["action"] == "decide" for r in _rows()):
            raise I.ImportError_("No such decision.")
        row = {"audit_id": audit_id, "action": "undo", "ts": I._now()}
        with _log().open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    return row


def _resolved(import_id: str, res: dict, dec: dict) -> list[dict]:
    st = store.get()
    names = {v["variant_id"]: v["name"] for vs in st.variants_of.values() for v in vs}
    out = []
    for t in res["tours"]:
        d = dec.get((import_id, t["id"]))
        t = dict(t)
        if d:
            t["audit_id"] = d["audit_id"]
            t["decided"] = True
            if d["value"] == "new":
                t.update(status="new", variant_id=None, variant_name=None, why="A person said: a new product.")
            else:
                t.update(status="matched", variant_id=d["value"], variant_name=names.get(d["value"]), why="A person matched it.")
        out.append(t)
    return out


def view(import_id: str) -> dict:
    m = I.meta(import_id)
    if m.get("kind") != "tours":
        raise I.ImportError_("Not a sightseeing import.")
    res = I.result(import_id)
    tours = _resolved(import_id, res, decisions())
    counts = {k: sum(1 for t in tours if t["status"] == k) for k in ("matched", "review", "new")}
    return {**m, "kind": "tours", "currency": res.get("currency"), "tours": tours, "counts": counts, "sheet": res.get("sheet"),
            "notes": res.get("notes", []), "conditions": res.get("conditions", [])}


def listing() -> dict:
    return {"imports": I.list_meta("tours"), "samples": [{"name": "kite", "supplier": "Kite Tours",
                                                          "description": "One row per tour: pickup, times, meals and cancellation in their own columns"}]}


def sheet_offers(variant_id: str) -> list[dict]:
    """Rows of applied sightseeing sheets that resolved to this product."""
    dec = decisions()
    out = []
    for m in I.list_meta("tours"):
        if m["status"] != "applied":
            continue
        for t in _resolved(m["id"], I.result(m["id"]), dec):
            if t.get("variant_id") == variant_id:
                out.append({"supplier": m["supplier"], "file": m["file"], "title": t["title"], "price": t["price"],
                            "currency": t.get("currency"), "import_id": m["id"]})
    return sorted(out, key=lambda o: (o["price"] is None, o["price"] or 0))


def pending() -> list[dict]:
    """Every sightseeing-sheet row still waiting for a person, across drafts and applied imports."""
    dec = decisions()
    out = []
    for m in I.list_meta("tours"):
        if m["status"] == "removed":
            continue
        for t in _resolved(m["id"], I.result(m["id"]), dec):
            if t["status"] == "review":
                out.append({"import_id": m["id"], "supplier": m["supplier"], "file": m["file"], "import_status": m["status"], **t})
    return out
