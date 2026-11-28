"""Download US EPA AirData bulk files and extract the validation sites (CAA plan, Phase 1).

Runs inside the FastAPI process (it has internet access on the user's machine):
    GET /api/v1/epa/download?start=true   start the job
    GET /api/v1/epa/download              progress

Pass 1  daily speciation (CSN) files: which sites have filter chemistry most days.
Pass 2  hourly NO2, SO2, CO, PM2.5, PM10: hourly completeness at those sites.
Pass 3  choose up to MAX_SITES sites in different states with the best joint completeness,
        and write data/epa/<site>_hourly.csv and data/epa/<site>_spec.csv.
The national zip files are deleted at the end; data/epa/selection.json records every
candidate's scores so the site choice is reproducible and transparent.
"""

from __future__ import annotations

import io
import json
import logging
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import requests

log = logging.getLogger(__name__)

BASE = "https://aqs.epa.gov/aqsweb/airdata/"
YEARS = [2016, 2017, 2018, 2019]
HOURLY = {"42602": "no2", "42401": "so2", "42101": "co", "88101": "pm25", "81102": "pm10"}
RAW = Path("data/raw/epa")
OUT = Path("data/epa")
MAX_SITES = 4
PARALLEL = 4                     # simultaneous downloads
MIN_SPEC_DAYS_PER_YEAR = 80      # CSN samples every third day: about 120 a year
MIN_YEARS_WITH_SPEC = 3
MIN_HOURLY_COVERAGE = 0.60       # each of the five hourly series, each year
SITE_COLS = ["State Code", "County Code", "Site Num"]

_state: dict[str, Any] = {"running": False, "phase": "idle", "file": None, "files_done": 0, "files_total": 0,
                          "mb_downloaded": 0.0, "sites": [], "error": None, "log": [], "started": None, "finished": None}
_lock = threading.Lock()


def _note(msg: str) -> None:
    log.info("epa: %s", msg)
    _state["log"] = (_state["log"] + [f"{datetime.now().strftime('%H:%M:%S')} {msg}"])[-40:]


def site_ids(df: pd.DataFrame) -> pd.Series:
    return (df["State Code"].astype(str).str.zfill(2) + "-" + df["County Code"].astype(str).str.zfill(3) + "-"
            + df["Site Num"].astype(str).str.zfill(4))


