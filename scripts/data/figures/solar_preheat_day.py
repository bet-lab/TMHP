"""The run of *Preheat mains water with a solar collector*: one draw at noon, with and without the collector."""

from __future__ import annotations

import contextlib
import io
from typing import Any

import numpy as np

from scripts.data._common import rounded, run_page

PAGES = ("tutorials/solar-preheat.rst",)


def build() -> dict[str, Any]:
    with contextlib.redirect_stdout(io.StringIO()):
        names = run_page(PAGES[0])
    solar, base = names["df"], names["base"]
    hours = names["dt_s"] / 3600
    drawn = np.flatnonzero(names["dhw"])

    def electricity(run: Any) -> list[float]:
        return [0.0, *np.cumsum(run["E_cmp [W]"].to_numpy()) * hours / 1000]

    return {
        "time": {
            "name": "Hour of the day",
            "start": 0,
            "step": hours,
            "count": len(solar),
            "ticks": [0, 6, 12, 18, 24],
            "clock": True,
            "at": int(drawn[-1]) + 1,
        },
        "events": [{"at": float(drawn[0]) * hours, "label": "120 L drawn", "left": True}],
        "panels": [
            {
                "name": "Compressor electricity since midnight",
                "unit": "kWh",
                "digits": 2,
                "series": [
                    {
                        "name": "Without collector",
                        "role": "context",
                        "values": rounded(electricity(base), 3),
                        "ends": True,
                    },
                    {"name": "With collector", "role": "power", "values": rounded(electricity(solar), 3), "ends": True},
                ],
            },
            {
                "name": "Collector while no water flows",
                "unit": "°C",
                "digits": 0,
                "series": [
                    {
                        "name": "Collector",
                        "role": "heat",
                        "draw": "line",
                        "values": rounded(solar["T_stc_stag [°C]"], 1),
                    },
                ],
            },
        ],
        "table": {
            "title": "The steps with a draw",
            "columns": ["Time", "Collector heat [kW]", "Water into the tank with collector [°C]", "Without [°C]"],
            "digits": [None, 2, 1, 1],
            "rows": [
                [
                    f"{int(step * hours):02d}:{round(step * hours * 60) % 60:02d}",
                    round(float(solar["Q_stc_w_out [W]"].iloc[step] - solar["Q_stc_w_in [W]"].iloc[step]) / 1000, 2),
                    round(float(solar["T_tank_w_in [°C]"].iloc[step]), 1),
                    round(float(base["T_tank_w_in [°C]"].iloc[step]), 1),
                ]
                for step in drawn
            ],
        },
    }
