"use client";
import BlockedCv from "@/components/BlockedCv";
import CausalGraph from "@/components/CausalGraph";
import RecoveryPlot from "@/components/RecoveryPlot";
import { ErrorPanel, Skeleton } from "@/components/StatePanel";
import Tex from "@/components/Tex";
import type { Research } from "@/lib/api";
import { fmt } from "@/lib/format";
import { SOURCES } from "@/lib/sources";
import { useApi } from "@/lib/useApi";
import s from "./analysis.module.css";

const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 100)}%`);

export default function AnalysisPage() {
  const { data, error, retry } = useApi<Research>("/api/v1/research");
  const syn = data?.synthetic;
  const fres = data?.fresno;

  const range = (method: string) => {
    const row = syn?.partial_effect_correlation.find((r) => r.method === method);
    const vals = Object.values(row?.values ?? {}).filter(Boolean).map((v) => v![0]);
    return vals.length ? `${Math.min(...vals).toFixed(2)}–${Math.max(...vals).toFixed(2)}` : "—";
  };

  return (
    <div className="wrap">
      <header className="page-head">
        <h1>Testing whether it is causal</h1>
        <p>
          Screening shows which pollution signal is strongest. The research question is harder: how much would PM₂.₅ change if one source changed, with the weather held fixed? This page shows the method and how it performs.
        </p>
      </header>

      <section aria-labelledby="g-h" className={s.block}>
        <h2 id="g-h" className="section-title">The problem: weather moves everything at once</h2>
        <p className="section-lede">Switch between the views to see the path that fools ordinary regression, and how the method closes it.</p>
        <CausalGraph />
      </section>

      <section aria-labelledby="dml-h" className={s.block}>
        <h2 id="dml-h" className="section-title">Double machine learning in three steps</h2>
        <p className="section-lede">
          Gradient-boosted models (LightGBM) learn how weather drives PM₂.₅ and each tracer. Only the parts weather cannot explain are compared.
        </p>
        <ol className={s.steps}>
          <li>
            <h3>Remove weather from PM₂.₅</h3>
            <Tex block>{String.raw`\tilde{Y} = Y - \hat{\mathbb{E}}[\,Y \mid W\,]`}</Tex>
            <p>What is left is the pollution the weather does not account for.</p>
          </li>
          <li>
            <h3>Remove weather from each tracer</h3>
            <Tex block>{String.raw`\tilde{T}_k = T_k - \hat{\mathbb{E}}[\,T_k \mid W\,]`}</Tex>
            <p>The same for NO₂, SO₂, coarse dust and the burning tracer.</p>
          </li>
          <li>
            <h3>Compare the leftovers</h3>
            <Tex block>{String.raw`\tilde{Y} = \sum_{k} \beta_k\, \tilde{T}_k + \varepsilon,\quad \beta_k \ge 0`}</Tex>
            <p>Each β is the change in PM₂.₅ per unit of tracer, weather held fixed.</p>
          </li>
        </ol>

        <div className={s.cv}>
          <div>
            <h3 className={s.h3}>Fitted out of time, not shuffled</h3>
            <p className="muted">
              Air pollution today looks like air pollution yesterday. Random K-fold splitting lets the model peek at neighbouring days and looks better than it is. Blocked cross-fitting holds out whole months and drops 48 hours on each side.
            </p>
          </div>
          <BlockedCv />
        </div>
      </section>

      <section aria-labelledby="syn-h" className={s.block}>
        <h2 id="syn-h" className="section-title">Recovering a known answer</h2>
        {error && !data ? (
          <ErrorPanel title="Results did not load" message={error} onRetry={retry} />
        ) : !syn ? (
          <Skeleton h={320} />
        ) : (
          <>
            <p className="section-lede">{syn.description.replace(/, from Table 3 of the CAA paper\.$/, ".")}</p>
            <dl className={s.headline}>
              <div>
                <dt className="label">This method (blocked DML)</dt>
                <dd className="num">r = {range("DML, blocked + embargo")}</dd>
              </div>
              <div>
                <dt className="label">Regression without weather</dt>
                <dd className="num">r = {range("Naive OLS (no weather adjustment)")}</dd>
              </div>
              <div>
                <dt className="label">Earlier ratio proxies</dt>
                <dd className="num">r = {range("Earlier ratio proxies")}</dd>
              </div>
            </dl>
            <RecoveryPlot rows={syn.partial_effect_correlation} />
            <ul className={s.notes}>
              {syn.notes.map((n) => <li key={n}>{n}</li>)}
            </ul>

            <h3 className={s.h3} style={{ marginTop: 36 }}>Effect size recovered (target 1.00)</h3>
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Method</th>
                    {SOURCES.map((src) => <th key={src.key} scope="col" className="r">{src.short}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {syn.coefficient_ratio.map((r) => (
                    <tr key={r.method} className={r.ours ? "ours" : undefined}>
                      <td>{r.method}{r.ours ? " (this project)" : ""}</td>
                      {SOURCES.map((src) => {
                        const v = r.values[src.key];
                        return <td key={src.key} className="r num">{v ? `${v[0].toFixed(2)} ± ${v[1].toFixed(2)}` : "—"}</td>;
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className={s.small}>
              Regression without weather gets the average effect roughly right here but cannot track how each source changes hour to hour, which is what the correlation above measures.
            </p>
          </>
        )}
      </section>

      <section aria-labelledby="real-h" className={s.block}>
        <h2 id="real-h" className="section-title">First check on real measurements</h2>
        {!fres ? (
          data ? <p className="muted">No real-data validation results were found in validation_out/fresno.</p> : <Skeleton h={240} />
        ) : (
          <>
            <p className="section-lede">
              {fres.site}, hourly data from {fres.inputs.period?.[0]?.slice(0, 4)} to {fres.inputs.period?.[1]?.slice(0, 4)}. Reference: {fres.reference}.
            </p>
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Method</th>
                    <th scope="col" className="r">r vs. reference</th>
                    <th scope="col" className="r">Share error</th>
                    <th scope="col" className="r">Interval coverage</th>
                    <th scope="col" className="r">Held-out r</th>
                  </tr>
                </thead>
                <tbody>
                  {fres.summary.map((r) => (
                    <tr key={r.method} className={r.method.includes("ours") ? "ours" : undefined}>
                      <td>{r.method.replace(" (ours)", " (this project)")}</td>
                      <td className="r num">{fmt(r.r, 2)}</td>
                      <td className="r num">{r.share_err_pp == null ? "—" : `${fmt(r.share_err_pp, 1)} pts`}</td>
                      <td className="r num">{pct(r.ci_cover)}</td>
                      <td className="r num">{fmt(r.heldout_r, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className={s.findings}>
              <div>
                <h3 className={s.h3}>What the result says</h3>
                <p>
                  No method tracks the reference here: every correlation is close to zero, so this test cannot yet tell the methods apart. The reasons below are in the data, not the estimator.
                </p>
              </div>
              <ul className={s.reasons}>
                <li>
                  <strong className="num">{pct(fres.inputs.frp_nonzero_share)}</strong>
                  <span>of hours have satellite fire power above zero, so the burning tracer is always zero and its effect cannot be estimated.</span>
                </li>
                <li>
                  <strong className="num">{pct(fres.inputs.coverage?.so2)}</strong>
                  <span>of hours have an SO₂ reading (CO: {pct(fres.inputs.coverage?.co)}), so the industry tracer is missing for over a third of the record.</span>
                </li>
                <li>
                  <strong>Annual</strong>
                  <span>source fractions spread over days stand in for measured daily PMF, so the reference itself carries little day-to-day signal.</span>
                </li>
              </ul>
              <div>
                <h3 className={s.h3}>What would make the test conclusive</h3>
                <p className="muted">Daily PMF factor contributions from a speciation network (EPA CSN), a site with complete SO₂ and CO, and fire data matched to the site. The evaluation code is already in place, so the table above refreshes when that data is added.</p>
              </div>
            </div>
          </>
        )}
      </section>

      {data && (
        <section aria-labelledby="tr-h" className={s.block}>
          <h2 id="tr-h" className="section-title">Tracers and what they can confuse</h2>
          <p className="section-lede">{data.estimand}. Weather variables held fixed: {data.confounders.join(", ").toLowerCase()}.</p>
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">Source</th>
                  <th scope="col">Tracer</th>
                  <th scope="col">Known weakness</th>
                </tr>
              </thead>
              <tbody>
                {data.tracers.map((t) => {
                  const src = SOURCES.find((x) => x.key === t.source);
                  return (
                    <tr key={t.source}>
                      <td>
                        <span className={s.srcCell}><i style={{ background: src?.color }} />{src?.name}</span>
                      </td>
                      <td className="num">{t.tracer}</td>
                      <td className="muted">{t.note}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
