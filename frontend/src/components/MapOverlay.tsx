"use client";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiGet, type FirePoint, type LayerResponse, type MapPoint, type MapResponse, type WindPoint } from "@/lib/api";
import { inkOn, pmToAqi, readScale, SCALE_NAME, scaleColor, scaleLegend, WHO_PM10_24H, WHO_PM25_24H, type Scale } from "@/lib/aqi";
import { usePlace, type Place } from "@/lib/location";
import { useScale } from "@/lib/scale";
import { fmt, formatWhen, relativeAge } from "@/lib/format";
import LocationPicker from "./LocationPicker";
import type { FlyTarget } from "./AirMapCanvas";
import { BASEMAPS, pointAqi, pointValue, type Basemap, type Layers, type Metric } from "./mapConfig";
import styles from "./MapOverlay.module.css";

const AirMapCanvas = dynamic(() => import("./AirMapCanvas"), { ssr: false, loading: () => <div className={styles.mapLoading}>Loading map…</div> });

type Props = {
  open: boolean;
  onClose: () => void;
  home: { label: string; latitude: number; longitude: number };
  homeReading: MapPoint | null;
};
type Box = { south: number; west: number; north: number; east: number };

const METRICS: { key: Metric; label: string }[] = [
  { key: "aqi", label: "AQI" },
  { key: "pm2_5", label: "PM₂.₅" },
  { key: "pm10", label: "PM₁₀" },
];

const POLLUTANTS: Record<string, string> = {
  pm2_5: "PM₂.₅", pm10: "PM₁₀", nitrogen_dioxide: "NO₂", sulphur_dioxide: "SO₂",
  carbon_monoxide: "CO", ozone: "O₃", ammonia: "NH₃",
};

const LAYER_INFO: { key: keyof Layers; label: string; note: string }[] = [
  { key: "markers", label: "AQI values", note: "Number on every station" },
  { key: "heat", label: "Pollution heat", note: "Colour spread between stations" },
  { key: "wind", label: "Wind", note: "Where the air is blowing (Open-Meteo)" },
  { key: "fires", label: "Fires", note: "Crop and forest fires, last 24 h (NASA)" },
];

function loadPrefs(): { basemap: Basemap; layers: Layers } {
  const fallback = { basemap: "streets" as Basemap, layers: { markers: true, heat: true, wind: false, fires: false } };
  try {
    const raw = JSON.parse(localStorage.getItem("caa.map") ?? "null");
    if (raw && BASEMAPS[raw.basemap as Basemap] && raw.layers) return { basemap: raw.basemap, layers: { ...fallback.layers, ...raw.layers } };
  } catch {
    /* defaults */
  }
  return fallback;
}

function km(a: { latitude: number; longitude: number }, b: { latitude: number; longitude: number }) {
  const r = Math.PI / 180;
  const h = Math.sin(((b.latitude - a.latitude) * r) / 2) ** 2 + Math.cos(a.latitude * r) * Math.cos(b.latitude * r) * Math.sin(((b.longitude - a.longitude) * r) / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(h));
}

function inBox(p: { latitude: number; longitude: number }, b: Box | null) {
  if (!b) return true;
  const west = ((b.west + 180) % 360 + 360) % 360 - 180, east = ((b.east + 180) % 360 + 360) % 360 - 180;
  const lonOk = b.east - b.west >= 360 || (west <= east ? p.longitude >= west && p.longitude <= east : p.longitude >= west || p.longitude <= east);
  return p.latitude >= b.south && p.latitude <= b.north && lonOk;
}

