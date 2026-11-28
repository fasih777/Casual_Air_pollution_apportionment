"""Read-only research results served to the frontend's Causal analysis page."""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

SYNTHETIC_PATH = Path("data/results/synthetic_recovery.json")
FRESNO_DIR = Path("validation_out/fresno")
FRESNO_HOURLY = Path("data/fresno/fresno_hourly.csv")
SOURCES = ("traffic", "industry", "dust", "biomass")


def _clean(value: Any) -> Any:
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return [{k: _clean(v) for k, v in row.items()} for row in frame.to_dict(orient="records")]


@lru_cache(maxsize=1)
def _input_coverage() -> dict[str, Any]:
    """Share of hours in which each tracer input is present and informative."""
    if not FRESNO_HOURLY.exists():
        return {}
    data = pd.read_csv(FRESNO_HOURLY)
    hours = len(data)
    coverage = {col: round(float(data[col].notna().mean()), 3) for col in ("pm25", "pm10", "no2", "so2", "co")}
    frp = data["frp"].fillna(0)
    return {
        "hours": hours,
        "period": [str(data["datetime"].iloc[0])[:10], str(data["datetime"].iloc[-1])[:10]],
        "coverage": coverage,
        "frp_nonzero_share": round(float((frp > 0).mean()), 3),
    }


def research_summary() -> dict[str, Any]:
    synthetic = json.loads(SYNTHETIC_PATH.read_text(encoding="utf-8")) if SYNTHETIC_PATH.exists() else None

    fresno: dict[str, Any] | None = None
    summary_csv, per_source_csv = FRESNO_DIR / "summary_metrics.csv", FRESNO_DIR / "per_source_metrics.csv"
    if summary_csv.exists() and per_source_csv.exists():
        fresno = {
            "site": "Fresno, CA (EPA AQS site 06-019-0011)",
            "reference": "Published annual source fractions (Watson 2000; Chow et al. 2007) disaggregated to daily values",
            "summary": _records(pd.read_csv(summary_csv)),
            "per_source": _records(pd.read_csv(per_source_csv)),
            "inputs": _input_coverage(),
        }

    return {
        "estimand": "The quantity estimated is the tracer-referenced partial effect of each source tracer on PM₂.₅",
        "tracers": [
            {"source": "traffic", "tracer": "NO₂, or NO₂ / CO", "note": "NO₂ also comes from industry; CO also from burning."},
            {"source": "industry", "tracer": "SO₂", "note": "Gas-phase precursor; sulfate forms downwind over 12 to 48 hours."},
            {"source": "dust", "tracer": "max(0, PM₁₀ − PM₂.₅)", "note": "Coarse mass from erosion, resuspension and construction."},
            {"source": "biomass", "tracer": "CO × ln(1 + FRP)", "note": "Needs satellite fire radiative power; zero FRP makes it uninformative."},
        ],
        "confounders": ["Air temperature", "Relative humidity", "Boundary-layer height", "Wind (U, V)",
                        "Solar radiation", "24-h precipitation", "Hour of day", "Weekend"],
        "synthetic": synthetic,
        "fresno": fresno,
    }
