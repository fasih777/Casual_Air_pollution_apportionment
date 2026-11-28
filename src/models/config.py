"""Load the single estimator configuration (config/caa.yaml)."""

from __future__ import annotations

import copy
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import yaml

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "caa.yaml"


@lru_cache(maxsize=4)
def _load(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_config(path: Optional[str | Path] = None) -> dict[str, Any]:
    """The configuration as a fresh dict (safe to modify)."""
    return copy.deepcopy(_load(str(path or DEFAULT_PATH)))


def treatment_names(cfg: Optional[dict[str, Any]] = None) -> list[str]:
    return list((cfg or load_config())["treatments"])
