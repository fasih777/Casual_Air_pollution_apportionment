export type AqiBand = { label: string; short: string; min: number; max: number; color: string; ink: string; haze: [string, string]; advice: string };

/** US EPA AQI categories, with a sky-haze gradient used behind the reading. */
export const AQI_BANDS: AqiBand[] = [
  { label: "Good", short: "Good", min: 0, max: 50, color: "#00E400", ink: "#0B3D12", haze: ["#BFE0F5", "#E6F3FA"], advice: "Air quality is satisfactory for everyone." },
  { label: "Moderate", short: "Moderate", min: 51, max: 100, color: "#FFFF00", ink: "#3F3B00", haze: ["#CFDDE3", "#EEF0E2"], advice: "Unusually sensitive people should limit long exertion outdoors." },
  { label: "Unhealthy for sensitive groups", short: "Sensitive groups", min: 101, max: 150, color: "#FF7E00", ink: "#4A2100", haze: ["#D9D6CC", "#F1E6D3"], advice: "Children, older adults and people with lung or heart disease should reduce outdoor exertion." },
  { label: "Unhealthy", short: "Unhealthy", min: 151, max: 200, color: "#FF0000", ink: "#FFFFFF", haze: ["#D8C9B8", "#EED9C4"], advice: "Everyone may feel effects; sensitive groups should avoid outdoor exertion." },
  { label: "Very unhealthy", short: "Very unhealthy", min: 201, max: 300, color: "#8F3F97", ink: "#FFFFFF", haze: ["#C9B4A4", "#E3CDBA"], advice: "Health alert: everyone should avoid prolonged outdoor exertion." },
  { label: "Hazardous", short: "Hazardous", min: 301, max: 500, color: "#7E0023", ink: "#FFFFFF", haze: ["#B49A88", "#D6BDA8"], advice: "Emergency conditions: everyone should stay indoors." },
];

export function aqiBand(aqi: number | null | undefined): AqiBand | null {
  if (aqi == null || !Number.isFinite(aqi)) return null;
  return AQI_BANDS.find((b) => Math.round(aqi) <= b.max) ?? AQI_BANDS[AQI_BANDS.length - 1];
}

const PM25_BREAKS: [number, number, number, number][] = [
  [0, 9.0, 0, 50], [9.1, 35.4, 51, 100], [35.5, 55.4, 101, 150],
  [55.5, 125.4, 151, 200], [125.5, 225.4, 201, 300], [225.5, 325.4, 301, 500],
];

/** US EPA AQI from a PM2.5 concentration (2024 breakpoints). */
export function pm25ToAqi(pm: number): number {
  const c = Math.floor(Math.max(pm, 0) * 10) / 10;
  for (const [lo, hi, ilo, ihi] of PM25_BREAKS) {
    if (c <= hi) return Math.round(((ihi - ilo) / (hi - lo)) * (Math.max(c, lo) - lo) + ilo);
  }
  return 500;
}

export const WHO_PM25_24H = 15;
export const WHO_PM10_24H = 45;

const PM10_BREAKS: [number, number, number, number][] = [
  [0, 54, 0, 50], [55, 154, 51, 100], [155, 254, 101, 150],
  [255, 354, 151, 200], [355, 424, 201, 300], [425, 604, 301, 500],
];

/** US EPA AQI from a PM10 concentration. */
export function pm10ToAqi(pm: number): number {
  const c = Math.floor(Math.max(pm, 0));
  for (const [lo, hi, ilo, ihi] of PM10_BREAKS) {
    if (c <= hi) return Math.round(((ihi - ilo) / (hi - lo)) * (Math.max(c, lo) - lo) + ilo);
  }
  return 500;
}

export type MoodKey = "good" | "moderate" | "sensitive" | "unhealthy" | "hazardous";
export type Mood = {
  key: MoodKey;
  /** Accent for text and the AQI number. */
  accent: string;
  accentDark: string;
  /** Hero background gradient, light theme. */
  bg: [string, string];
  /** Dot colours for the particle field. */
  dots: string[];
  dotsDark: string[];
  say: string;
};

/** Five visual moods, one per colour family of the official AQI scales. */
export const MOODS: Record<MoodKey, Mood> = {
  good: {
    key: "good", accent: "#12813f", accentDark: "#4fd17f",
    bg: ["#bfeecf", "#effbf3"], dots: ["#1fa85a", "#4cc47e", "#0f7a3a", "#8fdcaf"], dotsDark: ["#2ecc71", "#7be3a6", "#1a8f4c"],
    say: "Fresh air today! Perfect for playing outside.",
  },
  moderate: {
    key: "moderate", accent: "#9a7400", accentDark: "#ffd43b",
    bg: ["#ffefa1", "#fffbe8"], dots: ["#e0b400", "#f2cf3a", "#b38f00", "#ffe27a"], dotsDark: ["#ffd43b", "#e8b923", "#fff08a"],
    say: "Hmm, the air is a bit dusty. Take it easy outdoors.",
  },
  sensitive: {
    key: "sensitive", accent: "#c2540a", accentDark: "#ff9a3c",
    bg: ["#ffd8b5", "#fff4ea"], dots: ["#f97316", "#fb923c", "#c2410c", "#fdba74"], dotsDark: ["#ff9a3c", "#ffb870", "#e8650f"],
    say: "The air is getting bad. I'm wearing a mask to be safe.",
  },
  unhealthy: {
    key: "unhealthy", accent: "#cf2a2a", accentDark: "#ff6b5e",
    bg: ["#ffc9c2", "#fff1ef"], dots: ["#e53935", "#ff7b6e", "#b71c1c", "#ffa59b"], dotsDark: ["#ff5a4e", "#ff8f84", "#d63a2f"],
    say: "I'm wearing my mask today. Keep outdoor time short.",
  },
  hazardous: {
    key: "hazardous", accent: "#7b2c9e", accentDark: "#c58bf0",
    bg: ["#e1c8f2", "#f8f1fc"], dots: ["#8e44ad", "#b57ad6", "#5e1f80", "#d3a8ec"], dotsDark: ["#b57ad6", "#d3a8ec", "#8e44ad"],
    say: "Stay indoors and keep windows shut. The air is toxic.",
  },
};

