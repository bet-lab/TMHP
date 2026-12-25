"""A request without an operating point: the unit does not run.

There is no minimum output set beforehand. Each request is searched for an
operating point that delivers it exactly: the compressor at or above its
minimum speed, the fans inside their airflow range and the approach
temperatures inside their bounds, the cycle inside the compressor envelope.
Where there is none the unit does not run for the request, and the row is the
family's off state with the reason in ``failure_reason``.

A variable-speed compressor modulates down to its minimum speed and no
further. Candidates that sit there and deliver more heat than the request
(:func:`tmhp._opt_utils.over_delivers`) are not operating points of the
request. The searches rank them after every candidate that delivers the
request, and among themselves by the heat they deliver, so a search moves
towards where the floor delivers least -- next to it lie the operating
points of a small request, at the approaches that make the compressor work
harder for the same heat (a coil turned down to its smallest airflow). A
search that still ends on such a candidate found no operating point.

The row of such a request
-------------------------
* ``hp_is_on`` is false; every heat, flow and electrical rate is zero, as on
  the off row of a zero request; the whole request is unmet (``Q_unmet [W]``
  of the space-conditioning models equals the request's magnitude; a
  boiler's ``Q_request [W]`` is the request and ``Q_ref_tank [W]`` is zero).
* ``failure_reason == "compressor_min_speed"`` (:data:`BELOW_MIN_CAPACITY`)
  says why the unit is off, ``capacity_clamped == "min"`` that the request
  lay below what the compressor delivers at its minimum speed, and
  ``capacity_binding`` what held the bottom there (``"compressor"``: the
  minimum speed).
* ``Q_min [W]`` (:data:`MIN_CAPACITY_KEY`) is the heat of the candidate the
  search ended on: the least the compressor was found to deliver at its
  minimum speed at that condition. A diagnostic of the search, not a
  threshold: the decision is the search's, request by request. Every other
  row has NaN there.
* Ratio columns -- the COPs and the exergy efficiencies -- are NaN, as on
  every off row: there is no heat and no power, and 0/0 has no value. Zero
  would claim a unit that drew power and delivered nothing. A COP over a run
  is the ratio of the summed heat to the summed power, which an off step
  leaves alone either way. Exergy *flows* of the off row are zero.
* ``converged`` is false, as on every off row with a ``failure_reason``.

A request refused for another reason -- the discharge temperature at low
speed, a coil that cannot carry so little at its fan's smallest airflow -- is
off with that reason, as at any other load. No larger duty is run in place of
a request.

Dynamic runs
------------
A step without an operating point is an off step: the unit adds no heat to
the room, the ground or the tank in it, and the state carried to the next
step (borehole history, tank temperature) follows from that, as after any
other off step. A boiler's tank thermostat still switches the compressor on
and off inside a step (``runtime_fraction [-]`` of its dynamic rows); that
control is not changed here.
"""

from __future__ import annotations

import inspect
import math
from collections.abc import Callable, Mapping
from functools import wraps
from typing import Any, TypeVar, cast

from ._opt_utils import FLOOR_MATCH_RTOL

__all__ = [
    "BELOW_MIN_CAPACITY",
    "MIN_CAPACITY_KEY",
    "MIN_CAPACITY_RTOL",
    "below_min_capacity",
    "is_below_min_capacity",
    "mark_below_min_capacity",
    "steady_min_capacity",
    "steady_part_load",
    "zero_rates",
]

_F = TypeVar("_F", bound=Callable[..., Any])

#: ``failure_reason`` of a row whose request is below the smallest continuous duty.
BELOW_MIN_CAPACITY = "compressor_min_speed"
#: Least heat the search found the compressor to deliver at its minimum speed [W]
#: (magnitude; a diagnostic on the off row of :data:`BELOW_MIN_CAPACITY`, NaN on every other row).
MIN_CAPACITY_KEY = "Q_min [W]"
#: Relative margin by which a running row on the speed floor may deliver more
#: than its request and still be the request met
#: (:data:`tmhp._opt_utils.FLOOR_MATCH_RTOL`, the searches' own).
MIN_CAPACITY_RTOL = FLOOR_MATCH_RTOL


def _running(result: Mapping[str, Any]) -> bool:
    return bool(result.get("hp_is_on", False)) and result.get("failure_reason", "none") == "none"


def below_min_capacity(result: dict, request: float, delivered_key: str) -> float | None:
    """The heat [W] of a solved row the search ended on above its request, else ``None``.

    The row runs with the compressor on its speed floor
    (``capacity_clamped == "min"``) and delivers more than a request above
    zero, by more than :data:`MIN_CAPACITY_RTOL` of its delivery: the search
    found no operating point of the request. ``request`` and the delivered
    heat are compared as magnitudes. A floor row within that margin meets its
    request: it is continuous operation, and its ``capacity_clamped`` is set
    to ``None`` here (in place).
    """
    if not _running(result) or result.get("capacity_clamped") != "min":
        return None
    try:
        delivered = abs(float(result.get(delivered_key, math.nan)))
        asked = abs(float(request))
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(delivered) and math.isfinite(asked) and asked > 0.0):
        return None
    if asked >= delivered * (1.0 - MIN_CAPACITY_RTOL):
        result["capacity_clamped"] = None
        return None
    return delivered


def is_below_min_capacity(result: Mapping[str, Any]) -> bool:
    """Whether ``result`` is the off row of a request below what the compressor delivers at its minimum speed."""
    return not bool(result.get("hp_is_on", False)) and result.get("failure_reason") == BELOW_MIN_CAPACITY


#: Units of the keys :func:`zero_rates` sets to zero: heat, power and flow rates.
_RATE_UNITS = ("[W]", "[kg/s]", "[m3/s]", "[m³/s]", "[L/min]")


