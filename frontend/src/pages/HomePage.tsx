import { ArrowRight, BedDouble, Check, FileSpreadsheet, Loader2, Sparkles, MapPin, Upload } from "lucide-react";
import { motion, useReducedMotion } from "framer-motion";
import { useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { CatalogueSummary, ReviewItem } from "@/contracts";
import { useApi } from "@/lib/api";
import { SUPPLIER_COLOR, cn } from "@/components/ui";
import { useCity } from "@/lib/useCity";
import { importAny, importPath } from "@/pages/ImportPage";

/** How six suppliers write one hotel: typos, short forms, a selling point in the name, room words mixed in.
 *  Illustrative, in the style of the supplier feeds and sheets (the feeds hold "MARRIOTT MARQUIS DUBAI CEREK" and "DXB CREEK"). */
const SPELLINGS: [string, string][] = [
  ["Kestrel", "MARRIOTT MARQUIS DUBAI CEREK"],
  ["Mynah", "Marriott Cerek Dubai"],
  ["Heron", "Marriott Dubai with pool"],
  ["Bulbul", "MRQS DXB CRK HTL"],
  ["Hornbill", "marriot marquis creek (room only)"],
  ["Sunbird", "Marriott Marquis, Deira Creekside"],
];
const ROW = 46;             // px per spelling row
const H = ROW * SPELLINGS.length;

/** Home: what Canon does, shown with real data, then where to start. */
export default function HomePage() {
  const s = useApi<CatalogueSummary>("/api/catalogue/summary");
  const twins = useApi<ReviewItem[]>("/api/review/queue");
  const d = s.status === "ready" ? s.data : null;
  const waiting = (d?.waiting ?? 0) + (twins.status === "ready" ? twins.data.length : 0);
  return (
    <div>
      <section className="relative overflow-hidden bg-accent-700 text-white">
        <div aria-hidden className="pointer-events-none absolute -bottom-48 left-1/4 h-[420px] w-[520px] rounded-full bg-accent-500/50 blur-3xl" />
        <div aria-hidden className="absolute inset-x-0 bottom-0 h-1 bg-gradient-to-r from-sun-500 via-[#c2577a] to-[#3b8a8c]" />
        <div className="relative mx-auto grid max-w-[1180px] grid-cols-1 items-center gap-12 px-8 py-16 lg:grid-cols-[minmax(0,1fr)_auto] lg:py-20">
          <div>
            <h1 className="max-w-[560px] text-[42px] leading-[1.05] text-white md:text-[50px]">Every supplier sheet, one clean catalogue.</h1>
            <p className="mt-5 max-w-[520px] text-lg leading-relaxed text-accent-100">
              Suppliers name the same hotel, room and tour a dozen ways. Canon reads their sheets, files every spelling under one product,
              and asks a person only when it isn't sure.
            </p>
          </div>
          <Fold />
        </div>
      </section>

      <div className="mx-auto max-w-[1180px] px-8 pb-14">
        <GetStarted sheets={d?.imports.applied ?? 0} />

        <div className="mt-10 grid grid-cols-2 gap-x-8 gap-y-6 md:grid-cols-4">
          <Stat colour="#163a6b" value={d ? (d.inventory_hotels + d.imported_hotels).toLocaleString("en-IN") : "…"} label="hotels in the catalogue"
            sub={d ? `${d.imported_hotels} added from sheets` : ""} />
          <Stat colour="#3b8a8c" value={d ? d.listings.toLocaleString("en-IN") : "…"} label="supplier listings merged" sub="into one card per hotel" />
          <Stat colour="#e07b2e" value={d ? d.sheet_rates.toLocaleString("en-IN") : "…"} label="contracted rates from sheets"
            sub={d ? `from ${d.imports.applied} sheet${d.imports.applied === 1 ? "" : "s"}` : ""} />
          <Stat colour={waiting ? "#c2577a" : "#2f7d4f"} value={d ? `${waiting}` : "…"} label="waiting for a person" sub="under More, Check matches" />
        </div>
      </div>
    </div>
  );
}

/** The one moving thing on the page: six spellings fold into one catalogue hotel, once, on load. */
function Fold() {
  const still = useReducedMotion();
  const mid = H / 2;
  return (
    <div className="hidden items-center md:flex">
      <ul className="w-[290px] shrink-0 space-y-[10px]" style={{ height: H }}>
        {SPELLINGS.map(([sup, name], i) => (
          <motion.li key={sup} initial={still ? false : { opacity: 0, x: -12 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.08 * i, duration: 0.35 }}
            className="flex h-9 items-center gap-2 rounded-full bg-white/10 px-3 text-[13px] ring-1 ring-white/15" title={`${sup}'s spelling`}>
            <span className="h-2.5 w-2.5 shrink-0 rounded-full ring-2 ring-white/70" style={{ background: SUPPLIER_COLOR[sup] }} />
            <span className="whitespace-nowrap text-white/90">{name}</span>
          </motion.li>
        ))}
      </ul>
      <svg width="80" height={H} viewBox={`0 0 80 ${H}`} className="shrink-0" aria-hidden>
        {SPELLINGS.map(([sup], i) => {
          const y = 18 + i * ROW;
          return (
            <motion.path key={sup} d={`M0 ${y} C 45 ${y}, 35 ${mid}, 80 ${mid}`} fill="none" stroke={SUPPLIER_COLOR[sup]} strokeWidth="2" strokeLinecap="round"
              initial={still ? false : { pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ delay: 0.5 + 0.06 * i, duration: 0.6, ease: "easeOut" }} />
          );
        })}
      </svg>
      <motion.div initial={still ? false : { opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: 1.2, duration: 0.4 }}
        className="w-[210px] shrink-0 rounded-2xl bg-white p-4 text-ink shadow-lift ring-4 ring-sun-500">
        <div className="text-[13px] text-ink-mute">In the catalogue</div>
        <div className="mt-0.5 font-display text-[22px] font-semibold leading-tight text-accent-700">Marriott Marquis Dubai Creek</div>
        <div className="mt-3 flex -space-x-1">
          {SPELLINGS.map(([sup]) => <span key={sup} className="h-5 w-5 rounded-full ring-2 ring-white" style={{ background: SUPPLIER_COLOR[sup] }} title={sup} />)}
        </div>
        <div className="mt-1.5 text-[13px] text-ink-soft">6 suppliers, one hotel</div>
      </motion.div>
    </div>
  );
}

/** First steps, in order: pick a city, drop any supplier sheet, then sell from the three pages (they all follow the city). */
function GetStarted({ sheets }: { sheets: number }) {
  const { city, name, cities, setCity } = useCity();
  const nav = useNavigate();
  const input = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const upload = async (f: File) => {
    setBusy(true); setErr(null);
    try { nav(importPath(await importAny(f, ""))); } catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  return (
    <section aria-label="Get started" className="relative -mt-8 grid grid-cols-1 gap-4 rounded-3xl bg-paper p-5 shadow-lift ring-1 ring-black/5 lg:grid-cols-[1fr_1.25fr_1fr]">
      <Step n={1} title="Pick a city" done>
        <div className="mt-3 grid grid-cols-2 gap-2">
          {cities.map((c) => (
            <button key={c.id} onClick={() => setCity(c.id)} aria-pressed={c.id === city}
              className={cn("rounded-2xl px-3 py-3 text-left ring-1 transition-colors",
                c.id === city ? "bg-accent-700 text-white ring-accent-700" : "bg-paper-warm text-ink ring-paper-line hover:ring-accent-500")}>
              <span className={cn("block text-xs font-bold", c.id === city ? "text-sun-300" : "text-ink-mute")}>{c.airport}</span>
              <span className="block font-display text-lg font-semibold leading-tight">{c.name}</span>
              <span className={cn("block text-xs", c.id === city ? "text-white/75" : "text-ink-mute")}>{c.country}</span>
            </button>
          ))}
        </div>
        <p className="mt-2 text-xs text-ink-mute">Hotels, sightseeing and bundles all switch with it.</p>
      </Step>

      <Step n={2} title="Drop a supplier sheet" done={sheets > 0}>
        <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); const f = e.dataTransfer.files[0]; if (f) upload(f); }}
          className={cn("mt-3 rounded-2xl border-2 border-dashed px-4 py-4 transition-colors", drag ? "border-sun-500 bg-sun-50" : "border-paper-line")}>
          <div className="flex items-start gap-3">
            <FileSpreadsheet className="h-8 w-8 shrink-0 text-accent-500" />
            <p className="text-sm leading-snug text-ink-soft">Hotel rates or sightseeing, CSV or Excel, any layout. Canon tells which from the headers; one sheet can cover several cities.</p>
          </div>
          <input ref={input} type="file" accept=".csv,.xlsx,.xlsm,.txt" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
          <button onClick={() => input.current?.click()} disabled={busy}
            className="mt-3 inline-flex items-center gap-2 rounded-full bg-accent-700 px-4 py-2 text-sm font-semibold text-white hover:bg-accent-900 disabled:opacity-60">
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}{busy ? "Reading the sheet…" : "Choose a file"}</button>
        </div>
        {err ? <p className="mt-2 text-xs text-danger-700">{err}</p>
          : <p className="mt-2 text-xs text-ink-mute">No sheet to hand? <Link to="/import/hotels" className="font-medium text-accent-700 hover:underline">Try a sample</Link>. {sheets > 0 && `${sheets} sheet${sheets === 1 ? "" : "s"} imported so far.`}</p>}
      </Step>

      <Step n={3} title={`Sell in ${name}`}>
        <div className="mt-3 space-y-1.5">
          {([["/hotels", "Hotels", "every supplier's rooms on one card", BedDouble],
             ["/things-to-do", "Sightseeing", "ranked by what agents book", MapPin],
             ["/intelligence", "Intelligence", "ask about suppliers, rates and sheets, answered from Canon's data", Sparkles]] as const).map(([to, label, sub, Icon]) => (
            <Link key={to} to={to} className="group flex items-center gap-3 rounded-xl px-2 py-2 hover:bg-paper-warm">
              <Icon className="h-5 w-5 shrink-0 text-accent-700" />
              <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-ink">{label}</span><span className="block truncate text-xs text-ink-mute">{sub}</span></span>
              <ArrowRight className="h-4 w-4 text-ink-mute transition-transform group-hover:translate-x-0.5 group-hover:text-ink" />
            </Link>
          ))}
        </div>
      </Step>
    </section>
  );
}

function Step({ n, title, done, children }: { n: number; title: string; done?: boolean; children: ReactNode }) {
  return (
    <div className="min-w-0 rounded-2xl p-2">
      <div className="flex items-center gap-2.5">
        <span className={cn("flex h-7 w-7 items-center justify-center rounded-full text-sm font-bold", done ? "bg-ok-700 text-white" : "bg-sun-500 text-white")}>
          {done ? <Check className="h-4 w-4" /> : n}</span>
        <h2 className="text-lg font-semibold text-ink">{title}</h2>
      </div>
      {children}
    </div>
  );
}

function Stat({ value, label, sub, colour }: { value: string; label: string; sub?: string; colour: string }) {
  return (
    <div className="border-l-4 pl-4" style={{ borderColor: colour }}>
      <div className="font-display text-[34px] font-semibold leading-none tabular-nums" style={{ color: colour }}>{value}</div>
      <div className="mt-1.5 text-sm font-medium text-ink">{label}</div>
      {sub && <div className="text-xs text-ink-mute">{sub}</div>}
    </div>
  );
}
