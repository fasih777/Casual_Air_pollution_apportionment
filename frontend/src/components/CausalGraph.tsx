"use client";
import { useState } from "react";
import styles from "./CausalGraph.module.css";

type Mode = "graph" | "confounding" | "dml";
type Edge = { id: string; d: string; label?: string; lx?: number; ly?: number };

const NODES = [
  { id: "W", x: 320, y: 52, w: 200, title: "Weather", sub: "wind, mixing height, humidity, sun, rain" },
  { id: "E", x: 100, y: 222, w: 170, title: "Emissions", sub: "not observed", latent: true },
  { id: "T", x: 320, y: 222, w: 150, title: "Tracer gas", sub: "NO₂, SO₂, coarse dust, CO" },
  { id: "Y", x: 548, y: 222, w: 150, title: "PM₂.₅", sub: "what we breathe" },
];

const EDGES: Edge[] = [
  { id: "ET", d: "M185,222 L239,222" },
  { id: "TY", d: "M395,222 L467,222", label: "β", lx: 431, ly: 210 },
  { id: "EY", d: "M110,252 C200,330 450,330 540,252" },
  { id: "WE", d: "M232,72 L130,190" },
  { id: "WT", d: "M320,80 L320,188" },
  { id: "WY", d: "M408,72 L520,190" },
];

const ACTIVE: Record<Mode, string[]> = {
  graph: EDGES.map((e) => e.id),
  confounding: ["WT", "WY"],
  dml: ["TY"],
};

const COPY: Record<Mode, { title: string; body: string }> = {
  graph: {
    title: "The assumed causal graph",
    body: "Emissions are never measured directly. Each source leaves a tracer gas, and both the tracer and PM₂.₅ are pushed around by the same weather. The arrow we want is β: how much PM₂.₅ changes when the tracer changes, with weather held fixed.",
  },
  confounding: {
    title: "Why plain correlation misleads",
    body: "On a still winter night the boundary layer is shallow, so every pollutant piles up at once. NO₂ and PM₂.₅ rise together even if traffic did not change. This weather path makes a naive regression credit traffic for what the weather did.",
  },
  dml: {
    title: "What double machine learning estimates",
    body: "DML predicts PM₂.₅ and each tracer from weather alone, then keeps only the parts weather cannot explain. Regressing one leftover on the other blocks the weather path and isolates β.",
  },
};

export default function CausalGraph() {
  const [mode, setMode] = useState<Mode>("graph");
  const active = new Set(ACTIVE[mode]);
  const adjusted = mode === "dml";

  return (
    <div className={styles.root}>
      <div className={styles.tabs} role="tablist" aria-label="Causal graph view">
        {(["graph", "confounding", "dml"] as Mode[]).map((m) => (
          <button key={m} role="tab" type="button" aria-selected={mode === m} onClick={() => setMode(m)} className={styles.tab}>
            {{ graph: "Full graph", confounding: "Weather confounding", dml: "After adjustment" }[m]}
          </button>
        ))}
      </div>

      <div className={styles.body}>
        <div className={styles.svgWrap}><svg viewBox="0 0 650 340" className={styles.svg} role="img" aria-label={`${COPY[mode].title}. ${COPY[mode].body}`}>
          <defs>
            <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0,0 L10,5 L0,10 z" fill="currentColor" />
            </marker>
          </defs>
          {EDGES.map((e) => {
            const on = active.has(e.id);
            const cut = adjusted && e.id.startsWith("W");
            return (
              <g key={e.id} className={styles.edge} data-on={on} data-cut={cut} data-key={e.id === "TY"}>
                <path d={e.d} fill="none" markerEnd="url(#arr)" />
                {e.label && (
                  <text x={e.lx} y={e.ly} textAnchor="middle" className={styles.beta}>
                    {e.label}
                  </text>
                )}
              </g>
            );
          })}
          {adjusted && (
            <g className={styles.adjust}>
              <rect x="190" y="18" width="260" height="70" rx="35" />
            </g>
          )}
          {NODES.map((n) => (
            <g key={n.id} className={styles.node} data-latent={!!n.latent} data-dim={mode === "confounding" && n.id === "E"}>
              <rect x={n.x - n.w / 2} y={n.y - 30} width={n.w} height={60} rx={8} />
              <text x={n.x} y={n.y - 4} textAnchor="middle" className={styles.nodeTitle}>{n.title}</text>
              <text x={n.x} y={n.y + 15} textAnchor="middle" className={styles.nodeSub}>{n.sub}</text>
            </g>
          ))}
          {adjusted && (
            <text x="320" y="108" textAnchor="middle" className={styles.adjustLabel}>held fixed by residualising</text>
          )}
        </svg></div>
        <div className={styles.copy} aria-live="polite">
          <h3>{COPY[mode].title}</h3>
          <p>{COPY[mode].body}</p>
        </div>
      </div>
    </div>
  );
}
