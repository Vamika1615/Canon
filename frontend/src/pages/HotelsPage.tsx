import { LayoutGroup, motion } from "framer-motion";
import { AlertTriangle, Check, ChevronDown, ChevronRight, FileSpreadsheet, Search, ShieldCheck, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import type { CatalogueList, HotelCard, HotelSearch, SheetOnlyHotel } from "@/contracts";
import { getJSON, inr, useApi } from "@/lib/api";
import { usePresenterAction } from "@/lib/presenter";
import { OfflineMap, type MapLine, type Pin } from "@/components/OfflineMap";
import { Empty, ErrorState, Loading } from "@/components/States";
import { Illustrative, SUPPLIER_COLOR, Segmented, Stars, SupplierBadge, Tip, cn, metres } from "@/components/ui";
import { PageBand } from "@/components/PageHeader";
import { useCity } from "@/lib/useCity";
import { ImportButton } from "@/components/ImportButton";
import { CheckMatchesButton } from "@/components/ReviewDrawer";
import { WhyChips } from "@/components/WhyChips";

type View = "today" | "canon";
const SPRING = { type: "tween", ease: [0.22, 1, 0.36, 1], duration: 0.55 } as const;

export default function HotelsPage() {
  const { city, name } = useCity();
  const res = useApi<HotelSearch>(`/api/hotels/search?city=${city}`);
  if (res.status === "loading") return <Loading what={`Searching 6 suppliers in ${name}`} />;
  if (res.status === "error") return <ErrorState error={res.error} onRetry={res.reload} />;
  if (!res.data.today.length) return <Empty title="No hotels for this search">Try widening the area or the star filter.</Empty>;
  return <Listing data={res.data} />;
}

function SearchSummary({ data }: { data: HotelSearch }) {
  const p = data.params;
  const d = new Date(p.checkin).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  return <>{p.area} · {d} · {p.nights} nights · {p.adults} adults{p.children ? ` + ${p.children}` : ""}{p.star_min ? ` · ${p.star_min}★ and up` : ""}{p.needs.length ? ` · client wants ${p.needs.join(", ")}` : ""}</>;
}

function LookalikeAlert({ looks }: { looks: HotelCard[] }) {
  const [a] = looks;
  if (!a?.lookalike) return null;
  return (
    <button onClick={() => document.getElementById(`card-${a.cluster_id}`)?.scrollIntoView({ behavior: "smooth", block: "center" })}
      className="absolute inset-x-3 bottom-3 z-[1000] rounded-xl border border-danger-500/30 bg-paper/95 px-3.5 py-2.5 text-left shadow-lift backdrop-blur transition-colors hover:bg-danger-50">
      <div className="flex items-center gap-1.5 text-[13px] font-semibold text-danger-700"><AlertTriangle className="h-4 w-4" />Looks the same, isn't</div>
      <div className="mt-0.5 text-sm font-semibold text-ink">{a.name} <span className="font-normal text-ink-mute">vs</span> {a.lookalike.other_name}</div>
      <div className="flex items-center justify-between text-xs text-ink-soft">
        <span>{Math.round(a.lookalike.distance_m)} m apart · different phone & street</span><ChevronRight className="h-4 w-4" />
      </div>
    </button>
  );
}

function Listing({ data }: { data: HotelSearch }) {
  const [params, setParams] = useSearchParams();
  const nav = useNavigate();
  const view: View = params.get("view") === "today" ? "today" : "canon";
  const focusLookalike = params.get("focus") === "lookalike";
  const [active, setActive] = useState<string[]>([]);
  const [hover, setHover] = useState<string | null>(null);
  const [f, setF] = useState<Filters>(NO_FILTERS);

  const setView = useCallback((v: View) => {
    const next = new URLSearchParams(params);
    next.set("view", v);
    if (v === "today") next.delete("focus");
    setParams(next, { replace: true });
  }, [params, setParams]);
  usePresenterAction(useCallback(() => setView(view === "today" ? "canon" : "today"), [view, setView]));

  const anchor: [number, number] = [data.params.area_lat, data.params.area_lng];
  const all = view === "today" ? data.today : data.canon;
  const priceOf = (c: HotelCard) => (view === "canon" ? c.true_price_from ?? c.from_price : c.from_price);
  const bounds = useMemo(() => { const ps = all.map(priceOf); return [Math.floor(Math.min(...ps) / 1000) * 1000, Math.ceil(Math.max(...ps) / 1000) * 1000] as const; },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [all, view]);
  const pass = (c: HotelCard) => active.every((k) => c.dna_tags.includes(k))
    && (f.stars == null || (c.star ?? 0) >= f.stars)
    && (f.within == null || metres(anchor, [c.lat, c.lng]) <= f.within)
    && (f.maxPrice == null || priceOf(c) <= f.maxPrice)
    && (!f.reliable || view === "today" || honour(c) >= 0.9)
    && (!f.sheets || view === "today" || !!c.sheet_rates);
  // memoised so hovering a card doesn't rebuild the pins and re-fit the map the user may have panned
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const cards = useMemo(() => sortCards(all.filter(pass), f.sort, view, anchor, priceOf), [all, view, active, f]);
  const looks = useMemo(() => (view === "canon" ? cards.filter((c) => c.lookalike) : []), [cards, view]);   // only while both are on screen

  useEffect(() => {
    if (view === "canon" && focusLookalike && looks[0]) {
      const t = setTimeout(() => document.getElementById(`card-${looks[0].cluster_id}`)?.scrollIntoView({ behavior: "smooth", block: "center" }), 650);
      return () => clearTimeout(t);
    }
  }, [view, focusLookalike, looks]);

  const pins = useMemo<Pin[]>(() => {
    const a: Pin = { id: "anchor", lat: data.params.area_lat, lng: data.params.area_lng, label: data.params.area.split(" ·")[0], tone: "anchor", permanent: true };
    const base = cards.map((c, i) => ({
      id: c.cluster_id, lat: c.lat, lng: c.lng, label: view === "today" ? `${c.name} · ${c.supplier}` : `#${c.rank} ${c.name}`,
      tone: view === "canon" && c.lookalike ? "danger" as const : "accent" as const,
      permanent: view === "canon" && !!c.lookalike,
      // price pins for the top of the list (and look-alikes); the rest stay dots so the map doesn't pile up
      badge: view === "canon" && (i < 8 || !!c.lookalike) ? inr(priceOf(c)) : undefined,
    }));
    return [a, ...base];
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, view, cards]);
  const lines = useMemo<MapLine[]>(() => {
    if (view !== "canon" || looks.length < 2) return [];
    const [a, b] = looks;
    return [{ from: [a.lat, a.lng], to: [b.lat, b.lng], label: `${Math.round(a.lookalike!.distance_m)} m` }];
  }, [view, looks]);

  const c = data.counters;
  const toggle = (k: string) => setActive((a) => a.includes(k) ? a.filter((x) => x !== k) : [...a, k]);
  return (
    <>
    <PageBand title={`Hotels in ${data.params.city}`} subtitle={<SearchSummary data={data} />}
      right={<div className="flex items-center gap-2"><CheckMatchesButton kind="hotels" /><ImportButton onDark to="/import/hotels" label="Import hotel sheet" /></div>} />
    <div className="mx-auto max-w-[1400px] px-8 pb-10">
      <FilterBar data={data} active={active} toggle={toggle} f={f} setF={setF} view={view} bounds={bounds} shown={cards.length} total={all.length}
        onClear={() => { setF(NO_FILTERS); setActive([]); }}
        viewSwitch={<Segmented size="md" value={view} onChange={setView}
          options={[{ value: "canon", label: "One per hotel" }, { value: "today", label: "Raw listings" }]} />} />
      {view === "today" && active.length > 0 && <div className="mt-2 text-sm text-sun-700">Suppliers write "BB NRF" or "Incl. ABF", never "breakfast", so a keyword filter misses most of them.</div>}

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_400px]">
        <div className="min-w-0">
          <div className="mb-3 text-sm text-ink-mute">{view === "today" ? (f.sort === "best" ? "Sorted by listed price." : `Sorted by ${SORT_LABEL[f.sort].toLowerCase()}.`) : <>{c.unique_hotels} hotels from {c.raw_listings} supplier listings</>}</div>
          <LayoutGroup>
            {cards.length === 0 && <Empty title="Nothing matches these filters">Remove a filter to see more hotels.</Empty>}
            <div className={cn("grid gap-4", view === "today" ? "grid-cols-1 2xl:grid-cols-2" : "grid-cols-1 gap-y-5")}>
              {view === "today"
                ? cards.map((card) => (
                  <motion.div key={card.card_id} layoutId={card.card_id} transition={SPRING}
                    onMouseEnter={() => setHover(card.cluster_id)} onMouseLeave={() => setHover(null)}
                    onClick={() => nav(`/hotels/${card.cluster_id}`)} className="cursor-pointer">
                    <TodayCard card={card} />
                  </motion.div>))
                : cards.map((card) => (
                  <Stack key={card.cluster_id} card={card} pulse={focusLookalike && !!card.lookalike} metresAway={metres(anchor, [card.lat, card.lng])}
                    onHover={setHover} onOpen={() => nav(`/hotels/${card.cluster_id}`)} />))}
            </div>
          </LayoutGroup>
          {view === "canon" && !!data.from_sheets?.length && <FromSheets hotels={data.from_sheets} />}
        </div>
        <aside className="hidden lg:block">
          <div className="sticky top-[148px] space-y-3">
            <FindHotel />
            <div className="relative overflow-hidden rounded-2xl border border-paper-line bg-paper shadow-card">
              <OfflineMap pins={pins} lines={lines} highlight={hover} fitPins className="h-[calc(100vh-380px)] min-h-[440px]" />
              {looks.length >= 2 && <LookalikeAlert looks={looks} />}
            </div>
          </div>
        </aside>
      </div>
    </div>
    </>
  );
}

