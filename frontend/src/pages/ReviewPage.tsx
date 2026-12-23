import { ArrowRight, UserRound } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { PendingItem, ReviewItem, TourImportRow } from "@/contracts";
import { getJSON, useApi } from "@/lib/api";
import { PageHeader } from "@/components/PageHeader";
import { Empty, ErrorState, Loading } from "@/components/States";
import { Segmented, cn } from "@/components/ui";
import { TwinQueue } from "@/pages/OpsPage";

export type TourPending = TourImportRow & { import_id: string; supplier: string; file: string; import_status: string };

const postJSON = (url: string, body: unknown) =>
  fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

/** Everything from imported sheets (hotel and sightseeing) that waits for a person. Used by the page and the side panel. */
export function SheetQueue({ compact = false, onChange, only }: { compact?: boolean; onChange?: () => void; only?: "hotels" | "tours" }) {
  const [items, setItems] = useState<PendingItem[] | null>(null);
  const [tours, setTours] = useState<TourPending[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(async () => {
    try { const [a, b] = await Promise.all([getJSON<PendingItem[]>("/api/catalogue/pending"), getJSON<TourPending[]>("/api/tour-imports/pending")]); setItems(only === "tours" ? [] : a); setTours(only === "hotels" ? [] : b); }
    catch (e) { setErr((e as Error).message); }
  }, [only]);
  useEffect(() => { load(); }, [load]);
  const done = () => { load(); onChange?.(); };
  const decide = async (it: PendingItem, value: string) => { await postJSON(`/api/imports/${it.import_id}/decide`, { sheet_id: it.sheet_id, kind: it.kind, value, room: it.room ?? null }); done(); };
  const decideTour = async (t: TourPending, value: string) => { await postJSON(`/api/tour-imports/${t.import_id}/decide`, { row_id: t.id, value }); done(); };
  if (err) return <ErrorState error={err} onRetry={load} />;
  if (!items || !tours) return <Loading what="Collecting what waits for a person" />;
  if (!items.length && !tours.length) return <Empty title="Nothing waiting">Every {only === "tours" ? "tour" : only === "hotels" ? "hotel and room" : "hotel, room and tour"} in your imported sheets is resolved.</Empty>;
  const card = cn("rounded-2xl border border-paper-line bg-paper", compact ? "p-4" : "p-5");
  const btn = "rounded-full border border-paper-line px-3 py-1 text-sm hover:border-accent-500";
  return (
    <ul className="space-y-3">
      {items.map((it) => (
        <li key={`${it.import_id}|${it.sheet_id}|${it.room ?? ""}`} className={card}>
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="text-xs text-ink-mute">Hotel sheet · {it.supplier} · {it.import_status === "applied" ? "in the catalogue" : "draft"}</div>
              <div className={cn("mt-1 font-semibold text-ink", compact ? "text-[15px]" : "text-[17px]")}>
                {it.kind === "hotel" ? <>Which hotel is <span className="font-mono">“{it.hotel_as_written}”</span>?</>
                  : <>Which room of {it.hotel} is <span className="font-mono">{it.code ? `${it.code} ` : ""}“{it.room}”</span>?</>}
              </div>
              <div className="text-sm text-ink-mute">{it.why}</div>
            </div>
            {!compact && <Link to={`/import/hotels?id=${it.import_id}`} className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold text-accent-700 hover:underline">Open the import<ArrowRight className="h-3.5 w-3.5" /></Link>}
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <UserRound className="h-4 w-4 text-warn-500" />
            {it.kind === "hotel" ? (<>
              {(it.candidates ?? []).map((c) => <button key={c.cluster_id} onClick={() => decide(it, c.cluster_id)} className={btn}>{c.name}</button>)}
              <button onClick={() => decide(it, "new")} className={btn}>A new hotel</button>
            </>) : (<>
              {(it.options ?? []).map((o) => <button key={o.room_id} onClick={() => decide(it, o.room_id)} className={btn}>{o.name}</button>)}
              <button onClick={() => decide(it, "new")} className={btn}>A room type they didn't have</button>
            </>)}
          </div>
        </li>
      ))}
      {tours.map((t) => (
        <li key={`${t.import_id}|${t.id}`} className={card}>
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="text-xs text-ink-mute">Sightseeing sheet · {t.supplier} · {t.import_status === "applied" ? "in the catalogue" : "draft"}</div>
              <div className={cn("mt-1 font-semibold text-ink", compact ? "text-[15px]" : "text-[17px]")}>Which product is <span className="font-mono">“{t.title}”</span>?</div>
              <div className="text-sm text-ink-mute">{t.why}</div>
            </div>
            {!compact && <Link to={`/import/tours?id=${t.import_id}`} className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold text-accent-700 hover:underline">Open the import<ArrowRight className="h-3.5 w-3.5" /></Link>}
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <UserRound className="h-4 w-4 text-warn-500" />
            {t.candidates.map((c) => <button key={c.variant_id} onClick={() => decideTour(t, c.variant_id)} className={btn}>{c.name}</button>)}
            <button onClick={() => decideTour(t, "new")} className={btn}>A new product</button>
          </div>
        </li>
      ))}
    </ul>
  );
}

/** Full-page version of the review side panel. */
export default function ReviewPage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "listings" ? "listings" : "sheets";
  const twins = useApi<ReviewItem[]>("/api/review/queue");
  return (
    <div className="mx-auto max-w-[1400px] px-8 pb-16 pt-8">
      <PageHeader title="Uncertain matches"
        subtitle="Canon decides on its own only when it's sure. Everything else waits here for a person: a decision takes effect at once, and every one can be undone from its import."
        right={<Segmented size="md" value={tab} onChange={(t) => setParams({ tab: t }, { replace: true })}
          options={[{ value: "sheets", label: "From imported sheets" },
                    { value: "listings", label: <>Between supplier listings{twins.status === "ready" ? <span className="opacity-70"> · {twins.data.length}</span> : null}</> }]} />} />
      <div className="mt-6">{tab === "listings" ? <TwinQueue embedded /> : <SheetQueue />}</div>
    </div>
  );
}
