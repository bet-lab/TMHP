"""The run of *Set up a model and read results*: a 9 kW ASHPB over six steps of ten minutes."""

from __future__ import annotations

import contextlib
import io
from typing import Any

import numpy as np

from scripts.data._common import rounded, run_page

PAGES = ("tutorials/configuration-results.rst",)


def build() -> dict[str, Any]:
    with contextlib.redirect_stdout(io.StringIO()):
        names = run_page(PAGES[0])
    frame, boiler = names["frame"], names["boiler"]
    minutes = names["dt"] / 60
    tank = rounded([50.0, *frame["T_tank_w [°C]"]], 2)
    heat = rounded(frame["Q_ref_tank [W]"] / 1000, 3)
    power = rounded(frame["E_tot [W]"] / 1000, 3)
    drawn = np.flatnonzero(frame["dV_mix_w_out [m3/s]"])
    return {
        "time": {
            "name": "Time",
            "start": 0,
            "step": minutes / 60,
            "count": len(frame),
            "ticks": [tick / 6 for tick in range(7)],
            "clock": True,
            "at": 1,
        },
        "bands": [{"from": float(drawn[0]) * minutes / 60, "to": float(drawn[-1] + 1) * minutes / 60, "label": "Draw"}],
        "panels": [
            {
                "name": "Tank water",
                "unit": "°C",
                "digits": 1,
                "domain": [44, 67],
                "series": [{"name": "Tank water", "role": "water", "values": tank, "ends": True}],
                "limits": [
                    {"value": float(boiler.T_tank_w_upper_bound), "label": "Compressor stops"},
                    {"value": float(boiler.T_tank_w_lower_bound), "label": "Compressor starts", "below": True},
                ],
            },
            {
                "name": "Mean over each step",
                "unit": "kW",
                "digits": 2,
                "series": [
                    {"name": "Heat to the tank", "role": "heat", "values": heat},
                    {"name": "Electricity", "role": "power", "values": power},
                ],
            },
        ],
        "table": {
            "title": "The six steps",
            "columns": ["Minutes", "Tank at the end [°C]", "Heat [kW]", "Electricity [kW]"],
            "digits": [None, 1, 2, 2],
            "rows": [
                [f"{int(i * minutes)}–{int((i + 1) * minutes)}", tank[i + 1], heat[i], power[i]]
                for i in range(len(frame))
            ],
        },
    }
