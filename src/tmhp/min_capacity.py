"""A request below the smallest continuous duty: the unit does not run.

A variable-speed compressor modulates down to its minimum speed and no
further. At a given condition the heat the unit delivers there is the
smallest it can deliver in continuous operation, ``Q_min``; at a large lift
the compressor envelope can raise that floor further (the discharge runs
above its limit at low speed, and the controller holds the frequency above
it). A request below ``Q_min`` cannot be delivered at that condition, and the
models do not run the unit for it: the row is the family's off state.

The row of such a request
-------------------------
* ``hp_is_on`` is false; every heat, flow and electrical rate is zero, as on
  the off row of a zero request; the whole request is unmet (``Q_unmet [W]``
  of the space-conditioning models equals the request's magnitude; a
  boiler's ``Q_request [W]`` is the request and ``Q_ref_tank [W]`` is zero).
* ``failure_reason == "compressor_min_speed"`` (:data:`BELOW_MIN_CAPACITY`)
  says why the unit is off, ``capacity_clamped == "min"`` that the request
  lay below the bottom of the range, and ``capacity_binding`` what set the
  bottom there (``"compressor"``: the minimum speed; ``"discharge_temperature"``
  and the like: the envelope).
* ``Q_min [W]`` (:data:`MIN_CAPACITY_KEY`) is the magnitude of the smallest
  continuous duty at that condition, for diagnosis. Every other row has NaN
  there.
* Ratio columns -- the COPs and the exergy efficiencies -- are NaN, as on
  every off row: there is no heat and no power, and 0/0 has no value. Zero
  would claim a unit that drew power and delivered nothing. A COP over a run
  is the ratio of the summed heat to the summed power, which an off step
  leaves alone either way. Exergy *flows* of the off row are zero.
* ``converged`` is false, as on every off row with a ``failure_reason``.

Where ``Q_min`` comes from
--------------------------
The operating point a request is answered with is the one the family's
search ranks best (:mod:`tmhp._opt_utils`); where the best candidate sits on
the compressor's speed floor and delivers more than the request, no
continuous operating point of the request is preferred to it, and its
delivery is ``Q_min``. The smallest duty the envelope admits at low speed is
found by the envelope's own search
(:func:`tmhp.compressor_envelope.raise_duty_within_envelope`). Either way a
request at or above ``Q_min`` runs continuously: nothing changes there.

Dynamic runs
------------
A step whose request is below ``Q_min`` is an off step: the unit adds no heat
to the room, the ground or the tank in it, and the state carried to the next
step (borehole history, tank temperature) follows from that, as after any
other off step. A boiler's tank thermostat still switches the compressor on
and off inside a step (``runtime_fraction [-]`` of its dynamic rows); while
it runs, the compressor runs at a duty at or above ``Q_min``.
"""

from __future__ import annotations

import inspect
import math
from collections.abc import Callable, Mapping
from functools import wraps
from typing import Any, TypeVar, cast

__all__ = [
    "BELOW_MIN_CAPACITY",
    "MIN_CAPACITY_KEY",
    "MIN_CAPACITY_RTOL",
    "below_min_capacity",
    "is_below_min_capacity",
    "mark_below_min_capacity",
    "steady_min_capacity",
    "zero_rates",
]

_F = TypeVar("_F", bound=Callable[..., Any])

#: ``failure_reason`` of a row whose request is below the smallest continuous duty.
BELOW_MIN_CAPACITY = "compressor_min_speed"
#: Smallest continuous duty at the row's condition [W] (magnitude; NaN on every other row).
MIN_CAPACITY_KEY = "Q_min [W]"
#: Relative margin by which a running row on the bottom of the range may
#: deliver more than its request and still be the request met. A search
#: tolerance, not a property of the machine: the operating-point searches
#: locate a point to 1e-3 K of approach and 0.1 W of input, and a request a
#: little above the smallest continuous duty can end on a floor candidate that
#: delivers it plus that much (default 4 kW air-to-air unit at 30/26 degC:
#: 1,720.893 W for 1,720.860 W asked, 2e-5 above).
MIN_CAPACITY_RTOL = 1e-4


def _running(result: Mapping[str, Any]) -> bool:
    return bool(result.get("hp_is_on", False)) and result.get("failure_reason", "none") == "none"


def below_min_capacity(result: dict, request: float, delivered_key: str) -> float | None:
    """``Q_min`` [W] of a solved row whose request is below it, else ``None``.

    The row is a running operating point on the bottom of the range
    (``capacity_clamped == "min"``: the compressor's speed floor, or the
    smallest duty the envelope admits) that delivers more than a request
    above zero, by more than :data:`MIN_CAPACITY_RTOL` of its delivery.
    ``request`` and the delivered heat are compared as magnitudes. A floor
    row within that margin meets its request: it is continuous operation,
    and its ``capacity_clamped`` is set to ``None`` here (in place).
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
    """Whether ``result`` is the off row of a request below the smallest continuous duty."""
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
        if key.startswith(("cop", "X_eff")):
            result[key] = math.nan
        elif key.endswith(_RATE_UNITS) and math.isfinite(float(value)):
            result[key] = 0.0
    result["hp_is_on"] = False
    return result


def mark_below_min_capacity(off_row: dict, q_min: float, binding: str | None = None) -> dict:
    """Make the family's off row ``off_row`` the row of a request below ``q_min`` (in place).

    ``binding`` is what set the bottom of the range (the ``capacity_binding``
    of the solved row; ``None`` is the speed floor, ``"compressor"``).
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


def steady_min_capacity(duty_arg: str, delivered_key: str = "Q_ref_tank [W]") -> Callable[[_F], _F]:
    """Decorate a boiler's ``analyze_steady`` with the bottom of its range.

    The decorated method is solved as before. A row that runs on the bottom
    of the range above the request (:func:`below_min_capacity`) is replaced
    by the method's own off row -- the same call with a zero duty -- marked
    with :func:`mark_below_min_capacity`. Every row is then handed to the
    model's ``_report_part_load(result, request)``. The decorator sits
    outside the envelope's duty search
    (:func:`tmhp.compressor_envelope.steady_envelope`), whose trial solves
    must see the running rows, and inside the frost mean
    (:func:`tmhp.defrost.steady_defrost`), whose frost-free solves it
    answers.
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
