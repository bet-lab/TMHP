"""The Daikin units with the dry and the wet indoor coil: sensible heat ratio and COP bias, by the size of the unit."""

from __future__ import annotations

from typing import Any

import pandas as pd

from scripts.data._common import REPO_ROOT, rounded

UNITS = "validation/results/wet_coil_shr_once/shr_by_unit.csv"
SIZES = "validation/results/summary.csv"
INPUTS = (UNITS, SIZES)


def by_unit() -> pd.DataFrame:
    units = pd.read_csv(REPO_ROOT / UNITS)
    return units.merge(pd.read_csv(REPO_ROOT / SIZES)[["slug", "nominal_kW"]], on="slug").sort_values("nominal_kW")


def build() -> dict[str, Any]:
    units = by_unit()
    size = units.nominal_kW.tolist()

    def line(name: str, role: str, panel: int, values: pd.Series, **more: Any) -> dict[str, Any]:
        return {"name": name, "role": role, "panel": panel, "x": size, "y": rounded(values, 3), **more}

    return {
        "x": {"name": "Rated capacity", "unit": "kW", "digits": 1, "domain": [1.8, 5.2], "ticks": size},
        "at": 5.0,
        "panels": [
            {"name": "Sensible heat ratio", "digits": 2, "height": 170, "domain": [0.6, 1], "ticks": [0.6, 0.8, 1]},
            {
                "name": "COP bias",
                "unit": "%",
                "digits": 1,
                "height": 200,
                "domain": [-22, 20],
                "ticks": [-20, -10, 0, 10, 20],
                "limits": [{"value": 0, "label": "Catalogue", "left": True}],
            },
        ],
        "series": [
            line("Catalogue", "context", 0, units.shr_catalog),
            line("Wet coil", "ink", 0, units.shr_model_wet),
            line("Dry coil", "context", 1, units.cop_bias_pct_dry, dash=True),
            line("Wet coil", "ink", 1, units.cop_bias_pct_wet),
        ],
        "table": {
            "title": "The five units",
            "columns": [
                "Unit",
                "Rated [kW]",
                "Points",
                "Ratio, catalogue",
                "Ratio, wet coil",
                "COP bias, dry [%]",
                "COP bias, wet [%]",
            ],
            "digits": [0, 1, 0, 2, 2, 1, 1],
            "rows": [
                [
                    u.unit,
                    u.nominal_kW,
                    u.points,
                    *rounded([u.shr_catalog, u.shr_model_wet, u.cop_bias_pct_dry, u.cop_bias_pct_wet], 3),
                ]
                for u in units.itertuples()
            ],
        },
    }