export default function MapOverlay({ open, onClose, home, homeReading }: Props) {
  const [metric, setMetric] = useState<Metric>("aqi");
  const [points, setPoints] = useState<MapPoint[]>([]);
  const [selected, setSelected] = useState<MapPoint | null>(homeReading);
  const [status, setStatus] = useState<{ loading: boolean; error: string | null; recorded: string | null }>({ loading: false, error: null, recorded: null });
  const [source, setSource] = useState<"stations" | "model">("model");
  const [basemap, setBasemap] = useState<Basemap>("streets");
  const [layers, setLayers] = useState<Layers>({ markers: true, heat: true, wind: false, fires: false });
  const [layersOpen, setLayersOpen] = useState(false);
  const [rankOpen, setRankOpen] = useState(true);
  const [wind, setWind] = useState<WindPoint[]>([]);
  const [fires, setFires] = useState<LayerResponse<FirePoint> | null>(null);
  const [me, setMe] = useState<{ latitude: number; longitude: number; accuracy: number } | null>(null);
  const [locating, setLocating] = useState(false);
  const [flyTo, setFlyTo] = useState<FlyTarget | null>(null);
  const [view, setView] = useState<Box | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const { scale, setScale } = useScale();
  const { setPlace } = usePlace();
  const lastBox = useRef<Box | null>(null);
  const closeBtn = useRef<HTMLButtonElement>(null);
  const request = useRef<AbortController | null>(null);
  const layerReq = useRef<AbortController | null>(null);
  const layersRef = useRef(layers);
  layersRef.current = layers;

  useEffect(() => {
    if (!open) return;
    setSelected(homeReading);
    const prefs = loadPrefs();
    setBasemap(prefs.basemap);
    setLayers(prefs.layers);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeBtn.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener("keydown", onKey);
      request.current?.abort();
      layerReq.current?.abort();
    };
  }, [open, homeReading, onClose]);

  useEffect(() => {
    if (!open) return;
    try {
      localStorage.setItem("caa.map", JSON.stringify({ basemap, layers }));
    } catch {
      /* private mode */
    }
  }, [open, basemap, layers]);

  const loadLayers = useCallback(async (box: Box) => {
    const want = layersRef.current;
    if (!want.wind && !want.fires) return;
    layerReq.current?.abort();
    const ctrl = new AbortController();
    layerReq.current = ctrl;
    const jobs: Promise<void>[] = [];
    if (want.wind)
      jobs.push(apiGet<LayerResponse<WindPoint>>("/api/v1/map/wind", { ...box }, ctrl.signal).then((r) => setWind(r.points)).catch(() => undefined));
    if (want.fires)
      jobs.push(apiGet<LayerResponse<FirePoint>>("/api/v1/map/fires", { ...box }, ctrl.signal).then((r) => setFires(r)).catch(() => undefined));
    await Promise.all(jobs);
  }, []);

  const scaleRef = useRef<Scale>(scale);
  const onView = useCallback(async (box: Box) => {
    lastBox.current = box;
    setView(box);
    loadLayers(box);
    request.current?.abort();
    const ctrl = new AbortController();
    request.current = ctrl;
    setStatus((s) => ({ ...s, loading: true, error: null }));
    try {
      const res = await apiGet<MapResponse>("/api/v1/map", { ...box, scale: scaleRef.current }, ctrl.signal);
      setPoints(res.points);
      setSource(res.source === "stations" ? "stations" : "model");
      if (res.source === "stations" && scaleRef.current === "us") setMetric("aqi");
      setStatus({ loading: false, error: null, recorded: res.data_status.mode === "recorded" ? res.data_status.reason ?? "Recorded data." : null });
    } catch (err) {
      if ((err as Error).name === "AbortError") return;
      setStatus({ loading: false, error: (err as Error).message, recorded: null });
    }
  }, [loadLayers]);

  useEffect(() => {
    scaleRef.current = scale;
    if (open && lastBox.current) onView(lastBox.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scale]);

  // Turning on wind or fires loads them for the current view straight away.
  useEffect(() => {
    if (open && lastBox.current) loadLayers(lastBox.current);
  }, [open, layers.wind, layers.fires, loadLayers]);

  const select = useCallback(async (p: MapPoint) => {
    setSelected(p);
    if (p.uid == null || p.pm2_5 != null) return;
    try {
      const detail = await apiGet<MapPoint>(`/api/v1/station/${p.uid}`);
      setSelected((cur) => (cur && cur.uid === p.uid ? { ...p, ...detail } : cur));
      setPoints((pts) => pts.map((x) => (x.uid === p.uid ? { ...x, ...detail } : x)));
    } catch {
      /* keep the AQI-only marker */
    }
  }, []);

  const fly = (lat: number, lon: number, zoom: number) => setFlyTo((f) => ({ latitude: lat, longitude: lon, zoom, n: (f?.n ?? 0) + 1 }));

  const locateMe = () => {
    if (!navigator.geolocation) {
      setNotice("This browser cannot share its location.");
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocating(false);
        const m = { latitude: pos.coords.latitude, longitude: pos.coords.longitude, accuracy: pos.coords.accuracy };
        setMe(m);
        fly(m.latitude, m.longitude, 12);
      },
      () => {
        setLocating(false);
        setNotice("Location is blocked. Allow it in the browser's address bar, then try again.");
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 },
    );
  };

  const onSearch = (p: Place) => fly(p.latitude, p.longitude, 11);

  useEffect(() => {
    if (!notice) return;
    const t = window.setTimeout(() => setNotice(null), 5000);
    return () => window.clearTimeout(t);
  }, [notice]);

  const allPoints = useMemo(
    () =>
      homeReading && !points.some((p) => Math.abs(p.latitude - home.latitude) < 0.005 && Math.abs(p.longitude - home.longitude) < 0.005)
        ? [homeReading, ...points]
        : points,
    [homeReading, points, home.latitude, home.longitude],
  );

  const ranking = useMemo(() => {
    const rows = points
      .filter((p) => inBox(p, view))
      .map((p) => ({ p, v: pointValue(p, metric, scale), a: pointAqi(p, metric, scale) }))
      .filter((r): r is { p: MapPoint; v: number; a: number } => r.v != null && r.a != null)
      .sort((x, y) => y.v - x.v);
    const avg = rows.length ? rows.reduce((s, r) => s + r.v, 0) / rows.length : null;
    return { worst: rows.slice(0, 5), best: rows.slice(-5).reverse(), count: rows.length, avg };
  }, [points, view, metric, scale]);

  if (!open) return null;

  const sel = selected;
  const selAqi = sel ? (scale === "in" ? sel.india_aqi ?? null : sel.us_aqi) : null;
  const band = readScale(scale, selAqi);
  const pm25Aqi = sel?.pm2_5 != null ? pmToAqi(scale, "pm2_5", sel.pm2_5) : null;
  const pm10Aqi = sel?.pm10 != null ? pmToAqi(scale, "pm10", sel.pm10) : null;
  const pmOnly = source === "stations" && scale === "us";
  const selName = sel ? sel.name ?? (sel === homeReading ? home.label : `${sel.latitude.toFixed(2)}°, ${sel.longitude.toFixed(2)}°`) : null;
  const subs = sel?.subindex ? Object.entries(sel.subindex).sort((a, b) => b[1] - a[1]) : [];
  const dist = sel && sel !== homeReading ? km(home, sel) : null;
  const unit = metric === "aqi" ? "" : " µg/m³";

  const showHere = () => {
    if (!sel || !selName) return;
    setPlace({ label: sel.city && !selName.includes(sel.city) ? `${selName}, ${sel.city}` : selName, latitude: sel.latitude, longitude: sel.longitude });
    onClose();
  };

  return (
    <div className={styles.overlay} role="dialog" aria-modal="true" aria-label="Live air-quality map">
      <div className={styles.map} data-basemap={basemap}>
        <AirMapCanvas
          center={[home.latitude, home.longitude]}
          points={allPoints}
          metric={metric}
          scale={scale}
          selected={sel}
          home={home}
          onSelect={select}
          onView={onView}
          basemap={basemap}
          layers={layers}
          wind={wind}
          fires={fires?.points ?? []}
          me={me}
          flyTo={flyTo}
        />
      </div>

      <div className={styles.topBar}>
        <LocationPicker variant="map" onPick={onSearch} onLocate={locateMe} />
        <span className={styles.spacer} />
        <div className={styles.metrics} role="radiogroup" aria-label="AQI scale">
          {(["in", "us"] as Scale[]).map((sc) => (
            <button key={sc} type="button" role="radio" aria-checked={scale === sc} onClick={() => setScale(sc)}>
              {SCALE_NAME[sc]}
            </button>
          ))}
        </div>
        <div className={styles.metrics} role="radiogroup" aria-label="Value shown on markers">
          {METRICS.filter((m) => !pmOnly || m.key === "aqi").map((m) => (
            <button key={m.key} type="button" role="radio" aria-checked={metric === m.key} onClick={() => setMetric(m.key)}>
              {m.label}
            </button>
          ))}
        </div>
        <div className={styles.layersWrap}>
          <button type="button" className={styles.roundBtn} aria-expanded={layersOpen} onClick={() => setLayersOpen((o) => !o)}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="m12 3 9 5-9 5-9-5 9-5Z" /><path d="m3 13 9 5 9-5" /></svg>
            <span>Layers</span>
          </button>
          {layersOpen && (
            <div className={styles.layersPop} role="dialog" aria-label="Map layers">
              <p className={styles.popLabel}>Map type</p>
              <div className={styles.basemaps}>
                {(Object.keys(BASEMAPS) as Basemap[]).map((b) => (
                  <button key={b} type="button" aria-pressed={basemap === b} onClick={() => setBasemap(b)}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={BASEMAPS[b].thumb} alt="" width={72} height={56} loading="lazy" />
                    <span>{BASEMAPS[b].label}</span>
                  </button>
                ))}
              </div>
              <p className={styles.popLabel}>Show on map</p>
              <ul className={styles.toggles}>
                {LAYER_INFO.map((l) => (
                  <li key={l.key}>
                    <label>
                      <input type="checkbox" checked={layers[l.key]} onChange={(e) => setLayers((s) => ({ ...s, [l.key]: e.target.checked }))} />
                      <span>
                        <strong>{l.label}</strong>
                        <small>
                          {l.key === "fires" && layers.fires && fires && !fires.available ? fires.reason : l.key === "fires" && layers.fires && fires?.available ? `${fires.count ?? fires.points.length} fires in this area` : l.note}
                        </small>
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
        <button ref={closeBtn} type="button" className={styles.close} onClick={onClose} aria-label="Close map">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
          <span>Close</span>
        </button>
      </div>

      <aside className={styles.panel} aria-live="polite">
        {sel ? (
          <>
            <p className={styles.panelKicker}>
              {sel.kind === "grid" ? "Grid point (model estimate)" : sel.kind === "station" ? `Monitoring station · ${sel.network ? sel.network.split(" - ")[0].split(" (")[0] : "live"}` : sel === homeReading ? "Your selected place" : "City (model estimate)"}
            </p>
            <h3 className={styles.panelName}>{selName}</h3>
            {(sel.city || sel.state || dist != null) && (
              <p className={styles.panelWhere}>
                {[sel.city, sel.state].filter(Boolean).join(", ")}
                {dist != null ? `${sel.city || sel.state ? " · " : ""}${dist < 10 ? dist.toFixed(1) : Math.round(dist)} km from ${home.label.split(",")[0]}` : ""}
              </p>
            )}
            <div className={styles.panelAqi}>
              <span className={`${styles.aqiValue} num`} style={{ color: band ? (inkOn(band.color) === "#ffffff" ? band.color : undefined) : undefined }}>
                {selAqi == null ? "—" : Math.round(selAqi)}
              </span>
              <span>
                <span className={styles.aqiLabel}>{SCALE_NAME[scale]}{selAqi == null && scale === "in" ? " (no CPCB reading here)" : ""}</span>
                {band && <span className={styles.chip} style={{ background: band.color, color: inkOn(band.color) }}>{band.label}</span>}
              </span>
            </div>
            {sel.dominant && <p className={styles.dominant}>Main pollutant: <strong>{POLLUTANTS[sel.dominant] ?? sel.dominant}</strong></p>}

            <dl className={styles.readings}>
              <Reading label="PM₂.₅" value={sel.pm2_5} who={WHO_PM25_24H} aqi={pm25Aqi} scale={scale} />
              <Reading label="PM₁₀" value={sel.pm10} who={WHO_PM10_24H} aqi={pm10Aqi} scale={scale} />
            </dl>

            {subs.length > 0 && (
              <section className={styles.subs} aria-label="Pollutant breakdown">
                <p className={styles.subsTitle}>All pollutants <span>Indian AQI sub-index · 24 h low–high</span></p>
                {subs.map(([k, v]) => {
                  const range = sel.range?.[k];
                  const c = scaleColor("in", v);
                  return (
                    <div key={k} className={styles.subRow}>
                      <span className={styles.subName}>{POLLUTANTS[k] ?? k}</span>
                      <span className={styles.subBar} aria-hidden="true">
                        {range && <i style={{ left: `${Math.min(range[0] / 5, 100)}%`, width: `${Math.max(Math.min((range[1] - range[0]) / 5, 100 - range[0] / 5), 0.8)}%` }} />}
                        <span style={{ width: `${Math.min(v / 5, 100)}%`, background: c }} />
                      </span>
                      <span className={`${styles.subVal} num`}>{v}</span>
                      <span className={styles.subRange}>{range ? `${Math.round(range[0])}–${Math.round(range[1])}` : ""}</span>
                    </div>
                  );
                })}
              </section>
            )}

            <p className={styles.updated}>{sel.observed_at ? `Updated ${formatWhen(sel.observed_at)} (${relativeAge(sel.observed_at)})` : ""}</p>
            {band && <p className={styles.advice}>{band.advice}</p>}
            {sel !== homeReading && (
              <button type="button" className={styles.primary} onClick={showHere}>
                Show full analysis for this place
              </button>
            )}
          </>
        ) : (
          <p className={styles.hint}>Select a marker to see its AQI, PM₂.₅ and PM₁₀.</p>
        )}
      </aside>

      {ranking.count >= 2 && (
        <aside className={styles.rank} data-open={rankOpen}>
          <button type="button" className={styles.rankHead} aria-expanded={rankOpen} onClick={() => setRankOpen((o) => !o)}>
            <span>
              <strong>In this view</strong>
              <small>
                {ranking.count} {source === "stations" ? "stations" : "places"}
                {ranking.avg != null ? ` · average ${Math.round(ranking.avg)}${unit}` : ""}
              </small>
            </span>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true"><path d={rankOpen ? "m6 15 6-6 6 6" : "m6 9 6 6 6-6"} /></svg>
          </button>
          {rankOpen && (
            <div className={styles.rankBody}>
              <RankList title="Most polluted" rows={ranking.worst} scale={scale} unit={unit} onPick={(p) => { select(p); fly(p.latitude, p.longitude, 11); }} />
              {ranking.count > 5 && <RankList title="Cleanest" rows={ranking.best} scale={scale} unit={unit} onPick={(p) => { select(p); fly(p.latitude, p.longitude, 11); }} />}
            </div>
          )}
        </aside>
      )}

      <button type="button" className={styles.locate} onClick={locateMe} aria-label="Show my location" title="Show my location" data-busy={locating}>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><circle cx="12" cy="12" r="3.2" fill={me ? "currentColor" : "none"} /><circle cx="12" cy="12" r="7.5" /><path d="M12 1.5v3M12 19.5v3M1.5 12h3M19.5 12h3" /></svg>
      </button>

      <div className={styles.status} role="status">
        {notice
          ? notice
          : status.loading
            ? "Updating readings…"
            : status.error
              ? status.error
              : status.recorded
                ? `Recorded data. ${status.recorded}`
                : source === "stations"
                  ? scale === "in"
                    ? `${points.length} CPCB stations · official Indian AQI (24-hour average)`
                    : `${points.length} monitoring stations · live US AQI (WAQI). Tap one for PM₂.₅ and PM₁₀`
                  : `${points.length} locations · estimated by the Open-Meteo model`}
      </div>

      <div className={styles.legendBox}>
        <div className={styles.legend} aria-label={`${SCALE_NAME[scale]} colour scale`}>
          {scaleLegend(scale).map((b) => (
            <span key={b.label} style={{ background: b.color, color: inkOn(b.color) }} title={b.label}>
              {b.upTo}
            </span>
          ))}
        </div>
        {layers.fires && fires?.available && <span className={styles.legendNote}><i className={styles.fireDot} /> Active fire (NASA FIRMS)</span>}
        {layers.wind && wind.length > 0 && <span className={styles.legendNote}>→ Wind direction and speed</span>}
      </div>
    </div>
  );
}

function RankList({ title, rows, scale, unit, onPick }: { title: string; rows: { p: MapPoint; v: number; a: number }[]; scale: Scale; unit: string; onPick: (p: MapPoint) => void }) {
  return (
    <div>
      <p className={styles.rankTitle}>{title}</p>
      <ol className={styles.rankList}>
        {rows.map(({ p, v, a }) => {
          const c = scaleColor(scale, a);
          return (
            <li key={`${p.latitude},${p.longitude}`}>
              <button type="button" onClick={() => onPick(p)}>
                <span className={styles.rankName}>
                  {p.name ?? `${p.latitude.toFixed(2)}, ${p.longitude.toFixed(2)}`}
                  {p.city && <small>{p.city}</small>}
                </span>
                <span className={`${styles.rankVal} num`} style={{ background: c, color: inkOn(c) }} title={unit ? `${Math.round(v)}${unit}` : undefined}>
                  {Math.round(v)}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function Reading({ label, value, who, aqi, scale }: { label: string; value: number | null; who: number; aqi: number | null; scale: Scale }) {
  const color = scaleColor(scale, aqi);
  const ratio = value == null ? 0 : Math.min(value / (who * 4), 1);
  return (
    <div className={styles.reading}>
      <dt>{label}</dt>
      <dd>
        <span className="num"><strong>{fmt(value, 1)}</strong> µg/m³</span>
        <span className={styles.bar} aria-hidden="true">
          <span style={{ width: `${ratio * 100}%`, background: aqi == null ? "var(--ink-3)" : color }} />
          <i style={{ left: "25%" }} />
        </span>
        <span className={styles.readingNote}>{value == null ? "not reported" : `${fmt(value / who, 1)}× WHO guideline`}</span>
      </dd>
    </div>
  );
}
