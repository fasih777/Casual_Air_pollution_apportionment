"""Regression tests for the single DML engine (src/models/double_ml_engine.py)."""
import numpy as np
import pandas as pd
import pytest

from src.models.config import load_config, treatment_names
from src.models.double_ml_engine import (CausalSourceApportionmentEngine, block_bootstrap_idx, blocked_splits,
                                         fit_dml, nnls_fit)

TRUE_BETA = np.array([0.8, 1.5, 0.3, 1.0])


def synthetic(seed=7, days=365):
    """Hourly data where weather drives both the tracers and PM2.5 (confounding), with known beta."""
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
    W = np.c_[temp, pblh, ws]
    stag = 600 / pblh / (1 + 0.3 * ws)                       # stagnation: raises every tracer and PM2.5
    T = np.c_[20 * stag + 5 + ar(0.8, 3.0),
              8 * stag + 3 + ar(0.9, 1.5),
              15 / (1 + ws) + 2 + ar(0.7, 2.0),
              4 * stag + 0.2 * np.maximum(0, 25 - temp) + ar(0.9, 1.0)]
    y = T @ TRUE_BETA + 30 * stag + 0.5 * np.maximum(0, temp - 28) + ar(0.6, 2.0)
    return ts, T, W, y


def test_blocked_dml_recovers_beta_within_15_percent():
    ts, T, W, y = synthetic()
    res = fit_dml(T, W, y, ts=ts, cv="blocked", names=treatment_names())
    rel = np.abs(res.beta - TRUE_BETA) / TRUE_BETA
    assert (rel < 0.15).all(), dict(zip(treatment_names(), np.round(res.beta, 3)))


def test_naive_ols_is_biased_on_the_same_data():
    _, T, _, y = synthetic()
    naive = nnls_fit(T, y)
    assert np.max(np.abs(naive - TRUE_BETA) / TRUE_BETA) > 0.15


def test_diagnostics_are_reported():
    ts, T, W, y = synthetic(days=200)
    d = fit_dml(T, W, y, ts=ts, names=treatment_names()).diagnostics
    assert d["cv"] == "blocked" and 0 < d["nuisance_r2_y"] < 1
    assert set(d["nuisance_r2_t"]) == set(treatment_names())
    assert all(0 < v <= 1.0 for v in d["residual_treatment_variance_share"].values())
    assert len(d["residual_treatment_corr"]) == 6


def test_blocked_splits_never_leak_within_embargo():
    ts = pd.date_range("2024-01-01", periods=200 * 24, freq="h")
    cf = load_config()["cross_fitting"]
    for tr, te in blocked_splits(ts, cf["n_folds"], cf["block_days"], cf["embargo_hours"]):
        gap = np.min(np.abs(ts[tr].values[:, None] - ts[te].values[None, ::24])) / np.timedelta64(1, "h")
        assert gap >= cf["embargo_hours"] - 24  # test rows sampled daily; exact edge check below
        lo, hi = ts[te].min(), ts[te].max()
        near = (ts[tr] > lo - pd.Timedelta(hours=cf["embargo_hours"])) & (ts[tr] < hi + pd.Timedelta(hours=cf["embargo_hours"]))
        # Training rows may sit between two test blocks of the same fold, but never within the embargo of a test row.
        for t in ts[tr][near]:
            assert np.min(np.abs((ts[te] - t) / pd.Timedelta(hours=1))) >= cf["embargo_hours"]


def test_block_bootstrap_shape_and_contiguity():
    rng = np.random.default_rng(0)
    idx = block_bootstrap_idx(rng, 1000, 168)
    assert idx.shape == (1000,) and idx.min() >= 0 and idx.max() < 1000
    assert np.mean(np.diff(idx) == 1) > 0.95


def test_dataframe_engine_returns_named_weights():
    ts, T, W, y = synthetic(days=200)
    df = pd.DataFrame(T, columns=treatment_names(), index=ts)
    for i, c in enumerate(["temp", "pblh", "u"]):
        df[c] = W[:, i]
    df["pm25"] = y
    weights = CausalSourceApportionmentEngine(confounder_cols=["temp", "pblh", "u"]).fit(df)
    assert list(weights.coefficients) == treatment_names()


def test_random_kfold_is_labelled_baseline_only():
    import inspect
    from src.models import double_ml_engine

    src = inspect.getsource(double_ml_engine)
    assert src.count("KFold(") == 1 and "BASELINE ONLY" in inspect.getsource(double_ml_engine.random_kfold_splits)


def test_unknown_cv_rejected():
    ts, T, W, y = synthetic(days=60)
    with pytest.raises(ValueError):
        fit_dml(T, W, y, ts=ts, cv="shuffle")
