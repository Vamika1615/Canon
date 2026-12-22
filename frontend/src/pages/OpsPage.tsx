import { AnimatePresence, motion } from "framer-motion";
import { Flame, ShieldAlert, Undo2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ReviewAck, ReviewItem, ReviewSide } from "@/contracts";
import { getJSON } from "@/lib/api";
import { Empty, ErrorState, Loading } from "@/components/States";
import { Illustrative, SupplierBadge, cn } from "@/components/ui";
import { PageHeader } from "@/components/PageHeader";
import { RemixApprovals } from "@/components/RemixApprovals";

type Audit = { audit_id: string; pair_id: string; label: string; reviewer: string; truth: string; correct: boolean | null; undone?: boolean };
const LABEL = { S: "SAME", V: "VARIANT", D: "DIFFERENT", N: "NOT SURE" } as const;
const ROUTE = { gray_zone: "Gray zone: below the auto-merge bar", llm_unsure: "LLM unsure", constraint_block: "Blocked by a never-merge rule" };

/** Pairs of supplier listings the matcher was not sure about (Catalogue, Uncertain matches). */
export function TwinQueue({ embedded = false, compact = false }: { embedded?: boolean; compact?: boolean }) {
  const [queue, setQueue] = useState<ReviewItem[] | null>(null);
  const [audit, setAudit] = useState<Audit[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [ack, setAck] = useState<(ReviewAck & { label: keyof typeof LABEL; item: ReviewItem }) | null>(null);
  const [streak, setStreak] = useState(0);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [q, a] = await Promise.all([getJSON<ReviewItem[]>("/api/review/queue"), getJSON<Audit[]>("/api/review/audit")]);
      setQueue(q); setAudit(a); setErr(null);
    } catch (e) { setErr((e as Error).message); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const current = queue?.[0];
  const label = useCallback(async (l: keyof typeof LABEL) => {
    if (!current || busy || ack) return;
    setBusy(true);
    try {
      const r = await fetch(`/api/review/${current.pair_id}/label`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ label: l, reviewer: "ops" }) });
      const a: ReviewAck = await r.json();
      setAck({ ...a, label: l, item: current }); setStreak(a.streak);
      setAudit(await getJSON<Audit[]>("/api/review/audit"));
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }, [current, busy, ack]);
  const next = useCallback(async () => { setAck(null); await load(); }, [load]);
  const undo = useCallback(async () => {
    const last = audit.find((a) => !a.undone);
    if (!last) return;
    await fetch(`/api/review/undo/${last.audit_id}`, { method: "POST" });
    setAck(null); await load();
  }, [audit, load]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const k = e.key.toUpperCase();
      if (ack && (k === "ENTER" || k === "S" || k === "V" || k === "D" || k === "N" || k === " ")) { e.preventDefault(); next(); return; }
      if (k === "S" || k === "V" || k === "D" || k === "N") label(k);
      if (k === "U") undo();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [label, next, undo, ack]);

  if (err) return <ErrorState error={err} onRetry={load} />;
  if (!queue) return <Loading what="Loading the review queue" />;
  const item = ack?.item ?? current;

  return (
    <div className={cn("grid grid-cols-1 gap-8", !compact && "xl:grid-cols-[1fr_320px]", !embedded && "mx-auto max-w-[1400px] px-8 pb-20 pt-8")}>
      <div>
        {compact ? (
          <div className="flex items-baseline justify-between gap-3">
            <div className="text-[17px] font-semibold text-ink">Are these two listings the same hotel?</div>
            <div className="shrink-0 text-sm text-ink-mute"><b className="text-ink">{queue.length}</b> waiting</div>
          </div>
        ) : <PageHeader title={embedded ? "Are these two listings the same hotel?" : "Are these the same?"}
          subtitle={<>The matcher wasn't sure enough to merge these, so a person decides. Your answer is used by the next build. Keys: S same · V variant · D different · N not sure · U undo.</>}
          right={<div className="text-sm text-ink-mute"><b className="text-ink">{queue.length}</b> waiting{streak > 1 && <> · <Flame className="inline h-4 w-4 text-sun-500" />{streak} in a row</>}</div>} />}

        {!item ? (
          <Empty title="Queue is empty">Every uncertain pair has a human label. Press U to undo the last one.</Empty>
        ) : (
          <div className="mt-5">
            <div className="flex flex-wrap items-center gap-2 text-[15px] text-ink-soft">
              <span className="rounded-full bg-sky-100 px-2.5 py-0.5 text-xs font-semibold capitalize text-accent-700">{item.entity_type}</span>
              The model leans <b>{item.model_relation}</b> (p {item.model_p.toFixed(2)}) <span className="text-ink-mute">· {ROUTE[item.routed_by]}</span>
            </div>
            <div className={cn("mt-4 grid gap-4", compact ? "grid-cols-1" : "grid-cols-2")}>
              <Side s={item.left} other={item.right} compact={compact} />
              <Side s={item.right} other={item.left} compact={compact} />
            </div>
            {item.evidence && (item.evidence.for?.length || item.evidence.against?.length || item.evidence.missing?.length) ? (
              <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
                {([["for", "Says same", "border-ok-500/40 bg-ok-50/50 text-ok-700"], ["against", "Says different", "border-danger-500/40 bg-danger-50/50 text-danger-700"],
                   ["missing", "Can't tell", "border-paper-line bg-paper-warm text-ink-soft"]] as const).map(([k, title, cls]) => (
                  <div key={k} className={cn("rounded-xl border p-3", cls)}>
                    <div className="text-xs font-semibold uppercase tracking-wide">{title}</div>
                    <ul className="mt-1 space-y-0.5 text-sm text-ink">{(item.evidence?.[k] ?? []).length ? item.evidence![k]!.map((r) => <li key={r}>{r}</li>) : <li className="text-ink-mute">nothing</li>}</ul>
                  </div>
                ))}
              </div>
            ) : null}
            <ul className="mt-3 space-y-1 text-[15px] text-ink-soft">{item.reasons.map((r) => <li key={r}>• {r}</li>)}</ul>

            <AnimatePresence mode="wait">
              {ack ? (
                <motion.div key="ack" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
                  className={cn("mt-5 rounded-xl p-5", ack.label === "N" ? "bg-paper-warm" : !ack.model_was_right ? "bg-danger-50" : "bg-ok-50")}>
                  <div className="text-xl font-bold">
                    {ack.label === "N" ? <>Parked: not enough information. The two stay separate.</>
                      : <>You said {LABEL[ack.label]} · generator label {ack.truth}{LABEL[ack.label] === ack.truth ? " ✓" : " ✗"}</>}
                  </div>
                  {ack.label === "N" && <div className="mt-1 text-sm text-ink-soft">Nothing is merged and nothing is learned from it. Undo (U) brings it back.</div>}
                  {ack.label !== "N" && !ack.model_was_right && (
                    <div className="mt-1 flex items-center gap-2 text-lg font-semibold text-danger-700">
                      <ShieldAlert className="h-5 w-5" />Model error caught: it leaned {item.model_relation} (p {item.model_p.toFixed(2)}). Precision-first routing stopped a wrong merge, so no wrong booking.
                    </div>
                  )}
                  <div className="mt-2 text-sm text-ink-mute">Label {ack.audit_id} saved: the next build trains on it and treats it as a must-link / cannot-link · reversible (U) · any label key or Enter for the next pair.</div>
                </motion.div>
              ) : (
                <motion.div key="keys" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {(["S", "V", "D", "N"] as const).map((k) => (
                    <button key={k} onClick={() => label(k)} disabled={busy}
                      className={cn("rounded-xl border-2 bg-paper py-3 text-lg font-semibold transition-colors",
                        k === "S" ? "border-ok-500 text-ok-700 hover:bg-ok-50" : k === "V" ? "border-sun-500 text-sun-700 hover:bg-sun-50"
                          : k === "D" ? "border-danger-500 text-danger-700 hover:bg-danger-50" : "border-paper-line text-ink-soft hover:bg-paper-warm")}>
                      <kbd className="mr-2 rounded bg-paper-warm px-2 font-mono">{k}</kbd>{LABEL[k]}
                    </button>
                  ))}
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        )}
      </div>

      {compact ? (
        <button onClick={undo} className="flex items-center gap-1 justify-self-start text-sm font-semibold text-ink-soft hover:text-ink"><Undo2 className="h-4 w-4" />Undo last decision (U)</button>
      ) : <aside className="h-fit rounded-2xl border border-paper-line bg-paper p-4 xl:mt-20">
        <div className="flex items-center justify-between">
          <h2 className="font-sans text-[15px] font-semibold">Your decisions</h2>
          <button onClick={undo} className="flex items-center gap-1 text-sm font-semibold text-ink-soft hover:text-ink"><Undo2 className="h-4 w-4" />Undo (U)</button>
        </div>
        {audit.length === 0 && <div className="mt-3 text-sm text-ink-mute">No labels yet.</div>}
        <a href="/label" className="mt-3 block text-xs text-ink-mute hover:text-ink">Held-out labelling (independent check) →</a>
        <ul className="mt-3 space-y-2 text-sm">
          {audit.map((a) => (
            <li key={a.audit_id} className={cn("rounded-lg border border-paper-line px-3 py-2", a.undone && "opacity-40 line-through")}>
              <div className="flex justify-between"><span className="font-mono">{a.audit_id}</span><span>{a.pair_id}</span></div>
              <div className="text-ink-mute">{a.reviewer} labelled {LABEL[a.label as keyof typeof LABEL]} · generator {a.truth}</div>
            </li>
          ))}
        </ul>
      </aside>}
    </div>
  );
}

function Side({ s, other, compact = false }: { s: ReviewSide; other: ReviewSide; compact?: boolean }) {
  return (
    <div className="rounded-2xl border border-paper-line bg-paper p-4">
      <div className="flex items-start gap-3">
        {s.image && <Illustrative img={s.image} className={cn("shrink-0 rounded-lg", compact ? "h-14 w-20" : "h-20 w-28")} label={false} />}
        <div className="min-w-0">
          <SupplierBadge name={s.supplier} small />
          <div className="mt-1 text-[18px] font-semibold leading-tight text-ink">{s.title}</div>
        </div>
      </div>
      <dl className="mt-3 grid grid-cols-[110px_1fr] gap-y-1.5">
        {Object.entries(s.fields).map(([k, v]) => {
          const diff = other.fields[k] !== undefined && other.fields[k] !== v;
          return (
            <div key={k} className="contents">
              <dt className="text-ink-mute">{k}</dt>
              <dd className={cn("font-medium", diff && "rounded bg-sun-100 px-1")}>{v}</dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
}

/** Bundles: Approvals. Nothing is sold until a person approves it. */
export function ApprovalsPage() {
  return (
    <div className="mx-auto max-w-[1400px] px-8 pb-20 pt-8">
      <PageHeader title="Approve bundles before they're sold"
        subtitle="Every bundle that passes the publish rules waits here. Approve or reject it (A / R for the top one). Every decision is logged and can be undone." />
      <RemixApprovals />
    </div>
  );
}
