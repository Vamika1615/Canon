import { AnimatePresence, LayoutGroup, motion } from "framer-motion";
import { ArrowDown, ArrowUp, Check, Info, Star, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { PageBand } from "@/components/PageHeader";
import { useCity } from "@/lib/useCity";
import { ImportButton } from "@/components/ImportButton";
import { CheckMatchesButton } from "@/components/ReviewDrawer";
import type { DiscoverItem, DiscoverProduct, DiscoverResult, DiscoverSort, Party, WhyChip } from "@/contracts";
import { inr, useApi } from "@/lib/api";
import { usePresenterAction } from "@/lib/presenter";
import { ErrorState, Loading } from "@/components/States";
import { Illustrative, Segmented, Tip, cn } from "@/components/ui";

const PARTY_LABEL: Record<Party, string> = { family: "Family", couple: "Couple", friends: "Friends", solo: "Solo" };
const MARKET_LABEL: Record<string, string> = { IN: "India", TH: "Thailand", MY: "Malaysia", SG: "Singapore", AE: "UAE", GB: "UK", AU: "Australia", CN: "China" };
const KIND: Record<WhyChip["kind"], string> = {
  price: "bg-sun-50 text-sun-700 border-sun-100", promise: "bg-ok-50 text-ok-700 border-ok-50", relevance: "bg-sky-100 text-accent-700 border-sky-200",
  popularity: "bg-sand-100 text-ink-soft border-sand-200", content: "bg-paper-warm text-ink-soft border-paper-line", warning: "bg-danger-50 text-danger-700 border-danger-50",
};
const SPRING = { type: "tween", ease: [0.22, 1, 0.36, 1], duration: 0.5 } as const;
const SHOW = 12;

export default function ThingsToDoPage() {
  const [params, setParams] = useSearchParams();
  const { city, info, name } = useCity();
  const party = (params.get("party") as Party) ?? "family";
  // a zone from the other city (left in the URL after switching) gives way to this city's demo zone
  const asked = params.get("zone");
  const zone = info ? (asked && info.zones.some((z) => z.id === asked) ? asked : info.demo_zone) : null;
  const market = params.get("market") ?? "IN";
  const sort = (params.get("sort") as DiscoverSort) ?? "canon";
  const set = useCallback((k: string, v: string) => { const n = new URLSearchParams(params); n.set(k, v); setParams(n, { replace: true }); }, [params, setParams]);
  const res = useApi<DiscoverResult>(zone ? `/api/discover?city=${city}&party=${party}&zone=${zone}&market=${market}&sort=${sort}` : null);
  usePresenterAction(useCallback(() => set("sort", sort === "canon" ? "cheapest_first" : "canon"), [sort, set]));
  const zones = info?.zones ?? [];
  const markets = res.status === "ready" ? res.data.markets : [market];

  return (
    <>
    <PageBand width="max-w-[1100px]" title={`Sightseeing in ${name}`} subtitle="Ranked for your client by what agents actually book, not by price."
      right={<div className="flex items-center gap-2"><CheckMatchesButton kind="tours" /><ImportButton onDark to="/import/tours" label="Import sightseeing sheet" /></div>} />
    <div className="mx-auto max-w-[1100px] px-8 pb-10">
      <div className="relative z-10 -mt-8 flex flex-wrap items-center justify-between gap-x-6 gap-y-3 rounded-2xl border border-paper-line bg-paper px-4 py-3 text-sm shadow-lift">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
          <div className="flex items-center gap-1">
            {(Object.keys(PARTY_LABEL) as Party[]).map((p) => (
              <button key={p} onClick={() => set("party", p)}
                className={cn("rounded-full px-3 py-1 font-medium transition-colors", party === p ? "bg-ink text-white" : "text-ink-soft hover:bg-paper-warm")}>{PARTY_LABEL[p]}</button>
            ))}
          </div>
          <label className="flex items-center gap-2 text-ink-mute">Staying in
            <select value={zone ?? ""} onChange={(e) => set("zone", e.target.value)} className="rounded-lg border border-paper-line bg-paper px-2 py-1 text-ink">
              {zones.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2 text-ink-mute">Agent in
            <select value={market} onChange={(e) => set("market", e.target.value)} className="rounded-lg border border-paper-line bg-paper px-2 py-1 text-ink">
              {markets.map((m) => <option key={m} value={m}>{MARKET_LABEL[m] ?? m}</option>)}
            </select>
          </label>
        </div>
        <Segmented size="md" value={sort} onChange={(v) => set("sort", v)}
          options={[{ value: "canon", label: "Best for client" }, { value: "cheapest_first", label: "Cheapest" }, { value: "most_booked", label: "Most booked" }]} />
      </div>
      {res.status === "loading" && <Loading what="Ranking every product for this client" />}
      {res.status === "error" && <ErrorState error={res.error} onRetry={res.reload} />}
      {res.status === "ready" && (
        <div className="mt-5"><Ranked data={res.data} /></div>
      )}
    </div>
    </>
  );
}

function Ranked({ data }: { data: DiscoverResult }) {
  const [all, setAll] = useState(false);
  const [params, setParams] = useSearchParams();
  const open = params.get("product");
  const setOpen = useCallback((id: string | null) => {
    const n = new URLSearchParams(params); if (id) n.set("product", id); else n.delete("product"); setParams(n, { replace: true });
  }, [params, setParams]);
  const close = useCallback(() => setOpen(null), [setOpen]);
  // arriving from the Find box (?find=<attraction>): open that sight's best product for this client
  const find = params.get("find");
  useEffect(() => {
    if (!find) return;
    const hit = data.items.find((x) => x.attraction_id === find);
    const n = new URLSearchParams(params); n.delete("find"); if (hit) n.set("product", hit.product_id);
    setParams(n, { replace: true });
  }, [find, data.items]); // eslint-disable-line react-hooks/exhaustive-deps
  const items = all ? data.items : data.items.slice(0, SHOW);
  return (
    <div>
      <div className="mb-3 text-sm text-ink-mute">{data.items.length} tours, each merged across suppliers</div>
      <LayoutGroup>
        <div className="space-y-3">
          <AnimatePresence initial={false}>
            {items.map((it) => <Card key={it.product_id} it={it} sort={data.sort} onOpen={setOpen} />)}
          </AnimatePresence>
        </div>
      </LayoutGroup>
      {data.items.length > SHOW && (
        <button onClick={() => setAll(!all)} className="mt-4 rounded-full border border-paper-line px-4 py-1.5 text-sm font-medium text-ink-soft hover:border-accent-500">
          {all ? "Show the top 12" : `Show all ${data.items.length}`}
        </button>
      )}
      {open && <ProductPanel id={open} onClose={close} onOpen={setOpen} />}
      <p className="mt-6 text-sm text-ink-mute">Prices per person from the cheapest supplier. Bookings and supplier data are synthetic; images are illustrative.</p>
    </div>
  );
}

function Card({ it, sort, onOpen }: { it: DiscoverItem; sort: DiscoverSort; onOpen: (id: string) => void }) {
  return (
    <motion.div layout layoutId={it.product_id} transition={SPRING} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
      role="button" tabIndex={0} onClick={() => onOpen(it.product_id)} onKeyDown={(e) => e.key === "Enter" && onOpen(it.product_id)}
      className="flex cursor-pointer overflow-hidden rounded-2xl border border-paper-line bg-paper transition-shadow hover:shadow-lift">
      <div className="relative hidden w-[132px] shrink-0 sm:block">
        <Illustrative img={it.image} className="h-full min-h-[112px] w-full" label={false} />
        <span className="absolute left-2 top-2 rounded-full bg-paper/95 px-2 py-0.5 text-xs font-semibold text-ink">{it.rank}</span>
      </div>
      <div className="flex min-w-0 flex-1 items-start justify-between gap-4 p-4">
        <div className="min-w-0">
          <div className="truncate text-[17px] font-semibold text-ink">{it.attraction}</div>
          <div className="truncate text-sm text-ink-soft">{it.name}</div>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-2 text-[13px] text-ink-mute">
            <span className="flex items-center gap-0.5"><Star className="h-3.5 w-3.5 fill-sun-500 text-sun-500" />{it.rating.toFixed(1)}</span>
            {it.hours != null && <><span>·</span><span>{it.hours} h</span></>}
            <span>·</span><span>{it.distance_km} km away</span>
            <span>·</span><span>{it.suppliers.length} supplier{it.suppliers.length === 1 ? "" : "s"}</span>
          </div>
          {it.why.length > 0 && (
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              {it.why.slice(0, 2).map((w) => <span key={w.label} className={cn("rounded-full border px-2 py-0.5 text-xs font-medium", KIND[w.kind])}>{w.label}</span>)}
              <Tip content={<Reasons it={it} />}><Info className="h-3.5 w-3.5 cursor-help text-ink-mute" /></Tip>
            </div>
          )}
        </div>
        <div className="shrink-0 text-right">
          <div className="text-[18px] font-semibold tabular-nums leading-tight">{inr(it.price_pp)}</div>
          <div className="text-xs text-ink-mute">per person</div>
          {sort === "canon" && <Moved n={it.moved} priceRank={it.price_rank} />}
        </div>
      </div>
    </motion.div>
  );
}

function Moved({ n, priceRank }: { n: number; priceRank: number }) {
  if (n === 0) return <div className="mt-1 text-xs text-ink-mute">same place as cheapest-first</div>;
  const up = n > 0;
  return (
    <Tip content={<>Cheapest-first would show this at #{priceRank}.</>}>
      <span className={cn("mt-1 inline-flex cursor-help items-center gap-0.5 text-xs font-semibold", up ? "text-ok-700" : "text-ink-mute")}>
        {up ? <ArrowUp className="h-3.5 w-3.5" /> : <ArrowDown className="h-3.5 w-3.5" />}{Math.abs(n)} vs cheapest first
      </span>
    </Tip>
  );
}

function Reasons({ it }: { it: DiscoverItem }) {
  const max = Math.max(...it.reasons.map((r) => Math.abs(r.contribution)), 0.01);
  return (
    <div className="min-w-[320px]">
      <div className="mb-1.5 font-semibold">What moved this product, from the model itself</div>
      {it.reasons.slice(0, 7).map((r) => (
        <div key={r.key} className="flex items-center gap-2 py-0.5 text-xs">
          <span className="w-[170px] truncate">{r.label}</span>
          <span className="relative h-2 flex-1 rounded-full bg-white/10">
            <span className={cn("absolute top-0 h-2 rounded-full", r.contribution >= 0 ? "left-1/2 bg-ok-500" : "right-1/2 bg-danger-500")}
              style={{ width: `${(Math.abs(r.contribution) / max) * 50}%` }} />
          </span>
          <span className="w-10 text-right font-mono text-white/70">{r.contribution >= 0 ? "+" : ""}{r.contribution.toFixed(2)}</span>
        </div>
      ))}
      <div className="mt-1.5 text-white/60">LightGBM's per-feature contributions to this product's score. No LLM.</div>
    </div>
  );
}


/** A product's page, as a side panel: what Tour DNA read, and every supplier listing Canon merged into it. */
function ProductPanel({ id, onClose, onOpen }: { id: string; onClose: () => void; onOpen: (id: string) => void }) {
  const p = useApi<DiscoverProduct>(`/api/discover/${encodeURIComponent(id)}`);
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-ink/30" onClick={onClose}>
      <motion.aside initial={{ x: 40, opacity: 0 }} animate={{ x: 0, opacity: 1 }} transition={{ duration: 0.25 }}
        onClick={(e) => e.stopPropagation()} className="h-full w-full max-w-[560px] overflow-y-auto bg-paper shadow-lift">
        {p.status !== "ready" ? <div className="p-8"><Loading /></div> : (
          <div>
            <div className="relative h-48">
              <Illustrative img={p.data.image} className="h-full w-full" label={false} />
              <button onClick={onClose} aria-label="Close" className="absolute right-4 top-4 rounded-full bg-paper/95 p-2 shadow-card hover:bg-paper"><X className="h-4 w-4" /></button>
            </div>
            <div className="p-6">
              <h2 className="text-2xl text-ink">{p.data.attraction}</h2>
              <div className="mt-0.5 text-[15px] text-ink-soft">{p.data.name}</div>
              <div className="mt-3 font-display text-xl font-semibold tabular-nums text-ink">
                {inr(p.data.price_from)}{p.data.price_to > p.data.price_from && <span className="text-ink-mute"> – {inr(p.data.price_to)}</span>}
                <span className="text-sm font-normal text-ink-mute"> per person</span>
              </div>

              {p.data.dna.length > 0 && (
                <div className="mt-5">
                  <div className="text-xs font-semibold uppercase tracking-wide text-ink-mute">What's included</div>
                  <div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm">
                    {p.data.dna.map((d) => (
                      <div key={d.label} className="flex gap-2"><span className="w-24 shrink-0 text-ink-mute">{d.label}</span><span className="text-ink">{d.value}</span></div>
                    ))}
                  </div>
                </div>
              )}

              <div className="mt-6">
                <div className="text-xs font-semibold uppercase tracking-wide text-ink-mute">
                  {p.data.listings.length} supplier listing{p.data.listings.length === 1 ? "" : "s"}, one product
                </div>
                <p className="mt-1 text-sm text-ink-soft">Each supplier names it differently. Canon read them as the same tour, so they sit together here.</p>
                <div className="mt-3 space-y-2">
                  {p.data.listings.map((l) => (
                    <div key={l.listing_id} className={cn("rounded-xl border p-3", l.cheapest ? "border-ok-500/50 bg-ok-50/40" : "border-paper-line")}>
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <div className="text-sm font-semibold text-ink">{l.supplier}</div>
                          <div className="text-sm text-ink">"{l.title}"</div>
                          <div className="mt-0.5 text-xs text-ink-mute">{l.description}</div>
                        </div>
                        <div className="shrink-0 text-right">
                          <div className="font-semibold tabular-nums">{inr(l.price_pp)}</div>
                          {l.cheapest && <div className="flex items-center justify-end gap-0.5 text-xs font-semibold text-ok-700"><Check className="h-3 w-3" />cheapest</div>}
                        </div>
                      </div>
                      <div className="mt-1.5 flex gap-3 text-xs text-ink-mute">
                        {l.rating != null && <span className="flex items-center gap-0.5"><Star className="h-3 w-3 fill-sun-500 text-sun-500" />{l.rating.toFixed(1)}{l.reviews ? ` · ${l.reviews.toLocaleString("en-IN")}` : ""}</span>}
                        {l.honour_rate != null && <span>honours {Math.round(l.honour_rate * 100)}% of bookings</span>}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {(p.data.sheet_offers ?? []).length > 0 && (
                <div className="mt-6">
                  <div className="text-xs font-semibold uppercase tracking-wide text-ink-mute">From imported sightseeing sheets</div>
                  <div className="mt-2 space-y-2">
                    {p.data.sheet_offers!.map((o, i) => (
                      <div key={i} className="flex items-start justify-between gap-3 rounded-xl border border-paper-line p-3">
                        <div className="min-w-0"><div className="text-sm font-semibold text-ink">{o.supplier}</div><div className="text-sm text-ink">"{o.title}"</div>
                          <div className="text-xs text-ink-mute">{o.file}</div></div>
                        <div className="shrink-0 font-semibold tabular-nums">{o.price != null ? `${o.currency ?? ""} ${o.price.toLocaleString("en-IN")}` : "—"}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {p.data.other_variants.length > 0 && (
                <div className="mt-6">
                  <div className="text-xs font-semibold uppercase tracking-wide text-ink-mute">Other options at {p.data.attraction.split(",")[0]}</div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {p.data.other_variants.map((o) => (
                      <button key={o.product_id} onClick={() => onOpen(o.product_id)}
                        className="rounded-full border border-paper-line px-3 py-1 text-sm text-ink-soft hover:border-accent-500 hover:text-ink">{o.name}</button>
                    ))}
                  </div>
                </div>
              )}

              {p.data.about && (
                <div className="mt-6 border-t border-paper-line pt-4 text-sm text-ink-soft">
                  {p.data.about.text}
                  <div className="mt-1 text-xs text-ink-mute">Wikipedia · <a href={p.data.about.source} target="_blank" rel="noreferrer" className="underline">source</a> · {p.data.about.license}</div>
                </div>
              )}
            </div>
          </div>
        )}
      </motion.aside>
    </div>
  );
}
