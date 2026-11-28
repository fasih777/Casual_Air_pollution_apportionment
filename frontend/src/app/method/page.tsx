import Tex from "@/components/Tex";
import s from "./method.module.css";

const PIPELINE = [
  { title: "Collect", body: "Hourly PM₂.₅, PM₁₀, NO₂, SO₂, CO and dust from Open-Meteo (CAMS/ECMWF); station measurements from US EPA AQS; active fires from NASA FIRMS; weather from Open-Meteo." },
  { title: "Build tracers", body: "Turn gases into one tracer per source. None contains PM₂.₅ itself, so a spike in PM₂.₅ cannot move a tracer by construction." },
  { title: "Hold weather fixed", body: "Collect the weather that moves every pollutant at once: wind, boundary-layer height, humidity, sunlight, rain, hour and weekday." },
  { title: "Estimate", body: "Double machine learning with LightGBM: remove weather from PM₂.₅ and from each tracer, then regress the leftovers. Months are held out in blocks with a 48-hour embargo." },
  { title: "Validate", body: "Recover known effects in 20 simulated years, then compare against reference source apportionment at a real monitoring site. Refutation tests (placebo, random common cause) check stability." },
  { title: "Serve", body: "A FastAPI backend serves live screening, history and research results to this app, with recorded data when the internet is unavailable." },
];

const STACK = [
  ["Frontend", "Next.js 15, React 19, TypeScript, custom SVG charts, Leaflet maps, KaTeX"],
  ["Backend", "FastAPI, Pydantic, SlowAPI rate limiting, SQLite observation store"],
  ["Causal ML", "LightGBM, EconML / DoWhy, scikit-learn, pandas, NumPy"],
  ["Data", "Open-Meteo Air Quality and Weather APIs, US EPA AQS, NASA FIRMS, OpenStreetMap Nominatim"],
  ["Quality", "pytest (API, storage, attribution, offline mode), Docker Compose"],
];

const LIMITS = [
  ["Tracers, not emissions", "Each effect is measured per unit of tracer gas. NO₂ also comes from industry and CO from burning, so tracers overlap."],
  ["Unmeasured confounders", "Regional transport and economic cycles are not in the weather set. Sensitivity analysis bounds this but does not remove it."],
  ["Secondary particles", "SO₂ and NO₂ turn into sulfate and nitrate over hours downwind; a same-hour model only partly captures that."],
  ["Modelled inputs", "Open-Meteo values are model output, not station readings. They can drive screening but cannot validate the causal method."],
  ["One site at a time", "Estimates are for a single location over time. Pooling across cities is future work."],
];

