"""FastAPI app. Reads precomputed artifacts; in demo mode also serves the built frontend."""
import json
import threading
from datetime import date
from functools import lru_cache

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from typing import Literal, Optional

from pydantic import BaseModel

from canon import city, config, find, images, negotiation, placeholders, review, service, store
from canon.catalogue import export as cat_export
from canon.catalogue import imports as cat_imports
from canon.catalogue import ratesdb
from canon.catalogue import view as catalogue
from canon.discover import service as discover
from canon.intelligence import agent as intel
from canon.ingest import sheet as sheets
from canon.labelling.api import router as labelling_router
from canon.remix import approvals as remix_approvals
from canon.remix import book as remix_book
from canon.remix import business as remix_business
from canon.remix import gaps as remix_gaps
from canon.remix import trip as remix_trip
from canon.remix import full_trip
from canon.remix import service as remix
from canon.schemas import (Offer, ActivitySearch, DiscoverProduct, DiscoverResult, BookResponse, BookStats, HotelDetail, HotelSearch, Meta, SheetHotel, Mode, ReviewAck, ReviewItem,
                              ReviewLabel, SimParams, SimResult, SupplierRow)

app = FastAPI(title="Canon", version="0.1.0")
app.include_router(labelling_router)


@app.on_event("startup")
def _warm_remix():
    """Compute the Remix catalogue, gaps and Connected Trip once at start, so no stage click waits on them."""
    if store.ready():
        if config.LOW_MEMORY:
            # Populate the shared store once before concurrent first requests.
            store.get()
            return
        remix.overview(remix.settings())
        remix_gaps.find()
        remix_trip.build()
        remix_trip.demo_seed()
        sheets.warm()
        threading.Thread(target=find.warm, daemon=True).start()                # sight embeddings for the Find box
        threading.Thread(target=catalogue.summary, daemon=True).start()      # names of every catalogue hotel, once


@lru_cache
def _basemap(cid: str = city.ID) -> dict:
    return json.loads((config.raw_osm(cid) / "basemap.geojson").read_text(encoding="utf-8"))


def _city(cid: str | None) -> str:
    """The city a request is about (?city=dubai / paris); the home city when it doesn't say."""
    cid = (cid or city.ID).lower()
    if cid not in city.CITY_IDS:
        raise HTTPException(400, f"city must be one of {list(city.CITY_IDS)}")
    return cid


city_of_sheet_hotel = catalogue.city_of_sheet_hotel


@lru_cache
def _osm_hotels() -> list[dict]:
    raw = json.loads((config.RAW_OSM / "hotels_raw.json").read_text(encoding="utf-8"))
    out = []
    for el in raw["elements"]:
        t = el.get("tags", {})
        c = el.get("center") or el
        name = t.get("name:en") or t.get("name")
        if name and "lat" in c:
            out.append({"osm_id": f"{el['type']}/{el['id']}", "name": name, "lat": c["lat"], "lng": c["lon"]})
    return out


DATA_SOURCE = "synthetic"
SOURCES = {"hotels": "6 synthetic supplier feeds over 300 real OSM hotels",
           "clusters": store.CLUSTER_SOURCE,
           "promise": "fitted on the 30,000-attempt booking log (hotels, tours, tickets, transfers)",
           "remix_parts": "synthetic tickets, lunch vouchers and zone transfers; prices from disclosed tariffs (DATA.md)",
           "review_queue": "the matcher's gray-zone and blocked pairs",
           "metrics": "rebuilt every build: METRICS.md",
           "simulator": "closed-form mock until M5"}


@app.get("/api/meta", response_model=Meta)
def meta():
    manifest = config.BUILD / "manifest.json"
    build = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
    cities = [{"id": c.ID, "name": c.NAME, "country": c.COUNTRY, "airport": c.AIRPORT_CODE, "area": c.DEMO_AREA[0],
               "demo_zone": c.DEMO_ZONE, "zones": [{"id": z[0], "name": z[1]} for z in c.ZONES if z[0] != c.AIRPORT_ZONE]}
              for c in city.all_cities()]
    return Meta(mode=Mode(**{**config.mode(), "data": DATA_SOURCE}), city=config.CITY, currency=config.CURRENCY, build=build,
                sources=SOURCES, cities=cities,
                demo={"book_offers": service.demo_basket(), "book_seed": service.DEMO_SEED, "golden_hotel": service.demo_hotel(),
                      "book_seed_note": "Seed 1 is the first seed tried; it happens to show a failover. Press Fresh seed for new draws, or Run 1,000× for the distribution.",
                      "remix_variant": remix.demo_variant(), "remix_seed": remix.demo_seed(), "trip_seed": remix_trip.demo_seed(),
                      "remix_seed_note": f"Seed {remix.demo_seed()} is the first seed that shows a part failing over (chosen to show it). Press Fresh seed for new draws, or Run 1,000× for how often each outcome happens."})


