"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import LocationPicker from "./LocationPicker";
import ThemeToggle from "./ThemeToggle";
import DataModeIndicator from "./DataModeIndicator";
import styles from "./TopBar.module.css";

const NAV = [
  { href: "/", label: "Explorer" },
  { href: "/history", label: "History" },
  { href: "/analysis", label: "Causal analysis" },
  { href: "/scenarios", label: "Scenarios" },
  { href: "/method", label: "Method" },
];

export function Mark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" aria-hidden="true">
      <circle cx="9" cy="10" r="5.5" fill="var(--src-traffic)" />
      <circle cx="20" cy="7.5" r="3" fill="var(--src-industry)" />
      <circle cx="19.5" cy="18.5" r="6" fill="var(--src-dust)" />
      <circle cx="7.5" cy="21.5" r="3.5" fill="var(--src-biomass)" />
    </svg>
  );
}

export default function TopBar() {
  const path = usePathname();
  return (
    <header className={styles.bar}>
      <div className={`wrap ${styles.row}`}>
        <Link href="/" className={styles.brand} aria-label="Causal Air Apportionment, home">
          <Mark />
          <span className={styles.brandText}>
            <span className={styles.brandName}>Causal Air</span>
            <span className={styles.brandSub}>Apportionment</span>
          </span>
        </Link>
        <nav className={styles.nav} aria-label="Main">
          {NAV.map((n) => {
            const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
            return (
              <Link key={n.href} href={n.href} className={styles.link} aria-current={active ? "page" : undefined}>
                {n.label}
              </Link>
            );
          })}
        </nav>
        <div className={styles.tools}>
          <DataModeIndicator />
          <LocationPicker />
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
