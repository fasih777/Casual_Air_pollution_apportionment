# Causal Source Apportionment of Ambient PM₂.₅ Using Double Machine Learning and Free Real-Time Proxy Observations

**Authors:** [Your Name], et al.  
**Affiliation:** [Institution]  
**Submitted to:** [Target Journal — e.g., *Atmospheric Environment*, *Environmental Science & Technology*, *Science of the Total Environment*]  
**Status:** Draft v1.0 — November 2026

---

## Abstract

Determining the fractional contribution of individual emission sources to ambient fine particulate matter (PM₂.₅) is fundamental to designing effective air quality policy. Classical receptor-model methods — Chemical Mass Balance (CMB) and Positive Matrix Factorization (PMF) — require co-located physical filter sampling and laboratory speciation, limiting their application to well-resourced monitoring networks. We present **Causal Air Apportionment (CAA)**, a framework that estimates source contributions causally from freely available, real-time meteorological and pollutant observations, without physical sample collection. CAA combines four deterministic chemical-signature proxy ratios (traffic: NO₂/CO; industry: SO₂/PM₂.₅; dust: (PM₁₀ − PM₂.₅)/PM₁₀; biomass burning: K/PM₂.₅) with a **Double Machine Learning (DML)** pipeline that uses gradient-boosted nuisance models to orthogonalize meteorological confounders — temperature, relative humidity, planetary boundary layer height (PBLH), and horizontal wind components — before estimating unconfounded linear causal coefficients via constrained ordinary least squares. A **Directed Acyclic Graph (DAG)** formalized in DoWhy encodes the assumed causal structure and enables rigorous identification audits. Counterfactual policy simulations are derived from the fitted causal coefficients, enabling quantitative "what-if" scenario analysis (e.g., "A 30% reduction in the traffic proxy is estimated to reduce PM₂.₅ by *X* µg m⁻³"). We demonstrate the system's architecture, formal identification strategy, and proxy engineering on both synthetic data with known ground-truth effects and real-time global API observations. The framework is designed to degrade gracefully when satellite fire radiative power (FRP) from NASA FIRMS is unavailable, falling back to ground-level proxies. CAA provides a low-cost, globally applicable screening tool for source attribution where speciated filter networks do not exist.

---

## 1. Introduction

### 1.1 Motivation and Context

Ambient fine particulate matter (PM₂.₅, aerodynamic diameter ≤ 2.5 µm) is the world's leading environmental risk factor for premature mortality, responsible for an estimated 6.7 million deaths annually (GBD 2019). Effective regulatory responses require **source apportionment** — knowledge of *which* emission category (vehicular traffic, industrial combustion, windblown/road dust, or biomass/agricultural burning) contributes what fraction of the observed PM₂.₅ at a given receptor location and time.

The current gold standard — Positive Matrix Factorization (PMF) operationalized in the U.S. EPA's PMF 5.0 — requires weeks to months of co-located, 24-hour integrated filter samples, followed by gravimetric and ICP-MS laboratory speciation. The data collection and analysis costs restrict PMF-quality apportionment to a handful of high-income-country networks; the overwhelming majority of the world's population lives in regions with no speciated receptor data at all.

### 1.2 The Gap: Causal vs. Associational Attribution

Even within the networks that do collect speciated data, PMF and CMB methods are fundamentally **associational**: they decompose observed concentration variance into factor profiles without making causal claims. Weather confounding is a critical, often underappreciated problem — a high-pollution episode driven by a temperature inversion that suppresses the planetary boundary layer simultaneously increases surface concentrations from *all* sources. If wind direction systematically co-varies with traffic-dominated corridors, a simple regression of PM₂.₅ on a traffic proxy will conflate meteorological amplification with genuine source influence.

**Causal inference**, by contrast, asks: "What would PM₂.₅ have been if — *holding weather fixed* — the traffic proxy had been 30% lower?" This counterfactual question is exactly what policy-makers need: they can regulate emissions but not wind speed.

### 1.3 Contributions of This Work

