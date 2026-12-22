import { Inbox, Maximize2, X } from "lucide-react";
import { motion } from "framer-motion";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getJSON, useApi } from "@/lib/api";
import { cn } from "@/components/ui";
import { SheetQueue } from "@/pages/ReviewPage";
import { TwinQueue } from "@/pages/OpsPage";

/** How many decisions wait for a person (sheets + supplier listings). */
export function useReviewCount() {
  const [n, setN] = useState<number | null>(null);
  const load = useCallback(async () => {
    try {
      const [a, b, c] = await Promise.all([getJSON<unknown[]>("/api/catalogue/pending"), getJSON<unknown[]>("/api/tour-imports/pending"), getJSON<unknown[]>("/api/review/queue")]);
      setN(a.length + b.length + c.length);
    } catch { setN(null); }
  }, []);
  useEffect(() => { load(); }, [load]);
  return { n, reload: load };
}

/** The review inbox as a side panel, like an app's notification tray: open it from any page, decide, close. */
export function ReviewDrawer({ onClose, onChange }: { onClose: () => void; onChange: () => void }) {
  const [tab, setTab] = useState<"sheets" | "listings">("sheets");
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-ink/25" onClick={onClose}>
      <motion.aside initial={{ x: 48, opacity: 0 }} animate={{ x: 0, opacity: 1 }} transition={{ duration: 0.22 }}
        onClick={(e) => e.stopPropagation()} className="flex h-full w-full max-w-[680px] flex-col bg-paper-warm shadow-lift">
        <div className="flex items-center gap-3 border-b border-paper-line bg-paper px-5 py-4">
          <Inbox className="h-5 w-5 text-accent-700" />
          <div className="flex-1">
            <div className="font-display text-xl font-semibold text-ink">Check matches</div>
            <div className="text-xs text-ink-mute">Canon merges listings on its own only when it's sure. These wait for you; every decision can be undone.</div>
          </div>
          <Link to="/catalogue/review" onClick={onClose} title="Open as a full page" className="rounded-full p-2 text-ink-mute hover:bg-paper-warm hover:text-ink"><Maximize2 className="h-4 w-4" /></Link>
          <button onClick={onClose} aria-label="Close" className="rounded-full p-2 text-ink-mute hover:bg-paper-warm hover:text-ink"><X className="h-4 w-4" /></button>
        </div>
        <div className="flex gap-1 border-b border-paper-line bg-paper px-5 py-2 text-sm">
          {([["sheets", "Imported sheets"], ["listings", "Supplier listings"]] as const).map(([k, l]) => (
            <button key={k} onClick={() => setTab(k)} className={cn("rounded-full px-3.5 py-1.5 font-medium", tab === k ? "bg-accent-700 text-white" : "text-ink-soft hover:bg-paper-warm")}>{l}</button>
          ))}
        </div>
        <div className="flex-1 overflow-y-auto p-5">
          <HowItDecides />
          {tab === "sheets" ? <SheetQueue compact onChange={onChange} /> : <TwinQueue embedded compact />}
        </div>
      </motion.aside>
    </div>
  );
}

interface ReviewModel {
  model: string; auto_merge: number; gray_low: number; precision_at_auto: number; recall_at_auto: number; pairs: number;
  decisions: Record<string, number>; signals: { key: string; label: string; share: number }[];
}

/** The model behind this inbox, in one picture: a score from 0 to 1 and the three things that can happen to it. */
function HowItDecides() {
  const m = useApi<ReviewModel>("/api/review/model");
  if (m.status !== "ready") return null;
  const d = m.data;
  const pc = (x: number) => `${Math.round(x * 100)}%`;
  return (
    <details className="mb-4 rounded-2xl border border-paper-line bg-paper px-4 py-3">
      <summary className="cursor-pointer text-sm font-semibold text-ink">How Canon decides what lands here</summary>
      <p className="mt-2 text-sm text-ink-soft">
        A {d.model} compares every two listings that could be the same hotel ({d.pairs.toLocaleString("en-IN")} pairs) and gives a score from 0 to 1.
      </p>
      <div className="mt-3">
        <div className="flex h-7 overflow-hidden rounded-lg text-[11px] font-semibold text-white">
          <div className="flex items-center justify-center bg-ink-mute" style={{ width: pc(d.gray_low) }}>Kept apart</div>
          <div className="flex items-center justify-center bg-sun-500" style={{ width: pc(d.auto_merge - d.gray_low) }}>You decide</div>
          <div className="flex items-center justify-center bg-ok-700" style={{ width: pc(1 - d.auto_merge) }}>Merged</div>
        </div>
        <div className="relative mt-1 h-4 text-[11px] text-ink-mute">
          <span className="absolute left-0">0</span>
          <span className="absolute -translate-x-1/2" style={{ left: pc(d.gray_low) }}>{d.gray_low.toFixed(2)}</span>
          <span className="absolute -translate-x-1/2" style={{ left: pc(d.auto_merge) }}>{d.auto_merge.toFixed(2)}</span>
          <span className="absolute right-0">1</span>
        </div>
      </div>
      <p className="mt-2 text-sm text-ink-soft">
        Above {d.auto_merge.toFixed(2)} it merges on its own: right {pc(d.precision_at_auto)} of the time on hotels it never trained on.
        Between {d.gray_low.toFixed(2)} and {d.auto_merge.toFixed(2)} it isn't sure, so the pair comes here ({d.decisions.gray ?? 0} so far).
        Sheet rows it can't place come here too.
      </p>
      <div className="mt-3 text-xs font-semibold text-ink-soft">What the model leans on most</div>
      <ul className="mt-1.5 space-y-1">
        {d.signals.map((x) => (
          <li key={x.key} className="flex items-center gap-2 text-sm">
            <span className="w-[210px] shrink-0 text-ink-soft">{x.label}</span>
            <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-paper-line"><span className="block h-full rounded-full bg-accent-700" style={{ width: pc(x.share / d.signals[0].share) }} /></span>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-ink-mute">No LLM: a trained model plus fixed rules, and a person for anything uncertain.</p>
    </details>
  );
}
