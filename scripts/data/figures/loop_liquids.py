"""How cold each loop liquid may run, and how viscous it is at 0 °C."""

from __future__ import annotations

import inspect
import math
from typing import Any

import tmhp
from tmhp.constants import c_w, rho_w
from tmhp.ground_defaults import LAMINAR_REYNOLDS_LIMIT
from tmhp.source_fluid import SOURCE_FLUID_PRESETS, resolve_source_fluid

NAMES = {"water": "Water", "MEG": "Ethylene glycol", "MPG": "Propylene glycol", "ethanol": "Ethanol"}
#: The right end of the axis; the bars run off it [°C].
END_C = 20.0
#: Inner diameter of the default U-tube [m].
PIPE_M = 2 * inspect.signature(tmhp.GroundSourceHeatPumpBoiler).parameters["r_in"].default


def name(liquid: str) -> str:
    """``MEG-25%`` as the page writes it: Ethylene glycol 25 %."""
    base, _, share = liquid.partition("-")
    return NAMES[base] + (f" {share.rstrip('%')} %" if share else "")


def build() -> dict[str, Any]:
    rows: list[list[Any]] = []
    for liquid in sorted(SOURCE_FLUID_PRESETS, key=lambda liquid: resolve_source_fluid(liquid).limit_C):
        fluid = resolve_source_fluid(liquid)
        viscosity = fluid.viscosity(0.0)
        # Turbulent from this flow in one borehole: Re = 4 rho V / (pi D mu).
        flow = LAMINAR_REYNOLDS_LIMIT * math.pi * PIPE_M * viscosity / (4 * fluid.rho) * 60_000
        share = fluid.rho * fluid.cp / (rho_w * c_w)
        rows.append([liquid, fluid.T_freeze_C, fluid.limit_C, share, 1000 * viscosity, fluid.k, flow])
    return {
        "left": 156,
        "right": 84,
        "x": {
            "name": "Liquid leaving the evaporator",
            "unit": "°C",
            "domain": [-20, END_C],
            "ticks": [-20, -10, 0, 10, 20],
        },
        "keys": [
            {"label": "Runs at these temperatures", "role": "water", "mark": "fill"},
            {"label": "Freezing point", "role": "ink", "mark": "tick"},
        ],
        "rows": [
            {
                "name": name(liquid),
                "text": f"{viscosity:.1f} mPa·s",
                "segments": [
                    {
                        "from": round(limit, 1),
                        "to": END_C,
                        "role": "water",
                        "label": f"from {limit:.1f} °C".replace("-", "−"),
                    }
                ],
                "marks": [{"at": round(freezing, 1), "kind": "tick"}],
            }
            for liquid, freezing, limit, _, viscosity, _, _ in rows
        ],
        "table": {
            "title": "Properties of the liquids",
            "columns": [
                "source_fluid",
                "Freezing point [°C]",
                "Limit [°C]",
                "ρ c against water",
                "Viscosity at 0 °C [mPa·s]",
                "Conductivity [W/(m·K)]",
                "Turbulent from [L/min per borehole]",
            ],
            "digits": [None, 1, 1, 2, 1, 3, 1],
            "rows": [[liquid, *(round(value, 3) for value in values)] for liquid, *values in rows],
        },
    }
