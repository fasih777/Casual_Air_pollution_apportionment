"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { ErrorPanel, Skeleton } from "@/components/StatePanel";
import Tex from "@/components/Tex";
import type { AirQualityResponse } from "@/lib/api";
import { pmToAqi, readScale, SCALE_NAME, WHO_PM25_24H } from "@/lib/aqi";
import { useScale } from "@/lib/scale";
import { fmt } from "@/lib/format";
import { usePlace } from "@/lib/location";
import { SOURCES, sharesFromPercentages, type SourceKey } from "@/lib/sources";
import { useApi } from "@/lib/useApi";
import s from "./scenarios.module.css";

type Cuts = Record<SourceKey, number>;
const ZERO: Cuts = { traffic: 0, industry: 0, dust: 0, biomass: 0 };

const PRESETS: { name: string; detail: string; cuts: Partial<Cuts> }[] = [
  { name: "Odd–even vehicle rationing", detail: "Traffic down 30%", cuts: { traffic: 30 } },
  { name: "Construction ban", detail: "Dust down 50%", cuts: { dust: 50 } },
  { name: "Stubble-burning ban", detail: "Burning down 70%", cuts: { biomass: 70 } },
  { name: "Industrial curtailment", detail: "Industry down 40%", cuts: { industry: 40 } },
  { name: "Combined action plan", detail: "All four measures together", cuts: { traffic: 30, dust: 50, biomass: 70, industry: 40 } },
];

