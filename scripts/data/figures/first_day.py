"""The run of *Run a day*: a tank left alone for 24 hours at 5 °C outdoors."""

from __future__ import annotations

import warnings
from typing import Any

import tmhp
from scripts.data._common import rounded, run_page

PAGES = ("getting-started/first-dynamic-simulation.rst",)


def build() -> dict[str, Any]:
    with warnings.catch_warnings():
        # The page says that the constructor moves the R32 tank limits, with a warning.
        warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)
        names = run_page(PAGES[0], "T_tank_w_init_C       = 50.0")
    model, frame, dt_s = names["ashpb"], names["df"], names["dt_s"]
    hours = dt_s / 3600
    starts = [index * hours for index in range(len(frame)) if frame["hp_starts [-]"].iloc[index]]
    tank = rounded([50.0, *frame["T_tank_w [°C]"]], 2)
    fraction = rounded(100 * frame["runtime_fraction [-]"], 1)
    electricity = rounded(frame["E_tot [W]"] / 1000, 3)
    heat = rounded(frame["Q_ref_tank [W]"] / 1000, 3)
    return {
        "time": {
            "name": "Hour of the day",
            "start": 0,
            "step": hours,
            "count": len(frame),
            "ticks": [0, 6, 12, 18, 24],
            "clock": True,
            "at": round(starts[-1] / hours),
        },
        "events": [{"at": starts[-1], "label": "Second start", "left": True}],
        "panels": [
            {
                "name": "Tank water",
                "unit": "°C",
                "zero": False,
                "series": [{"name": "Tank water", "role": "water", "values": tank, "ends": True}],
                "limits": [
                    {"value": round(float(model.T_tank_w_upper_bound), 2), "label": "Compressor stops", "left": True},
                    {
                        "value": round(float(model.T_tank_w_lower_bound), 2),
                        "label": "Compressor starts",
                        "below": True,
                        "left": True,
                    },
                ],
            },
            {
                "name": "Averaged over each minute",
                "unit": "kW",
                "digits": 2,
                "series": [
                    {"name": "Heat to the tank", "role": "heat", "values": heat},
                    {"name": "Electricity", "role": "power", "values": electricity},
                ],
            },
        ],
        "table": {
            "title": "Hourly values",
            "columns": ["Hour", "Tank at the end [°C]", "Compressor on [min]", "Heat [kWh]", "Electricity [kWh]"],
            "digits": [None, 2, 1, 2, 2],
            "rows": [
                [
                    f"{hour:02d}:00",
                    tank[(hour + 1) * 60],
                    round(sum(value or 0 for value in fraction[hour * 60 : (hour + 1) * 60]) / 100, 1),
                    round(sum(value or 0 for value in heat[hour * 60 : (hour + 1) * 60]) / 60, 2),
                    round(sum(value or 0 for value in electricity[hour * 60 : (hour + 1) * 60]) / 60, 2),
                ]
                for hour in range(24)
            ],
        },
    }