This paper makes the following contributions:

1. **Proxy Engineering Protocol**: We formalize four chemical-signature ratio features computable from openly available gas-phase and particulate measurements (Open-Meteo, OpenAQ), with documented assumptions, unit-normalization requirements, and quality-flag propagation.

2. **DML Identification Strategy**: We adapt the Double Machine Learning estimator (Chernozhukov et al., 2018) to the multi-treatment source apportionment setting, providing a tractable, semiparametrically efficient approach to stripping meteorological confounding.

3. **DAG-Formalized Causal Structure**: Using DoWhy and NetworkX, we specify a Directed Acyclic Graph encoding the assumed causal graph over treatments, confounders, and outcome, enabling structural identification audits and sensitivity analysis.

4. **Open, Real-Time Architecture**: The full pipeline — from real-time API ingestion to causal inference to counterfactual scenario generation — is implemented in Python and containerized with Docker Compose, requiring no proprietary data or instrumentation.

5. **Policy Simulator**: We introduce a counterfactual engine that, given trained causal coefficients, quantifies the expected PM₂.₅ reduction from hypothetical emission interventions.

---

## 2. Background and Related Work

### 2.1 Classical Receptor Modeling

**Chemical Mass Balance (CMB)** solves a linear mixing equation using pre-specified source profiles and measured receptor concentrations. **Positive Matrix Factorization (PMF)** performs non-negative matrix factorization on a receptor-by-species data matrix to simultaneously recover factor profiles and contributions. Both methods are well-validated but require physical filter data (PM/WS-MOUDI, URG annular denuders, ion chromatography, ICP-MS).

Key limitations:
- Cost and infrastructure requirements preclude global-scale application.
- Neither method formally accounts for meteorological confounding as a causal problem.
- Factor-to-source mapping requires expert judgment and is non-unique.

### 2.2 Machine Learning in Air Quality

Recent work has applied deep learning and gradient boosting to predict PM₂.₅ from meteorological and satellite inputs (e.g., He et al., 2021; Xiao et al., 2023). However, these are predictive models that do not produce causally identified source contributions. A model that accurately predicts PM₂.₅ from wind and traffic density is not sufficient to answer the policy counterfactual question.

### 2.3 Double Machine Learning

Chernozhukov et al. (2018) introduced Double/Debiased Machine Learning as a semiparametrically efficient approach to estimate low-dimensional parameters of interest (here: causal source coefficients) in the presence of high-dimensional nuisance functions (here: the meteorology-to-PM₂.₅ and meteorology-to-proxy relationships). The key insight is **Neyman orthogonality**: by residualizing both the outcome and the treatment with respect to the confounders *before* running the structural regression, the estimator is robust to first-order errors in the nuisance models. Cross-fitting (sample-splitting) prevents overfitting from inflating the nuisance residuals.

DML has been applied in econometrics and biomedical settings but, to our knowledge, has not been previously applied to atmospheric source apportionment.

### 2.4 DoWhy and Causal Graphs

DoWhy (Sharma & Kiciman, 2020) provides a Python interface for specifying causal models as DAGs, identifying estimands, estimating causal effects, and running refutation tests. Its explicit graph representation forces researchers to declare assumptions that are often implicit in regression analyses.

---

## 3. Problem Statement

### 3.1 Formal Setup

Let the scalar outcome at location *l* and time *t* be:

$$Y_{l,t} = \text{PM}_{2.5,l,t} \in \mathbb{R}_{\geq 0}$$

Let the **treatment vector** consist of four chemical-signature proxy ratios:

$$\mathbf{T}_{l,t} = \begin{pmatrix} T_{\text{traffic}} \\ T_{\text{industry}} \\ T_{\text{dust}} \\ T_{\text{biomass}} \end{pmatrix}$$

Let the **confounder vector** (meteorology) be:

$$\mathbf{W}_{l,t} = \begin{pmatrix} \text{Temp} \\ \text{RH} \\ U_{\text{wind}} \\ V_{\text{wind}} \\ \text{PBLH} \end{pmatrix}$$

