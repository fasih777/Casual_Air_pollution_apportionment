#!/usr/bin/env python3
"""
run_real_validation.py -- real-data validation protocol for Causal Air Apportionment (CAA).

Compares five estimators against PMF factor contributions at one receptor site and
writes a LaTeX tabular for the real-data validation table.

    Naive OLS | GBM + TreeSHAP | Earlier ratio proxies (random K-fold DML)
    DML random K-fold | DML blocked 30-day + 48 h embargo + NNLS (proposed)

USAGE
  Real data:
    python run_real_validation.py --hourly-csv site_hourly.csv --pmf-csv pmf_daily.csv \
        --factor-map '{"traffic":["Gasoline","Diesel"],"industry":["Sulfate_Industrial"],
                       "dust":["Soil"],"biomass":["Biomass_Burning"]}'
  Pipeline smoke test on SIMULATED data (numbers are NOT results; never paste them in the paper):
    python run_real_validation.py --demo
  Weather helper (ERA5 via Open-Meteo archive, no key needed):
    python run_real_validation.py --download-weather 36.78 -119.77 2023-01-01 2024-12-31 weather.csv
"""
import argparse, json, math, os, sys, warnings
import numpy as np
import pandas as pd
from scipy.optimize import nnls
from scipy.stats import pearsonr, spearmanr
from sklearn.model_selection import KFold
import lightgbm as lgb

warnings.filterwarnings("ignore")
SRC = ["traffic", "industry", "dust", "biomass"]
EPS = 1e-6
N_JOBS = 4
SEED = 42


# ----------------------------------------------------------------------------
# Ingestion helpers
# ----------------------------------------------------------------------------
def download_weather(lat, lon, start, end, out):
    import requests
    base = "https://archive-api.open-meteo.com/v1/archive"
    vars_ = ["temperature_2m", "relative_humidity_2m", "precipitation", "shortwave_radiation",
             "wind_speed_10m", "wind_direction_10m", "boundary_layer_height"]
    for attempt in (vars_, vars_[:-1]):
        r = requests.get(base, params=dict(latitude=lat, longitude=lon, start_date=start, end_date=end,
                         hourly=",".join(attempt), timezone="GMT", wind_speed_unit="ms"), timeout=120)
        if r.ok:
            break
    r.raise_for_status()
    h = r.json()["hourly"]
    df = pd.DataFrame(h).rename(columns={"time": "datetime", "temperature_2m": "temp",
        "relative_humidity_2m": "rh", "precipitation": "precip", "shortwave_radiation": "ssrd",
        "wind_speed_10m": "ws", "wind_direction_10m": "wd", "boundary_layer_height": "pblh"})
    if "pblh" not in df:
        print("WARNING: PBLH not returned by the archive API; add a `pblh` column from ERA5 (CDS) "
              "before running the validation. Times are GMT: shift to the site's local time.")
    df.to_csv(out, index=False); print("wrote", out)


def firms_daily_frp(firms_csv, lat, lon, radius_km, index):
    f = pd.read_csv(firms_csv, parse_dates=["acq_date"])
    d = 6371.0 * 2 * np.arcsin(np.sqrt(np.sin(np.radians(f.latitude - lat) / 2) ** 2 +
        np.cos(np.radians(lat)) * np.cos(np.radians(f.latitude)) * np.sin(np.radians(f.longitude - lon) / 2) ** 2))
    daily = f[d <= radius_km].groupby(f.acq_date.dt.normalize()).frp.sum()
    return pd.Series(index.normalize().map(daily).values, index=index).fillna(0.0)


def load_hourly(path):
    h = pd.read_csv(path, parse_dates=["datetime"]).set_index("datetime").sort_index()
    h = h[~h.index.duplicated()]
    return h


def load_pmf(path, factor_map):
    p = pd.read_csv(path, parse_dates=["date"])
    p["date"] = p["date"].dt.normalize()
    M = pd.DataFrame(index=p["date"])
    for s in SRC:
        cols = factor_map.get(s, [s])
        miss = [c for c in cols if c not in p.columns]
        if miss:
            sys.exit(f"PMF column(s) {miss} for source '{s}' not found in {path}")
        M[s] = p[cols].sum(axis=1, min_count=1).values
    M = M.groupby(level=0).mean().dropna()
    return M.sort_index()


