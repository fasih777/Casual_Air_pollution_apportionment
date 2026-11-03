"""Deterministic proxy attribution for current air-quality observations."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any, Mapping, Optional


SOURCE_NAMES = (
    "Vehicular Traffic",
    "Construction/Road Dust",
    "Industrial Boilers/Factories",
    "Biomass/Open Burning",
)


def _value(observations: Mapping[str, Any], key: str) -> Optional[float]:
    value = observations.get(key)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) and number >= 0 else None


def _scale(value: Optional[float], reference: float) -> float:
    if value is None:
        return 0.0
    return min(max(value / reference, 0.0), 1.0)


def _normalize(scores: Mapping[str, float]) -> dict[str, float]:
    total = sum(max(float(score), 0.0) for score in scores.values())
    if total == 0:
        equal = round(100.0 / len(scores), 2)
        result = dict.fromkeys(scores, equal)
    else:
        result = {name: round(max(score, 0.0) * 100.0 / total, 2) for name, score in scores.items()}

    # Correct rounding drift while preserving the exact 100.00% contract.
    largest = max(result, key=result.get)
    result[largest] = round(result[largest] + 100.0 - sum(result.values()), 2)
    return result


def _build_evidence(
    observations: Mapping[str, Any],
    satellite: Optional[Mapping[str, Any]],
) -> list[str]:
    pm25 = _value(observations, "pm2_5")
    pm10 = _value(observations, "pm10")
    so2 = _value(observations, "sulphur_dioxide")
    evidence: list[str] = []
    if pm10 is not None and pm25:
        evidence.append(f"PM10 is {pm10 / pm25:.1f}x PM2.5 ({pm10 - pm25:.1f} µg/m³ coarse fraction)")
    if _value(observations, "nitrogen_dioxide") is not None or _value(observations, "carbon_monoxide") is not None:
        evidence.append("NO2/CO combustion proxies are included for traffic and burning")
    if so2 is not None:
        evidence.append(f"SO2 is {so2:.1f} µg/m³ for the industrial-combustion signal")
    fire_count = _value(satellite or {}, "hotspot_count") or 0.0
    fire_frp = _value(satellite or {}, "frp_sum_mw") or 0.0
    if fire_count > 0 or fire_frp > 0:
        evidence.append(f"NASA FIRMS reported {int(fire_count)} nearby hotspot(s) with {fire_frp:.1f} MW total FRP")
    elif satellite is not None and satellite.get("available") is False:
        evidence.append(f"Satellite corroboration unavailable: {satellite.get('reason', 'no FIRMS result')}")
    return evidence or ["No valid pollutant measurements were available; the result is an equal fallback"]


@dataclass(frozen=True)
class AttributionResult:
    percentages: dict[str, float]
    dominant_source: str
    raw_scores: dict[str, float]
    evidence: list[str]
    justification: str
    data_quality: str
    confidence: float


def attribute_sources(
    observations: Mapping[str, Any],
    satellite: Optional[Mapping[str, Any]] = None,
) -> AttributionResult:
    """Convert current pollutant concentrations into an explainable distribution.

    The score constants are intentionally explicit and stable. They are proxy
    indicators, not laboratory source apportionment or causal estimates.
    """
    pm25 = _value(observations, "pm2_5")
    pm10 = _value(observations, "pm10")
    no2 = _value(observations, "nitrogen_dioxide")
    so2 = _value(observations, "sulphur_dioxide")
    co = _value(observations, "carbon_monoxide")
    dust = _value(observations, "dust")
    coarse = max((pm10 or 0.0) - (pm25 or 0.0), 0.0) if pm10 is not None and pm25 is not None else None

    fire_count = _value(satellite or {}, "hotspot_count") or 0.0
    fire_frp = _value(satellite or {}, "frp_sum_mw") or 0.0
    fire_signal = min(fire_count / 10.0, 1.0) + min(fire_frp / 500.0, 1.0)

    # NO2 and CO together represent combustion traffic; high CO with low SO2
    # is separately used as a biomass-burning signal below.
    traffic = 0.65 * _scale(no2, 80.0) + 0.35 * _scale(co, 2_000.0)
    dust_score = 0.70 * _scale(coarse, 75.0) + 0.30 * _scale(dust, 50.0)
    industrial = 0.65 * _scale(so2, 40.0) + 0.35 * _scale(pm25, 75.0)
    low_so2_factor = 1.0 - _scale(so2, 40.0) if so2 is not None else 0.0
    biomass = (0.70 * _scale(co, 2_000.0) + 0.30 * low_so2_factor) * (1.0 + min(fire_signal, 2.0))

    scores = {
        SOURCE_NAMES[0]: traffic,
        SOURCE_NAMES[1]: dust_score,
        SOURCE_NAMES[2]: industrial,
        SOURCE_NAMES[3]: biomass,
    }
    percentages = _normalize(scores)
    dominant_source = max(percentages, key=percentages.get)
    evidence = _build_evidence(observations, satellite)

    justification = (
        f"{dominant_source} is the leading proxy at {percentages[dominant_source]:.2f}%. "
        + "; ".join(evidence)
        + ". These percentages are deterministic screening indicators, not a substitute for laboratory source apportionment."
    )
    
    # Calculate confidence and data_quality based on available observations
    expected_fields = ["pm2_5", "pm10", "nitrogen_dioxide", "sulphur_dioxide", "carbon_monoxide", "dust"]
    available_fields = sum(1 for field in expected_fields if _value(observations, field) is not None)
    completeness = available_fields / len(expected_fields)
    satellite_available = bool((satellite or {}).get("available"))
    score_values = sorted(percentages.values(), reverse=True)
    separation = (score_values[0] - score_values[1]) / 100.0 if len(score_values) > 1 else 0.0
    # Completeness measures input availability; confidence also reflects
    # ambiguity between the two leading proxy categories and FIRMS support.
    confidence = completeness * (0.35 + min(separation, 0.65))
    if not satellite_available:
        confidence = min(confidence, 0.55)
    
    if confidence >= 0.8:
        data_quality = "Good"
    elif confidence >= 0.5:
        data_quality = "Fair"
    else:
        data_quality = "Poor"
        
    return AttributionResult(
        percentages=percentages, 
        dominant_source=dominant_source, 
        raw_scores={k: round(v, 4) for k, v in scores.items()}, 
        evidence=evidence, 
        justification=justification,
        data_quality=data_quality,
        confidence=round(confidence, 2)
    )