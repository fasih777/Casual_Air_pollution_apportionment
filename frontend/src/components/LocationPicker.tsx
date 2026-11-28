"use client";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { apiGet, type Meta } from "@/lib/api";
import { INDIA_BANDS } from "@/lib/aqi";
import { inkOn } from "@/lib/aqi";

import { QUICK_PLACES, usePlace, type Place } from "@/lib/location";
import { useApi } from "@/lib/useApi";
import styles from "./LocationPicker.module.css";

type Hit = {
  label: string;
  context: string;
  latitude: number;
  longitude: number;
  kind: "city" | "town" | "station" | "locality" | "recent" | "recorded";
  india_aqi?: number | null;
  match?: number;
};
type PlacesResponse = { results: Hit[]; complete: boolean };

const RECENT_KEY = "caa.recent";

function loadRecent(): Hit[] {
  try {
    return JSON.parse(localStorage.getItem(RECENT_KEY) || "[]");
  } catch {
    return [];
  }
}

function saveRecent(hit: Hit) {
  try {
    const list = [{ ...hit, kind: "recent" as const }, ...loadRecent().filter((r) => r.label !== hit.label || r.context !== hit.context)];
    localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, 5)));
  } catch {
    /* storage unavailable */
  }
}

function Highlight({ text, query }: { text: string; query: string }) {
  const q = query.trim().toLowerCase();
  const plain = text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const at = q ? plain.indexOf(q) : -1;
  if (at < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, at)}
      <mark>{text.slice(at, at + q.length)}</mark>
      {text.slice(at + q.length)}
    </>
  );
}

function KindIcon({ kind }: { kind: Hit["kind"] }) {
  const common = { width: 16, height: 16, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.9, "aria-hidden": true } as const;
  if (kind === "station")
    return (
      <svg {...common}><path d="M12 20V10M8 20h8M12 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM6.3 4.3a8 8 0 0 0 0 11.4M17.7 4.3a8 8 0 0 1 0 11.4" /></svg>
    );
  if (kind === "recent") return <svg {...common}><circle cx="12" cy="12" r="8" /><path d="M12 8v4l3 2" /></svg>;
  if (kind === "locality") return <svg {...common}><path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21Z" /><circle cx="12" cy="9.5" r="2.3" /></svg>;
  return <svg {...common}><path d="M4 20V9l5-3v14M9 20V4l6 3v13M15 20v-9l5 2v7M3 20h18" /></svg>;
}

type PickerProps = {
  /** Called instead of changing the site-wide place (used by the map to fly somewhere). */
  onPick?: (p: Place) => void;
  onLocate?: () => void;
  variant?: "bar" | "map";
};