def build_arrays(h, traffic_tracer):
    need = ["pm25", "pm10", "no2", "so2", "co", "temp", "rh", "pblh", "ssrd", "precip", "frp"]
    miss = [c for c in need if c not in h.columns]
    if miss:
        sys.exit(f"hourly CSV is missing columns: {miss}")
    h = h.copy()
    dt_h = np.median(np.diff(h.index.values).astype("timedelta64[m]").astype(float)) / 60.0
    steps = max(1, int(round(24.0 / dt_h)))
    if "u" not in h or "v" not in h:
        if "ws" not in h or "wd" not in h:
            sys.exit("need wind: columns (ws, wd) or (u, v)")
        th = np.radians(h["wd"])
        h["u"], h["v"] = -h["ws"] * np.sin(th), -h["ws"] * np.cos(th)
    pred = [c for c in need if c != "pm25"] + ["u", "v"] + [c for c in ("coarse", "k") if c in h]
    h[pred] = h[pred].interpolate(limit=3, limit_area="inside")
    h["frp"] = h["frp"].clip(lower=0)
    h["prcp24"] = h["precip"].fillna(0).rolling("24h", min_periods=1).sum()
    hour = h.index.hour.values + h.index.minute.values / 60.0
    h["weekend"] = (h.index.dayofweek >= 5).astype(float)
    wcols = ["temp", "rh", "pblh", "u", "v", "ssrd"]
    W = np.c_[h[wcols].values, np.log1p(h["prcp24"].values)]
    daily_cols = list(range(W.shape[1]))
    if steps > 1:
        W = np.c_[W, np.sin(2 * np.pi * hour / 24), np.cos(2 * np.pi * hour / 24)]
    W = np.c_[W, h["weekend"].values]
    daily_cols.append(W.shape[1] - 1)
    Wv1 = h[["temp", "rh", "u", "v", "pblh"]].values
    co = h["co"]
    t_traffic = h["no2"] if traffic_tracer == "no2" else h["no2"] / (co + EPS)
    if "coarse" in h:
        t_dust, dust_src = h["coarse"], "independent coarse channel"
    else:
        t_dust, dust_src = (h["pm10"] - h["pm25"]).clip(lower=0), "PM10 - PM2.5 (differenced)"
    t_bio = co * np.log1p(h["frp"])
    T2 = np.c_[t_traffic, h["so2"], t_dust, t_bio]
    bio_v1 = (h["k"] / (h["pm25"] + EPS)) if "k" in h else (t_bio / (h["pm25"] + EPS))
    T1 = np.c_[h["no2"] / (co + EPS), h["so2"] / (h["pm25"] + EPS),
               ((h["pm10"] - h["pm25"]).clip(lower=0) / (h["pm10"] + EPS)).clip(0, 1), bio_v1]
    print(f"[info] resolution: {steps} obs/day | dust tracer: {dust_src} | traffic tracer: {traffic_tracer}"
          f" | v1 biomass: {'K/PM2.5' if 'k' in h else 'tracer/PM2.5 fallback'}")
    keep = np.isfinite(np.c_[h["pm25"].values, T2, T1, W, Wv1]).all(axis=1)
    print(f"[info] usable rows: {keep.sum()} of {len(h)} ({100 * keep.mean():.1f}%)")
    D = dict(ts=h.index[keep], y=h["pm25"].values[keep], T2=T2[keep], T1=T1[keep], W=W[keep],
             Wv1=Wv1[keep], steps=steps, daily_cols=daily_cols)
    return D


def subset(D, m):
    out = {k: (v[m] if isinstance(v, (np.ndarray, pd.DatetimeIndex)) else v) for k, v in D.items()}
    return out


# ----------------------------------------------------------------------------
# Cross-fitting
# ----------------------------------------------------------------------------
def nuis():
    return lgb.LGBMRegressor(n_estimators=100, max_depth=5, learning_rate=0.1, verbose=-1,
                             n_jobs=N_JOBS, random_state=SEED)


def blocked_splits(ts, k=5, block_days=30, embargo_h=48):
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
        if len(tr) < 50:
            continue
        yield tr, te


def random_splits(n, k=5):
    for tr, te in KFold(k, shuffle=True, random_state=SEED).split(np.arange(n)):
        yield tr, te


def nnls_fit(X, y):
    b, _ = nnls(X - X.mean(0), y - y.mean())
    return b


