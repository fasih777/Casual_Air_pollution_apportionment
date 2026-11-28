"""
tracers.py -- treatments (proxy-v2 tracers) and confounders for the DML estimator.

proxy-v2 tracers (none contains PM2.5, so the outcome cannot move a treatment by construction):

    traffic_no2      NO2                       (or NO2/(CO+eps) with traffic_tracer="ratio")
    industry_so2     SO2
    dust_coarse      max(0, PM10 - PM2.5)      (or an independent coarse-mass channel)
    biomass_co_frp   CO * ln(1 + FRP)          (FRP = satellite fire radiative power, MW)

Confounders: temp, rh, pblh, u, v, ssrd, log(1 + 24 h precipitation), hour harmonics
(sub-daily data only) and a weekend flag -- the vector in config/caa.yaml.

`ratio_proxies_v1` keeps the earlier ratio treatments ONLY as a labelled baseline:
they divide by PM2.5 and are endogenous, which is the problem proxy-v2 fixes.
"""

from __future__ import annotations

from typing import Any, Optional

import numpy as np
import pandas as pd

from src.models.config import load_config

V1_NAMES = ["traffic_ratio_v1", "industry_ratio_v1", "dust_ratio_v1", "biomass_ratio_v1"]
V1_CONFOUNDERS = ["temp", "rh", "u", "v", "pblh"]  # the earlier, smaller confounder set (baseline only)


def wind_uv(ws: pd.Series, wd: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Wind speed and meteorological direction (where the wind comes from) to u, v components."""
    th = np.radians(wd)
    return -ws * np.sin(th), -ws * np.cos(th)


def observations_per_day(index: pd.DatetimeIndex) -> int:
    dt_h = np.median(np.diff(index.values).astype("timedelta64[m]").astype(float)) / 60.0
    return max(1, int(round(24.0 / dt_h)))


def prepare(h: pd.DataFrame) -> pd.DataFrame:
    """Add u/v from (ws, wd) if needed, fill short gaps, clip FRP, add 24 h precipitation."""
    h = h.copy()
    if "u" not in h or "v" not in h:
        if "ws" not in h or "wd" not in h:
            raise ValueError("need wind: columns (ws, wd) or (u, v)")
        h["u"], h["v"] = wind_uv(h["ws"], h["wd"])
    fill = [c for c in ("pm10", "no2", "so2", "co", "temp", "rh", "pblh", "ssrd", "precip", "frp", "u", "v", "coarse", "k")
            if c in h]
    h[fill] = h[fill].interpolate(limit=3, limit_area="inside")
    if "frp" in h:
        h["frp"] = h["frp"].clip(lower=0)
    if "precip" in h:
        h["prcp24"] = h["precip"].fillna(0).rolling("24h", min_periods=1).sum()
    return h


def tracers(h: pd.DataFrame, traffic_tracer: Optional[str] = None, cfg: Optional[dict[str, Any]] = None) -> pd.DataFrame:
    """The four proxy-v2 treatments, named as in config/caa.yaml."""
    cfg = cfg or load_config()
    eps = cfg["epsilon"]
    traffic_tracer = traffic_tracer or cfg["traffic_tracer"]
    out = pd.DataFrame(index=h.index)
    out["traffic_no2"] = h["no2"] if traffic_tracer == "no2" else h["no2"] / (h["co"] + eps)
    out["industry_so2"] = h["so2"]
    out["dust_coarse"] = h["coarse"] if "coarse" in h else (h["pm10"] - h["pm25"]).clip(lower=0)
    out["biomass_co_frp"] = h["k"] if "k" in h and "frp" not in h else h["co"] * np.log1p(h["frp"].clip(lower=0))
    return out


def confounders(h: pd.DataFrame, cfg: Optional[dict[str, Any]] = None) -> pd.DataFrame:
    """The confounder matrix W. Hour harmonics are dropped for daily data, where they carry no information."""
    cfg = cfg or load_config()
    out = pd.DataFrame(index=h.index)
    hour = h.index.hour.values + h.index.minute.values / 60.0
    sub_daily = observations_per_day(h.index) > 1
    for c in cfg["confounders"]:
        if c == "log_prcp24":
            out[c] = np.log1p(h["prcp24"]) if "prcp24" in h else np.nan
        elif c == "hour_sin":
            if sub_daily:
                out[c] = np.sin(2 * np.pi * hour / 24)
        elif c == "hour_cos":
            if sub_daily:
                out[c] = np.cos(2 * np.pi * hour / 24)
        elif c == "weekend":
            out[c] = (h.index.dayofweek >= 5).astype(float)
        else:
            out[c] = h[c] if c in h else np.nan
    return out


def ratio_proxies_v1(h: pd.DataFrame, cfg: Optional[dict[str, Any]] = None) -> pd.DataFrame:
    """BASELINE ONLY: the earlier ratio treatments (proxy-v1). They contain PM2.5 and are endogenous."""
    eps = (cfg or load_config())["epsilon"]
    out = pd.DataFrame(index=h.index)
    out["traffic_ratio_v1"] = h["no2"] / (h["co"] + eps)
    out["industry_ratio_v1"] = h["so2"] / (h["pm25"] + eps)
    out["dust_ratio_v1"] = ((h["pm10"] - h["pm25"]).clip(lower=0) / (h["pm10"] + eps)).clip(0, 1)
    bio = h["k"] if "k" in h else h["co"] * np.log1p(h["frp"].clip(lower=0))
    out["biomass_ratio_v1"] = bio / (h["pm25"] + eps)
    return out


def build_design(h: pd.DataFrame, traffic_tracer: Optional[str] = None, cfg: Optional[dict[str, Any]] = None) -> pd.DataFrame:
    """One frame with pm25, proxy-v2 tracers and confounders (DatetimeIndex), ready for the engine."""
    cfg = cfg or load_config()
    h = prepare(h)
    return pd.concat([h[["pm25"]], tracers(h, traffic_tracer, cfg), confounders(h, cfg)], axis=1)
