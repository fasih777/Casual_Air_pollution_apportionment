"use client";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { apiGet } from "./api";

export type Place = { label: string; latitude: number; longitude: number; current?: boolean };
export type LocateStatus = "locating" | "granted" | "denied" | "unsupported" | "manual" | "link";

export const QUICK_PLACES: Place[] = [
  { label: "Hyderabad, India", latitude: 17.385, longitude: 78.4867 },
  { label: "New Delhi, India", latitude: 28.6139, longitude: 77.209 },
  { label: "Mumbai, India", latitude: 19.076, longitude: 72.8777 },
  { label: "Kolkata, India", latitude: 22.5726, longitude: 88.3639 },
  { label: "Lagos, Nigeria", latitude: 6.4541, longitude: 3.3947 },
  { label: "Fresno, California", latitude: 36.7853, longitude: -119.7742 },
];

const KEY = "caa.place";
const MANUAL = "caa.manual";

type Ctx = { place: Place; setPlace: (p: Place) => void; ready: boolean; status: LocateStatus; locate: () => void };
const LocationCtx = createContext<Ctx>({ place: QUICK_PLACES[0], setPlace: () => {}, ready: false, status: "locating", locate: () => {} });

function saved(): Place | null {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as Place) : null;
  } catch {
    return null;
  }
}

function save(p: Place) {
  try {
    localStorage.setItem(KEY, JSON.stringify(p));
  } catch {
    /* storage unavailable */
  }
}

async function nameFor(lat: number, lon: number): Promise<string> {
  try {
    const ctrl = new AbortController();
    const t = window.setTimeout(() => ctrl.abort(), 4000);
    const res = await apiGet<{ label: string | null }>("/api/v1/reverse-geocode", { latitude: lat, longitude: lon }, ctrl.signal);
    window.clearTimeout(t);
    return res.label ?? "Your location";
  } catch {
    return "Your location";
  }
}

export function LocationProvider({ children }: { children: ReactNode }) {
  const [place, setPlaceState] = useState<Place>(QUICK_PLACES[0]);
  const [ready, setReady] = useState(false);
  const [status, setStatus] = useState<LocateStatus>("locating");

  /** Ask the browser for the visitor's position, then name it. */
  const locate = useCallback(() => {
    const fallback = (why: LocateStatus) => {
      setStatus(why);
      setPlaceState(saved() ?? QUICK_PLACES[0]);
      setReady(true);
    };
    if (!("geolocation" in navigator)) return fallback("unsupported");
    setStatus("locating");
    try {
      sessionStorage.removeItem(MANUAL);
    } catch {
      /* ignore */
    }
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const lat = +pos.coords.latitude.toFixed(4);
        const lon = +pos.coords.longitude.toFixed(4);
        const label = await nameFor(lat, lon);
        const p = { label, latitude: lat, longitude: lon, current: true };
        setPlaceState(p);
        save(p);
        setStatus("granted");
        setReady(true);
      },
      () => fallback("denied"),
      { timeout: 12000, maximumAge: 10 * 60 * 1000, enableHighAccuracy: false },
    );
  }, []);

  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const lat = Number(q.get("lat"));
    const lon = Number(q.get("lon"));
    if (q.has("lat") && Number.isFinite(lat) && Number.isFinite(lon)) {
      setPlaceState({ label: q.get("place") ?? `${lat.toFixed(3)}, ${lon.toFixed(3)}`, latitude: lat, longitude: lon });
      setStatus("link");
      setReady(true);
      return;
    }
    let manual = false;
    try {
      manual = sessionStorage.getItem(MANUAL) === "1";
    } catch {
      /* ignore */
    }
    const last = saved();
    if (manual && last) {
      setPlaceState(last);
      setStatus("manual");
      setReady(true);
      return;
    }
    locate();
  }, [locate]);

  const setPlace = (p: Place) => {
    setPlaceState(p);
    setStatus("manual");
    setReady(true);
    save(p);
    try {
      sessionStorage.setItem(MANUAL, "1");
    } catch {
      /* ignore */
    }
  };

  return <LocationCtx.Provider value={{ place, setPlace, ready, status, locate }}>{children}</LocationCtx.Provider>;
}

export const usePlace = () => useContext(LocationCtx);
