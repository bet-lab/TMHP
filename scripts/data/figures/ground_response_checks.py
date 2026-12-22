"""The dynamic borehole of the default boiler against solutions that share no code with it."""

from __future__ import annotations

from typing import Any

import numpy as np
from tests._borehole_oracle import cycled_loop_outlet

import tmhp
from scripts.data._common import rounded
from tmhp.borehole_capacity import _talbot, _transit_section, cylinder_source_wall, section_admittance

INPUTS = ("tests/_borehole_oracle.py",)
LINE_LOAD = 30.0  # W per metre of borehole, the rated load of the default machine
DAY = 86_400.0
END = 10 * DAY
PLACES = ("Borehole wall", "Mean fluid", "Fluid entering the heat pump")
TIMES = {
    "1 min": 60.0,
    "3 min": 180.0,
    "10 min": 600.0,
    "20 min": 1200.0,
    "1 h": 3600.0,
    "2 h": 7200.0,
    "6 h": 21_600.0,
    "1 day": DAY,
    "3 days": 3 * DAY,
    "10 days": END,
}


def solutions() -> dict[str, tuple[Any, Any]]:
    """(the model, the independent solution) for each place: rise per unit load [m·K/W] as functions of time."""
    boiler = tmhp.GroundSourceHeatPumpBoiler(t_max_s=END * 1.01)
    g = boiler._gfunc_interp
    section, depth = g.section, boiler.H_b
    m_cp = depth / (2.0 * g.half_loop)

    def wall(times: np.ndarray) -> np.ndarray:
        return section.load_step_response(times).wall_no_capacity

    def cylinder(times: np.ndarray) -> np.ndarray:
        return cylinder_source_wall(times, boiler.k_s, boiler.alp_s, boiler.r_b)

    def fluid(times: np.ndarray) -> np.ndarray:
        return section.load_step_response(times).fluid

    def laplace(times: np.ndarray) -> np.ndarray:
        return _talbot(lambda s: 1.0 / (s * (s * section.C_f + section_admittance(section, s))), times)

    def outlet(times: np.ndarray) -> np.ndarray:
        return g.fluid(times) - g.half_loop

    def loop(times: np.ndarray) -> np.ndarray:
        """The loop marched in time, with the section whose circulating loop has the model's steady resistance."""
        calibrated = _transit_section(section, depth, m_cp)
        ends, rise, _ = cycled_loop_outlet(calibrated, depth, m_cp, times.max() * 1.01, 0.0, 1)
        return np.interp(times, ends, rise)

    return dict(zip(PLACES, ((wall, cylinder), (fluid, laplace), (outlet, loop)), strict=True))


def build() -> dict[str, Any]:
    series: list[dict[str, Any]] = []
    rows: list[list[Any]] = []
    grid = np.union1d(np.geomspace(60.0, END, 55), 3600.0)
    for index, (place, (model, independent)) in enumerate(solutions().items()):
        # The marched loop takes a step for every segment of travel: six hours of it are enough.
        checked = {label: at for label, at in TIMES.items() if place != PLACES[2] or at <= TIMES["6 h"]}
        at = np.array(list(checked.values()))
        curve = LINE_LOAD * np.asarray(model(grid), dtype=float)
        ours, theirs = (LINE_LOAD * np.asarray(solve(at), dtype=float) for solve in (model, independent))
        series.append(
            {"name": "Model", "role": "context", "x": rounded(grid, 1), "y": rounded(curve, 3), "when": [index]}
        )
        series.append(
            {
                "name": "Independent solution",
                "role": "ink",
                "draw": "dots",
                "x": [float(value) for value in at],
                "y": rounded(theirs, 3),
                "text": [f"{label}: {value:.2f} K" for label, value in zip(checked, theirs, strict=True)],
                "when": [index],
            }
        )
        rows += [
            [f"{place}, {label}", *rounded([one, other, one - other], 4)]
            for label, one, other in zip(checked, ours, theirs, strict=True)
        ]
    return {
        "choices": [{"name": "Temperature of", "options": list(PLACES)}],
        "x": {
            "name": "Time since the load started",
            "duration": True,
            "log": True,
            "domain": [55, END * 1.1],
            "ticks": [60, 600, 3600, 21_600, DAY, END],
        },
        "at": 3600,
        "panels": [{"name": "Temperature drop", "unit": "K", "digits": 2, "zero": True, "height": 240}],
        "series": series,
        "table": {
            "title": "Temperature drop at 30 W/m [K]",
            "columns": ["Quantity, time", "Model", "Independent solution", "Difference"],
            "digits": [None, 3, 3, 3],
            "rows": rows,
        },
    }
