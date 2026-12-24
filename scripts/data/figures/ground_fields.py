"""The wall response of bore fields of different size, spacing 6 m, over 30 years."""

from __future__ import annotations

from typing import Any

import numpy as np

from scripts.data._common import rounded
from tmhp.borefield import BoreField, FieldGroundResponse

HOUR, DAY, YEAR = 3600.0, 86_400.0, 31_536_000.0
DEPTH, SPACING, FLOW_LPM = 200.0, 6.0, 24.0  # m, m, water through each circuit
SQUARES = (("1 borehole", 1, 1), ("1 × 2", 1, 2), ("2 × 2", 2, 2), ("3 × 3", 3, 3), ("5 × 5", 5, 5))
UNEQUAL = dict(xy=[(0, 0), (6, 0), (3, 5)], H=[150.0, 200.0, 100.0])


def response(field: BoreField, circuits: int, **kwargs: Any) -> FieldGroundResponse:
    """The field in ground of 2 W/(m·K) and 1.6 MJ/(m³·K), with 24 L/min of water through each circuit."""
    flow = circuits * FLOW_LPM / 60.0
    return FieldGroundResponse(field, k_s=2.0, alpha_s=1.25e-6, m_flow_total=flow, t_max_s=31 * YEAR, **kwargs)


def rectangle(rows: int, columns: int) -> BoreField:
    return BoreField.rectangle(rows, columns, SPACING, DEPTH)


def layouts() -> dict[str, FieldGroundResponse]:
    """The fields the page names besides the squares."""
    return {
        "2 × 2, one inlet temperature": response(rectangle(2, 2), 4, boundary_condition="MIFT"),
        "150, 200 and 100 m deep": response(BoreField.from_coordinates(**UNEQUAL), 3),
        "Two in series": response(rectangle(1, 2), 1, connectivity=[-1, 0]),
        "Two in series, double flow": response(rectangle(1, 2), 2, connectivity=[-1, 0]),
    }


def build() -> dict[str, Any]:
    squares = {name: response(rectangle(rows, columns), rows * columns) for name, rows, columns in SQUARES}
    times = np.geomspace(HOUR, 30 * YEAR, 45)
    table = np.array([HOUR, DAY, YEAR, 30 * YEAR])
    return {
        "x": {
            "name": "Time since the load started",
            "duration": True,
            "log": True,
            "domain": [HOUR, 30 * YEAR],
            "ticks": [HOUR, DAY, 30 * DAY, YEAR, 30 * YEAR],
        },
        "at": float(times[-1]),
        "right": 78,
        "panels": [{"name": "Drop of the wall per W/m", "unit": "K", "digits": 2, "zero": True, "height": 260}],
        "series": [
            {
                "name": name,
                "role": f"step-{index}",
                "label": True,
                "x": rounded(times, 0),
                "y": rounded(field.g(times), 4),
            }
            for index, (name, field) in enumerate(squares.items(), start=1)
        ],
        "table": {
            "title": "Response of each field [m·K/W] and its borehole resistance [m·K/W]",
            "columns": ["Field", "1 h", "1 day", "1 year", "30 years", "Resistance"],
            "digits": [None, 3, 3, 3, 3, 3],
            "rows": [
                [name, *rounded([*field.g(table), field.R_b], 4)] for name, field in {**squares, **layouts()}.items()
            ],
        },
    }
