import { ArrowRight, FileSpreadsheet } from "lucide-react";
import { Link } from "react-router-dom";
import type { CatalogueSummary, ReviewItem } from "@/contracts";
import { useApi } from "@/lib/api";

/** Canon in one sentence, the catalogue's state in four numbers, and where to start. */
export default function HomePage() {
  const s = useApi<CatalogueSummary>("/api/catalogue/summary");
  const twins = useApi<ReviewItem[]>("/api/review/queue");
  const d = s.status === "ready" ? s.data : null;
  const waiting = (d?.waiting ?? 0) + (twins.status === "ready" ? twins.data.length : 0);
  return (
    <div className="mx-auto max-w-[1100px] px-8 pb-12 pt-20">
      <h1 className="mt-3 max-w-[860px] text-[52px] leading-[1.05] text-ink">
        Every supplier sheet, <span className="italic text-accent-700">one clean catalogue.</span>
      </h1>
      <p className="mt-5 max-w-[720px] text-lg leading-relaxed text-ink-soft">
        Canon reads any supplier's rate sheet, merges the same hotel, room and tour across suppliers, and ranks what agents should see first.
      </p>
      <div className="mt-8 flex flex-wrap gap-3">
        <Link to="/import" className="inline-flex items-center gap-2 rounded-full bg-accent-700 px-6 py-3 font-semibold text-white hover:bg-accent-900">
          <FileSpreadsheet className="h-5 w-5" />Import a supplier sheet</Link>
        <Link to="/hotels" className="inline-flex items-center gap-2 rounded-full border border-paper-line bg-paper px-6 py-3 font-semibold text-ink-soft hover:border-accent-500">
          Browse the catalogue<ArrowRight className="h-4 w-4" /></Link>
      </div>

      <div className="mt-12 grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="Hotels in the catalogue" value={d ? (d.inventory_hotels + d.imported_hotels).toLocaleString("en-IN") : "…"} sub={d ? `${d.imported_hotels} added from sheets` : ""} />
        <Stat label="Supplier listings consolidated" value={d ? d.listings.toLocaleString("en-IN") : "…"} sub="duplicates merged into one hotel each" />
        <Stat label="Contracted rates from sheets" value={d ? d.sheet_rates.toLocaleString("en-IN") : "…"} sub={d ? `${d.imports.applied} sheet${d.imports.applied === 1 ? "" : "s"} imported` : ""} />
        <Stat label="Waiting for a person" value={d ? `${waiting}` : "…"} sub="uncertain matches" tone={waiting ? "text-warn-500" : "text-ok-700"} />
      </div>

      <div className="mt-10 flex flex-wrap items-center gap-x-8 gap-y-2 text-[15px] text-ink-soft">
        <span><b className="text-ink">1 ·</b> Import a sheet</span>
        <span><b className="text-ink">2 ·</b> Canon matches hotels, rooms and tours</span>
        <span><b className="text-ink">3 ·</b> A person decides only what's uncertain</span>
        <Link to="/results" className="ml-auto font-medium text-accent-700 hover:underline">See the results →</Link>
      </div>
    </div>
  );
}

function Stat({ label, value, sub, tone = "text-ink" }: { label: string; value: string; sub?: string; tone?: string }) {
  return (
    <div className="rounded-2xl border border-paper-line bg-paper p-5">
      <div className={`font-display text-3xl font-semibold tabular-nums ${tone}`}>{value}</div>
      <div className="mt-1 text-sm font-medium text-ink">{label}</div>
      {sub && <div className="text-xs text-ink-mute">{sub}</div>}
    </div>
  );
}
