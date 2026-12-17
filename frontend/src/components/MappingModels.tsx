import { useApi } from "@/lib/api";

type PR = { precision: number | null; recall: number | null; false_merges: number; missed: number };
type Rooms = {
  pairs: number; true_pairs: number; hard_rule_blocked: number; parser: PR; model: PR; combined: PR; unread_rooms: number;
  attached: number; suggested: number; suggested_right: number; importance: Record<string, number>; score_us_per_pair: number;
  thresholds: { auto: number; review: number };
  rate_dna: { offers: number; distinct_texts: number; board: number; refundable: number; window: number; window_stated: number; window_from_contract: number };
};
type Tours = {
  pairs_compared: number; pairs_without_blocking: number; true_pairs: number; rules: PR; model: PR; combined: PR;
  kept_apart_by_rules: number; attached: number; suggested: number; decided_right: number; importance: Record<string, number>;
  benchmark: { listings: number; rules_ms_per_1000: number; model_ms_per_1000: number; pairs_scored: number; pairs_without_blocking: number };
};
type Metrics = { mapping_v2: { rooms?: Rooms; tours?: Tours } | null };

const pct = (x: number | null | undefined) => (x == null ? "—" : `${(x * 100).toFixed(1)}%`);
const LABELS: Record<string, string> = {
  name_fuzz: "Name similarity", bed_rel: "Bed agrees", tier_rel: "Tier agrees", view_rel: "View agrees", char_sim: "Letter overlap",
  price_gap: "Price gap", rel_price_gap: "Price position", carried_share: "Suppliers carrying it", same_supplier: "Same supplier",
  level_price_gap: "Price gap (supplier-adjusted)", title_fuzz: "Title similarity", pickup_rel: "Pickup agrees", meals_rel: "Meals agree",
  option_rel: "Option agrees", text_sim: "Text overlap", group_rel: "Group agrees",
};

function Table({ rows }: { rows: [string, PR, boolean?][] }) {
  return (
    <table className="mt-2 w-full text-left text-[14px]">
      <thead className="text-xs uppercase text-ink-mute">
        <tr><th className="py-1">Method</th><th>Precision</th><th>Recall</th><th>Wrong merges</th></tr>
      </thead>
      <tbody className="tabular-nums">
        {rows.map(([name, v, bold]) => (
          <tr key={name} className={bold ? "border-t border-paper-line font-semibold text-ink" : "border-t border-paper-line text-ink-soft"}>
            <td className="py-1">{name}</td><td>{pct(v.precision)}</td><td>{pct(v.recall)}</td><td>{v.false_merges}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Signals({ imp }: { imp: Record<string, number> }) {
  const top = Object.entries(imp).slice(0, 4);
  return (
    <div className="mt-3 space-y-1">
      {top.map(([k, v]) => (
        <div key={k} className="flex items-center gap-2 text-xs text-ink-soft">
          <span className="w-44 shrink-0">{LABELS[k] ?? k}</span>
          <span className="h-1.5 rounded-full bg-accent" style={{ width: `${Math.max(4, v * 160)}px` }} />
          <span className="tabular-nums">{Math.round(v * 100)}%</span>
        </div>
      ))}
    </div>
  );
}

/** Room model, Rate DNA and tour model: what each adds on top of the rules (data/build/rooms.json, tours.json via /api/metrics). */
export function MappingModels() {
  const m = useApi<Metrics>("/api/metrics");
  if (m.status !== "ready" || !m.data.mapping_v2) return null;
  const { rooms: r, tours: t } = m.data.mapping_v2;
  return (
    <section className="rounded-2xl border border-paper-line bg-paper p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-xl text-ink">Room and tour mapping models</h2>
        <span className="text-sm text-ink-mute">LightGBM and rules · 0 LLM tokens · scores out-of-fold</span>
      </div>
      <div className="mt-3 grid grid-cols-1 gap-4 lg:grid-cols-3">
        {r && (
          <div className="rounded-xl border border-paper-line p-4">
            <h3 className="font-semibold text-ink">Is it the same room?</h3>
            <p className="mt-1 text-sm text-ink-soft">
              {r.pairs.toLocaleString()} room pairs inside hotels. The parser reads tier, bed and view; the model scores every pair
              from names, Rate DNA prices and context, and never merges rooms that state a different bed or view.
            </p>
            <Table rows={[["Parser alone", r.parser], ["Model alone", r.model], ["Parser + model", r.combined, true]]} />
            <p className="mt-2 text-sm text-ink">
              Names that are only the hotel ("RBR Room"): the model's pick is right for <b>{r.suggested_right} of {r.suggested}</b>; a person confirms it.
            </p>
            <Signals imp={r.importance} />
          </div>
        )}
        {r && (
          <div className="rounded-xl border border-paper-line p-4">
            <h3 className="font-semibold text-ink">Is it the same deal? (Rate DNA)</h3>
            <p className="mt-1 text-sm text-ink-soft">
              Every rate is read from its text ("Incl. ABF cxl free till 72h", "ROOM W/ ABF REFUNDABLE") into board, cancellation and
              window, so one room is compared on the same terms across suppliers.
            </p>
            <div className="mt-3 grid grid-cols-3 gap-2 text-center">
              {[["Board", r.rate_dna.board], ["Refundable", r.rate_dna.refundable], ["Window", r.rate_dna.window]].map(([k, v]) => (
                <div key={k as string} className="rounded-lg bg-sand/60 p-2">
                  <div className="text-lg font-bold tabular-nums text-ink">{pct(v as number)}</div>
                  <div className="text-xs text-ink-mute">{k}</div>
                </div>
              ))}
            </div>
            <p className="mt-2 text-sm text-ink-soft">
              {r.rate_dna.offers.toLocaleString()} offers, {r.rate_dna.distinct_texts} wordings. Window from the text for {r.rate_dna.window_stated.toLocaleString()};
              from the supplier's contract for {r.rate_dna.window_from_contract.toLocaleString()} that just say "Free cancellation".
            </p>
          </div>
        )}
        {t && (
          <div className="rounded-xl border border-paper-line p-4">
            <h3 className="font-semibold text-ink">Is it the same tour?</h3>
            <p className="mt-1 text-sm text-ink-soft">
              Tour DNA v2 adds group (private, small group, shared), guide language and time slots. The model judges listings the rules
              can't place, comparing only listings of the same attraction.
            </p>
            <Table rows={[["DNA rules", t.rules], ["Model alone", t.model], ["Rules + model", t.combined, true]]} />
            <p className="mt-2 text-sm text-ink">
              {t.benchmark.listings.toLocaleString()} listings mapped at <b>{(t.benchmark.rules_ms_per_1000 + t.benchmark.model_ms_per_1000).toFixed(0)} ms per 1,000</b>;
              {" "}{t.benchmark.pairs_scored.toLocaleString()} pairs scored instead of {(t.benchmark.pairs_without_blocking / 1e6).toFixed(0)} million.
            </p>
            <Signals imp={t.importance} />
          </div>
        )}
      </div>
      <p className="mt-3 text-xs text-ink-mute">Labels are the generator's; we wrote both sides, so read these as an upper bound. Details in METRICS.md.</p>
    </section>
  );
}
