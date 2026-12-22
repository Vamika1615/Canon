import { BedDouble, Landmark, Luggage, MapPin, Search, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getJSON } from "@/lib/api";
import { setCity } from "@/lib/useCity";
import { cn } from "@/components/ui";

interface FindResult {
  query: string;
  intent: { city: string | null; party: string | null; nights: number | null; star: number | null; trip: boolean };
  cities: { id: string; name: string; country: string }[];
  hotels: { id: string; kind: "inventory" | "imported"; name: string; star: number | null; city: string; suppliers: number }[];
  sights: { attraction_id: string; name: string; category: string; city: string; how: "name" | "meaning" }[];
  trip: { city: string; city_name: string; party: string; nights: number; add: string[]; add_names: string[] } | null;
}
const CITY_NAME: Record<string, string> = { dubai: "Dubai", paris: "Paris" };
const PARTY: Record<string, string> = { family: "family", couple: "couple", friends: "friends", solo: "solo traveller" };

type Hit = { key: string; go: () => void };

/** One box for everything: a hotel by name, a city, a sight, or a whole trip in plain words. */
export function FindBox() {
  const [q, setQ] = useState("");
  const [r, setR] = useState<FindResult | null>(null);
  const [open, setOpen] = useState(false);
  const [sel, setSel] = useState(0);
  const nav = useNavigate();
  const ref = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const k = q.trim();
    if (k.length < 2) { setR(null); return; }
    let alive = true;
    const t = setTimeout(() => getJSON<FindResult>(`/api/find?q=${encodeURIComponent(k)}`).then((x) => alive && (setR(x), setSel(0))).catch(() => undefined), 180);
    return () => { alive = false; clearTimeout(t); };
  }, [q]);
  useEffect(() => {
    const off = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const slash = (e: KeyboardEvent) => {
      if (e.key === "/" && !(e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement)) {
        e.preventDefault(); input.current?.focus();
      }
    };
    document.addEventListener("mousedown", off);
    document.addEventListener("keydown", slash);
    return () => { document.removeEventListener("mousedown", off); document.removeEventListener("keydown", slash); };
  }, []);

  const done = (f: () => void) => () => { f(); setOpen(false); setQ(""); input.current?.blur(); };
  const hits: Hit[] = [];
  if (r?.trip) {
    const t = r.trip;
    hits.push({ key: "trip", go: done(() => { setCity(t.city); nav(`/trips?${new URLSearchParams({ party: t.party, nights: String(t.nights), add: t.add.join(",") })}`); }) });
  }
  r?.cities.forEach((c) => hits.push({ key: `c-${c.id}`, go: done(() => { setCity(c.id); nav("/hotels"); }) }));
  r?.hotels.forEach((h) => hits.push({ key: `h-${h.id}`, go: done(() => { setCity(h.city); nav(h.kind === "inventory" ? `/hotels/${h.id}` : `/catalogue/hotels/${h.id}`); }) }));
  r?.sights.forEach((s) => hits.push({ key: `s-${s.attraction_id}`, go: done(() => { setCity(s.city); nav(`/things-to-do?find=${encodeURIComponent(s.attraction_id)}`); }) }));
  const idx = (key: string) => hits.findIndex((h) => h.key === key);
  const row = (key: string) => cn("flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left", idx(key) === sel ? "bg-sky-100" : "hover:bg-sand-100");
  const empty = r && !hits.length;

  return (
    <div ref={ref} className="relative">
      <label className={cn("flex w-[300px] items-center gap-2 rounded-full border bg-paper px-3.5 py-1.5 text-sm transition-colors",
        open ? "border-accent-500 ring-2 ring-accent-500/15" : "border-paper-line hover:border-ink-mute/40")}>
        <Search className="h-4 w-4 text-ink-mute" />
        <input ref={input} value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(s + 1, hits.length - 1)); }
            if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
            if (e.key === "Enter" && hits[sel]) hits[sel].go();
            if (e.key === "Escape") { setOpen(false); input.current?.blur(); }
          }}
          placeholder="Find a hotel, city or sight" aria-label="Find a hotel, city or sight" className="w-full bg-transparent text-ink outline-none placeholder:text-ink-mute" />
        <kbd className="rounded border border-paper-line px-1.5 text-[11px] text-ink-mute">/</kbd>
      </label>
      {open && (q.trim().length >= 2 || !q) && (
        <div className="absolute right-0 top-full z-50 mt-2 w-[440px] rounded-2xl border border-paper-line bg-paper p-2 shadow-lift">
          {!q && (
            <div className="space-y-2 p-2 text-sm text-ink-soft">
              <div className="text-xs text-ink-mute">Type a hotel or a city, or describe a trip. For example:</div>
              {["Marriott", "Paris", "romantic evening in Paris", "family 5 nights Dubai desert safari"].map((x) => (
                <button key={x} onClick={() => setQ(x)} className="mr-1.5 rounded-full border border-paper-line px-3 py-1 text-[13px] hover:border-accent-500 hover:text-ink">{x}</button>
              ))}
            </div>
          )}
          {r?.trip && (
            <button onClick={hits[idx("trip")].go} className={cn(row("trip"), "mb-1 border border-sun-500/30 bg-sun-50/60")}>
              <span className="flex h-9 w-9 items-center justify-center rounded-full bg-sun-500 text-white"><Luggage className="h-4 w-4" /></span>
              <span className="flex-1">
                <span className="block text-sm font-semibold text-ink">Plan a {r.trip.nights}-night {PARTY[r.trip.party]} trip in {r.trip.city_name}</span>
                <span className="block text-xs text-ink-mute">Hotel, airport cars and must-dos{r.trip.add_names.length ? `, with ${r.trip.add_names.join(" and ")}` : ""}</span>
              </span>
              <Sparkles className="h-4 w-4 text-sun-500" />
            </button>
          )}
          {!!r?.cities.length && <Head>Cities</Head>}
          {r?.cities.map((c) => (
            <button key={c.id} onClick={hits[idx(`c-${c.id}`)].go} className={row(`c-${c.id}`)}>
              <MapPin className="h-4 w-4 text-accent-700" /><span className="flex-1 text-sm font-medium text-ink">{c.name}</span>
              <span className="text-xs text-ink-mute">{c.country} · switch city</span>
            </button>
          ))}
          {!!r?.hotels.length && <Head>Hotels</Head>}
          {r?.hotels.map((h) => (
            <button key={h.id} onClick={hits[idx(`h-${h.id}`)].go} className={row(`h-${h.id}`)}>
              <BedDouble className="h-4 w-4 text-ink-mute" />
              <span className="min-w-0 flex-1 truncate text-sm text-ink">{h.name}{h.star ? <span className="text-ink-mute"> · {h.star}★</span> : null}</span>
              <span className="shrink-0 rounded-full bg-paper-warm px-2 py-0.5 text-[11px] font-medium text-ink-soft">{CITY_NAME[h.city] ?? h.city}</span>
            </button>
          ))}
          {!!r?.sights.length && <Head>Sightseeing</Head>}
          {r?.sights.map((s) => (
            <button key={s.attraction_id} onClick={hits[idx(`s-${s.attraction_id}`)].go} className={row(`s-${s.attraction_id}`)}>
              <Landmark className="h-4 w-4 text-ink-mute" />
              <span className="min-w-0 flex-1 truncate text-sm text-ink">{s.name}</span>
              {s.how === "meaning" && <span className="shrink-0 text-[11px] text-ink-mute" title="Found by what it's about, not by its name">matches the idea</span>}
              <span className="shrink-0 rounded-full bg-paper-warm px-2 py-0.5 text-[11px] font-medium text-ink-soft">{CITY_NAME[s.city] ?? s.city}</span>
            </button>
          ))}
          {empty && <div className="px-3 py-4 text-sm text-ink-mute">Nothing called “{q}”. Try a hotel name, a city, or a sight.</div>}
        </div>
      )}
    </div>
  );
}

function Head({ children }: { children: string }) {
  return <div className="px-3 pb-1 pt-2.5 text-xs font-semibold text-ink-mute">{children}</div>;
}
