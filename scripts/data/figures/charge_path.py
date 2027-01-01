"""The duty of one tank charge over the tank temperature: up to the cut-out, and past it on the condensing limit."""

from __future__ import annotations

import warnings
from typing import Any

import numpy as np

import tmhp
from scripts.data._common import rounded
from tmhp.compressor_envelope import condensing_tank_cutout, condensing_tank_reach

#: R32, because its limit lies inside the usual tank temperatures.
BOILER: dict[str, Any] = {"ref": "R32", "T_tank_w_lower_bound": 60.0, "T_tank_w_upper_bound": 62.9}
OUTDOOR_C = (-3, 0, 7, 15, 35)
CONTROLS = ("stop", "reduce_duty")
START_C, STEP_S, MINUTES = 52.0, 15, 15
TOP_KW = 17.5
#: What the chart says where another limit withholds the charging, by the row's ``reduced_duty_withheld``.
WITHHELD = {"discharge_temperature": "the discharge limit holds the cycle below the nameplate duty there"}


def charge(control: str, outdoor: float) -> dict[str, Any]:
    """One charge from ``START_C`` without a draw: its path, where it ends and what ended it.

    A step gives the mean duty of the time it ran, which stands at the middle of its tank temperatures. The end is the
    duty at the temperature the tank came to.
    """
    boiler = tmhp.AirSourceHeatPumpBoiler(**BOILER, condensing_limit_control=control)
    steps = MINUTES * 60 // STEP_S
    run = boiler.analyze_dynamic(MINUTES * 60, STEP_S, START_C, np.zeros(steps), np.full(steps, float(outdoor)))
    share = run["runtime_fraction [-]"].to_numpy()
    # The charge is over in the first step the compressor does not run through.
    last = int(np.argmax(share < 1.0))
    assert share[last] < 1.0, "the charge goes on past the end of the run"
    tank = np.array([START_C, *run["T_tank_w [°C]"]])
    running = share[: last + 1] > 0.0
    duty = run["Q_ref_tank [W]"].to_numpy()[: last + 1][running] / share[: last + 1][running] / 1000
    middle = 0.5 * (tank[: last + 1] + tank[1 : last + 2])[running]
    end = float(tank.max())
    withheld = set(run["reduced_duty_withheld"].dropna()) if "reduced_duty_withheld" in run else set()
    limited = set(run["hp_stop_reason"].dropna()) == {"condensing_limit"}
    return {
        "boiler": boiler,
        "x": [START_C, *middle[:-1], end],
        "y": [duty[0], *duty[:-1], duty_at(boiler, outdoor, end)],
        "end": end,
        "withheld": withheld.pop() if withheld else None,
        "limited": limited,
    }


def limit_line(boiler: tmhp.AirSourceHeatPumpBoiler) -> tuple[list[float], list[float]]:
    """What the condensing limit leaves the charge, as the last step of a run took it: a straight line."""
    factor, defrost = boiler._frost_terms_cache[1] if boiler._frost_terms_cache else (1.0, 0.0)
    slope, reach = factor * boiler.K_tank_hx / 1000, condensing_tank_reach(boiler)
    duties = [TOP_KW, 0.0]
    return [reach - (duty + defrost / 1000) / slope for duty in duties], duties


def duty_at(boiler: tmhp.AirSourceHeatPumpBoiler, outdoor: float, tank: float) -> float:
    """The duty of the charge at a tank temperature on the condensing limit [kW], or what another limit leaves of it."""
    (warm, reach), (top, _) = limit_line(boiler)
    request = 1000 * top * (reach - tank) / (reach - warm)
    row = boiler.analyze_steady(T_tank_w=tank, T0=outdoor, Q_ref_tank=request)
    assert row["failure_reason"] == "none", (outdoor, tank, row["failure_reason"])
    return float(row["Q_ref_tank [W]"]) / 1000


def note(control: str, run: dict[str, Any], smallest: float | None) -> str:
    end = f"{run['end']:.1f} °C"
    if control == "stop":
        return f"The charge ends at the cut-out, {end}."
    if run["withheld"]:
        return f"Withheld: {WITHHELD[run['withheld']]}. The charge ends at the cut-out, {end}, as with “Stop”."
    if run["limited"]:
        return f"The charge goes on to {end}, where the limit leaves the smallest duty, {smallest:.1f} kW."
    return f"The charge goes on to the upper set point, {end}."


def build() -> dict[str, Any]:
    series: list[dict[str, Any]] = []
    limits: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    table = []
    with warnings.catch_warnings():
        # "stop" caps the set points at the cut-out and says so; that is what the chart compares with.
        warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)
        for place, outdoor in enumerate(OUTDOOR_C):
            runs = {control: charge(control, outdoor) for control in CONTROLS}
            boiler = runs["reduce_duty"]["boiler"]
            floor = boiler._charge_stretch_cache[1]
            smallest = None if floor is None else floor / 1000
            line_x, line_y = limit_line(boiler)
            series.append(
                {
                    "name": "Duty the condensing limit allows",
                    "role": "heat",
                    "x": rounded(line_x, 3),
                    "y": rounded(line_y, 3),
                    "when": [place, None],
                }
            )
            if smallest is not None:
                name = "Smallest continuous duty"
                limits.append({"value": round(smallest, 2), "label": name, "left": True, "when": [place, None]})
            for option, (control, run) in enumerate(runs.items()):
                when = [place, option]
                points = {"x": rounded(run["x"], 3), "y": rounded(run["y"], 3)}
                series.append({"name": "Duty of the charge", "role": "ink", **points, "when": when})
                series.append(
                    {
                        "name": "End of the charge",
                        "role": "ink",
                        "draw": "dots",
                        "x": points["x"][-1:],
                        "y": points["y"][-1:],
                        "labels": [f"{run['end']:.1f} °C"],
                        "sides": ["right"],
                        "text": ["End of the charge"],
                        "when": when,
                    }
                )
                notes.append({"text": note(control, run, smallest), "when": when})
            table.append([outdoor, *(runs[control]["end"] for control in CONTROLS), smallest])
    cutout = condensing_tank_cutout(boiler)
    return {
        "x": {
            "name": "Tank temperature",
            "unit": "°C",
            "digits": 1,
            "domain": [START_C, 66],
            "ticks": [52, 54, 56, 58, 60, 62, 64, 66],
            "at": 61,
        },
        "choices": [
            {"name": "Outdoor air", "options": [f"{T} °C".replace("-", "−") for T in OUTDOOR_C], "at": 3},
            {"name": "At the limit", "options": ["Stop", "Reduce the duty"], "at": 1},
        ],
        "notes": notes,
        "marks": [{"at": round(cutout, 2), "label": "Cut-out"}],
        "panels": [
            {
                "name": "Heat to the tank",
                "unit": "kW",
                "digits": 1,
                "domain": [0, 18],
                "ticks": [0, 5, 10, 15],
                "height": 280,
                "limits": [{"value": boiler.hp_capacity / 1000, "label": "Nameplate"}, *limits],
            }
        ],
        "series": series,
        "table": {
            "title": "Where the charge ends",
            "columns": [
                "Outdoor air [°C]",
                'End with "stop" [°C]',
                'End with "reduce_duty" [°C]',
                "Smallest continuous duty [kW]",
            ],
            "digits": [0, 1, 1, 1],
            "rows": table,
        },
    }
