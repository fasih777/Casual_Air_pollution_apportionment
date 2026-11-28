"""
double_ml_engine.py -- the one Double Machine Learning estimator used everywhere.

Partially linear model:  Y = sum_k beta_k T_k + g(W) + e,   T_k = m_k(W) + v_k

    Stage 1  Cross-fitted nuisance models (LightGBM) for E[Y|W] and each E[T_k|W].
             Default cross-fitting is *blocked in time* (30-day blocks, 48 h embargo
             around each test block) so serially correlated air-quality data cannot
             leak from training into test folds.
    Stage 2  Non-negative least squares of the residualised outcome on the
             residualised treatments (beta_k >= 0: a source cannot remove PM2.5).

Everything (folds, block length, embargo, nuisance hyperparameters, bootstrap)
comes from config/caa.yaml, which also generates the paper's Appendix B.

Also provided, for the validation and bootstrap code:
    blocked_splits, random_kfold_splits (BASELINE ONLY), nnls_fit,
    block_bootstrap_idx, nuisance_model, fit_dml (array API) and
    CausalSourceApportionmentEngine (DataFrame API returning BetaWeights).
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any, Iterator, Optional, Sequence

import numpy as np
import pandas as pd
from scipy.optimize import nnls

from src.models.config import load_config, treatment_names
from src.models.counterfactual import BetaWeights

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------
def nuisance_model(cfg: Optional[dict[str, Any]] = None, n_jobs: int = 4):
    """Stage-1 regressor, as specified in the config."""
    import lightgbm as lgb

    cfg = cfg or load_config()
    p = cfg["nuisance"]
    return lgb.LGBMRegressor(n_estimators=p["n_estimators"], max_depth=p["max_depth"], learning_rate=p["learning_rate"],
                             verbose=-1, n_jobs=n_jobs, random_state=cfg["seed"])


def blocked_splits(ts: pd.DatetimeIndex, k: int = 5, block_days: int = 30, embargo_h: int = 48,
                   min_train: int = 50) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Blocked temporal K-fold with an embargo.

    Time is cut into consecutive blocks of `block_days`; block b goes to fold b mod k.
    Training rows within `embargo_h` hours of any test block are dropped.
    """
    ts = pd.DatetimeIndex(ts)
    t0 = ts.min()
    day = np.floor((ts - t0).total_seconds().values / 86400.0).astype(int)
    blk = day // block_days
    fold = blk % k
    for f in range(k):
        te = np.where(fold == f)[0]
        if len(te) == 0:
            continue
        bad = np.zeros(len(ts), bool)
        for b in np.unique(blk[fold == f]):
            lo = t0 + pd.Timedelta(days=int(b) * block_days) - pd.Timedelta(hours=embargo_h)
            hi = t0 + pd.Timedelta(days=int(b + 1) * block_days) + pd.Timedelta(hours=embargo_h)
            bad |= np.asarray((ts >= lo) & (ts < hi))
        tr = np.where(~bad)[0]
        if len(tr) < min_train:
            continue
        yield tr, te


def random_kfold_splits(n: int, k: int = 5, seed: int = 42) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """BASELINE ONLY: shuffled K-fold, which ignores serial correlation and leaks across time."""
    from sklearn.model_selection import KFold

    yield from KFold(k, shuffle=True, random_state=seed).split(np.arange(n))