export default function MethodPage() {
  return (
    <div className="wrap">
      <header className="page-head">
        <h1>How it works</h1>
        <p>The data, the steps from raw readings to an estimate, the system that serves it, and what the method cannot claim.</p>
      </header>

      <section className="section" aria-labelledby="pipe-h">
        <h2 id="pipe-h" className="section-title">From raw readings to an estimate</h2>
        <ol className={s.pipeline}>
          {PIPELINE.map((p) => (
            <li key={p.title}>
              <h3>{p.title}</h3>
              <p>{p.body}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="section" aria-labelledby="arch-h">
        <h2 id="arch-h" className="section-title">System architecture</h2>
        <p className="section-lede">Live requests never train a model. Heavy research runs offline and its results are read by the API.</p>
        <figure className={s.arch}>
          <svg viewBox="0 0 900 330" role="img" aria-label="The browser runs the Next.js app, which calls the FastAPI backend. The backend calls Open-Meteo, NASA FIRMS and Nominatim, stores observations in SQLite, keeps recorded snapshots for offline use, and reads results from the offline research pipeline.">
            <defs>
              <marker id="a2" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
                <path d="M0,0 L10,5 L0,10 z" fill="currentColor" />
              </marker>
            </defs>
            <g className={s.box}><rect x="10" y="120" width="170" height="80" rx="8" /><text x="95" y="155" textAnchor="middle" className={s.t}>Web app</text><text x="95" y="176" textAnchor="middle" className={s.st}>Next.js, in the browser</text></g>
            <g className={s.boxStrong}><rect x="290" y="110" width="200" height="100" rx="8" /><text x="390" y="150" textAnchor="middle" className={s.t}>FastAPI backend</text><text x="390" y="171" textAnchor="middle" className={s.st}>screening, history, research</text><text x="390" y="189" textAnchor="middle" className={s.st}>rate limits, caching</text></g>
            <g className={s.box}><rect x="610" y="10" width="270" height="56" rx="8" /><text x="745" y="35" textAnchor="middle" className={s.t}>Open-Meteo</text><text x="745" y="53" textAnchor="middle" className={s.st}>air quality and weather</text></g>
            <g className={s.box}><rect x="610" y="78" width="130" height="56" rx="8" /><text x="675" y="103" textAnchor="middle" className={s.t}>NASA FIRMS</text><text x="675" y="121" textAnchor="middle" className={s.st}>fires</text></g>
            <g className={s.box}><rect x="750" y="78" width="130" height="56" rx="8" /><text x="815" y="103" textAnchor="middle" className={s.t}>Nominatim</text><text x="815" y="121" textAnchor="middle" className={s.st}>place search</text></g>
            <g className={s.box}><rect x="610" y="160" width="130" height="56" rx="8" /><text x="675" y="185" textAnchor="middle" className={s.t}>SQLite</text><text x="675" y="203" textAnchor="middle" className={s.st}>observations</text></g>
            <g className={s.box}><rect x="750" y="160" width="130" height="56" rx="8" /><text x="815" y="185" textAnchor="middle" className={s.t}>Snapshots</text><text x="815" y="203" textAnchor="middle" className={s.st}>offline fallback</text></g>
            <g className={s.boxDash}><rect x="290" y="250" width="590" height="70" rx="8" /><text x="585" y="280" textAnchor="middle" className={s.t}>Offline research pipeline</text><text x="585" y="300" textAnchor="middle" className={s.st}>tracers, LightGBM nuisance models, blocked DML, refutation, validation → results files</text></g>
            <g className={s.arrow}>
              <path d="M180,160 L286,160" markerEnd="url(#a2)" />
              <path d="M490,135 L606,40" markerEnd="url(#a2)" />
              <path d="M490,145 L606,106" markerEnd="url(#a2)" />
              <path d="M490,165 L606,186" markerEnd="url(#a2)" />
              <path d="M490,195 C600,250 760,250 812,220" markerEnd="url(#a2)" />
              <path d="M390,250 L390,214" markerEnd="url(#a2)" />
            </g>
            <text x="233" y="150" textAnchor="middle" className={s.st}>JSON / REST</text>
          </svg>
        </figure>
      </section>

      <section className="section" aria-labelledby="scr-h">
        <h2 id="scr-h" className="section-title">The live screening formulas</h2>
        <p className="section-lede">
          The Explorer page uses fixed, documented scores (version proxy-v1). Each input is scaled to 0–1 against a reference level, then the four scores are normalised to 100%.
        </p>
        <div className={s.formulas}>
          <div><p className="label">Traffic</p><Tex block>{String.raw`0.65\,\widehat{NO_2} + 0.35\,\widehat{CO}`}</Tex></div>
          <div><p className="label">Dust</p><Tex block>{String.raw`0.70\,\widehat{PM_{10}-PM_{2.5}} + 0.30\,\widehat{dust}`}</Tex></div>
          <div><p className="label">Industry</p><Tex block>{String.raw`0.65\,\widehat{SO_2} + 0.35\,\widehat{PM_{2.5}}`}</Tex></div>
          <div><p className="label">Burning</p><Tex block>{String.raw`\big(0.70\,\widehat{CO} + 0.30\,(1-\widehat{SO_2})\big)\,(1 + f_{\text{fire}})`}</Tex></div>
        </div>
        <p className={s.note}>Reference levels: NO₂ 80, CO 2,000, coarse mass 75, dust 50, SO₂ 40, PM₂.₅ 75 µg/m³. The fire factor adds up to 2 from FIRMS hotspot count and fire power.</p>
      </section>

      <section className="section" aria-labelledby="lim-h">
        <h2 id="lim-h" className="section-title">What the method cannot claim</h2>
        <dl className={s.limits}>
          {LIMITS.map(([t, d]) => (
            <div key={t}>
              <dt>{t}</dt>
              <dd>{d}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="section" aria-labelledby="stack-h">
        <h2 id="stack-h" className="section-title">Built with</h2>
        <table className="data">
          <tbody>
            {STACK.map(([k, v]) => (
              <tr key={k}>
                <th scope="row" style={{ width: 160 }}>{k}</th>
                <td>{v}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
