"""Independent PMF reference from EPA Chemical Speciation Network filters (CAA plan, Phase 1).

    python experiments/pmf_reference.py --site 06-019-0011 [--factors 5 6 7 8]

Reads  data/epa/<site>_spec.csv  (from backend/epa_bulk.py) and data/epa/<site>_hourly.csv
Writes results/pmf/<site>/: pmf_daily.csv (factor contributions, ug/m3), profiles.csv,
       factor_map.json (factor -> source, with the marker evidence), runs.csv (Q/Qexp per factor count)

Uncertainties follow the EPA PMF 5.0 guide (Polissar et al.): below the detection limit the value
is set to MDL/2 with uncertainty 5/6 MDL; above it, unc = sqrt((EF*x)^2 + (MDL/2)^2) with an error
fraction EF; missing values get the species median with 4x that median as uncertainty. MDLs are the
network averages reported in the CSN 2018 Annual Quality Report (Table 3.1-4).
The PMF solution is computed with EPA's ESAT package (the open-source successor to PMF 5.0).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DATA = ROOT / "data" / "epa"
OUT = ROOT / "results" / "pmf"

# name fragment in the AQS "Parameter Name" (lower case) -> (short name, MDL ug/m3, CSN 2018 Table 3.1-4)
SPECIES = {
    "sulfate pm2.5": ("SO4", 0.025), "total nitrate pm2.5": ("NO3", 0.035), "ammonium ion pm2.5": ("NH4", 0.005),
    "oc pm2.5 lc tor": ("OC", 0.138), "ec pm2.5 lc tor": ("EC", 0.016),
    "potassium pm2.5": ("K", 0.005), "iron pm2.5": ("Fe", 0.018), "silicon pm2.5": ("Si", 0.016),
    "calcium pm2.5": ("Ca", 0.018), "aluminum pm2.5": ("Al", 0.032), "titanium pm2.5": ("Ti", 0.003),
    "zinc pm2.5": ("Zn", 0.003), "copper pm2.5": ("Cu", 0.011), "manganese pm2.5": ("Mn", 0.006),
    "nickel pm2.5": ("Ni", 0.002), "vanadium pm2.5": ("V", 0.001), "lead pm2.5": ("Pb", 0.012),
    "bromine pm2.5": ("Br", 0.005), "chlorine pm2.5": ("Cl", 0.005), "sodium pm2.5": ("Na", 0.089),
}
# Marker species used to name factors (standard receptor-modelling practice; Hopke 2016, Belis 2013).
MARKERS = {
    "traffic": ["EC", "OC", "Zn", "Cu", "Fe", "Mn"],
    "industry": ["SO4", "Ni", "V", "Pb", "Zn"],
    "dust": ["Si", "Al", "Ca", "Ti", "Fe"],
    "biomass": ["K", "OC", "Br"],
}
EF = 0.10


def wide_species(site: str) -> pd.DataFrame:
    s = pd.read_csv(DATA / f"{site}_spec.csv", dtype=str)
    s = s[s["Sample Duration"].str.contains("24", na=False)]
    s["value"] = pd.to_numeric(s["Arithmetic Mean"], errors="coerce")
    name = s["Parameter Name"].str.lower()
    s["sp"] = None
    for frag, (short, _) in SPECIES.items():
        s.loc[name.str.startswith(frag) & s["sp"].isna(), "sp"] = short
    s = s.dropna(subset=["sp", "value"])
    w = s.groupby(["Date Local", "sp"]).value.mean().unstack("sp")
    w.index = pd.to_datetime(w.index)
    return w.sort_index()


def uncertainty(w: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    mdl = pd.Series({short: m for short, m in SPECIES.values()})[w.columns]
    x, u = w.copy(), pd.DataFrame(index=w.index, columns=w.columns, dtype=float)
    for c in w.columns:
        v, m = w[c], mdl[c]
        med = v.median()
        below = v <= m
        x.loc[below, c] = m / 2
        u.loc[below, c] = 5 * m / 6
        above = v > m
        u.loc[above, c] = np.sqrt((EF * v[above]) ** 2 + (m / 2) ** 2)
        miss = v.isna()
        x.loc[miss, c] = med
        u.loc[miss, c] = 4 * med
    return x, u


def signal_to_noise(x: pd.DataFrame, u: pd.DataFrame) -> pd.Series:
    """PMF 5.0 S/N: mean over samples of max(0, (x-u)/u) for x > u."""
    d = ((x - u) / u).clip(lower=0)
    return d.mean()


def run_pmf(x: pd.DataFrame, u: pd.DataFrame, k: int, models: int, seed: int):
    from esat.model.batch_sa import BatchSA

    b = BatchSA(V=x.values.astype(float), U=u.values.astype(float), factors=k, models=models, method="ls-nmf",
                seed=seed, max_iter=20000, init_method="col_means", init_norm=True, converge_delta=0.01,
                converge_n=50, verbose=False)
    b.train()
    best = b.results[b.best_model]
    return best, b


def name_factors(H: pd.DataFrame) -> dict:
    """Assign each source the factor holding the largest share of that source's marker species.

    A species' explained share by a factor = that factor's part of the species' total across factors
    (the 'explained variation' view used in PMF 5.0). Two sources may land on one factor; that is
    reported as a conflict rather than hidden.
    """
    share = H.div(H.sum(axis=0), axis=1)
    mapping, evidence = {}, {}
    for src, marks in MARKERS.items():
        marks = [m for m in marks if m in share.columns]
        score = share[marks].mean(axis=1)
        evidence[src] = {f: round(float(v), 3) for f, v in score.items()}
        mapping[src] = str(score.idxmax())
    counts = pd.Series(mapping).value_counts()
    conflicts = {f: list(pd.Series(mapping)[pd.Series(mapping) == f].index) for f in counts[counts > 1].index}
    top = {f: list(share.loc[f].sort_values(ascending=False).index[:5]) for f in share.index}
    return {"map": mapping, "conflicts": conflicts, "marker_scores": evidence, "top_species": top}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", required=True)
    ap.add_argument("--factors", type=int, nargs="+", default=[5, 6, 7, 8])
    ap.add_argument("--models", type=int, default=20)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--pick", type=int, default=6,
                    help="factor count used for the reference (fixed for all sites; others are sensitivity runs)")
    args = ap.parse_args()

    out = OUT / args.site / f"k{args.pick}"
    out.mkdir(parents=True, exist_ok=True)
    w = wide_species(args.site)
    w = w[w.notna().mean(axis=1) >= 0.7]                       # drop days missing many species
    x, u = uncertainty(w)
    sn = signal_to_noise(x, u)
    weak = sn[(sn >= 0.5) & (sn < 1.0)].index
    bad = sn[sn < 0.5].index
    u[weak] = u[weak] * 3                                       # PMF 5.0: weak species get tripled uncertainty
    x, u = x.drop(columns=bad), u.drop(columns=bad)
    print(f"{len(x)} days x {x.shape[1]} species; weak={list(weak)} bad={list(bad)}")

    # Total PM2.5 mass from the collocated hourly monitor, used to scale factors to ug/m3.
    hourly = pd.read_csv(DATA / f"{args.site}_hourly.csv", parse_dates=["datetime"]).set_index("datetime")
    mass = hourly["pm25"].resample("D").mean().reindex(x.index)

    runs, sols = [], {}
    for k in args.factors:
        best, batch = run_pmf(x, u, k, args.models, args.seed)
        qexp = x.size - k * (x.shape[0] + x.shape[1])
        q = float(best.Qtrue)
        runs.append({"factors": k, "Q_true": q, "Q_exp": qexp, "Q_over_Qexp": q / qexp})
        sols[k] = best
        print(f"k={k}: Q/Qexp={q / qexp:.2f}")
    runs = pd.DataFrame(runs)
    runs.to_csv(out / "runs.csv", index=False)
    # One factor count for every site (no per-site tuning); results for other counts are sensitivity runs.
    pick = args.pick if args.pick in sols else int(runs.factors.iloc[-1])
    best = sols[int(pick)]
    W = pd.DataFrame(best.W, index=x.index, columns=[f"F{i + 1}" for i in range(int(pick))])
    H = pd.DataFrame(best.H, index=W.columns, columns=x.columns)

    # Scale factors to mass: regress daily PM2.5 on contributions (non-negative), as in PMF 5.0 practice.
    from scipy.optimize import nnls

    ok = mass.notna()
    scale, _ = nnls(W[ok].values, mass[ok].values)
    G = W * scale
    G.index.name = "date"
    G.to_csv(out / "pmf_daily.csv")
    (H.T * 1.0).to_csv(out / "profiles.csv")
    naming = name_factors(H)
    naming.update(factors=int(pick), mass_scale=scale.tolist(), species=list(x.columns), days=len(x),
                  weak=list(weak), bad=list(bad), mass_r2=float(np.corrcoef(G[ok].sum(axis=1), mass[ok])[0, 1] ** 2))
    (out / "factor_map.json").write_text(json.dumps(naming, indent=1))
    print(json.dumps(naming["map"]), f"mass R2={naming['mass_r2']:.2f}")


if __name__ == "__main__":
    main()
