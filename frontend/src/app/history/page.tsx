"use client";
import { useMemo, useState } from "react";
import LineChart from "@/components/LineChart";
import { ErrorPanel, Skeleton } from "@/components/StatePanel";
import type { HistoryResponse } from "@/lib/api";
import { pmToAqi, readScale, SCALE_NAME, scaleLegend, WHO_PM25_24H } from "@/lib/aqi";
import { useScale } from "@/lib/scale";
import { fmt, formatWhen } from "@/lib/format";
import { usePlace } from "@/lib/location";
import { useApi } from "@/lib/useApi";
import s from "./history.module.css";

const RANGES = [7, 14, 30, 90];

export default function HistoryPage() {
  const { place, ready } = usePlace();
  const { scale } = useScale();
  const [days, setDays] = useState(30);
  const { data, error, loading, retry } = useApi<HistoryResponse>(ready ? "/api/v1/history" : null, { latitude: place.latitude, longitude: place.longitude, days });

  const points = useMemo(
    () => (data?.history ?? []).map((p) => ({ ...p, t: new Date(p.timestamp).getTime() })).filter((p) => Number.isFinite(p.t)).sort((a, b) => a.t - b.t),
    [data],
  );

  const stats = useMemo(() => {
    const pm = points.map((p) => p.pm2_5).filter((v): v is number => v != null);
    if (!pm.length) return null;
    const byDay = new Map<string, number[]>();
    const byHour = Array.from({ length: 24 }, () => [] as number[]);
    points.forEach((p) => {
      if (p.pm2_5 == null) return;
      const d = new Date(p.t);
      const key = d.toISOString().slice(0, 10);
      byDay.set(key, [...(byDay.get(key) ?? []), p.pm2_5]);
      byHour[d.getHours()].push(p.pm2_5);
    });
    const mean = (a: number[]) => a.reduce((x, y) => x + y, 0) / a.length;
    const daily = Array.from(byDay, ([day, v]) => ({ day, mean: mean(v) }));
    const worst = daily.reduce((a, b) => (b.mean > a.mean ? b : a), daily[0]);
    const hourly = byHour.map((v, h) => ({ h, mean: v.length ? mean(v) : null }));
    return {
      mean: mean(pm),
      peak: Math.max(...pm),
      daysOver: daily.filter((d) => d.mean > WHO_PM25_24H).length,
      totalDays: daily.length,
      worst,
      daily,
      hourly,
    };
  }, [points]);

  const csv = () => {
    const rows = ["timestamp,pm2_5,pm10,us_aqi", ...points.map((p) => [p.timestamp, p.pm2_5 ?? "", p.pm10 ?? "", p.us_aqi ?? ""].join(","))];
    const url = URL.createObjectURL(new Blob([rows.join("\n")], { type: "text/csv" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `pm-history-${place.label.split(",")[0].toLowerCase().replace(/\s+/g, "-")}-${days}d.csv` });
    a.click();
    URL.revokeObjectURL(url);
  };

  const recorded = data?.data_status?.mode === "recorded";
  const hourMax = Math.max(...(stats?.hourly.map((h) => h.mean ?? 0) ?? [1]), 1);
  const peakHour = stats?.hourly.reduce((a, b) => ((b.mean ?? -1) > (a.mean ?? -1) ? b : a));
  const cleanHour = stats?.hourly.reduce((a, b) => (b.mean != null && b.mean < (a.mean ?? Infinity) ? b : a));

  return (
    <div className="wrap">
      <header className={`page-head ${s.head}`}>
        <div>
          <h1>{place.label.split(",")[0]} over time</h1>
          <p>Hourly PM₂.₅ and PM₁₀, how often the air broke the WHO guideline, and when in the day it is worst.</p>
        </div>
        <div className={s.controls}>
          <div className={s.seg} role="radiogroup" aria-label="Time range">
            {RANGES.map((r) => (
              <button key={r} type="button" role="radio" aria-checked={days === r} onClick={() => setDays(r)}>
                {r} days
              </button>
            ))}
          </div>
          <button type="button" className="btn" onClick={csv} disabled={!points.length}>Download CSV</button>
        </div>
      </header>

      {recorded && (
        <div className="notice" role="status" style={{ marginBottom: 24 }}>
          <span aria-hidden="true">◷</span>
          <span>
            <strong>Recorded history.</strong> {data?.data_status.reason} Showing the latest {days} recorded days, up to {formatWhen(points.at(-1)?.timestamp)}.
          </span>
        </div>
      )}

      {error && !data ? (
        <ErrorPanel title={`No history for ${place.label}`} message={error} onRetry={retry} />
      ) : (
        <>
          <dl className={s.stats}>
            <div>
              <dt className="label">Average PM₂.₅</dt>
              <dd className="num">{stats ? fmt(stats.mean, 1) : <Skeleton h={36} w={90} />}<small>µg/m³</small></dd>
            </div>
            <div>
              <dt className="label">Highest hour</dt>
              <dd className="num">{stats ? fmt(stats.peak, 0) : <Skeleton h={36} w={90} />}<small>µg/m³</small></dd>
            </div>
            <div>
              <dt className="label">Days above WHO guideline</dt>
              <dd className="num">{stats ? `${stats.daysOver}` : <Skeleton h={36} w={90} />}<small>{stats ? `of ${stats.totalDays}` : ""}</small></dd>
            </div>
            <div>
              <dt className="label">Worst day</dt>
              <dd className="num">
                {stats ? fmt(stats.worst.mean, 0) : <Skeleton h={36} w={90} />}
                <small>{stats ? `µg/m³ on ${new Date(stats.worst.day).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}` : ""}</small>
              </dd>
            </div>
          </dl>

          <section className={s.chartSection} aria-labelledby="trend-h">
            <div className={s.chartHead}>
              <h2 id="trend-h" className="section-title">Hourly concentration</h2>
              <ul className={s.key}>
                <li><span style={{ background: "var(--ink)" }} />PM₂.₅</li>
                <li><span style={{ background: "var(--src-dust)" }} />PM₁₀</li>
              </ul>
            </div>
            {loading && !data ? (
              <Skeleton h={320} />
            ) : points.length ? (
              <LineChart
                yLabel="µg/m³"
                refLine={{ value: WHO_PM25_24H, label: "WHO PM₂.₅ guideline" }}
                series={[
                  { name: "PM₁₀", color: "var(--src-dust)", points: points.map((p) => ({ t: p.t, v: p.pm10 })), width: 1.2 },
                  { name: "PM₂.₅", color: "var(--ink)", points: points.map((p) => ({ t: p.t, v: p.pm2_5 })), width: 1.8 },
                ]}
                formatX={(t) => new Date(t).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}
                formatTip={(t) => new Date(t).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}
              />
            ) : (
              <p className="muted">No readings in this range.</p>
            )}
          </section>

          {stats && (
            <div className={s.split}>
              <section aria-labelledby="days-h">
                <h2 id="days-h" className="section-title">Daily air quality</h2>
                <p className="section-lede">Each square is one day, coloured by the {SCALE_NAME[scale]} of its average PM₂.₅.</p>
                <ol className={s.days}>
                  {stats.daily.map((d) => {
                    const aqi = pmToAqi(scale, "pm2_5", d.mean);
                    const band = readScale(scale, aqi)!;
                    return (
                      <li key={d.day} style={{ background: band.color }} title={`${new Date(d.day).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}: ${fmt(d.mean, 1)} µg/m³, ${SCALE_NAME[scale]} ${aqi} (${band.label})`}>
                        <span className="sr-only">{d.day}: AQI {aqi}, {band.label}</span>
                      </li>
                    );
                  })}
                </ol>
                <ul className={s.aqiKey}>
                  {scaleLegend(scale).map((b) => (
                    <li key={b.label}><span style={{ background: b.color }} />{b.label}</li>
                  ))}
                </ul>
              </section>

              <section aria-labelledby="hours-h">
                <h2 id="hours-h" className="section-title">Time of day</h2>
                <p className="section-lede">
                  Average PM₂.₅ for each hour (your local time). Worst around {peakHour ? `${peakHour.h}:00` : "—"}, cleanest around {cleanHour ? `${cleanHour.h}:00` : "—"}. Evening peaks usually come from traffic and a shallow night-time boundary layer trapping smoke.
                </p>
                <div className={s.hours} role="img" aria-label={`Average PM2.5 by hour. Highest at ${peakHour?.h}:00.`}>
                  {stats.hourly.map((h) => (
                    <div key={h.h} className={s.hourCol} title={`${h.h}:00, ${fmt(h.mean, 1)} µg/m³`}>
                      <span className={s.hourBar} data-peak={h.h === peakHour?.h} style={{ height: `${((h.mean ?? 0) / hourMax) * 100}%` }} />
                    </div>
                  ))}
                </div>
                <div className={s.hourAxis} aria-hidden="true">
                  <span>0:00</span><span>6:00</span><span>12:00</span><span>18:00</span><span>23:00</span>
                </div>
              </section>
            </div>
          )}

          {data && <p className={s.source}>Source: {data.source}. {points.length} hourly readings.</p>}
        </>
      )}
    </div>
  );
}
