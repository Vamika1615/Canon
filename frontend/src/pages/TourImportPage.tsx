import { ArrowRight, Check, Download, Loader2, RefreshCw, RotateCcw, Trash2, Undo2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import type { ImportMeta, TourImportRow, TourImportView } from "@/contracts";
import { getJSON } from "@/lib/api";
import { PageHeader } from "@/components/PageHeader";
import { ErrorState, Loading } from "@/components/States";
import { StatusPill, Terms } from "@/components/RateGrid";
import { Tip, cn } from "@/components/ui";
import { DailySource, ImportKind, UploadBox, importAny, importPath, post, when } from "@/pages/ImportPage";

type Listing = { imports: ImportMeta[]; samples: { name: string; supplier: string; description: string }[] };
const money = (n: number | null, cur: string | null) => n == null ? "—" : `${cur ?? ""} ${n.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`.trim();
const DNA_SHOW = ["pickup", "meals", "option", "access", "slot", "duration", "group", "language", "cancel"];
const DNA_HIDE: Record<string, string> = { pickup: "No transfer", meals: "No meals", access: "Standard" };

/** Sightseeing sheets: one row per tour, read into Tour DNA and matched to the Tours catalogue. Separate from hotel sheets. */
export default function TourImportPage() {
  const [params, setParams] = useSearchParams();
  const [list, setList] = useState<Listing | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const selected = params.get("id") ?? list?.imports[0]?.id ?? null;
  const select = useCallback((id: string) => setParams(new URLSearchParams({ id }), { replace: true }), [setParams]);
  const refresh = useCallback(async () => { try { setList(await getJSON("/api/tour-imports")); } catch (e) { setErr((e as Error).message); } }, []);
  useEffect(() => { refresh(); }, [refresh]);
  const run = async (p: Promise<{ import: TourImportView }>) => {
    setBusy(true); setErr(null);
    try { const r = await p; await refresh(); select(r.import.id); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const nav = useNavigate();
  const upload = async (f: File, supplier: string) => {
    setBusy(true); setErr(null);
    try { const r = await importAny(f, supplier); if (r.kind === "hotels") nav(importPath(r)); else { await refresh(); select(r.id); } }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <div className="mx-auto max-w-[1400px] px-8 pb-16 pt-8">
      <PageHeader title="Import sightseeing sheets" right={<ImportKind kind="tours" />}
        subtitle="One row per tour or ticket. Canon reads what each tour includes (pickup, meals, time, group, cancellation), finds the attraction, and matches it to the same product in Tours. Anything unclear goes to a person." />
      <div className="mt-6 grid grid-cols-1 gap-8 lg:grid-cols-[320px_minmax(0,1fr)]">
        <aside className="space-y-6 lg:sticky lg:top-[132px] lg:self-start">
          <UploadBox busy={busy} onUpload={upload} title="Drop a supplier sheet here"
            hint="CSV or Excel, one row per tour: tour name, price, and any of pickup, start time, duration, meals, cancellation." />
          <DailySource kind="tours" stamp={list} />
          {list && list.samples.map((s) => (
            <div key={s.name} className="rounded-xl border border-paper-line bg-paper p-3">
              <button onClick={() => run(post(`/api/tour-imports/samples/${s.name}`))} disabled={busy}
                className="flex w-full items-center justify-between text-left text-sm font-semibold text-accent-700 hover:underline disabled:opacity-50">
                Try {s.supplier}'s sheet<ArrowRight className="h-4 w-4" /></button>
              <div className="text-xs text-ink-mute">{s.description}. Synthetic.</div>
            </div>
          ))}
          {list && list.imports.length > 0 && (
            <div>
              <div className="text-xs font-semibold uppercase tracking-wide text-ink-mute">Imports · {list.imports.length}</div>
              <ul className="mt-2 space-y-0.5">
                {list.imports.map((m) => (
                  <li key={m.id}>
                    <button onClick={() => select(m.id)} className={cn("w-full rounded-xl px-3 py-2 text-left", selected === m.id ? "bg-accent-700 text-white" : "hover:bg-paper")}>
                      <div className="flex items-center justify-between gap-2"><span className="truncate text-[15px] font-medium">{m.supplier}</span>{selected !== m.id && <StatusPill status={m.status} />}</div>
                      <div className={cn("text-xs", selected === m.id ? "text-white/75" : "text-ink-mute")}>{when(m.uploaded_at)} · {(m.summary as unknown as { tours: number }).tours} tours</div>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </aside>
        <div className="min-w-0">
          {err && <div className="mb-4 rounded-xl border border-danger-500/30 bg-danger-50 px-4 py-3 text-sm text-danger-700">{err}</div>}
          {busy && <div className="mb-4 flex items-center gap-2 text-ink-mute"><Loader2 className="h-4 w-4 animate-spin" />Reading the sheet and matching every tour…</div>}
          {selected ? <Detail key={selected} id={selected} onChange={refresh} /> : list && (
            <div className="rounded-3xl border border-paper-line bg-paper p-8 text-[15px] text-ink-soft">
              <h2 className="text-2xl text-ink">How it works</h2>
              <ol className="mt-4 space-y-3">
                <li><b className="text-ink">1. Drop in a sightseeing sheet.</b> Any column names: “Tour Name”, “Product”, “Adult Net (AED)”, “Pickup”, “Start Time”…</li>
                <li><b className="text-ink">2. Check the matches.</b> Same attraction and the same inclusions → the same product. If a row fits more than one product, or names no known attraction, a person picks.</li>
                <li><b className="text-ink">3. Add to the catalogue.</b> The supplier's price shows on that product in Tours.</li>
              </ol>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function Detail({ id, onChange }: { id: string; onChange: () => void }) {
  const [v, setV] = useState<TourImportView | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "review" | "matched" | "new">("all");
  const load = useCallback(async () => { try { setV(await getJSON(`/api/tour-imports/${id}`)); } catch (e) { setErr((e as Error).message); } }, [id]);
  useEffect(() => { load(); }, [load]);
  const act = async (a: string) => { setBusy(a); try { setV(await post(`/api/tour-imports/${id}/${a}`)); onChange(); } catch (e) { setErr((e as Error).message); } finally { setBusy(null); } };
  const decide = async (row_id: string, value: string) => { try { setV(await post(`/api/tour-imports/${id}/decide`, { row_id, value })); } catch (e) { setErr((e as Error).message); } };
  const undo = async (audit: string) => { await post(`/api/tour-imports/decisions/undo/${audit}`); load(); };
  if (err) return <ErrorState error={err} onRetry={load} />;
  if (!v) return <Loading what="Opening the import" />;
  const shown = v.tours.filter((t) => filter === "all" || t.status === filter);
  return (
    <div className="space-y-5">
      <section className="rounded-3xl border border-paper-line bg-paper p-6 shadow-card">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2"><StatusPill status={v.status} /><span className="text-xs text-ink-mute">uploaded {when(v.uploaded_at)}</span></div>
            <h2 className="mt-2 truncate text-[28px] leading-tight text-ink">{v.supplier}</h2>
            <div className="truncate text-sm text-ink-mute">{v.file}</div>
          </div>
          <div className="flex flex-wrap items-center gap-1">
            {v.status === "draft" && <button onClick={() => act("apply")} disabled={!!busy} className="flex items-center gap-2 rounded-full bg-accent-700 px-5 py-2 font-semibold text-white hover:bg-accent-900 disabled:opacity-60">
              {busy === "apply" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Check className="h-4 w-4" />}Add to catalogue</button>}
            {v.status === "applied" && <button onClick={() => act("remove")} className="flex items-center gap-1.5 rounded-full px-3 py-2 text-sm font-medium text-ink-soft hover:bg-paper-warm"><Trash2 className="h-4 w-4" />Remove</button>}
            {v.status === "removed" && <button onClick={() => act("restore")} className="flex items-center gap-1.5 rounded-full border border-paper-line px-3 py-2 text-sm font-medium text-ink-soft"><RotateCcw className="h-4 w-4" />Restore as draft</button>}
            <Tip content="Read the stored file again against today's Tours catalogue">
              <button onClick={() => act("recheck")} className="flex items-center gap-1.5 rounded-full px-3 py-2 text-sm font-medium text-ink-soft hover:bg-paper-warm"><RefreshCw className={cn("h-4 w-4", busy === "recheck" && "animate-spin")} />Re-check</button></Tip>
            <a href={`/api/tour-imports/${id}/source`} className="flex items-center gap-1.5 rounded-full px-3 py-2 text-sm font-medium text-ink-soft hover:bg-paper-warm"><Download className="h-4 w-4" />Original</a>
          </div>
        </div>
        {v.sheet && <div className="mt-3 flex flex-wrap gap-1.5 text-xs">
          <span className="rounded-full bg-sky-100 px-2.5 py-1 font-medium text-accent-700">{v.currency ?? "currency not stated"}</span>
          {Object.entries(v.sheet.columns).map(([f, h]) => <span key={f} className="rounded-full border border-paper-line px-2.5 py-1 text-ink-soft">“{h}” → {f.replace("_", " ")}</span>)}
        </div>}
        <div className="mt-5 grid grid-cols-2 gap-4 border-t border-paper-line pt-5 md:grid-cols-4">
          <Stat label="Tours read" value={v.tours.length} />
          <Stat label="Matched to a product" value={v.counts.matched} tone="text-ok-700" />
          <Stat label="New products" value={v.counts.new} />
          <Stat label="For a person" value={v.counts.review} tone={v.counts.review ? "text-warn-500" : "text-ok-700"} />
        </div>
        {v.conditions.length > 0 && <div className="mt-4"><Terms conditions={v.conditions} /></div>}
        {v.status === "draft" && <div className="mt-4 text-sm text-ink-mute">A draft: nothing shows in Tours yet. Check the matches, then <b className="text-ink">Add to catalogue</b>.</div>}
      </section>
      <div className="flex flex-wrap gap-2">
        {([["all", "All tours", v.tours.length], ["review", "Needs a person", v.counts.review], ["matched", "Matched", v.counts.matched], ["new", "New", v.counts.new]] as const).map(([k, l, n]) => (
          <button key={k} onClick={() => setFilter(k)} className={cn("rounded-full border px-3.5 py-1.5 text-sm", filter === k ? "border-accent-700 bg-accent-700 text-white" : "border-paper-line bg-paper text-ink-soft hover:border-accent-500")}>
            {l} <span className="opacity-70">{n}</span></button>))}
      </div>
      <ul className="space-y-3">
        {shown.map((t) => <TourRow key={t.id} t={t} currency={v.currency} onDecide={decide} onUndo={undo} />)}
        {!shown.length && <li className="rounded-2xl bg-paper px-5 py-6 text-ink-mute">Nothing here.</li>}
      </ul>
    </div>
  );
}

function Stat({ label, value, tone = "text-ink" }: { label: string; value: number; tone?: string }) {
  return <div><div className="text-xs text-ink-mute">{label}</div><div className={cn("font-display text-3xl font-semibold tabular-nums", tone)}>{value}</div></div>;
}

function TourRow({ t, currency, onDecide, onUndo }: { t: TourImportRow; currency: string | null; onDecide: (row: string, value: string) => void; onUndo: (audit: string) => void }) {
  const tone = t.status === "matched" ? "bg-ok-50 text-ok-700" : t.status === "new" ? "bg-sky-100 text-accent-700" : "bg-warn-50 text-warn-500";
  const chips = [...new Set(DNA_SHOW.filter((k) => t.dna[k] && DNA_HIDE[k] !== t.dna[k]).map((k) => t.dna[k]))];
  return (
    <li className="rounded-2xl border border-paper-line bg-paper p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[16px] font-semibold text-ink">{t.title}</div>
          <div className="text-sm text-ink-mute">{t.attraction ?? "Attraction not recognised"}{t.code ? ` · ${t.code}` : ""}</div>
        </div>
        <div className="text-right">
          <div className="font-display text-xl font-semibold tabular-nums">{money(t.price, t.currency ?? currency)}</div>
          {t.child_price != null && <div className="text-xs text-ink-mute">child {money(t.child_price, t.currency ?? currency)}</div>}
        </div>
      </div>
      {chips.length > 0 && <div className="mt-2 flex flex-wrap gap-1">{chips.map((c) => <span key={c} className="rounded-full bg-sand-100 px-2 py-0.5 text-xs text-ink-soft">{c}</span>)}</div>}
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        <span className={cn("rounded-full px-2.5 py-0.5 text-xs font-semibold", tone)}>{t.status === "matched" ? "Matched" : t.status === "new" ? "New product" : "Needs a person"}</span>
        {t.status === "matched" && t.variant_id && <Link to={`/things-to-do?product=${t.variant_id}`} className="font-medium text-accent-700 hover:underline">{t.variant_name}</Link>}
        <span className="text-ink-mute">{t.why}</span>
        {t.decided && t.audit_id && <button onClick={() => onUndo(t.audit_id!)} className="ml-auto flex items-center gap-1 text-xs text-ink-mute hover:text-ink"><Undo2 className="h-3.5 w-3.5" />Undo</button>}
      </div>
      {t.status === "review" && (
        <div className="mt-3 flex flex-wrap gap-2">
          {t.candidates.map((c) => (
            <button key={c.variant_id} onClick={() => onDecide(t.id, c.variant_id)} className="rounded-full border border-accent-700 px-3 py-1 text-sm font-medium text-accent-700 hover:bg-accent-50">
              It's {c.name}</button>))}
          <button onClick={() => onDecide(t.id, "new")} className="rounded-full border border-paper-line px-3 py-1 text-sm text-ink-soft hover:border-accent-500">A new product</button>
        </div>
      )}
    </li>
  );
}
