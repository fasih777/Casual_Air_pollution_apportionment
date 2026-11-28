"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import MapOverlay from "@/components/MapOverlay";
import AirBuddy from "@/components/AirBuddy";
import ParticleField from "@/components/ParticleField";
import SourceBar from "@/components/SourceBar";
import { ErrorPanel, Skeleton } from "@/components/StatePanel";
import type { AirQualityResponse, MapPoint, Meta } from "@/lib/api";
import { aqiBand, MOODS, pm25ToAqi, readScale, WHO_PM10_24H, WHO_PM25_24H, type Scale } from "@/lib/aqi";
import { fmt, formatWhen, relativeAge } from "@/lib/format";
import { usePlace } from "@/lib/location";
import { useScale } from "@/lib/scale";
import { SOURCES, sharesFromPercentages } from "@/lib/sources";
import { useApi } from "@/lib/useApi";
import s from "./explorer.module.css";

const MapView = dynamic(() => import("@/components/MapView"), { ssr: false, loading: () => <Skeleton h={280} /> });

const POLLUTANTS: { key: string; name: string; who: number | null }[] = [
  { key: "pm2_5", name: "PM₂.₅", who: 15 },
  { key: "pm10", name: "PM₁₀", who: 45 },
  { key: "nitrogen_dioxide", name: "Nitrogen dioxide (NO₂)", who: 25 },
  { key: "sulphur_dioxide", name: "Sulphur dioxide (SO₂)", who: 40 },
  { key: "carbon_monoxide", name: "Carbon monoxide (CO)", who: 4000 },
  { key: "dust", name: "Mineral dust", who: null },
];

