"use client";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import type { Scale } from "./aqi";

const KEY = "caa.scale";
const Ctx = createContext<{ scale: Scale; setScale: (s: Scale) => void }>({ scale: "in", setScale: () => {} });

/** One AQI scale for the whole site, so the same number always has the same colour. */
export function ScaleProvider({ children }: { children: ReactNode }) {
  const [scale, setScaleState] = useState<Scale>("in");
  useEffect(() => {
    try {
      const saved = localStorage.getItem(KEY);
      if (saved === "in" || saved === "us") setScaleState(saved);
    } catch {
      /* storage unavailable */
    }
  }, []);
  const setScale = (s: Scale) => {
    setScaleState(s);
    try {
      localStorage.setItem(KEY, s);
    } catch {
      /* storage unavailable */
    }
  };
  return <Ctx.Provider value={{ scale, setScale }}>{children}</Ctx.Provider>;
}

export const useScale = () => useContext(Ctx);
