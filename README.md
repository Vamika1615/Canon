<div align="center">

# Canon

### Every supplier sheet, one clean catalogue.

**[▶ Try the live demo: canon-oirz.onrender.com](https://canon-oirz.onrender.com)**

![Track 2](https://img.shields.io/badge/TBO%20hackathon-Track%202%3A%20Multi--supplier%20Inventory-13213C)
![Cities](https://img.shields.io/badge/cities-Dubai%20%7C%20Paris-E8833A)
![False merges](https://img.shields.io/badge/false%20hotel%20merges-0-2E8B57)
![Offline](https://img.shields.io/badge/LLM-optional%20%C2%B7%20runs%20offline-3D6FB6)

</div>

> The live demo runs on Render's free tier. If it's been asleep, the first page can take about a minute to load.

---

## One hotel. Six suppliers. Six names.

TBO buys the same hotels and tours from many suppliers, and every supplier describes them its own way:

| Supplier | How they write it |
|---|---|
| Kestrel | `MARRIOTT MARQUIS DUBAI CEREK` |
| Mynah | `Marriott Cerek Dubai` |
| Heron | `Marriott Dubai with pool` |
| Bulbul | `MRQS DXB CRK HTL` |
| Hornbill | `marriot marquis creek (room only)` |
| Sunbird | `Marriott Marquis, Deira Creekside` |
| **Canon** | **Marriott Marquis Dubai Creek: one hotel, six offers** |

Rooms are worse (`HP SUP KG CV` vs `Superior Room, 1 King Bed`), and every rate sheet arrives in its own layout: season grids, weekday and occupancy columns, one tab per rate plan, terms hidden in footnotes. Until someone knows two listings are *the same room*, nobody can say who's cheaper, who's reliable, or where TBO is overpaying.

**Canon reads the sheets, matches everything to one catalogue, and asks a person only when it isn't sure.** Then it helps TBO's buying teams use that catalogue to buy better.

> Canon is an internal tool for TBO's procurement, contracting and supplier-partnership teams. The six suppliers are fictional and their data is **synthetic**; the hotels and attractions are real (OpenStreetMap, Wikimedia, Wikipedia).

---

## Try it in two minutes

Open the [live demo](https://canon-oirz.onrender.com), or run it locally (below), then:

1. **Hotels** → see 86 supplier listings collapse into 20 hotels, each ranked on **True Price** (the rate weighted by how often that supplier actually honours it).
2. **Hotels → Import hotel sheet** → drop a sample from [`example_sheets/`](example_sheets/). Watch Canon read the layout, match the hotels and map the rooms.
3. **Hotels → Check matches** → the handful of hotels and rooms Canon wasn't sure about. Confirm, reject or pick, with the reason shown. Every decision can be undone.
4. **Sightseeing** → tours from every supplier grouped by **Variant DNA** (same attraction, same option, same pickup), with their own **Check matches**.
5. **Intelligence** → ask the catalogue anything:
   - *"Which suppliers are consistently overpriced?"*
   - *"Which suppliers are most reliable?"*
   - *"What should TBO buy? What's in demand?"*
   - *"Compare Mynah and Kestrel"*, then *"Draft an email requesting better rates from them"*

---

## What's inside

### 📥 Import any rate sheet
CSV or Excel, in the layouts suppliers really send:
- **price grids**: a block per hotel, seasons across, Sun–Wed / Thu–Sat and SGL / DBL sub-columns, room codes, extra-guest columns, one tab per rate plan (`base`, `5 Nts+`, `6% OFF`), merged headers;
- **one row per rate**, with columns found by their usual spellings;
- **rotated grids** (rooms across, seasons down).

Footnotes become terms: discount tiers ("1–4 nights 20%"), mark-ups ("rates must be marked up 25%"), minimum-stay fees and booking windows. Every upload is also kept **by day** in SQLite (`hotel_rates`, `sightseeing_rates`), so Canon can tell you what every supplier offered on any date: `GET /api/rates/hotels?city=paris&as_of=2027-01-10`.

### 🔗 Match it to what TBO already sells
- **Hotels:** Twin Finder, a LightGBM model over names, distance, phones, photos and MiniLM embeddings, with constrained clustering so look-alikes stay apart. Next year's sheet attaches to this year's hotel.
- **Rooms:** by supplier code, by name, or by tier + bed + view with the hotel's own name stripped out.
- **Tours:** grouped by Variant DNA, so a "sunset" slot is never pooled with a "morning" one.

### 🙋 People decide only what's uncertain
Anything below the auto-merge bar goes to **Check matches**: on the Hotels page for hotels, rooms and supplier listings, and on the Sightseeing page for tours. Out of 3,367 scored hotel pairs, people see **76 review items**. Every decision is logged and undoable, and an import stays a draft until you add it.

### ⚖️ One catalogue, priced fairly
Offers are ranked on **True Price**, not sticker price. The **Promise model** learns from the booking log how often each supplier honours its quoted price, by product and lead time. If a booking fails, Canon fails over **only to the same room** from another supplier.

### 💬 Canon Intelligence
A chat for TBO's buying teams that answers **only from Canon's own data**:
- who's priced above market on *identical* rooms, and how much money is at stake;
- which suppliers are most and least reliable;
- what agents book most, and the reliable supplier to buy it from;
- which hotels got more expensive;
- what a supplier's latest sheet, or one you attach, looks like against the market.

Answers come with tables, charts, sources, downloadable reports and **rate-request emails that never reveal another supplier's price**. It uses **Groq (GPT-OSS 20B)** with read-only tools when a key is set, and falls back to an **offline rule engine** when it isn't.

### 🤝 Supplier negotiation
At `/negotiate`: every rate above market for the identical product, the money at stake from the booking log, and a ready rate request per supplier.

---

## The numbers

All generated by the build and written to [METRICS.md](METRICS.md); nothing is typed in by hand.

| | |
|---|---|
| **0** false hotel merges | across 3,264 true pairs (precision 1.000, recall 0.960) |
| **0 of 217** | real same-brand hotels under 3 km apart merged by mistake |
| **1.000 / 0.951** | room precision / recall over 6,768 supplier room names |
| **122 of 122** | sightseeing variants recovered from 296 listings |
| **28 / 28 · 67 / 67** | hotels and rooms matched right on the Weaver test sheet |
| **76** | review items for a person, out of 3,367 scored pairs |
| **0.455** vs 0.499 | Promise model log loss vs one market-wide rate, on 30 days it never saw |

> We wrote the data generator, the matcher and the test sheets, so treat these as an upper bound. METRICS.md lists every caveat.

---

## How it works

```mermaid
flowchart LR
  subgraph In["What suppliers send"]
    S[Rate sheets: grids, flat, rotated; CSV / XLSX]
    F[6 supplier feeds: hotels, rooms, offers, tours]
  end
  subgraph Canon["Canon"]
    L[Layout reader<br/>seasons, weekdays, occupancy, tabs, terms]
    M[Matching<br/>Twin Finder, codes, names, earlier imports]
    R[Room mapping<br/>code, name, tier + bed + view]
    P[Check matches<br/>people decide the uncertain, undo]
    C[(One catalogue<br/>inventory + imports + decisions)]
  end
  subgraph Out["What it enables"]
    T[Offers on True Price<br/>failover to the same room only]
    V[Tours grouped by Variant DNA]
    B[Canon Intelligence<br/>overpricing, reliability, demand,<br/>reports, rate requests]
  end
  S --> L --> M --> R --> C
  F --> M
  M -. unsure .-> P --> C
  C --> T & V & B
```

### Tech stack

| Layer | Built with |
|---|---|
| Frontend | React · TypeScript · Tailwind CSS · Vite |
| Backend | Python · FastAPI · Pydantic |
| Ingestion | OpenPyXL · Polars · PyArrow |
| Matching | RapidFuzz · MiniLM sentence embeddings · LightGBM · scikit-learn |
| Pricing and reliability | True Price · Promise model (empirical Bayes) · booking failover |
| Canon Intelligence | Groq GPT-OSS 20B with tool use · offline rule engine · read-only DuckDB SQL |
| Data | SQLite (rate history) · Parquet (processed inventory) · DuckDB (analytics) |
| Deployment | Docker → Render |

Matching uses **no LLM tokens**. The LLM is optional, and the whole demo runs offline.

### Where things are

| Page | What's there |
|---|---|
| **Hotels** | the catalogue, True Price, sheet-added hotels, find any hotel · Import hotel sheet · Check matches |
| **Sightseeing** | tours grouped by Variant DNA · Import sightseeing sheet · Check matches |
| **Intelligence** | Canon Intelligence chat with history, attachments, tables, charts, reports and email drafts |
| By URL | `/negotiate` supplier negotiation · `/suppliers` supplier reliability · `/results` business case and matching quality |

---

## Run it locally

Requirements: Python 3.11+ and Node.js 18+. The first run needs the internet; after that it runs fully offline.

macOS / Linux:
```bash
python3 start.py
```

Windows (PowerShell):
```powershell
py start.py
```

Then open http://localhost:5173.

| Command (Windows: `py` instead of `python3`) | What it does |
|---|---|
| `python3 start.py` | dev: API on :8000, UI on :5173 with hot reload |
| `python3 start.py --demo` | stage mode: builds the UI once and serves everything from http://localhost:8000 |
| `python3 start.py --rebuild` | re-run the data and model pipeline |
| `python3 start.py --test` | run the backend tests |
| `python3 start.py --skip-install` | offline start, no pip/npm |

On start it asks whether to rebuild from scratch and whether to set your imported sheets aside. Answer **N** to both for a start in seconds.

**macOS + LightGBM:** if `lightgbm` fails to import, run `brew install libomp`. `start.py` also tries a venv-only fallback that uses the libomp bundled with scikit-learn.

**LLM (optional):** put `GROQ_API_KEY=...` in a `.env` file at the repo root, or set it in the environment (`GROQ_MODEL` defaults to `openai/gpt-oss-20b`). Without a key everything still works: uncertain pairs go to people, extraction is rules-only, and Canon Intelligence answers with its offline rules (the chat box shows "Offline rules"). The badge at the top right of every page shows which mode is on.

---

## Data, honestly

- **Real:** hotels, rivers, roads and districts from © OpenStreetMap contributors ([ODbL 1.0](https://opendatacommons.org/licenses/odbl/)), snapshot in `data/raw/osm/`. Photos from Wikimedia Commons, credited, with licences in `data/raw/wiki`. Stock photos are labelled "not this exact place", and generated fallbacks "illustrative".
- **Synthetic:** the six suppliers, their feeds, room names, offers, tours, the sample sheets, booking logs and agent searches, all generated with a fixed seed by `python -m canon.pipeline`.
- **[DATA.md](DATA.md)** lists exactly what is real and what is synthetic. **[METRICS.md](METRICS.md)** is rebuilt on every build from the frozen held-out set in `data/blind/`, with its caveats.
- Sheets you import stay on your machine, in `data/imports/`, which is not in git.
- The first build downloads the MiniLM embedding model (87 MB) once. Without the internet the matcher drops that one feature and records it in `data/build/matcher.json`.

More detail: [SYSTEM_GUIDE.md](SYSTEM_GUIDE.md).
