"""Clean Excel downloads: one import, or every supplier-sheet rate in the catalogue.

Whatever layout a supplier sent (price grid, rotated grid, one row per rate), the download is the same
flat table: one row per rate, with the hotel and room as the supplier wrote them next to the catalogue
hotel and room they were matched to, plus the sheet's terms as their own tab.
"""
import io
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from samesame.catalogue import imports as I
from samesame.catalogue import view as V
from samesame.ingest import sheet as S

HEAD_FILL = PatternFill("solid", fgColor="1F4677")
HEAD_FONT = Font(bold=True, color="FFFFFF")
WAIT_FILL = PatternFill("solid", fgColor="FDF1DC")

HOTEL_MATCH = {"inventory": "Matched to catalogue", "imported": "Matched to a hotel from an earlier sheet", "new": "New hotel"}
ROOM_MATCH = {"mapped": "Mapped", "new": "New room", "person": "Waiting for a person"}
RATE_COLS = [("Supplier", 14), ("Hotel (as written)", 30), ("Catalogue hotel", 32), ("Catalogue ID", 20), ("Hotel match", 24),
             ("Room (as written)", 28), ("Room code", 11), ("Catalogue room", 28), ("Room match", 20), ("Rate plan", 18),
             ("Season from", 12), ("Season to", 12), ("Days", 10), ("Occupancy", 13), ("Net price", 11), ("Currency", 9), ("Cancellation", 30)]


def _date(s):
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return s


def _sheet(wb: Workbook, title: str, cols: list[tuple[str, int]], rows: list[list], wait_col: int | None = None):
    ws = wb.create_sheet(title)
    ws.append([c for c, _ in cols])
    for i, (_, w) in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
        cell = ws.cell(row=1, column=i)
        cell.fill, cell.font, cell.alignment = HEAD_FILL, HEAD_FONT, Alignment(vertical="center")
    for r in rows:
        ws.append(r)
        if wait_col is not None and isinstance(r[wait_col], str) and r[wait_col].startswith("Waiting"):
            for c in ws[ws.max_row]:
                c.fill = WAIT_FILL                       # rows a person still has to decide stand out
    for row in ws.iter_rows(min_row=2):
        for c in row:
            if isinstance(c.value, date):
                c.number_format = "yyyy-mm-dd"
            elif isinstance(c.value, float):
                c.number_format = "#,##0.00"
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = ws.dimensions
    return ws


def _terms_row(hotel: str, c: dict, supplier: str) -> list:
    detail = ""
    if c["kind"] == "discount":
        detail = f"{c['percent']:g}% off for {c['min_nights']}" + (f"–{c['max_nights']}" if c.get("max_nights") else "+") + " nights"
    elif c["kind"] == "markup":
        detail = f"mark up {c['percent']:g}%"
    elif c["kind"] == "min_stay" and c.get("fee") is not None:
        detail = f"{c['fee']:g} per room per night if the minimum stay isn't met"
    elif c["kind"] == "booking_window":
        detail = f"{c.get('from') or '?'} to {c.get('to') or '?'}"
    return [supplier, hotel, c["kind"].replace("_", " "), detail, c["text"]]


def _dedupe_terms(rows: list[list]) -> list[list]:
    """A footnote printed once under a grid applies to every hotel on it: list it once, naming the hotels."""
    by: dict[tuple, list] = {}
    for sup, hotel, kind, detail, text in rows:
        by.setdefault((sup, kind, detail, text), []).append(hotel)
    hotels_of = {}
    for sup, hotel, *_ in rows:
        hotels_of.setdefault(sup, set()).add(hotel)
    out = []
    for (sup, kind, detail, text), hs in by.items():
        hs = sorted(set(hs))
        who = "All hotels on the sheet" if len(hs) > 1 and set(hs) == hotels_of[sup] else ", ".join(hs)
        out.append([sup, who, kind, detail, text])
    return out


TERM_COLS = [("Supplier", 14), ("Hotel", 32), ("Kind", 16), ("Read as", 40), ("As written on the sheet", 90)]


def _about(wb: Workbook, lines: list[tuple[str, str]]):
    ws = wb.create_sheet("About")
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 22, 100
    for k, v in lines:
        ws.append([k, v])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True)


