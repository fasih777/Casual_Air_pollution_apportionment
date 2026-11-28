"""Why do the bootstrap intervals under-cover, and what fixes it?

    python experiments/coverage_study.py --part eiv            # 20 seeds, cheap
    python experiments/coverage_study.py --part refit --seeds 0 1 2 --draws 30

Simulation as in synthetic_study.main_study (365 days, confounding 1, tracer noise 10% of SD).
Compares, per source, three 95% intervals for beta:
  residual   moving-block bootstrap of the cross-fitted residuals (the paper's default)
  refit      nested moving-block bootstrap: resample 7-day blocks of the raw hourly data, refit
             every LightGBM nuisance model and the second stage in each draw
  eiv        errors-in-variables second stage with the known noise variance, residual bootstrap
Outputs results/synthetic/coverage_eiv.csv and coverage_refit_<seeds>.csv.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments"))

from synthetic_study import BETA, SOURCES, simulate  # noqa: E402
from src.models.config import load_config  # noqa: E402
from src.models.double_ml_engine import block_bootstrap_idx, eiv_fit, fit_dml, nnls_fit  # noqa: E402

OUT = ROOT / "results" / "synthetic"
NOISE = 0.1


def rows_for(seed, kind, est, lo, hi):
    return [dict(seed=seed, interval=kind, source=s, beta=est[k], lo=lo[k], hi=hi[k], width=hi[k] - lo[k],
                 covered=float(lo[k] <= BETA[k] <= hi[k])) for k, s in enumerate(SOURCES)]


def eiv_part(seeds, draws, cfg):
    rows = []
    for s in seeds:
        d = simulate(s, days=365, conf=1.0, noise=NOISE)
        nv = (NOISE * d["T_true"].std(0)) ** 2
        r = fit_dml(d["T"], d["W"], d["y"], ts=d["ts"], cv="blocked", names=SOURCES, cfg=cfg, keep_models=False)
        ok = np.isfinite(r.Y_res) & np.isfinite(r.T_res).all(1)
        Yr, Tr = r.Y_res[ok], r.T_res[ok]
        rng = np.random.default_rng(1000 + s)
        idx = [block_bootstrap_idx(rng, len(Yr), cfg["bootstrap"]["block_days"] * 24) for _ in range(draws)]
        b_res = np.array([nnls_fit(Tr[i], Yr[i]) for i in idx])
        b_eiv = np.array([eiv_fit(Tr[i], Yr[i], nv) for i in idx])
        rows += rows_for(s, "residual", r.beta, *np.percentile(b_res, [2.5, 97.5], 0))
        rows += rows_for(s, "eiv", eiv_fit(Tr, Yr, nv), *np.percentile(b_eiv, [2.5, 97.5], 0))
        print(f"  seed {s}", flush=True)
    return pd.DataFrame(rows)


def refit_part(seeds, draws, cfg):
    rows = []
    for s in seeds:
        d = simulate(s, days=365, conf=1.0, noise=NOISE)
        full = fit_dml(d["T"], d["W"], d["y"], ts=d["ts"], cv="blocked", names=SOURCES, cfg=cfg, keep_models=False)
        rng = np.random.default_rng(2000 + s)
        L = cfg["bootstrap"]["block_days"] * 24
        nb = len(d["y"]) // L
        bs = []
        for _ in range(draws):
            blocks = rng.integers(0, nb, nb)
            i = np.concatenate([np.arange(b * L, (b + 1) * L) for b in blocks])
            ts = d["ts"][: len(i)]                               # fresh contiguous clock for the resampled series
            bs.append(fit_dml(d["T"][i], d["W"][i], d["y"][i], ts=ts, cv="blocked", names=SOURCES, cfg=cfg,
                              keep_models=False).beta)
        rows += rows_for(s, "refit", full.beta, *np.percentile(np.array(bs), [2.5, 97.5], 0))
        print(f"  seed {s}", flush=True)
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", choices=["eiv", "refit"], required=True)
    ap.add_argument("--seeds", type=int, nargs="+", default=list(range(20)))
    ap.add_argument("--draws", type=int, default=300)
    a = ap.parse_args()
    cfg = load_config()
    OUT.mkdir(parents=True, exist_ok=True)
    if a.part == "eiv":
        df = eiv_part(a.seeds, a.draws, cfg)
        df.to_csv(OUT / "coverage_eiv.csv", index=False)
    else:
        df = refit_part(a.seeds, a.draws, cfg)
        df.to_csv(OUT / f"coverage_refit_{'_'.join(map(str, a.seeds))}.csv", index=False)
    print(df.groupby(["interval", "source"])[["covered", "width"]].mean().round(3))


if __name__ == "__main__":
    main()
