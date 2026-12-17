import { AnimatePresence, LayoutGroup, motion } from "framer-motion";
import { ArrowDown, ArrowUp, Info, Layers, Star, Users } from "lucide-react";
import { useCallback, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { DiscoverItem, DiscoverModel, DiscoverResult, DiscoverSort, Party, WhyChip } from "@/contracts";
import { inr, useApi } from "@/lib/api";
import { usePresenterAction } from "@/lib/presenter";
import { ErrorState, Loading } from "@/components/States";
import { Illustrative, Segmented, Tip, cn } from "@/components/ui";
import { PageHeader } from "@/components/PageHeader";

const PARTY_LABEL: Record<Party, string> = { family: "Family", couple: "Couple", friends: "Friends", solo: "Solo" };
const MARKET_LABEL: Record<string, string> = { IN: "India", TH: "Thailand", MY: "Malaysia", SG: "Singapore", AE: "UAE", GB: "UK", AU: "Australia", CN: "China" };
const FEATURE_LABEL: Record<string, string> = {
  demand: "Bookings of this product", party_lift: "Fit with the client type", log_km: "Distance from the hotel", market_demand: "Bookings from this market",
  attraction_demand: "Bookings of the attraction", party: "Client type", hours: "Duration", log_reviews: "Number of reviews", rating: "Rating",
  log_price: "Price", price_vs_attraction: "Price vs similar options", honour: "Supplier reliability", pickup: "Hotel pickup",
  long_day: "Long day", meals: "Meal included", premium: "VIP / private", evening: "Evening slot", category: "Kind of attraction",
};
const KIND: Record<WhyChip["kind"], string> = {
  price: "bg-sun-50 text-sun-700 border-sun-100", promise: "bg-ok-50 text-ok-700 border-ok-50", relevance: "bg-sky-100 text-accent-700 border-sky-200",
  popularity: "bg-sand-100 text-ink-soft border-sand-200", content: "bg-paper-warm text-ink-soft border-paper-line", warning: "bg-danger-50 text-danger-700 border-danger-50",
};
const SPRING = { type: "tween", ease: [0.22, 1, 0.36, 1], duration: 0.5 } as const;
const SHOW = 12;

export default function ThingsToDoPage() {
  const [params, setParams] = useSearchParams();
  const party = (params.get("party") as Party) ?? "family";
  const zone = params.get("zone") ?? "deira";
  const market = params.get("market") ?? "IN";
  const sort = (params.get("sort") as DiscoverSort) ?? "canon";
  const set = useCallback((k: string, v: string) => { const n = new URLSearchParams(params); n.set(k, v); setParams(n, { replace: true }); }, [params, setParams]);
  const res = useApi<DiscoverResult>(`/api/discover?party=${party}&zone=${zone}&market=${market}&sort=${sort}`);
  usePresenterAction(useCallback(() => set("sort", sort === "canon" ? "cheapest_first" : "canon"), [sort, set]));
  const zones = res.status === "ready" ? res.data.zones : [{ id: zone, name: zone }];
  const markets = res.status === "ready" ? res.data.markets : [market];

  return (
    <div className="mx-auto max-w-[1400px] px-8 pb-10 pt-8">
      <PageHeader title="Things to do in Dubai, ranked for your client"
        subtitle="Not cheapest first: a model trained on what agents actually booked puts the right products on top for this client, and says why."
        right={<Segmented size="md" value={sort} onChange={(v) => set("sort", v)}
          options={[{ value: "canon", label: "Canon ranking" }, { value: "cheapest_first", label: "Cheapest first" }, { value: "most_booked", label: "Most booked" }]} />}>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3 text-sm">
          <div className="flex items-center gap-2">
            <span className="flex items-center gap-1.5 text-ink-mute"><Users className="h-4 w-4" />Client</span>
            <div className="flex gap-1">
              {(Object.keys(PARTY_LABEL) as Party[]).map((p) => (
                <button key={p} onClick={() => set("party", p)}
                  className={cn("rounded-full px-4 py-1.5 font-medium transition-colors", party === p ? "bg-ink text-white" : "text-ink-soft hover:bg-paper-warm")}>{PARTY_LABEL[p]}</button>
              ))}
            </div>
          </div>
          <label className="flex items-center gap-2 text-ink-mute">Staying in
            <select value={zone} onChange={(e) => set("zone", e.target.value)} className="rounded-lg border border-paper-line bg-paper px-2 py-1 text-ink">
              {zones.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2 text-ink-mute">Agent in
            <select value={market} onChange={(e) => set("market", e.target.value)} className="rounded-lg border border-paper-line bg-paper px-2 py-1 text-ink">
              {markets.map((m) => <option key={m} value={m}>{MARKET_LABEL[m] ?? m}</option>)}
            </select>
          </label>
        </div>
      </PageHeader>
      {res.status === "loading" && <Loading what="Ranking every product for this client" />}
      {res.status === "error" && <ErrorState error={res.error} onRetry={res.reload} />}
      {res.status === "ready" && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
          <Ranked data={res.data} />
          <ModelCard m={res.data.model} party={party} />
        </div>
      )}
    </div>
  );
}

function Ranked({ data }: { data: DiscoverResult }) {
  const [all, setAll] = useState(false);
  const items = all ? data.items : data.items.slice(0, SHOW);
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2 text-[15px] text-ink-soft">
        <span><b>{data.items.length}</b> products across the city, each one tour merged across suppliers
          {data.sort === "canon" && <span className="text-ink-mute"> · {data.diversity_note}</span>}</span>
      </div>
      <LayoutGroup>
        <div className="space-y-3">
          <AnimatePresence initial={false}>
            {items.map((it) => <Card key={it.product_id} it={it} sort={data.sort} />)}
          </AnimatePresence>
        </div>
      </LayoutGroup>
      {data.items.length > SHOW && (
        <button onClick={() => setAll(!all)} className="mt-4 rounded-full border border-paper-line px-4 py-1.5 text-sm font-medium text-ink-soft hover:border-accent-500">
          {all ? "Show the top 12" : `Show all ${data.items.length}`}
        </button>
      )}
      <p className="mt-6 text-sm text-ink-mute">Prices per person from the cheapest supplier. Bookings and supplier data are synthetic; images are illustrative.</p>
    </div>
  );
}

