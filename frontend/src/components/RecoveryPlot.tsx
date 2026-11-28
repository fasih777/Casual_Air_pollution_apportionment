import type { SyntheticRow } from "@/lib/api";
import { SOURCES } from "@/lib/sources";
import styles from "./RecoveryPlot.module.css";

const MARKS = ["ring", "square", "diamond", "dot"] as const;

/** Dot plot: correlation with the true source signal, per source and method. */
export default function RecoveryPlot({ rows }: { rows: SyntheticRow[] }) {
  const W = 640;
  const left = 110;
  const right = 16;
  const rowH = 54;
  const top = 26;
  const H = top + rowH * SOURCES.length + 30;
  const x = (r: number) => left + r * (W - left - right);

  const mark = (kind: (typeof MARKS)[number], cx: number, cy: number) => {
    switch (kind) {
      case "ring":
        return <circle cx={cx} cy={cy} r={5} className={styles.ring} />;
      case "square":
        return <rect x={cx - 4.5} y={cy - 4.5} width={9} height={9} className={styles.square} />;
      case "diamond":
        return <path d={`M${cx},${cy - 6} L${cx + 6},${cy} L${cx},${cy + 6} L${cx - 6},${cy} Z`} className={styles.diamond} />;
      default:
        return <circle cx={cx} cy={cy} r={7} className={styles.dot} />;
    }
  };

  return (
    <figure className={styles.fig}>
      <svg viewBox={`0 0 ${W} ${H}`} className={styles.svg} role="img" aria-label={rows.map((r) => `${r.method}: ${SOURCES.map((s) => `${s.short} ${r.values[s.key]?.[0] ?? "undefined"}`).join(", ")}`).join(". ")}>
        {[0, 0.25, 0.5, 0.75, 1].map((v) => (
          <g key={v}>
            <line x1={x(v)} x2={x(v)} y1={top - 8} y2={H - 26} className={styles.grid} />
            <text x={x(v)} y={H - 8} textAnchor="middle" className={styles.tick}>{v.toFixed(2)}</text>
          </g>
        ))}
        <text x={left} y={12} className={styles.axis}>Correlation with the true source contribution (1 = perfect)</text>
        {SOURCES.map((src, i) => {
          const cy = top + rowH * i + rowH / 2;
          return (
            <g key={src.key}>
              <line x1={left} x2={W - right} y1={cy} y2={cy} className={styles.row} />
              <circle cx={12} cy={cy} r={5} fill={src.color} />
              <text x={24} y={cy} dominantBaseline="middle" className={styles.src}>{src.short}</text>
              {rows.map((r, j) => {
                const v = r.values[src.key];
                const yy = cy + (j - (rows.length - 1) / 2) * 7;
                if (!v) {
                  return j === 0 ? (
                    <text key={r.method} x={x(0) + 6} y={yy} dominantBaseline="middle" className={styles.undef}>proxy clamped to zero</text>
                  ) : null;
                }
                return (
                  <g key={r.method}>
                    <line x1={x(Math.max(v[0] - v[1], 0))} x2={x(Math.min(v[0] + v[1], 1))} y1={yy} y2={yy} className={styles.err} />
                    {mark(MARKS[j] ?? "dot", x(v[0]), yy)}
                  </g>
                );
              })}
            </g>
          );
        })}
      </svg>
      <figcaption className={styles.legend}>
        {rows.map((r, j) => (
          <span key={r.method} data-ours={!!r.ours}>
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">{mark(MARKS[j] ?? "dot", 8, 8)}</svg>
            {r.method}
          </span>
        ))}
      </figcaption>
    </figure>
  );
}
