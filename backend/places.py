"""Instant place search over a built-in directory, plus live CPCB stations.

The directory (data/places/places.json, built by scripts/build_places.js) holds
every Indian city and town with at least 1,000 people and world cities with at
least 150,000. Search runs in memory, so results come back in milliseconds and
work offline. Matching ignores case and accents, understands old names
(Bangalore, Bombay, Gurgaon), tolerates one typo, and ranks bigger and nearer
places higher.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

PLACES_PATH = Path("data/places/places.json")


def norm(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9 ]+", " ", text.lower()).strip()


def _edit_distance_le1(a: str, b: str) -> bool:
    """True when a and b differ by at most one insertion, deletion or substitution."""
    if abs(len(a) - len(b)) > 1:
        return False
    i = j = edits = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
            continue
        edits += 1
        if edits > 1:
            return False
        if len(a) > len(b):
            i += 1
        elif len(b) > len(a):
            j += 1
        else:
            i += 1
            j += 1
    return edits + (len(a) - i) + (len(b) - j) <= 1


@lru_cache(maxsize=1)
def _directory() -> list[dict[str, Any]]:
    if not PLACES_PATH.exists():
        return []
    raw = json.loads(PLACES_PATH.read_text(encoding="utf-8"))["places"]
    out = []
    for p in raw:
        keys = [norm(p["n"])] + [norm(a) for a in p.get("a", [])]
        out.append({**p, "_keys": [k for k in dict.fromkeys(keys) if k]})
    return out


def _score(q: str, keys: list[str]) -> float:
    """Best text-match score of query q against a place's names (0 = no match)."""
    best = 0.0
    for i, k in enumerate(keys):
        alias_penalty = 0 if i == 0 else 4
        if k == q:
            s = 100
        elif k.startswith(q):
            s = 85 - min(len(k) - len(q), 15) * 0.5
        elif any(w.startswith(q) for w in k.split()):
            s = 70
        elif len(q) >= 3 and q in k:
            s = 50
        elif len(q) >= 4 and (_edit_distance_le1(q, k[: len(q)]) or _edit_distance_le1(q, k)):
            s = 45  # one typo
        else:
            s = 0
        best = max(best, s - alias_penalty if s else 0)
    return best


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


def search(query: str, limit: int = 8, near: Optional[tuple[float, float]] = None,
           stations: Optional[list[dict[str, Any]]] = None) -> list[dict[str, Any]]:
    q = norm(query)
    if len(q) < 1:
        return []
    # Multi-word queries like "somajiguda hyderabad": match the first word, require the rest in the context.
    first, rest = (q.split(" ", 1) + [""])[:2]
    scored: list[tuple[float, dict[str, Any]]] = []

    for p in _directory():
        text = _score(q, p["_keys"])
        if not text and rest:
            text = _score(first, p["_keys"])
            if text and rest not in norm(f"{p.get('s', '')} {p.get('c', '')}"):
                text = 0
        if not text:
            continue
        rank = text + 4 * math.log10(max(p["p"], 1000)) + (12 if p["cc"] == "IN" else 0)
        if near:
            d = _haversine_km(near[0], near[1], p["lat"], p["lon"])
            rank += max(0.0, 8 - d / 100)
        scored.append((rank, {
            "match": text,
            "label": p["n"],
            "context": ", ".join(x for x in (p.get("s"), p.get("c")) if x),
            "latitude": p["lat"], "longitude": p["lon"],
            "kind": "city" if p["p"] >= 100000 else "town",
            "population": p["p"],
        }))

    for st in stations or []:
        name = st["station"]
        short = re.sub(r"\s*-\s*[A-Z][A-Za-z.&]*\s*$", "", name)  # drop the agency suffix, e.g. " - TSPCB"
        text = _score(q, [norm(short), norm(name)])
        if not text and rest:
            text = _score(first, [norm(short)])
            if text and rest not in norm(f"{st.get('city', '')} {st.get('state', '')}"):
                text = 0
        if not text:
            continue
        rank = text + 18  # a station is as relevant as a mid-size town
        if near:
            rank += max(0.0, 8 - _haversine_km(near[0], near[1], st["latitude"], st["longitude"]) / 100)
        scored.append((rank, {
            "match": text,
            "label": short.split(",")[0].strip(),
            "context": ", ".join(x for x in (st.get("city"), st.get("state")) if x) + " · CPCB monitoring station",
            "latitude": st["latitude"], "longitude": st["longitude"],
            "kind": "station", "india_aqi": st.get("india_aqi"),
        }))

    scored.sort(key=lambda x: -x[0])
    # When something matches well, drop weak typo/substring guesses that only add noise.
    if scored and max(item["match"] for _, item in scored) >= 75:
        scored = [x for x in scored if x[1]["match"] >= 60]
    results, seen = [], set()
    for _, item in scored:
        key = (item["label"].lower(), round(item["latitude"], 1), round(item["longitude"], 1))
        if key in seen:
            continue
        seen.add(key)
        results.append(item)
        if len(results) >= limit:
            break
    return results
