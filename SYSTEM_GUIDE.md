# Canon: the full picture

*Every supplier sheet, one clean catalogue.* A prototype for TBO's Track 2 brief: multi-supplier inventory for hotels and sightseeing, set in Dubai. The persona is Meera, a travel agent in Surat who sells in rupees.

---

## 1. The problem

TBO buys the same hotels and tours from many suppliers. Each supplier:

- **sends its own rate sheets, in its own layout.** Some send one row per rate. Some send a price grid: a block per hotel, seasons across the top, Sun–Wed and Thu–Sat columns, occupancy columns, a room-code column, one tab per rate plan, and the terms hidden in footnotes. Some send grids turned on their side.
- **names the same hotel and the same room its own way.** "Radisson Plaza Room", "Radisson Room" and "RP Room" are the same room; "WF Hotel" is White Fort Hotel. This is the CTO's pain point.
- **quotes different terms:** board, cancellation, payment, and how often the supplier actually honours a booking.

The results:

- **Duplicates:** one hotel appears many times. One Deira search returns 86 listings for 20 real hotels.
- **Unfair comparisons:** the cheapest-looking deal is often not the cheapest once missing breakfast, cancellation risk and failed bookings are counted.
- **Manual work:** someone has to read each sheet and key the rates in by hand.

## 2. What Canon does

1. **Reads any supplier sheet:** one row per rate, price grids and rotated grids, in CSV or Excel, across several tabs. It turns every rate into a clean row: hotel, room, code, rate plan, season, days, occupancy, price and currency. It turns the footnotes into terms an agent can use: discount tiers, mark-up, minimum-stay fee, booking window.
2. **Matches every hotel** to what TBO already sells.
   - **When the sheet gives a location:** a trained model (Twin Finder, LightGBM) compares name, location, phone, address and photos together.
   - **When it doesn't** (real grids never do): Canon matches on the name alone, and is strict about it.
     - It matches on its own only when the name is identical to exactly one hotel in the catalogue.
     - A close name goes to a person.
     - A hotel it can't place becomes a new hotel.
   - **Next year's sheet** attaches to the hotel this year's sheet created, instead of making a duplicate.
