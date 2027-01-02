"""COP of one catalogue unit against ``k_ov``: computed from the cycle at 1, and of full cycles."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from validation.calibration.method import from_one_cycle

from scripts.data._common import REPO_ROOT, rounded

COPS = "validation/results/calibration_method/cop_by_k_ov.csv"
INPUTS = (COPS,)
UNIT = "panasonic_wh_mxc09j3e8"
#: Row of the catalogue, outdoor air [°C] and role of its curve; the water leaves at 45 °C in all three.
ROWS = ((1, -7, "step-1"), (3, 7, "step-3"), (4, 25, "step-5"))
#: Full cycles drawn, where the row has a result.
FULL = (0.5, 0.7, 1.0, 1.3, 1.6, 2.0)


def build() -> dict[str, Any]:
    """The payload of the chart (see ``xy-chart.js``)."""
    cops = pd.read_csv(REPO_ROOT / COPS).set_index(["slug", "row"]).loc[UNIT].loc[[row for row, _, _ in ROWS]]
    grid = np.arange(50, 201, 5) / 100
    drawn, computed = (from_one_cycle(cops, k_ov) for k_ov in (grid, np.array(FULL)))
    full = cops[[f"{k:g}" for k in FULL]].to_numpy(float)
    off = np.round(100.0 * (computed / full - 1.0), 2) + 0.0
    curves, table = [], []
    dots: dict[str, list[Any]] = {"x": [], "y": [], "text": []}
    for i, (_, outdoor, role) in enumerate(ROWS):
        name = f"{outdoor} °C".replace("-", "−")
        curves.append({"name": name, "role": role, "label": True, "x": rounded(grid, 2), "y": rounded(drawn[i], 3)})
        for k_ov, cop, curve, gap in zip(FULL, full[i], computed[i], off[i].tolist(), strict=True):
            if np.isfinite(cop):
                dots["x"].append(k_ov)
                dots["y"].append(round(cop, 3))
                dots["text"].append(f"{name}, curve {gap:+.2f} %".replace("-", "−"))
                table.append([name, k_ov, round(cop, 3), round(curve, 3), gap])
    return {
        "x": {"name": "k_ov", "digits": 2, "domain": [0.45, 2.05], "ticks": [0.5, 1, 1.5, 2]},
        "at": 1,
        "right": 58,
        "panels": [{"name": "COP, outdoor air", "digits": 2, "height": 280, "zero": True}],
        "series": [*curves, {"name": "Full cycle", "role": "ink", "draw": "dots", **dots}],
        "table": {
            "title": "The full cycle and the curve from the cycle at 1",
            "columns": ["Outdoor air", "k_ov", "COP, full cycle", "COP, curve", "Curve above or below [%]"],
            "digits": [None, 1, 3, 3, 2],
            "rows": table,
        },
    }