export default function LocationPicker({ onPick, onLocate, variant = "bar" }: PickerProps = {}) {
  const { place, setPlace: setSitePlace, locate: locateSite } = usePlace();
  const setPlace = onPick ?? setSitePlace;
  const locate = onLocate ?? locateSite;
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [more, setMore] = useState<Hit[]>([]);
  const [searchingMore, setSearchingMore] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const [recent, setRecent] = useState<Hit[]>([]);
  const root = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  const meta = useApi<Meta>(open ? "/api/v1/meta" : null);
  const reqId = useRef(0);

  useEffect(() => {
    if (!open) return;
    setRecent(loadRecent());
    input.current?.focus();
    const onClick = (e: MouseEvent) => root.current && !root.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, [open]);

  // Instant local search on every keystroke (lightly debounced).
  useEffect(() => {
    const q = query.trim();
    setMore([]);
    setMoreError(null);
    setActive(0);
    if (!q) {
      setHits([]);
      return;
    }
    const id = ++reqId.current;
    const ctrl = new AbortController();
    const t1 = window.setTimeout(async () => {
      try {
        const res = await apiGet<PlacesResponse>("/api/v1/places", { q, limit: 8, latitude: place.latitude, longitude: place.longitude }, ctrl.signal);
        if (id !== reqId.current) return;
        setHits(res.results);
        // Small localities aren't in the built-in directory: ask OpenStreetMap once the person pauses.
        if (!res.complete && q.length >= 3) {
          window.setTimeout(() => id === reqId.current && searchOnline(q, id, ctrl.signal), 350);
        }
      } catch (err) {
        if ((err as Error).name !== "AbortError" && id === reqId.current) setHits([]);
      }
    }, 80);
    return () => {
      ctrl.abort();
      window.clearTimeout(t1);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  const searchOnline = useCallback(async (q: string, id: number, signal?: AbortSignal) => {
    setSearchingMore(true);
    try {
      const res = await apiGet<Hit[]>("/api/v1/geocode", { q, latitude: place.latitude, longitude: place.longitude }, signal);
      if (id === reqId.current) setMore(res);
    } catch (err) {
      if ((err as Error).name !== "AbortError" && id === reqId.current) setMoreError("More places need an internet connection.");
    } finally {
      if (id === reqId.current) setSearchingMore(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [place.latitude, place.longitude]);

  const recorded: Hit[] = (meta.data?.data_mode === "offline" ? meta.data.recorded_locations : []).map((r) => ({
    label: (r.label ?? "Recorded location").split(",")[0],
    context: "Available offline",
    latitude: r.latitude,
    longitude: r.longitude,
    kind: "recorded",
  }));

  const q = query.trim();
  const seen = new Set(hits.map((h) => `${h.label}|${h.latitude.toFixed(1)}`));
  const extra = more.filter((m) => !seen.has(`${m.label}|${m.latitude.toFixed(1)}`));
  // Weak local guesses (typos, partial words) go below OpenStreetMap's matches.
  const weakLocal = hits.length > 0 && hits.every((h) => (h.match ?? 0) < 60);
  const options: Hit[] = q ? (weakLocal && extra.length ? [...extra, ...hits] : [...hits, ...extra]) : [...recent, ...recorded];
  const moreAt = weakLocal && extra.length ? 0 : hits.length;

  const choose = (h: Hit) => {
    // "Kochi, Kerala", "Gachibowli, Hyderabad", "Somajiguda, Hyderabad"
    const where = h.context.split(" · ")[0].split(",")[0].trim();
    const label = h.kind === "recent" || h.kind === "recorded" || !where || where === h.label ? h.label : `${h.label}, ${where}`;
    const p: Place = { label, latitude: h.latitude, longitude: h.longitude };
    setPlace(p);
    saveRecent({ ...h, label });
    setOpen(false);
    setQuery("");
    setHits([]);
    setMore([]);
  };

  const onKey = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape") {
      setOpen(false);
      return;
    }
    if (!options.length) {
      if (e.key === "Enter" && q.length >= 2) searchOnline(q, ++reqId.current);
      return;
    }
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => (a + 1) % options.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => (a - 1 + options.length) % options.length);
    } else if (e.key === "Enter") {
      e.preventDefault();
      choose(options[Math.min(active, options.length - 1)]);
    }
  };

  const aqiChip = (v: number | null | undefined) => {
    if (v == null) return null;
    const b = INDIA_BANDS.find((x) => v <= x.max) ?? INDIA_BANDS[INDIA_BANDS.length - 1];
    return (
      <span className={styles.aqi} style={{ background: b.color, color: inkOn(b.color) }} title={`Indian AQI ${v}, ${b.label} (CPCB, 24-hour average)`}>
        {v}
      </span>
    );
  };

  const kindLabel: Record<Hit["kind"], string> = {
    city: "City", town: "Town", station: "Station", locality: "Area", recent: "Recent", recorded: "Offline",
  };

  return (
    <div className={styles.root} ref={root} data-variant={variant}>
      <button type="button" className={variant === "map" ? styles.mapTrigger : `btn ${styles.trigger}`} aria-expanded={open} aria-haspopup="dialog" onClick={() => setOpen((o) => !o)}>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <circle cx="11" cy="11" r="6.5" />
          <path d="m20 20-4.2-4.2" />
        </svg>
        <span className={styles.triggerText}>{variant === "map" ? "Search a city, area or station" : place.label}</span>
      </button>

      {open && (
        <div className={styles.pop} role="dialog" aria-label="Search for a place">
          <div className={styles.field}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <circle cx="11" cy="11" r="6.5" />
              <path d="m20 20-4.2-4.2" />
            </svg>
            <input
              ref={input}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={onKey}
              placeholder="City, area or monitoring station"
              className={styles.input}
              autoComplete="off"
              spellCheck={false}
              role="combobox"
              aria-expanded={options.length > 0}
              aria-controls={listId}
              aria-activedescendant={options.length ? `${listId}-${active}` : undefined}
              aria-label="Search for a place"
            />
            {query && (
              <button type="button" className={styles.clear} onClick={() => { setQuery(""); input.current?.focus(); }} aria-label="Clear search">
                ×
              </button>
            )}
          </div>

          {!q && (
            <button type="button" className={styles.mine} onClick={() => { setOpen(false); locate(); }}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><circle cx="12" cy="12" r="3" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3" /><circle cx="12" cy="12" r="7.5" /></svg>
              Use my current location
            </button>
          )}

          {options.length > 0 && (
            <>
              {!q && recent.length > 0 && <p className={`label ${styles.groupLabel}`}>Recent</p>}
              <ul className={styles.list} role="listbox" id={listId}>
                {options.map((h, i) => (
                  <li key={`${h.kind}-${h.label}-${h.latitude}-${i}`} id={`${listId}-${i}`} role="option" aria-selected={i === active}>
                    {q && i === moreAt && extra.length > 0 && <p className={`label ${styles.groupLabel}`}>More places (OpenStreetMap)</p>}
                    {q && weakLocal && extra.length > 0 && i === extra.length && <p className={`label ${styles.groupLabel}`}>Similar names</p>}
                    <button type="button" className={styles.item} data-active={i === active} onMouseEnter={() => setActive(i)} onClick={() => choose(h)}>
                      <span className={styles.icon} data-kind={h.kind}><KindIcon kind={h.kind} /></span>
                      <span className={styles.text}>
                        <span className={styles.name}><Highlight text={h.label} query={q} /></span>
                        <span className={styles.ctx}>{h.context}</span>
                      </span>
                      {h.kind === "station" ? aqiChip(h.india_aqi) : <span className={styles.kind}>{kindLabel[h.kind]}</span>}
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}

          {q && (searchingMore || moreError || (!hits.length && !extra.length)) && (
            <p className={styles.status} role="status">
              {searchingMore ? <span className={styles.spinner} aria-hidden="true" /> : null}
              {searchingMore
                ? "Searching more places…"
                : moreError
                  ? moreError
                  : `No places match “${q}”. Check the spelling, or press Enter to search more widely.`}
            </p>
          )}

          {!q && (
            <>
              <p className={`label ${styles.groupLabel}`}>Popular cities</p>
              <div className={styles.chips}>
                {QUICK_PLACES.map((p) => (
                  <button key={p.label} type="button" className={styles.chip} aria-pressed={variant === "bar" && p.label === place.label} onClick={() => { setPlace(p); setOpen(false); }}>
                    {p.label.split(",")[0]}
                  </button>
                ))}
              </div>
            </>
          )}
          <p className={styles.hint}>
            <kbd>↑</kbd> <kbd>↓</kbd> to move, <kbd>Enter</kbd> to choose, <kbd>Esc</kbd> to close
          </p>
        </div>
      )}
    </div>
  );
}
