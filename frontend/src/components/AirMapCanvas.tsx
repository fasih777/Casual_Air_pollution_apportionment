"use client";
import L from "leaflet";
import { useEffect, useMemo, useRef, useState } from "react";
import { CircleMarker, MapContainer, Marker, Pane, TileLayer, Tooltip, useMap, useMapEvents } from "react-leaflet";
import type { FirePoint, MapPoint, WindPoint } from "@/lib/api";
import { inkOn, scaleColor, type Scale } from "@/lib/aqi";

import { BASEMAPS, pointAqi, pointValue, type Basemap, type Layers, type Metric } from "./mapConfig";
export { BASEMAPS, pointAqi, pointValue };
export type { Basemap, Layers, Metric };

type Box = { south: number; west: number; north: number; east: number };
export type FlyTarget = { latitude: number; longitude: number; zoom: number; n: number };
type Props = {
  center: [number, number];
  points: MapPoint[];
  metric: Metric;
  scale: Scale;
  selected: MapPoint | null;
  home: { latitude: number; longitude: number };
  onSelect: (p: MapPoint) => void;
  onView: (box: Box) => void;
  basemap: Basemap;
  layers: Layers;
  wind: WindPoint[];
  fires: FirePoint[];
  me: { latitude: number; longitude: number; accuracy: number } | null;
  flyTo: FlyTarget | null;
};