def _remix_settings(zone=None, agent_share=None, min_saving=None, min_margin=None, min_promise=None, buffer_min=None, preset=None):
    return remix.settings(preset, zone=zone, agent_share=agent_share, min_saving=min_saving, min_margin=min_margin,
                          min_promise=min_promise, buffer_min=buffer_min)


@app.get("/api/remix")
def remix_overview(zone: str | None = None, agent_share: float | None = None, min_saving: float | None = None, min_margin: float | None = None,
                   min_promise: float | None = None, buffer_min: int | None = None, preset: str | None = None):
    return remix.overview(_remix_settings(zone, agent_share, min_saving, min_margin, min_promise, buffer_min, preset))


@app.get("/api/trips/hotels")
def trip_hotels(city: str | None = None):
    return full_trip.hotels(_city(city))


@app.get("/api/trips/plan")
def trip_plan(hotel: str, nights: int = 3, party: str = "family", market: str = "IN", add: str = "", drop: str = ""):
    """A full trip: hotel, airport cars, the must-do activities for this party and a car for every leg, priced as one."""
    split = lambda x: tuple(a for a in x.split(",") if a)  # noqa: E731
    try:
        return full_trip.plan(hotel, nights, party, market, split(add), split(drop))
    except KeyError:
        raise HTTPException(404, "unknown hotel")
    except ValueError as e:
        raise HTTPException(400, str(e))


class TripDecision(BaseModel):
    hotel: str
    nights: int = 3
    party: str = "family"
    market: str = "IN"
    add: str = ""
    drop: str = ""
    decision: str


@app.post("/api/trips/decide")
def trip_decide(req: TripDecision):
    split = lambda x: tuple(a for a in x.split(",") if a)  # noqa: E731
    try:
        return full_trip.decide(req.hotel, req.nights, req.party, req.market, split(req.add), split(req.drop), req.decision)
    except KeyError:
        raise HTTPException(404, "unknown hotel")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/trip")
def connected_trip(min_promise: float | None = None):
    return remix_trip.build(remix.settings(min_promise=min_promise))


class TripBookRequest(BaseModel):
    seed: int


@app.post("/api/trip/book")
def connected_trip_book(req: TripBookRequest):
    return remix_trip.book(req.seed)


# ------------------------------------------------------------------ Canon Intelligence (chat over Canon's data)
MAX_ATTACHMENT = 15 * 1024 * 1024


def _chat(chat_id: str) -> dict:
    try:
        return intel.load(chat_id)
    except KeyError:
        raise HTTPException(404, "No such conversation") from None


@app.get("/api/intelligence/chats")
def intel_chats():
    return {"chats": intel.listing(), "llm": config.LLM_ENABLED, "model": config.LLM_MODEL if config.LLM_ENABLED else None}


@app.post("/api/intelligence/chats")
def intel_new(city: str | None = Query(None)):
    return intel.public(intel.new(_city(city) if city else None))


@app.get("/api/intelligence/chats/{chat_id}")
def intel_get(chat_id: str):
    return intel.public(_chat(chat_id))


@app.delete("/api/intelligence/chats/{chat_id}")
def intel_delete(chat_id: str):
    _chat(chat_id)
    intel.delete(chat_id)
    return {"ok": True}


@app.post("/api/intelligence/chats/{chat_id}/attachment")
async def intel_attach(chat_id: str, file: UploadFile = File(...)):
    chat = _chat(chat_id)
    data = await file.read()
    if not data:
        raise HTTPException(400, "The file is empty")
    if len(data) > MAX_ATTACHMENT:
        raise HTTPException(400, "Attach a sheet under 15 MB")
    a = intel.attach(chat, data, file.filename or "sheet")
    return {"filename": a["filename"], "bytes": a["bytes"]}


