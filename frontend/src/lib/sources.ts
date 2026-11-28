export type SourceKey = "traffic" | "industry" | "dust" | "biomass";

export const SOURCES: { key: SourceKey; apiName: string; name: string; short: string; color: string; tracer: string; policy: string }[] = [
  { key: "traffic", apiName: "Vehicular Traffic", name: "Vehicle traffic", short: "Traffic", color: "var(--src-traffic)", tracer: "NO₂, CO", policy: "Odd–even rationing, EV shift, congestion pricing" },
  { key: "industry", apiName: "Industrial Boilers/Factories", name: "Industry and power", short: "Industry", color: "var(--src-industry)", tracer: "SO₂", policy: "Fuel switching, scrubbers, emission caps" },
  { key: "dust", apiName: "Construction/Road Dust", name: "Road and construction dust", short: "Dust", color: "var(--src-dust)", tracer: "PM₁₀ − PM₂.₅", policy: "Construction bans, road wetting, paved shoulders" },
  { key: "biomass", apiName: "Biomass/Open Burning", name: "Crop and waste burning", short: "Burning", color: "var(--src-biomass)", tracer: "CO × fire power", policy: "Stubble-burning ban, waste collection" },
];

export const sourceByApiName = (name: string) => SOURCES.find((s) => s.apiName === name);

/** Raw hex for canvas drawing (CSS variables don't work there). */
export const SOURCE_HEX: Record<"light" | "dark", Record<SourceKey, string>> = {
  light: { traffic: "#2F63B0", industry: "#7A4AA8", dust: "#B07A1E", biomass: "#2F8A4E" },
  dark: { traffic: "#6E9BE0", industry: "#B08AD8", dust: "#E0AE52", biomass: "#5FC283" },
};

export function sharesFromPercentages(p: Record<string, number>): Record<SourceKey, number> {
  const out = { traffic: 0, industry: 0, dust: 0, biomass: 0 } as Record<SourceKey, number>;
  SOURCES.forEach((s) => (out[s.key] = (p[s.apiName] ?? 0) / 100));
  return out;
}