def norm_share(c):
    s = c.sum()
    return c / s if s > 0 else np.full_like(c, np.nan)


# ----------------------------------------------------------------------------
# Estimators
# ----------------------------------------------------------------------------
class NaiveOLS:
    name = "Naive OLS"
    def fit(self, D):
        self.T, self.y = D["T2"], D["y"]
        self.beta = nnls_fit(self.T, self.y)
        self.mu = self.T.mean(0)
        self.eff = self.beta * (self.T - self.mu)
        return self
    def apply(self, Dn):
        return self.beta * (Dn["T2"] - self.mu)
    def share_draw(self, idx, mask):
        b = nnls_fit(self.T[idx], self.y[idx]); m = mask[idx]
        return norm_share(b * self.T[idx][m].mean(0)) if m.any() else np.full(4, np.nan)


class ShapGBM:
    name = "GBM + SHAP"
    def fit(self, D):
        X = np.c_[D["T2"], D["W"]]; y = D["y"]
        phi = np.zeros((len(y), 4))
        for tr, te in blocked_splits(D["ts"]):
            m = nuis().fit(X[tr], y[tr])
            phi[te] = m.predict(X[te], pred_contrib=True)[:, :4]
        self.model = nuis().fit(X, y)
        self.eff, self.absphi = phi, np.abs(phi)
        return self
    def apply(self, Dn):
        return self.model.predict(np.c_[Dn["T2"], Dn["W"]], pred_contrib=True)[:, :4]
    def share_draw(self, idx, mask):
        m = mask[idx]
        return norm_share(self.absphi[idx][m].mean(0)) if m.any() else np.full(4, np.nan)


class DML:
    def __init__(self, name, tkey, wkey, cv):
        self.name, self.tkey, self.wkey, self.cv = name, tkey, wkey, cv
    def fit(self, D):
        T, W, y = D[self.tkey], D[self.wkey], D["y"]
        sp = blocked_splits(D["ts"]) if self.cv == "blocked" else random_splits(len(y))
        Yr, Tr = np.zeros(len(y)), np.zeros_like(T, dtype=float)
        for tr, te in sp:
            Yr[te] = y[te] - nuis().fit(W[tr], y[tr]).predict(W[te])
            for k in range(T.shape[1]):
                Tr[te, k] = T[te, k] - nuis().fit(W[tr], T[tr, k]).predict(W[te])
        self.T, self.Yr, self.Tr = T, Yr, Tr
        self.beta = nnls_fit(Tr, Yr)
        self.eff = Tr * self.beta
        self.mT = [nuis().fit(W, T[:, k]) for k in range(T.shape[1])]
        return self
    def apply(self, Dn):
        Tn, Wn = Dn[self.tkey], Dn[self.wkey]
        return self.beta * (Tn - np.column_stack([m.predict(Wn) for m in self.mT]))
    def share_draw(self, idx, mask):
        b = nnls_fit(self.Tr[idx], self.Yr[idx]); m = mask[idx]
        return norm_share(b * self.T[idx][m].mean(0)) if m.any() else np.full(4, np.nan)


def make_methods():
    return [NaiveOLS(), ShapGBM(),
            DML("Earlier ratio proxies", "T1", "Wv1", "random"),
            DML("DML, random K-fold", "T2", "W", "random"),
            DML("DML, blocked + embargo (ours)", "T2", "W", "blocked")]


# ----------------------------------------------------------------------------
# PMF-side quantities and metrics
# ----------------------------------------------------------------------------
def m_model():
    return lgb.LGBMRegressor(n_estimators=100, max_depth=3, learning_rate=0.05, min_child_samples=5,
                             verbose=-1, n_jobs=N_JOBS, random_state=SEED)


def pmf_residuals_oof(M, Wd):
    dates = M.index.intersection(Wd.index)
    X, out = Wd.loc[dates].values, pd.DataFrame(index=dates, columns=SRC, dtype=float)
    for k, s in enumerate(SRC):
        yk = M.loc[dates, s].values
        r = np.full(len(dates), np.nan)
        for tr, te in blocked_splits(dates):
            r[te] = yk[te] - m_model().fit(X[tr], yk[tr]).predict(X[te])
        out[s] = r
    return out.dropna()