### 3.2 The Confounding Problem

Meteorological variables **W** confound the relationship between each proxy treatment **T_k** and the outcome **Y**. For example:

- High temperature → photochemical production of O₃ → faster NO₂ oxidation → lower observed NO₂/CO ratio, *independent* of traffic volume.
- Low PBLH → all surface concentrations amplified simultaneously → raw correlations between proxies and PM₂.₅ absorb the PBLH effect.

Naively regressing PM₂.₅ on proxy ratios produces **biased, meteorologically confounded** coefficient estimates. These cannot be used for policy counterfactuals.

### 3.3 Causal Estimand

We seek the **Average Partial Effect (APE)** of each treatment on the outcome, conditional on confounders:

$$\beta_k = \mathbb{E}\left[\frac{\partial Y}{\partial T_k} \,\bigg|\, \text{do}(T_k)\right]$$

interpreted as: "The expected change in PM₂.₅ for a unit increase in proxy *k*, with meteorology fixed."

Under the **Structural Causal Model (SCM)**:

$$Y = \beta_0 + \sum_{k} \beta_k T_k + g(\mathbf{W}) + \varepsilon$$

where g(**W**) is an arbitrary nuisance function, the APE is identified if:
1. **Unconfoundedness**: All common causes of **T_k** and **Y** are in **W** (encoded in the DAG).
2. **Overlap**: Each treatment has sufficient variation conditional on **W**.
3. **SUTVA**: No interference between observations.

---

## 4. Methodology

### 4.1 Causal DAG Specification

We formalize the causal structure as a DAG **G** = (**V**, **E**) where:

- **V** = {temp, humidity, wind_u, wind_v, pblh, proxy_traffic, proxy_industry, proxy_dust, proxy_biomass, pm₂.₅}
- **E** includes:
  - W → pm₂.₅ (meteorology directly influences ambient concentrations)
  - W → T_k, ∀k (meteorology influences each proxy signal)
  - T_k → pm₂.₅, ∀k (each source proxy causally contributes to PM₂.₅)

```
  [temp] [humidity] [wind_u] [wind_v] [pblh]
     |        |         |        |       |
     +--------+---------+--------+-------+
     |                                   |
     v                                   v
[T_traffic] [T_industry] [T_dust] [T_biomass]   ← treatments
     |            |           |         |
     +------------+-----------+---------+------→ [PM₂.₅] ← outcome
                                                   ↑
                              [W] ─────────────────+
```

This DAG is implemented via NetworkX DiGraph and verified via DoWhy's `CausalModel` API, enabling formal identification of the Average Treatment Effect for each proxy via the **backdoor criterion** (all backdoor paths from T_k to Y are blocked by W).

### 4.2 Proxy Feature Engineering

Each proxy is computed from freely available gas-phase and PM measurements:

| Proxy | Formula | Scientific Basis |
|---|---|---|
| Traffic | $T_{\text{tr}} = \frac{\text{NO}_2}{\text{CO} + \varepsilon}$ | NO₂ decays faster than CO downwind; fresh exhaust has high NO₂/CO |
| Industry | $T_{\text{ind}} = \frac{\text{SO}_2}{\text{PM}_{2.5} + \varepsilon}$ | SO₂ primarily from fuel combustion (power plants, boilers, refineries) |
| Dust | $T_{\text{dust}} = \frac{\max(0, \text{PM}_{10} - \text{PM}_{2.5})}{\text{PM}_{10} + \varepsilon}$ | Coarse fraction (2.5–10 µm) is dominantly mechanically generated |
| Biomass | $T_{\text{bio}} = \frac{\text{K}}{\text{PM}_{2.5} + \varepsilon}$ (or OC/EC) | K⁺ is the classical biomass burning tracer |

All ratios use a numerical stability guard ε to prevent division by zero from noisy sensors. When potassium (K) is unavailable for the biomass proxy, the module falls back to OC/EC (organic-to-elemental carbon), a well-established alternative tracer.

