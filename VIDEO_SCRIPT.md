# VIDEO SCRIPT: Canon (3½ minutes, one narrator; a 2-minute cut is at the end)

Every number below is computed by the app, not typed in. If a rebuild moves a number, say what the screen says.

**One line to remember:** *every supplier sheet, one clean catalogue.*

## Before you record
1. **Delete `data/imports/`** so the catalogue starts with no imports.
2. Run `python3 start.py --demo` and open http://localhost:8000 in a window about 1440 px wide at 100% zoom.
3. Record each scene as its own clip.
4. Don't press S, V or D on *Uncertain matches*: those keys save training labels.

| TBO's Track 2 brief | Scene |
|---|---|
| Consolidate duplicate hotels, map room types | 2, 3 |
| Compare on price, availability, cancellation, payment terms, supplier reliability | 4 |
| Match equivalent tours, keep different inclusions | 5 |
| Ranking, price competitiveness, conversion | 3, 4, 6 |

---

## 1. The problem (0:00–0:20)
**Do:** Go to **Catalogue → Hotels** and click **As suppliers list them**. Scroll a little.

**Say:**
> "TBO buys the same hotels from many suppliers. Each one sends rate sheets in its own layout and names the same hotel and room its own way. One search in Deira: 86 listings. Which are the same hotel, and which deal is really cheapest? Canon fixes that: every supplier sheet, one clean catalogue."

## 2. Import a supplier's sheet (0:20–1:15)
**Do:**
1. Go to **Catalogue → Import sheets** and click **Plover's sheet**. Point at the summary.
2. Open **Hyatt Place Dubai Baniyas Square** and point at its rooms.
3. Open **WF Hotel**, click **White Fort Hotel**, then point at **Terms on the sheet**.
4. Click **Add to catalogue**.

**Say:**
> "This is how rates really arrive: a price grid. A block per hotel, seasons across, Sun–Wed and Thu–Sat prices, a code per room, a tab per rate plan, and the terms buried in footnotes. It's synthetic, in the layout real contracts use.
>
> Canon reads all of it: **432 rates, 5 hotels**. Three are hotels we already sell, and their rooms map to ours: SK1S is our Superior King.
>
> 'WF Hotel' is a short code with no location, so Canon won't guess. I confirm White Fort: logged, and reversible. One hotel isn't in our catalogue, so it's added as new.
>
> The footnotes become terms an agent can use: 5% off for one to four nights, mark up 20%, a $60 minimum-stay fee. Add to catalogue, and it's live."

## 3. One catalogue (1:15–1:50)
**Do:**
1. Go to **Catalogue → Hotels** and click **One card per hotel**.
2. Point at a **Sheet rates · Plover** badge, then at **Looks the same, isn't**.
3. Scroll to **Added from supplier sheets**.

**Say:**
> "Same search: 86 listings become **20 real hotels**, matched on name, location, phone, address and photos together. The hotels Plover's sheet matched now carry its contracted rates.
>
> And Canon knows what *not* to merge: these two Flora hotels are 198 metres apart with different phones, so they stay separate. The hotel only the sheet knew about is here too, in the catalogue but not ranked until a supplier offers it for these dates."

## 4. What a booking really costs (1:50–2:40)
**Do:**
1. Open **Hyatt Place Dubai Baniyas Square** and turn on **Rank by True Price**.
2. Click the **Sheet rates** tab, then go back to **Offers** and click **Book both**.

**Say:**
> "One hotel, 11 offers from 6 suppliers. On sticker, Kestrel's **₹18,600** looks best. But it's non-refundable, has no breakfast, and Kestrel honours only 73% of bookings. On **True Price** it drops to **4th, at ₹24,175**. Mynah's ₹20,100 with breakfast and free cancellation is really best, at **₹20,773**.
>
> The rates we just imported sit right here, on this hotel's own rooms.
>
> Book both: Kestrel's booking fails, so it moves to **the identical room from Sunbird at ₹19,230**, never a different room."

## 5. Tours (2:40–3:00)
**Do:** Go to **Catalogue → Tours**, pick **Desert Safari**, then switch from **As suppliers list them** to **Grouped by product**.

**Say:**
> "Tours too. Nine desert-safari listings are **three** products. Canon reads pickup, meals, duration, access and cancellation. Identical listings merge, and the differences that matter stay visible."

## 6. People decide the rest, and what it unlocks (3:00–3:30)
**Do:**
1. Open **Catalogue → Uncertain matches** for a second.
2. Go to **Bundles → Rebuild packages**.
3. Return to the home page.

**Say:**
> "Anything Canon isn't sure about waits for a person, and every decision can be undone. On brands the model never trained on, duplicate detection is **100% precise**, and none of 42 real look-alike pairs were merged.
>
> And a clean catalogue unlocks more. Canon can rebuild a supplier's package from identical parts, and the agent saves **nearly 12%** on this helicopter tour.
>
> Canon: every supplier sheet, one clean catalogue."

---

## 2-minute cut
Keep scenes **1, 2, 3 and 4**, then close with the last line of scene 6. In scene 2, drop the terms sentence. In scene 4, skip **Book both**.

## Things not to say
- **Placeholder chart:** don't quote the "+32% bookings" chart on Business case.
- **TBO's real sheets:** don't show or name them. If asked, say the reader was tested locally on real sample sheets, which are not in the product.
- **"Real data":** don't call the data real. The hotels, attractions and photos are real; the suppliers, prices and sample sheets are synthetic.
- **The 100% figure:** it's an upper bound, because we built both sides. Say so if asked.
