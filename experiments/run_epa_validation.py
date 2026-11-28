"""Run the real-data validation (run_real_validation.py) at every EPA site against its PMF reference.

    python experiments/run_epa_validation.py [--k 6] [--n-boot 300]

Inputs:  data/epa/<site>_hourly.csv, data/site_inputs/<site>_weather.csv (+ _frp.csv if present),
         results/pmf/<site>/k<k>/{pmf_daily.csv, factor_map.json}
Outputs: results/validation/k<k>/<site>/{summary_metrics.csv, per_source_metrics.csv, ...}
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SITES = json.loads((ROOT / "data/epa/selection.json").read_text())["chosen"]


def build_hourly(site: str, out: Path, so2_window: int = 0) -> Path:
    h = pd.read_csv(ROOT / f"data/epa/{site}_hourly.csv", parse_dates=["datetime"]).set_index("datetime")
    w = pd.read_csv(ROOT / f"data/site_inputs/{site}_weather.csv", parse_dates=["datetime"]).set_index("datetime")
    df = h.join(w, how="inner")
    frp_path = ROOT / f"data/site_inputs/{site}_frp.csv"
    if frp_path.exists():
        f = pd.read_csv(frp_path, parse_dates=["date"]).set_index("date").frp
        df["frp"] = df.index.normalize().map(f).fillna(0.0).values
    else:
        df["frp"] = 0.0
    if so2_window:
        # Secondary-sulphate sensitivity: trailing mean of SO2 over the previous so2_window hours,
        # a crude stand-in for SO2 that had time to convert to sulphate before reaching the filter.
        full = df.so2.asfreq("h")
        df["so2"] = full.rolling(so2_window, min_periods=so2_window // 2).mean().reindex(df.index)
    path = out / "hourly_input.csv"
    df.reset_index().to_csv(path, index=False)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=6)
    ap.add_argument("--n-boot", type=int, default=300)
    ap.add_argument("--sites", nargs="*", default=SITES)
    ap.add_argument("--so2-window", type=int, default=0, help="trailing SO2 mean in hours (0 = same hour)")
    a = ap.parse_args()
    for site in a.sites:
        tag = f"k{a.k}" + (f"_so2lag{a.so2_window}" if a.so2_window else "")
        out = ROOT / f"results/validation/{tag}/{site}"
        out.mkdir(parents=True, exist_ok=True)
        hourly = build_hourly(site, out, a.so2_window)
        pmf = ROOT / f"results/pmf/{site}/k{a.k}"
        fmap = json.loads((pmf / "factor_map.json").read_text())["map"]
        cmd = [sys.executable, str(ROOT / "run_real_validation.py"), "--hourly-csv", str(hourly),
               "--pmf-csv", str(pmf / "pmf_daily.csv"), "--factor-map", json.dumps({s: [f] for s, f in fmap.items()}),
               "--n-boot", str(a.n_boot), "--out-dir", str(out)]
        print(f"== {site} (k={a.k})", flush=True)
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        (out / "log.txt").write_text(r.stdout + r.stderr)
        print("\n".join(l for l in r.stdout.splitlines() if l.strip())[-1800:] if r.returncode == 0 else r.stderr[-1500:])


if __name__ == "__main__":
    main()
