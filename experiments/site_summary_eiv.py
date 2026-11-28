"""Site summary table and the measurement-error (attenuation) sensitivity for the real data.

    python experiments/site_summary_eiv.py

For each EPA site and for Delhi: fits blocked DML on the full hourly record, then recomputes the
second stage with the errors-in-variables correction (eiv_fit) for assumed hourly instrument noise of
5% and 10% of each tracer's mean. Dust is PM10 - PM2.5, so its noise combines two instruments.
Reports raw beta, corrected beta and the implied attenuation factor lambda_k = 1 - sigma_k^2 / Var(T_res_k).

Outputs: results/validation/site_summary.csv, results/validation/eiv.csv
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments"))

from src.features.tracers import confounders, prepare, tracers  # noqa: E402
from src.models.config import load_config, treatment_names  # noqa: E402
from src.models.double_ml_engine import eiv_fit, fit_dml  # noqa: E402

SEL = json.loads((ROOT / "data/epa/selection.json").read_text())
SITES = SEL["chosen"]
INFO = {c["site"]: c for c in SEL["candidates"]}
NOISE = (0.05, 0.10)


def noise_var(raw: pd.DataFrame, names: list[str], c: float) -> np.ndarray:
    m = raw.mean()
    sd = {"traffic_no2": c * m.no2, "industry_so2": c * m.so2,
          "dust_coarse": c * np.hypot(m.pm10, m.pm25), "biomass_co_frp": 0.0}
    return np.array([sd[n] ** 2 for n in names])


def analyse(label: str, raw: pd.DataFrame, cfg: dict) -> list[dict]:
    h = prepare(raw)
    T, W = tracers(h, cfg=cfg), confounders(h, cfg=cfg)
    names = [n for n in treatment_names(cfg) if T[n].std() > 0]
    data = pd.concat([h[["pm25"]], T[names], W], axis=1).dropna()
    r = fit_dml(data[names].values, data[W.columns].values, data["pm25"].values, ts=data.index, names=names,
                cfg=cfg, keep_models=False)
    ok = np.isfinite(r.Y_res) & np.isfinite(r.T_res).all(1)
    Tr, Yr = r.T_res[ok], r.Y_res[ok]
    rows = []
    for c in NOISE:
        nv = noise_var(raw, names, c)
        b = eiv_fit(Tr, Yr, nv)
        lam = 1 - nv / Tr.var(0)
        for k, n in enumerate(names):
            rows.append(dict(site=label, noise=c, source=n, beta_raw=r.beta[k], beta_eiv=b[k], **{"lambda": lam[k]}))
    print(label, "done", flush=True)
    return rows


def main() -> None:
    cfg = load_config()
    summ, eiv = [], []
    for s in SITES:
        raw = pd.read_csv(ROOT / f"results/validation/k6/{s}/hourly_input.csv", parse_dates=["datetime"]).set_index("datetime")
        sm = pd.read_csv(ROOT / f"results/validation/k6/{s}/summary_metrics.csv")
        i = INFO[s]
        row = dict(site=s, name=f"{i['city']}, {i['state']}", lat=i["latitude"], lon=i["longitude"],
                   filter_days=int(sm.n_days.iloc[0]), hours=len(raw),
                   complete=float(raw[["pm25", "pm10", "no2", "so2", "co"]].notna().all(1).mean()))
        for v in ["pm25", "no2", "so2", "co"]:
            row[f"{v}_mean"], row[f"{v}_sd"] = raw[v].mean(), raw[v].std()
        summ.append(row)
        eiv += analyse(s, raw, cfg)
    sys.path.insert(0, str(ROOT / "experiments"))
    from delhi_lockdown import delhi_hourly
    d = delhi_hourly()["2018-01-01":"2020-03-21"]
    eiv += analyse("delhi", d, cfg)
    pd.DataFrame(summ).to_csv(ROOT / "results/validation/site_summary.csv", index=False)
    pd.DataFrame(eiv).to_csv(ROOT / "results/validation/eiv.csv", index=False)
    print(pd.DataFrame(summ).round(2).to_string())
    print(pd.DataFrame(eiv).round(3).to_string())


if __name__ == "__main__":
    main()
