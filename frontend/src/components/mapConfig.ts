import type { MapPoint } from "@/lib/api";
import { pmToAqi, type Scale } from "@/lib/aqi";

/* Map settings shared by the overlay and the Leaflet canvas. No Leaflet import here,
   so server rendering of pages that import this file stays safe. */

export type Metric = "aqi" | "pm2_5" | "pm10";
export type Basemap = "streets" | "satellite" | "terrain";
export type Layers = { markers: boolean; heat: boolean; wind: boolean; fires: boolean };

export function pointValue(p: MapPoint, metric: Metric, scale: Scale): number | null {
  if (metric === "aqi") return scale === "in" ? p.india_aqi ?? null : p.us_aqi;
  return metric === "pm2_5" ? p.pm2_5 : p.pm10;
}

/** The AQI that sets a marker's colour for the chosen metric, on the chosen scale. */
export function pointAqi(p: MapPoint, metric: Metric, scale: Scale): number | null {
  if (metric === "aqi") return pointValue(p, "aqi", scale);
  const v = metric === "pm2_5" ? p.pm2_5 : p.pm10;
  return v == null ? null : pmToAqi(scale, metric, v);
}

const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services";
export const BASEMAPS: Record<Basemap, { label: string; url: string; labels?: string; attribution: string; thumb: string }> = {
  streets: {
    label: "Map",
    url: `${ESRI}/World_Street_Map/MapServer/tile/{z}/{y}/{x}`,
    attribution: "Tiles &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors",
    thumb: `${ESRI}/World_Street_Map/MapServer/tile/6/28/45`,
  },
  satellite: {
    label: "Satellite",
    url: `${ESRI}/World_Imagery/MapServer/tile/{z}/{y}/{x}`,
    labels: `${ESRI}/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}`,
    attribution: "Imagery &copy; Esri, Maxar, Earthstar Geographics",
    thumb: `${ESRI}/World_Imagery/MapServer/tile/6/28/45`,
  },
  terrain: {
    label: "Terrain",
    url: `${ESRI}/World_Topo_Map/MapServer/tile/{z}/{y}/{x}`,
    attribution: "Tiles &copy; Esri, HERE, Garmin, USGS, &copy; OpenStreetMap contributors",
    thumb: `${ESRI}/World_Topo_Map/MapServer/tile/6/28/45`,
  },
};

