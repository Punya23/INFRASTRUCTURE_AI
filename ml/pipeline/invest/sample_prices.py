"""Simulated per-area prices (INR per sq ft) for a few demo cities -> web/fixtures/prices-sample/<city>.json.

INVENTED data: a base rate per city (config/prices_sample.yaml) scaled by the area's balanced score plus a
deterministic per-cell jitter. Every file says `simulated: true`, confidence 0 and names no real source
(invariants 1 and 4: provenance, explainable). Run: cd ml && uv run python -m pipeline.invest.sample_prices
"""

from __future__ import annotations

import gzip
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
CONFIG = ROOT / "config" / "prices_sample.yaml"
AREAS = ROOT / "web" / "fixtures" / "invest" / "areas"
OUT = ROOT / "web" / "fixtures" / "prices-sample"


def _unit(cell: str, salt: str) -> float:
    """Deterministic value in [-1, 1] from the cell id, so re-runs give identical files."""
    digest = hashlib.sha256(f"{salt}:{cell}".encode()).digest()
    return int.from_bytes(digest[:4], "big") / 2**31 - 1


def price(cell: str, score: float, base: dict[str, float], cfg: dict) -> tuple[int, int]:
    """(residential, commercial) INR/sq ft for one cell, rounded to the nearest 50."""
    scale = 1 + cfg["spread"] * (score - 50) / 50
    res = base["residential"] * scale * (1 + cfg["jitter"] * _unit(cell, "res"))
    com = base["commercial"] * scale * (1 + cfg["jitter"] * _unit(cell, "com"))
    com = max(com, res * cfg["commercial_ratio_floor"])
    return round(res / 50) * 50, round(com / 50) * 50


def build(city: str, cfg: dict, areas: dict, fetched_at: str) -> dict:
    base = cfg["cities"][city]
    cells = {}
    for f in areas["features"]:
        p = f["properties"]
        score = p["sc"]["balanced"]
        if not isinstance(score, (int, float)):
            continue  # fail closed: no score, no price
        cells[p["id"]] = list(price(p["id"], float(score), base, cfg))
    return {
        "city": city,
        "unit": "INR/sqft",
        "fields": ["residential", "commercial"],
        "simulated": True,
        "source": "simulated-sample",
        "source_ref": f"config/prices_sample.yaml#{city}",
        "fetched_at": fetched_at,
        "license": "none: invented demo values, not market data",
        "confidence": 0,
        "cells": cells,
    }


def main() -> None:
    cfg = yaml.safe_load(CONFIG.read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    for city in cfg["cities"]:
        areas = json.loads(gzip.decompress((AREAS / f"{city}.geojson.gz").read_bytes()))
        doc = build(city, cfg, areas, now)
        (OUT / f"{city}.json").write_text(json.dumps(doc, separators=(",", ":")))
        print(f"{city}: {len(doc['cells'])} cells")


if __name__ == "__main__":
    main()
