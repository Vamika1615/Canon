import L from "leaflet";
import { useEffect, useRef, useState } from "react";
import { getJSON } from "@/lib/api";
import { MAP_CENTER, MAP_ZOOM } from "@/lib/city";

export interface Pin {
  id: string; lat: number; lng: number; label: string; tone?: "default" | "accent" | "danger" | "anchor"; permanent?: boolean;
  badge?: string;                      // shown on the pin itself, e.g. "₹21,144" (price pins, like a booking site)
}
export interface MapLine { from: [number, number]; to: [number, number]; label?: string }

type Style = "map" | "satellite";
const TONE = { default: "#76829a", accent: "#1f4677", danger: "#d23c2f", anchor: "#e07b2e" };
const OSM = "© <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap</a> contributors";
// keyless tile services with English labels: Esri's street map, and Esri imagery with Esri's place labels on top
const TILES: Record<Style, { url: string; attribution: string; maxZoom: number; labels?: string }> = {
  map: { url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", maxZoom: 19,
    attribution: `Map © Esri, HERE, Garmin, ${OSM}` },
  satellite: { url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", maxZoom: 19,
    labels: "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
    attribution: "Imagery and labels © Esri, Maxar, Earthstar Geographics" },
};
let basemapCache: Promise<GeoJSON.FeatureCollection> | null = null;

/** A real street map (Esri street tiles, or Esri satellite imagery) with price pins.
 *  Offline, or if the tile server can't be reached, it falls back to our saved OSM extract (river, roads, districts),
 *  so the demo never shows a blank map. */
