"""The frost multipliers over the outdoor temperature by width of the frost-point band, from the committed study."""

from __future__ import annotations

import csv
from typing import Any

from scripts.data._common import REPO_ROOT, rounded

INPUTS = ("validation/results/frost_band_sensitivity/multipliers.csv",)
HUMIDITIES = (0.6, 0.7, 0.85, 1.0)
#: Band label of the study -> name, role and dash of its curve. No band is the default of the model.
BANDS = {
    "none": ("No band (default)", "context", False),
    "0": ("0 K", "step-1", True),
    "3": ("3 K", "step-3", False),
    "6": ("6 K", "step-5", False),
}
QUANTITIES = (("cop_multiplier", "COP"), ("capacity_multiplier", "Capacity"))


def build() -> dict[str, Any]:
    with (REPO_ROOT / INPUTS[0]).open(newline="") as file:
        study = list(csv.DictReader(file))
    multiplier = {(row["band"], float(row["T_out_C"]), round(float(row["RH"]), 2)): row for row in study}
    series = []
    for i, humidity in enumerate(HUMIDITIES):
        for k, (column, _) in enumerate(QUANTITIES):
            for band, (name, role, dash) in BANDS.items():
                curve = sorted(
                    (float(row["T_out_C"]), float(row[column]))
                    for row in study
                    if row["band"] == band and abs(float(row["RH"]) - humidity) < 1e-9
                )
                series.append(
                    {
                        **{"name": name, "role": role, "panel": k, "when": [k, i], **({"dash": True} if dash else {})},
                        **{"x": [T for T, _ in curve], "y": rounded((value for _, value in curve), 3)},
                    }
                )
    return {
        "x": {"name": "Outdoor air", "unit": "°C", "digits": 0, "domain": [-30, 5], "at": -15},
        "choices": [
            {"name": "Multiplier", "options": [name for _, name in QUANTITIES]},
            {"name": "Outdoor humidity", "options": [f"{100 * value:.0f} %" for value in HUMIDITIES], "at": 1},
        ],
        "panels": [
            {
                **{"name": f"{name} multiplier", "unit": "", "digits": 3, "height": 240},
                **{"domain": [0.74, 1.01], "when": [k, None]},
            }
            for k, (_, name) in enumerate(QUANTITIES)
        ],
        "series": series,
        "table": {
            "title": "The COP multiplier at some outdoor temperatures",
            "columns": ["Humidity", "Outdoor air [°C]", *(name for name, _, _ in BANDS.values())],
            "digits": [None, 0, 3, 3, 3, 3],
            "rows": [
                [
                    f"{100 * humidity:.0f} %",
                    T,
                    *(round(float(multiplier[band, T, humidity]["cop_multiplier"]), 3) for band in BANDS),
                ]
                for humidity in HUMIDITIES
                for T in (-5.0, -15.0, -25.0)
            ],
        },
    }