3. **Maps every room** to that hotel's rooms: by code, then by name, then by tier + bed + view. So "SUP KING RO" and "Superior Room, 1 King Bed" both become *Superior King*.
4. **Keeps look-alikes apart.** "Flora Al Souq Hotel" and "Flora Hotel Apartments" are 198 m apart with different phones, so they stay two hotels. Merging them would send a guest to the wrong building.
5. **Compares offers on True Price:** the sticker price, plus the cost of missing breakfast, cancellation risk, price-change risk and the risk of a failed booking (from each supplier's record of honouring bookings). If a booking fails, Canon moves it to the identical room from another supplier, never a different room.
6. **Groups tours by what's really on sale.** Nine desert-safari listings are three products, because pickup, meals, duration, access, option and cancellation differ (Variant DNA). Identical listings merge; differences stay visible.
7. **Asks a person when it isn't sure.** Every decision is logged, can be undone, and is used to train the next build.
8. **Builds bundles** (the last section): because Canon knows exactly which parts are the same, it can rebuild a supplier's tour package from other suppliers' parts. It's cheaper for the agent and still leaves TBO a margin, and it's published only when every guardrail passes.

## 3. How it works (under the hood)

```
supplier sheet ─► layout reader ─► name + room matching ─► draft import ─► "Add to catalogue"
 (CSV / XLSX)     flat · grid ·      Twin Finder (with        (nothing changes      │
                  rotated · notes    location) or strict      until a person        ▼
                                     names (without)          clicks Add)        catalogue = past inventory
                                                                                  + applied imports (in order)
                                                                                  + people's decisions (undoable)
```

| Part | Where | What it does |
|---|---|---|
| **Layout reader** | `backend/samesame/ingest/layouts.py` | Detects the layout. Reads seasons, weekday columns, occupancy, codes and extras. Forward-fills merged headers. Treats each tab as a rate plan. Classifies footnotes. Refuses contract workbooks (rack, net and promo side by side) with a clear message. |
| **Import engine** | `backend/samesame/ingest/sheet.py` | Matches hotels (model or strict name rule) and rooms (code → name → tier/bed/view). |
| **Imports store** | `backend/samesame/catalogue/imports.py` | Keeps each import in `data/imports/<id>/`: the original file, the result and a status (draft, applied or removed). Decisions go to an append-only log; undo appends a row. |
| **Catalogue view** | `backend/samesame/catalogue/view.py` | Rebuilds the catalogue from inventory + applied imports + decisions, and caches it until a file changes. |
| **Room model** | `backend/samesame/matching/room_model.py` | LightGBM "same room?" scorer on top of the room parser: name similarity, tier/bed/view agreement, Rate DNA prices, context. Never merges rooms that state a different bed or view. Names it can't place go to a person with its pick (right 13 of 13). |
| **Rate DNA** | `backend/samesame/matching/rate_dna.py` | Reads each rate's text ("Incl. ABF cxl free till 72h") into board, cancellation and window; a window the text doesn't give comes from the supplier contract. True Price uses these terms. |
| **Tour model** | `backend/samesame/variants/dna.py`, `variants/tour_model.py` | Tour DNA v2 (group, guide language, time slots, "private car" = private transfer) plus a LightGBM "same tour?" scorer for listings the rules can't place. Compares only listings of one attraction: about 150 ms per 1,000 listings. |
| **Hotel engine** | `service.py`, `store.py` | Clusters 1,267 supplier listings into 312 hotels, ranks them, computes True Price, books with failover. |
| **API** | `backend/samesame/api/app.py` (FastAPI) | `/api/imports/*`, `/api/catalogue/*`, `/api/hotels/*`, `/api/activities/*`, `/api/remix/*`, … |
| **Frontend** | `frontend/` (React + Vite + Tailwind) | Built once, then served by the backend at http://localhost:8000. |

**The data:**
- **Real (OpenStreetMap):** Dubai hotels, attractions and photos.
- **Synthetic:** the six suppliers (Kestrel, Mynah, Heron, Bulbul, Hornbill, Sunbird), their prices and the sample sheets.
- **Never in the repo:** TBO's real rate sheets were tested only on this machine.
- **Offline:** everything runs without a network connection. The LLM is optional.

## 4. Every page

The top bar has three sections. Press `.` to show the presenter step indicator, and use keys 1–8 to jump between demo beats.

### Home `/`
- **The pitch:** Canon in one sentence.
- **Four live numbers:**
  - hotels in the catalogue;
  - supplier listings consolidated;
  - contracted rates from sheets;
  - matches waiting for a person.
- **Three doors:** Import sheets → One catalogue → People decide the rest.
- **One line about Bundles.**

### Catalogue (the product)

**Import sheets `/import`: the main page.**
- **How a sheet gets in:** upload a supplier's sheet and type the supplier's name (or let Canon guess it from the file name). You can also load one of the built-in samples: Plover is a price grid, Weaver is one row per rate.
- **What each import shows:**
  - **Summary:** the layout, the rates read, the hotels matched, the new hotels, and what needs a person.
  - **Per hotel:** what it matched and why. A hotel waiting for a person shows its top candidates; you pick one or choose "new hotel".
  - **Per room:** what it maps to. Change it with a dropdown.
  - **Terms on the sheet:** the classified footnotes.
- **Buttons:**
  - **Add to catalogue:** applies the import.
  - **Remove:** its hotels and rates come back out.
  - **Restore.**
  - **Re-check:** matches again against the current catalogue.
  - **Original:** downloads the original file.
  - **Clean Excel:** downloads the import as one clean table: one row per rate whatever the supplier's layout, with the supplier's hotel and room names next to the catalogue's, plus Hotels and Terms tabs. Rows still waiting for a person are shaded.
  - **All sheet rates (Excel):** above the import history; every rate from every sheet added to the catalogue, in the same format.
- **Import history:** every sheet ever imported. Importing the same file twice gives the same import, not a duplicate.

**Hotels `/hotels`: the agent's search.** Deira, Baniyas Square, 3 nights, 2 adults, 4★ and up, wants breakfast.
- **Two views:**
  - **As suppliers list them:** 86 listings sorted by sticker price, which is the problem.
  - **One card per hotel:** 20 hotels, ranked by True Price, reliability and fit. Hover *why* on a card for the breakdown.
- **Filter chips:** breakfast, free cancellation, pool. Each shows how many listings really have it, next to how many a keyword search would find.
- **More filters (same row, as dropdowns):** stars, distance from the metro, a True Price limit, reliable supplier (≥ 90% honoured), sheet rates, and a sort (best match, lowest price, closest, most reliable supplier).
- **Map:** a real street map or satellite view (Esri, English labels), with price pins for the top hotels and the look-alike pair called out on the map. With no internet, it falls back to the saved OpenStreetMap extract. The "find any hotel" search sits above it.
- **Looks the same, isn't:** the Flora pair, kept apart, shown on the map.
- **Sheet rates · Plover badge:** shown on hotels an imported sheet matched.
- **Added from supplier sheets:** hotels only a sheet knows about. They're in the catalogue, but not ranked because no supplier offers them for these dates.
- **Find any hotel in the catalogue:** a name search across all ~320 hotels, in every area.

**A hotel's page `/hotels/:id`.**

| Tab | What it shows |
|---|---|
| **Offers** | Every supplier's offer with price, board, cancellation, payment terms and supplier reliability. "Rank by True Price" re-sorts them. **Book both** shows a failed booking failing over to the identical room. |
| **Sheet rates** | The rates imported from sheets, on this hotel's own rooms, by plan, season, days and occupancy, with the sheet's terms. |
| **About the hotel** | The merged content. **Before / After** shows one supplier's thin record against the combined one. Each fact shows which suppliers said it. |
| **Rooms** | Every supplier's room name mapped to one room type. |
| **Trip package** | Demo hotel only: hotel + airport transfer + activity as one product. |

**A sheet-only hotel's page `/catalogue/hotels/:id`.**
- **What it shows:** the clean rate grid (by plan and season), its rooms with codes and extras, its terms, and which sheet each piece came from.

**Tours `/sightseeing`.**
- **Picking:** pick an attraction (Burj Khalifa, Desert Safari, …).
- **The comparison:** "As suppliers list them" against **Grouped by product**. The glowing attributes are what really differs.
- **Filters:** they understand the listings. For example, 9 include hotel pickup, while a keyword search finds 4.

**Things to do `/things-to-do`: every tour in the city, ranked for one client.**
- **The client:** family, couple, friends or solo; the zone they stay in; the agent's market.
- **The ranking:** a LightGBM LambdaRank model (`backend/samesame/discover/`) trained on 16,000 synthetic agent sessions. It learns from bookings of each product (summed across suppliers through Variant DNA), how well it fits the client type, distance, rating, price, duration and supplier reliability. No LLM.
- **Three orderings:** Canon ranking, Cheapest first and Most booked. Each card shows how far the model moved it from cheapest-first.
- **Why:** chips and a hover panel come from LightGBM's own per-feature contributions.
- **Variety:** at most 2 products per attraction in the top 10.
- **Does it work:** on later sessions the model never saw, the booked tour was in Canon's top 10 63% of the time, vs 28% for cheapest first and 56% for most booked (NDCG@10 0.36 vs 0.13 and 0.31). The sessions are synthetic, so this shows the method, not real tastes.

**Uncertain matches `/catalogue/review`.**

| Tab | What waits there |
|---|---|
| **From imported sheets** | Hotels and rooms an import couldn't place on its own. |
| **Between supplier listings** | Pairs of listings the matcher couldn't call. Keyboard: S = same, V = variant, D = different, U = undo. Saved labels train the next build. |

### Insights

**Supplier reliability `/suppliers`.**
- **What it shows:** how often each supplier honours a booking (the Promise model), and how that feeds True Price. For example, Kestrel honours 73% of bookings and Heron 95%.

**Business case `/simulator`.**
- **Scenario sliders:** change the assumptions and the projected bookings and margin recompute.
- **Pessimistic preset:** a ready-made worst case.
- **How accurately duplicates are found:**
  - 100% precision on held-out brands for hotels, rooms and tours;
  - 0 of 42 real look-alike pairs merged;
  - an upper bound, because we wrote both sides.
- **Room and tour mapping models:** precision and recall of the parser/rules alone, the model alone and both together; Rate DNA accuracy; the speed benchmark.
- **Labelled placeholder:** the "+32% bookings" chart is a placeholder, so don't quote it.

### Bundles (what a clean catalogue makes possible)

**Rebuild packages `/remix`.**
- **The rebuild:** each supplier package next to TBO's version built from other suppliers' parts. For example, the helicopter tour: ₹67,341 becomes ₹59,329, the agent saves 11.9% and TBO keeps 13.5%.
- **Detail:** recipe, timeline and the True Price arithmetic.
- **Guardrails:** sliders for the publish rules (minimum promise, margin and saving).
- **Honest coverage:** only 4 of 30 packages pass every rule, and where the package is cheaper, the page says so.

**New products `/remix/gaps`.**
- **What it shows:** combinations agents search for that no supplier sells as one product, assembled from parts.

**Approvals `/bundles/approvals`.**
- **The queue:** the product team approves or undoes each bundle. Each approval snapshots the numbers; if a rebuild changes them, the bundle comes back to the queue.

### Hidden
- **`/label`:** blind labelling for the evaluation set.
- **Old links still work:** `/sheets` → `/import`, `/catalogue` → `/hotels`, `/ops` → the right new page.

---

## 5. Example sheets to try (`example_sheets/`, all SYNTHETIC)

### Two suppliers, same hotels: `Lapwing_Dubai_net_rates_2027_SYNTHETIC.csv` then `Curlew_hotel_contract_2027_SYNTHETIC.xlsx`
- **What they are:** two supplier sheets for the same 6 hotels and the same 4 rooms each, written differently.
  - **Lapwing (CSV)** is messy and shuffled. Every room is written its own way ("Sup. Room, Double (King), City View", "Classic Standard Room with Twin", "Exec. 1 King Bed Room (Pool View)", "Fam. Room"). Boards and cancellation terms are worded several ways ("EP - Room Only", "B&B", "Cancel free till 7D", "Non-ref."). Hotel names are as this supplier writes them ("Hotel Gulf Inn, Deira", "LEVA Hotel & Suites (Opposite Downtown)").
  - **Curlew (Excel)** uses short codes and other headers: "SUP KG CV", "BB", "FC 72H", "IBIS STYLES DXB DEIRA", phone as 00971…, coordinates a few metres off.
- **4 hotels are already in the catalogue** (Ibis Styles Deira, ibis One Central, Leva, Mövenpick Jumeirah Beach); **2 are new** (Gulf Inn, Marina View Hotel Apartments).
- **Try it:**
  1. Import **Lapwing** → 4 matched, 2 new, all 24 rooms placed. Click **Add to catalogue**.
  2. Import **Curlew** → 0 new hotels and 0 new rooms. 5 hotels match automatically, including the 2 that Lapwing just added. Leva goes to a person (p = 0.95, same phone), and one click joins it.
- **The result:** each hotel and room appears once in the catalogue, with both suppliers' rates under it.

The three suppliers are fictional, and so are the two hotels marked (SYNTHETIC). The other hotel names are real catalogue hotels, written the way suppliers write them. Upload each one on **Import sheets**. The results below come from a dry run of the importer.

### 1. `Kingfisher_Deira_net_rates_2027_SYNTHETIC.csv`
**Layout:** one row per rate, in INR, with coordinates and phones. 45 rates, 6 hotels.

| Written as | Result |
|---|---|
| Trans World Htl | matched → Trans World Hotel Dubai (model 0.997) |
| Riga Hotel - Dubai | matched → Riga Hotel Dubai (0.981) |
| Flora Al Souq Hotel | matched → Flora Al Souq Hotel (0.987) |
| Flora Hotel Apartments | matched → Flora Hotel Apts. (0.998). The look-alike pair stays two hotels. |
| Hyatt Place Baniyas Sq. Dubai | **waits for a person** (0.37). Pick *Hyatt Place Dubai Baniyas Square* and its 4 rooms map. |
| Creekside Lantern Hotel (SYNTHETIC) | **new hotel**, with 2 rooms |

**Rooms:** messy room names map cleanly. For example, "SUP KING RO" → Superior King, "DLX TWN POOL VW" → Deluxe Twin, Pool View, "Family Rm 2A+2C" → Family Room (2 + 2), and "Superior Dbl 1 King" → Superior King.

### 2. `Egret_group_contract_2027_SYNTHETIC.xlsx`
**Layout:** a price grid in USD with two tabs: *Bed & Breakfast* and *Room Only*, which become two rate plans. It has 4 seasons, Sun–Wed and Thu–Sat columns, room codes, extra-bed and child columns, and footnotes. 224 rates, 5 hotels.

- **Matched by name:** Tara Hotel, Time Square Hotel, Carlton Tower Htl Dubai → Carlton Tower Hotel Dubai, and Best Western Plus Pearl Creek → Best Western Plus Pearl Creek Hotel.
- **New hotel:** AL MURAQQABAT GARDEN HOTEL (SYNTHETIC).
- **Rooms:** all 12 rooms of the matched hotels map by tier, bed and view. For example, DK1C "Deluxe King City View" → Deluxe King, City View.
- **Terms:**
  - discount 4% for 1–3 nights;
  - discount 10% for 7+ nights;
  - mark up 15%;
  - a $45 minimum-stay fee;
  - the rate basis.

### 3. `Sandpiper_Fal_Hotel_allotment_2027_SYNTHETIC.xlsx`
**Layout:** a rotated grid in AED, with rooms across and date ranges down, and DBL and SGL columns. 30 rates, 1 hotel.

- **Hotel:** FAL HOTEL DUBAI → matched to Fal Hotel Dubai.
- **Rooms:** Deluxe King, Deluxe Twin and Junior Suite King City View all map.
- **Terms:** the notes become terms, including the rate basis and a minimum stay.

**One limitation the examples exposed:** in a price grid, the hotel name "BW Plus Pearl Creek" is not recognised as a hotel. The reader treats "BW" as an abbreviation for "booking window". This sheet writes the name out in full. The system was not changed.

**To try them in the demo:**
1. Import Kingfisher and resolve Hyatt Place.
2. Import Egret, then Sandpiper.
3. Open **Hotels**: the Sheet rates badges appear on Trans World, Riga, the Floras, Tara, Time Square, Carlton Tower, Best Western and Fal. Creekside Lantern and Al Muraqqabat appear under **Added from supplier sheets**.
4. Delete `data/imports/` afterwards to reset.

---

## 6. Numbers worth quoting (all computed by the app)

| What | Number |
|---|---|
| Supplier listings → hotels | 1,267 → 312 (Deira search: 86 → 20) |
| Held-out duplicate-detection precision | 100% for hotels, rooms and tours; 0 of 42 look-alike pairs merged (upper bound) |
| Plover sample | 432 rates, 5 hotels, 5/5 correct against its answer key |
| Weaver sample | 28/28 hotels, 67/67 rooms correct |
| True Price example | Kestrel ₹18,600 sticker → 4th at ₹24,175; Mynah ₹20,100 → best at ₹20,773 |
| Room mapping | 0 wrong merges; the room model's pick for unreadable names ("RBR Room") right 13 of 13 |
| Rate DNA | 7,763 rates in 12 wordings read 100% right (board, refundable, window) |
| Tour mapping | 168 listings → 69 products, 0 wrong merges; ~150 ms per 1,000 listings, 30k pairs scored instead of 51M |
| Things to do ranking | booked tour in the top 10: 63% (Canon) vs 28% (cheapest first) |
| Bundles | 4 of 30 packages pass every rule; helicopter saves 11.9%, TBO keeps 13.5% |

## 7. Honest limits

- **Synthetic data:** suppliers, prices and sample sheets are synthetic. The accuracy figures are an upper bound, because we generated both sides.
- **Unsupported sheets:** contract workbooks (rack, net and promo side by side) are refused rather than guessed.
- **Name-only matching is deliberately strict.** Without a location, anything less than an identical name goes to a person.
- **No currency conversion:** sheet prices stay in the sheet's currency (USD, AED or INR).
- **Sheet-only hotels aren't ranked** in the search until a supplier offers them for the search dates.
- **Supplier names guessed from file names can be odd.** Type the name when you upload.

---

## Team review changes (sheets only, no LLM)

| Change | Where | What it does |
|---|---|---|
| Rooms first on a hotel | `HotelDetailPage.tsx`, `GET /api/hotels/{id}/rooms/{room}/offers` | The hotel opens on its rooms; each shows a "from" price; clicking a room opens its own offers with True Price. "All offers" is the second tab. |
| Renamed listings found | `matching/hotels.py: block` | Also compares listings within 300 m with the same phone or street, and the same 2+ name words within 3 km. Missed true pairs: 17 → 2. |
| Branch check | `matching/hotels.py: conflict` | Same brand at a different named area ("… Dubai Mall" vs "… Al Mina") never merges automatically. |
| Evidence and "not sure" | `review.py`, Review page | Says same / says different / can't tell for each pair; **N** parks a pair as not sure (kept apart, not used for training). |
| Learned aliases | `catalogue/view.py: learned` | A person's decision is reused for the same supplier's next sheet (hotel names, room names, and room codes across that supplier's hotels). Rejections are remembered. Undo forgets. |
| More room details | `matching/rooms.py: details`, sheet columns | Adults, children, smoking from names or columns; tax and rate plan columns; smoking never maps onto non-smoking. |
| Column mapper | `ingest/columns.py`, Import page "Columns" | Exact → a person's earlier answer → closest spelling whose values fit. Guesses are marked; a correction is remembered. |
| Footnotes | `ingest/layouts.py: conditions` | Minimum stay, tax %, city fee, extra bed, children, validity dates read from a sheet's notes. |
| Rate versions | `catalogue/view.py: versioned` | A later sheet supersedes the same rate (old one kept); past end dates are expired. |
| Bundle choices | `remix/engine.py: options, recommend` | Best bundle per goal (cheapest, most reliable, best margin); "keep the package" or "no bundle" when nothing passes; marked quoted, not live-checked. |
| Production plan | `docs/PRODUCTION_DESIGN.md` | Multi-city scaling, database tables, import jobs, metrics, phases. |
