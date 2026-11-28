import { SOURCES, type SourceKey } from "@/lib/sources";
import styles from "./SourceBar.module.css";

/** A 100% stacked bar of source shares. */
export default function SourceBar({ shares, height = 14, label }: { shares: Record<SourceKey, number>; height?: number; label: string }) {
  const text = SOURCES.map((s) => `${s.short} ${Math.round(shares[s.key] * 100)}%`).join(", ");
  return (
    <div className={styles.bar} style={{ height }} role="img" aria-label={`${label}: ${text}`}>
      {SOURCES.map((s) =>
        shares[s.key] > 0 ? <span key={s.key} className={styles.seg} style={{ flexGrow: shares[s.key], background: s.color }} /> : null,
      )}
    </div>
  );
}
