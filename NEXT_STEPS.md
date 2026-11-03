# Causal Air Pollution Apportionment
## Production Roadmap and Working Agreement

**Date:** 2026-09-22
**Project status:** Live proxy-screening application; causal DML integration is not complete.

This document is the execution plan for the remaining work. It records what is true today, what we will build next, and the checks required before describing the system as production-ready.

    ## 1. Current Product Truth

    The application currently provides:

    - Live modeled air-quality data from Open-Meteo.
    - Global location search and coordinate input.
    - Current US AQI, PM2.5, PM10, NO2, SO2, CO, and dust values.
    - Optional NASA FIRMS fire corroboration.
    - Deterministic proxy screening for four source categories:
    - Vehicular Traffic
    - Construction/Road Dust
    - Industrial Boilers/Factories
    - Biomass/Open Burning
    - Exact 100% normalization of the displayed proxy distribution.
    - Data-quality and capped proxy-confidence fields.
    - FastAPI health, readiness, rate limiting, caching, and CORS controls.
    - SQLite observation storage and historical trend retrieval.
    - Streamlit dashboard integration.
    - Unit/API tests and Docker Compose configuration.

    The application does **not** yet provide validated causal source apportionment. The displayed source percentages are screening indicators, not laboratory-equivalent PMF/CMB results.

## 2. Non-Negotiable Scientific Language

Until the DML workflow is trained, validated, and connected to the API, use these terms:

- `proxy_screening`
- `modeled air-quality estimate`
- `likely source signal`
- `deterministic atmospheric proxy`

Do not use these terms for the current live result:

- proven causal contribution
- measured source contribution
- exact emission share
- laboratory-grade apportionment

The exact sum of 100% is a normalization contract, not proof that the physical sources contributed those exact percentages.

## 3. Target Architecture

```text
User location
    |
    v
Streamlit dashboard
    |
    v
FastAPI
    |
    +--> Open-Meteo current air quality
    +--> Open-Meteo weather/confounders
    +--> Optional NASA FIRMS fire evidence
    +--> Observation store
    +--> Versioned attribution engine

Offline batch workflows
    |
    +--> Open-Meteo global grid snapshots
    +--> Optional CAMS bulk raster downloads
    +--> Optional OpenAQ historical/bulk observations
    +--> Feature and weather alignment
    +--> DML training and validation
    +--> Parquet/GeoParquet model artifacts
```

Live requests must remain fast and must not wait for CAMS queued downloads or model training. CAMS and DML training belong in scheduled/offline workflows.

## 4. Execution Phases

### Phase A: Freeze the Current Baseline

- [x] Rotate exposed Copernicus credentials.
- [x] Keep `.cdsapirc`, `.env`, `.cache`, and CAMS output outside Git.
- [x] Run tests from the project virtual environment.
- [x] Confirm `/health`, `/ready`, and `/api/v1/air-quality`.
- [x] Record the current Hyderabad smoke-test response.
- [x] Keep the live API in `proxy_screening` mode.

Baseline command:

```bat
cd C:\Users\Fasihuddin\Desktop\causal-air-apportionment
.venv\Scripts\activate
python -m pytest -q
```

Acceptance criteria:

- All tests pass.
- No secrets appear in source control or logs.
- Live response includes timestamp, units, data quality, confidence, and method.

### Phase B: Make Proxy Formulas Explicit and Unit-Safe

Implement versioned, documented proxy features:

$$
P_{traffic} = \frac{NO_2}{CO + \epsilon}
$$

$$
P_{dust} = \frac{\max(0, PM_{10} - PM_{2.5})}{PM_{2.5} + \epsilon}
$$

$$
P_{industry} = \frac{SO_2}{PM_{2.5} + \epsilon}
$$

$$
P_{biomass} = CO \times \log(1 + FRP)
$$

Tasks:

- [ ] Add one canonical proxy implementation shared by live and batch paths.
- [ ] Normalize features before combining them because pollutant units differ.
- [ ] Preserve missing values as missing and attach field-level quality flags.
- [ ] Prevent CO from being silently double-counted without documenting the overlap.
- [ ] Add `proxy_formula_version` to every attribution response.
- [ ] Add tests for zero, missing, negative, extreme, and mixed-unit inputs.

Acceptance criteria:

