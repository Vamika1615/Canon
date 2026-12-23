import { Download, FileText, Loader2, RotateCcw, ShieldCheck, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { NegDetail, NegLine, NegOverview, NegRound, NegSupplier } from "@/contracts";
import { inr, useApi } from "@/lib/api";
import { useCity } from "@/lib/useCity";
import { PageBand } from "@/components/PageHeader";
import { Empty, ErrorState, Loading } from "@/components/States";
import { SUPPLIER_COLOR, SupplierBadge, cn } from "@/components/ui";
import { call } from "@/pages/ImportPage";

const pct = (x: number, d = 0) => `${(x * 100).toFixed(d)}%`;
const short = (n: number) => n >= 1e7 ? `₹${(n / 1e7).toFixed(2)} cr` : n >= 1e5 ? `₹${(n / 1e5).toFixed(1)} lakh` : inr(n);

/** Supplier negotiation: who charges TBO above market for identical products, the ask, and what they came back with. */
export default function NegotiationPage() {
  const { city } = useCity();
  const o = useApi<NegOverview>(`/api/negotiation?city=${city}`);
  const [params, setParams] = useSearchParams();
  const list = o.status === "ready" ? o.data.suppliers : [];
  const asked = params.get("s");
  const sup = (asked && list.some((s) => s.supplier_id === asked) ? asked : null) ?? list[0]?.supplier_id ?? null;
  const pick = (s: string) => { const n = new URLSearchParams(params); n.set("s", s); setParams(n, { replace: true }); };

  return (
    <>
      <PageBand title="Supplier negotiation"
        subtitle="Canon knows which suppliers sell the identical room or tour, so it can see who charges TBO more than the market for the same thing. It recommends target rates, writes the brief, and measures what the supplier sends back." />
      <div className="mx-auto max-w-[1400px] px-8 pb-16">
        {o.status === "loading" && <div className="mt-8"><Loading what="Comparing identical products across suppliers" /></div>}
        {o.status === "error" && <ErrorState error={o.error} onRetry={o.reload} />}
        {o.status === "ready" && (
          <div className="relative z-10 -mt-8 grid gap-6 lg:grid-cols-[340px_1fr]">
            <aside className="space-y-2">
              <div className="rounded-2xl border border-paper-line bg-paper p-4 shadow-lift">
                <div className="text-xs font-semibold uppercase tracking-wide text-ink-mute">Overpaid in {o.data.window_days} days</div>
                <div className="text-[28px] font-semibold leading-tight text-ink">{short(o.data.at_stake)}</div>
                <div className="text-xs text-ink-mute">across all suppliers, if their overpriced rates were at the market median</div>
              </div>
              {list.map((s) => <SupplierCard key={s.supplier_id} s={s} active={s.supplier_id === sup} onClick={() => pick(s.supplier_id)} />)}
              <p className="px-1 pt-2 text-xs text-ink-mute">{o.data.source} Overpriced = {pct(o.data.overpriced_at)} or more above the other suppliers' median for the identical product, compared only with offers at least as flexible to cancel. No LLM: rules and the matcher decide.</p>
            </aside>
            <section className="min-w-0">{sup ? <Supplier key={`${city}-${sup}`} city={city} sup={sup} onChange={o.reload} /> : <Empty title="No supplier overlap in this city" />}</section>
          </div>
        )}
      </div>
    </>
  );
}

function SupplierCard({ s, active, onClick }: { s: NegSupplier; active: boolean; onClick: () => void }) {
  return (
    <button onClick={onClick} className={cn("w-full rounded-2xl border bg-paper p-3.5 text-left shadow-card transition-colors",
      active ? "border-accent-500 ring-2 ring-accent-500/25" : "border-paper-line hover:border-accent-500/50")}>
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-[15px] font-semibold text-ink"><span className="h-2.5 w-2.5 rounded-full" style={{ background: SUPPLIER_COLOR[s.supplier] }} />{s.supplier}</span>
        <span className="text-[15px] font-semibold text-ink">{short(s.at_stake)}</span>
      </div>
      <div className="mt-1 text-xs text-ink-mute">
        {s.overpriced ? <>+{pct(s.median_premium)} on <b className="text-ink-soft">{s.overpriced}</b> of {s.compared} identical products</> : `in line with market on ${s.compared} products`}
      </div>
      {s.last_round && <div className="mt-1 text-xs font-medium text-ok-700">Last reply: {s.last_round.met_target}/{s.last_round.answered} at target{s.last_round.ask_achieved != null && ` · ${pct(s.last_round.ask_achieved)} of the ask`}</div>}
    </button>
  );
}

function Supplier({ city, sup, onChange }: { city: string; sup: string; onChange: () => void }) {
  const d = useApi<NegDetail>(`/api/negotiation/${sup}?city=${city}`);
  const file = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (d.status === "loading") return <Loading what="Building the brief" />;
  if (d.status === "error") return <ErrorState error={d.error} onRetry={d.reload} />;
  const s = d.data;
  const upload = async (f: File) => {
    setBusy(true); setErr(null);
    const fd = new FormData(); fd.append("file", f); fd.append("city", city);
    try { await call(`/api/negotiation/${sup}/reply`, { method: "POST", body: fd }); d.reload(); onChange(); }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); if (file.current) file.current.value = ""; }
  };
  const reset = async () => { await call(`/api/negotiation/${sup}/rounds?city=${city}`, { method: "DELETE" }); d.reload(); onChange(); };
  const rel = Object.entries(s.honour).map(([p, h]) => ({ p: p === "hotel" ? "Hotels" : "Sightseeing", h, m: s.market_honour[p] }));

  return (
    <div className="space-y-5">
      <div className="rounded-2xl border border-paper-line bg-paper p-5 shadow-lift">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 max-w-[720px]">
            <div className="flex items-center gap-2"><SupplierBadge name={s.supplier} /><span className="text-xs text-ink-mute">{s.city === "paris" ? "Paris" : "Dubai"} contract</span></div>
            <h2 className="mt-2 text-[24px] leading-snug text-ink">
              {s.overpriced
                ? <>{s.supplier} is <b>{pct(s.median_premium)} above market</b> on {s.overpriced} of {s.compared} identical products</>
                : <>{s.supplier} is priced in line with the market</>}
            </h2>
            <p className="mt-1 text-sm text-ink-mute">{s.hotels} hotels and {s.tours} sightseeing products · TBO spent {inr(s.spend)} on them in {s.window_days} days ({s.bookings} bookings) · {pct(s.consistency)} of the overlap is overpriced</p>
          </div>
          <div className="text-right">
            <div className="text-xs uppercase tracking-wide text-ink-mute">At the target rates</div>
            <div className="text-[28px] font-semibold text-ink">{inr(s.at_stake)}</div>
            <div className="text-xs text-ink-mute">less spend over {s.window_days} days</div>
          </div>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-paper-line pt-4 text-sm">
          {rel.map((r) => (
            <span key={r.p} className="inline-flex items-center gap-1.5 text-ink-soft"><ShieldCheck className={cn("h-4 w-4", r.h >= r.m ? "text-ok-700" : "text-danger-700")} />
              {r.p}: honours {pct(r.h)} vs {pct(r.m)} for others</span>
          ))}
          {rel.some((r) => r.h > r.m + 0.01) && <span className="text-xs text-ink-mute">More reliable than the market: part of the premium may be worth paying.</span>}
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          <a href={`/api/negotiation/${sup}/brief.md?city=${city}`} className="inline-flex items-center gap-2 rounded-full bg-accent-700 px-4 py-2 text-sm font-semibold text-white hover:bg-accent-900"><FileText className="h-4 w-4" />Negotiation brief</a>
          <a href={`/api/negotiation/${sup}/request.csv?city=${city}`} className="inline-flex items-center gap-2 rounded-full border border-paper-line px-4 py-2 text-sm font-semibold text-ink hover:bg-paper-warm"><Download className="h-4 w-4" />Rate request for {s.supplier}</a>
          <button disabled={busy || !s.overpriced} onClick={() => file.current?.click()} className="inline-flex items-center gap-2 rounded-full border border-paper-line px-4 py-2 text-sm font-semibold text-ink hover:bg-paper-warm disabled:opacity-50">
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}Import their reply</button>
          <input ref={file} type="file" accept=".csv,.xlsx,.xls" className="hidden" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
        </div>
        <p className="mt-2 text-xs text-ink-mute">The brief is internal and names other suppliers' prices. The rate request shows {s.supplier} only its own rate and TBO's target; they fill in Revised rate and send it back.</p>
        {err && <p className="mt-2 text-sm text-danger-700">{err}</p>}
      </div>

      {s.history.length > 0 && <Rounds rounds={s.history} supplier={s.supplier} onReset={reset} />}

      <div>
        <h3 className="mb-2 text-lg text-ink">The ask: {s.lines.length} rates to bring to market</h3>
        {s.lines.length ? <Lines rows={s.lines} /> : <Empty title="Nothing to renegotiate">Every comparable rate is within {pct(s.overpriced_at)} of the market.</Empty>}
      </div>
    </div>
  );
}

