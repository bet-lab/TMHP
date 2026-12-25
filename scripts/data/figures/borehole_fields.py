"""The comparison of *Configure a borehole field*: three depths under one hot-water load for four weeks."""

from __future__ import annotations

import contextlib
import io
import warnings
from typing import Any

from scripts.data._common import rounded, run_page
from tmhp import GroundSourceHeatPumpBoiler

PAGES = ("tutorials/borehole-field.rst",)
ROLES = ("step-1", "step-3", "step-5")


def build() -> dict[str, Any]:
    with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        # The page says that the shortest field warns.
        warnings.simplefilter("ignore", UserWarning)
        names = run_page(PAGES[0], "runs[H_b] =")
    runs = names["runs"]
    model = GroundSourceHeatPumpBoiler()
    steps = 24 * 3600 // names["dt_s"]

    def series(values: Any, **options: Any) -> list[dict[str, Any]]:
        return [
            {"name": f"{depth:.0f} m", "role": role, "values": rounded(values(runs[depth]), 2), **options}
            for depth, role in zip(sorted(runs), ROLES, strict=True)
        ]

    def coldest(run: Any) -> Any:
        fluid = run["T_bhe_f_in_running [°C]"]
        return fluid.groupby(fluid.reset_index(drop=True).index // steps).min()

    wall = series(lambda run: [model.Ts, *run["T_bhe [°C]"].iloc[steps - 1 :: steps]], ends=True)
    fluid = series(coldest)
    weeks = (1, 7, 14, 21, 28)
    return {
        "time": {
            "name": "Day",
            "each": "Day",
            "start": 0,
            "step": 1,
            "count": len(fluid[0]["values"]),
            "ticks": [0, 7, 14, 21, 28],
            "at": 27,
        },
        "panels": [
            {
                "name": "Borehole wall at the end of the day",
                "unit": "°C",
                "digits": 1,
                "zero": False,
                "series": wall,
                "limits": [{"value": model.Ts, "label": "Undisturbed ground"}],
            },
            {
                "name": "Coldest loop liquid of the day",
                "unit": "°C",
                "digits": 1,
                "domain": [-12, 10],
                "series": fluid,
                "limits": [
                    {"value": round(model.source_fluid.limit_C, 2), "label": "Limit of the loop liquid", "below": True}
                ],
            },
        ],
        "table": {
            "title": "Wall and loop liquid by day",
            "columns": ["Day", *(f"{kind}, {item['name']} [°C]" for kind in ("Wall", "Liquid") for item in wall)],
            "digits": [None, *[1] * 6],
            "rows": [
                [str(day), *(item["values"][day] for item in wall), *(item["values"][day - 1] for item in fluid)]
                for day in weeks
            ],
        },
    }