- The code and documentation use the same formulas.
- A synthetic input with known proxy ordering produces the expected dominant signal.
- No raw CO magnitude overwhelms all other signals merely because of units.

### Phase C: Separate Proxy Screening from Causal DML

Create explicit attribution modes:

```text
proxy_screening
causal_dml
```

For `proxy_screening`:

- Use current Open-Meteo pollutant data.
- Report heuristic percentages and capped confidence.
- State that causal validity is not established.

For `causal_dml`:

- Require a trained, versioned model artifact.
- Require aligned pollutant, weather, and satellite features.
- Reject requests outside the model's supported geography/time range.
- Return model version, training period, metrics, and assumptions.

API response fields to add:

```json
{
  "attribution_mode": "proxy_screening",
  "causal_validity": "not_established",
  "model_version": "proxy-v1",
  "proxy_formula_version": "proxy-v1"
}
```

### Phase D: Build the Weather-Aligned Training Dataset

Each training row must contain:

```text
timestamp
latitude
longitude
pm2_5
pm10
nitrogen_dioxide
sulphur_dioxide
carbon_monoxide
dust
frp_sum_mw
temperature
humidity
wind_u
wind_v
pblh
```

Tasks:

- [ ] Choose supported training geographies first instead of claiming universal causal validity.
- [ ] Fetch and align Open-Meteo weather/confounders by timestamp and coordinate.
- [ ] Store source timestamps and provider metadata.
- [ ] Record missingness and interpolation decisions.
- [ ] Remove synthetic potassium from production training data.
- [ ] Keep CAMS downloads as offline batch jobs.
- [ ] Add dataset schema validation before training.

Acceptance criteria:

- Every training row has a documented timestamp alignment rule.
- No exact timestamp merge is used when nearest-time tolerance is required.
- Dataset provenance is reproducible.

### Phase E: Implement and Validate DML

The intended DML workflow is:

$$
\tilde{Y} = Y - \hat{E}[Y \mid W]
$$

$$
\tilde{T}_k = T_k - \hat{E}[T_k \mid W]
$$

$$
\tilde{Y} = \sum_k \beta_k \tilde{T}_k + \epsilon
$$

Tasks:

- [ ] Replace random K-fold validation with time-aware cross-fitting.
- [ ] Add minimum sample-size and fold-count validation.
- [ ] Measure nuisance-model performance for outcome and treatments.
- [ ] Check treatment overlap and variation.
- [ ] Store coefficient uncertainty or bootstrap intervals.
- [ ] Add residual and placebo/refutation tests.
- [ ] Decide whether non-negative coefficients are scientifically justified.
- [ ] Version the trained model and feature schema.
- [ ] Validate on synthetic data with known effects.
- [ ] Validate against independent reference measurements.

Acceptance criteria:

- The model recovers known synthetic effects within a defined tolerance.
- Weather confounding is demonstrated in a controlled simulation.
- Model reports include uncertainty and failure conditions.
- No live API request trains a model.

### Phase F: Connect Trained DML to Counterfactual Simulation

The current dashboard reconstructs coefficients from displayed percentages. That is only a UI approximation and must be removed for DML mode.

The production counterfactual must use trained coefficients:

$$
\Delta PM_{2.5} = \beta_k \times P_k \times intervention_k
$$

$$
PM_{2.5}^{cf} = \max(0, PM_{2.5}^{baseline} - \Delta PM_{2.5})
$$

Tasks:

- [ ] Use persisted DML coefficients in causal mode.
- [ ] Keep weather covariates fixed for ceteris-paribus scenarios.
- [ ] Recompute dependent proxies when an intervention logically changes them.
- [ ] Report baseline, counterfactual, delta, assumptions, and uncertainty.
- [ ] Prevent policy sliders from operating when model support is insufficient.

### Phase G: Historical Storage and Batch Data

Tasks:

- [x] Store current observations in SQLite.
- [x] Return historical observations through `/api/v1/history`.
- [ ] Add uniqueness/deduplication for repeated provider observations.
- [ ] Add retention and cleanup policies.
- [ ] Add a production database option for multi-instance deployment.
- [ ] Add scheduled Open-Meteo grid snapshots.
- [ ] Test CAMS download with a small region and one variable.
- [ ] Keep CAMS credentials out of application request paths.
- [ ] Export validated Parquet/GeoParquet snapshots.

