"""The indoor conductance that the published sensible heat ratios imply, against the default rule, by the size of the unit."""

from __future__ import annotations

from typing import Any

import pandas as pd

from scripts.data._common import REPO_ROOT, rounded

UNITS = "validation/results/indoor_ua_wet_coil_once/ua_by_unit.csv"
INPUTS = (UNITS,)


def build() -> dict[str, Any]:
    units = pd.read_csv(REPO_ROOT / UNITS).sort_values("nominal_kW")
    size = units.nominal_kW.tolist()
    return {
        "x": {"name": "Rated capacity", "unit": "kW", "digits": 1, "domain": [1.8, 5.2], "ticks": size},
        "at": 5.0,
        "right": 78,
        "panels": [
            {"name": "Indoor conductance", "unit": "W/K", "digits": 0, "height": 200, "domain": [0, 900]},
        ],
        "series": [
            {
                "name": "Default",
                "role": "context",
                "x": size,
                "y": rounded(units.UA_shipped_W_K, 1),
                "dash": True,
                "label": True,
            },
            {
                "name": "Catalogue",
                "role": "ink",
                "x": size,
                "y": rounded(units.UA_W_K, 1),
                "label": True,
            },
        ],
        "table": {
            "title": "The spread within each unit",
            "columns": [
                "Unit",
                "Rated [kW]",
                "Rows solved",
                "Least [W/K]",
                "Median [W/K]",
                "Most [W/K]",
                "Default [W/K]",
            ],
            "digits": [0, 1, 0, 0, 0, 0, 0],
            "rows": [
                [
                    u.unit,
                    u.nominal_kW,
                    u.rows_solved,
                    *rounded([u.UA_min_W_K, u.UA_W_K, u.UA_max_W_K, u.UA_shipped_W_K], 1),
                ]
                for u in units.itertuples()
            ],
        },
    }