# ---------------------------------------------------------------------------
# Download
# ---------------------------------------------------------------------------
def _valid_zip(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as z:
            return len(z.namelist()) > 0
    except Exception:
        return False


def download(name: str, session: Any = requests) -> Path:
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / name
    if path.exists() and _valid_zip(path):
        return path
    part = path.with_suffix(".part")
    for attempt in range(3):
        try:
            with session.get(BASE + name, stream=True, timeout=(15, 120),
                             headers={"User-Agent": "CAA research (academic)"}) as r:
                r.raise_for_status()
                with part.open("wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
                        _state["bytes"] = _state.get("bytes", 0) + len(chunk)  # approximate under threads
                        _state["mb_downloaded"] = round(_state["bytes"] / 1e6, 1)
            part.replace(path)
            if _valid_zip(path):
                return path
        except Exception as error:
            _note(f"retry {name}: {str(error)[:80]}")
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"could not download {name}")


def chunks(path: Path, usecols: list[str], size: int = 500_000) -> Iterable[pd.DataFrame]:
    with zipfile.ZipFile(path) as z:
        member = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        with z.open(member) as raw:
            yield from pd.read_csv(io.TextIOWrapper(raw, encoding="latin-1"), usecols=usecols, dtype=str,
                                   chunksize=size, low_memory=False)


# ---------------------------------------------------------------------------
# Passes
# ---------------------------------------------------------------------------
def spec_days(paths: dict[int, Path]) -> pd.DataFrame:
    """Distinct speciation sample days per site and year, plus site metadata."""
    rows, meta = [], {}
    for year, path in paths.items():
        seen: dict[str, set] = {}
        for df in chunks(path, SITE_COLS + ["Date Local", "Local Site Name", "State Name", "City Name",
                                            "Latitude", "Longitude"]):
            df["site"] = site_ids(df)
            for site, dates in df.groupby("site")["Date Local"]:
                seen.setdefault(site, set()).update(dates)
            for r in df.drop_duplicates("site").to_dict("records"):
                meta.setdefault(r["site"], {"name": r["Local Site Name"], "state": r["State Name"], "city": r["City Name"],
                                            "latitude": float(r["Latitude"]), "longitude": float(r["Longitude"])})
        rows += [{"site": s, "year": year, "spec_days": len(d)} for s, d in seen.items()]
    out = pd.DataFrame(rows)
    out.attrs["meta"] = meta
    return out


def hourly_coverage(path: Path, sites: set[str]) -> dict[str, float]:
    hours: dict[str, set] = {}
    for df in chunks(path, SITE_COLS + ["Date Local", "Time Local"]):
        df["site"] = site_ids(df)
        df = df[df["site"].isin(sites)]
        for site, g in df.groupby("site"):
            hours.setdefault(site, set()).update(zip(g["Date Local"], g["Time Local"]))
    return {s: len(h) / 8760.0 for s, h in hours.items()}


def choose(spec: pd.DataFrame, cov: dict[tuple[str, str, int], float], meta: dict) -> tuple[list[str], list[dict]]:
    good_spec = spec[spec.spec_days >= MIN_SPEC_DAYS_PER_YEAR].groupby("site").year.nunique()
    table = []
    for site in good_spec[good_spec >= MIN_YEARS_WITH_SPEC].index:
        per = {f"{p}_{y}": cov.get((site, p, y), 0.0) for p in HOURLY.values() for y in YEARS}
        score = min(per.values())
        table.append({"site": site, **meta.get(site, {}), "score": round(score, 3),
                      "spec_days": int(spec[spec.site == site].spec_days.sum()),
                      **{k: round(v, 3) for k, v in per.items()}})
    table.sort(key=lambda r: (-r["score"], -r["spec_days"]))
    chosen, states = [], set()
    for r in table:
        if r["score"] < MIN_HOURLY_COVERAGE or r.get("state") in states:
            continue
        chosen.append(r["site"])
        states.add(r.get("state"))
        if len(chosen) == MAX_SITES:
            break
    return chosen, table


def extract(sites: list[str], spec_paths: dict[int, Path], hourly_paths: dict[tuple[str, int], Path]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    spec_parts: dict[str, list] = {s: [] for s in sites}
    for path in spec_paths.values():
        cols = SITE_COLS + ["Parameter Code", "Parameter Name", "POC", "Sample Duration", "Date Local",
                            "Units of Measure", "Arithmetic Mean", "Method Code", "Event Type"]
        for df in chunks(path, cols):
            df["site"] = site_ids(df)
            df = df[df["site"].isin(sites)]
            for s, g in df.groupby("site"):
                spec_parts[s].append(g.drop(columns=SITE_COLS))
    for s, parts in spec_parts.items():
        if parts:
            pd.concat(parts).to_csv(OUT / f"{s}_spec.csv", index=False)

    hourly_parts: dict[str, list] = {s: [] for s in sites}
    for (param, _), path in hourly_paths.items():
        for df in chunks(path, SITE_COLS + ["Date Local", "Time Local", "Sample Measurement", "POC"]):
            df["site"] = site_ids(df)
            df = df[df["site"].isin(sites)]
            if df.empty:
                continue
            df = df.assign(datetime=pd.to_datetime(df["Date Local"] + " " + df["Time Local"]),
                           value=pd.to_numeric(df["Sample Measurement"], errors="coerce"), param=param)
            for s, g in df.groupby("site"):
                hourly_parts[s].append(g[["datetime", "param", "value"]])
    for s, parts in hourly_parts.items():
        if parts:
            long = pd.concat(parts)
            wide = long.groupby(["datetime", "param"]).value.mean().unstack("param")  # mean over POCs
            wide.sort_index().to_csv(OUT / f"{s}_hourly.csv")


# ---------------------------------------------------------------------------
# Job
# ---------------------------------------------------------------------------
def _run(delete_zips: bool = True) -> None:
    try:
        names = [f"daily_SPEC_{y}.zip" for y in YEARS] + [f"hourly_{c}_{y}.zip" for c in HOURLY for y in YEARS]
        _state.update(phase="downloading", files_total=len(names), files_done=0)
        # EPA's server limits the speed of each connection, so fetch several files at once.
        from concurrent.futures import ThreadPoolExecutor

        def one(n: str) -> None:
            download(n)
            with _lock:
                _state["files_done"] += 1
            _note(f"have {n}")

        with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
            list(pool.map(one, names))
        spec_paths = {y: RAW / f"daily_SPEC_{y}.zip" for y in YEARS}
        hourly_paths = {(HOURLY[c], y): RAW / f"hourly_{c}_{y}.zip" for c in HOURLY for y in YEARS}

        _state.update(phase="scanning speciation", file=None)
        spec = spec_days(spec_paths)
        meta = spec.attrs["meta"]
        cand = set(spec[spec.spec_days >= MIN_SPEC_DAYS_PER_YEAR].site)
        _note(f"{len(cand)} sites with regular speciation")

        cov: dict[tuple[str, str, int], float] = {}
        for (param, year), path in hourly_paths.items():
            _state.update(phase=f"scanning hourly {param} {year}")
            for s, c in hourly_coverage(path, cand).items():
                cov[(s, param, year)] = c
        chosen, table = choose(spec, cov, meta)
        _state["sites"] = [{"site": s, **meta.get(s, {})} for s in chosen]
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "selection.json").write_text(json.dumps({
            "rule": {"years": YEARS, "min_spec_days_per_year": MIN_SPEC_DAYS_PER_YEAR,
                     "min_years_with_spec": MIN_YEARS_WITH_SPEC, "min_hourly_coverage": MIN_HOURLY_COVERAGE,
                     "one_site_per_state": True, "max_sites": MAX_SITES},
            "chosen": chosen, "candidates": table,
            "created": datetime.now(timezone.utc).isoformat()}, indent=1))
        _note(f"chosen: {chosen}")
        if not chosen:
            raise RuntimeError("no site met the completeness rule; see data/epa/selection.json")

        _state.update(phase="extracting chosen sites")
        extract(chosen, spec_paths, hourly_paths)
        if delete_zips:
            for p in RAW.glob("*.zip"):
                p.unlink(missing_ok=True)
            _note("deleted national zip files")
        _state.update(phase="done")
    except Exception as error:
        log.exception("EPA bulk job failed")
        _state.update(phase="failed", error=str(error)[:300])
    finally:
        _state.update(running=False, finished=datetime.now(timezone.utc).isoformat())


def start() -> dict[str, Any]:
    with _lock:
        if not _state["running"]:
            _state.update(running=True, phase="starting", error=None, files_done=0, mb_downloaded=0.0, bytes=0,
                          started=datetime.now(timezone.utc).isoformat(), finished=None, log=[])
            threading.Thread(target=_run, name="epa-bulk", daemon=True).start()
    return status()


def status() -> dict[str, Any]:
    return dict(_state)
