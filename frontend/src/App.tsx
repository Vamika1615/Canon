import { ChevronDown, Info } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useApi } from "@/lib/api";
import { Presenter } from "@/lib/presenter";
import type { Meta } from "@/contracts";
import { Tip, cn } from "@/components/ui";
import HomePage from "@/pages/HomePage";
import HotelsPage from "@/pages/HotelsPage";
import HotelDetailPage from "@/pages/HotelDetailPage";
import SightseeingPage from "@/pages/SightseeingPage";
import ThingsToDoPage from "@/pages/ThingsToDoPage";
import { ApprovalsPage } from "@/pages/OpsPage";
import SimulatorPage from "@/pages/SimulatorPage";
import SuppliersPage from "@/pages/SuppliersPage";
import LabelPage from "@/pages/LabelPage";
import RemixStudioPage from "@/pages/RemixStudioPage";
import GapsPage from "@/pages/GapsPage";
import ImportPage from "@/pages/ImportPage";
import CatalogueHotelPage from "@/pages/CatalogueHotelPage";
import ReviewPage from "@/pages/ReviewPage";
import ResultsPage from "@/pages/ResultsPage";
import { Empty } from "@/components/States";

/** Five places, one bar. Everything else sits under "More" so the demo path stays clean. */
export const NAV = [
  { to: "/import", label: "Import" },
  { to: "/hotels", label: "Hotels", also: ["/catalogue/hotels"] },
  { to: "/things-to-do", label: "Tours", also: [] },
  { to: "/catalogue/review", label: "Review" },
  { to: "/results", label: "Results" },
] as const;

export const MORE = [
  { to: "/sightseeing", label: "Tour listings by supplier" },
  { to: "/suppliers", label: "Supplier reliability" },
  { to: "/remix", label: "Bundles" },
  { to: "/remix/gaps", label: "New products" },
  { to: "/bundles/approvals", label: "Bundle approvals" },
  { to: "/simulator", label: "Business case" },
] as const;

/** Old addresses keep working. */
function OpsRedirect() {
  const loc = useLocation();
  return <Navigate to={loc.search.includes("tab=twin") ? "/catalogue/review?tab=listings" : "/bundles/approvals"} replace />;
}

/** Canon's mark: many lines folded into one. */
export function CanonMark({ className = "h-7 w-7" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <rect x="3" y="6" width="11" height="3" rx="1.5" fill="#e07b2e" opacity=".55" />
      <rect x="3" y="14.5" width="11" height="3" rx="1.5" fill="#e07b2e" opacity=".75" />
      <rect x="3" y="23" width="11" height="3" rx="1.5" fill="#e07b2e" />
      <path d="M15 7.5 C21 7.5 20 16 25 16 M15 16 H25 M15 24.5 C21 24.5 20 16 25 16" stroke="#163a6b" strokeWidth="1.8" fill="none" strokeLinecap="round" />
      <circle cx="26.5" cy="16" r="3" fill="#163a6b" />
    </svg>
  );
}

/** A small sun: the old brand mark (kept for the bundle pages' accents). */
export function SunMark({ className = "h-7 w-7" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <circle cx="16" cy="16" r="6" fill="#e07b2e" />
      {Array.from({ length: 12 }).map((_, i) => {
        const a = (i * Math.PI) / 6, r1 = 9.5, r2 = i % 2 ? 12.5 : 14.5;
        return <line key={i} x1={16 + r1 * Math.cos(a)} y1={16 + r1 * Math.sin(a)} x2={16 + r2 * Math.cos(a)} y2={16 + r2 * Math.sin(a)}
          stroke="#e07b2e" strokeWidth="1.6" strokeLinecap="round" />;
      })}
    </svg>
  );
}

/** One quiet badge instead of three: the details are one hover away. */
function DataBadge() {
  const meta = useApi<Meta>("/api/meta");
  if (meta.status !== "ready") return null;
  const m = meta.data;
  return (
    <Tip side="bottom" className="ml-auto" content={<div className="space-y-1">
      <div><b>{m.city} · prices in {m.currency}</b></div>
      {Object.entries(m.sources ?? {}).map(([k, v]) => <div key={k}><b className="capitalize">{k.replace("_", " ")}:</b> {v}</div>)}
      <div><b>LLM:</b> {m.mode.llm ? `on (${m.mode.llm_model})` : "off. Rules decide; anything uncertain goes to a person."}</div>
    </div>}>
      <span className="flex cursor-help items-center gap-1.5 rounded-full border border-paper-line px-3 py-1 text-xs font-medium text-ink-mute">
        <Info className="h-3.5 w-3.5" />{m.city} · synthetic suppliers
      </span>
    </Tip>
  );
}

