"""COP bias of the ASHPB units against the outdoor temperature, with the mean and the mean without the frost adjustment."""

from __future__ import annotations

from typing import Any

import pandas as pd

from scripts.data._common import REPO_ROOT
from scripts.data.figures.parity_ashp import committed, dots, files_of, mean_line, table_rows, without_frost

UNITS = tuple(
    sorted(p.stem for p in (REPO_ROOT / "validation/catalogs").glob("*.yaml") if p.stem.startswith(("pan", "sam")))
)
INPUTS = (*files_of(UNITS), "scripts/data/figures/parity_ashp.py")
#: Nearly all the units are rated at these outdoor temperatures [°C]; the others hold two or three points of one unit.
SHARED = (-15.0, -7.0, 2.0, 7.0, 25.0)
#: The compressor's injection circuit, as an option of the switch.
GROUPS = ("All units", "No injection", "Injection")


def group(rows: pd.DataFrame, name: str) -> pd.DataFrame:
    injected = rows.injection.fillna("none") != "none"
    return {"All units": rows, "No injection": rows[~injected], "Injection": rows[injected]}[name]


def build() -> dict[str, Any]:
    points, frost_free = committed(UNITS), without_frost(UNITS)
    series: list[dict[str, Any]] = []
    for i, name in enumerate(GROUPS):
        rows, bare = group(points, name), group(frost_free, name)
        shared, bare = rows[rows.t_source_C.isin(SHARED)], bare[bare.t_source_C.isin(SHARED)]
        series += [
            dots(rows, name="Catalogue point", role="context", when=[i]),
            mean_line(shared, name="Mean", role="ink", when=[i]),
            mean_line(bare, name="Mean, no frost", role="ink", dash=True, when=[i]),
        ]
    return {
        "x": {"name": "Outdoor air", "unit": "°C", "digits": 0, "domain": [-17, 36], "ticks": [-15, -7, 2, 7, 16, 25]},
        "at": 2,
        "choices": [{"name": "Compressor", "options": list(GROUPS)}],
        "panels": [
            {
                "name": "COP bias",
                "unit": "%",
                "digits": 1,
                "height": 280,
                "domain": [-20, 30],
                "ticks": [-20, -10, 0, 10, 20, 30],
                "limits": [{"value": 0, "label": "Catalogue"}],
            }
        ],
        "series": series,
        "table": {
            "title": "Bias by outdoor temperature",
            "columns": ["Units", "Outdoor air [°C]", "Points", "10th percentile [%]", "Mean [%]", "90th [%]"],
            "digits": [0, 0, 0, 1, 1, 1],
            "rows": [row for name in GROUPS for row in table_rows(group(points, name), name)],
        },
    }