/** Mood for a US AQI value: green, yellow, orange, red, purple, as on the official US scale. */
export function moodFor(aqi: number | null | undefined): Mood | null {
  if (aqi == null || !Number.isFinite(aqi)) return null;
  const a = Math.round(aqi);
  if (a <= 50) return MOODS.good;
  if (a <= 100) return MOODS.moderate;
  if (a <= 150) return MOODS.sensitive;
  if (a <= 200) return MOODS.unhealthy;
  return MOODS.hazardous;
}

export type Scale = "in" | "us";

/** India National AQI (CPCB) categories, colours and health statements. */
export const INDIA_BANDS = [
  { label: "Good", max: 50, color: "#00B050", mood: "good" as MoodKey, advice: "Minimal impact." },
  { label: "Satisfactory", max: 100, color: "#92D050", mood: "good" as MoodKey, advice: "Minor breathing discomfort for sensitive people." },
  { label: "Moderate", max: 200, color: "#E6C300", mood: "moderate" as MoodKey, advice: "Breathing discomfort for people with lung disease such as asthma, and discomfort for people with heart disease, children and older adults." },
  { label: "Poor", max: 300, color: "#FF9900", mood: "sensitive" as MoodKey, advice: "Breathing discomfort for most people on prolonged exposure." },
  { label: "Very Poor", max: 400, color: "#FF0000", mood: "unhealthy" as MoodKey, advice: "Respiratory illness on prolonged exposure." },
  { label: "Severe", max: 500, color: "#C00000", mood: "hazardous" as MoodKey, advice: "Affects healthy people and seriously impacts those with existing diseases." },
];

export type ScaleReading = { value: number | null; label: string; color: string; mood: Mood; advice: string; scaleName: string };

/** Category, colour, mood and advice for an AQI value on either scale. */
export function readScale(scale: Scale, value: number | null | undefined): ScaleReading | null {
  if (value == null || !Number.isFinite(value)) return null;
  if (scale === "in") {
    const b = INDIA_BANDS.find((x) => Math.round(value) <= x.max) ?? INDIA_BANDS[INDIA_BANDS.length - 1];
    return { value, label: b.label, color: b.color, mood: MOODS[b.mood], advice: b.advice, scaleName: "Indian AQI (CPCB)" };
  }
  const b = aqiBand(value)!;
  return { value, label: b.label, color: b.color, mood: moodFor(value)!, advice: b.advice, scaleName: "US AQI (EPA)" };
}


const IN_PM25: [number, number, number, number][] = [[0, 30, 0, 50], [31, 60, 51, 100], [61, 90, 101, 200], [91, 120, 201, 300], [121, 250, 301, 400], [251, 380, 401, 500]];
const IN_PM10: [number, number, number, number][] = [[0, 50, 0, 50], [51, 100, 51, 100], [101, 250, 101, 200], [251, 350, 201, 300], [351, 430, 301, 400], [431, 510, 401, 500]];

function interp(c: number, table: [number, number, number, number][]): number {
  for (const [lo, hi, ilo, ihi] of table) if (c <= hi) return Math.round(((ihi - ilo) / (hi - lo)) * (Math.max(c, lo) - lo) + ilo);
  return 500;
}

/** AQI sub-index for a PM concentration on the chosen scale. */
export function pmToAqi(scale: Scale, pollutant: "pm2_5" | "pm10", conc: number): number {
  if (scale === "in") return interp(Math.max(conc, 0), pollutant === "pm2_5" ? IN_PM25 : IN_PM10);
  return pollutant === "pm2_5" ? pm25ToAqi(conc) : pm10ToAqi(conc);
}

/** Official category colour for an AQI value on the chosen scale. */
export function scaleColor(scale: Scale, value: number | null | undefined): string {
  return readScale(scale, value)?.color ?? "#9aa5ad";
}

/** Legend entries for the chosen scale. */
export function scaleLegend(scale: Scale): { label: string; upTo: string; color: string }[] {
  if (scale === "in") return INDIA_BANDS.map((b) => ({ label: b.label, upTo: b.max === 500 ? "401+" : String(b.max), color: b.color }));
  return AQI_BANDS.map((b) => ({ label: b.label, upTo: b.max === 500 ? "301+" : String(b.max), color: b.color }));
}

export const SCALE_NAME: Record<Scale, string> = { in: "Indian AQI", us: "US AQI" };

/** Dark or white text, whichever reads better on a background colour. */
export function inkOn(hex: string): string {
  const n = parseInt(hex.replace("#", ""), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  return 0.299 * r + 0.587 * g + 0.114 * b > 150 ? "#142230" : "#ffffff";
}
