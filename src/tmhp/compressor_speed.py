"""Compressor speed-envelope guard (capacity based).

A variable-speed compressor can only deliver duties inside the band spanned by
its speed range. Below ``rps_min`` the machine still turns at ``rps_min``; it
does not stop modulating and it does not fail. Asking such a machine for less
than that minimum is therefore an ordinary operating situation -- the request
lies below what the machine delivers continuously, and the system models
answer it with the unit off (:mod:`tmhp.min_capacity`) -- not a numerical
failure.

The speed search itself is a one-dimensional root find on

    residual(rps) = Q_delivered(rps) - Q_request

which is increasing on its lower-speed branch; polynomials may turn down. When the requested duty lies
outside the deliverable band the residual keeps the same sign across the whole
interval, so a bracketing solver such as :func:`scipy.optimize.brentq` has no
root to find and raises. That exception means *the solution is outside the
interval*, which is a statement about the machine, not about the solver.

:func:`solve_compressor_speed` separates the two cases. Out-of-band requests are
**clamped** onto the nearest speed bound and reported as converged, tagged with
:data:`CAPACITY_CLAMPED_MIN` / :data:`CAPACITY_CLAMPED_MAX` so callers can tell
that the delivered duty differs from the requested one. With a residual valid at
every speed, only a genuine solver breakdown inside a valid bracket is reported
as non-converged.

The efficiencies may have no value at some speeds (a
:class:`~tmhp.compressor_efficiency.CompressorMapScale` whose ``k_f`` takes the
heat-loss share to one at low speed, or a fit of the caller's outside its
domain). When the search has met such a speed and not the request, it samples
the range at :data:`_SPEED_SAMPLES` + 1 speeds and searches each stretch of
valid speeds on its own. Just above a speed at which the overall efficiency
reaches zero (a fit of the caller's may have one, the default map has none), the
compressor's own heat makes the heating duty very large and falling with speed;
in such a stretch the solution taken is the one on the rising branch that
follows. A stretch that falls up to its last speed has no such branch, as with
an ``rps_max`` below the speed of the least duty; there the solution on the
falling branch is taken, at a low efficiency. A valid ``rps_min`` that already
delivers more than the request is still the answer
(:data:`CAPACITY_CLAMPED_MIN`), whatever its efficiency. A stretch, a gap
between two, or a dip of the residual below zero that is narrower than the
sampling step can be missed, and a solution the first search finds is kept
without looking for a slower one in another stretch. A request between the
duties on the two sides of a gap, or below the least duty when ``rps_min``
itself is invalid, is reported as non-converged.

This mirrors the floor/ceiling split already used for the pressure-ratio
envelope in :mod:`tmhp.compressor_envelope`, and is shared by every heat-pump
model that solves for compressor speed so the semantics stay consistent.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import NamedTuple

import CoolProp.CoolProp as CP
import numpy as np
from scipy.optimize import brentq, minimize_scalar

from .compressor_efficiency import CompressorMapScale, compression_work, discharge_enthalpy, resolve_scale

__all__ = [
    "solve_compressor_speed",
    "refrigerant_aware_displacement",
    "RatedPoint",
    "RATED_POINT_AIR_TO_WATER",
    "RATED_POINT_AIR_TO_AIR",
    "CAPACITY_CLAMPED_MIN",
    "CAPACITY_CLAMPED_MAX",
]

#: Clamp code: request below the duty deliverable at ``rps_min``.
CAPACITY_CLAMPED_MIN = "min"
#: Clamp code: request above the duty deliverable at ``rps_max``.
CAPACITY_CLAMPED_MAX = "max"

#: Intervals the speed range is divided into when the residual has no value at some speeds.
_SPEED_SAMPLES = 64
#: How closely the edge between a valid and an invalid speed is located [rev/s].
_EDGE_TOL_RPS = 1e-6


class RatedPoint(NamedTuple):
    """The condition at which a nameplate capacity is declared.

    A compressor is sized so that it delivers the nameplate capacity at the
    nameplate condition while running at its rated speed. Both halves of that
    sentence have to be declared before a displacement can be derived, and
    which duty the nameplate refers to differs by equipment class: an
    air-to-water unit is sold on its heating output, an air-to-air unit on its
    cooling output.
    """

    #: Saturated evaporating temperature at the rating point [degC].
    T_evap_C: float
    #: Saturated condensing temperature at the rating point [degC].
    T_cond_C: float
    #: Compressor speed at the rating point [rev/s].
    rps: float
    #: Which duty the nameplate capacity denotes: ``"heating"`` (condenser) or
    #: ``"cooling"`` (evaporator).
    duty: str
    #: Human-readable provenance, quoted in documentation.
    basis: str


#: Air-to-water rating point, EN 14511 A7/W35: outdoor air 7 degC, leaving
#: water 35 degC. The saturation temperatures below are that condition seen
#: from the refrigerant side with ordinary approach temperatures.
#:
#: The rated speed is not a guess. Inverting this relation against the nine
#: Panasonic Aquarea units whose compressor displacement is published by the
#: manufacturer's compressor division (R32 42.0 / 65.0, R290 81.0, R410A 42.4 /
#: 65.0 cm^3/rev) gives a median rated speed of 42 rev/s. At a fixed capacity
#: the three refrigerants agree to within 5 % -- the physics carries the fluid
#: dependence on its own. The residual scatter is the manufacturers' practice
#: of sharing one compressor across adjacent capacity steps (the 9 and 12 kW
#: units of every one of those three lines use the same machine), not an error
#: in the rule.
RATED_POINT_AIR_TO_WATER = RatedPoint(T_evap_C=1.0, T_cond_C=40.0, rps=40.0, duty="heating", basis="EN 14511 A7/W35")

#: How far below the critical temperature a rating point is pulled when the
#: working fluid has no saturation state at the declared condition [K].
CRITICAL_MARGIN_K = 5.0

#: Air-to-air rating point, ISO 5151 T1 cooling: outdoor 35 degC, indoor 27/19
#: degC. Rated speed from the Daikin SL-series service manual, which publishes
#: rated compressor frequency in place of displacement (52 rev/s cooling for
#: the 2.5 kW class, 72 for the 3.5 kW class).
#:
#: This is the weaker of the two rated points, in three separate ways, and the
#: air-to-air documentation says so:
#:
#: * 60 rev/s is neither of the two published figures, nor their mean. It is a
#:   round number inside the interval they span, and displacement is exactly
#:   inversely proportional to it -- so the honest bracket is about +/-17 %.
#: * A study that also hands this number to an efficiency model written in
#:   speed relative to the rated speed perturbs the displacement and the
#:   efficiency shape together. (The heat-pump models do not: they solve their
#:   own rated speed at the rating condition, :mod:`tmhp.reference_state`.)
#: * ISO 5151 T1 declares *air* states. The saturation temperatures below are
#:   that condition seen from the refrigerant side, but the approach
#:   temperatures used to get there are not derived anywhere.
#:
#: Unlike the air-to-water point there is no published displacement to invert
#: against: no air-to-air catalogue in the validation set prints one, so every
#: air-to-air unit runs on the derived value with nothing closing the loop.
RATED_POINT_AIR_TO_AIR = RatedPoint(T_evap_C=10.0, T_cond_C=50.0, rps=60.0, duty="cooling", basis="ISO 5151 T1")


def refrigerant_aware_displacement(
    hp_capacity: float,
    refrigerant: str = "R32",
    rated_point: RatedPoint = RATED_POINT_AIR_TO_WATER,
    *,
    dT_superheat: float = 5.0,
    dT_subcool: float = 5.0,
    eta_v: float | None = None,
    compressor_scale: CompressorMapScale | None = None,
) -> float:
    r"""Swept compressor displacement implied by a nameplate capacity [m^3/rev].

    The machine has to move enough refrigerant to carry the nameplate duty at
    the nameplate condition:

    .. math::

        \dot m = \frac{\dot Q_{\mathrm{nom}}}{\Delta h},
        \qquad
        V_{\mathrm{disp}}
            = \frac{\dot m}{\rho_{1}\, \eta_{v}\, n_{\mathrm{rated}}}

    where :math:`\rho_1` is the suction density and :math:`\Delta h` is the
    enthalpy change across whichever heat exchanger the nameplate refers to --
    the evaporator for a cooling rating, the condenser for a heating rating
    (whose enthalpy change includes the compressor's
    ``(1 - f_loss) (h_2s - h_1) / eta_ov``).
    Both come from CoolProp at the declared rating point, so the dependence on
    the working fluid is pure fluid property and not a tabulated coefficient.
    That dependence is large: at a common rating point the displacement needed
    per kilowatt runs from about 3.1 cm^3/rev for R32 to 8.4 for R1234yf.

    The quantity carrying the most uncertainty is the rated speed, to which the
    result is exactly inversely proportional. It is declared per equipment
    class in :data:`RATED_POINT_AIR_TO_WATER` / :data:`RATED_POINT_AIR_TO_AIR`
    with its provenance, and a caller who knows the machine should pass
    ``V_cmp_ref`` explicitly instead.

    Displacement and ``rps_min`` jointly fix the lowest duty a machine can
    deliver, so an oversized displacement shows up as a unit that cannot
    modulate rather than as an error at the rating point: the speed solver
    absorbs a displacement error into speed, and the steady-state COP moves
    only through the speed dependence of the efficiencies.

    Parameters
    ----------
    hp_capacity
        Nameplate capacity [W], interpreted as the duty named by
        ``rated_point.duty``.
    refrigerant
        CoolProp fluid name, or a mixture specification such as
        ``"HEOS::R32[0.829248]&R1234yf[0.170752]"`` for a blend CoolProp does
        not know by name.
    rated_point
        The declared rating condition and rated speed.
    dT_superheat, dT_subcool
        Suction superheat and liquid subcooling at the rating point [K].
    eta_v
        Volumetric efficiency at the rating point; ``None``: the default map
        (:mod:`tmhp.compressor_efficiency`) under ``compressor_scale`` at the
        rating point's pressure ratio and speed.
    compressor_scale
        Scale factors on the default maps (``None``: the maps as they are).
        A heating rating also takes ``eta_ov`` and ``f_loss`` from them, for
        the condenser's share of the compressor input.
    """
    T_evap_K = rated_point.T_evap_C + 273.15
    T_cond_K = rated_point.T_cond_C + 273.15

    # A rating point is declared for the subcritical equipment classes TMHP
    # models. A fluid whose critical temperature is below the declared
    # condensing temperature -- carbon dioxide above all -- has no saturation
    # state there, so the rating point is pulled below the critical point
    # rather than letting the property call fail. The displacement that comes
    # out is still the right order for such a fluid, because its volumetric
    # capacity is what dominates; a transcritical gas cooler is not modelled
    # and a caller sizing one should pass `V_cmp_ref` directly.
    T_crit_K = CP.PropsSI("Tcrit", refrigerant)
    if T_cond_K > T_crit_K - CRITICAL_MARGIN_K:
        T_cond_K = T_crit_K - CRITICAL_MARGIN_K
    if T_evap_K > T_cond_K - 1.0:
        T_evap_K = T_cond_K - 1.0

    p_evap = CP.PropsSI("P", "T", T_evap_K, "Q", 1, refrigerant)
    p_cond = CP.PropsSI("P", "T", T_cond_K, "Q", 1, refrigerant)

    T_suction_K = min(T_evap_K + dT_superheat, T_cond_K - 0.5)
    h_suction = CP.PropsSI("H", "T", T_suction_K, "P", p_evap, refrigerant)
    s_suction = CP.PropsSI("S", "T", T_suction_K, "P", p_evap, refrigerant)
    rho_suction = CP.PropsSI("D", "T", T_suction_K, "P", p_evap, refrigerant)

    h_liquid = CP.PropsSI("H", "T", max(T_cond_K - dT_subcool, T_evap_K + 0.5), "P", p_cond, refrigerant)
    h_discharge_isen = CP.PropsSI("H", "P", p_cond, "S", s_suction, refrigerant)

    dh_evaporator = h_suction - h_liquid
    if rated_point.duty not in ("heating", "cooling"):  # pragma: no cover -- guarded by the RatedPoint contract
        raise ValueError(f"rated_point.duty must be 'heating' or 'cooling', got {rated_point.duty!r}")
    maps = None
    if eta_v is None or rated_point.duty == "heating":
        scale = resolve_scale(compressor_scale)
        work = compression_work(rho_suction, h_suction, h_discharge_isen)
        maps = scale.evaluate(p_cond / p_evap, rated_point.rps, p_cond, work)
    volumetric = maps.eta_v if eta_v is None else float(eta_v)  # type: ignore[union-attr]

    if rated_point.duty == "cooling":
        dh_nameplate = dh_evaporator
    else:
        assert maps is not None
        # the gas's enthalpy rise from the compressor's energy balance
        dh_compression = discharge_enthalpy(h_suction, h_discharge_isen, maps.eta_ov, maps.f_loss) - h_suction
        dh_nameplate = dh_evaporator + dh_compression

    mass_flow = hp_capacity / dh_nameplate
    return float(mass_flow / (rho_suction * volumetric * rated_point.rps))


def _largest_residual(value: Callable[[float], float], low: float, high: float) -> tuple[float, float, bool]:
    """The speed of the largest residual between two, that residual, and whether an invalid speed was met.

    After an invalid speed SciPy's parabolic step is not a number, and SciPy takes a golden-section step
    instead. Its warning about that says nothing; one that the residual itself raises still reaches the caller,
    and so does an error where the caller has NumPy raise one.
    """
    callers_errstate = np.geterr()
    met_invalid = False

    def objective(rps: float) -> float:
        nonlocal met_invalid
        if not met_invalid:
            result = value(rps)
        else:
            with np.errstate(**callers_errstate):
                result = value(rps)
        if not math.isfinite(result):
            met_invalid = True
            if callers_errstate["invalid"] != "raise":
                np.seterr(invalid="ignore")
        return -result

    with np.errstate():  # puts the caller's settings back
        peak = minimize_scalar(objective, bounds=(low, high), method="bounded")
    # ``peak.fun`` is the objective at ``peak.x`` -- minus the residual there --
    # so the residual at the peak is already known.
    return float(peak.x), -float(peak.fun), met_invalid


def _search_valid_speeds(
    value: Callable[[float], float], rps_min: float, rps_max: float
) -> tuple[float | None, float, float]:
    """Search the valid speeds of a residual that has no value at some others.

    ``value`` answers ``-inf`` at an invalid speed. The range is sampled, the
    edges of each stretch of valid samples are located by bisection, and the
    stretches are searched from the lowest speed up. A stretch that starts above
    zero and falls before it rises is searched from the turn on, one that
    only falls as a whole. Returns the first root (``None`` if there is none) and the speed with the largest
    residual among those searched, with that residual.
    """

    def strict(rps: float) -> float:
        result = value(rps)
        if not math.isfinite(result):
            raise ValueError(f"no residual at {rps:g} rev/s")
        return result

    def root(left: tuple[float, float], right: tuple[float, float]) -> float | None:
        """A root between two valid speeds whose residuals differ in sign, unless the solver meets an invalid one."""
        for rps, residual_there in (left, right):
            if residual_there == 0:
                return rps
        if (left[1] < 0) == (right[1] < 0):
            return None
        try:
            return float(brentq(strict, left[0], right[0]))
        except ValueError:
            return None

    def edge(valid: tuple[float, float], invalid: float) -> tuple[float, float]:
        """The last valid speed on the way from ``valid`` to ``invalid``, with its residual."""
        while abs(invalid - valid[0]) > _EDGE_TOL_RPS:
            middle = 0.5 * (valid[0] + invalid)
            residual_there = value(middle)
            if math.isfinite(residual_there):
                valid = (middle, residual_there)
            else:
                invalid = middle
        return valid

    speeds = [float(rps) for rps in np.linspace(rps_min, rps_max, _SPEED_SAMPLES + 1)]
    samples = [(rps, value(rps)) for rps in speeds]
    stretches: list[list[tuple[float, float]]] = []
    for k, sample in enumerate(samples):
        if not math.isfinite(sample[1]):
            continue
        if k == 0 or not math.isfinite(samples[k - 1][1]):
            stretches.append([edge(sample, speeds[k - 1])] if k else [])
        stretches[-1].append(sample)
        if k < _SPEED_SAMPLES and not math.isfinite(samples[k + 1][1]):
            stretches[-1].append(edge(sample, speeds[k + 1]))

    best = (rps_min, -math.inf)
    for points in stretches:
        if points[0][1] > 0:  # near zero efficiency the duty is the compressor's own heat, and falls with speed
            turn = next((i for i in range(len(points) - 1) if points[i + 1][1] > points[i][1]), 0)
            points = points[turn:]
        for left, right in zip(points, points[1:], strict=False):
            if (found := root(left, right)) is not None:
                return found, found, 0.0
        # The residual may reach zero between two samples: sharpen the largest one.
        k = max(range(len(points)), key=lambda i: points[i][1])
        top, low, high = points[k], points[max(k - 1, 0)], points[min(k + 1, len(points) - 1)]
        if low[0] < high[0]:
            top = max(top, _largest_residual(value, low[0], high[0])[:2], key=lambda point: point[1])
            if (found := root(low, top)) is not None:
                return found, found, 0.0
        best = max(best, top, key=lambda point: point[1])
    return None, *best


def solve_compressor_speed(
    residual: Callable[[float], float],
    rps_min: float,
    rps_max: float,
) -> tuple[float, bool, str | None]:
    """Solve for the compressor speed that meets a requested duty.

    Parameters
    ----------
    residual
        ``residual(rps) = Q_delivered(rps) - Q_request`` [W]. Must be
        increasing on its lower-speed branch, except just above an invalid
        speed; polynomials may turn down. A speed at which it raises
        ``ValueError`` or is not finite is one the machine cannot run at.
    rps_min, rps_max
        Compressor speed search bounds [rev/s].

    Returns
    -------
    tuple[float, bool, str | None]
        ``(rps, converged, capacity_clamped)``.

        ``capacity_clamped`` is :data:`CAPACITY_CLAMPED_MIN` when the request
        was below the duty available at ``rps_min`` (the machine delivers more
        than asked), :data:`CAPACITY_CLAMPED_MAX` when it was above the duty
        available at ``rps_max``, or at any valid speed (the machine delivers
        less than asked), and ``None`` when the request was met exactly.
        ``converged`` is ``False`` when no speed was found and the request is
        not outside the band as above: a numerical problem, or speeds at which
        the residual has no value (every speed, a gap the request falls in, or
        ``rps_min`` with a request below the least duty of the valid speeds).
    """

    def value(rps: float) -> float:
        try:
            result = float(residual(rps))
            return result if math.isfinite(result) else -math.inf
        except ValueError:
            return -math.inf

    def bracketed(left: float, f_left: float, right: float, f_right: float) -> Callable[[float], float]:
        """``residual`` that answers its two bracket ends from the values in hand.

        ``brentq`` evaluates both ends of its bracket first; the residual at
        each is the number already computed above, so it is not computed again.
        Interior points still go to ``residual`` itself, and an error it raises
        there still reaches the caller.
        """

        def known(rps: float) -> float:
            if rps == left:
                return f_left
            if rps == right:
                return f_right
            result = residual(rps)
            if not math.isfinite(result):  # -inf would pass for a sign change at the edge of a gap
                raise ValueError(f"no residual at {rps:g} rev/s")
            return result

        return known

    low = value(rps_min)
    if not math.isfinite(low):
        found, n_best, f_best = _search_valid_speeds(value, rps_min, rps_max)
        if found is not None:
            return found, True, None
        if math.isfinite(f_best) and f_best < 0:
            return n_best, True, CAPACITY_CLAMPED_MAX
        return rps_min, False, None  # no valid speed, or more than the request at the lowest one
    if low > 0:
        return rps_min, True, CAPACITY_CLAMPED_MIN
    if low == 0:
        return rps_min, True, None
    high = value(rps_max)
    if math.isfinite(high) and high >= 0:
        try:
            return brentq(bracketed(rps_min, low, rps_max, high), rps_min, rps_max), True, None
        except ValueError:
            found, _, _ = _search_valid_speeds(value, rps_min, rps_max)
            if found is not None:
                return found, True, None
            bound = rps_min if abs(low) < abs(high) else rps_max
            return bound, False, None
    # A caller's efficiency model (a polynomial fit, say) may turn the
    # delivered duty down or become invalid at high N. Locate the maximum and
    # solve its rising branch.
    n_peak, f_peak, met_invalid = _largest_residual(value, rps_min, rps_max)
    met_invalid = met_invalid or not math.isfinite(high)
    if f_peak >= 0:
        try:
            return brentq(bracketed(rps_min, low, n_peak, f_peak), rps_min, n_peak), True, None
        except ValueError:  # an invalid speed below the peak
            met_invalid = True
    if met_invalid:
        # The search above assumes one valid stretch and can stop beside a root or in an invalid one.
        found, n_best, f_best = _search_valid_speeds(value, rps_min, rps_max)
        if found is not None:
            return found, True, None
        if max(f_peak, f_best) >= 0:  # more than the request on one side of a gap, less on the other
            return rps_min, False, None
        if f_best > f_peak:
            return n_best, True, CAPACITY_CLAMPED_MAX
    # An increasing scalar/custom model retains its exact configured bound.
    if math.isfinite(high) and rps_max - n_peak < 1e-4 and high >= f_peak:
        return rps_max, True, CAPACITY_CLAMPED_MAX
    return n_peak, True, CAPACITY_CLAMPED_MAX
