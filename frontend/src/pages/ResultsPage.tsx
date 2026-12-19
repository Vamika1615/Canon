import { Link } from "react-router-dom";
import { useApi } from "@/lib/api";
import { PageHeader } from "@/components/PageHeader";
import { MatcherQuality } from "@/components/MatcherQuality";
import { MappingModels } from "@/components/MappingModels";
import { Loading } from "@/components/States";

type Rank = { ndcg_at_10: number; hit_at_10: number };
type Metrics = {
  hotels: { listings: number; clusters: number };
  hard_negatives: { pairs: number; wrongly_merged: number };
  discover: { overall: Record<string, Rank>; test_sessions: number } | null;
  mapping_v2: { rooms?: { suggested: number; suggested_right: number; combined: { false_merges: number } };
                tours?: { combined: { false_merges: number }; benchmark: { rules_ms_per_1000: number; model_ms_per_1000: number } } } | null;
};

/** Every number Canon claims, on one page, computed by the last build. */
export default function ResultsPage() {
  const m = useApi<Metrics>("/api/metrics");
  if (m.status !== "ready") return <Loading />;
  const d = m.data;
  const rk = d.discover?.overall;
  const t = d.mapping_v2?.tours;
  const r = d.mapping_v2?.rooms;
  const big = [
    { v: `${d.hotels.listings.toLocaleString("en-IN")} → ${d.hotels.clusters}`, k: "supplier listings → hotels", s: `${d.hard_negatives.wrongly_merged} of ${d.hard_negatives.pairs} look-alikes wrongly merged` },
    { v: r ? `${r.suggested_right}/${r.suggested}` : "—", k: "unreadable room names, model's pick right", s: `${r?.combined.false_merges ?? 0} wrong room merges` },
    { v: rk ? `${Math.round(rk.canon.hit_at_10 * 100)}%` : "—", k: "booked tour in Canon's top 10", s: rk ? `vs ${Math.round(rk.cheapest_first.hit_at_10 * 100)}% when sorted by price` : "" },
    { v: "0", k: "LLM tokens", s: t ? `tours mapped at ${Math.round(t.benchmark.rules_ms_per_1000 + t.benchmark.model_ms_per_1000)} ms per 1,000` : "LightGBM and rules on a laptop" },
  ];
  return (
    <div className="mx-auto max-w-[1200px] px-8 pb-16 pt-8">
      <PageHeader title="Results" subtitle="What Canon gets right, measured on the last build. Labels come from our synthetic generator, so read these as an upper bound." />
      <div className="mt-6 grid grid-cols-2 gap-4 md:grid-cols-4">
        {big.map((b) => (
          <div key={b.k} className="rounded-2xl border border-paper-line bg-paper p-5">
            <div className="font-display text-3xl font-semibold tabular-nums text-ink">{b.v}</div>
            <div className="mt-1 text-sm font-medium text-ink">{b.k}</div>
            <div className="text-xs text-ink-mute">{b.s}</div>
          </div>
        ))}
      </div>
      {rk && (
        <section className="mt-6 rounded-2xl border border-paper-line bg-paper p-5">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-xl text-ink">Tour ranking</h2>
            <Link to="/things-to-do" className="text-sm font-medium text-accent-700 hover:underline">Open Tours →</Link>
          </div>
          <p className="mt-1 text-sm text-ink-soft">How often the tour an agent actually booked is in the top 10, on {d.discover!.test_sessions.toLocaleString("en-IN")} later sessions the model never saw.</p>
          <div className="mt-3 space-y-2">
            {[["canon", "Canon (learned ranking)"], ["most_booked", "Most booked"], ["cheapest_first", "Cheapest first"], ["best_rated", "Best rated"]]
              .filter(([k]) => rk[k]).map(([k, label]) => (
              <div key={k} className="flex items-center gap-3 text-sm">
                <span className={k === "canon" ? "w-48 font-semibold text-ink" : "w-48 text-ink-soft"}>{label}</span>
                <span className={k === "canon" ? "h-2.5 rounded-full bg-accent-700" : "h-2.5 rounded-full bg-sand-300"} style={{ width: `${rk[k].hit_at_10 * 420}px` }} />
                <span className="tabular-nums text-ink-soft">{Math.round(rk[k].hit_at_10 * 100)}%</span>
              </div>
            ))}
          </div>
        </section>
      )}
      <div className="mt-6"><MappingModels /></div>
      <div className="mt-6"><MatcherQuality /></div>
    </div>
  );
}