function Card({ it, sort }: { it: DiscoverItem; sort: DiscoverSort }) {
  return (
    <motion.div layout layoutId={it.product_id} transition={SPRING} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
      className="flex overflow-hidden rounded-2xl border border-paper-line bg-paper">
      <div className="relative hidden w-[150px] shrink-0 sm:block">
        <Illustrative img={it.image} className="h-full min-h-[132px] w-full" label={false} />
        <span className="absolute left-2.5 top-2.5 rounded-full bg-paper/95 px-2.5 py-0.5 text-sm font-semibold text-ink shadow-card">#{it.rank}</span>
      </div>
      <div className="min-w-0 flex-1 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-paper-warm px-2 py-0.5 text-xs font-semibold text-ink-soft sm:hidden">#{it.rank}</span>
              <span className="truncate text-[18px] font-semibold text-ink">{it.attraction}</span>
            </div>
            <div className="truncate text-[15px] text-ink-soft">{it.name}</div>
            <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-mute">
              <span className="flex items-center gap-0.5"><Star className="h-3.5 w-3.5 fill-sun-500 text-sun-500" />{it.rating.toFixed(1)} · {it.reviews.toLocaleString("en-IN")}</span>
              <span>{it.bookings_60d.toLocaleString("en-IN")} bookings in 60 days</span>
              {it.hours != null && <span>{it.hours} h</span>}
              <span>{it.distance_km} km away</span>
              <Tip content={<>Sold by {it.suppliers.join(", ")}. Canon merged {it.listings} supplier listing{it.listings === 1 ? "" : "s"} into this one product, so its bookings add up.</>}>
                <span className="flex cursor-help items-center gap-1"><Layers className="h-3.5 w-3.5" />{it.listings} listing{it.listings === 1 ? "" : "s"}</span>
              </Tip>
            </div>
          </div>
          <div className="text-right">
            <div className="text-[19px] font-semibold tabular-nums leading-tight">{inr(it.price_pp)}<span className="text-sm font-normal text-ink-mute"> pp</span></div>
            {sort === "canon" && <Moved n={it.moved} priceRank={it.price_rank} />}
          </div>
        </div>
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
          {it.why.map((w) => <span key={w.label} className={cn("rounded-full border px-2.5 py-0.5 text-[13px] font-medium", KIND[w.kind])}>{w.label}</span>)}
          <Tip content={<Reasons it={it} />}>
            <span className="inline-flex cursor-help items-center gap-1 text-[13px] text-ink-mute"><Info className="h-3.5 w-3.5" />why</span>
          </Tip>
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

function ModelCard({ m, party }: { m: DiscoverModel; party: Party }) {
  const methods = [...m.methods].sort((a, b) => b.ndcg_at_10 - a.ndcg_at_10);
  const best = Math.max(...methods.map((x) => x.ndcg_at_10), 0.01);
  const canon = m.methods.find((x) => x.method === "canon");
  const cheap = m.methods.find((x) => x.method === "cheapest_first");
  return (
    <aside className="space-y-4 lg:sticky lg:top-36 lg:self-start">
      <div className="rounded-2xl border border-paper-line bg-paper p-5">
        <div className="text-[17px] font-semibold text-ink">Does the ranking work?</div>
        {canon && cheap && (
          <p className="mt-1 text-[15px] text-ink-soft">
            In <b>{m.test_sessions.toLocaleString("en-IN")}</b> later sessions the model never saw, the tour the agent booked was in
            Canon's top 10 <b className="text-accent-700">{Math.round(canon.hit_at_10 * 100)}%</b> of the time, vs <b>{Math.round(cheap.hit_at_10 * 100)}%</b> for cheapest first.
          </p>
        )}
        <div className="mt-4 space-y-2.5">
          {methods.map((x) => (
            <div key={x.method}>
              <div className="flex justify-between text-sm"><span className={cn(x.method === "canon" ? "font-semibold text-accent-700" : "text-ink-soft")}>{x.label}</span>
                <span className="tabular-nums text-ink-mute">{x.ndcg_at_10.toFixed(2)}</span></div>
              <div className="mt-1 h-2 rounded-full bg-paper-warm">
                <div className={cn("h-2 rounded-full", x.method === "canon" ? "bg-accent-700" : "bg-sky-300")} style={{ width: `${(x.ndcg_at_10 / best) * 100}%` }} />
              </div>
            </div>
          ))}
        </div>
        <Tip content={<>NDCG@10 rewards putting the booked product near the top of the first 10 (1 = always first, 0 = never in the top 10).</>} className="mt-2">
          <span className="cursor-help text-xs text-ink-mute underline decoration-dotted">NDCG@10, higher is better</span>
        </Tip>
        {m.by_party[party] && (
          <div className="mt-3 text-sm text-ink-soft">For {PARTY_LABEL[party].toLowerCase()} clients: Canon {m.by_party[party].canon?.toFixed(2)} vs cheapest first {m.by_party[party].cheapest_first?.toFixed(2)}.</div>
        )}
      </div>
      <div className="rounded-2xl border border-paper-line bg-paper p-5">
        <div className="text-[17px] font-semibold text-ink">What the model learned to look at</div>
        <div className="mt-3 space-y-2">
          {m.importance.slice(0, 6).map((f) => (
            <div key={f.feature} className="flex items-center gap-2 text-sm">
              <span className="w-[175px] truncate text-ink-soft">{FEATURE_LABEL[f.feature] ?? f.feature}</span>
              <span className="h-2 flex-1 rounded-full bg-paper-warm"><span className="block h-2 rounded-full bg-sun-500" style={{ width: `${(f.gain / m.importance[0].gain) * 100}%` }} /></span>
            </div>
          ))}
        </div>
        <p className="mt-3 text-xs leading-relaxed text-ink-mute">LightGBM LambdaRank on {m.train_sessions.toLocaleString("en-IN")} booking sessions; {m.products} products. {m.note}</p>
      </div>
    </aside>
  );
}
