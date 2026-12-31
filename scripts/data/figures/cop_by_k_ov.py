"""COP of one catalogue unit against ``k_ov``: full cycles, and the curve the calibration puts through three of them."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from scripts.data._common import REPO_ROOT, rounded
from tmhp.compressor_calibration import START_VALUES, cop_curves, curve_cop

COPS = "validation/results/calibration_method/cop_by_k_ov.csv"
INPUTS = (COPS,)
UNIT = "panasonic_wh_mxc09j3e8"
#: Row of the catalogue, outdoor air [°C] and role of its curve; the water leaves at 45 °C in all three.
ROWS = ((1, -7, "step-1"), (3, 7, "step-3"), (4, 25, "step-5"))
#: Full cycles the curves do not use.
OTHERS = (0.5, 0.588235, 0.8, 1.2, 1.6, 2.0)


def build() -> dict[str, Any]:
    """The payload of the chart (see ``xy-chart.js``)."""
    cops = pd.read_csv(REPO_ROOT / COPS).set_index(["slug", "row"]).loc[UNIT]
    grid = np.geomspace(OTHERS[0], OTHERS[-1], 61)
    curves, table = [], []
    used: dict[str, list[Any]] = {"x": [], "y": [], "text": []}
    unused: dict[str, list[Any]] = {"x": [], "y": [], "text": []}
    for row, outdoor, role in ROWS:
        name = f"{outdoor} °C".replace("-", "−")

        def solved(values: tuple[float, ...], line: pd.Series = cops.loc[row]) -> np.ndarray:
            """The COPs of the full cycle at ``values`` of ``k_ov``."""
            return line[[f"{k:.6f}" for k in values]].to_numpy(float)

        curve = cop_curves(START_VALUES, solved(START_VALUES)[None, :])
        curves.append(
            {
                "name": name,
                "role": role,
                "label": True,
                "x": rounded(grid, 4),
                "y": rounded((curve_cop(curve, k)[0] for k in grid), 3),
            }
        )
        for dots, values in ((used, START_VALUES), (unused, OTHERS)):
            for k, cop in zip(values, solved(values), strict=True):
                read = float(curve_cop(curve, k)[0])
                off = round(100.0 * (read / cop - 1.0), 2) + 0.0
                dots["x"].append(round(k, 4))
                dots["y"].append(round(float(cop), 3))
                dots["text"].append(
                    f"{name}, on the curve" if dots is used else f"{name}, curve {off:+.2f} %".replace("-", "−")
                )
                table.append([name, round(k, 3), round(float(cop), 3), round(read, 3), off])
    return {
        "x": {"name": "k_ov", "digits": 2, "domain": [0.45, 2.05], "ticks": [0.5, 1, 1.5, 2]},
        "at": 1,
        "right": 58,
        "panels": [{"name": "COP, outdoor air", "digits": 2, "height": 280, "zero": True}],
        "series": [
            *curves,
            {"name": "Full cycle the curve goes through", "role": "ink", "draw": "dots", **used},
            {"name": "Full cycle it does not use", "role": "context", "draw": "dots", **unused},
        ],
        "table": {
            "title": "The full cycle and the curve",
            "columns": ["Outdoor air", "k_ov", "COP, full cycle", "COP, curve", "Curve above or below [%]"],
            "digits": [None, 3, 3, 3, 2],
            "rows": sorted(table, key=lambda cells: (float(cells[0].split()[0].replace("−", "-")), cells[1])),
        },
    }
