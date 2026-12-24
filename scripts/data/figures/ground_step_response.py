"""The temperatures of three boreholes after a constant extraction starts, with the steady and the dynamic borehole."""

from __future__ import annotations

from typing import Any

import numpy as np

import tmhp
from scripts.data._common import rounded
from tmhp.borehole_capacity import enable_borehole_dynamics

LINE_LOAD = 30.0  # W per metre of borehole, the rated load of the default machine
DAY = 86_400.0
END = 30 * DAY
HALF_FLOW_LPM = 15.0
ROCK = dict(r_b=0.055, k_s=3.0, c_s=800.0, rho_s=2750.0)  # a 110 mm borehole in rock, 2.2 MJ/(m³·K)
BOREHOLES: dict[str, dict[str, float]] = {
    "Default, 160 mm": {},
    "Half the loop flow": dict(ground_flow_ref_lpm=HALF_FLOW_LPM),
    "110 mm in rock": ROCK,
}
PLACES = ("Fluid entering the heat pump", "Mean fluid", "Borehole wall")
MODELS = ("Steady borehole", "Dynamic borehole", "Dynamic, fluid as one node")
DRAWN = {MODELS[0]: "context", MODELS[2]: "context", MODELS[1]: "ink"}  # in this order, the dynamic borehole on top
TIMES = (("1 min", 60.0), ("10 min", 600.0), ("1 h", 3600.0), ("6 h", 21_600.0), ("1 day", DAY), ("10 days", 10 * DAY))


class Borehole:
    """One boiler's borehole: its three responses to the line load, as temperature drops [K]."""

    def __init__(self, **ground: float) -> None:
        model, lumped = (tmhp.GroundSourceHeatPumpBoiler(t_max_s=END * 1.01, **ground) for _ in range(2))
        enable_borehole_dynamics(lumped, transit=False)
        self.model, self.g, self.lumped = model, model._gfunc_interp, lumped._gfunc_interp

    def drops(self, times: np.ndarray) -> dict[tuple[str, str], np.ndarray]:
        """(place, model) -> drop below the undisturbed ground; the wall does not depend on how the fluid is taken."""
        g, half = self.g, self.g.half_loop
        mean = dict(
            zip(MODELS, (g.field(times) + self.model.R_b, g.fluid(times), self.lumped.fluid(times)), strict=True)
        )
        unit = {("Mean fluid", name): value for name, value in mean.items()}
        unit |= {("Fluid entering the heat pump", name): value - half for name, value in mean.items()}
        unit |= {("Borehole wall", MODELS[0]): g.field(times), ("Borehole wall", MODELS[1]): g.wall(times)}
        return {key: LINE_LOAD * np.asarray(value, dtype=float) for key, value in unit.items()}

    def own_share(self, times: np.ndarray) -> np.ndarray:
        """The share of the heat extracted so far that came out of fluid, pipe and grout [%]."""
        response = self.g.section.load_step_response(times)
        return 100.0 * (response.stored_fluid + response.stored_borehole) / times


def build() -> dict[str, Any]:
    boreholes = {name: Borehole(**ground) for name, ground in BOREHOLES.items()}
    grid = np.union1d(np.geomspace(60.0, END, 47), 3600.0)
    series: list[dict[str, Any]] = []
    marks: list[dict[str, Any]] = []
    rows: list[list[Any]] = []
    for index, (name, borehole) in enumerate(boreholes.items()):
        # The fluid leaving the borehole moves at the first and, by less, at the second return of the loop.
        passes = [borehole.g.transit_time * count * side for count in (1, 2) for side in (0.999, 1.001)]
        times = np.unique(np.round(np.concatenate((grid, passes)), 1))
        drops = borehole.drops(times)
        for place, model in ((place, model) for place in PLACES for model in DRAWN if (place, model) in drops):
            one = {"name": model, "role": DRAWN[model], **({"dash": True} if model == MODELS[2] else {})}
            x, y = rounded(times, 1), rounded(drops[place, model], 2)
            series.append({**one, "panel": 0, "x": x, "y": y, "when": [PLACES.index(place), index]})
        share = rounded(borehole.own_share(grid), 1)
        series.append(
            {"name": MODELS[1], "role": "ink", "panel": 1, "x": rounded(grid, 1), "y": share, "when": [None, index]}
        )
        marks.append({"at": round(borehole.g.transit_time, 1), "label": "First pass returns", "when": [None, index]})
        at = np.array([seconds for _, seconds in TIMES])
        drops, own = borehole.drops(at), borehole.own_share(at)
        for row, (label, _) in enumerate(TIMES):
            cells = [drops[place, model][row] for place in PLACES for model in MODELS[:2]]
            rows.append([f"{name}, {label}", *rounded([*cells, own[row]], 2)])
    return {
        "choices": [
            {"name": "Temperature of", "options": list(PLACES)},
            {"name": "Borehole", "options": list(BOREHOLES)},
        ],
        "x": {
            "name": "Time since the load started",
            "duration": True,
            "log": True,
            "domain": [60, END],
            "ticks": [60, 600, 3600, 21_600, DAY, 10 * DAY],
        },
        "at": 3600,
        "panels": [
            {"name": "Temperature drop", "unit": "K", "digits": 1, "zero": True, "height": 230},
            {
                "name": "Heat that came out of the borehole itself",
                "unit": "%",
                "digits": 0,
                "domain": [0, 100],
                "ticks": [0, 50, 100],
                "height": 110,
            },
        ],
        "series": series,
        "marks": marks,
        "table": {
            "title": "Temperature drop below the undisturbed ground [K] and share of the heat from the borehole [%]",
            "columns": [
                "Borehole, time",
                "Entering, steady",
                "Entering, dynamic",
                "Mean fluid, steady",
                "Mean fluid, dynamic",
                "Wall, steady",
                "Wall, dynamic",
                "Heat from the borehole [%]",
            ],
            "digits": [None, 2, 2, 2, 2, 2, 2, 0],
            "rows": rows,
        },
    }