function TodayCard({ card }: { card: HotelCard }) {
  return (
    <div className="flex h-[118px] overflow-hidden rounded-2xl border border-paper-line bg-paper shadow-card transition-shadow hover:shadow-lift">
      <Illustrative img={card.image} className="h-full w-[124px] shrink-0" label={false} />
      <div className="flex min-w-0 flex-1 flex-col justify-between p-3.5">
        <div className="min-w-0">
          <div className="truncate font-semibold leading-tight">{card.name}</div>
          <div className="mt-1 flex items-center gap-2 text-sm text-ink-mute"><Stars n={card.star} />{card.district}</div>
        </div>
        <div className="flex items-end justify-between">
          {card.supplier && <SupplierBadge name={card.supplier} small />}
          <div className="font-display text-xl font-semibold tabular-nums text-accent-700">{inr(card.from_price)}</div>
        </div>
      </div>
    </div>
  );
}

function Stack({ card, pulse, metresAway, onHover, onOpen }: { card: HotelCard; pulse: boolean; metresAway: number; onHover: (id: string | null) => void; onOpen: () => void }) {
  const [lead, ...rest] = card.member_ids;
  const look = card.lookalike;
  return (
    <div id={`card-${card.cluster_id}`} className="relative" onMouseEnter={() => onHover(card.cluster_id)} onMouseLeave={() => onHover(null)}>
      {rest.slice(0, 4).map((id, i) => (
        <motion.div key={id} layoutId={id} transition={SPRING} className="absolute inset-0 rounded-2xl opacity-0" style={{ zIndex: 1 + i }} />
      ))}
      {rest.slice(4).map((id) => (
        <motion.div key={id} layoutId={id} transition={SPRING} className="absolute inset-0 rounded-3xl bg-paper opacity-0" />
      ))}
      <motion.div layoutId={lead} transition={SPRING} onClick={onOpen}
        className={cn("relative z-10 flex cursor-pointer overflow-visible rounded-2xl border bg-paper shadow-card transition-shadow hover:shadow-lift",
          look ? "border-danger-500/60" : "border-paper-line", pulse && "pulse-danger")}>
        <div className="relative w-[150px] shrink-0">
          <Illustrative img={card.image} className="h-full min-h-[128px] w-full rounded-l-2xl" label={false} />
          <span className="absolute left-2 top-2 rounded-full bg-paper/95 px-2 py-0.5 text-xs font-semibold text-ink">{card.rank}</span>
        </div>
        <div className="min-w-0 flex-1 p-4">
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <div className="text-[17px] font-semibold leading-tight text-ink">{card.name}</div>
              <div className="mt-1.5 flex flex-wrap items-center gap-x-2 text-sm text-ink-mute">
                <Stars n={card.star} /><span>·</span><span>{Math.round(metresAway).toLocaleString("en-IN")} m</span><span>·</span><span>{card.district}</span>
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-2 text-[13px] text-ink-mute">
                <Tip content={<>{card.suppliers.join(" · ")}<br />One hotel, one card. Offers compared inside.</>}><span className="inline-flex cursor-help items-center gap-1.5"><span className="flex -space-x-1">{card.suppliers.slice(0, 6).map((n) => <span key={n} className="h-3.5 w-3.5 rounded-full ring-2 ring-paper" style={{ background: SUPPLIER_COLOR[n] ?? "#76829a" }} />)}</span>{card.suppliers.length} supplier{card.suppliers.length === 1 ? "" : "s"}</span></Tip>
                {!!card.sheet_rates && (
                  <Tip content={<>{card.sheet_rates} contracted rates from {card.sheet_suppliers?.join(", ")}'s rate sheet, mapped onto this hotel's rooms.</>}>
                    <span className="inline-flex items-center gap-1 rounded-full bg-accent-50 px-2 py-0.5 text-xs font-semibold text-accent-700">
                      <FileSpreadsheet className="h-3 w-3" />Sheet rates
                    </span>
                  </Tip>
                )}
                {look && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-danger-500 px-2 py-0.5 text-xs font-bold text-white">
                    <AlertTriangle className="h-3.5 w-3.5" />Looks the same, isn't
                  </span>
                )}
              </div>
            </div>
            <div className="shrink-0 text-right">
              <div className="text-xs text-ink-mute">from</div>
              <div className="text-[18px] font-semibold tabular-nums leading-tight">{inr(card.from_price)}</div>
              {card.true_price_from != null && (
                <Tip content="True Price: the listed price plus what its risks are expected to cost (cancellation, price changes, failed bookings)">
                  <div className="mt-1 cursor-help text-xs text-ink-mute">True Price <b className="font-semibold text-sun-600">{inr(card.true_price_from)}</b></div>
                </Tip>
              )}
            </div>
          </div>
          {look && (
            <div className="mt-3 rounded-2xl bg-danger-50 px-3.5 py-2.5 text-sm text-danger-700">
              Kept apart from <b>{look.other_name}</b>: {look.reasons.map((r) => r.text).join(" · ")}
            </div>
          )}
          <WhyChips why={card.why.filter((w) => !/^true price/i.test(w.label)).slice(0, 2)} score={card.score} className="mt-2.5" />
        </div>
      </motion.div>
    </div>
  );
}

