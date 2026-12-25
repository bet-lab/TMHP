"""How hot each refrigerant with a condensing limit of its own can condense, and what water that allows."""

from __future__ import annotations

import warnings
from typing import Any

import CoolProp.CoolProp as CP

import tmhp
from tmhp.compressor_envelope import CONDENSING_TEMP_MAX_C

#: The left end of the axis; the bars start there [°C].
START_C = 40.0
#: ``IsoButane`` is another name of R600a.
REFRIGERANTS = sorted(set(CONDENSING_TEMP_MAX_C) - {"IsoButane"}, key=lambda ref: (CONDENSING_TEMP_MAX_C[ref], ref))


def highest_set_point(ref: str) -> float:
    """The upper tank set point [°C] the default boiler is left with when it is asked for hotter water."""
    limit = CONDENSING_TEMP_MAX_C[ref]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)
        boiler = tmhp.AirSourceHeatPumpBoiler(ref=ref, T_tank_w_upper_bound=limit, T_tank_w_lower_bound=45.0)
    return float(boiler.T_tank_w_upper_bound)


def build() -> dict[str, Any]:
    rows: list[tuple[str, float, float, float, float]] = []
    for ref in REFRIGERANTS:
        critical = CP.PropsSI("Tcrit", ref) - 273.15
        boiling = CP.PropsSI("T", "P", 101_325, "Q", 0, ref) - 273.15
        rows.append((ref, CONDENSING_TEMP_MAX_C[ref], highest_set_point(ref), critical, boiling))
    return {
        "left": 92,
        "right": 104,
        "x": {
            "name": "Condensing temperature",
            "unit": "°C",
            "domain": [START_C, 140],
            "ticks": [40, 60, 80, 100, 120, 140],
        },
        "keys": [
            {"label": "Runs up to this condensing temperature", "role": "heat", "mark": "fill"},
            {"label": "Critical temperature", "role": "ink", "mark": "tick"},
        ],
        "rows": [
            {
                "name": ref,
                "text": f"water to {water:.0f} °C",
                "segments": [{"from": START_C, "to": limit, "role": "heat", "label": f"{limit:.0f} °C"}],
                "marks": [{"at": round(critical, 1), "kind": "tick"}],
            }
            for ref, limit, water, critical, _ in rows
        ],
        "table": {
            "title": "Limits in numbers",
            "columns": [
                "Refrigerant",
                "Condensing limit [°C]",
                "Highest tank set point [°C]",
                "Critical temperature [°C]",
                "Boiling point at 1 atm [°C]",
            ],
            "digits": [None, 0, 1, 1, 1],
            "rows": [[ref, *(round(value, 2) for value in values)] for ref, *values in rows],
        },
    }
