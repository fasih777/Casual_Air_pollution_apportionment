import styles from "./Footer.module.css";

export default function Footer() {
  return (
    <footer className={styles.footer}>
      <div className={`wrap ${styles.inner}`}>
        <p>
          Causal Air Apportionment. Final-year B.Tech project in Computer Science.
        </p>
        <p className={styles.small}>
          Air-quality data: Open-Meteo (CAMS/ECMWF), US EPA AQS. Fire data: NASA FIRMS. Map: OpenStreetMap contributors.
        </p>
      </div>
    </footer>
  );
}