export default function Explorer() {
  const { place, setPlace, ready, status, locate } = usePlace();
  const { data, error, loading, retry } = useApi<AirQualityResponse>(ready ? "/api/v1/air-quality" : null, {
    latitude: place.latitude,
    longitude: place.longitude,
    label: place.label,
  });
  const meta = useApi<Meta>(error ? "/api/v1/meta" : null);

  const shares = useMemo(() => sharesFromPercentages(data?.attribution.percentages ?? {}), [data]);
  const aqi = data?.air_quality.us_aqi ?? null;
  const band = aqiBand(aqi);
  const indiaAqi = data?.air_quality.india_aqi ?? null;
  const { scale, setScale } = useScale();
  const activeScale: Scale = scale === "in" && indiaAqi != null ? "in" : "us";
  const reading = readScale(activeScale, activeScale === "in" ? indiaAqi : aqi);
  const station = data?.station;
  // PM shown with the same averaging as the AQI on screen: 24-hour for Indian AQI, NowCast for US AQI.
  const pmView = station?.pm_views?.[activeScale];
  const pm25 = pmView ? pmView.pm2_5 : data?.air_quality.concentrations.pm2_5 ?? null;
  const pm10 = pmView ? pmView.pm10 : data?.air_quality.concentrations.pm10 ?? null;
  const isCity = station?.available && station.area === "city";
  const hourPm = station?.pm_views?.hour;
  const mood = reading?.mood ?? MOODS.good;
  const dotColors = useMemo(() => ({ light: mood.dots, dark: mood.dotsDark }), [mood]);
  const recorded = data?.data_status?.mode === "recorded";
  const [mapOpen, setMapOpen] = useState(false);
  const closeMap = useCallback(() => setMapOpen(false), []);
  const homeReading = useMemo<MapPoint | null>(
    () =>
      data
        ? {
            name: place.label,
            latitude: data.location.latitude,
            longitude: data.location.longitude,
            kind: "city",
            us_aqi: data.air_quality.us_aqi,
            india_aqi: data.air_quality.india_aqi ?? null,
            pm2_5: data.air_quality.concentrations.pm2_5 ?? null,
            pm10: data.air_quality.concentrations.pm10 ?? null,
            observed_at: data.observed_at,
          }
        : null,
    [data, place.label],
  );

  if (error && !data) {
    const recordedPlaces = meta.data?.recorded_locations ?? [];
    return (
      <div className="wrap">
        <ErrorPanel title={`No air-quality reading for ${place.label}`} message={error} onRetry={retry}>
          {recordedPlaces.length > 0 && (
            <div className={s.recoveryList}>
              <p className="label">These locations work offline:</p>
              <div className={s.recoveryChips}>
                {recordedPlaces.map((r) => (
                  <button key={r.label} type="button" className="btn" onClick={() => setPlace({ label: r.label ?? "Recorded location", latitude: r.latitude, longitude: r.longitude })}>
                    {r.label}
                  </button>
                ))}
              </div>
            </div>
          )}
        </ErrorPanel>
      </div>
    );
  }

  const ranked = SOURCES.map((src) => ({ ...src, share: shares[src.key], raw: data?.attribution.raw_scores[src.apiName] ?? 0 })).sort((a, b) => b.share - a.share);

  return (
    <>
      {recorded && (
        <div className="wrap" style={{ paddingTop: 16 }}>
          <div className="notice" role="status">
            <span aria-hidden="true">◷</span>
            <span>
              <strong>Recorded data.</strong> {data?.data_status.reason} Showing the reading captured for {data?.data_status.recorded_label ?? "the nearest recorded location"} on {formatWhen(data?.observed_at)}.
            </span>
          </div>
        </div>
      )}

      {(status === "denied" || status === "unsupported") && (
        <div className="wrap" style={{ paddingTop: 16 }}>
          <div className="notice" role="status">
            <span aria-hidden="true">⌖</span>
            <span>
              <strong>Location is off.</strong> Showing {place.label}. To see the air where you are, allow location for this site in your browser’s address bar, then{" "}
              <button type="button" className={s.inlineBtn} onClick={locate}>try again</button>.
            </span>
          </div>
        </div>
      )}

      <section
        className={s.hero}
        data-mood={data ? mood.key : "none"}
        style={{ "--mood": mood.accent, "--mood-dark": mood.accentDark, "--bg-a": mood.bg[0], "--bg-b": mood.bg[1] } as React.CSSProperties}
        aria-busy={loading || !ready}
      >
        {data && pm25 != null && <ParticleField pm25={pm25} colors={dotColors} />}
        <div className={`wrap ${s.heroTools}`}>
          <button type="button" className={s.mapBtn} onClick={() => setMapOpen(true)} aria-haspopup="dialog">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" aria-hidden="true">
              <path d="M9 4 3 6.5v13.5L9 17.5l6 2.5 6-2.5V4l-6 2.5L9 4Z" />
              <path d="M9 4v13.5M15 6.5V20" />
            </svg>
            Map
          </button>
        </div>

        <div className={`wrap ${s.heroGrid}`}>
          <div className={s.heroText}>
            <p className={s.kicker}>
              {status === "locating" ? (
                <span className={s.locating}>Finding your location…</span>
              ) : (
                <>
                  {place.current && (
                    <span className={s.here}>
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2a7 7 0 0 0-7 7c0 5.3 7 13 7 13s7-7.7 7-13a7 7 0 0 0-7-7Zm0 9.5A2.5 2.5 0 1 1 12 6.5a2.5 2.5 0 0 1 0 5Z" /></svg>
                      You are here
                    </span>
                  )}
                  Air quality now in
                </>
              )}
            </p>
            <h1 className={s.place}>{status === "locating" ? " " : place.label}</h1>

            {(loading && !data) || !ready ? (
              <div className={s.readout}>
                <Skeleton h={130} w={260} />
              </div>
            ) : data ? (
              <>
                <div className={s.readout}>
                  <span className={`${s.aqiNum} num`}>{reading ? Math.round(reading.value!) : "—"}</span>
                  <span className={s.aqiSide}>
                    <span className={s.category}>{reading?.label ?? "No reading"}</span>
                    <span className={s.scaleSwitch} role="radiogroup" aria-label="AQI scale">
                      <button type="button" role="radio" aria-checked={activeScale === "in"} disabled={indiaAqi == null} onClick={() => setScale("in")} title={indiaAqi == null ? "Indian AQI needs a station reading" : "India National AQI (CPCB)"}>
                        Indian AQI
                      </button>
                      <button type="button" role="radio" aria-checked={activeScale === "us"} onClick={() => setScale("us")} title="US EPA AQI">
                        US AQI
                      </button>
                    </span>
                  </span>
                </div>

                <dl className={s.pms}>
                  <div>
                    <dt>PM₂.₅{pmView && <small className={s.pmAvg}>{pmView.label}</small>}</dt>
                    <dd className="num">{fmt(pm25, 1)}<small>µg/m³</small></dd>
                    <dd className={s.pmNote}>{pm25 == null ? "" : pm25 > WHO_PM25_24H ? `${fmt(pm25 / WHO_PM25_24H, 1)}× WHO limit` : "Within WHO limit"}</dd>
                  </div>
                  <div>
                    <dt>PM₁₀{pmView && <small className={s.pmAvg}>{activeScale === "us" ? "24-hour average" : pmView.label}</small>}</dt>
                    <dd className="num">{fmt(pm10, 1)}<small>µg/m³</small></dd>
                    <dd className={s.pmNote}>{pm10 == null ? "" : pm10 > WHO_PM10_24H ? `${fmt(pm10 / WHO_PM10_24H, 1)}× WHO limit` : "Within WHO limit"}</dd>
                  </div>
                </dl>

                {isCity && station ? (
                  <div className={s.sourceBox}>
                    <p className={s.sourceLine}>
                      <span className={s.liveDot} aria-hidden="true" />
                      <span>
                        Official CPCB data: <strong>average of {station.station_count} station{station.station_count === 1 ? "" : "s"} in {station.city}</strong>
                        {(() => {
                          const vals = activeScale === "in"
                            ? (station.india_range ?? [])
                            : (station.stations_used ?? []).filter((u) => u.us_aqi != null && !u.excluded).map((u) => u.us_aqi as number);
                          if (vals.length < 2) return "";
                          return ` (${activeScale === "in" ? "Indian" : "US"} AQI ranges ${Math.min(...vals)}–${Math.max(...vals)} across stations)`;
                        })()}
                      </span>
                    </p>
                    <p className={s.basisNote}>
                      {activeScale === "in"
                        ? `Indian AQI: CPCB's National AQI for each station (24-hour average), averaged across the city the way CPCB's daily bulletin does${station.india_observed_at ? `. Updated ${formatWhen(station.india_observed_at)}` : ""}.`
                        : `US AQI: ${station.us_basis}${station.pm_observed_at ? `, latest hour ${formatWhen(station.pm_observed_at)}` : ""}.`}
                      {activeScale === "us" && hourPm?.pm2_5 != null && (
                        <> Last hour alone: PM₂.₅ {fmt(hourPm.pm2_5, 1)} µg/m³ (US AQI {pm25ToAqi(hourPm.pm2_5)}).</>
                      )}
                    </p>
                    <details className={s.used}>
                      <summary>Stations used ({station.stations_used?.length ?? 0})</summary>
                      <div className="scroll-x">
                        <table>
                          <thead>
                            <tr><th>Station</th><th className="num">km</th><th className="num">Indian AQI</th><th className="num">PM₂.₅ 24 h</th><th className="num">US AQI</th><th>Updated</th></tr>
                          </thead>
                          <tbody>
                            {station.stations_used?.map((u) => (
                              <tr key={u.station} data-excluded={u.excluded || undefined}>
                                <td>{u.station}</td>
                                <td className="num">{u.distance_km}</td>
                                <td className="num">{u.india_aqi ?? "—"}</td>
                                <td className="num">{u.pm2_5 ?? "—"}</td>
                                <td className="num" title={u.excluded ? "Left out: far from the city median (likely a faulty sensor)" : u.pm2_5_nowcast != null ? `NowCast PM2.5 ${u.pm2_5_nowcast} µg/m³` : "No recent hourly data"}>
                                  {u.us_aqi ?? "—"}{u.excluded ? " ✕" : ""}
                                </td>
                                <td>{relativeAge(u.observed_at)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </details>
                    <details className={s.used}>
                      <summary>Why can this differ from IQAir, AQI.in or Google?</summary>
                      <ul className={s.whyList}>
                        <li>We use only official CPCB monitors. IQAir and AQI.in add low-cost private sensors, which often read higher, especially in humid air.</li>
                        <li>IQAir&rsquo;s &ldquo;AQI⁺&rdquo; uses the last single hour. We use the US EPA&rsquo;s NowCast (last 12 hours, weighted to recent hours), which is EPA&rsquo;s official real-time method. In the evening, when smog builds quickly, the single-hour value runs higher.</li>
                        <li>Google shows its own &ldquo;Universal AQI&rdquo; (higher is cleaner) or a model estimate, not CPCB&rsquo;s figure.</li>
                        <li>CPCB&rsquo;s feed reaches us about 1 hour after measurement.</li>
                      </ul>
                    </details>
                  </div>
                ) : station?.available ? (
                  <div className={s.sourceBox}>
                    <p className={s.sourceLine}>
                      <span className={s.liveDot} aria-hidden="true" />
                      <span>
                        Measured: <strong>{station.station}</strong>
                        {`, ${station.distance_km} km away`}
                        {(station.stations_used?.length ?? 0) > 1 ? ` and ${station.stations_used!.length - 1} more nearby` : ""}
                      </span>
                    </p>
                    <p className={s.basisNote}>
                      {`No CPCB station within 30 km. Values are the latest hourly readings from nearby reference monitors${station.pm_observed_at ? ` (${formatWhen(station.pm_observed_at)})` : ""}.`}
                    </p>
                  </div>
                ) : (
                  <p className={s.sourceLine} data-estimate="true">
                    No monitoring station within 25 km. Estimated from a satellite-based model, so it can differ from station apps.
                  </p>
                )}
                <p className={s.when}>
                  {recorded ? "Recorded" : "Updated"} {formatWhen(data.observed_at)}
                  {!recorded && data.observed_at ? ` (${relativeAge(data.observed_at)})` : ""}
                </p>
              </>
            ) : null}
          </div>

          {data && (
            <figure className={s.buddyWrap}>
              <blockquote className={s.bubble}>{mood.say}</blockquote>
              <AirBuddy mood={mood.key} label={`Cartoon boy: ${reading?.label ?? ""}. ${mood.say}`} />
            </figure>
          )}
        </div>
      </section>

      {reading && <p className={`wrap ${s.advice}`}><strong>Health advice:</strong> {reading.advice}</p>}

      <MapOverlay open={mapOpen} onClose={closeMap} home={place} homeReading={homeReading} />

      <div className={`wrap ${s.grid}`}>
        <section className={s.sources} aria-labelledby="src-h">
          <h2 id="src-h" className="section-title">Where it likely comes from</h2>
          <p className="section-lede">
            The screening reads the mix of gases and coarse dust next to the particles. Each source leaves its own trace: exhaust leaves NO₂, power plants leave SO₂, roads and building sites leave coarse dust, burning leaves CO.
          </p>

          {data ? (
            <>
              <SourceBar shares={shares} height={18} label="Screened source shares" />
              <ol className={s.rank}>
                {ranked.map((r) => (
                  <li key={r.key} className={s.rankRow}>
                    <span className={s.rankSwatch} style={{ background: r.color }} aria-hidden="true" />
                    <span className={s.rankName}>
                      <strong>{r.name}</strong>
                      <span className={s.rankTracer}>Traced by {r.tracer}</span>
                    </span>
                    <span className={`${s.rankPct} num`}>{Math.round(r.share * 100)}%</span>
                  </li>
                ))}
              </ol>

              <dl className={s.quality}>
                <div>
                  <dt className="label">Screening confidence</dt>
                  <dd>
                    <span className={s.meter} aria-hidden="true">
                      <span style={{ width: `${data.attribution.confidence * 100}%` }} />
                    </span>
                    <span className="num">{Math.round(data.attribution.confidence * 100)}%</span>
                  </dd>
                </div>
                <div>
                  <dt className="label">Input completeness</dt>
                  <dd>{data.attribution.data_quality}</dd>
                </div>
              </dl>

              <div className="notice" style={{ marginTop: 20 }}>
                <span aria-hidden="true">!</span>
                <span>
                  <strong>A screening estimate, not a measured share.</strong> These percentages come from fixed pollutant ratios. They show which source signal is strongest right now; they are not a laboratory source apportionment or a proven causal effect. <Link href="/analysis">See how the causal method is tested</Link>.
                </span>
              </div>

              <details className={s.evidence}>
                <summary>Why the screening says this</summary>
                <ul>
                  {data.attribution.evidence.map((e) => (
                    <li key={e}>{e}</li>
                  ))}
                </ul>
              </details>
            </>
          ) : (
            <div style={{ display: "grid", gap: 12 }}>
              <Skeleton h={18} />
              {[0, 1, 2, 3].map((i) => <Skeleton key={i} h={44} />)}
            </div>
          )}
        </section>

        <aside className={s.side}>
          <section aria-labelledby="air-h">
            <h2 id="air-h" className="section-title">What’s in the air</h2>
            <p className="section-lede" style={{ marginBottom: 12 }}>Concentrations against WHO 24-hour guidelines.</p>
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">Pollutant</th>
                  <th scope="col" className="r">µg/m³</th>
                  <th scope="col" style={{ width: "34%" }}>vs. guideline</th>
                </tr>
              </thead>
              <tbody>
                {POLLUTANTS.map((p) => {
                  const v = data?.air_quality.concentrations[p.key] ?? null;
                  const ratio = v != null && p.who ? v / p.who : null;
                  return (
                    <tr key={p.key}>
                      <td>{p.name}</td>
                      <td className="r num">{loading && !data ? "…" : v == null ? <span className="muted" title="Not reported by the provider">n/a</span> : fmt(v, v >= 100 ? 0 : 1)}</td>
                      <td>
                        {ratio != null ? (
                          <span className={s.whoBar} title={`${fmt(ratio, 1)}× the guideline of ${p.who} µg/m³`}>
                            <span className={s.whoFill} data-over={ratio > 1} style={{ width: `${Math.min(ratio / 4, 1) * 100}%` }} />
                            <span className={s.whoMark} aria-hidden="true" />
                            <span className="sr-only">{fmt(ratio, 1)} times the guideline</span>
                          </span>
                        ) : (
                          <span className="muted" style={{ fontSize: "var(--fs-xs)" }}>{p.who ? "" : "no guideline"}</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className={s.scaleNote}>The tick marks the guideline; the bar runs to 4× it.</p>
          </section>

          <section aria-labelledby="fire-h" className={s.fire}>
            <h3 id="fire-h" className={s.subhead}>Satellite fire check</h3>
            {data ? (
              data.satellite_proof.available ? (
                <p>
                  <strong className="num">{data.satellite_proof.hotspot_count ?? 0}</strong> active fires within {data.satellite_proof.radius_km} km in the last day, {fmt(data.satellite_proof.frp_sum_mw, 0)} MW total fire power (NASA FIRMS).
                </p>
              ) : (
                <p className="muted">Not available: {data.satellite_proof.reason?.replace(/^NASA_FIRMS_MAP_KEY is not configured$/, "add a free NASA FIRMS key to the backend .env file to enable it")}.</p>
              )
            ) : (
              <Skeleton h={40} />
            )}
          </section>

          <div className={s.map}>
            <MapView
              latitude={data?.location.latitude ?? place.latitude}
              longitude={data?.location.longitude ?? place.longitude}
              color={reading?.color ?? "#888"}
              fireRadiusKm={data?.satellite_proof.available ? data.satellite_proof.radius_km : null}
            />
          </div>
          {data && <p className={s.source}>Source: {data.source}</p>}
        </aside>
      </div>
    </>
  );
}