@app.delete("/api/intelligence/chats/{chat_id}/attachment")
def intel_detach(chat_id: str):
    chat = _chat(chat_id)
    intel.detach(chat)
    return {"ok": True}


class Ask(BaseModel):
    text: str = ""


@app.post("/api/intelligence/chats/{chat_id}/messages")
def intel_ask(chat_id: str, ask: Ask):
    chat = _chat(chat_id)
    if not ask.text.strip() and not chat.get("attachment"):
        raise HTTPException(400, "Ask a question")
    if len(ask.text) > 4000:
        raise HTTPException(400, "Keep questions under 4,000 characters")

    def events():
        try:
            for ev in intel.turn(chat, ask.text):
                yield f"data: {json.dumps(ev, default=str)}\n\n"
        except Exception as e:  # noqa: BLE001 - the stream is already open: report the failure as an event
            yield f"data: {json.dumps({'type': 'error', 'text': f'Something went wrong: {e}'})}\n\n"
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/intelligence/files/{fid}")
def intel_file(fid: str):
    try:
        data, filename, mime = intel.file(fid)
    except (KeyError, FileNotFoundError):
        raise HTTPException(404, "No such file") from None
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/api/negotiation")
def negotiation_overview(city: str | None = None):
    """Suppliers ranked by what TBO overpays them against the market for identical products (canon/negotiation.py)."""
    return negotiation.overview(_city(city))


def _supplier(sup: str) -> str:
    if sup not in service.SUPPLIERS:
        raise HTTPException(404, f"Unknown supplier {sup}")
    return sup


@app.get("/api/negotiation/{sup}")
def negotiation_detail(sup: str, city: str | None = None):
    try:
        return negotiation.detail(_city(city), _supplier(sup))
    except KeyError:
        raise HTTPException(404, "Nothing to compare for this supplier in this city.")


@app.get("/api/negotiation/{sup}/brief.md")
def negotiation_brief(sup: str, city: str | None = None):
    cid = _city(city)
    return PlainTextResponse(negotiation.brief(cid, _supplier(sup)), media_type="text/markdown",
                             headers={"Content-Disposition": f'attachment; filename="negotiation_brief_{sup}_{cid}.md"'})


