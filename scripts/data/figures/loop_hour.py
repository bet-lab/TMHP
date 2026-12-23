"""The run of *Heat water from a ground or water loop*: a GSHPB and a WSHPB serve the same draw."""

from __future__ import annotations

import contextlib
import io
from typing import Any

import numpy as np

from scripts.data._common import rounded, run_page
from tmhp import GroundSourceHeatPumpBoiler

PAGES = ("tutorials/hot-water-from-a-loop.rst",)


def build() -> dict[str, Any]:
    with contextlib.redirect_stdout(io.StringIO()):
        names = run_page(PAGES[0])
    ground, water = names["borehole"], names["water"]
    minutes = names["dt_s"] / 60
    start = names["inputs"]["T_tank_w_init_C"]
    if not np.allclose(ground["T_tank_w [°C]"], water["T_tank_w [°C]"], atol=0.005):
        raise ValueError("the two tanks no longer follow one curve")
    model = GroundSourceHeatPumpBoiler()
    drawn = int(np.count_nonzero(names["draw"]))
    runs = (("GSHPB", "ground", ground), ("WSHPB", "water", water))
    return {
        "time": {
            "name": "Time",
            "start": 0,
            "step": minutes / 60,
            "count": len(ground),
            "ticks": [tick / 6 for tick in range(7)],
            "clock": True,
            "at": 0,
        },
        "bands": [{"from": 0, "to": drawn * minutes / 60, "label": "Draw"}],
        "panels": [
            {
                "name": "Tank water, the same in both boilers",
                "unit": "°C",
                "digits": 1,
                "domain": [44, 67],
                "series": [
                    {
                        "name": "Tank water, the same in both boilers",
                        "role": "ink",
                        "values": rounded([start, *ground["T_tank_w [°C]"]], 2),
                        "ends": True,
                    }
                ],
                "limits": [{"value": float(model.T_tank_w_upper_bound), "label": "Compressor stops", "left": True}],
            },
            {
                "name": "Electricity",
                "unit": "kW",
                "digits": 2,
                "series": [
                    {"name": name, "role": role, "values": rounded(run["E_tot [W]"] / 1000, 3)}
                    for name, role, run in runs
                ],
            },
            {
                "name": "Loop liquid into the heat pump",
                "unit": "°C",
                "digits": 1,
                "zero": False,
                "series": [
                    {"name": name, "role": role, "values": rounded(run["T_bhe_f_out [°C]"], 2)}
                    for name, role, run in runs
                ],
            },
        ],
        "table": {
            "title": "Totals of the hour",
            "columns": ["Boiler", "Heat to the tank [kWh]", "Electricity [kWh]", "System COP"],
            "digits": [None, 2, 2, 2],
            "rows": [
                [
                    name,
                    round(float(run["Q_ref_tank [W]"].sum()) * minutes / 60_000, 2),
                    round(float(run["E_tot [W]"].sum()) * minutes / 60_000, 2),
                    round(float(run["Q_ref_tank [W]"].sum() / run["E_tot [W]"].sum()), 2),
                ]
                for name, _, run in runs
            ],
        },
    }