def _bytes(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def import_workbook(import_id: str) -> tuple[bytes, str]:
    """One import, decisions applied, in a flat clean table. Works for drafts too (matches shown as they stand)."""
    v = V.import_view(import_id)
    m, res = v["meta"], I.result(import_id)
    rates_by_sheet = {h["sheet_id"]: h["rates"] for h in res["hotels"]}
    rate_rows, hotel_rows, term_rows = [], [], []
    for h in v["hotels"]:
        f = h["final"]
        cat_name = f["name"] if f else None
        cat_id = f["id"] if f else None
        match = HOTEL_MATCH[f["kind"]] if f else "Waiting for a person"
        rooms = {S.room_key(r["raw"]): r for r in h["rooms"]}
        rates = rates_by_sheet.get(h["sheet_id"], [])
        hotel_rows.append([h["name"], cat_name, cat_id, match, ("Person" if h["by_person"] else "Canon") if f else "",
                           len(h["rooms"]), len(rates), ", ".join(h["rate_plans"]), h["seasons"]])
        for x in rates:
            r = rooms.get(S.room_key(x["room"]), {})
            room_match = ROOM_MATCH.get(r.get("status"), "") if f else "Waiting for a person"
            cat_room = r.get("room") if r.get("status") == "mapped" else (x["room"] if r.get("status") == "new" else None)
            rate_rows.append([m["supplier"], h["name"], cat_name, cat_id, match, x["room"], x.get("code"), cat_room, room_match,
                              x["plan"], _date(x["season_from"]), _date(x["season_to"]), x.get("days"), x.get("occupancy"),
                              float(x["price"]), x.get("currency") or res.get("currency"), x.get("cancel")])
        term_rows += [_terms_row(h["name"], c, m["supplier"]) for c in h.get("conditions", [])]
    term_rows = _dedupe_terms(term_rows)
    wb = Workbook()
    wb.remove(wb.active)
    _sheet(wb, "Rates", RATE_COLS, rate_rows, wait_col=4)
    _sheet(wb, "Hotels", [("Hotel (as written)", 32), ("Catalogue hotel", 32), ("Catalogue ID", 20), ("Hotel match", 34), ("Decided by", 11),
                          ("Rooms", 8), ("Rates", 8), ("Rate plans", 30), ("Seasons", 9)], hotel_rows, wait_col=3)
    _sheet(wb, "Terms", TERM_COLS, term_rows)
    _about(wb, [("Supplier", m["supplier"]), ("Original file", m["file"]), ("Layout read", m.get("layout") or ""),
                ("Import status", m["status"]), ("Uploaded", m["uploaded_at"][:19].replace("T", " ")),
                ("Rates", str(len(rate_rows))), ("Hotels", str(len(hotel_rows))),
                ("How to read it", "One row per rate. 'As written' columns are the supplier's own words; 'Catalogue' columns are what Canon "
                                   "matched them to. Rows waiting for a person are shaded. Prices are net, in the sheet's currency."),
                ("Generated by", "Canon. Sample suppliers and their prices are synthetic.")])
    stem = m["file"].rsplit(".", 1)[0]
    return _bytes(wb), f"{stem}_clean.xlsx"


def catalogue_workbook() -> bytes:
    """Every contracted rate in the catalogue (all applied imports, decisions applied), one row per rate."""
    st = V.state()
    rate_rows, term_rows = [], []
    for cid, sheets in st["attached"].items():
        name = V.inventory_name(cid)
        for x in sheets:
            for r in x["rates"]:
                rate_rows.append(_cat_row(r, x["as_written"], name, cid, HOTEL_MATCH["inventory"]))
            term_rows += [_terms_row(name, c, x["supplier"]) for c in x["conditions"]]
    for hid, h in st["imported"].items():
        written = {s["supplier"]: s["as_written"] for s in h["sources"]}
        for r in h["rates"]:
            rate_rows.append(_cat_row(r, written.get(r["source_supplier"], h["name"]), h["name"], hid, "Added from a sheet"))
        term_rows += [_terms_row(h["name"], c, c.get("source_supplier", "")) for c in h["conditions"]]
    rate_rows.sort(key=lambda r: (r[2] or "", r[0], r[7] or "", r[9], r[10] or date.min))
    wb = Workbook()
    wb.remove(wb.active)
    cols = RATE_COLS[:4] + [("In catalogue as", 22)] + RATE_COLS[5:] + [("From file", 34)]
    term_rows = _dedupe_terms(term_rows)
    _sheet(wb, "Rates", cols, rate_rows, wait_col=8)
    _sheet(wb, "Terms", TERM_COLS, term_rows)
    _about(wb, [("Contents", "Every rate from every supplier sheet added to the Canon catalogue, decisions applied."),
                ("Sheets", str(len(st["applied"]))), ("Rates", str(len(rate_rows))),
                ("Hotels", str(len(st["attached"]) + len(st["imported"]))),
                ("How to read it", "One row per rate, sorted by catalogue hotel. 'As written' columns are the supplier's own words. "
                                   "Rooms still waiting for a person are shaded. Prices are net, in each sheet's currency."),
                ("Generated by", "Canon. Sample suppliers and their prices are synthetic.")])
    return _bytes(wb)


def _cat_row(r: dict, as_written: str, name: str, cid: str, how: str) -> list:
    return [r["source_supplier"], as_written, name, cid, how, r["room"], r.get("code"),
            r["room_name"] if r["room_status"] != "person" else None, ROOM_MATCH.get(r["room_status"], ""),
            r["plan"], _date(r["season_from"]), _date(r["season_to"]), r.get("days"), r.get("occupancy"), float(r["price"]),
            r.get("currency"), r.get("cancel"), r["source_file"]]
