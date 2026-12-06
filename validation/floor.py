"""The machine at the bottom of the range, for studies that read a running unit there.

Below its smallest continuous duty the library does not run a unit:
``analyze_steady`` returns the off row (``failure_reason ==
"compressor_min_speed"``), whose ``Q_min [W]`` is that duty
(:mod:`tmhp.min_capacity`). A study that compares such a point with a running
machine -- an EN 14825 part-load point declared at the capacity the unit runs
at there, a part-load curve that ends at the floor -- solves the duty itself,
a little above it so that it runs.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from typing import Any, TypeVar

_R = TypeVar("_R")

#: Factor above ``Q_min [W]`` at which the floor machine is solved: a request at
#: the floor itself can land a rounding below it.
FLOOR_MARGIN = 1.001


def floor_duty(result: Mapping[str, Any], request: float) -> float | None:
    """The duty to solve for the machine at the bottom of the range, signed as ``request``; ``None`` if ``result`` runs.

    ``result`` is the row of ``request``; only the off row of a request below
    the smallest continuous duty has one.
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
