"""Stable public response models for the HTTP API."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class Location(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class AirQuality(BaseModel):
    us_aqi: Optional[float] = None
    india_aqi: Optional[float] = None
    units: dict[str, str] = Field(default_factory=dict)
    concentrations: dict[str, Optional[float]] = Field(default_factory=dict)


class Attribution(BaseModel):
    percentages: dict[str, float]
    dominant_source: str
    raw_scores: dict[str, float]
    evidence: list[str]
    justification: str
    data_quality: str
    confidence: float
    method: str = "deterministic atmospheric proxy screening"


class SatelliteProof(BaseModel):
    available: bool
    source: Optional[str] = None
    radius_km: Optional[int] = None
    hotspot_count: Optional[int] = None
    frp_sum_mw: Optional[float] = None
    reason: Optional[str] = None


class DataStatus(BaseModel):
    mode: str = Field(description="live or recorded")
    reason: Optional[str] = None
    recorded_label: Optional[str] = None
    distance_km: Optional[float] = None


class AirQualityResponse(BaseModel):
    location: Location
    observed_at: Optional[str] = None
    source: str
    air_quality: AirQuality
    attribution: Attribution
    satellite_proof: SatelliteProof
    attribution_mode: str = "proxy_screening"
    causal_validity: str = "not_established"
    proxy_formula_version: str = "proxy-v1"
    data_status: DataStatus = Field(default_factory=lambda: DataStatus(mode="live"))
    station: Optional[dict] = None
    model: Optional[dict] = None


class HistoryPoint(BaseModel):
    timestamp: str
    pm2_5: Optional[float] = None
    pm10: Optional[float] = None
    us_aqi: Optional[float] = None


class HistoryResponse(BaseModel):
    location: Location
    days_returned: int
    source: str
    history: list[HistoryPoint]
    data_status: DataStatus = Field(default_factory=lambda: DataStatus(mode="live"))