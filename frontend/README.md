# Causal Air Apportionment: web app

Next.js 15 + React 19 + TypeScript frontend for the FastAPI backend in `../backend`.

## Run

```bat
REM from the project root, starts backend and web app together
start.bat
REM or, with no internet (serves recorded data only)
start.bat offline
```

Manual start:

```bat
REM terminal 1, project root
.venv\Scripts\activate
python -m uvicorn backend.api:app --port 8000

REM terminal 2
cd frontend
npm install
npm run dev        REM http://localhost:3000, hot reload while editing
```

`NEXT_PUBLIC_API_URL` (see `.env.example`) points the app at the backend; it defaults to `http://localhost:8000`.
After changing frontend code, delete `frontend/.next` (or run `npm run build`) so `start.bat` serves the new build.

## Pages

| Route | What it shows |
|---|---|
| `/` Explorer | Live PM₂.₅ with a particle field whose density follows concentration and colour follows source shares; AQI; source screening; pollutants vs WHO guidelines; satellite fires; map |
| `/history` | Hourly PM₂.₅/PM₁₀ chart with hover, daily AQI calendar, time-of-day profile, CSV export |
| `/analysis` | Interactive causal graph, the three DML steps, blocked cross-fitting, synthetic recovery results, Fresno real-data check |
| `/scenarios` | Policy presets and sliders that cut a source and show the resulting PM₂.₅ and AQI |
| `/method` | Pipeline, system architecture, screening formulas, limitations, tech stack |

## Structure

```
src/app/            one folder per page (App Router)
src/components/     charts (LineChart, RecoveryPlot), CausalGraph, ParticleField, MapView, LocationPicker…
src/lib/            API client and types, AQI scale, source definitions, location state
```

No UI framework: design tokens live in `src/app/globals.css` (light and dark themes), components use CSS modules. Charts are hand-written SVG. Fonts are bundled locally, so the app works offline.