def zero_rates(result: dict) -> dict:
    """Turn a row into an off row in place where the family's own off row cannot be built.

    A fallback only: every finite heat, power and flow rate becomes 0, every
    COP and exergy efficiency NaN, and ``hp_is_on`` false. Temperatures and
    the other state keys are left as they are.
    """
    for key, value in list(result.items()):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if key.startswith(("cop", "X_eff", "X_ratio")):
            result[key] = math.nan
        elif key.endswith(_RATE_UNITS) and math.isfinite(float(value)):
            result[key] = 0.0
    result["hp_is_on"] = False
    return result


def mark_below_min_capacity(off_row: dict, q_min: float, binding: str | None = None) -> dict:
    """Make the family's off row ``off_row`` the row of a request the floor delivers ``q_min`` above (in place).

    ``q_min`` is the heat of the floor candidate the search ended on
    (:data:`MIN_CAPACITY_KEY`). ``binding`` is what held the bottom of the
    range (the ``capacity_binding`` of the solved row; ``None`` is the speed
    floor, ``"compressor"``).
    """
    from .operating_limits import note_refusal

    off_row.update(
        {
            "hp_is_on": False,
            "converged": False,
            "failure_reason": BELOW_MIN_CAPACITY,
            "capacity_clamped": "min",
            "capacity_binding": binding or "compressor",
            MIN_CAPACITY_KEY: abs(float(q_min)),
        }
    )
    note_refusal(BELOW_MIN_CAPACITY, math.nan, abs(float(q_min)))
    return off_row


def steady_min_capacity(
    duty_arg: str, delivered_key: str = "Q_ref_tank [W]", *, report: bool = True
) -> Callable[[_F], _F]:
    """Decorate a boiler's ``analyze_steady`` with the bottom of its range.

    The decorated method is solved as before. A row the search ended on with
    the compressor at its speed floor above the request
    (:func:`below_min_capacity`) is replaced by the method's own off row --
    the same call with a zero duty -- marked with
    :func:`mark_below_min_capacity`; a model that reports on that row what the
    request was asked under (the outdoor air of a frost model) defines
    ``_restate_below_min_capacity(row, arguments)``, which gets the row and
    the bound arguments of the call. With ``report`` every row is then
    handed to the model's ``_report_part_load(result, request)``; a model
    that reports outside a decorator between them passes ``report=False``
    and decorates further out with :func:`steady_part_load`. The decorator
    sits outside the envelope's duty search
    (:func:`tmhp.compressor_envelope.steady_envelope`), whose trial solves
    must see the running rows, and inside the source-freezing limit
    (:func:`tmhp.source_fluid.source_freeze_limited`), which checks only an
    operating point of the request. With a frosting outdoor coil the row it
    sees is already the mean over frosting and defrost of the candidate the
    search ended on (the frost is searched with the operating point,
    :class:`tmhp.defrost.FrostCondition`), so the request and the floor
    delivery are compared on the same basis.
    """

    def decorate(function: _F) -> _F:
        signature = inspect.signature(function)

        @wraps(function)
        def wrapped(self: Any, *args: Any, **kwargs: Any) -> Any:
            bound = signature.bind(self, *args, **kwargs)
            bound.apply_defaults()
            want_dict = bool(bound.arguments.get("return_dict", True))
            if "return_dict" in bound.arguments:
                bound.arguments["return_dict"] = True
            result = function(*bound.args, **bound.kwargs)
            if not isinstance(result, dict):
                return result
            request = float(bound.arguments[duty_arg])
            q_min = below_min_capacity(result, request, delivered_key)
            if q_min is not None:
                arguments = dict(bound.arguments)
                arguments[duty_arg] = 0.0
                trial = inspect.BoundArguments(signature, arguments)  # type: ignore[arg-type]
                off = function(*trial.args, **trial.kwargs)
                if isinstance(off, dict):
                    result = mark_below_min_capacity(off, q_min, result.get("capacity_binding"))
                    restate = getattr(self, "_restate_below_min_capacity", None)
                    if restate is not None:
                        restate(result, bound.arguments)
            if report:
                self._report_part_load(result, request)
            if want_dict:
                return result
            import pandas as pd

            return pd.DataFrame([result])

        # ``analyze_steady.__wrapped__`` stays the undecorated solve (one
        # request, no duty search, the running row on the bottom of the range).
        wrapped.__wrapped__ = getattr(function, "__wrapped__", function)  # type: ignore[attr-defined]
        return cast(_F, wrapped)

    return decorate


def steady_part_load(duty_arg: str) -> Callable[[_F], _F]:
    """Decorate a boiler's ``analyze_steady`` with its part-load report.

    Every row the decorated method returns is handed to the model's
    ``_report_part_load(result, request)``. For a model whose
    :func:`steady_min_capacity` sits inside another decorator that reduces
    or refuses the duty (``report=False`` there): the report then sees the
    row that decorator returns.
    """

    def decorate(function: _F) -> _F:
        signature = inspect.signature(function)

        @wraps(function)
        def wrapped(self: Any, *args: Any, **kwargs: Any) -> Any:
            bound = signature.bind(self, *args, **kwargs)
            bound.apply_defaults()
            want_dict = bool(bound.arguments.get("return_dict", True))
            if "return_dict" in bound.arguments:
                bound.arguments["return_dict"] = True
            result = function(*bound.args, **bound.kwargs)
            if not isinstance(result, dict):
                return result
            self._report_part_load(result, float(bound.arguments[duty_arg]))
            if want_dict:
                return result
            import pandas as pd

            return pd.DataFrame([result])

        wrapped.__wrapped__ = getattr(function, "__wrapped__", function)  # type: ignore[attr-defined]
        return cast(_F, wrapped)

    return decorate