function ViewWatcher({ onView }: { onView: (b: Box) => void }) {
  const timer = useRef<number | undefined>(undefined);
  const emit = (map: L.Map) => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      const b = map.getBounds();
      onView({ south: b.getSouth(), west: b.getWest(), north: b.getNorth(), east: b.getEast() });
    }, 350);
  };
  const map = useMapEvents({ moveend: () => emit(map) });
  useEffect(() => {
    emit(map);
    return () => window.clearTimeout(timer.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return null;
}

function SizeFix() {
  const map = useMap();
  useEffect(() => {
    const t = window.setTimeout(() => map.invalidateSize(), 60);
    return () => window.clearTimeout(t);
  }, [map]);
  return null;
}

function Fly({ target }: { target: FlyTarget | null }) {
  const map = useMap();
  useEffect(() => {
    if (target) map.flyTo([target.latitude, target.longitude], Math.max(target.zoom, map.getZoom()), { duration: 1.1 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target?.n]);
  return null;
}

function icon(p: MapPoint, metric: Metric, scale: Scale, active: boolean, isHome: boolean) {
  const v = pointValue(p, metric, scale);
  const color = scaleColor(scale, pointAqi(p, metric, scale));
  const label = v == null ? "–" : Math.round(v).toString();
  const cls = ["aqm", p.kind === "grid" ? "aqm-grid" : "", active ? "aqm-active" : "", isHome ? "aqm-home" : ""].join(" ");
  return L.divIcon({
    className: "aqm-wrap",
    html: `<span class="${cls}" style="background:${color};color:${inkOn(color)}">${label}</span>`,
    iconSize: [0, 0],
  });
}

export default function AirMapCanvas(props: Props) {
  const { center, basemap, layers, wind, fires, me, flyTo } = props;
  const base = BASEMAPS[basemap];

  return (
    <MapContainer center={center} zoom={6} minZoom={3} maxZoom={18} worldCopyJump zoomControl={false} style={{ height: "100%", width: "100%" }}>
      <TileLayer key={basemap} url={base.url} attribution={base.attribution} maxNativeZoom={basemap === "terrain" ? 17 : 18} maxZoom={18} />
      {base.labels && <TileLayer key={`${basemap}-labels`} url={base.labels} maxNativeZoom={18} maxZoom={18} zIndex={2} />}

      <Pane name="heat" style={{ zIndex: 350, pointerEvents: "none" }}>
        {layers.heat && <HeatLayer points={props.points} metric={props.metric} scale={props.scale} />}
      </Pane>
      <Pane name="fires" style={{ zIndex: 430 }}>
        {layers.fires &&
          fires.map((f, i) => (
            <CircleMarker
              key={`${f.latitude},${f.longitude},${i}`}
              center={[f.latitude, f.longitude]}
              radius={Math.min(3 + Math.sqrt(f.frp_mw) * 0.9, 11)}
              pane="fires"
              pathOptions={{ color: "#7a1500", weight: 1, fillColor: f.frp_mw > 20 ? "#ff3b00" : "#ff8a00", fillOpacity: 0.9 }}
            >
              <Tooltip direction="top" offset={[0, -4]}>
                Active fire · {f.frp_mw} MW radiative power{f.observed_at ? ` · seen ${new Date(f.observed_at).toLocaleString([], { hour: "2-digit", minute: "2-digit", day: "numeric", month: "short" })}` : ""}
              </Tooltip>
            </CircleMarker>
          ))}
      </Pane>
      <Pane name="wind" style={{ zIndex: 440, pointerEvents: "none" }}>
        {layers.wind && wind.map((w) => <WindArrow key={`${w.latitude},${w.longitude}`} w={w} />)}
      </Pane>

      {layers.markers && <Markers {...props} />}
      {me && <MeDot me={me} />}
      <ViewWatcher onView={props.onView} />
      <SizeFix />
      <Fly target={flyTo} />
      <ZoomButtons />
    </MapContainer>
  );
}

function WindArrow({ w }: { w: WindPoint }) {
  // Meteorological direction is where the wind comes FROM; the arrow points where it goes.
  const to = (w.from_deg + 180) % 360;
  const len = Math.round(Math.min(18 + w.speed_ms * 4, 44));
  const html = `<span class="aqw" style="transform:translate(-50%,-50%) rotate(${to}deg)"><svg width="14" height="${len}" viewBox="0 0 14 ${len}" aria-hidden="true"><path d="M7 ${len - 1} V7" /><path d="M2 9 L7 1 L12 9" /></svg></span><span class="aqw-label">${w.speed_ms.toFixed(1)} m/s</span>`;
  return (
    <Marker
      position={[w.latitude, w.longitude]}
      pane="wind"
      interactive={false}
      keyboard={false}
      icon={L.divIcon({ className: "aqw-wrap", html, iconSize: [0, 0] })}
    />
  );
}

function MeDot({ me }: { me: { latitude: number; longitude: number; accuracy: number } }) {
  return (
    <>
      <CircleMarker center={[me.latitude, me.longitude]} radius={18} pathOptions={{ stroke: false, fillColor: "#1a73e8", fillOpacity: 0.16 }} interactive={false} />
      <Marker
        position={[me.latitude, me.longitude]}
        zIndexOffset={2000}
        title="You are here"
        icon={L.divIcon({ className: "aqm-wrap", html: '<span class="aqm-me"></span>', iconSize: [0, 0] })}
      />
    </>
  );
}

/** Inverse-distance-weighted colour surface between monitors, fading out far from any monitor. */
function HeatLayer({ points, metric, scale }: { points: MapPoint[]; metric: Metric; scale: Scale }) {
  const map = useMap();
  const overlay = useRef<L.ImageOverlay | null>(null);

  useEffect(() => {
    const data = points
      .map((p) => ({ lat: p.latitude, lon: p.longitude, v: pointAqi(p, metric, scale) }))
      .filter((d): d is { lat: number; lon: number; v: number } => d.v != null);

    const draw = () => {
      if (!data.length) {
        overlay.current?.remove();
        overlay.current = null;
        return;
      }
      const size = map.getSize();
      const step = Math.max(5, Math.ceil(Math.sqrt((size.x * size.y) / 22000)));
      const w = Math.ceil(size.x / step);
      const h = Math.ceil(size.y / step);
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      const img = ctx.createImageData(w, h);
      const n = data.length;
      const lats = new Float64Array(n), lons = new Float64Array(n), vals = new Float64Array(n);
      data.forEach((d, i) => {
        lats[i] = d.lat;
        lons[i] = d.lon;
        vals[i] = d.v;
      });
      const rgbCache = new Map<string, [number, number, number]>();
      const rgb = (hex: string) => {
        let c = rgbCache.get(hex);
        if (!c) {
          const x = parseInt(hex.slice(1), 16);
          c = [(x >> 16) & 255, (x >> 8) & 255, x & 255];
          rgbCache.set(hex, c);
        }
        return c;
      };
      const NEAR = 12, FAR = 140; // km: full colour near a monitor, fading to nothing by FAR
      for (let y = 0; y < h; y++) {
        const ll0 = map.containerPointToLatLng([0, y * step + step / 2]);
        const kx = 111.32 * Math.cos((ll0.lat * Math.PI) / 180);
        for (let x = 0; x < w; x++) {
          const ll = map.containerPointToLatLng([x * step + step / 2, y * step + step / 2]);
          let num = 0, den = 0, dmin = Infinity;
          for (let i = 0; i < n; i++) {
            const dx = (lons[i] - ll.lng) * kx;
            const dy = (lats[i] - ll.lat) * 110.57;
            const d2 = dx * dx + dy * dy;
            if (d2 < dmin) dmin = d2;
            const wgt = 1 / Math.max(d2, 0.25);
            num += wgt * vals[i];
            den += wgt;
          }
          const dist = Math.sqrt(dmin);
          const fade = dist <= NEAR ? 1 : Math.max(0, 1 - (dist - NEAR) / (FAR - NEAR));
          if (fade <= 0) continue;
          const [r, g, b] = rgb(scaleColor(scale, num / den));
          const o = (y * w + x) * 4;
          img.data[o] = r;
          img.data[o + 1] = g;
          img.data[o + 2] = b;
          img.data[o + 3] = Math.round(150 * fade);
        }
      }
      ctx.putImageData(img, 0, 0);
      const nw = map.containerPointToLatLng([0, 0]);
      const se = map.containerPointToLatLng([w * step, h * step]);
      const bounds = L.latLngBounds(se, nw);
      const url = canvas.toDataURL();
      if (overlay.current) {
        overlay.current.setUrl(url);
        overlay.current.setBounds(bounds);
      } else {
        overlay.current = L.imageOverlay(url, bounds, { pane: "heat", interactive: false, className: "aqm-heat" }).addTo(map);
      }
    };

    draw();
    map.on("moveend", draw);
    return () => {
      map.off("moveend", draw);
    };
  }, [map, points, metric, scale]);

  useEffect(
    () => () => {
      overlay.current?.remove();
      overlay.current = null;
    },
    [],
  );
  return null;
}

function ZoomButtons() {
  const map = useMap();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (ref.current) {
      L.DomEvent.disableClickPropagation(ref.current);
      L.DomEvent.disableScrollPropagation(ref.current);
    }
  }, []);
  return (
    <div className="aqm-zoom" ref={ref}>
      <button type="button" aria-label="Zoom in" onClick={() => map.zoomIn()}>+</button>
      <button type="button" aria-label="Zoom out" onClick={() => map.zoomOut()}>−</button>
    </div>
  );
}

/** Draws markers, hiding ones that would overlap a more important marker at this zoom. */
function Markers({ points, metric, scale, selected, home, onSelect }: Pick<Props, "points" | "metric" | "scale" | "selected" | "home" | "onSelect">) {
  const map = useMap();
  const [zoom, setZoom] = useState(map.getZoom());
  useMapEvents({ zoomend: () => setZoom(map.getZoom()) });

  const visible = useMemo(() => {
    const isSel = (p: MapPoint) => !!selected && selected.latitude === p.latitude && selected.longitude === p.longitude;
    const isHome = (p: MapPoint) => Math.abs(p.latitude - home.latitude) < 0.005 && Math.abs(p.longitude - home.longitude) < 0.005;
    // Priority: selected, home, then the worst air first so hotspots are never hidden.
    const ranked = points
      .map((p, i) => ({ p, rank: isSel(p) ? -1e9 : isHome(p) ? -1e8 : p.kind === "grid" ? 1e6 + i : -(pointAqi(p, metric, scale) ?? -1) }))
      .sort((a, b) => a.rank - b.rank);
    const kept: { p: MapPoint; pt: L.Point; active: boolean; home: boolean }[] = [];
    for (const { p } of ranked) {
      const pt = map.project([p.latitude, p.longitude], zoom);
      const clash = kept.some((k) => Math.abs(k.pt.x - pt.x) < 40 && Math.abs(k.pt.y - pt.y) < 26);
      if (!clash || isSel(p)) kept.push({ p, pt, active: isSel(p), home: isHome(p) });
    }
    return kept;
  }, [points, selected, home, map, zoom, metric, scale]);

  return (
    <>
      {visible.map(({ p, active, home: h }) => (
        <Marker
          key={`${p.latitude},${p.longitude}`}
          position={[p.latitude, p.longitude]}
          icon={icon(p, metric, scale, active, h)}
          zIndexOffset={active ? 1000 : h ? 900 : p.kind === "grid" ? 0 : 100}
          title={p.name ?? `${p.latitude.toFixed(2)}, ${p.longitude.toFixed(2)}`}
          keyboard
          eventHandlers={{ click: () => onSelect(p) }}
        />
      ))}
    </>
  );
}
