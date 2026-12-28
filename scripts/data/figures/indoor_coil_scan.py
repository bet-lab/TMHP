"""COP bias of the Daikin units against the indoor conductance, from half to ten times the default."""

from __future__ import annotations

from typing import Any

import pandas as pd

from scripts.data._common import REPO_ROOT, rounded

SCAN = "validation/results/indoor_ua_wet_coil_once/conductance_scan_summary.csv"
INPUTS = (SCAN,)
#: Option of the switch and its rows of the scan.
UNITS = (
    ("All five", "all"),
    ("2.0 kW", "daikin_rxm20a"),
    ("2.5 kW", "daikin_rxm25a"),
    ("3.5 kW", "daikin_rxm35a"),
    ("4.2 kW", "daikin_rxm42a"),
    ("5.0 kW", "daikin_rxm50a"),
)
PATHS = (
    ("Cooling, wet coil", "wet", {"role": "water"}),
    ("Cooling, dry coil", "dry", {"role": "water", "dash": True}),
    ("Heating", "heat", {"role": "heat"}),
)
LARGEST = 10.0


def build() -> dict[str, Any]:
    scan = pd.read_csv(REPO_ROOT / SCAN)
    scan = scan[(scan.which == "scale") & (scan.scale <= LARGEST)].sort_values("scale")
    series, table = [], []
    for i, (_, slug) in enumerate(UNITS):
        for name, path, style in PATHS:
            rows = scan[(scan.slug == slug) & (scan.path == path)]
            series.append(
                {"name": name, "x": rows.scale.tolist(), "y": rounded(rows.cop_bias_pct, 3), "when": [i], **style}
            )
            if slug == "all":
                table += [
                    [name, *rounded([row.scale, row.cop_bias_pct, row.cop_MAPE_pct], 3)] for row in rows.itertuples()
                ]
    return {
        "x": {
            "name": "Indoor conductance",
            "title": "Indoor conductance, multiple of the default",
            "unit": "× the default",
            "digits": 1,
            "log": True,
            "domain": [0.5, LARGEST],
            "ticks": [0.5, 1, 2, 5, 10],
        },
        "at": 1.0,
        "choices": [{"name": "Unit", "options": [option for option, _ in UNITS]}],
        "marks": [{"at": 1.0, "label": "Default"}],
        "panels": [
            {
                "name": "COP bias",
                "unit": "%",
                "digits": 1,
                "height": 250,
                "domain": [-35, 20],
                "ticks": [-30, -20, -10, 0, 10, 20],
                "limits": [{"value": 0, "label": "Catalogue"}],
            }
        ],
        "series": series,
        "table": {
            "title": "All five units: bias and mean absolute error",
            "columns": ["Path", "Conductance, × default", "COP bias [%]", "COP MAPE [%]"],
            "digits": [0, 1, 1, 1],
            "rows": table,
        },
    }
