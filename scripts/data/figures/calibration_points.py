"""Model COP against the catalogue before and after calibration, for the units whose scale the rule adopted."""

from __future__ import annotations

import csv
import json
from typing import Any

from scripts.data._common import REPO_ROOT, rounded

RESULTS = "validation/results/calibration"
#: The adopted units: record, name in the switch.
UNITS = (
    ("panasonic_wh_mxc09j3e8", "R32, 9 kW"),
    ("panasonic_wh_uq09he8", "R410A, 9 kW"),
    ("panasonic_wh_uq16he8", "R410A, 16 kW"),
    ("panasonic_wh_wxg16me8", "R290, 16 kW"),
)
INPUTS = (f"{RESULTS}/summary.csv", *(f"{RESULTS}/{unit}.json" for unit, _ in UNITS))


def build() -> dict[str, Any]:
    with (REPO_ROOT / RESULTS / "summary.csv").open(encoding="utf-8", newline="") as file:
        summary = {row["slug"]: row for row in csv.DictReader(file)}
    adopted = {slug for slug, row in summary.items() if row["adopted_stage"] != "default"}
    if adopted != {unit for unit, _ in UNITS}:
        raise ValueError(f"the rule adopts a scale for {sorted(adopted)}")
    series, rows = [], []
    for option, (unit, name) in enumerate(UNITS):
        points = json.loads((REPO_ROOT / RESULTS / f"{unit}.json").read_text(encoding="utf-8"))["points"]
        fitted = [i for i, used in enumerate(points["fitted"]) if used]
        deviation = {
            column: rounded([100 * (points[column][i] / points["cop"][i] - 1) for i in fitted], 1)
            for column in ("cop_default", "cop_cal")
        }
        # The reading of a point names the same catalogue row in the other run.
        for label, role, column, other in (
            ("Default", "context", "cop_default", "cop_cal"),
            ("Calibrated", "ink", "cop_cal", "cop_default"),
        ):
            series.append(
                {
                    "name": label,
                    "role": role,
                    "draw": "dots",
                    "when": [option],
                    "x": [points["cop"][i] for i in fitted],
                    "y": deviation[column],
                    "text": [
                        f"{points['T0'][i]:g} °C outdoors, {points['T_w_out'][i]:g} °C water; "
                        f"{'default' if other == 'cop_default' else 'calibrated'} {value:.1f} %".replace("-", "−")
                        for i, value in zip(fitted, deviation[other], strict=True)
                    ],
                }
            )
        row = summary[unit]
        rows.append(
            [
                f"{row['unit']}, {name}",
                *(round(float(row[key]), 1) for key in ("default_mape_pct", "cal_mape_pct")),
                *(round(float(row[key]), 1) + 0.0 for key in ("default_bias_pct", "cal_bias_pct")),
            ]
        )
    return {
        "x": {"name": "Catalogue COP", "digits": 2},
        "panels": [
            {
                "name": "Model COP above or below the catalogue",
                "unit": "%",
                "digits": 1,
                "limits": [{"value": 0, "label": "Catalogue"}],
            }
        ],
        "choices": [{"name": "Unit", "options": [name for _, name in UNITS]}],
        "series": series,
        "table": {
            "title": "Mean deviation of each unit",
            "columns": [
                "Unit",
                "Mean absolute, default [%]",
                "Mean absolute, calibrated [%]",
                "Mean, default [%]",
                "Mean, calibrated [%]",
            ],
            "digits": [None, 1, 1, 1, 1],
            "rows": rows,
        },
    }
