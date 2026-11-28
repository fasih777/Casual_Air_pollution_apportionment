"use client";
import { useApi } from "@/lib/useApi";
import type { Meta } from "@/lib/api";
import styles from "./DataModeIndicator.module.css";

export default function DataModeIndicator() {
  const { data, error } = useApi<Meta>("/api/v1/meta");
  const state = error ? "down" : data?.data_mode === "offline" ? "offline" : data ? "live" : "loading";
  const text = { down: "Backend offline", offline: "Recorded data", live: "Live data", loading: "Connecting" }[state];
  const title = {
    down: "The backend is not responding. Start it with start.bat.",
    offline: "Offline mode: the app serves recorded snapshots and history.",
    live: "Live mode: data comes from Open-Meteo, with recorded data as a fallback.",
    loading: "Checking the backend",
  }[state];
  return (
    <span className={styles.pill} data-state={state} title={title}>
      <span className={styles.dot} aria-hidden="true" />
      <span className={styles.text}>{text}</span>
    </span>
  );
}