def pmf_residuals_holdout(M, Wd, cut):
    d_tr = M.index[M.index < cut - pd.Timedelta(hours=48)].intersection(Wd.index)
    d_te = M.index[M.index >= cut].intersection(Wd.index)
    out = pd.DataFrame(index=d_te, columns=SRC, dtype=float)
    for s in SRC:
        mdl = m_model().fit(Wd.loc[d_tr].values, M.loc[d_tr, s].values)
        out[s] = M.loc[d_te, s].values - mdl.predict(Wd.loc[d_te].values)
    return out


def to_daily(arr, ts, min_cov):
    df = pd.DataFrame(arr, index=ts)
    g = df.groupby(df.index.normalize())
    out, cnt = g.mean(), g.size()
    out = out[cnt >= min_cov]
    out.columns = SRC[: out.shape[1]] if out.shape[1] == 4 else out.columns
    return out


def corr(a, b):
    ok = np.isfinite(a) & np.isfinite(b)
    a, b = a[ok], b[ok]
    if len(a) < 8 or a.std() < 1e-12 or b.std() < 1e-12:
        return np.nan, np.nan
    return pearsonr(a, b)[0], spearmanr(a, b)[0]


def source_corrs(eff_daily, Mres):
    days = eff_daily.index.intersection(Mres.index)
    pr, sr = {}, {}
    for s in SRC:
        pr[s], sr[s] = corr(eff_daily.loc[days, s].values, Mres.loc[days, s].values)
    return pr, sr, len(days)


def mean_nan0(d):
    v = np.array([d[s] for s in SRC], float)
    return float(np.where(np.isnan(v), 0.0, v).mean()), int(np.isnan(v).sum())