**Satellite augmentation**: NASA FIRMS Fire Radiative Power (FRP) is optionally incorporated into the biomass proxy as:

$$T_{\text{bio}} = \text{CO} \times \ln(1 + \text{FRP}_{\text{sum}})$$

when the `NASA_FIRMS_MAP_KEY` API key is configured, providing spatial fire evidence independent of ground sensors.

### 4.3 Wind Vectorization and Upwind Projection

Raw wind speed and direction are decomposed into zonal (U) and meridional (V) components via standard trigonometric projection:

$$U = -v_s \sin\left(\frac{\pi \cdot \theta}{180}\right), \quad V = -v_s \cos\left(\frac{\pi \cdot \theta}{180}\right)$$

These components serve as confounders in the DML pipeline; upwind projections enable spatial attribution when multiple monitoring stations are available.

### 4.4 Double Machine Learning Pipeline

The DML estimator proceeds in two stages using 5-fold cross-fitting:

**Stage 1 — Nuisance Residualization** (implemented with LightGBM):

For each fold (train/test split):

$$\tilde{Y} = Y - \hat{m}_Y(\mathbf{W}), \quad \text{where } \hat{m}_Y(\mathbf{W}) = \mathbb{E}[Y \mid \mathbf{W}]$$

$$\tilde{T}_k = T_k - \hat{m}_{T_k}(\mathbf{W}), \quad \forall k$$

The nuisance models $\hat{m}_Y$ and $\hat{m}_{T_k}$ are LightGBM regressors (100 estimators, max depth 5) trained on the training fold and applied out-of-fold, preventing data leakage. This residualization removes the component of variance in both Y and each T_k that is explained by meteorology.

**Stage 2 — Orthogonal Structural Estimation**:

$$\tilde{Y} = \beta_0 + \sum_k \beta_k \tilde{T}_k + \epsilon$$

Estimated via non-negative constrained ordinary least squares (`LinearRegression(positive=True)`). The non-negativity constraint is scientifically motivated: each proxy is designed so that increasing a source's chemical signature cannot causally *reduce* PM₂.₅.

The non-negativity constraint also provides regularization that improves stability when proxies are mildly collinear.

**Neyman Orthogonality**: The moment condition $\mathbb{E}[\psi(\beta; \tilde{Y}, \tilde{T}, \mathbf{W})] = 0$ is locally insensitive to first-order perturbations in the nuisance estimators, meaning estimation errors in Stage 1 do not bias the Stage 2 coefficients to first order. This is the defining property of DML.

### 4.5 Counterfactual Policy Simulation

Given fitted coefficients **β̂**, the counterfactual PM₂.₅ under intervention do(T_k → T_k · (1 + δ_k)) is:

$$\text{PM}_{2.5}^{\text{cf}} = \max\left(0, \hat{\beta}_0 + \sum_k \hat{\beta}_k \cdot T_k \cdot (1 + \delta_k)\right)$$

The expected reduction is:

$$\Delta\text{PM}_{2.5} = \hat{\beta}_k \cdot T_k \cdot \delta_k$$

This is a **ceteris paribus** (all else equal) counterfactual: weather covariates are held fixed, isolating the effect of the emission-side intervention. The `PolicySimulator` class exposes `what_if()` and `scenario_summary()` interfaces for single and multi-source interventions respectively.

### 4.6 System Architecture

```
User Location Request
        ↓
   FastAPI Backend  ──── Open-Meteo AQ API (PM₂.₅, PM₁₀, NO₂, SO₂, CO)
        |           ──── Open-Meteo Weather API (Temp, RH, PBLH, Wind)
        |           ──── NASA FIRMS API (FRP, optional)
        |
   Attribution Engine (Proxy Screening or Causal DML)
        |
   SQLite Observation Store (historical trend retrieval)
        |
   Streamlit Dashboard ← visualization, policy sliders
```

