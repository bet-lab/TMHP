"""The machine at the bottom of the range, for studies that read a running unit there.

The library runs a unit only where an operating point delivers the request:
where the compressor at its minimum speed delivers more at every point the
search tries, ``analyze_steady`` returns the off row (``failure_reason ==
"compressor_min_speed"``), whose ``Q_min [W]`` is the least of those
deliveries (:mod:`tmhp.min_capacity`), a diagnostic. A study that compares
such a point with a running machine -- an EN 14825 part-load point declared
at the capacity the unit runs at there, a part-load curve that ends at the
bottom -- asks for that duty itself, a little above it, where the search
finds an operating point. The duty is the study's choice, not the library's
threshold.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from typing import Any, TypeVar

_R = TypeVar("_R")

#: Factor above ``Q_min [W]`` at which the floor machine is asked for: a request
#: at the least floor delivery itself can land a rounding below it.
FLOOR_MARGIN = 1.001


def floor_duty(result: Mapping[str, Any], request: float) -> float | None:
    """The duty to solve for the machine at the bottom of the range, signed as ``request``; ``None`` if ``result`` runs.

    ``result`` is the row of ``request``; only the off row of a request the
    speed floor delivers more than has one.
    """
    if result.get("failure_reason") != "compressor_min_speed":
        return None
    q_min = float(result.get("Q_min [W]", math.nan))
    if not (math.isfinite(q_min) and q_min > 0.0):
        return None
    return math.copysign(FLOOR_MARGIN * q_min, float(request))


#: Times :func:`at_floor` asks again where the floor moved with the duty asked
#: for (a boundary that follows the delivered heat, such as a leaving-water
#: temperature held by iterating the entering one).
FLOOR_TRIES = 6


def at_floor(solve: Callable[[float], _R], request: float, row: Callable[[_R], Mapping[str, Any]] = lambda r: r) -> _R:  # type: ignore[assignment,return-value]
    """``solve(request)``, or ``solve`` at the floor where the request is below it.

    ``solve(duty)`` returns whatever the caller's solve returns; ``row`` picks
    the result row out of it (the identity by default). Where the floor moves
    with the duty asked for, the floor of the last solve is asked again, up to
    :data:`FLOOR_TRIES` times.
    """
    out = solve(request)
    for _ in range(FLOOR_TRIES):
        duty = floor_duty(row(out), request)
        if duty is None:
            break
        out = solve(duty)
    return out


#: Relative step of the scan along the compressor's minimum speed (:func:`at_lowest_step`).
LOWEST_STEP_SCAN = 0.02
#: Duties the scan tries at most above the bottom of the range.
LOWEST_STEP_TRIES = 40
#: Relative margin within which a row's compressor speed counts as its minimum speed: an operating
#: point between the least floor delivery and the most efficient one runs a few 1e-3 above it.
LOWEST_STEP_SPEED_RTOL = 1e-2


def _runs(row: Mapping[str, Any]) -> bool:
    return bool(row.get("hp_is_on", False)) and row.get("failure_reason", "none") == "none"


def _at_min_speed(row: Mapping[str, Any], rps_min: float) -> bool:
    speed = float(row.get("cmp_rpm [rpm]", math.nan)) / 60.0
    return math.isfinite(speed) and speed <= rps_min * (1.0 + LOWEST_STEP_SPEED_RTOL)


def at_lowest_step(
    solve: Callable[[float], _R],
    request: float,
    rps_min: float,
    row: Callable[[_R], Mapping[str, Any]] = lambda r: r,  # type: ignore[assignment,return-value]
) -> _R:
    """``solve(request)``, or, where the request has no operating point, the unit at its lowest step.

    For a comparison with EN 14825 declared data. A part-load point below the
    unit's range is declared at the capacity of its lowest step and the COP
    there; the cycling degradation enters the seasonal bin calculation, not
    the declared COP. The model's lowest step is its compressor at the
    minimum speed ``rps_min``. The operating points it has there deliver
    different duties -- from the least the search finds the speed floor to
    deliver (``Q_min [W]``, a coil turned down to its smallest airflow) up to
    where the speed rises -- and the unit's controller is taken to run the
    most efficient of them, the convention of the declared data, not a
    property of the library (which runs a request wherever an operating point
    delivers it). The duties from the bottom of the range up are scanned in
    steps of :data:`LOWEST_STEP_SCAN` while the compressor stays at its
    minimum speed, and the row of the largest ``cop_sys [-]`` is returned.
    """
    first = solve(request)
    duty = floor_duty(row(first), request)
    if duty is None:
        return first
    out = first
    for _ in range(FLOOR_TRIES):
        out = solve(duty)
        moved = floor_duty(row(out), request)
        if moved is None:
            break
        duty = moved
    best = out
    best_cop = float(row(out).get("cop_sys [-]", math.nan)) if _runs(row(out)) else -math.inf
    for _ in range(LOWEST_STEP_TRIES):
        duty *= 1.0 + LOWEST_STEP_SCAN
        trial = solve(math.copysign(abs(duty), float(request)))
        found = row(trial)
        if not (_runs(found) and _at_min_speed(found, rps_min)):
            break
        cop = float(found.get("cop_sys [-]", math.nan))
        if math.isfinite(cop) and cop > best_cop:
            best, best_cop = trial, cop
    return best
