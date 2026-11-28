@echo off
REM Starts the Causal Air Apportionment backend (FastAPI) and web app (Next.js).
REM   start.bat           live data, falls back to recorded data when offline
REM   start.bat offline   recorded data only (safe for presentations without internet)
setlocal
cd /d "%~dp0"

set "CAA_DATA_MODE=live"
if /I "%~1"=="offline" set "CAA_DATA_MODE=offline"

where node >nul 2>nul
if errorlevel 1 (
  echo Node.js was not found. Install Node.js 20 or newer from https://nodejs.org and run this again.
  pause
  exit /b 1
)

set "ACTIVATE="
if exist ".venv\Scripts\activate.bat" set "ACTIVATE=call .venv\Scripts\activate.bat &&"

if not exist "data\demo\snapshots.json" (
  echo Preparing recorded demo data...
  %ACTIVATE% python scripts\record_demo_data.py
)

REM Stop an earlier run so the new build is the one that serves the site.
powershell -NoProfile -Command "foreach ($p in 3000,8000) { Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue } }"

echo Starting backend on http://localhost:8000 (data mode: %CAA_DATA_MODE%)
start "CAA backend" cmd /k "%ACTIVATE% set CAA_DATA_MODE=%CAA_DATA_MODE% && python -m uvicorn backend.api:app --port 8000 --reload --reload-dir backend --reload-dir src"

pushd frontend
if not exist "node_modules" (
  echo Installing web app dependencies, first run only...
  call npm install --no-audit --no-fund
)
set "NEEDS_BUILD=0"
if not exist ".next\BUILD_ID" set "NEEDS_BUILD=1"
if "%NEEDS_BUILD%"=="0" (
  powershell -NoProfile -Command "$b=(Get-Item '.next\BUILD_ID').LastWriteTime; $n=(Get-ChildItem src,package.json,next.config.ts -Recurse -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1).LastWriteTime; if ($n -gt $b) { exit 1 } else { exit 0 }"
  if errorlevel 1 set "NEEDS_BUILD=1"
)
if "%NEEDS_BUILD%"=="1" (
  echo Building the web app...
  call npm run build
)
echo Starting web app on http://localhost:3000
start "CAA web app" cmd /k "npm start"
popd

timeout /t 6 /nobreak >nul
start "" http://localhost:3000
endlocal