def block_bootstrap_idx(rng, n, L):
    L = min(L, max(1, n // 2))
    nb = int(math.ceil(n / L))
    starts = rng.integers(0, n - L + 1, nb)
    return np.concatenate([np.arange(s, s + L) for s in starts])[:n]


# ----------------------------------------------------------------------------
# Main evaluation
# ----------------------------------------------------------------------------
def evaluate(D, M, args):
    rng = np.random.default_rng(args.seed)
    ts, steps = D["ts"], D["steps"]
    min_cov = max(1, int(0.75 * steps))
    Wd = to_daily(D["W"][:, D["daily_cols"]], ts, min_cov)
    Wd.columns = [f"w{i}" for i in range(Wd.shape[1])]
    Mres = pmf_residuals_oof(M, Wd)
    days = ts.normalize()
    mask = np.asarray(days.isin(Mres.index))
    pmf_days = Mres.index
    Msub = M.loc[pmf_days]
    pmf_share = Msub[SRC].sum().values / Msub[SRC].values.sum()
    print(f"[info] PMF days used: {len(pmf_days)} | PMF shares (mapped sources): " +
          ", ".join(f"{s}={100 * p:.1f}%" for s, p in zip(SRC, pmf_share)))
    if len(pmf_days) < 30:
        print("WARNING: fewer than 30 PMF days; correlations and coverage will be very noisy.")

    cut = ts.min() + (ts.max() - ts.min()) * (1.0 - args.holdout)
    tr_mask = np.asarray(ts < cut - pd.Timedelta(hours=48)); te_mask = np.asarray(ts >= cut)
    Mres_te = pmf_residuals_holdout(M, Wd, cut)
    print(f"[info] hold-out starts {cut:%Y-%m-%d}: {len(Mres_te)} PMF days in the hold-out block")

    L = args.boot_days * steps
    rows, per_source = [], []
    for meth in make_methods():
        print(f"[run] {meth.name} ...", flush=True)
        meth.fit(D)
        eff_d = to_daily(meth.eff, ts, min_cov)
        pr, sr, nd = source_corrs(eff_d, Mres)
        r_mean, nan_r = mean_nan0(pr); rho_mean, _ = mean_nan0(sr)
        est = meth.share_draw(np.arange(len(ts)), mask)
        share_err = 100.0 * np.nanmean(np.abs(est - pmf_share))
        draws = np.array([meth.share_draw(block_bootstrap_idx(rng, len(ts), L), mask)
                          for _ in range(args.n_boot)])
        lo, hi = np.nanpercentile(draws, 2.5, axis=0), np.nanpercentile(draws, 97.5, axis=0)
        cover = float(np.mean((pmf_share >= lo) & (pmf_share <= hi)))
        m2 = {"Naive OLS": NaiveOLS, "GBM + SHAP": ShapGBM}.get(meth.name)
        m2 = m2() if m2 else DML(meth.name, meth.tkey, meth.wkey, meth.cv)
        m2.fit(subset(D, tr_mask))
        eff_te = to_daily(m2.apply(subset(D, te_mask)), ts[te_mask], min_cov)
        pr_h, sr_h, nd_h = source_corrs(eff_te, Mres_te)
        rh_mean, _ = mean_nan0(pr_h)
        if nd_h < 10:
            rh_mean = np.nan
        for s in SRC:
            per_source.append(dict(method=meth.name, source=s, pearson=pr[s], spearman=sr[s],
                                   heldout_pearson=pr_h[s], est_share=est[SRC.index(s)],
                                   pmf_share=pmf_share[SRC.index(s)],
                                   ci_lo=lo[SRC.index(s)], ci_hi=hi[SRC.index(s)],
                                   beta=(meth.beta[SRC.index(s)] if hasattr(meth, "beta") else np.nan)))
        rows.append(dict(method=meth.name, r=r_mean, rho=rho_mean, share_err_pp=share_err, ci_cover=cover,
                         heldout_r=rh_mean, n_days=nd, n_days_heldout=nd_h, undefined_sources=nan_r))
        if nan_r:
            print(f"   note: {nan_r} source(s) had an undefined correlation; counted as r=0 in the mean.")
    return pd.DataFrame(rows), pd.DataFrame(per_source)


def fmt(x, nd=2, pct=False):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/a"
    return f"{100 * x:.0f}\\%" if pct else f"{x:.{nd}f}"


def latex_table(res):
    lines = ["\\begin{tabular}{@{}lcccc@{}}", "\\toprule",
             "Method & $r$ vs.\\ PMF & Share err.\\ (pp) & CI cover. & Held-out $r$\\\\", "\\midrule"]
    for _, r in res.iterrows():
        lines.append(f"{r.method} & {fmt(r.r)} & {fmt(r.share_err_pp, 1)} & {fmt(r.ci_cover, pct=True)} "
                     f"& {fmt(r.heldout_r)}\\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    return "\n".join(lines)


# ----------------------------------------------------------------------------
# Demo data (SIMULATED -- for testing the pipeline only)
# ----------------------------------------------------------------------------
def make_demo(outdir, days=730, seed=0):
    rng = np.random.default_rng(seed); N = days * 24; t = np.arange(N)
    idx = pd.date_range("2023-01-01", periods=N, freq="h"); hod = t % 24; doy = (t // 24) % 365
    def ar(phi, sd):
        e = rng.normal(0, sd, N); x = np.zeros(N)
        for i in range(1, N): x[i] = phi * x[i - 1] + e[i]
        return x
    seas = np.sin(2 * np.pi * (doy - 30) / 365)
    temp = 26 - 6 * seas + 5 * np.sin(2 * np.pi * (hod - 15) / 24) + ar(.97, .6)
    rh = np.clip(55 + 12 * seas - 1.2 * (temp - 26) + ar(.98, 1.5), 10, 100)
    u, v = ar(.97, .6) + .5, ar(.97, .6); ws = np.hypot(u, v)
    dshape = np.maximum(0, np.sin(2 * np.pi * (hod - 7) / 24))
    pblh = np.clip((250 + 900 * dshape) * (1 - .25 * seas) * np.exp(ar(.96, .08)), 80, None)
    ssrd = np.maximum(0, np.sin(2 * np.pi * (hod - 6) / 24)) * 850 * np.clip(.8 + ar(.97, .05), .2, 1)
    vent = (500 / pblh) / (1 + .15 * ws)
    rush = np.exp(-((hod - 9) / 2.) ** 2) + np.exp(-((hod - 19) / 2.5) ** 2)
    C = dict(traffic=(14 + 25 * rush) * np.exp(ar(.9, .12)) * vent,
             industry=18 * np.exp(ar(.995, .05)) * vent,
             dust=(8 + 10 * dshape * ws / ws.mean()) * np.exp(ar(.9, .15)) * vent,
             biomass=(6 + 14 * np.maximum(0, seas)) * (1 + .8 * (hod >= 19)) * np.exp(ar(.99, .15)) * vent)
    beta = dict(traffic=.8, industry=1.5, dust=.3, biomass=1.0)
    y = 6 + sum(beta[s] * C[s] for s in SRC) + .25 * np.maximum(rh - 60, 0) + ar(.8, 1.2)
    y = np.maximum(y, 1.0)
    noisy = lambda x: np.maximum(0, x * (1 + rng.normal(0, .05, N)))
    co = .25 + .012 * C["traffic"] + .02 * C["biomass"] + np.abs(rng.normal(0, .03, N))
    h = pd.DataFrame(dict(datetime=idx, pm25=y, pm10=y + noisy(C["dust"]) + 3, no2=noisy(C["traffic"]),
        so2=noisy(C["industry"]), co=co, coarse=noisy(C["dust"]), frp=np.maximum(0, 4 * C["biomass"] * np.exp(rng.normal(0, .3, N))),
        temp=temp, rh=rh, ws=ws, wd=(np.degrees(np.arctan2(-u, -v)) % 360), pblh=pblh, ssrd=ssrd,
        precip=np.maximum(0, rng.normal(-.3, .5, N))))
    h.loc[rng.random(N) < .03, ["no2", "so2"]] = np.nan
    dd = pd.DataFrame({s: beta[s] * C[s] for s in SRC}, index=idx).resample("D").mean()
    pmf = (dd * (1 + rng.normal(0, .12, dd.shape))).iloc[::3].reset_index().rename(columns={"index": "date"})
    pmf["secondary_nitrate"] = rng.uniform(2, 8, len(pmf))
    os.makedirs(outdir, exist_ok=True)
    h.to_csv(f"{outdir}/demo_hourly.csv", index=False); pmf.to_csv(f"{outdir}/demo_pmf.csv", index=False)
    return f"{outdir}/demo_hourly.csv", f"{outdir}/demo_pmf.csv"


def main():
    global N_JOBS
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hourly-csv"); ap.add_argument("--pmf-csv")
    ap.add_argument("--factor-map", default="{}", help="JSON: source -> list of PMF factor column names")
    ap.add_argument("--traffic-tracer", choices=["no2", "ratio"], default="no2")
    ap.add_argument("--n-boot", type=int, default=500); ap.add_argument("--boot-days", type=int, default=7)
    ap.add_argument("--holdout", type=float, default=0.2)
    ap.add_argument("--seed", type=int, default=SEED); ap.add_argument("--n-jobs", type=int, default=N_JOBS)
    ap.add_argument("--out-dir", default="validation_out")
    ap.add_argument("--demo", action="store_true", help="run on simulated data (pipeline test only)")
    ap.add_argument("--download-weather", nargs=5, metavar=("LAT", "LON", "START", "END", "OUT"))
    args = ap.parse_args(); N_JOBS = args.n_jobs
    if args.download_weather:
        la, lo, s, e, out = args.download_weather
        return download_weather(float(la), float(lo), s, e, out)
    os.makedirs(args.out_dir, exist_ok=True)
    if args.demo:
        args.hourly_csv, args.pmf_csv = make_demo(args.out_dir)
        print("*** DEMO MODE: simulated data. These numbers are NOT results. ***")
    if not (args.hourly_csv and args.pmf_csv):
        ap.error("provide --hourly-csv and --pmf-csv (or --demo)")
    h = load_hourly(args.hourly_csv)
    M = load_pmf(args.pmf_csv, json.loads(args.factor_map))
    D = build_arrays(h, args.traffic_tracer)
    if (D["ts"].max() - D["ts"].min()).days < 150:
        sys.exit("need at least ~150 days of data for 5 blocked folds of 30 days")
    res, per = evaluate(D, M, args)
    pd.set_option("display.width", 160); pd.set_option("display.float_format", lambda x: f"{x:.3f}")
    print("\n=== Summary (means over the four sources) ===")
    print(res.to_string(index=False))
    print("\n=== Per-source ===")
    print(per.drop(columns=["ci_lo", "ci_hi"]).to_string(index=False))
    tex = latex_table(res)
    banner = "% *** DEMO / SIMULATED DATA -- DO NOT PASTE INTO THE PAPER ***\n" if args.demo else ""
    open(f"{args.out_dir}/table_real_validation.tex", "w").write(banner + tex + "\n")
    res.to_csv(f"{args.out_dir}/summary_metrics.csv", index=False)
    per.to_csv(f"{args.out_dir}/per_source_metrics.csv", index=False)
    print("\n=== LaTeX (also saved to table_real_validation.tex) ===\n" + banner + tex)


if __name__ == "__main__":
    main()
