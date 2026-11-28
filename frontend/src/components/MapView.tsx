"use client";
import { useEffect, useState } from "react";
import { MapContainer, TileLayer, CircleMarker, Circle, useMap } from "react-leaflet";

type Props = { latitude: number; longitude: number; color: string; fireRadiusKm?: number | null };

function Recenter({ lat, lon }: { lat: number; lon: number }) {
  const map = useMap();
  useEffect(() => {
    map.setView([lat, lon], map.getZoom());
  }, [lat, lon, map]);
  return null;
}

export default function MapView({ latitude, longitude, color, fireRadiusKm }: Props) {
  const [dark, setDark] = useState(false);
  useEffect(() => {
    const read = () => {
      const t = document.documentElement.dataset.theme;
      setDark(t ? t === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches);
    };
    read();
    window.addEventListener("caa-theme", read);
    return () => window.removeEventListener("caa-theme", read);
  }, []);

  // Esri street map: free, no key, Google-like. (CARTO now needs an API key.)
  const tiles = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}";

  return (
    <MapContainer center={[latitude, longitude]} zoom={8} scrollWheelZoom={false} style={{ height: "100%", width: "100%" }} attributionControl>
      <TileLayer key={tiles} url={tiles} attribution="Tiles &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors" className={dark ? "tiles-dim" : undefined} />
      {fireRadiusKm ? (
        <Circle center={[latitude, longitude]} radius={fireRadiusKm * 1000} pathOptions={{ color: "var(--src-biomass)", weight: 1, dashArray: "4 4", fillOpacity: 0.04 }} />
      ) : null}
      <CircleMarker center={[latitude, longitude]} radius={11} pathOptions={{ color: "#fff", weight: 2.5, fillColor: color, fillOpacity: 1 }} />
      <Recenter lat={latitude} lon={longitude} />
    </MapContainer>
  );
}
