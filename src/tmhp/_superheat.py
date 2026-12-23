"""Suction superheat, liquid subcooling and the smallest evaporator approach.

One rule for the five cycle-resolved families and the rated state
(:mod:`tmhp.reference_state`). An *approach* is the temperature difference
between the fluid entering a heat exchanger and the refrigerant's saturation
temperature in it.

**Superheat is fixed.** The expansion valve controls the superheat of the
vapour leaving the evaporator. That vapour cannot be hotter than the entering
source fluid less the smallest temperature difference the exchanger works with,
``dT_hx_min``, so the superheat ``dT_superheat`` needs an evaporator approach
of at least ``dT_superheat + dT_hx_min`` (:func:`evaporator_approach_min`). A
heat exchanger with area to spare would carry the duty at a smaller approach.
The valve then closes until the superheat is back: the refrigerant flow it
passes leaves less liquid in the evaporator, the evaporating temperature falls,
and the area beyond what the duty needs superheats the vapour. The model does
the same: it runs at that smallest approach, the heat transferred is what the
cycle takes, and the exchanger's balance is "can carry at least the duty"
(:func:`spare_evaporator_area`).

**Subcooling follows from the condenser.** Few machines control it. It is what
the refrigerant charge leaves in the condenser, and TMHP has no charge balance,
so only the limit remains that the liquid is no colder than the entering sink
fluid plus ``dT_hx_min`` (:func:`liquid_subcooling`). A small condenser approach
runs with less subcooling and does not stop the unit.

**Discharge-temperature control** (``x_suction_min < 1``) lowers the superheat
on purpose, down to 0 K and then into wet suction, and the limit above applies
to the superheat it holds. A smaller approach is then an operating point where
the control has lowered the superheat to what that approach admits; see
:func:`tmhp.compressor_envelope.superheat_rule`.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

#: Largest evaporator approach the searches of ASHPB, GSHP (ground side), GSHPB and WSHPB try [K].
EVAPORATOR_APPROACH_MAX_K = 20.0

#: ``model._evaporator_floor`` of a search over every approach, whatever superheat it admits. Only the
#: discharge-temperature control's search uses it (:func:`tmhp.compressor_envelope.superheat_rule`).
ANY_APPROACH = -math.inf


def superheat_approach(dT_superheat: float, dT_hx_min: float) -> float:
    """Smallest evaporator approach at which the vapour can leave with ``dT_superheat`` [K]."""
    return dT_superheat + dT_hx_min


def available_superheat(dT_superheat: float, dT_approach: float, dT_hx_min: float) -> float:
    """Suction superheat of a cycle at the evaporator approach ``dT_approach`` [K].

    ``dT_superheat`` at every approach that admits it. Below, the largest
    superheat the approach admits: the state from which the
    discharge-temperature control lowers it, not an operating point by itself.
    """
    if dT_approach >= superheat_approach(dT_superheat, dT_hx_min):
        return dT_superheat
    return max(0.0, dT_approach - dT_hx_min)


def liquid_subcooling(dT_subcool: float, dT_approach: float, dT_hx_min: float) -> float:
    """Liquid subcooling of a cycle at the condenser approach ``dT_approach`` [K].

    ``dT_subcool``, or less where the condenser approach does not admit it:
    the liquid is no colder than the entering sink fluid plus ``dT_hx_min``.
    """
    return min(dT_subcool, max(0.0, dT_approach - dT_hx_min))


def cycle_superheat(model: Any, dT_approach: float) -> float:
    """Suction superheat ``model`` solves a candidate at ``dT_approach`` with [K].

    What the discharge-temperature control holds while it re-solves a
    candidate (``model._superheat_held``), else :func:`available_superheat`.
    """
    held: float | None = model._superheat_held
    if held is not None:
        return held
    return available_superheat(model.dT_superheat, dT_approach, model.dT_hx_min)


def evaporator_approach_min(model: Any, lower: float) -> float:
    """Smallest evaporator approach a search of ``model`` tries [K].

    The search's own lower end ``lower``, or the approach the input superheat
    needs where that is larger. ``model._evaporator_floor`` replaces the latter
    in the discharge-temperature control's search.
    """
    floor: float | None = model._evaporator_floor
    if floor is None:
        floor = superheat_approach(model.dT_superheat, model.dT_hx_min)
    return max(float(lower), floor)


def approach_samples(bounds: tuple[float, float], smallest: float, count: int) -> tuple[float, ...]:
    """``count`` evenly spaced approaches over ``bounds``, with ``smallest`` for the ones below it [K].

    The coarse samples of a search. A result far from ``smallest`` starts from
    the same samples whatever ``smallest`` is.
    """
    return (smallest, *(x for x in np.linspace(*bounds, count).tolist() if x > smallest))


def spare_evaporator_area(model: Any, dT_approach: float, lower: float) -> bool:
    """Whether an evaporator that could carry more than the duty at ``dT_approach`` still runs there.

    True at the smallest approach the superheat admits
    (:func:`evaporator_approach_min`): the area beyond the duty superheats the
    vapour, so the exchanger transfers what the cycle takes. At a larger
    approach the balance is an equality -- spare area there raises the
    evaporating temperature.
    """
    return model._evaporator_floor != ANY_APPROACH and dT_approach <= evaporator_approach_min(model, lower)
