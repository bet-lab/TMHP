"""The largest duty a ground-source boiler delivers before its loop liquid comes too close to freezing."""

from __future__ import annotations

import dataclasses
import warnings
from collections.abc import Callable
from typing import Any

import tmhp
from scripts.data._common import rounded
from tmhp.source_fluid import resolve_source_fluid

TANK_C = 50.0
NAMEPLATE_W = 8000.0
#: More than the compressor delivers anywhere on the axis.
MORE_W = 20_000.0
#: Source temperatures of the axis [°C], and the points of a curve while the liquid limits it.
SOURCES_C = tuple(float(source) for source in range(-16, 13))
POINTS = 9
#: A temperature where the machine changes its behaviour is found to this many kelvin.
CLOSE_K = 0.03
LIQUIDS = (  # source_fluid, name, role, and the word at the end of its curve; from the coldest limit to the warmest
    ("MPG-30%", "Propylene glycol 30 %", "step-1", "Propylene", "left"),
    ("MEG-25%", "Ethylene glycol 25 %", "step-3", "Ethylene", "below"),
    ("water", "Water", "step-5", "Water", "left"),
)
FLOWS = (("Default", 1), ("Twice the default", 2))


def boiler(liquid: Any, flow: int = 1) -> tmhp.GroundSourceHeatPumpBoiler:
    """The default boiler with this loop liquid, at a multiple of the default loop flow."""
    default = tmhp.GroundSourceHeatPumpBoiler(source_fluid=liquid)
    if flow == 1:
        return default
    return tmhp.GroundSourceHeatPumpBoiler(source_fluid=liquid, ground_flow_ref_lpm=flow * default.ground_flow_ref_lpm)


def ask(model: tmhp.GroundSourceHeatPumpBoiler, source: float, duty: float) -> dict[str, Any]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)
        return model.analyze_steady(T_tank_w=TANK_C, T_source=source, Q_ref_tank=duty)


def first(holds: Callable[[float], bool], low: float, high: float) -> float:
    """The lowest source temperature at which ``holds``, between one where it does not and one where it does."""
    assert not holds(low) and holds(high), (low, high)
    while high - low > CLOSE_K:
        middle = (low + high) / 2
        low, high = (low, middle) if holds(middle) else (middle, high)
    return high


def limited(model: tmhp.GroundSourceHeatPumpBoiler) -> tuple[float, float, float, list[float], list[float]]:
    """Where the machine starts to run, reaches its nameplate and leaves the limit, and the curve between."""
    coldest = model.source_fluid.limit_C

    def runs(source: float) -> bool:
        return ask(model, source, NAMEPLATE_W)["failure_reason"] == "none"

    def full(source: float) -> bool:
        return ask(model, source, NAMEPLATE_W)["capacity_clamped"] is None

    def free(source: float) -> bool:
        return ask(model, source, MORE_W)["capacity_binding"] == "compressor"

    start = first(runs, coldest, coldest + 2.0)
    nameplate = first(full, start, coldest + 4.0)
    end = first(free, nameplate, coldest + 7.0)
    lower = [start + (nameplate - start) * i / (POINTS // 2) for i in range(POINTS // 2)]
    upper = [nameplate + (end - nameplate) * i / (POINTS // 2) for i in range(POINTS // 2 + 1)]
    duties = [ask(model, source, NAMEPLATE_W)["Q_ref_tank [W]"] for source in lower]
    # Above the end the compressor is the limit; the curve goes on so that a reading there gives the duty.
    upper += [source for source in SOURCES_C if source > end]
    duties += [ask(model, source, MORE_W)["Q_ref_tank [W]"] for source in upper]
    return start, nameplate, end, lower + upper, duties


def build() -> dict[str, Any]:
    never = dataclasses.replace(resolve_source_fluid("MEG-25%"), T_freeze_C=-60.0, T_min_C=-60.0)
    series: list[dict[str, Any]] = []
    rows: list[list[Any]] = []
    for index, (flow, multiple) in enumerate(FLOWS):
        for liquid, name, role, word, side in LIQUIDS:
            model = boiler(liquid, multiple)
            start, nameplate, end, xs, duties = limited(model)
            curve = {"x": rounded(xs, 2), "y": rounded([duty / 1000 for duty in duties], 2)}
            series.append({"name": name, "role": role, **curve, "open": "start", "when": [index]})
            end_point = {"x": curve["x"][:1], "y": curve["y"][:1], "labels": [word], "sides": [side]}
            series.append({"name": name, "role": role, "draw": "dots", **end_point, "when": [index]})
            rows.append([name, flow, *rounded([model.source_fluid.limit_C, start, nameplate, end], 1)])
        # The ceiling of the compressor: the same machine with a liquid that never freezes. It comes last, so that it lies
        # on the curves of the liquids where the compressor is the limit.
        unlimited = boiler(never, multiple)
        ceiling = [ask(unlimited, source, MORE_W)["Q_ref_tank [W]"] / 1000 for source in SOURCES_C]
        curve = {"x": list(SOURCES_C), "y": rounded(ceiling, 2)}
        series.append({"name": "Compressor alone", "role": "context", **curve, "when": [index]})
    return {
        "choices": [{"name": "Loop flow", "options": [flow for flow, _ in FLOWS], "at": 0}],
        "at": 5.0,
        "x": {
            "name": "Liquid from the ground",
            "unit": "°C",
            "digits": 1,
            "domain": [SOURCES_C[0], SOURCES_C[-1]],
            "ticks": [-16, -12, -8, -4, 0, 4, 8, 12],
        },
        "panels": [
            {
                "name": "Largest duty",
                "unit": "kW",
                "digits": 1,
                "domain": [0, 18],
                "ticks": [0, 4, 8, 12, 16],
                "height": 270,
                "limits": [{"value": NAMEPLATE_W / 1000, "label": "Nameplate", "left": True}],
            }
        ],
        "series": series,
        "table": {
            "title": "Source temperatures at which the limit acts",
            "columns": [
                "Liquid",
                "Loop flow",
                "Limit [°C]",
                "Runs from [°C]",
                "8 kW from [°C]",
                "Compressor ceiling from [°C]",
            ],
            "digits": [None, None, 1, 1, 1, 1],
            "rows": rows,
        },
    }