Endpoints:
- `GET /api/v1/air-quality?latitude=&longitude=` — live attribution
- `GET /api/v1/history?latitude=&longitude=&days=N` — stored observations
- `GET /health`, `GET /ready` — operational health checks

---

## 5. Data Sources

| Source | Variables | Provider | Latency | Cost |
|---|---|---|---|---|
| Open-Meteo AQ | PM₂.₅, PM₁₀, NO₂, SO₂, CO, Dust | Open-Meteo | ~1 h | Free |
| Open-Meteo Weather | Temp, RH, Wind Speed/Dir, PBLH | Open-Meteo | ~1 h | Free |
| NASA FIRMS | Fire Radiative Power (FRP) | NASA EarthData | ~3 h | Free (key required) |
| OpenAQ | Station PM/gas observations | OpenAQ API | Variable | Free |

All data sources are freely accessible without institutional agreements, making CAA globally deployable.

---

## 6. Current Results and Validation

### 6.1 Synthetic Ground-Truth Recovery

As a proof of concept, we generate a synthetic dataset with known causal effects:

$$\text{PM}_{2.5} = 10 + 50 \cdot T_{\text{tr}} + 30 \cdot T_{\text{ind}} + 20 \cdot T_{\text{dust}} + 15 \cdot T_{\text{bio}} + 2 \cdot \text{Temp} - 1.5 \cdot U_{\text{wind}} + \mathcal{N}(0, 4)$$

The DML engine (n=1000, 5-fold cross-fitting) recovers coefficients within expected statistical noise, demonstrating that the orthogonalization step successfully separates the causal source effects (50, 30, 20, 15) from the weather confounding terms (2·Temp, −1.5·U), which are absent in the second-stage output.

### 6.2 Live API Proxy Screening (Current Mode)

The deployed API currently operates in `proxy_screening` mode, returning deterministic heuristic attribution (normalized to 100%) from real-time Open-Meteo data for any global coordinate. Example request/response for Hyderabad, India (17.385°N, 78.487°E):

```
GET /api/v1/air-quality?latitude=17.385&longitude=78.4867
→ {
    "aqi_us": 142,
    "pm2_5": 54.2,
    "source_attribution": {
        "traffic": 0.38,
        "dust": 0.31,
        "biomass": 0.21,
        "industry": 0.10
    },
    "dominant_source": "traffic",
    "attribution_mode": "proxy_screening",
    "causal_validity": "not_established"
  }
```

> **Important caveat**: The 100% normalization is a mathematical contract, not a proof that sources contributed those exact shares. These screening estimates require DML validation before causal claims can be made.

---

## 7. Limitations and Honest Scope

1. **Proxy Validity**: The chemical ratios are valid *screening indicators* but are not chemically equivalent to speciated receptor data. SO₂/PM₂.₅ can be elevated by non-industrial sources (volcanic outgassing, shipping) in some geographies.

2. **Causal DML not yet validated on real receptor data**: The DML pipeline is implemented and validated on synthetic data; real-world validation against PMF/CMB results from co-located filter networks is the critical next step.

3. **Unconfoundedness assumption**: The DAG assumes meteorology captures all common causes. Unobserved confounders (e.g., economic activity cycles correlated with both traffic and weather) could violate this assumption.

4. **Time-aware cross-fitting needed**: The current k-fold split is random; atmospheric time-series have autocorrelation structures that require temporal blocking in CV to avoid information leakage.

5. **Single-receptor setup**: The current architecture estimates APEs at a single location over time. Spatial pooling, panel methods, and multi-site transfer are future work.

---

## 8. Roadmap to Full Causal Validation

| Phase | Goal | Status |
|---|---|---|
| A | Freeze proxy screening baseline | ✅ Done |
| B | Canonicalize proxy formulas and unit normalization | 🔄 In Progress |
| C | Separate `proxy_screening` and `causal_dml` API modes | 🔄 In Progress |
| D | Build weather-aligned training dataset | ⏳ Planned |
| E | Implement time-aware DML, uncertainty, refutation tests | ⏳ Planned |
| F | Connect trained DML coefficients to counterfactual engine | ⏳ Planned |
| G | Historical batch storage and Parquet export | 🔄 Partial |
| H–K | API hardening, dashboard trust signals, deployment | ⏳ Planned |

