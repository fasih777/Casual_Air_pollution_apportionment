"""Natural experiment: the COVID-19 lockdown in Delhi (25 March 2020).

    python experiments/delhi_lockdown.py

The lockdown stopped most traffic and construction while power plants and some industry kept
running. If the estimator captures real source effects, its traffic (and dust) contributions should
fall far more than its industry contribution, after removing the effect of weather.

Design: fit the shared DML engine on Delhi city-mean data from 1 Jan 2018 to 21 Mar 2020 (before the
lockdown). Apply the fitted coefficients and the pre-lockdown weather models to the lockdown period
(25 Mar to 30 Apr 2020) and to the same calendar weeks of 2019. The change in each source's mean
weather-adjusted contribution between those two windows is the estimated lockdown effect.

Inputs:  data/raw/kaggle_india/{station_hour,stations}.csv (CPCB hourly via Kaggle),
         data/site_inputs/delhi_weather.csv (ERA5 via Open-Meteo, Asia/Kolkata time)
Outputs: results/delhi/lockdown.json and results/delhi/lockdown_daily.csv
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.features.tracers import confounders, prepare, tracers  # noqa: E402
from src.models.config import load_config, treatment_names  # noqa: E402
from src.models.double_ml_engine import fit_dml  # noqa: E402

OUT = ROOT / "results" / "delhi"
TRAIN = ("2018-01-01", "2020-03-21")
LOCK = ("2020-03-25", "2020-04-30")
BASE = ("2019-03-25", "2019-04-30")
N_STATIONS = 8


def delhi_hourly() -> pd.DataFrame:
    st = pd.read_csv(ROOT / "data/raw/kaggle_india/stations.csv")
    ids = st[st.City == "Delhi"].StationId
    cols = ["StationId", "Datetime", "PM2.5", "PM10", "NO2", "SO2", "CO"]
    h = pd.read_csv(ROOT / "data/raw/kaggle_india/station_hour.csv", usecols=cols, parse_dates=["Datetime"])
    h = h[h.StationId.isin(ids) & (h.Datetime >= TRAIN[0])]
    cov = h.groupby("StationId")[cols[2:]].apply(lambda x: x.notna().mean()).min(axis=1)
    best = cov.sort_values(ascending=False).index[:N_STATIONS]
    city = (h[h.StationId.isin(best)].groupby("Datetime")[cols[2:]].mean()
            .rename(columns={"PM2.5": "pm25", "PM10": "pm10", "NO2": "no2", "SO2": "so2", "CO": "co"}))
    w = pd.read_csv(ROOT / "data/site_inputs/delhi_weather.csv", parse_dates=["datetime"]).set_index("datetime")
    df = city.join(w, how="inner")
    frp_path = ROOT / "data/site_inputs/delhi_frp.csv"
    if frp_path.exists():                    # daily VIIRS fire power within 100 km (NASA FIRMS)
        f = pd.read_csv(frp_path, parse_dates=["date"]).set_index("date").frp
        df["frp"] = df.index.normalize().map(f).fillna(0.0).values
    else:
        df["frp"] = 0.0                      # no FIRMS data: biomass tracer is not identified
    df.attrs["stations"] = list(best)
    return df


def main() -> None:
    cfg = load_config()
    OUT.mkdir(parents=True, exist_ok=True)
    raw = delhi_hourly()
    h = prepare(raw)
    T = tracers(h, cfg=cfg)
    W = confounders(h, cfg=cfg)
    names = [n for n in treatment_names(cfg) if T[n].std() > 0]          # drop the all-zero biomass tracer
    data = pd.concat([h[["pm25"]], T[names], W], axis=1).dropna()
    train = data[TRAIN[0]:TRAIN[1]]
    res = fit_dml(train[names].values, train[W.columns].values, train["pm25"].values, ts=train.index,
                  names=names, cfg=cfg)

    from src.models.double_ml_engine import nuisance_model
    g = nuisance_model(cfg).fit(train[W.columns].values, train["pm25"].values)   # weather-expected PM2.5

    def decompose(window):
        d = data[window[0]:window[1]]
        g_hat = g.predict(d[W.columns].values)
        con = res.apply(d[names].values, d[W.columns].values).sum(1)
        return {"observed": float(d.pm25.mean()), "weather_expected": float(g_hat.mean()),
                "tracer_contributions": float(con.mean()), "unexplained": float((d.pm25.values - g_hat - con).mean())}

    def effects(window):
        d = data[window[0]:window[1]]
        e = pd.DataFrame(res.apply(d[names].values, d[W.columns].values), index=d.index, columns=names)
        return e, d

    e_lock, d_lock = effects(LOCK)
    e_base, d_base = effects(BASE)
    # Placebo: the same weeks of 2019 against 2018, when nothing comparable happened.
    e_p19, d_p19 = effects(BASE)
    e_p18, d_p18 = effects(("2018-03-25", "2018-04-30"))
    summary = {
        "stations": raw.attrs["stations"], "train_hours": int(len(train)), "beta": res.coefficients(),
        "diagnostics": res.diagnostics,
        "observed_mean": {
            "lockdown": d_lock[["pm25"] + names].mean().round(2).to_dict(),
            "same_weeks_2019": d_base[["pm25"] + names].mean().round(2).to_dict(),
        },
        "weather_adjusted_contribution_ugm3": {
            "lockdown": e_lock.mean().round(2).to_dict(),
            "same_weeks_2019": e_base.mean().round(2).to_dict(),
            "change": (e_lock.mean() - e_base.mean()).round(2).to_dict(),
        },
        "placebo_2019_minus_2018": {
            "contribution_change": (e_p19.mean() - e_p18.mean()).round(2).to_dict(),
            "observed_pm25_change": round(float(d_p19.pm25.mean() - d_p18.pm25.mean()), 2),
        },
        "observed_pm25_change_lockdown": round(float(d_lock.pm25.mean() - d_base.pm25.mean()), 2),
        "decomposition": {"lockdown": decompose(LOCK), "same_weeks_2019": decompose(BASE)},
        "windows": {"train": TRAIN, "lockdown": LOCK, "baseline": BASE},
    }
    (OUT / "lockdown.json").write_text(json.dumps(summary, indent=1, default=float))
    pd.concat([e_base.resample("D").mean().add_suffix("_2019"), e_lock.resample("D").mean().add_suffix("_2020")],
              axis=1).to_csv(OUT / "lockdown_daily.csv")
    print(json.dumps({k: summary[k] for k in ("beta", "weather_adjusted_contribution_ugm3")}, indent=1, default=float))


if __name__ == "__main__":
    main()
