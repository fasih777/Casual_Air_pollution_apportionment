"""Synthetic stress test of the CAA estimator (every number in the paper's Section 5 comes from here).

    python experiments/synthetic_study.py            # full run (about 15 minutes on a laptop)
    python experiments/synthetic_study.py --quick    # small run for CI

Writes results/synthetic/*.csv and *.json, each with the git hash and config beside it.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.models.config import load_config  # noqa: E402
from src.models.double_ml_engine import block_bootstrap_idx, fit_dml, nnls_fit  # noqa: E402

OUT = ROOT / "results" / "synthetic"
SOURCES = ["traffic", "industry", "dust", "biomass"]
BETA = np.array([0.8, 1.5, 0.3, 1.0])


# ---------------------------------------------------------------------------
# Simulator
# ---------------------------------------------------------------------------
def simulate(seed: int, days: int = 365, conf: float = 1.0, noise: float = 0.0) -> dict:
    """Hourly synthetic data with known beta.

    conf  scales how strongly weather (stagnation, wind, temperature) drives both the
          tracers and the PM2.5 background g(W): 0 = no confounding.
    noise classical measurement error on each measured tracer, as a fraction of that
          tracer's standard deviation.
    """
    rng = np.random.default_rng(seed)
    n = days * 24
    ts = pd.date_range("2024-01-01", periods=n, freq="h")
    hod, doy = ts.hour.values, ts.dayofyear.values

    def ar(phi, sd):
        e = rng.normal(0, sd, n)
        x = np.zeros(n)
        for i in range(1, n):
            x[i] = phi * x[i - 1] + e[i]
        return x

    temp = 25 + 8 * np.sin(2 * np.pi * doy / 365) + 4 * np.sin(2 * np.pi * (hod - 15) / 24) + ar(0.95, 0.5)
    pblh = np.clip(300 + 900 * np.maximum(0, np.sin(2 * np.pi * (hod - 7) / 24)) + ar(0.95, 30), 80, None)
    ws = np.abs(2 + ar(0.95, 0.4))
    W = np.c_[temp, pblh, ws, np.sin(2 * np.pi * hod / 24), np.cos(2 * np.pi * hod / 24)]
    stag = 600 / pblh / (1 + 0.3 * ws)  # stagnation index: weak mixing raises every concentration

    T_true = np.c_[
        5 + conf * 20 * stag + ar(0.8, 3.0),
        3 + conf * 8 * stag + ar(0.9, 1.5),
        2 + conf * 15 / (1 + ws) + ar(0.7, 2.0),
        2 + conf * (4 * stag + 0.2 * np.maximum(0, 25 - temp)) + ar(0.9, 1.0),
    ]
    T_true = np.maximum(T_true, 0.05)
    background = conf * (30 * stag + 0.5 * np.maximum(0, temp - 28))
    y = 6 + T_true @ BETA + background + ar(0.6, 2.0)
    T = T_true + noise * T_true.std(0) * rng.normal(size=T_true.shape)

    # Extra channels for the earlier ratio proxies (proxy-v1), which divide by PM2.5.
    pm10 = y + T_true[:, 2] + np.abs(rng.normal(0, 1.0, n))
    co = 0.3 + 0.01 * T_true[:, 0] + 0.05 * T_true[:, 3] + np.abs(rng.normal(0, 0.02, n))
    eps = 1e-6
    T_v1 = np.c_[T[:, 0] / (co + eps), T[:, 1] / (y + eps), np.clip((pm10 - y) / (pm10 + eps), 0, 1), T[:, 3] / (y + eps)]
    true_share = BETA * T_true.mean(0) / (BETA * T_true.mean(0)).sum()
    return dict(ts=ts, y=y, T=T, T_true=T_true, W=W, T_v1=T_v1, true_share=true_share)


def share(beta: np.ndarray, T: np.ndarray) -> np.ndarray:
    c = beta * T.mean(0)
    return c / c.sum() if c.sum() > 0 else np.full(len(beta), np.nan)


def linear_adjusted(T: np.ndarray, W: np.ndarray, y: np.ndarray) -> np.ndarray:
    """OLS of PM2.5 on tracers plus linear weather terms (a common, simple adjustment)."""
    X = np.c_[np.ones(len(y)), T, W]
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    return coef[1:1 + T.shape[1]]


def boot_ci(res, block: int, draws: int, rng) -> tuple[np.ndarray, np.ndarray]:
    """95% moving-block bootstrap interval for beta from the cross-fitted residuals."""
    ok = np.isfinite(res.Y_res) & np.isfinite(res.T_res).all(1)
    Yr, Tr = res.Y_res[ok], res.T_res[ok]
    b = np.array([nnls_fit(Tr[i], Yr[i]) for i in (block_bootstrap_idx(rng, len(Yr), block) for _ in range(draws))])
    return np.percentile(b, 2.5, 0), np.percentile(b, 97.5, 0)


# ---------------------------------------------------------------------------
# Experiments
# ---------------------------------------------------------------------------
def main_study(seeds: list[int], days: int, draws: int, cfg: dict) -> pd.DataFrame:
    rows = []
    for s in seeds:
        d = simulate(s, days=days, conf=1.0, noise=0.1)
        est = {
            "Naive OLS": nnls_fit(d["T"], d["y"]),
            "Linear weather adjustment": linear_adjusted(d["T"], d["W"], d["y"]),
        }
        fits = {}
        for name, cv in [("DML, random K-fold", "random_kfold"), ("DML, blocked + embargo", "blocked")]:
            fits[name] = fit_dml(d["T"], d["W"], d["y"], ts=d["ts"], cv=cv, names=SOURCES, cfg=cfg, keep_models=False)
            est[name] = fits[name].beta
        v1 = fit_dml(d["T_v1"], d["W"], d["y"], ts=d["ts"], cv="blocked", names=SOURCES, cfg=cfg, keep_models=False)
        rng = np.random.default_rng(1000 + s)
        cis = {name: boot_ci(f, cfg["bootstrap"]["block_days"] * 24, draws, rng) for name, f in fits.items()}
        for name, b in est.items():
            for k, src in enumerate(SOURCES):
                lo, hi = cis.get(name, (np.full(4, np.nan), np.full(4, np.nan)))
                rows.append(dict(seed=s, method=name, source=src, beta=b[k], ratio=b[k] / BETA[k],
                                 covered=float(lo[k] <= BETA[k] <= hi[k]) if name in cis else np.nan,
                                 ci_width=(hi[k] - lo[k]) if name in cis else np.nan,
                                 share_err_pp=100 * abs(share(b, d["T"])[k] - d["true_share"][k])))
        for k, src in enumerate(SOURCES):
            rows.append(dict(seed=s, method="Ratio proxies (v1), blocked DML", source=src, beta=v1.beta[k], ratio=np.nan,
                             covered=np.nan, ci_width=np.nan, at_zero=float(v1.beta[k] == 0),
                             share_err_pp=100 * abs(share(v1.beta, d["T_v1"])[k] - d["true_share"][k])))
        diag = fits["DML, blocked + embargo"].diagnostics
        rows.append(dict(seed=s, method="_diagnostics", source="all", nuisance_r2_y=diag["nuisance_r2_y"],
                         **{f"r2_t_{k}": v for k, v in diag["nuisance_r2_t"].items()},
                         **{f"resvar_{k}": v for k, v in diag["residual_treatment_variance_share"].items()}))
        print(f"  seed {s} done", flush=True)
    return pd.DataFrame(rows)


def grid_study(seeds: list[int], days: int, confs: list[float], noises: list[float], cfg: dict) -> pd.DataFrame:
    rows = []
    for c in confs:
        for nz in noises:
            for s in seeds:
                d = simulate(100 + s, days=days, conf=c, noise=nz)
                b_naive = nnls_fit(d["T"], d["y"])
                b_dml = fit_dml(d["T"], d["W"], d["y"], ts=d["ts"], cv="blocked", names=SOURCES, cfg=cfg, keep_models=False).beta
                for name, b in (("Naive OLS", b_naive), ("DML, blocked + embargo", b_dml)):
                    rows.append(dict(conf=c, noise=nz, seed=s, method=name,
                                     mape=float(np.mean(np.abs(b / BETA - 1))) * 100))
            print(f"  grid conf={c} noise={nz} done", flush=True)
    return pd.DataFrame(rows)


def size_study(seeds: list[int], sizes: list[int], cfg: dict) -> pd.DataFrame:
    rows = []
    for days in sizes:
        for s in seeds:
            d = simulate(200 + s, days=days, conf=1.0, noise=0.1)
            b = fit_dml(d["T"], d["W"], d["y"], ts=d["ts"], cv="blocked", names=SOURCES, cfg=cfg, keep_models=False).beta
            for k, src in enumerate(SOURCES):
                rows.append(dict(days=days, seed=s, source=src, ratio=b[k] / BETA[k]))
        print(f"  size {days} days done", flush=True)
    return pd.DataFrame(rows)


def git_hash() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--part", choices=["all", "main", "grid", "sizes"], default="all")
    args = ap.parse_args()
    cfg = load_config()
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    if args.quick:
        seeds, grid_seeds, days, draws = list(range(2)), list(range(1)), 120, 50
        confs, noises, sizes = [0.0, 1.0], [0.0, 0.5], [90, 180]
    else:
        seeds, grid_seeds, days, draws = list(range(20)), list(range(5)), 365, 300
        confs, noises, sizes = [0.0, 0.5, 1.0, 2.0], [0.0, 0.1, 0.25, 0.5], [90, 180, 365, 730]
    if args.part in ("all", "main"):
        print("main study ...")
        main_study(seeds, days, draws, cfg).to_csv(OUT / "main.csv", index=False)
    if args.part in ("all", "grid"):
        print("failure map ...")
        grid_study(grid_seeds, days, confs, noises, cfg).to_csv(OUT / "grid.csv", index=False)
    if args.part in ("all", "sizes"):
        print("sample size ...")
        size_study(grid_seeds, sizes, cfg).to_csv(OUT / "sizes.csv", index=False)
    meta = dict(git=git_hash(), config=cfg, seeds=seeds, days=days, bootstrap_draws=draws, true_beta=BETA.tolist(),
                quick=args.quick, seconds=round(time.time() - t0))
    if args.part != "all":
        meta["part"] = args.part
    (OUT / f"run_meta{'' if args.part == 'all' else '_' + args.part}.json").write_text(json.dumps(meta, indent=2, default=str))
    print(f"done in {meta['seconds']} s")


if __name__ == "__main__":
    main()