function MoreMenu() {
  const [open, setOpen] = useState(false);
  const loc = useLocation();
  useEffect(() => setOpen(false), [loc.pathname]);
  const here = MORE.some((m) => loc.pathname === m.to || loc.pathname.startsWith(m.to + "/"));
  return (
    <div className="relative flex items-center" onMouseLeave={() => setOpen(false)}>
      <button onClick={() => setOpen(true)} onMouseEnter={() => setOpen(true)} aria-expanded={open}
        className={cn("flex items-center gap-1 px-3 py-2 text-[15px] font-medium transition-colors", here ? "text-ink" : "text-ink-mute hover:text-ink")}>
        More<ChevronDown className="h-4 w-4" />
      </button>
      {open && (
        <div className="absolute left-0 top-full z-50 w-60 rounded-2xl border border-paper-line bg-paper p-1.5 shadow-lift">
          {MORE.map((m) => (
            <Link key={m.to} to={m.to} className="block rounded-xl px-3 py-2 text-sm text-ink-soft hover:bg-sand-100 hover:text-ink">{m.label}</Link>
          ))}
        </div>
      )}
    </div>
  );
}

export default function App() {
  const loc = useLocation();
  return (
    <div className="flex h-full flex-col">
      <header className="sticky top-0 z-40 border-b border-paper-line bg-paper/90 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-[1400px] items-center gap-8 px-8">
          <NavLink to="/" className="flex items-center gap-2" title="Canon: one clean catalogue from every supplier sheet">
            <CanonMark className="h-6 w-6" />
            <span className="font-display text-[22px] font-semibold leading-none tracking-tight text-accent-700">Canon</span>
          </NavLink>
          <nav className="flex h-full items-stretch gap-1">
            {NAV.map((n) => {
              const on = loc.pathname === n.to || loc.pathname.startsWith(n.to + "/") || ("also" in n && n.also.some((p: string) => loc.pathname.startsWith(p)));
              return (
                <Link key={n.to} to={n.to} className={cn("relative flex items-center px-3 text-[15px] font-medium transition-colors",
                  on ? "text-ink" : "text-ink-mute hover:text-ink")}>
                  {n.label}
                  {on && <span className="absolute inset-x-3 -bottom-px h-0.5 rounded-full bg-sun-500" />}
                </Link>
              );
            })}
            <MoreMenu />
          </nav>
          <DataBadge />
        </div>
      </header>
      <main className="flex-1">
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/import" element={<ImportPage />} />
          <Route path="/catalogue" element={<Navigate to="/hotels" replace />} />
          <Route path="/catalogue/hotels/:id" element={<CatalogueHotelPage />} />
          <Route path="/catalogue/review" element={<ReviewPage />} />
          <Route path="/hotels" element={<HotelsPage />} />
          <Route path="/hotels/:id" element={<HotelDetailPage />} />
          <Route path="/sightseeing" element={<SightseeingPage />} />
          <Route path="/things-to-do" element={<ThingsToDoPage />} />
          <Route path="/remix" element={<RemixStudioPage />} />
          <Route path="/remix/gaps" element={<GapsPage />} />
          <Route path="/bundles/approvals" element={<ApprovalsPage />} />
          <Route path="/suppliers" element={<SuppliersPage />} />
          <Route path="/simulator" element={<SimulatorPage />} />
          <Route path="/results" element={<ResultsPage />} />
          <Route path="/label" element={<LabelPage />} />
          <Route path="/sheets" element={<Navigate to="/import" replace />} />
          <Route path="/ops" element={<OpsRedirect />} />
          <Route path="*" element={<Empty title="Page not found" />} />
        </Routes>
        <footer className="mx-auto max-w-[1400px] px-8 pb-8 pt-10 text-xs text-ink-mute">
          Canon · TBO Track 2 · suppliers and their data are synthetic · photos Wikimedia Commons · map © OpenStreetMap contributors
        </footer>
      </main>
      <Presenter />
    </div>
  );
}