def nnls_fit(X: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Non-negative least squares on centred data (centring absorbs the intercept)."""
    b, _ = nnls(X - X.mean(0), y - y.mean())
    return b


def block_bootstrap_idx(rng: np.random.Generator, n: int, block_len: int) -> np.ndarray:
    """Indices of one moving-block bootstrap draw (blocks of consecutive rows)."""
    L = min(block_len, max(1, n // 2))
    nb = int(math.ceil(n / L))
    starts = rng.integers(0, n - L + 1, nb)
    return np.concatenate([np.arange(s, s + L) for s in starts])[:n]


def eiv_fit(T_res: np.ndarray, Y_res: np.ndarray, noise_var: np.ndarray) -> np.ndarray:
    """Errors-in-variables second stage: non-negative beta from the noise-corrected moments.

    Classical noise of variance noise_var_k in tracer k survives residualisation unchanged, so the
    residual second-moment matrix S = T'T/n overstates the signal by diag(noise_var). Solving
    (S - diag(noise_var)) beta = T'Y/n removes the attenuation (equation 3 in the paper) for every
    tracer at once. Non-negativity is kept by an NNLS on the Cholesky factor of the corrected matrix.
    """
    T = T_res - T_res.mean(0)
    y = Y_res - Y_res.mean()
    n = len(y)
    M = T.T @ T / n - np.diag(noise_var)
    c = T.T @ y / n
    w, V = np.linalg.eigh(M)
    if w.min() <= 1e-9 * max(1.0, w.max()):          # correction larger than the signal: not identified
        M = V @ np.diag(np.maximum(w, 1e-9 * max(1.0, w.max()))) @ V.T
    L = np.linalg.cholesky(M)
    b, _ = nnls(L.T, np.linalg.solve(L, c))
    return b


def splits_for(cv: str, ts: Optional[pd.DatetimeIndex], n: int, cfg: dict[str, Any]):
    cf = cfg["cross_fitting"]
    if cv == "blocked":
        if ts is None:
            raise ValueError("blocked cross-fitting needs timestamps")
        return blocked_splits(ts, cf["n_folds"], cf["block_days"], cf["embargo_hours"], cf["min_train_rows"])
    if cv == "random_kfold":
        return random_kfold_splits(n, cf["n_folds"], cfg["seed"])
    raise ValueError(f"unknown cross-fitting scheme {cv!r}")


# ---------------------------------------------------------------------------
# Estimator
# ---------------------------------------------------------------------------
@dataclass
class DMLResult:
    beta: np.ndarray
    treatment_names: list[str]
    Y_res: np.ndarray
    T_res: np.ndarray
    T: np.ndarray
    cv: str
    diagnostics: dict[str, Any] = field(default_factory=dict)
    nuisance_T: list[Any] = field(default_factory=list)  # full-sample E[T_k|W] models, for applying to new data

    def effects(self) -> np.ndarray:
        """Per-row partial effects beta_k * residualised T_k (deviation from the weather-expected level)."""
        return self.T_res * self.beta

    def apply(self, T_new: np.ndarray, W_new: np.ndarray) -> np.ndarray:
        """Partial effects on new data, using the full-sample treatment nuisance models."""
        expected = np.column_stack([m.predict(W_new) for m in self.nuisance_T])
        return self.beta * (T_new - expected)

    def coefficients(self) -> dict[str, float]:
        return {n: float(b) for n, b in zip(self.treatment_names, self.beta)}


def _r2(y: np.ndarray, resid: np.ndarray) -> float:
    var = float(np.var(y))
    return float("nan") if var <= 0 else 1.0 - float(np.var(resid)) / var


def fit_dml(T: np.ndarray, W: np.ndarray, y: np.ndarray, ts: Optional[Sequence] = None, cv: Optional[str] = None,
            names: Optional[list[str]] = None, cfg: Optional[dict[str, Any]] = None, n_jobs: int = 4,
            keep_models: bool = True) -> DMLResult:
    """Cross-fitted DML with an NNLS second stage. Returns coefficients, residuals and diagnostics."""
    cfg = cfg or load_config()
    cv = cv or cfg["cross_fitting"]["scheme"]
    T = np.asarray(T, float)
    W = np.asarray(W, float)
    y = np.asarray(y, float)
    if T.ndim == 1:
        T = T[:, None]
    names = names or [f"T{k}" for k in range(T.shape[1])]
    ts_idx = pd.DatetimeIndex(ts) if ts is not None else None

    Y_res = np.full(len(y), np.nan)
    T_res = np.full(T.shape, np.nan)
    for tr, te in splits_for(cv, ts_idx, len(y), cfg):
        Y_res[te] = y[te] - nuisance_model(cfg, n_jobs).fit(W[tr], y[tr]).predict(W[te])
        for k in range(T.shape[1]):
            T_res[te, k] = T[te, k] - nuisance_model(cfg, n_jobs).fit(W[tr], T[tr, k]).predict(W[te])
    ok = np.isfinite(Y_res) & np.isfinite(T_res).all(axis=1)
    if ok.sum() < 10:
        raise ValueError("too few rows received out-of-fold predictions; check timestamps and fold settings")
    if not ok.all():
        logger.warning("%d rows had no out-of-fold prediction and were left out", int((~ok).sum()))

    beta = nnls_fit(T_res[ok], Y_res[ok])
    resid_corr = np.corrcoef(T_res[ok].T) if T.shape[1] > 1 else np.ones((1, 1))
    diagnostics = {
        "cv": cv,
        "n_rows": int(ok.sum()),
        "nuisance_r2_y": _r2(y[ok], Y_res[ok]),
        "nuisance_r2_t": {n: _r2(T[ok, k], T_res[ok, k]) for k, n in enumerate(names)},
        # Overlap: share of each treatment's variance left after removing what weather explains.
        "residual_treatment_variance_share": {
            n: float(np.var(T_res[ok, k]) / np.var(T[ok, k])) if np.var(T[ok, k]) > 0 else float("nan")
            for k, n in enumerate(names)
        },
        "residual_treatment_corr": {
            f"{names[i]}~{names[j]}": float(resid_corr[i, j])
            for i in range(len(names)) for j in range(i + 1, len(names))
        },
    }
    models = [nuisance_model(cfg, n_jobs).fit(W, T[:, k]) for k in range(T.shape[1])] if keep_models else []
    return DMLResult(beta=beta, treatment_names=names, Y_res=np.where(ok, Y_res, np.nan), T_res=T_res, T=T, cv=cv,
                     diagnostics=diagnostics, nuisance_T=models)


# ---------------------------------------------------------------------------
# DataFrame API
# ---------------------------------------------------------------------------
class CausalSourceApportionmentEngine:
    """DML on a DataFrame with proxy-v2 tracer columns, confounder columns and a time index.

    Example
    -------
        from src.features.tracers import build_design
        design = build_design(hourly_df)            # adds tracer + confounder columns
        weights = CausalSourceApportionmentEngine().fit(design)
    """

    def __init__(self, treatment_cols: Optional[list[str]] = None, confounder_cols: Optional[list[str]] = None,
                 target_col: str = "pm25", cv: Optional[str] = None, config: Optional[dict[str, Any]] = None):
        self.cfg = config or load_config()
        self.treatment_cols = treatment_cols or treatment_names(self.cfg)
        self.confounder_cols = confounder_cols or list(self.cfg["confounders"])
        self.target_col = target_col
        self.cv = cv or self.cfg["cross_fitting"]["scheme"]
        self.result: Optional[DMLResult] = None

    def fit(self, df: pd.DataFrame) -> BetaWeights:
        confounders = [c for c in self.confounder_cols if c in df.columns]
        missing = [c for c in self.treatment_cols + [self.target_col] if c not in df.columns]
        if missing:
            raise ValueError(f"Missing required columns for DML: {missing}")
        if len(confounders) < len(self.confounder_cols):
            logger.info("confounders not present (skipped): %s", sorted(set(self.confounder_cols) - set(confounders)))
        clean = df[self.treatment_cols + confounders + [self.target_col]].dropna()
        ts = clean.index if isinstance(clean.index, pd.DatetimeIndex) else None
        self.result = fit_dml(clean[self.treatment_cols].values, clean[confounders].values, clean[self.target_col].values,
                              ts=ts, cv=self.cv, names=self.treatment_cols, cfg=self.cfg)
        return BetaWeights(intercept=0.0, coefficients=self.result.coefficients(), target=self.target_col)