export default function ScenariosPage() {
  const { place, ready } = usePlace();
  const { scale } = useScale();
  const { data, error, retry } = useApi<AirQualityResponse>(ready ? "/api/v1/air-quality" : null, { latitude: place.latitude, longitude: place.longitude, label: place.label });
  const [cuts, setCuts] = useState<Cuts>(ZERO);

  const shares = useMemo(() => sharesFromPercentages(data?.attribution.percentages ?? {}), [data]);
  const pm = data?.air_quality.concentrations.pm2_5 ?? null;

  const result = useMemo(() => {
    if (pm == null) return null;
    const removed = SOURCES.reduce((acc, src) => acc + pm * shares[src.key] * (cuts[src.key] / 100), 0);
    const after = Math.max(pm - removed, 0);
    return { before: pm, after, removed, beforeAqi: pmToAqi(scale, "pm2_5", pm), afterAqi: pmToAqi(scale, "pm2_5", after) };
  }, [pm, shares, cuts, scale]);

  const activePreset = PRESETS.find((p) => SOURCES.every((src) => (p.cuts[src.key] ?? 0) === cuts[src.key]));
  const bBefore = readScale(scale, result?.beforeAqi);
  const bAfter = readScale(scale, result?.afterAqi);

  return (
    <div className="wrap">
      <header className="page-head">
        <h1>What if one source were cut?</h1>
        <p>Pick a policy or move the sliders to cut a source, and see what PM₂.₅ and the AQI in {place.label.split(",")[0]} would become.</p>
      </header>

      <div className="notice" style={{ marginBottom: 32 }}>
        <span aria-hidden="true">!</span>
        <span>
          <strong>Illustrative scenario.</strong> It scales today’s screening shares, not a validated causal model, and assumes the weather stays the same. Use it to explore the logic of source control, not as a forecast. <Link href="/analysis">Why the causal model is not live yet</Link>.
        </span>
      </div>

      {error && !data ? (
        <ErrorPanel title={`No reading for ${place.label}`} message={error} onRetry={retry} />
      ) : (
        <div className={s.layout}>
          <div>
            <section aria-labelledby="p-h">
              <h2 id="p-h" className={s.h2}>Policies</h2>
              <div className={s.presets}>
                {PRESETS.map((p) => (
                  <button
                    key={p.name}
                    type="button"
                    className={s.preset}
                    aria-pressed={activePreset?.name === p.name}
                    onClick={() => setCuts({ ...ZERO, ...p.cuts })}
                  >
                    <strong>{p.name}</strong>
                    <span>{p.detail}</span>
                  </button>
                ))}
              </div>
            </section>

            <section aria-labelledby="c-h" className={s.sliders}>
              <div className={s.sliderHead}>
                <h2 id="c-h" className={s.h2}>Cut each source</h2>
                <button type="button" className="btn" onClick={() => setCuts(ZERO)} disabled={SOURCES.every((src) => cuts[src.key] === 0)}>
                  Reset
                </button>
              </div>
              {SOURCES.map((src) => (
                <div key={src.key} className={s.slider}>
                  <label htmlFor={`cut-${src.key}`} className={s.sliderLabel}>
                    <span className={s.swatch} style={{ background: src.color }} aria-hidden="true" />
                    <span>
                      <strong>{src.name}</strong>
                      <span className={s.share}>{data ? `${Math.round(shares[src.key] * 100)}% of today’s PM₂.₅` : "…"}</span>
                    </span>
                    <span className={`${s.cutValue} num`}>−{cuts[src.key]}%</span>
                  </label>
                  <input
                    id={`cut-${src.key}`}
                    type="range"
                    min={0}
                    max={100}
                    step={5}
                    value={cuts[src.key]}
                    onChange={(e) => setCuts((c) => ({ ...c, [src.key]: Number(e.target.value) }))}
                    style={{ "--fill": src.color, "--pos": `${cuts[src.key]}%` } as React.CSSProperties}
                    disabled={!data || shares[src.key] === 0}
                  />
                  <p className={s.policy}>{src.policy}</p>
                </div>
              ))}
            </section>
          </div>

          <aside className={s.result} aria-live="polite">
            {!result ? (
              <Skeleton h={300} />
            ) : (
              <>
                <div className={s.compare}>
                  <div>
                    <p className="label">Today</p>
                    <p className={`${s.big} num`}>{fmt(result.before, 1)}</p>
                    <p className={s.band}>
                      <i style={{ background: bBefore?.color }} aria-hidden="true" />{SCALE_NAME[scale]} {result.beforeAqi}, {bBefore?.label.toLowerCase()}
                    </p>
                  </div>
                  <div>
                    <p className="label">With these cuts</p>
                    <p className={`${s.big} ${s.after} num`}>{fmt(result.after, 1)}</p>
                    <p className={s.band}>
                      <i style={{ background: bAfter?.color }} aria-hidden="true" />{SCALE_NAME[scale]} {result.afterAqi}, {bAfter?.label.toLowerCase()}
                    </p>
                  </div>
                </div>
                <p className={s.unitNote}>µg/m³ PM₂.₅</p>

                <div className={s.bars} aria-hidden="true">
                  <div className={s.barRow}>
                    {SOURCES.map((src) => (
                      <span key={src.key} style={{ flexGrow: shares[src.key], background: src.color }} />
                    ))}
                  </div>
                  <div className={s.barRow}>
                    {SOURCES.map((src) => (
                      <span key={src.key} style={{ flexGrow: shares[src.key] * (1 - cuts[src.key] / 100), background: src.color }} />
                    ))}
                    <span className={s.removed} style={{ flexGrow: result.removed / Math.max(result.before, 1e-9) }} />
                  </div>
                </div>

                <p className={s.summary}>
                  {result.removed < 0.05
                    ? "Choose a policy or move a slider to see its effect."
                    : `PM₂.₅ falls by ${fmt(result.removed, 1)} µg/m³ (${Math.round((result.removed / result.before) * 100)}%). ${
                        bBefore?.label !== bAfter?.label ? `The AQI moves from “${bBefore?.label.toLowerCase()}” to “${bAfter?.label.toLowerCase()}”.` : "The AQI category does not change."
                      } ${result.after <= WHO_PM25_24H ? "That meets the WHO 24-hour guideline." : `Still ${fmt(result.after / WHO_PM25_24H, 1)}× the WHO guideline.`}`}
                </p>

                <div className={s.formula}>
                  <Tex block>{String.raw`\text{PM}_{2.5}^{\,\text{after}} = \text{PM}_{2.5}\,\Big(1 - \sum_k s_k\, c_k\Big)`}</Tex>
                  <p>s is a source’s share today and c the cut you chose. With a validated model, s would be replaced by the estimated effects β.</p>
                </div>
              </>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