@app.get("/api/negotiation/{sup}/request.csv")
def negotiation_request(sup: str, city: str | None = None):
    cid = _city(city)
    return PlainTextResponse(negotiation.rate_request(cid, _supplier(sup)), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="rate_request_{sup}_{cid}.csv"'})


@app.post("/api/negotiation/{sup}/reply")
async def negotiation_reply(sup: str, file: UploadFile = File(...), city: str | None = Form(None)):
    data = await file.read()
    if len(data) > 15_000_000:
        raise HTTPException(413, "Sheets up to 15 MB, please.")
    try:
        return negotiation.import_reply(_city(city), _supplier(sup), data, file.filename or "reply.csv")
    except sheets.SheetError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/negotiation/{sup}/rounds")
def negotiation_clear(sup: str, city: str | None = None):
    negotiation.clear(_city(city), _supplier(sup))
    return {"ok": True}


@app.get("/api/remix/gaps")
def remix_gap_list():
    rs = remix_gaps.find()
    return {"counts": remix_gaps.summary_counts(), "demo": remix.demo_gap(), "items": rs}


@app.get("/api/remix/approvals")
def remix_approval_queue():
    return {"queue": remix_approvals.queue(), "history": remix_approvals.history()}


class ApprovalRequest(BaseModel):
    decision: str
    note: str = ""
    approver: str = "product team"


@app.post("/api/remix/approvals/undo/{audit_id}")
def remix_approval_undo(audit_id: str):
    return remix_approvals.undo(audit_id)


@app.post("/api/remix/approvals/{variant_id}")
def remix_approval_decide(variant_id: str, req: ApprovalRequest):
    if req.decision not in ("approve", "reject"):
        raise HTTPException(400, "decision must be approve or reject")
    try:
        return remix_approvals.decide(variant_id, req.decision, req.approver, req.note)
    except KeyError:
        raise HTTPException(404, f"{variant_id} is not a bundle awaiting approval")


@app.get("/api/remix/{variant_id}")
def remix_detail(variant_id: str, zone: str | None = None, agent_share: float | None = None, min_saving: float | None = None,
                 min_margin: float | None = None, min_promise: float | None = None, buffer_min: int | None = None, preset: str | None = None):
    if variant_id == "demo":
        variant_id = remix.demo_variant()
    r = remix.result(variant_id, _remix_settings(zone, agent_share, min_saving, min_margin, min_promise, buffer_min, preset))
    if r is None:
        raise HTTPException(404, f"no packaged product {variant_id}")
    return r


class RemixBookRequest(BaseModel):
    variant_id: str
    seed: int


@app.post("/api/remix/book")
def remix_book_route(req: RemixBookRequest):
    r = remix.result(req.variant_id, remix.settings()) or remix.gap(req.variant_id)
    if r is None or not r.get("parts"):
        raise HTTPException(404, f"no bundle for {req.variant_id}")
    return remix_book.book(r, req.seed)


@app.get("/api/remix/book/stats")
def remix_book_stats(variant_id: str, runs: int = 1000):
    r = remix.result(variant_id, remix.settings())
    if r is None or not r.get("parts") or not r.get("packaged"):
        raise HTTPException(404, f"no bundle with a package to compare for {variant_id}")
    return remix_book.stats(r, min(runs, 2000))


# ------------------------------------------------------------------ Catalogue: past inventory + supplier-sheet imports
def _resolve_new(data: bytes, filename: str):
    try:
        return sheets.ingest(data, filename, catalogue.for_matching())
    except sheets.SheetError:
        from canon.ingest import layouts, tours
        try:
            rows = layouts.read_tables(data, filename)[0][1][:12]
        except Exception:
            rows = []
        if any(tours.looks_like_tours(r) for r in rows):
            raise sheets.SheetError("This looks like a sightseeing sheet (tour names, no hotels or rooms). "
                                    "Use Import sightseeing sheet instead.")
        raise


def _import_or_404(fn, *a):
    try:
        return fn(*a)
    except cat_imports.ImportError_ as e:
        raise HTTPException(404 if "No such" in str(e) else 400, str(e))


@app.get("/api/catalogue/summary")
def catalogue_summary():
    return catalogue.summary()


@app.get("/api/catalogue/hotels")
def catalogue_hotels(q: str | None = None, source: str | None = None, city: str | None = None):
    return catalogue.hotels(q, source, _city(city) if city else None)


@app.get("/api/catalogue/hotels/{hotel_id}")
def catalogue_hotel(hotel_id: str):
    h = catalogue.hotel(hotel_id)
    if h is None:
        raise HTTPException(404, "No such hotel in the catalogue.")
    return h


@app.get("/api/catalogue/pending")
def catalogue_pending():
    return catalogue.pending()


# ------------------------------------------------------------------ sightseeing sheets (kept apart from hotel sheets)
from canon.catalogue import tour_imports  # noqa: E402

KITE = config.ROOT / "example_sheets" / "Kite_Tours_Dubai_sightseeing_2027_SYNTHETIC.csv"


@app.get("/api/tour-imports")
def tour_imports_list():
    return tour_imports.listing()


@app.post("/api/tour-imports")
async def tour_imports_create(file: UploadFile = File(...), supplier: str | None = Form(None)):
    data = await file.read()
    if len(data) > 15_000_000:
        raise HTTPException(413, "Sheets up to 15 MB, please.")
    try:
        m, created = tour_imports.create(data, file.filename or "tours.csv", supplier)
    except sheets.SheetError as e:
        raise HTTPException(400, str(e))
    return {"created": created, "import": tour_imports.view(m["id"])}


@app.post("/api/tour-imports/samples/kite")
def tour_imports_sample():
    m, created = tour_imports.create(KITE.read_bytes(), KITE.name, "Kite Tours")
    return {"created": created, "import": tour_imports.view(m["id"])}


@app.get("/api/tour-imports/pending")
def tour_imports_pending():
    return tour_imports.pending()


@app.post("/api/tour-imports/decisions/undo/{audit_id}")
def tour_imports_undo(audit_id: str):
    return _import_or_404(tour_imports.undo, audit_id)


@app.get("/api/tour-imports/{import_id}")
def tour_imports_get(import_id: str):
    return _import_or_404(tour_imports.view, import_id)


@app.get("/api/tour-imports/{import_id}/source")
def tour_imports_source(import_id: str):
    data, filename = _import_or_404(cat_imports.source, import_id)
    return Response(data, media_type="application/octet-stream", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


class TourDecision(BaseModel):
    row_id: str
    value: str                          # a product id, or "new"


@app.post("/api/tour-imports/{import_id}/decide")
def tour_imports_decide(import_id: str, d: TourDecision):
    _import_or_404(tour_imports.decide, import_id, d.row_id, d.value)
    return tour_imports.view(import_id)


@app.post("/api/tour-imports/{import_id}/{action}")
def tour_imports_action(import_id: str, action: str):
    _import_or_404(tour_imports.view, import_id)
    if action in ("apply", "remove", "restore"):
        _import_or_404(cat_imports.set_status, import_id, {"apply": "applied", "remove": "removed", "restore": "draft"}[action])
    elif action == "recheck":
        try:
            _import_or_404(tour_imports.recheck, import_id)
        except sheets.SheetError as e:
            raise HTTPException(400, str(e))
    else:
        raise HTTPException(404, "Unknown action.")
    return tour_imports.view(import_id)


@app.post("/api/import")
async def import_any(file: UploadFile = File(...), supplier: str | None = Form(None)):
    """One door for every supplier sheet: works out whether it's a hotel or a sightseeing sheet, then imports it."""
    data = await file.read()
    if len(data) > 15_000_000:
        raise HTTPException(413, "Sheets up to 15 MB, please.")
    name = file.filename or "sheet.csv"
    from canon.ingest.tours import sheet_kind
    kind = sheet_kind(data, name)
    try:
        if kind == "tours":
            m, created = tour_imports.create(data, name, supplier)
        else:
            m, created = cat_imports.create(data, name, supplier, _resolve_new)
    except sheets.SheetError as e:
        raise HTTPException(400, str(e))
    return {"kind": kind, "created": created, "id": m["id"]}


# ------------------------------------------------------------------ the daily source: two SQLite tables of every upload
@app.get("/api/rates/summary")
def rates_summary():
    return ratesdb.summary()


@app.get("/api/rates/template/{kind}")
def rates_template(kind: Literal["hotels", "tours"]):
    """The common sheet format: an empty CSV with the headers every supplier can fill in."""
    name = "hotel_rates_template.csv" if kind == "hotels" else "sightseeing_rates_template.csv"
    return Response(",".join(ratesdb.TEMPLATES[kind]) + "\r\n", media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/rates/{kind}")
def rates_rows(kind: Literal["hotels", "tours"], city_id: str | None = Query(None, alias="city"), supplier: str | None = None, as_of: date | None = None,
               uploaded_on: date | None = None, limit: int = Query(500, ge=1, le=5000)):
    """What suppliers offer on a day (as_of, default today), or exactly what was uploaded on one day (uploaded_on)."""
    where = city.profile(_city(city_id)).NAME if city_id else None
    rows = (ratesdb.on_day(kind, uploaded_on.isoformat(), where, supplier) if uploaded_on
            else ratesdb.current(kind, where, supplier, as_of.isoformat() if as_of else None))
    return {"total": len(rows), "rows": rows[:limit]}


@app.get("/api/imports")
def imports_list():
    return {"imports": cat_imports.list_meta(), "samples": [{"name": k, "supplier": v[1], "description": v[2],
            "files": {f: f"/api/sheets/sample/{f}?name={k}" for f in ("csv", "xlsx") if sheets.sample_path(f, k).exists()}}
            for k, v in sheets.SAMPLES.items()]}


@app.post("/api/imports")
async def imports_create(file: UploadFile = File(...), supplier: str | None = Form(None)):
    data = await file.read()
    if len(data) > 15_000_000:
        raise HTTPException(413, "Sheets up to 15 MB, please.")
    try:
        m, created = cat_imports.create(data, file.filename or "sheet.csv", supplier, _resolve_new)
    except sheets.SheetError as e:
        raise HTTPException(400, str(e))
    return {"created": created, "import": catalogue.import_view(m["id"])}


@app.post("/api/imports/samples/{name}")
def imports_sample(name: str):
    if name not in sheets.SAMPLES:
        raise HTTPException(404, "No such sample.")
    p = sheets.sample_path("xlsx" if name == "plover" else "csv", name)
    if not p.exists():
        raise HTTPException(404, "Sample not built yet: run python start.py --rebuild")
    m, created = cat_imports.create(p.read_bytes(), p.name, sheets.SAMPLES[name][1], _resolve_new)
    return {"created": created, "import": catalogue.import_view(m["id"])}


@app.get("/api/imports/decisions")
def imports_decisions():
    return cat_imports.history()


@app.post("/api/imports/decisions/undo/{audit_id}")
def imports_undo(audit_id: str):
    return _import_or_404(cat_imports.undo, audit_id)


class ColumnAnswer(BaseModel):
    header: str
    field: Optional[str] = None          # None: this column is nothing we use


@app.get("/api/imports/columns")
def imports_columns():
    """The fields a column can be, and what people taught so far."""
    from canon.ingest import columns
    return {"fields": list(columns.SPELLINGS), "memory": columns.memory()}


@app.post("/api/imports/columns")
def imports_column_answer(a: ColumnAnswer):
    """A person says what a column is. Remembered for every later sheet (any supplier)."""
    from canon.ingest import columns
    try:
        return {"memory": columns.remember(a.header, a.field)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/imports/{import_id}")
def imports_get(import_id: str):
    return _import_or_404(catalogue.import_view, import_id)


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@app.get("/api/imports/{import_id}/clean")
def imports_clean(import_id: str):
    """The import as one clean table: a row per rate, supplier's words next to the catalogue's, plus hotels and terms."""
    data, filename = _import_or_404(cat_export.import_workbook, import_id)
    return Response(data, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/api/catalogue/export")
def catalogue_export():
    """Every contracted rate in the catalogue, from all applied supplier sheets, in one clean workbook."""
    return Response(cat_export.catalogue_workbook(), media_type=XLSX,
                    headers={"Content-Disposition": 'attachment; filename="canon_catalogue_sheet_rates.xlsx"'})


@app.get("/api/imports/{import_id}/source")
def imports_source(import_id: str):
    data, filename = _import_or_404(cat_imports.source, import_id)
    return Response(data, media_type="application/octet-stream", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


class Decision(BaseModel):
    sheet_id: str
    kind: str
    value: str
    room: str | None = None


@app.post("/api/imports/{import_id}/decide")
def imports_decide(import_id: str, d: Decision):
    _import_or_404(cat_imports.decide, import_id, d.sheet_id, d.kind, d.value, d.room)
    return catalogue.import_view(import_id)


@app.post("/api/imports/{import_id}/{action}")
def imports_action(import_id: str, action: str):
    if action == "apply":
        _import_or_404(cat_imports.set_status, import_id, "applied")
    elif action == "remove":
        _import_or_404(cat_imports.set_status, import_id, "removed")
    elif action == "restore":
        _import_or_404(cat_imports.set_status, import_id, "draft")
    elif action == "recheck":
        try:
            _import_or_404(cat_imports.recheck, import_id, lambda d, f: sheets.ingest(d, f, catalogue.for_matching(exclude=import_id)))
        except sheets.SheetError as e:
            raise HTTPException(400, str(e))
    else:
        raise HTTPException(404, "Unknown action.")
    return catalogue.import_view(import_id)


# ------------------------------------------------------------------ Supplier Sheets (single-file preview, kept for compatibility)
@app.get("/api/sheets/sample")
def sheets_sample():
    if not sheets.sample_path("csv").exists():
        raise HTTPException(404, "Weaver's sample sheet isn't built yet: run python start.py --rebuild")
    return {"supplier": "Weaver", "synthetic": True, "rows": sum(1 for _ in sheets.sample_path("csv").open(encoding="utf-8")) - 1,
            "files": {f: f"/api/sheets/sample/{f}" for f in ("csv", "xlsx") if sheets.sample_path(f).exists()}}


@app.get("/api/sheets/sample/{fmt}")
def sheets_sample_file(fmt: str, name: str = "weaver"):
    if fmt not in ("csv", "xlsx") or name not in sheets.SAMPLES or not sheets.sample_path(fmt, name).exists():
        raise HTTPException(404, "no such sample")
    return FileResponse(sheets.sample_path(fmt, name), filename=f"{sheets.SAMPLES[name][0]}_SYNTHETIC.{fmt}")


@app.post("/api/sheets/sample/ingest")
def sheets_ingest_sample():
    return sheets.ingest_sample()


@app.post("/api/sheets/ingest")
async def sheets_ingest(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > 10_000_000:
        raise HTTPException(413, "Sheets up to 10 MB, please.")
    try:
        return sheets.ingest(data, file.filename or "sheet.csv")
    except sheets.SheetError as e:
        raise HTTPException(400, str(e))


@app.get("/api/hotels/search", response_model=HotelSearch)
def hotels_search(city: str | None = None):
    """The agent's search in one city, with the catalogue's supplier-sheet imports folded in: matched sheets badge
    their hotel's card; hotels only a sheet knows about are listed after the ranked ones (no offers to rank them on)."""
    cid = _city(city)
    res = service.hotel_search(cid).model_copy(deep=True)
    st = catalogue.state()
    for card in res.canon:
        sheets_here = st["attached"].get(card.cluster_id, [])
        card.sheet_suppliers = sorted({x["supplier"] for x in sheets_here})
        card.sheet_rates = sum(len(x["rates"]) for x in sheets_here)
    added = []
    for h in st["imported"].values():
        if city_of_sheet_hotel(h) != cid:
            continue
        prices = [(r["price"], r.get("currency")) for r in h["rates"] if r.get("price") is not None]
        low = min(prices, key=lambda p: p[0]) if prices else (None, None)
        added.append(SheetHotel(id=h["id"], name=h["name"], star=h["star"], address=h["address"],
                                suppliers=sorted({x["supplier"] for x in h["sources"]}), rooms=len(h["rooms"]), rates=len(h["rates"]),
                                from_rate=low[0], currency=low[1]))
    res.from_sheets = sorted(added, key=lambda h: h.name.lower())
    return res


@app.get("/api/hotels/{cluster_id}/rooms/{room_id}/offers", response_model=list[Offer])
def room_offers(cluster_id: str, room_id: str):
    """Every supplier's offer for one room of a hotel, with True Price."""
    try:
        if cluster_id == "demo":
            cluster_id = service.demo_hotel()
        return service.priced_offers(cluster_id, room_id)
    except KeyError:
        raise HTTPException(404, "unknown hotel or room")


@app.get("/api/hotels/{cluster_id}", response_model=HotelDetail)
def hotel(cluster_id: str):
    if cluster_id == "demo":                     # presenter alias for the golden-case hotel
        cluster_id = service.demo_hotel()
    if cluster_id not in store.get().listings_of:
        raise HTTPException(404, f"no hotel {cluster_id}")
    return service.hotel_detail(cluster_id)


class BookRequest(BaseModel):
    offer_ids: list[str]
    seed: int


@app.post("/api/book", response_model=BookResponse)
def book(req: BookRequest):
    unknown = [o for o in req.offer_ids if o not in store.get().offer]
    if unknown:
        raise HTTPException(404, f"unknown offers {unknown}")
    return BookResponse(seed=req.seed, results=service.book(req.offer_ids, req.seed))


@app.get("/api/book/stats", response_model=BookStats)
def book_stats(offer_ids: str = "", runs: int = 1000):
    ids = offer_ids.split(",") if offer_ids else service.demo_basket()
    agg = {i: {"offer_id": i, "confirmed_first_time": 0, "paid_price_rise": 0, "via_failover": 0, "failed": 0} for i in ids}
    for seed in range(1, min(runs, 5000) + 1):
        for r in service.book(ids, seed):
            repriced = any(st.event == "price_changed" for st in r.steps)
            key = ("failed" if r.status == "failed" else "via_failover" if r.via_failover
                   else "paid_price_rise" if repriced else "confirmed_first_time")
            agg[r.offer_id][key] += 1
    return BookStats(runs=min(runs, 5000), per_offer=list(agg.values()))


@app.get("/api/activities/search", response_model=ActivitySearch)
def activities(q: str = city.DEMO_QUERIES[0][0]):
    return service.activity_search(q)


@app.get("/api/discover", response_model=DiscoverResult)
def things_to_do(market: str = "IN", party: str = "family", zone: str | None = None, sort: str = "canon", city: str | None = None):
    """Every sightseeing product in a city, ranked for one client by the learned model (discover/). A zone names its city."""
    try:
        return discover.things_to_do(market, party, zone, sort, _city(city) if city else None)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/discover/{product_id}", response_model=DiscoverProduct)
def tour_product(product_id: str):
    """One tour product: every supplier listing Canon merged into it."""
    try:
        return discover.product(product_id)
    except ValueError as e:
        raise HTTPException(404, str(e))


# What decides what lands in "Check matches": the hotel matcher's thresholds and its strongest signals, in plain words.
SIGNAL_WORDS = {"core_jaccard": "Distinctive words in the name", "name_partial": "One name contained in the other",
                "phone_match": "Same phone number", "dist_log": "Distance apart", "addr_sort": "Address wording",
                "star_delta": "Star rating", "name_set": "Same name words", "checkin_eq": "Same check-in time",
                "name_sort": "Name in any order", "emb_cos": "Description meaning (text embedding)",
                "amen_jaccard": "Shared amenities", "img_min_ham": "Look-alike photos", "same_supplier": "Same supplier",
                "family_match": "Same hotel brand", "short_code": "Supplier short codes"}


@app.get("/api/find")
def find_anything(q: str = ""):
    """One search box: cities, hotels and sights in every city, and a trip described in plain words (find.py; no LLM)."""
    return find.find(q[:200])


@app.get("/api/review/model")
def review_model():
    m = store.get().matcher
    imp = sorted(((k, v) for k, v in m["importance"].items() if v > 0), key=lambda kv: -kv[1])
    total = sum(v for _, v in imp) or 1
    return {"model": "LightGBM classifier on pairs of supplier listings", "auto_merge": m["auto_merge"], "gray_low": m["gray_low"],
            "precision_at_auto": m["val_precision_at_auto"], "recall_at_auto": m["val_recall_at_auto"], "scoring": m["scoring"],
            "pairs": m["candidate_pairs"], "decisions": m["decisions"],
            "signals": [{"key": k, "label": SIGNAL_WORDS.get(k, k.replace("_", " ")), "share": round(v / total, 4)} for k, v in imp[:6]]}


@app.get("/api/review/queue", response_model=list[ReviewItem])
def review_queue():
    return review.queue()


@app.post("/api/review/{pair_id}/label", response_model=ReviewAck)
def review_label(pair_id: str, body: ReviewLabel):
    if pair_id not in {it.pair_id for it in review.queue()}:
        raise HTTPException(404, f"{pair_id} is not in the review queue")
    r = review.label(pair_id, body.label, body.reviewer)
    return ReviewAck(ok=True, audit_id=r["audit_id"], streak=r["streak"], model_was_right=r["model_was_right"], truth=r["truth"])


@app.post("/api/review/undo/{audit_id}")
def review_undo(audit_id: str):
    return {"ok": review.undo(audit_id)}


@app.get("/api/review/audit")
def review_audit():
    return review.audit_log()


@app.get("/api/metrics")
def metrics():
    """Evaluation report written by canon.eval.report at build time (also rendered to METRICS.md)."""
    return json.loads((config.BUILD / "metrics.json").read_text(encoding="utf-8"))


@app.post("/api/sim", response_model=SimResult)
def sim(p: SimParams):
    res = placeholders.simulate(p)
    arm = next(a for a in res.arms if a.arm == "canon")
    preset = "pessimistic" if p.failure_scale > 1.2 else None
    res.remix = remix_business.case(arm.bookings_per_search, remix.settings(preset))
    return res


@app.get("/api/suppliers", response_model=list[SupplierRow])
def supplier_report():
    return service.suppliers()


@app.get("/api/img/{kind}/{key}.svg", include_in_schema=False)
def img(kind: str, key: str):
    svg = images.activity_svg(key) if kind == "activity" else images.hotel_svg(key)
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/basemap")
def basemap(city: str | None = None):
    return _basemap(_city(city))


@app.get("/api/base/hotels")
def base_hotels():
    """M0: raw OSM base truth, before any supplier layer exists."""
    return {"source": "OpenStreetMap (ODbL)", "hotels": _osm_hotels()}


# generated illustrative images (procedural; see data/build/images/LICENSES.csv)
(config.BUILD / "images").mkdir(parents=True, exist_ok=True)
app.mount("/api/images", StaticFiles(directory=config.BUILD / "images"), name="images")


# ---- demo mode: serve the built SPA from the same port (one process on stage)
if config.FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=config.FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        f = config.FRONTEND_DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(config.FRONTEND_DIST / "index.html")
