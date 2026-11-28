/** Empty means same origin: next.config.ts forwards /api to the FastAPI backend. */
export const API_URL = (process.env.NEXT_PUBLIC_API_BASE ?? "").replace(/\/$/, "");

export type DataStatus = {
  mode: "live" | "recorded";
  reason?: string | null;
  recorded_label?: string | null;
  distance_km?: number | null;
};

export type AirQualityResponse = {
  location: { latitude: number; longitude: number };
  observed_at: string | null;
  source: string;
  air_quality: {
    us_aqi: number | null;
    india_aqi?: number | null;
    units: Record<string, string>;
    concentrations: Record<string, number | null>;
  };
  attribution: {
    percentages: Record<string, number>;
    dominant_source: string;
    raw_scores: Record<string, number>;
    evidence: string[];
    justification: string;
    data_quality: string;
    confidence: number;
    method: string;
  };
  satellite_proof: {
    available: boolean;
    source?: string | null;
    radius_km?: number | null;
    hotspot_count?: number | null;
    frp_sum_mw?: number | null;
    reason?: string | null;
  };
  attribution_mode: string;
  causal_validity: string;
  proxy_formula_version: string;
  data_status: DataStatus;
  station?: StationInfo | null;
  model?: { us_aqi: number | null; pm2_5: number | null; pm10: number | null; observed_at: string | null } | null;
};

export type StationInfo = {
  available: boolean;
  reason?: string;
  station?: string;
  network?: string;
  provider?: "openaq" | "waqi" | "cpcb";
  distance_km?: number;
  observed_at?: string | null;
  us_aqi?: number | null;
  india_aqi?: number | null;
  india_basis?: string;
  basis?: Record<string, string>;
  weather?: { temperature_c: number | null; humidity_pct: number | null; wind_ms: number | null } | null;
  forecast?: { day: string; pm25_aqi_avg: number | null; pm25_aqi_max: number | null }[];
  checked?: Record<string, string>;
  pm_observed_at?: string | null;
  india_observed_at?: string | null;
  stations_used?: {
    station: string; provider: string; distance_km: number; observed_at: string | null; india_aqi: number | null;
    pm2_5: number | null; pm10: number | null; us_aqi?: number | null; pm2_5_nowcast?: number | null; excluded?: boolean;
  }[];
  area?: "city";
  city?: string;
  state?: string;
  station_count?: number;
  us_basis?: string;
  india_range?: [number, number];
  pm_views?: {
    in: { pm2_5: number | null; pm10: number | null; label: string };
    us: { pm2_5: number | null; pm10: number | null; label: string };
    hour: { pm2_5: number | null; observed_at: string | null };
  };
};

export type HistoryPoint = { timestamp: string; pm2_5: number | null; pm10: number | null; us_aqi: number | null };
export type HistoryResponse = {
  location: { latitude: number; longitude: number };
  days_returned: number;
  source: string;
  history: HistoryPoint[];
  data_status: DataStatus;
};

export type GeocodeResult = { name?: string; display_name?: string; latitude?: number; longitude?: number; lat?: string; lon?: string };

export type Meta = {
  data_mode: "live" | "offline";
  attribution_mode: string;
  causal_validity: string;
  proxy_formula_version: string;
  recorded_locations: { label: string | null; latitude: number; longitude: number; observed_at: string | null }[];
};

type MeanSd = [number, number] | null;
export type SyntheticRow = { method: string; ours?: boolean; values: Record<string, MeanSd> };
export type Research = {
  estimand: string;
  tracers: { source: string; tracer: string; note: string }[];
  confounders: string[];
  synthetic: {
    description: string;
    sources: string[];
    true_beta: Record<string, number>;
    coefficient_ratio: SyntheticRow[];
    partial_effect_correlation: SyntheticRow[];
    notes: string[];
  } | null;
  fresno: {
    site: string;
    reference: string;
    summary: { method: string; r: number | null; rho: number | null; share_err_pp: number | null; ci_cover: number | null; heldout_r: number | null; n_days: number; n_days_heldout: number; undefined_sources: number }[];
    per_source: { method: string; source: string; pearson: number | null; heldout_pearson: number | null; est_share: number | null; pmf_share: number | null; ci_lo: number | null; ci_hi: number | null }[];
    inputs: { hours: number; period: [string, string]; coverage: Record<string, number>; frp_nonzero_share: number };
  } | null;
};

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

export async function apiGet<T>(path: string, params?: Record<string, string | number | boolean | undefined>, signal?: AbortSignal): Promise<T> {
  const url = new URL(API_URL + path, typeof window === "undefined" ? "http://localhost:3000" : window.location.origin);
  Object.entries(params ?? {}).forEach(([k, v]) => v !== undefined && url.searchParams.set(k, String(v)));
  let res: Response;
  try {
    res = await fetch(url, { signal, headers: { Accept: "application/json" } });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError(`The backend${API_URL ? ` at ${API_URL}` : ""} is not responding. Start it with start.bat, then try again.`, 0);
  }
  if (!res.ok) {
    let detail = `Request failed with status ${res.status}.`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (body.error) detail = String(body.error);
    } catch {
      /* keep default */
    }
    if (res.status === 429) detail = "Too many requests in a short time. Wait a minute, then try again.";
    throw new ApiError(detail, res.status);
  }
  return res.json() as Promise<T>;
}

export type MapPoint = {
  name: string | null;
  latitude: number;
  longitude: number;
  kind: "city" | "grid" | "station";
  uid?: number;
  india_aqi?: number | null;
  network?: string;
  us_aqi: number | null;
  pm2_5: number | null;
  pm10: number | null;
  observed_at: string | null;
  city?: string | null;
  state?: string | null;
  subindex?: Record<string, number> | null;
  range?: Record<string, [number, number]> | null;
  dominant?: string | null;
};
export type WindPoint = { latitude: number; longitude: number; speed_ms: number; from_deg: number };
export type FirePoint = { latitude: number; longitude: number; frp_mw: number; confidence?: string | null; observed_at: string | null };
export type LayerResponse<T> = { available: boolean; reason?: string; points: T[]; observed_at?: string | null; source?: string; count?: number };

export type MapResponse = { points: MapPoint[]; data_status: DataStatus; source?: "stations" | "model" };
