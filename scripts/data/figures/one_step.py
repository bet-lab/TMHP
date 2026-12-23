"""One 15-minute step of a boiler with a thermostat stop inside it, and the same quarter hour in 5-second steps."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

import tmhp
from scripts.data._common import rounded

PERIOD_S = 900
FINE_S = 5
T0_C, T_START_C, DRAW_LPM = 5.0, 60.8, 3.0


def run(boiler: tmhp.AirSourceHeatPumpBoiler, dt_s: int) -> pd.DataFrame:
    steps = PERIOD_S // dt_s
    draw = np.full(steps, DRAW_LPM / 60_000)
    return boiler.analyze_dynamic(PERIOD_S, dt_s, T_START_C, draw, np.full(steps, T0_C))


def build() -> dict[str, Any]:
    boiler = tmhp.AirSourceHeatPumpBoiler()
    fine, whole = run(boiler, FINE_S), run(boiler, PERIOD_S).iloc[0]
    count = len(fine)
    running = np.flatnonzero(fine["runtime_fraction [-]"] > 0)
    minute = FINE_S / 60
    average = round(float(whole["Q_ref_tank [W]"]) / 1000, 3)
    rows = [
        ["Tank at the end [°C]", fine["T_tank_w [°C]"].iloc[-1], whole["T_tank_w [°C]"], 2],
        ["Compressor on [min]", fine["runtime_fraction [-]"].mean() * 15, whole["runtime_fraction [-]"] * 15, 2],
        ["Heat to the tank [W]", fine["Q_ref_tank [W]"].mean(), whole["Q_ref_tank [W]"], 0],
        ["Electricity [W]", fine["E_tot [W]"].mean(), whole["E_tot [W]"], 0],
    ]
    return {
        "time": {
            "name": "Minutes into the step",
            "start": 0,
            "step": minute,
            "count": count,
            "unit": "min",
            "digits": 1,
            "ticks": [0, 3, 6, 9, 12, 15],
            "at": count // 3,
        },
        "bands": [
            {
                "from": round(running[0] * minute, 4),
                "to": round((running[-1] + 1) * minute, 4),
                "label": "Compressor on",
            }
        ],
        "panels": [
            {
                "name": "Tank water",
                "unit": "°C",
                "digits": 2,
                "zero": False,
                "series": [
                    {
                        "name": "Tank water",
                        "role": "water",
                        "values": rounded([T_START_C, *fine["T_tank_w [°C]"]], 3),
                        "ends": True,
                    }
                ],
                "limits": [
                    {"value": float(boiler.T_tank_w_upper_bound), "label": "Compressor stops"},
                    {"value": float(boiler.T_tank_w_lower_bound), "label": "Compressor starts"},
                ],
            },
            {
                "name": "Heat to the tank",
                "unit": "kW",
                "digits": 2,
                "series": [
                    {"name": "At this moment", "role": "heat", "values": rounded(fine["Q_ref_tank [W]"] / 1000, 3)},
                    {"name": "In the row of the 15-minute step", "role": "ink", "values": [average] * count},
                ],
            },
        ],
        "table": {
            "title": "The same quarter hour in two step lengths",
            "columns": ["Over 15 minutes", f"{count} steps of {FINE_S} s", "One step of 900 s"],
            "rows": [[name, f"{a:,.{digits}f}", f"{b:,.{digits}f}"] for name, a, b, digits in rows],
        },
    }
