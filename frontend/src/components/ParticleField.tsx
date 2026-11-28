"use client";
import { useEffect, useRef } from "react";
import { SOURCE_HEX, type SourceKey } from "@/lib/sources";

type Props = { pm25: number; shares?: Record<SourceKey, number>; colors?: { light: string[]; dark: string[] } };

type P = { x: number; y: number; r: number; vx: number; vy: number; phase: number; color: string; alpha: number };

/**
 * A field of drifting particles: density follows the PM2.5 concentration and
 * colour follows the screened source shares. Static when reduced motion is set.
 */
export default function ParticleField({ pm25, shares, colors }: Props) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0;
    let particles: P[] = [];
    let w = 0;
    let h = 0;

    const isDark = () => {
      const t = document.documentElement.dataset.theme;
      return t ? t === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    };

    const build = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = canvas.clientWidth;
      h = canvas.clientHeight;
      canvas.width = w * dpr;
      canvas.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const palette = SOURCE_HEX[isDark() ? "dark" : "light"];
      // ~1 particle per 1.6 µg/m³ per 100k px², capped for performance.
      const area = (w * h) / 100000;
      const count = Math.round(Math.min(Math.max(Math.max(pm25, 2) * 1.5 * area, colors ? 9 * area : 0), colors ? 900 : 2200));
      const mix = shares ?? { traffic: 0, industry: 0, dust: 0, biomass: 0 };
      const keys = (Object.keys(mix) as SourceKey[]).filter((k) => mix[k] > 0);
      const total = keys.reduce((a, k) => a + mix[k], 0) || 1;
      const custom = colors ? (isDark() ? colors.dark : colors.light) : null;
      particles = Array.from({ length: count }, (_, i) => {
        // Deterministic share allocation so the colour mix matches the shares.
        let u = (i + 0.5) / count;
        let key: SourceKey = keys[0] ?? "dust";
        for (const k of keys) {
          const s = mix[k] / total;
          if (u <= s) {
            key = k;
            break;
          }
          u -= s;
        }
        const r = 1 + Math.pow(Math.random(), 2.5) * 4.2;
        return {
          x: Math.random() * w,
          y: Math.random() * h,
          r,
          vx: 0.12 + Math.random() * 0.25,
          vy: (Math.random() - 0.5) * 0.08,
          phase: Math.random() * Math.PI * 2,
          color: custom ? custom[i % custom.length] : palette[key],
          alpha: colors ? 0.25 + Math.random() * 0.4 : 0.4 + Math.random() * 0.5,
        };
      });
    };

    const draw = (t: number) => {
      ctx.clearRect(0, 0, w, h);
      for (const p of particles) {
        if (!reduce) {
          p.x += p.vx * (1 + p.r * 0.08);
          p.y += p.vy + Math.sin(t / 2200 + p.phase) * 0.12;
          if (p.x - p.r > w) p.x = -p.r;
          if (p.y < -p.r) p.y = h + p.r;
          if (p.y > h + p.r) p.y = -p.r;
        }
        ctx.globalAlpha = p.alpha;
        ctx.fillStyle = p.color;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
      if (!reduce) raf = requestAnimationFrame(draw);
    };

    build();
    raf = requestAnimationFrame(draw);
    const onResize = () => {
      build();
      if (reduce) draw(0);
    };
    const ro = new ResizeObserver(onResize);
    ro.observe(canvas);
    window.addEventListener("caa-theme", onResize);
    const visibility = () => {
      cancelAnimationFrame(raf);
      if (!document.hidden) raf = requestAnimationFrame(draw);
    };
    document.addEventListener("visibilitychange", visibility);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      window.removeEventListener("caa-theme", onResize);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [pm25, shares, colors]);

  return <canvas ref={ref} aria-hidden="true" style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }} />;
}