---

## 9. Conclusion

We present Causal Air Apportionment (CAA), a framework that combines atmospheric proxy chemistry, formal causal graph specification, and Double Machine Learning to attribute ambient PM₂.₅ to its emission sources from freely available real-time data. By framing source apportionment as a causal inference problem under meteorological confounding, CAA produces coefficients that support genuine ceteris-paribus policy counterfactuals — answering not just "what are the sources?" but "what would happen to PM₂.₅ if we reduced emissions from source k?" The system is globally applicable without physical instrumentation and is designed to complement, not replace, filter-based methods where those are available. Full causal validation against speciated receptor data remains the critical next step before production-grade scientific claims can be made.

---

## References

1. Chernozhukov, V., Chetverikov, D., Demirer, M., Duflo, E., Hansen, C., Newey, W., & Robins, J. (2018). Double/debiased machine learning for treatment and structural parameters. *The Econometrics Journal*, 21(1), C1–C68.
2. Sharma, A., & Kiciman, E. (2020). DoWhy: An end-to-end library for causal inference. *arXiv:2011.04216*.
3. U.S. EPA (2014). EPA Positive Matrix Factorization (PMF) 5.0 Fundamentals and User Guide.
4. GBD 2019 Risk Factors Collaborators (2020). Global burden of 87 risk factors in 204 countries and territories, 1990–2019. *The Lancet*, 396(10258), 1223–1249.
5. Paatero, P., & Tapper, U. (1994). Positive matrix factorization: A non-negative factor model with optimal utilization of error estimates of data values. *Environmetrics*, 5(2), 111–126.
6. He, Q., Huang, B. (2021). Satellite-based mapping of daily high-resolution ground PM₂.₅ in China via space-time regression modeling. *Remote Sensing of Environment*, 206, 72–83.
7. Open-Meteo (2024). Open-Meteo Air Quality API Documentation. https://open-meteo.com/en/docs/air-quality-api
8. NASA FIRMS (2024). Fire Information for Resource Management System. https://firms.modaps.eosdis.nasa.gov/

---

## Appendix A: Proxy Formula Versions

All proxy computations are versioned. The formulas in this paper correspond to `proxy_formula_version: proxy-v1`.

| Field | Formula | ε |
|---|---|---|
| traffic_ratio | NO₂ / CO | 1e-6 |
| industry_ratio | SO₂ / PM₂.₅ | 1e-6 |
| dust_ratio | clip(0,1)[(PM₁₀ - PM₂.₅) / PM₁₀] | 1e-6 |
| biomass_ratio | K / PM₂.₅ (or OC / EC if K unavailable) | 1e-6 |

## Appendix B: DML Hyperparameters

| Parameter | Value |
|---|---|
| Stage 1 model | LightGBM Regressor |
| n_estimators | 100 |
| max_depth | 5 |
| CV folds (n_splits) | 5 |
| CV type | KFold (shuffle=True) [→ temporal blocking planned] |
| Stage 2 model | OLS with non-negativity constraint |
| random_state | 42 |

## Appendix C: API Response Schema

```json
{
  "timestamp": "2026-11-03T10:00:00Z",
  "latitude": 17.385,
  "longitude": 78.487,
  "aqi_us": 142,
  "pm2_5": 54.2,
  "pm10": 78.1,
  "no2": 34.5,
  "so2": 8.2,
  "co": 0.6,
  "source_attribution": {
    "traffic": 0.38,
    "dust": 0.31,
    "biomass": 0.21,
    "industry": 0.10
  },
  "dominant_source": "traffic",
  "attribution_mode": "proxy_screening",
  "causal_validity": "not_established",
  "model_version": "proxy-v1",
  "proxy_formula_version": "proxy-v1",
  "data_quality": "modeled",
  "provider": "open-meteo"
}
```