function Lines({ rows }: { rows: NegLine[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, 15);
  return (
    <div className="overflow-x-auto rounded-2xl border border-paper-line bg-paper shadow-card">
      <table className="w-full text-sm">
        <thead className="bg-paper-warm text-left text-xs uppercase tracking-wide text-ink-mute">
          <tr><th className="px-3 py-2.5">Product</th><th className="px-3 py-2.5 text-right">Their rate</th><th className="px-3 py-2.5 text-right">Market</th>
            <th className="px-3 py-2.5 text-right">Cheapest</th><th className="px-3 py-2.5 text-right">Target</th><th className="px-3 py-2.5 text-right">Premium</th>
            <th className="px-3 py-2.5 text-right">Bookings</th><th className="px-3 py-2.5 text-right">At stake</th></tr>
        </thead>
        <tbody>
          {shown.map((x) => (
            <tr key={x.ref} className="border-t border-paper-line align-top">
              <td className="px-3 py-2.5"><Link to={x.link} className="font-medium text-ink hover:underline">{x.title}</Link>
                <div className="text-xs text-ink-mute">{x.detail} · {x.unit} · listed as "{x.as_listed}" · {x.peers} other supplier{x.peers === 1 ? "" : "s"}</div></td>
              <td className="px-3 py-2.5 text-right font-semibold text-ink">{inr(x.price)}</td>
              <td className="px-3 py-2.5 text-right">{inr(x.market)}</td>
              <td className="px-3 py-2.5 text-right text-ink-mute">{inr(x.cheapest)}</td>
              <td className="px-3 py-2.5 text-right font-semibold text-accent-700">{x.target != null ? inr(x.target) : "—"}</td>
              <td className="px-3 py-2.5 text-right text-danger-700">+{pct(x.premium)}</td>
              <td className="px-3 py-2.5 text-right">{x.bookings}</td>
              <td className="px-3 py-2.5 text-right">{inr(x.at_stake)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > 15 && <button onClick={() => setAll(!all)} className="w-full border-t border-paper-line py-2 text-sm font-medium text-accent-700 hover:bg-paper-warm">{all ? "Show fewer" : `Show all ${rows.length}`}</button>}
    </div>
  );
}

function Rounds({ rounds, supplier, onReset }: { rounds: NegRound[]; supplier: string; onReset: () => void }) {
  return (
    <div className="rounded-2xl border border-ok-500/40 bg-ok-50 p-5">
      <div className="flex items-center justify-between">
        <h3 className="text-lg text-ink">{supplier}'s replies</h3>
        <button onClick={onReset} className="inline-flex items-center gap-1 text-xs font-medium text-ink-mute hover:text-ink"><RotateCcw className="h-3.5 w-3.5" />Clear rounds</button>
      </div>
      {rounds.map((r, i) => {
        const m = r.measure;
        return (
          <div key={i} className="mt-3 rounded-xl bg-paper p-4">
            <div className="text-xs text-ink-mute">Round {i + 1} · {r.ts} · {r.filename}{r.blank ? ` · ${r.blank} left blank` : ""}{r.unknown.length ? ` · ${r.unknown.length} unknown refs ignored` : ""}</div>
            <div className="mt-2 grid gap-3 sm:grid-cols-4">
              <Stat label="Rates cut" value={`${m.cut} of ${m.answered}`} />
              <Stat label="Met the target" value={`${m.met_target}`} />
              <Stat label="Share of the ask" value={m.ask_achieved == null ? "—" : pct(m.ask_achieved)} />
              <Stat label="Saving on 90-day volume" value={inr(m.saving_90d)} />
            </div>
            <div className="mt-2 text-xs text-ink-mute">Average cut {pct(m.avg_cut_pct, 1)}{m.raised ? ` · ${m.raised} rates went up` : ""} · {m.still_above_market} still {"≥"}5% above market</div>
            <details className="mt-2 text-sm">
              <summary className="cursor-pointer text-xs font-medium text-accent-700">Rate by rate</summary>
              <table className="mt-2 w-full text-xs">
                <thead className="text-left text-ink-mute"><tr><th className="py-1">Product</th><th className="text-right">Before</th><th className="text-right">Target</th><th className="text-right">Revised</th><th className="text-right">Change</th></tr></thead>
                <tbody>{r.lines.map((l) => (
                  <tr key={l.ref} className="border-t border-paper-line">
                    <td className="py-1">{l.title} · {l.detail}</td><td className="text-right">{inr(l.before)}</td><td className="text-right">{inr(l.target)}</td>
                    <td className={cn("text-right font-semibold", l.after <= l.target ? "text-ok-700" : l.after < l.before ? "text-ink" : "text-danger-700")}>{inr(l.after)}</td>
                    <td className="text-right">{pct((l.after - l.before) / l.before, 1)}</td>
                  </tr>))}</tbody>
              </table>
            </details>
          </div>
        );
      })}
      <p className="mt-3 text-xs text-ink-mute">Measured only: revised rates are not written into the live catalogue until the contract is signed.</p>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return <div><div className="text-xs text-ink-mute">{label}</div><div className="text-lg font-semibold text-ink">{value}</div></div>;
}