Recommended first batch test:

```bat
python global_air_engine.py --resolution 10 --no-openaq --out test_snapshot.parquet --fmt parquet
```

Only after that succeeds:

```bat
python global_air_engine.py --resolution 5 --no-openaq --out global_snapshot.parquet --fmt parquet
```

### Phase H: API and Operational Hardening

Tasks:

- [x] Add health and readiness endpoints.
- [x] Add rate limiting.
- [x] Add configurable CORS.
- [x] Add upstream caching and retries.
- [x] Add provider failure handling.
- [ ] Add request IDs.
- [ ] Add structured JSON logs.
- [ ] Add provider latency/error metrics.
- [ ] Add cache size/eviction controls.
- [ ] Add API timeout budgets per dependency.
- [ ] Add explicit stale-data response metadata.
- [ ] Add abuse protection for geocoding and coordinate scans.

### Phase I: Dashboard and User Trust

Tasks:

- [x] Replace hardcoded live attribution with API response.
- [x] Remove fabricated history and SHAP values.
- [x] Display timestamp and provider.
- [x] Display units, data quality, and proxy confidence.
- [ ] Display attribution mode prominently.
- [ ] Display causal-validity status.
- [ ] Display FIRMS unavailable/configured/available state.
- [ ] Explain modeled estimate versus physical station measurement.
- [ ] Disable or relabel policy simulation when only proxy mode is active.
- [ ] Add visible stale-data and partial-data states.

### Phase J: Deployment and Security

Tasks:

- [x] Add Dockerfile and Docker Compose.
- [x] Add `.dockerignore`.
- [x] Use a non-root container user.
- [x] Add backend health check.
- [ ] Run the Docker image build with Docker Desktop enabled.
- [ ] Mount persistent observation storage.
- [ ] Configure production CORS origins.
- [ ] Inject secrets through deployment secret management.
- [ ] Scan the final image for vulnerabilities.
- [ ] Pin and regularly review dependencies.
- [ ] Add CI for tests, syntax, dependency audit, and image build.

### Phase K: Production Readiness Review

Before release, verify:

- [ ] No credentials are present in Git history, logs, images, or artifacts.
- [ ] `python -m pytest -q` passes in the release environment.
- [ ] Docker image builds successfully.
- [ ] `/health` and `/ready` behave correctly during provider outages.
- [ ] Open-Meteo timeout and stale-data behavior is tested.
- [ ] FIRMS failure does not crash live attribution.
- [ ] Rate limits are verified with repeated requests.
- [ ] Historical storage survives restart.
- [ ] Dashboard has no fabricated fallback values.
- [ ] Proxy results are not labeled as proven causal shares.
- [ ] DML results are not exposed until training and validation gates pass.
- [ ] Privacy, licensing, and provider terms are documented.

## 5. Required Test Commands

```bat
cd C:\Users\Fasihuddin\Desktop\causal-air-apportionment
.venv\Scripts\activate
python -m pytest -q
python -m compileall -q backend src app tests
```

Backend smoke checks:

```text
GET http://127.0.0.1:8000/health
GET http://127.0.0.1:8000/ready
GET http://127.0.0.1:8000/api/v1/air-quality?latitude=17.385&longitude=78.4867
GET http://127.0.0.1:8000/api/v1/history?latitude=17.385&longitude=78.4867&days=30
```

Dashboard:

```bat
streamlit run app/dashboard.py
```

Deployment:

```bat
docker compose config
docker compose up --build
```

## 6. Definition of Done

The project can be called production-ready only when:

1. Live data, storage, API, and dashboard behavior are covered by automated tests.
2. Proxy screening and causal DML are separate, visible modes.
3. The DML model has aligned data, time-aware validation, uncertainty, and independent reference validation.
4. Counterfactuals use persisted trained coefficients rather than percentages reconstructed in the UI.
5. All provider failures degrade transparently without fabricated data.
6. Secrets are rotated, excluded from Git, and injected securely.
7. The container builds, runs as non-root, passes health checks, and persists required state.
8. Scientific claims in the UI match the evidence actually available.

Until these conditions are met, the accurate product description is:

> A real-time modeled air-quality explorer with deterministic pollution-source proxy screening and policy-oriented scenario analysis.
