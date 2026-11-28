"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import styles from "./LineChart.module.css";

export type Series = { name: string; color: string; points: { t: number; v: number | null }[]; width?: number; dashed?: boolean };
type Props = {
  series: Series[];
  height?: number;
  yLabel: string;
  refLine?: { value: number; label: string };
  formatX?: (t: number) => string;
  formatTip?: (t: number) => string;
};

const niceMax = (v: number) => {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(v, 1))));
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * p >= v) return m * p;
  return 10 * p;
};

/** Responsive SVG time-series chart with a hover crosshair. */
export default function LineChart({ series, height = 320, yLabel, refLine, formatX, formatTip }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(800);
  const [hover, setHover] = useState<number | null>(null);

  useEffect(() => {
    if (!box.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, e.contentRect.width)));
    ro.observe(box.current);
    return () => ro.disconnect();
  }, []);

  const m = { l: 44, r: 12, t: 16, b: 30 };
  const iw = w - m.l - m.r;
  const ih = height - m.t - m.b;

  const { t0, t1, yMax, times } = useMemo(() => {
    const all = series.flatMap((s) => s.points);
    const ts = all.map((p) => p.t);
    const vs = all.map((p) => p.v ?? 0);
    const times = Array.from(new Set(series[0]?.points.map((p) => p.t) ?? [])).sort((a, b) => a - b);
    return {
      t0: Math.min(...ts),
      t1: Math.max(...ts),
      yMax: niceMax(Math.max(...vs, refLine?.value ?? 0) * 1.05),
      times,
    };
  }, [series, refLine]);

  const x = (t: number) => m.l + ((t - t0) / Math.max(t1 - t0, 1)) * iw;
  const y = (v: number) => m.t + ih - (v / yMax) * ih;

  const path = (pts: Series["points"]) => {
    let d = "";
    let pen = false;
    for (const p of pts) {
      if (p.v == null) {
        pen = false;
        continue;
      }
      d += `${pen ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`;
      pen = true;
    }
    return d;
  };

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * yMax);
  const xTickCount = Math.max(2, Math.min(7, Math.floor(iw / 120)));
  const xTicks = Array.from({ length: xTickCount }, (_, i) => t0 + ((t1 - t0) * i) / (xTickCount - 1));

  const onMove = (e: React.PointerEvent<SVGRectElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const t = t0 + ((e.clientX - rect.left) / rect.width) * (t1 - t0);
    let best = times[0];
    for (const tt of times) if (Math.abs(tt - t) < Math.abs(best - t)) best = tt;
    setHover(best);
  };

  const hoverValues = hover == null ? [] : series.map((s) => ({ s, v: s.points.find((p) => p.t === hover)?.v ?? null }));
  const tipLeft = hover == null ? 0 : x(hover);

  if (!times.length) return null;

  return (
    <div ref={box} className={styles.box}>
      <svg width={w} height={height} role="img" aria-label={`${yLabel} over time: ${series.map((s) => s.name).join(" and ")}`}>
        {yTicks.map((v) => (
          <g key={v}>
            <line x1={m.l} x2={w - m.r} y1={y(v)} y2={y(v)} className={styles.grid} />
            <text x={m.l - 8} y={y(v)} className={styles.tick} textAnchor="end" dominantBaseline="middle">
              {Math.round(v)}
            </text>
          </g>
        ))}
        {xTicks.map((t) => (
          <text key={t} x={x(t)} y={height - 8} className={styles.tick} textAnchor="middle">
            {formatX ? formatX(t) : new Date(t).toLocaleDateString()}
          </text>
        ))}
        <text x={m.l} y={10} className={styles.axisLabel}>{yLabel}</text>
        {refLine && (
          <g>
            <line x1={m.l} x2={w - m.r} y1={y(refLine.value)} y2={y(refLine.value)} className={styles.ref} />
            <text x={m.l + 6} y={y(refLine.value) - 6} className={styles.refLabel}>{refLine.label}</text>
          </g>
        )}
        {series.map((s) => (
          <path key={s.name} d={path(s.points)} fill="none" stroke={s.color} strokeWidth={s.width ?? 1.8} strokeDasharray={s.dashed ? "4 3" : undefined} strokeLinejoin="round" />
        ))}
        {hover != null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={m.t} y2={m.t + ih} className={styles.cross} />
            {hoverValues.map(({ s, v }) => v != null && <circle key={s.name} cx={x(hover)} cy={y(v)} r={4} fill={s.color} stroke="var(--bg)" strokeWidth={2} />)}
          </g>
        )}
        <rect x={m.l} y={m.t} width={iw} height={ih} fill="transparent" onPointerMove={onMove} onPointerLeave={() => setHover(null)} style={{ touchAction: "pan-y" }} />
      </svg>
      {hover != null && (
        <div className={styles.tip} style={{ left: Math.min(Math.max(tipLeft, 90), w - 90) }} aria-hidden="true">
          <div className={styles.tipTime}>{formatTip ? formatTip(hover) : new Date(hover).toLocaleString()}</div>
          {hoverValues.map(({ s, v }) => (
            <div key={s.name} className={styles.tipRow}>
              <span className={styles.tipKey} style={{ background: s.color }} />
              {s.name} <strong className="num">{v == null ? "n/a" : v.toFixed(1)}</strong>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
