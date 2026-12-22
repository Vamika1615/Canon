import { useEffect, useState, useSyncExternalStore } from "react";
import type { Meta } from "@/contracts";
import { getJSON } from "@/lib/api";

/** The city the agent is working in. One value for the whole app: Hotels, Sightseeing and Bundles all read it,
 *  so picking Paris on one page keeps Paris on the others. Kept in localStorage; ?city= in a link sets it. */
export interface CityInfo { id: string; name: string; country: string; airport: string; area: string; demo_zone: string; zones: { id: string; name: string }[] }

const KEY = "canon.city";
const subs = new Set<() => void>();
let current = (typeof localStorage !== "undefined" && localStorage.getItem(KEY)) || "dubai";

export function setCity(id: string) {
  if (id === current) return;
  current = id;
  try { localStorage.setItem(KEY, id); } catch { /* private mode: still works for this tab */ }
  subs.forEach((f) => f());
}

let metaP: Promise<Meta> | null = null;
let metaV: Meta | null = null;
export function loadMeta(): Promise<Meta> {
  metaP ??= getJSON<Meta>("/api/meta").then((m) => (metaV = m));
  return metaP;
}

export function useCity() {
  const city = useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => current);
  const [meta, setMeta] = useState<Meta | null>(metaV);
  useEffect(() => { if (!meta) loadMeta().then(setMeta).catch(() => undefined); }, [meta]);
  const cities = (meta?.cities ?? []) as CityInfo[];
  const info = cities.find((c) => c.id === city) ?? null;
  // a city the server no longer knows (an old localStorage value): fall back to the first one
  useEffect(() => { if (cities.length && !info) setCity(cities[0].id); }, [cities, info]);
  return { city, info, name: info?.name ?? (city === "paris" ? "Paris" : "Dubai"), cities, setCity };
}
