"""How far apart fluid and refrigerant stand at the outlet of each kind of exchanger, over the units measured."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd

from scripts.data._common import REPO_ROOT

MEASUREMENTS = "validation/default_inputs/hx_approach/measurements.csv"
INPUTS = (MEASUREMENTS,)
LAWS = REPO_ROOT / "src/tmhp/data/hx_approach_regression.json"

#: Name on the page, what a model uses it for, and the key in the packaged archive.
EXCHANGERS = (
    ("Outdoor coil, condensing", "ASHP in cooling", "outdoor_coil|fin_tube|condensing"),
    ("Outdoor coil, evaporating", "ASHP in heating, ASHPB", "outdoor_coil|fin_tube|evaporating"),
    ("Indoor coil of a GSHP", "GSHP, both modes", "indoor_coil|water_to_air|fin_tube|condensing"),
    ("Coaxial exchanger, condensing", "GSHP in cooling", "liquid_source_hx|water_to_air|coaxial|condensing"),
    (
        "Coaxial exchanger, evaporating",
        "GSHP in heating, GSHPB, WSHPB",
        "liquid_source_hx|water_to_air|coaxial|evaporating",
    ),
    ("Plate condenser", "ASHPB, GSHPB, WSHPB", "water_condenser|bphe|condensing"),
)


def build() -> dict[str, Any]:
    strata = json.loads(LAWS.read_text(encoding="utf-8"))["strata"]
    units = pd.read_csv(REPO_ROOT / MEASUREMENTS)
    units = units[units["eligible"]]
    rows, table = [], []
    for name, use, key in EXCHANGERS:
        entry = strata[key]
        low, middle, high = entry["band_p10_p50_p90"]["leave_K"]
        rows.append(
            {
                "name": name,
                "text": f"{middle:.2f} K",
                "segments": [{"from": round(low, 3), "to": round(high, 3), "role": "ink"}],
                "marks": [{"at": round(middle, 3), "kind": "tick"}],
            }
        )
        plain = float(units.loc[units["stratum"] == key, "leave_K"].median())
        table.append([name, use, entry["n"], round(low, 2), round(middle, 2), round(high, 2), round(plain, 2)])
    return {
        "x": {"name": "Leaving approach", "unit": "K", "domain": [0, 7], "ticks": list(range(8))},
        "left": 245,
        "right": 64,
        "keys": [
            {"mark": "fill", "role": "ink", "label": "Middle 80 % of the points"},
            {"mark": "tick", "role": "ink", "label": "Median, the default"},
        ],
        "rows": rows,
        "table": {
            "title": "Leaving approach [K], each product line counted once",
            "columns": ["Exchanger", "Used by", "Points", "10 % below", "Median", "90 % below", "Median of all points"],
            "digits": [0, 0, 0, 2, 2, 2, 2],
            "rows": table,
        },
    }
