"""Duty and COP over the shaft speed at the rating condition: what a capacity and a displacement fix together."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.interpolate import PchipInterpolator

import tmhp
from scripts.data._common import rounded
from tmhp.reference_state import ReferenceState, ReferenceStateError, solve_reference_state

MACHINES = (
    ("ASHP (air-to-air)", tmhp.AirSourceHeatPump),
    ("GSHP", tmhp.GroundSourceHeatPump),
    ("ASHPB (air-to-water)", tmhp.AirSourceHeatPumpBoiler),
    ("GSHPB", tmhp.GroundSourceHeatPumpBoiler),
    ("WSHPB", tmhp.WaterSourceHeatPumpBoiler),
)
#: Displacements drawn for the ASHPB, as shares of its default one.
SHARES = ((0.75, "step-1"), (1.0, "step-3"), (4 / 3, "step-5"))
#: Duties tried from the rated one outwards, as factors of the last.
STEPS = (0.82, 1.16)
#: Speeds solved beyond the machine's own limits, so that the curves reach both of them [rev/s].
MARGIN = 4.0


def solve(model: Any, share: float, duty: float) -> ReferenceState | None:
    """The state in which the compressor delivers ``duty`` [W] at the model's rating condition, or None."""
    try:
        return solve_reference_state(
            ref=model.ref,
            V_cmp_ref=share * model.V_cmp_ref,
            hp_capacity=duty,
            condition=model.rated_condition,
            compressor_scale=model.compressor_scale,
            dT_superheat=model.dT_superheat,
            dT_subcool=model.dT_subcool,
            dT_hx_min=model.dT_hx_min,
            rps_min=model.rps_min - MARGIN,
            rps_max=model.rps_max + MARGIN,
        )
    except ReferenceStateError:
        return None


def sweep(model: Any, share: float) -> tuple[ReferenceState, list[float], list[float], list[float]]:
    """The rated state; then speed, duty [kW] and COP between the speed limits, or to the last speed with a state."""
    rated = solve(model, share, model.hp_capacity)
    assert rated is not None
    states = {rated.rps_rated: (float(model.hp_capacity), rated.cop)}
    for step in STEPS:
        duty, speed, factor = float(model.hp_capacity), rated.rps_rated, step
        while model.rps_min < speed < model.rps_max and abs(factor - 1) > 0.01:
            state = solve(model, share, duty * factor)
            if state is None:
                factor = factor**0.5
                continue
            duty, speed = duty * factor, state.rps_rated
            states[speed] = (duty, state.cop)
    solved = sorted(states)
    duties, cops = zip(*(states[speed] for speed in solved), strict=True)
    low, high = max(model.rps_min, solved[0]), min(model.rps_max, solved[-1])
    speeds = sorted({low, rated.rps_rated, *(x for x in np.arange(20, 120, 5.0) if low < x < high), high})
    kW = PchipInterpolator(solved, np.array(duties) / 1000)(speeds)
    return rated, speeds, list(kW), list(PchipInterpolator(solved, cops)(speeds))


def build() -> dict[str, Any]:
    ashpb = tmhp.AirSourceHeatPumpBoiler()
    series: list[dict[str, Any]] = []
    states = []
    for share, role in SHARES:
        state, speeds, *curves = sweep(ashpb, share)
        states.append(state)
        for panel, values in enumerate(curves):
            series.append(
                {
                    "name": f"{state.V_cmp_ref * 1e6:.0f} cm³",
                    "role": role,
                    "panel": panel,
                    "x": rounded(speeds, 1),
                    "y": rounded(values, 3),
                    "label": True,
                }
            )
    for panel, heights in enumerate(([state.hp_capacity / 1000 for state in states], [state.cop for state in states])):
        series.append(
            {
                "name": "Rated speed",
                "role": "ink",
                "panel": panel,
                "draw": "dots",
                "x": rounded([state.rps_rated for state in states], 1),
                "y": rounded(heights, 3),
                "text": [f"Rated speed with {state.V_cmp_ref * 1e6:.0f} cm³" for state in states],
            }
        )
    rows = []
    for name, family in MACHINES:
        model = family()
        state, _, duties, _ = sweep(model, 1.0)
        rows.append(
            [
                name,
                model.hp_capacity / 1000,
                round(state.V_cmp_ref * 1e6, 1),
                round(state.rps_rated, 1),
                round(state.m_dot_ref_rated * 1000, 1),
                round(state.cop, 2),
                f"{duties[0]:.1f} to {duties[-1]:.1f}",
            ]
        )
    return {
        "x": {
            "name": "Shaft speed",
            "unit": "rev/s",
            "digits": 0,
            "domain": [0, ashpb.rps_max],
            "ticks": [0, 15, 30, 60, 90, 120],
        },
        "at": round(states[1].rps_rated, 1),
        "right": 62,
        "panels": [
            {
                "name": "Duty",
                "unit": "kW",
                "digits": 1,
                "domain": [0, 36],
                "height": 230,
                "limits": [{"value": ashpb.hp_capacity / 1000, "label": "rated capacity", "below": True}],
            },
            {"name": "COP", "digits": 2, "domain": [0, 4], "ticks": [0, 2, 4], "height": 120},
        ],
        "series": series,
        "table": {
            "title": "What the capacity fixes in the default machines",
            "columns": [
                "Machine",
                "Rated capacity [kW]",
                "Displacement [cm³/rev]",
                "Rated speed [rev/s]",
                "Refrigerant flow [g/s]",
                "COP",
                "Duty at the speed limits [kW]",
            ],
            "digits": [None, 0, 1, 1, 1, 2, None],
            "rows": rows,
        },
    }
