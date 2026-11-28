# Causal Air Apportionment (CAA)

Estimating how much of the PM2.5 at a monitor comes from traffic, industry, dust and
biomass burning, using routine monitor data and **Double Machine Learning (DML)**
instead of expensive laboratory filter chemistry. A live web app shows official
air-quality readings for Indian cities alongside a transparent, clearly labelled
source screening.

## Status (honest)

| Part | Status |
|---|---|
| Live air quality (CPCB, US EPA NowCast method) | Working, tested |
| Live source attribution in the app | **Proxy screening only** (`attribution_mode: proxy_screening`), a deterministic scoring formula, not the causal model |
| Causal DML estimator | Research code; one implementation in `src/models/double_ml_engine.py` |
| Synthetic validation | Done (known ground truth, 20 seeds) |
| Real-data validation | Fresno, CA against PMF: **no meaningful agreement yet** (mean r ≈ 0.06). The PMF reference used there is not independent; see `CAA_Plan_to_10_10` Phase 1 |

## How the estimator works

Partially linear model, cross-fitted:

1. **Stage 1:** LightGBM predicts PM2.5 and each tracer from the confounders (weather and time),
   out-of-fold, using **blocked temporal folds** (30-day blocks, 48 h embargo) so that hourly
   serial correlation cannot leak between training and test data.
2. **Stage 2:** non-negative least squares of the PM2.5 residual on the tracer residuals gives
   one coefficient (β) per source.

**Treatments (proxy-v2 tracers).** None contains PM2.5, so the outcome cannot move a treatment by construction.

| Name | Tracer |
|---|---|
| `traffic_no2` | NO2 (or NO2/(CO+ε)) |
| `industry_so2` | SO2 |
| `dust_coarse` | max(0, PM10 − PM2.5), or an independent coarse channel |
| `biomass_co_frp` | CO × ln(1 + FRP), where FRP is NASA FIRMS fire radiative power |

The earlier ratio proxies (NO2/CO, SO2/PM2.5, coarse fraction, K/PM2.5) are kept **only as a
labelled baseline** (`ratio_proxies_v1`), because three of them divide by PM2.5.

**Confounders:** temperature, relative humidity, boundary-layer height, wind u and v, solar radiation,
log(1 + 24 h precipitation), hour-of-day harmonics, and a weekend flag.

Every setting (folds, block length, embargo, LightGBM parameters, bootstrap) is in
**`config/caa.yaml`**. The code reads it, and the paper's hyperparameter appendix is
generated from it.

## Repository layout

```text
config/caa.yaml                 every estimator setting
src/models/double_ml_engine.py  the DML estimator: blocked/random splits, NNLS, bootstrap, diagnostics
src/features/tracers.py         proxy-v2 tracers, confounder matrix, v1 ratio baseline
src/models/counterfactual.py    what-if scenarios from fitted coefficients
src/utils/metrics.py            DoWhy refutation tests
run_real_validation.py          real-data protocol: 5 estimators vs a PMF reference
prepare_fresno_data.py          builds the Fresno inputs
backend/                        FastAPI: live CPCB data, maps, places search, research results
frontend/                       Next.js web app
tests/                          pytest suite, including the β-recovery regression test
caapaper.tex                    research paper draft
```

## Reproduce

```bash
python -m venv .venv && .venv\Scripts\activate      # Windows (source .venv/bin/activate elsewhere)
pip install -r requirements-dev.txt
pytest                                               # includes: blocked DML recovers β within ±15%
python run_real_validation.py --demo                 # pipeline smoke test on SIMULATED data
python run_real_validation.py --hourly-csv site_hourly.csv --pmf-csv pmf_daily.csv \
    --factor-map '{"traffic":["Gasoline","Diesel"],"industry":["Industrial"],"dust":["Soil"],"biomass":["Biomass"]}'
```

The demo numbers are a pipeline check, not results; never put them in the paper.

## Run the web app (Windows)

1. Copy `.env.example` to `.env` and add the free keys: `OPENAQ_API_KEY`, `DATA_GOV_IN_KEY`,
   `WAQI_TOKEN`, and optionally `NASA_FIRMS_MAP_KEY`.
2. Double-click `start.bat`. It starts the API on port 8000 and the site on
   http://localhost:3000, and rebuilds the site when the code has changed.
   `start.bat offline` uses recorded data only, which is useful for a demo without internet.

Live readings use only official CPCB monitors. The Indian AQI is CPCB's National AQI (the city
value is the average of station AQIs, as in CPCB's bulletin). The US AQI applies the US EPA's
NowCast method to the same stations' hourly PM2.5.

## Data sources

CPCB (via data.gov.in and OpenAQ), Open-Meteo (weather, ERA5 archive), NASA FIRMS (fires),
WAQI (weather and forecast on the map), and EPA AQS/CSN for the US validation sites.
Each provider's terms apply to its data. No data is committed; scripts download it.

## License

MIT for the code.