/** Hotels only a supplier sheet knows about: in the catalogue, but no supplier offers for these dates, so not ranked. */
function FromSheets({ hotels }: { hotels: SheetOnlyHotel[] }) {
  return (
    <div className="mt-8">
      <div className="flex items-center gap-2 text-sm font-semibold text-ink"><FileSpreadsheet className="h-4 w-4 text-accent-700" />Added from supplier sheets · {hotels.length}</div>
      <div className="mb-3 text-sm text-ink-mute">In the catalogue from an imported rate sheet. No supplier offers them for these dates yet, so they aren't ranked.</div>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        {hotels.map((h) => (
          <Link key={h.id} to={`/catalogue/hotels/${h.id}`} className="flex items-center justify-between gap-4 rounded-2xl border border-paper-line bg-paper p-4 shadow-card transition-shadow hover:shadow-lift">
            <div className="min-w-0">
              <div className="truncate font-semibold text-ink">{h.name}</div>
              <div className="mt-0.5 flex items-center gap-2 text-sm text-ink-mute">{h.star ? <Stars n={h.star} /> : null}<span className="truncate">{h.suppliers.join(", ")} · {h.rooms} rooms · {h.rates} rates</span></div>
            </div>
            {h.from_rate != null && (
              <div className="shrink-0 text-right">
                <div className="text-[11px] font-semibold uppercase tracking-wide text-ink-mute">Contracted from</div>
                <div className="font-semibold tabular-nums">{h.currency ?? ""} {h.from_rate.toLocaleString("en-IN")}</div>
              </div>
            )}
          </Link>
        ))}
      </div>
    </div>
  );
}

