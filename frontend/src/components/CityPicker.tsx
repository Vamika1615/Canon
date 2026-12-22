import { Check, ChevronDown, MapPin } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useCity } from "@/lib/useCity";
import { cn } from "@/components/ui";

/** The one city switch. Hotels, Sightseeing and Bundles all follow it. */
export function CityPicker() {
  const { city, name, cities, setCity } = useCity();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const off = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", off);
    return () => document.removeEventListener("mousedown", off);
  }, []);
  return (
    <div ref={ref} className="relative">
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label={`City: ${name}. Change city`}
        className="flex items-center gap-1.5 rounded-full bg-accent-700 py-1.5 pl-2.5 pr-2 text-sm font-semibold text-white shadow-sm hover:bg-accent-800">
        <MapPin className="h-4 w-4 text-sun-300" />{name}<ChevronDown className="h-3.5 w-3.5 opacity-80" />
      </button>
      {open && (
        <div className="absolute left-0 top-full z-50 mt-2 w-64 rounded-2xl border border-paper-line bg-paper p-1.5 shadow-lift">
          <div className="px-3 pb-1 pt-2 text-xs text-ink-mute">Hotels, sightseeing and bundles all switch together.</div>
          {cities.map((c) => (
            <button key={c.id} onClick={() => { setCity(c.id); setOpen(false); }}
              className={cn("flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left hover:bg-sand-100", c.id === city && "bg-sky-100/60")}>
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-accent-700/10 text-xs font-bold text-accent-700">{c.airport}</span>
              <span className="flex-1">
                <span className="block text-sm font-semibold text-ink">{c.name}</span>
                <span className="block text-xs text-ink-mute">{c.country}</span>
              </span>
              {c.id === city && <Check className="h-4 w-4 text-accent-700" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
