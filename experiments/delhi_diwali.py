"""Natural experiment: Diwali fireworks in Delhi (2018 and 2019).

    python experiments/delhi_diwali.py

Fireworks are a large, short source that none of the four tracers is designed for (they emit SO2,
potassium and coarse particles, but are neither industry nor road dust). The honest expectation is
that most of the Diwali-night spike should stay *unexplained* by the tracer contributions; any part
assigned to industry (SO2) or dust (coarse PM) is a misattribution the paper must report.

Window: Diwali night (18:00 on the day to 06:00 next morning) against the same hours on the 7 nights
before and the 7 nights after (excluding the 2 nights either side). Fit: the same DML model as the
lockdown study, trained on 2018-01-01 to 2020-03-21.

Output: results/delhi/diwali.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments"))

from delhi_lockdown import TRAIN, delhi_hourly  # noqa: E402
from src.features.tracers import confounders, prepare, tracers  # noqa: E402
from src.models.config import load_config, treatment_names  # noqa: E402
from src.models.double_ml_engine import fit_dml  # noqa: E402

DIWALI = ["2018-11-07", "2019-10-27"]


def night(day: pd.Timestamp) -> slice:
    return slice(day + pd.Timedelta(hours=18), day + pd.Timedelta(hours=29, minutes=59))


def main() -> None:
    cfg = load_config()
    h = prepare(delhi_hourly())
    T, W = tracers(h, cfg=cfg), confounders(h, cfg=cfg)
    names = [n for n in treatment_names(cfg) if T[n].std() > 0]
    data = pd.concat([h[["pm25"]], T[names], W], axis=1).dropna()
    train = data[TRAIN[0]:TRAIN[1]]
    res = fit_dml(train[names].values, train[W.columns].values, train["pm25"].values, ts=train.index,
                  names=names, cfg=cfg)
    eff = pd.DataFrame(res.apply(data[names].values, data[W.columns].values), index=data.index, columns=names)
    out = {}
    for d in DIWALI:
        day = pd.Timestamp(d)
        ctrl = [day + pd.Timedelta(days=k) for k in list(range(-9, -2)) + list(range(3, 10))]
        def mean(frame, days):
            return pd.concat([frame.loc[night(x)] for x in days]).mean()
        obs = {"diwali": mean(data, [day]), "control": mean(data, ctrl)}
        con = {"diwali": mean(eff, [day]), "control": mean(eff, ctrl)}
        d_pm = float(obs["diwali"].pm25 - obs["control"].pm25)
        d_src = (con["diwali"] - con["control"]).round(2).to_dict()
        out[d] = {
            "pm25_diwali": round(float(obs["diwali"].pm25), 1), "pm25_control": round(float(obs["control"].pm25), 1),
            "pm25_excess": round(d_pm, 1),
            "tracer_change": (obs["diwali"][names] - obs["control"][names]).round(2).to_dict(),
            "contribution_change": d_src,
            "share_of_excess_attributed": {k: round(v / d_pm, 3) for k, v in d_src.items()},
            "unexplained_share": round(1 - sum(d_src.values()) / d_pm, 3),
        }
    (ROOT / "results/delhi/diwali.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
