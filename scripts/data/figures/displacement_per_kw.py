"""Displacement a compressor needs per kilowatt with each refrigerant: the default, and the compressors behind it."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd

from scripts.data._common import REPO_ROOT
from tmhp.default_inputs import DEFAULT_DISPLACEMENT_BASIS, estimate_displacement

MEASUREMENTS = "validation/default_inputs/compressor_displacement/measurements.csv"
INPUTS = (MEASUREMENTS,)
LAWS = REPO_ROOT / "src/tmhp/data/compressor_displacement_regression.json"

REFRIGERANTS = ("R32", "R410A", "R290", "R134a")


def build() -> dict[str, Any]:
    basis = json.loads(LAWS.read_text(encoding="utf-8"))["bases"][DEFAULT_DISPLACEMENT_BASIS]
    units = pd.read_csv(REPO_ROOT / MEASUREMENTS)
    units = units[units["eligible"] & (units["basis"] == DEFAULT_DISPLACEMENT_BASIS)]
    rows, table = [], []
    for refrigerant in REFRIGERANTS:
        default = estimate_displacement(8000.0, refrigerant).value * 1e6 / 8
        mine = units[units["refrigerant_normalized"] == refrigerant]
        # A compressor's displacement at the rating point of the default: the point enters through the refrigerant
        # alone, so what tells two compressors apart is the product of volumetric efficiency and speed.
        spread = default * basis["eta_vol_rps"] / mine["eta_vol_rps"]
        row: dict[str, Any] = {
            "name": refrigerant,
            "text": f"{default:.2f} cm³/rev",
            "marks": [{"at": round(default, 3), "kind": "tick"}],
        }
        if len(mine):
            row["segments"] = [
                {"from": round(float(spread.min()), 3), "to": round(float(spread.max()), 3), "role": "ink"}
            ]
        rows.append(row)
        ends = [round(float(spread.min()), 2), round(float(spread.max()), 2)] if len(mine) else [None, None]
        table.append([refrigerant, round(default, 2), len(mine), *ends])
    return {
        "x": {"name": "Displacement per kilowatt", "unit": "cm³/rev", "domain": [0, 8], "ticks": list(range(9))},
        "left": 80,
        "right": 112,
        "keys": [
            {"mark": "fill", "role": "ink", "label": "Catalogue compressors, smallest to largest"},
            {"mark": "tick", "role": "ink", "label": "Default"},
        ],
        "rows": rows,
        "table": {
            "title": "Displacement per kilowatt of rated capacity [cm³/rev]",
            "columns": ["Refrigerant", "Default", "Compressors", "Smallest", "Largest"],
            "digits": [0, 2, 0, 2, 2],
            "rows": table,
        },
    }
