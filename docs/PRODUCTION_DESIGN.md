# Canon in production: design and phased plan

What the prototype does today, what changes for many cities and many users, and in what order. Supplier data comes in
as **sheets** (CSV / Excel), not supplier APIs. No LLM anywhere in the pipeline: rules plus learned models, so cost does
not grow with a token bill.

---

## 1. Where the prototype stands

| Area | Today (built and tested) | Known limit |
|---|---|---|
| Sheet import | Any layout (flat, price grid, rotated, multi-tab). Columns by exact name, by a person's earlier answer, or by the closest known spelling checked against the values (`ingest/columns.py`). Footnotes read into terms: minimum stay, tax, city fee, extra bed, children, validity. | Rules cover English wording; other languages need their words added. |
| Hotel matching | LightGBM on name, distance, phone, address, stars, images. Candidate rules also catch renamed listings (same phone or street within 300 m). Never-merge rules: different brand, different branch number, **same brand at a different named location**, too far apart. | Measured on synthetic feeds; no blind human-labelled set yet. |
| Room matching | Parser (tier, bed, view, occupancy, smoking) + LightGBM room model. A room is kept apart from its rate offers (board, refundability, cancellation, payment live on the offer). | Smoking and occupancy are read but the synthetic feeds rarely state them. |
| Tours | Tour DNA (pickup, meals, access, option, group, slot, language, cancellation) + pairwise LightGBM. Unstated fields stay unknown. | 168 synthetic listings. |
| People | Review shows evidence for / against / missing. Answers: same, variant, different, **not sure** (kept apart, teaches nothing). Every decision can be undone. Decisions become per-supplier aliases for the next sheet (`catalogue/view.py: learned`). | Aliases are exact names per supplier; no model retrain on clicks (by design). |
| Rates | Versioned: a later sheet from the same supplier supersedes the same rate (kept, marked superseded); past end dates are expired. | Validity comes from sheet columns or a validity footnote. |
| Bundles | Every feasible assembly checked under hard rules; best per goal (cheapest, most reliable, best margin); says "keep the package" or "no bundle" when nothing passes. Marked **quoted, not live-checked**. | Exhaustive search per package; a solver (OR-Tools) only pays off for multi-day itineraries. |

## 2. Scaling to many cities

Matching is local, so the work splits by city and runs in parallel.

- **Partition:** every listing gets a destination (country > city > area) from its coordinates; jobs run per city.
- **Candidates stay local:** hotels within a few km (plus phone / street / name rules), rooms inside one hotel, tours inside
  one attraction. Cost grows with listings, not with listings squared (Dubai: 1,267 listings gave 12,950 pairs, not 800,000).
- **One model per entity type** (hotel, room, tour) trained on all cities: the signals mean the same everywhere.
  Precision is checked per city; dense chain cities may get a stricter auto-merge bar.
- **Incremental:** a new sheet is compared only with its own area; nothing is rebuilt.

Rough sizing: Dubai's full build takes about 30 s on a laptop. One million listings across 500 cities, split over 50
workers, would take about 10 to 15 minutes; daily sheet updates take seconds. This is an estimate, not a measurement.

## 3. Target architecture

| Piece | Choice | Why |
|---|---|---|
| API and UI | FastAPI + React (as now) | Already built |
| Main store | PostgreSQL | Many users, transactions, history |
| Location | PostGIS | Nearby search, destination hierarchy |
| Files | S3-compatible storage | Original sheets kept forever |
| Jobs | A queue (Celery + Redis or similar) | Large sheets processed in the background, retried safely |
| Models | LightGBM files, versioned | Retrained on a schedule, released after a check |

Start with PostgreSQL, file storage and a job queue. Add more only when usage shows a need.

### Core tables

```
destination      (id, parent_id, kind: country|city|area, name, geom)
supplier         (id, name)
import           (id, supplier_id, file_key, sha256, status: uploaded|processing|needs_check|done|failed, uploaded_at, applied_at)
supplier_hotel   (id, import_id, supplier_id, name_as_written, address, phone, geom, star)     -- never edited, never deleted
hotel            (id, destination_id, name, geom, star)                                         -- the canonical hotel
hotel_link       (supplier_hotel_id, hotel_id, how: model|rule|person|alias, p, decided_by, at, undone_at)
supplier_room    (id, supplier_hotel_id, name_as_written, code, tier, bed, view, adults, children, smoking)
room             (id, hotel_id, name, tier, bed, view, max_occupancy)
room_link        (supplier_room_id, room_id, how, p, decided_by, at, undone_at)
rate             (id, supplier_room_id, import_id, plan, board, occupancy, valid_from, valid_to, price, currency,
                  cancel, tax_included, status: current|superseded|expired, superseded_by)
condition        (id, import_id, kind, text, values jsonb)
alias            (supplier_id, kind: hotel|room|column, as_written, target_id, from_decision_id)
decision         (id, kind, subject_id, value, who, at, undone_at)                               -- append-only audit
```

Merging never destroys a supplier record: a merge is a link, a split is undoing links. That is what makes wrong merges
recoverable at scale.

### Import as a job

`Upload → store file → parse and validate → resolve hotels → resolve rooms → people's queue → publish`. Each step writes
its status; a failed step retries without creating duplicates, because rows are keyed by (import, sheet row).

## 4. Measuring it

| Module | Metric | Target to start with |
|---|---|---|
| Sheet reader | Columns read right; footnotes read right | Measured on real sheets |
| Hotel matching | Precision and recall of automatic merges | Precision ≥ 99.5% |
| Room matching | Right room on automatic mappings | Precision ≥ 99% |
| Tours | Right product grouping | Precision ≥ 99% |
| People | Share needing a person; time per decision | Falling over time |
| Reliability | Predicted vs real booking success | Calibrated per city |
| Bundles | Share that book cleanly | Measured live |

These are proposed targets, not results. The step that matters most is a **blind, human-labelled set of real supplier
records**: today's scores are measured against the synthetic generator's answers.

## 5. Phases

1. **Foundation:** PostgreSQL + file storage + job queue; destination hierarchy; the tables above; real supplier sheets
   with a blind labelled set.
2. **Matching on real data:** retrain hotel, room and tour models on labelled real pairs; tune never-merge rules per city;
   grow the room and footnote vocabularies for new languages.
3. **Commercial:** reliability per supplier × city × category with shrinkage and visible sample sizes; alerts when a
   supplier gets worse than its own baseline (needs real booking outcomes).
4. **Bundles at scale:** multi-day itineraries with a solver; a live check with each supplier before a bundle is sold.

## 6. Deliberately not built

- Supplier APIs: sheets are the input.
- LLM extraction or matching: rules and learned models cover it, with no token cost.
- Automatic merges or publishing without the precision bar and a person for anything uncertain.
- A chatbot or autonomous agents.
