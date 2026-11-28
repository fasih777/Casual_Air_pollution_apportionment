"""Air Quality Index scales: US EPA (2024) and India's National AQI (CPCB).

All concentrations are µg/m³ except CO for the Indian scale, which CPCB
defines in mg/m³ (converted here from µg/m³).
"""

from __future__ import annotations

import math
from typing import Optional

Breaks = list[tuple[float, float, float, float]]

# --- US EPA AQI (PM2.5 breakpoints revised in 2024) ----------------------
US_BREAKS: dict[str, Breaks] = {
    "pm2_5": [(0, 9.0, 0, 50), (9.1, 35.4, 51, 100), (35.5, 55.4, 101, 150), (55.5, 125.4, 151, 200),
              (125.5, 225.4, 201, 300), (225.5, 325.4, 301, 500)],
    "pm10": [(0, 54, 0, 50), (55, 154, 51, 100), (155, 254, 101, 150), (255, 354, 151, 200),
             (355, 424, 201, 300), (425, 604, 301, 500)],
}

# WAQI publishes per-pollutant US AQI values using the earlier (2012) PM2.5
# breakpoints; these are used only to turn its sub-indices back into µg/m³.
WAQI_SUBINDEX_BREAKS: dict[str, Breaks] = {
    "pm2_5": [(0, 12.0, 0, 50), (12.1, 35.4, 51, 100), (35.5, 55.4, 101, 150), (55.5, 150.4, 151, 200),
              (150.5, 250.4, 201, 300), (250.5, 350.4, 301, 400), (350.5, 500.4, 401, 500)],
    "pm10": US_BREAKS["pm10"][:5] + [(425, 504, 301, 400), (505, 604, 401, 500)],
}

# --- India National AQI (CPCB, 2014) --------------------------------------
IN_BREAKS: dict[str, Breaks] = {
    "pm2_5": [(0, 30, 0, 50), (31, 60, 51, 100), (61, 90, 101, 200), (91, 120, 201, 300), (121, 250, 301, 400), (251, 380, 401, 500)],
    "pm10": [(0, 50, 0, 50), (51, 100, 51, 100), (101, 250, 101, 200), (251, 350, 201, 300), (351, 430, 301, 400), (431, 510, 401, 500)],
    "nitrogen_dioxide": [(0, 40, 0, 50), (41, 80, 51, 100), (81, 180, 101, 200), (181, 280, 201, 300), (281, 400, 301, 400), (401, 520, 401, 500)],
    "sulphur_dioxide": [(0, 40, 0, 50), (41, 80, 51, 100), (81, 380, 101, 200), (381, 800, 201, 300), (801, 1600, 301, 400), (1601, 2400, 401, 500)],
    "carbon_monoxide_mg": [(0, 1.0, 0, 50), (1.1, 2.0, 51, 100), (2.1, 10, 101, 200), (10.1, 17, 201, 300), (17.1, 34, 301, 400), (34.1, 51, 401, 500)],
    "ozone": [(0, 50, 0, 50), (51, 100, 51, 100), (101, 168, 101, 200), (169, 208, 201, 300), (209, 748, 301, 400), (749, 1000, 401, 500)],
}

IN_CATEGORIES = [(50, "Good"), (100, "Satisfactory"), (200, "Moderate"), (300, "Poor"), (400, "Very Poor"), (500, "Severe")]
US_CATEGORIES = [(50, "Good"), (100, "Moderate"), (150, "Unhealthy for sensitive groups"), (200, "Unhealthy"),
                 (300, "Very unhealthy"), (500, "Hazardous")]


def _index(value: Optional[float], breaks: Breaks) -> Optional[int]:
    if value is None or not math.isfinite(value) or value < 0:
        return None
    for lo, hi, ilo, ihi in breaks:
        if value <= hi:
            v = max(value, lo)
            return round((ihi - ilo) / (hi - lo) * (v - lo) + ilo)
    return 500


def _inverse(index: Optional[float], breaks: Breaks) -> Optional[float]:
    if index is None or not math.isfinite(index) or index < 0:
        return None
    for lo, hi, ilo, ihi in breaks:
        if index <= ihi:
            i = max(index, ilo)
            return round((hi - lo) / (ihi - ilo) * (i - ilo) + lo, 1)
    lo, hi, ilo, ihi = breaks[-1]
    return round(hi, 1)


def us_aqi(conc: dict[str, Optional[float]]) -> tuple[Optional[int], Optional[str]]:
    """US AQI and its dominant pollutant, from PM2.5 and PM10."""
    subs = {k: _index(conc.get(k), b) for k, b in US_BREAKS.items()}
    subs = {k: v for k, v in subs.items() if v is not None}
    if not subs:
        return None, None
    dom = max(subs, key=subs.get)
    return subs[dom], dom


def india_aqi(conc: dict[str, Optional[float]]) -> tuple[Optional[int], Optional[str], dict[str, int]]:
    """India National AQI from concentrations: needs PM2.5 or PM10."""
    values = dict(conc)
    co = values.get("carbon_monoxide")
    values["carbon_monoxide_mg"] = co / 1000 if co is not None else None
    subs = {k: _index(values.get(k), b) for k, b in IN_BREAKS.items()}
    subs = {("carbon_monoxide" if k == "carbon_monoxide_mg" else k): v for k, v in subs.items() if v is not None}
    if "pm2_5" not in subs and "pm10" not in subs:
        return None, None, subs
    dom = max(subs, key=subs.get)
    return subs[dom], dom, subs


def category(index: Optional[float], scale: str) -> Optional[str]:
    if index is None:
        return None
    for top, name in IN_CATEGORIES if scale == "in" else US_CATEGORIES:
        if index <= top:
            return name
    return (IN_CATEGORIES if scale == "in" else US_CATEGORIES)[-1][1]


def waqi_subindex_to_conc(pollutant: str, index: Optional[float]) -> Optional[float]:
    breaks = WAQI_SUBINDEX_BREAKS.get(pollutant)
    return _inverse(index, breaks) if breaks else None


def india_subindex_to_conc(pollutant: str, index: Optional[float]) -> Optional[float]:
    breaks = IN_BREAKS.get(pollutant)
    return _inverse(index, breaks) if breaks else None
