"""The largest fan step catalogues print against the capacity, and the law each default airflow follows."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd

from scripts.data._common import REPO_ROOT, rounded

MEASUREMENTS = "validation/default_inputs/fan_airflow/measurements.csv"
INPUTS = (MEASUREMENTS,)
LAWS = REPO_ROOT / "src/tmhp/data/fan_airflow_regression.json"

#: Option of the switch, and the key in the packaged archive.
INPUT_OF = (
    ("ASHP outdoor", "airflow|cooling|outdoor|single_split"),
    ("ASHP indoor, wall", "airflow|cooling|indoor|wall_mounted"),
    ("GSHP indoor", "airflow|cooling|indoor|water_to_air"),
    ("ASHPB outdoor", "airflow|heating|outdoor|air_to_water"),
)


def airflow(law: dict[str, Any], capacity_kw: float) -> float:
    """The airflow [m³/s] a packaged law gives."""
    if law["kind"] == "power":
        return float(law["a"] * capacity_kw ** law["b"])
    return float(law["a"] * capacity_kw + law.get("b", 0.0))


def build() -> dict[str, Any]:
    strata = json.loads(LAWS.read_text(encoding="utf-8"))["strata"]
    units = pd.read_csv(REPO_ROOT / MEASUREMENTS)
    units = units[units["eligible"]]
    series: list[dict[str, Any]] = []
    table = []
    for option, (name, key) in enumerate(INPUT_OF):
        entry = strata[key]
        mine = units[units["stratum"] == key].sort_values(["capacity_kW", "value"])
        low, high = (value / 1000 for value in entry["capacity_range_W"])
        places = sorted({8.0, *(low * (high / low) ** (i / 24) for i in range(25))})
        series += [
            {
                "name": "Catalogue unit",
                "role": "context",
                "draw": "dots",
                "when": [option],
                "x": rounded(mine["capacity_kW"], 2),
                "y": rounded(mine["value"], 3),
                "text": mine["manufacturer"].tolist(),
            },
            {
                "name": "Default",
                "role": "ink",
                "when": [option],
                "x": rounded(places, 3),
                "y": rounded([airflow(entry["selected_law"], place) for place in places], 4),
            },
        ]
        table.append(
            [
                name,
                entry["n"],
                round(low, 1),
                round(high, 1),
                *(round(airflow(entry["selected_law"], kw), 3) if low <= kw <= high else None for kw in (3.5, 8, 15)),
                round(entry["nested_family_cv"]["MAPE_pct"], 1),
            ]
        )
    return {
        "x": {
            "name": "Rated capacity",
            "unit": "kW",
            "digits": 1,
            "log": True,
            "domain": [1.4, 24],
            "ticks": [2, 3, 5, 10, 20],
        },
        "at": 8,
        "choices": [{"name": "Default airflow of", "options": [name for name, _ in INPUT_OF]}],
        "panels": [
            {
                "name": "Largest airflow",
                "unit": "m³/s",
                "digits": 2,
                "log": True,
                "height": 280,
                "domain": [0.09, 2.3],
                "ticks": [0.1, 0.2, 0.5, 1, 2],
            }
        ],
        "series": series,
        "table": {
            "title": "What each law rests on, and the airflow [m³/s] it gives inside its data",
            "columns": ["Fan", "Units", "From [kW]", "To [kW]", "3.5 kW", "8 kW", "15 kW", "Error [%]"],
            "digits": [0, 0, 1, 1, 3, 3, 3, 1],
            "rows": table,
        },
    }
