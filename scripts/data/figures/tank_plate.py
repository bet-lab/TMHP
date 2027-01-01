"""Temperatures along the plate condenser of the ASHPB at half and at full duty: water rising toward the condensing line."""

from __future__ import annotations

from typing import Any

import numpy as np

import tmhp
from scripts.data._common import rounded
from tmhp.constants import c_w

TANK_C, OUTDOOR_C, HUMIDITY = 50.0, 15.0, 0.5
DUTIES_W = (7_500, 15_000)


def build() -> dict[str, Any]:
    boiler = tmhp.AirSourceHeatPumpBoiler()
    stream = boiler.m_dot_w_rated * c_w
    along = np.linspace(0.0, 1.0, 26)
    panels, series, table = [], [], []
    for index, duty in enumerate(DUTIES_W):
        row = boiler.analyze_steady(T_tank_w=TANK_C, T0=OUTDOOR_C, Q_ref_tank=duty, RH_out=HUMIDITY)
        assert row["Q_ref_tank_frost_free [W]"] == row["Q_ref_tank [W]"], "the coil frosts"
        approach = float(row["dT_ref_tank [K]"])
        condensing = TANK_C + approach
        water = condensing - approach * np.exp(-boiler.UA_tank_hx * along / stream)
        back = float(water[-1])
        assert abs(stream * (back - TANK_C) - row["Q_ref_tank [W]"]) < 1.0
        panels.append(
            {
                "name": f"{duty / 1000:g} kW",
                "unit": "°C",
                "digits": 1,
                "domain": [48.5, 58.5],
                "ticks": [50, 52, 54, 56, 58],
                "height": 220,
            }
        )
        percent = rounded(100 * along, 0)
        series += [
            {"name": "Condensing", "role": "heat", "panel": index, "x": percent, "y": [round(condensing, 2)] * 26},
            {"name": "Tank water", "role": "water", "panel": index, "x": percent, "y": rounded(water, 2)},
            {
                "name": "Ends of the plate",
                "role": "water",
                "panel": index,
                "draw": "dots",
                "x": [0, 100],
                "y": [TANK_C, round(back, 2)],
                "labels": ["From the tank", "To the tank"],
                "text": ["Water from the tank", "Water back to the tank"],
                "sides": ["below", "left"],
            },
        ]
        series.append(
            {
                "name": "Condensing over the tank water",
                "role": "heat",
                "panel": index,
                "draw": "dots",
                "x": [0],
                "y": [round(condensing, 2)],
                "labels": [f"{approach:.1f} K above the tank"],
                "text": ["Condensing temperature"],
                "sides": ["below"],
            }
        )
        table.append([duty / 1000, condensing, approach, back, condensing - back])
    return {
        "x": {
            "name": "Share of the plate the water has passed",
            "unit": "%",
            "digits": 0,
            "domain": [0, 104],
            "ticks": [0, 50, 100],
        },
        "columns": 2,
        "panels": panels,
        "series": series,
        "table": {
            "title": f"The plate at a tank temperature of {TANK_C:.0f} °C",
            "columns": [
                "Duty [kW]",
                "Condensing [°C]",
                "Above the tank [K]",
                "Water back to the tank [°C]",
                "Above the leaving water [K]",
            ],
            "digits": [1, 1, 1, 1, 1],
            "rows": table,
        },
    }
