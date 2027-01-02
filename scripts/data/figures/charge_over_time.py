"""The charge the page prints, over time: the tank, the condensing temperature and the duty, against the plain stop."""

from __future__ import annotations

import warnings
from typing import Any

import numpy as np

import tmhp
from scripts.data._common import rounded, run_page

PAGES = ("concepts/shared/condensing-limit-charging.rst",)
#: The page's hour in steps short enough to draw, and the minutes shown.
STEP_S, MINUTES = 10, 15


def build() -> dict[str, Any]:
    names = run_page(PAGES[0], "reduced_duty_fraction [-]")
    boiler, printed, start = names["boiler"], names["run"], names["start_C"]
    count = MINUTES * 60 // STEP_S
    outdoor = np.full(count, float(names["outdoor_C"]))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)
        plain = tmhp.AirSourceHeatPumpBoiler(
            ref=boiler.ref,
            T_tank_w_lower_bound=boiler.T_tank_w_lower_bound,
            T_tank_w_upper_bound=boiler.T_tank_w_upper_bound,
            condensing_limit_control="stop",
        )
        reduced, stopped = (
            each.analyze_dynamic(MINUTES * 60, STEP_S, start, np.zeros(count), outdoor) for each in (boiler, plain)
        )

    def duty(run: Any) -> list[float | None]:
        return rounded(run["Q_ref_tank [W]"] / 1000, 2)

    def tank(run: Any) -> list[float | None]:
        return rounded([start, *run["T_tank_w [°C]"]], 2)

    # The end of the full duty and of the charge, in minutes: the run times of the two duties.
    share, limited = reduced["runtime_fraction [-]"], reduced["reduced_duty_fraction [-]"]
    last = int(np.argmax(share.to_numpy() < 1.0))
    end = float(share[: last + 1].sum()) * STEP_S / 60
    knee = float((share - limited)[: last + 1].sum()) * STEP_S / 60
    assert abs(max(reduced["T_tank_w [°C]"]) - max(printed["T_tank_w [°C]"])) < 0.005
    condensing = reduced["T_ref_cond_sat_v [°C]"].where(share.eq(1.0))
    return {
        "time": {
            "name": "Time from the start of the charge",
            "start": 0,
            "step": round(STEP_S / 60, 6),
            "count": count,
            "unit": "min",
            "digits": 1,
            "ticks": [0, 3, 6, 9, 12, 15],
            "at": 63,
        },
        "events": [
            {"at": round(knee, 2), "label": "Limit reached"},
            {"at": round(end, 2), "label": "Charge ends"},
        ],
        "panels": [
            {
                "name": "Temperature",
                "unit": "°C",
                "digits": 1,
                "domain": [48, 71],
                "ticks": [50, 55, 60, 65],
                "series": [
                    {"name": "Condensing", "role": "heat", "draw": "line", "values": rounded(condensing, 2)},
                    {"name": "Tank", "role": "water", "ends": True, "values": tank(reduced)},
                    {"name": "Tank with “Stop”", "role": "context", "ends": True, "values": tank(stopped)},
                ],
            },
            {
                "name": "Heat to the tank",
                "unit": "kW",
                "digits": 1,
                "domain": [0, 16],
                "ticks": [0, 5, 10, 15],
                "series": [
                    {"name": "Reduced duty", "role": "ink", "values": duty(reduced)},
                    {"name": "“Stop”", "role": "context", "values": duty(stopped)},
                ],
            },
        ],
        "table": {
            "title": "The charge in minutes",
            "columns": ["", "Time [min]", "Tank [°C]"],
            "digits": [None, 1, 1],
            "rows": [
                ["The condensing limit is reached", knee, float(stopped["T_tank_w [°C]"].max())],
                ["The charge ends", end, float(reduced["T_tank_w [°C]"].max())],
            ],
        },
    }