/** Name search over the whole catalogue (every area, plus hotels added from sheets). */
function FindHotel() {
  const { city } = useCity();
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<CatalogueList | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const k = q.trim();
    if (k.length < 2) { setHits(null); return; }
    let alive = true;
    const t = setTimeout(() => getJSON<CatalogueList>(`/api/catalogue/hotels?city=${city}&q=${encodeURIComponent(k)}`).then((r) => alive && setHits(r)).catch(() => alive && setHits(null)), 200);
    return () => { alive = false; clearTimeout(t); };
  }, [q, city]);
  return (
    <div className="relative w-full" onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)}
      onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-mute" />
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find any hotel in the catalogue"
        className="w-full rounded-full border border-paper-line bg-paper py-2 pl-9 pr-3 text-sm outline-none focus:border-accent-500" />
      {open && hits && (
        <div className="absolute right-0 z-30 mt-2 max-h-[360px] w-full overflow-auto rounded-2xl border border-paper-line bg-paper p-1 shadow-lift">
          {hits.items.length === 0 && <div className="px-3 py-2 text-sm text-ink-mute">No hotel called that in {hits.total} hotels.</div>}
          {hits.items.slice(0, 12).map((h) => (
            <Link key={h.id} to={h.kind === "imported" ? `/catalogue/hotels/${h.id}` : `/hotels/${h.id}`}
              className="flex items-center justify-between gap-3 rounded-xl px-3 py-2 text-sm hover:bg-sand-100">
              <span className="truncate text-ink">{h.name}</span>
              <span className="shrink-0 text-xs text-ink-mute">{h.kind === "imported" ? "from a sheet" : `${h.listings} listing${h.listings === 1 ? "" : "s"}`}{h.sheets.length ? " · sheet rates" : ""}</span>
            </Link>
          ))}
          {hits.shown > 12 && <div className="px-3 py-1.5 text-xs text-ink-mute">{hits.shown - 12} more: keep typing</div>}
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ more filters
type Sort = "best" | "price" | "distance" | "reliability";
interface Filters { stars: number | null; within: number | null; maxPrice: number | null; reliable: boolean; sheets: boolean; sort: Sort }
const NO_FILTERS: Filters = { stars: null, within: null, maxPrice: null, reliable: false, sheets: false, sort: "best" };
const SORT_LABEL: Record<Sort, string> = { best: "Best match", price: "Lowest price", distance: "Closest", reliability: "Most reliable supplier" };

/** The supplier-promise term of the ranking score is the best offer's honour rate. */
function honour(c: HotelCard) {
  return c.score.find((t) => t.feature === "promise")?.value ?? 0;
}

function sortCards(cards: HotelCard[], sort: Sort, view: View, anchor: [number, number], priceOf: (c: HotelCard) => number) {
  if (sort === "best") return cards;
  const key = (c: HotelCard) => sort === "price" ? priceOf(c) : sort === "distance" ? metres(anchor, [c.lat, c.lng]) : view === "today" ? priceOf(c) : -honour(c);
  return [...cards].sort((a, b) => key(a) - key(b));
}

/** A pill that opens a small panel (stars, distance, price), closing on an outside click. */
function Menu({ label, on, children, align = "left" }: { label: ReactNode; on: boolean; children: (close: () => void) => ReactNode; align?: "left" | "right" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const h = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, [open]);
  return (
    <div ref={ref} className="relative">
      <button onClick={() => setOpen((o) => !o)} className={cn(PILL, on ? PILL_ON : PILL_OFF)}>
        {label}<ChevronDown className={cn("h-3.5 w-3.5 transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <div className={cn("absolute top-full z-40 mt-2 min-w-[200px] rounded-2xl border border-paper-line bg-paper p-2 shadow-lift", align === "right" ? "right-0" : "left-0")}>
          {children(() => setOpen(false))}
        </div>
      )}
    </div>
  );
}

function Option({ on, onClick, children }: { on: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button onClick={onClick} className={cn("flex w-full items-center justify-between rounded-xl px-3 py-2 text-left text-sm", on ? "bg-accent-50 font-semibold text-accent-700" : "text-ink-soft hover:bg-sand-100")}>
      {children}{on && <Check className="h-4 w-4" />}
    </button>
  );
}

const PILL = "flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm transition-colors disabled:cursor-not-allowed disabled:opacity-40";
const PILL_ON = "border-accent-700 bg-accent-700 text-white";
const PILL_OFF = "border-paper-line bg-paper text-ink-soft hover:border-accent-500";

function FilterBar({ data, active, toggle, f, setF, view, bounds, shown, total, onClear, viewSwitch }:
  { data: HotelSearch; active: string[]; toggle: (k: string) => void; f: Filters; setF: (f: Filters) => void; view: View;
    bounds: readonly [number, number]; shown: number; total: number; onClear: () => void; viewSwitch?: ReactNode }) {
  const set = <K extends keyof Filters>(k: K, v: Filters[K]) => setF({ ...f, [k]: v });
  const [lo, hi] = bounds;
  const grouped = view === "canon";
  const filtered = active.length > 0 || f.stars != null || f.within != null || f.maxPrice != null || f.reliable || f.sheets;
  const priceWord = grouped ? "True Price" : "Price";
  return (
    <div className="relative z-10 -mt-8">
      <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-paper-line bg-paper px-3 py-2.5 shadow-lift">
        {data.filters.map((x) => {
          const on = active.includes(x.key);
          return (
            <Tip key={x.key} side="bottom" content={<>Read from the listings: <b>{x.count}</b> have {x.label.toLowerCase()}.<br />A keyword search of supplier text finds only <b>{x.today_count}</b>.</>}>
              <button onClick={() => toggle(x.key)} className={cn(PILL, on ? PILL_ON : PILL_OFF)}>
                {on && <Check className="h-3.5 w-3.5" />}{x.label}<span className={cn("tabular-nums", on ? "text-white/75" : "text-ink-mute")}>{grouped ? x.count : x.today_count}</span>
              </button>
            </Tip>
          );
        })}
        <span className="mx-1 h-6 w-px bg-paper-line" />
        <Menu on={f.stars != null} label={f.stars == null ? "Stars" : f.stars === 5 ? "5★" : "4★ and up"}>
          {(close) => ([[null, "Any"], [4, "4★ and up"], [5, "5★ only"]] as [number | null, string][]).map(([v, l]) =>
            <Option key={l} on={f.stars === v} onClick={() => { set("stars", v); close(); }}>{l}</Option>)}
        </Menu>
        <Menu on={f.within != null} label={f.within == null ? "Distance" : `Within ${f.within} m`}>
          {(close) => ([[null, "Any distance"], [250, "Within 250 m"], [400, "Within 400 m"]] as [number | null, string][]).map(([v, l]) =>
            <Option key={l} on={f.within === v} onClick={() => { set("within", v); close(); }}>{l}</Option>)}
        </Menu>
        <Menu on={f.maxPrice != null} label={f.maxPrice == null ? priceWord : `Up to ${inr(f.maxPrice)}`}>
          {() => (
            <div className="w-[260px] px-2 py-1.5">
              <div className="flex items-baseline justify-between text-sm"><span className="text-ink-soft">{priceWord} up to</span><b className="tabular-nums text-ink">{inr(f.maxPrice ?? hi)}</b></div>
              <input type="range" min={lo} max={hi} step={500} value={f.maxPrice ?? hi} className="mt-3 w-full accent-[#1f4677]"
                onChange={(e) => set("maxPrice", Number(e.target.value) >= hi ? null : Number(e.target.value))} />
              <div className="flex justify-between text-xs text-ink-mute"><span>{inr(lo)}</span><span>{inr(hi)}</span></div>
            </div>
          )}
        </Menu>
        {grouped && (<>
          <Tip side="bottom" content="Best offer from a supplier that honours at least 90% of bookings">
            <button onClick={() => set("reliable", !f.reliable)} className={cn(PILL, f.reliable ? PILL_ON : PILL_OFF)}><ShieldCheck className="h-3.5 w-3.5" />Reliable supplier</button>
          </Tip>
          <Tip side="bottom" content="Contracted rates from an imported supplier sheet">
            <button onClick={() => set("sheets", !f.sheets)} className={cn(PILL, f.sheets ? PILL_ON : PILL_OFF)}><FileSpreadsheet className="h-3.5 w-3.5" />Sheet rates</button>
          </Tip>
        </>)}
        <div className="ml-auto flex items-center gap-2">
          {viewSwitch}
          <Menu on={false} align="right" label={<><span className="text-ink-mute">Sort:</span> <span className="text-ink">{SORT_LABEL[f.sort]}</span></>}>
            {(close) => (Object.keys(SORT_LABEL) as Sort[]).filter((k) => grouped || k !== "reliability").map((k) =>
              <Option key={k} on={f.sort === k} onClick={() => { set("sort", k); close(); }}>{SORT_LABEL[k]}</Option>)}
          </Menu>
        </div>
      </div>
      {filtered && (
        <div className="mt-2 flex items-center gap-3 text-sm text-ink-mute">
          Showing <b className="text-ink">{shown}</b> of {total} {grouped ? "hotels" : "listings"}
          <button onClick={onClear} className="inline-flex items-center gap-1 font-semibold text-accent-700 hover:underline"><X className="h-3.5 w-3.5" />Clear all</button>
        </div>
      )}
    </div>
  );
}