export function OfflineMap({ pins, lines = [], highlight, className, fitPins = false, onPinClick }:
  { pins: Pin[]; lines?: MapLine[]; highlight?: string | null; className?: string; fitPins?: boolean; onPinClick?: (id: string) => void }) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const pinLayer = useRef<L.LayerGroup | null>(null);
  const tiles = useRef<L.LayerGroup | null>(null);
  const offline = useRef<L.GeoJSON | null>(null);
  const clickRef = useRef(onPinClick);
  const fitRef = useRef<(() => void) | null>(null);
  const fittedFor = useRef<Pin[] | null>(null);
  clickRef.current = onPinClick;
  const [style, setStyle] = useState<Style>("map");
  const [isOffline, setOffline] = useState(false);

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = L.map(el.current, { zoomControl: true, attributionControl: true, zoomSnap: 0.25, scrollWheelZoom: false }).setView(MAP_CENTER, MAP_ZOOM);
    m.attributionControl.setPrefix(false);
    L.control.scale({ imperial: false, position: "bottomleft" }).addTo(m);
    m.on("focus click", () => m.scrollWheelZoom.enable());            // don't hijack page scrolling until the map is used
    m.on("blur mouseout", () => m.scrollWheelZoom.disable());
    map.current = m;
    m.createPane("pins").style.zIndex = "650";
    pinLayer.current = L.layerGroup().addTo(m);
    const ro = new ResizeObserver(() => { m.invalidateSize({ pan: false }); fitRef.current?.(); });
    ro.observe(el.current);
    return () => { ro.disconnect(); m.remove(); map.current = null; tiles.current = null; offline.current = null; };
  }, []);

  // the base layer: online tiles, with the saved OSM extract as the fallback
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    tiles.current?.remove();
    if (isOffline) {
      if (!offline.current) {
        basemapCache ??= getJSON<GeoJSON.FeatureCollection>("/api/basemap");
        basemapCache.then((gj) => {
          if (map.current !== m || offline.current) return;
          offline.current = L.geoJSON(gj, {
            style: (f) => {
              const layer = f?.properties?.layer;
              if (layer === "river") return { color: "#a7c0d8", weight: 9, opacity: 0.95 };
              if (layer === "district") return { color: "#c4b294", weight: 1.1, dashArray: "4 4", opacity: 0.8 };
              return { color: "#ffffff", weight: f?.properties?.class === "motorway" ? 5 : 3, opacity: 1 };
            },
            interactive: false, attribution: `${OSM}, ODbL (saved extract, offline)`,
          }).addTo(m);
        }).catch(() => { /* pins still render on the plain background */ });
      }
      return;
    }
    const t = TILES[style];
    let loaded = 0, failed = 0;
    const base = L.tileLayer(t.url, { attribution: t.attribution, maxZoom: t.maxZoom });
    base.on("tileload", () => { loaded += 1; });
    base.on("tileerror", () => { failed += 1; if (!loaded && failed >= 3) setOffline(true); });
    const group = L.layerGroup([base, ...(t.labels ? [L.tileLayer(t.labels, { maxZoom: t.maxZoom })] : [])]).addTo(m);
    tiles.current = group;
    const t0 = setTimeout(() => { if (!loaded) setOffline(true); }, 6000);   // a captive or dead network: tiles never arrive
    if (!navigator.onLine) setOffline(true);
    return () => clearTimeout(t0);
  }, [style, isOffline]);

  useEffect(() => {
    const layer = pinLayer.current, m = map.current;
    if (!layer || !m) return;
    layer.clearLayers();
    for (const ln of lines) {
      L.polyline([ln.from, ln.to], { pane: "pins", color: "#d23c2f", weight: 2.5, dashArray: "6 6" })
        .bindTooltip(ln.label ?? "", { permanent: !!ln.label, direction: "center", className: "map-line-label" }).addTo(layer);
    }
    const ordered = [...pins].sort((a, b) => Number(a.id === highlight) - Number(b.id === highlight));
    for (const p of ordered) {
      const hot = p.id === highlight;
      const tone = p.tone ?? "default";
      let mk: L.Marker | L.CircleMarker;
      if (tone === "anchor") {
        mk = L.marker([p.lat, p.lng], { pane: "pins", icon: L.divIcon({ className: "", html: `<div class="anchor-pin">M</div>`, iconSize: [26, 26], iconAnchor: [13, 13] }) });
      } else if (p.badge) {
        mk = L.marker([p.lat, p.lng], {
          pane: "pins", zIndexOffset: hot ? 1000 : tone === "danger" ? 500 : 0, riseOnHover: true,
          icon: L.divIcon({ className: "", html: `<div class="price-pin price-pin-${tone}${hot ? " is-hot" : ""}">${p.badge}</div>`, iconSize: [0, 0], iconAnchor: [0, 0] }),
        });
      } else {
        mk = L.circleMarker([p.lat, p.lng], {
          pane: "pins", radius: hot || tone === "danger" ? 9 : 6, color: "#fff", weight: hot ? 3 : 2, fillColor: TONE[tone], fillOpacity: 1,
        });
      }
      mk.bindTooltip(p.label, { permanent: (!!p.permanent && !p.badge && tone !== "anchor") || (hot && !p.badge), direction: "top", offset: [0, p.badge ? -26 : -10] });
      mk.on("click", () => clickRef.current?.(p.id));
      mk.addTo(layer);
    }
    // fit after the browser has laid the box out; bottom padding leaves room for an overlay card
    fitRef.current = fitPins && pins.length ? () => m.fitBounds(L.latLngBounds(pins.map((p) => [p.lat, p.lng])),
      { paddingTopLeft: [40, 60], paddingBottomRight: [40, 110], maxZoom: 17 }) : null;
    if (fittedFor.current !== pins) {          // re-fit when the set of pins changes, not on a hover
      fittedFor.current = pins;
      m.invalidateSize({ pan: false });
      fitRef.current?.();
    }
  }, [pins, lines, highlight, fitPins]);

  return (
    <div className={`relative ${className ?? ""}`}>
      <div ref={el} className="absolute inset-0" />
      <div className="absolute right-3 top-3 z-[1000] flex overflow-hidden rounded-full border border-paper-line bg-paper/95 text-xs font-semibold shadow-card">
        {(["map", "satellite"] as Style[]).map((s) => (
          <button key={s} onClick={() => { setOffline(false); setStyle(s); }}
            className={`px-3 py-1.5 capitalize ${style === s && !isOffline ? "bg-accent-700 text-white" : "text-ink-soft hover:bg-sand-100"}`}>{s}</button>
        ))}
      </div>
      {isOffline && <div className="absolute bottom-7 right-3 z-[1000] rounded-full bg-paper/95 px-2.5 py-1 text-[11px] text-ink-mute shadow-card">Offline: saved street map</div>}
    </div>
  );
}
