r"""Compressor reference state solved from nominal capacity.

Models normalise the ground heat exchanger refrigerant-side UA by a rated mass
flow (``m_dot_ref / m_dot_ref_rated``). That denominator belongs to one
physical point -- the *reference state* -- and this module computes that point from the
same inputs every model already requires:

.. code-block:: text

    hp_capacity -> V_cmp_ref -> rating condition -> rps_rated -> m_dot_ref_rated

``V_cmp_ref``
    Swept displacement. When the caller gives none, the air-source and
    ground-source space-conditioning models and the air-source,
    ground-source and water-source boilers use
    :func:`tmhp.default_inputs.estimate_displacement` -- the displacement an
    inverter twin-rotary compressor catalogue gives for that capacity and
    refrigerant -- and record it in ``default_input_estimates``. It is a
    representative compressor, not an identification of a real one.
``rating condition``
    A standard (or manufacturer/user) rating point for the model family:
    mode, source- and load-side inlet temperatures, the model's reference
    secondary flows and its rated UA values. It is independent of whatever
    operating condition is simulated afterwards.
``rps_rated``
    The speed at which the model delivers ``hp_capacity`` at the rating
    condition, with the compressor maps evaluated at that actual shaft speed.
``m_dot_ref_rated``
    The refrigerant mass flow of that same state.

Capacity-only initialization constructs a representative compressor; it does
not identify the exact manufacturer compressor.

Solution method
---------------
At the rating condition the duty on the rated side (load side) is known, so
the rated-side saturation temperature follows from the rated-UA heat
exchanger directly. For a trial duty on the other side, the other saturation
temperature follows the same way; the cycle at those two temperatures then
fixes the speed through the bounded root

.. math:: Q_{model}(rps) - Q_{rated} = 0

with the (scaled) compressor maps evaluated at the actual bounded shaft speed.
Heating is parameterized by speed, closing source
mass flow first and then the rated condenser duty; this does not assume a
monotone condenser-duty curve. Variable ground-HX UA is not used here -- it needs
``m_dot_ref_rated``, which is what is being solved for -- so both heat
exchangers use their rated UA at their reference flow.

A rated capacity that needs a speed outside ``[rps_min, rps_max]`` -- or a
rating point the subcritical cycle or the rated heat exchangers cannot reach
-- is reported as :data:`REFERENCE_CAPACITY_INCONSISTENT` instead of being
clamped onto a bound: a clamped speed would deliver a different capacity and
silently redefine the machine. The pressure-ratio envelope is an operating
limit and is not imposed on the rating point; its pressure ratio is reported.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_FLOOR, Context, Decimal, localcontext
from types import MappingProxyType
from typing import Any, Literal

import CoolProp.CoolProp as CP
from scipy.optimize import brentq

from ._superheat import liquid_subcooling, superheat_approach
from .compressor_efficiency import (
    COEFFICIENT_VERSION,
    CompressorMapScale,
    InvalidCompressorEfficiency,
    compression_work,
    resolve_scale,
)
from .compressor_envelope import RATED_SPEED_SEARCH_MAX, check_rated_condensing, default_rps_max
from .compressor_speed import solve_compressor_speed
from .constants import c_a, c_w, rho_a, rho_w
from .default_inputs import (
    DefaultInputEstimate,
    estimate_displacement,
    estimate_max_airflow,
    estimate_rated_LMTD,
)
from .refrigerant import calc_ref_state

__all__ = [
    "REFERENCE_CAPACITY_INCONSISTENT",
    "ReferenceStateMixin",
    "RATING_STANDARDS",
    "HXSide",
    "RatingCondition",
    "ReferenceState",
    "ReferenceStateError",
    "rating_condition",
    "solve_reference_state",
]

#: Failure reason: the rated capacity is not reachable inside the speed
#: envelope (or by the subcritical cycle / rated HX) at the rating condition.
REFERENCE_CAPACITY_INCONSISTENT = "reference_capacity_inconsistent"

Mode = Literal["heating", "cooling"]
Fluid = Literal["air", "water", "tank"]


@dataclass(frozen=True)
class RatingStandard:
    """Inlet temperatures of one standard rating point [deg C]."""

    source_T_C: float
    load_T_C: float
    standard: str


#: Standard rating points per model family and mode.
#:
#: ``source_T_C`` / ``load_T_C`` are the secondary-fluid inlet temperatures.
#: The reference state is solved with dry air coils (sensible heat only), so
#: the wet-bulb conditions of the standards are not used. The boilers'
#: ``load_T_C`` is the standard's water outlet temperature: a plate condenser
#: with circulating water is rated with water entering at the outlet less the
#: rise its rated flow takes at ``hp_capacity``
#: (:func:`tmhp.heat_exchanger.tank_hx_rating_side`); a condenser without
#: circulating water works against a tank at the outlet temperature, the
#: conservative end of the condenser water range.
RATING_STANDARDS: dict[str, dict[str, RatingStandard]] = {
    "ASHP": {
        "cooling": RatingStandard(35.0, 27.0, "ISO 5151:2017 T1 cooling (outdoor 35 °C DB, indoor 27 °C DB)"),
        "heating": RatingStandard(7.0, 20.0, "ISO 5151:2017 H1 heating (outdoor 7 °C DB, indoor 20 °C DB)"),
    },
    "GSHP": {
        "cooling": RatingStandard(
            25.0, 27.0, "ISO 13256-1:2021 ground-loop cooling (liquid entering 25 °C, indoor 27 °C DB)"
        ),
        "heating": RatingStandard(
            0.0, 20.0, "ISO 13256-1:2021 ground-loop heating (liquid entering 0 °C, indoor 20 °C DB)"
        ),
    },
    "ASHPB": {
        "heating": RatingStandard(7.0, 55.0, "EN 14511-2:2022 A7/W55 (outdoor air 7 °C DB, water outlet 55 °C)"),
    },
    "GSHPB": {
        "heating": RatingStandard(0.0, 55.0, "EN 14511-2:2022 B0/W55 (brine inlet 0 °C, water outlet 55 °C)"),
    },
    "WSHPB": {
        "heating": RatingStandard(10.0, 55.0, "EN 14511-2:2022 W10/W55 (water inlet 10 °C, water outlet 55 °C)"),
    },
}


class ReferenceStateError(ValueError):
    """Rated capacity cannot be reached at the rating condition."""

    reason = REFERENCE_CAPACITY_INCONSISTENT

    def __init__(self, message: str):
        super().__init__(f"{REFERENCE_CAPACITY_INCONSISTENT}: {message}")


@dataclass(frozen=True)
class HXSide:
    """Secondary side of one refrigerant heat exchanger at the rating point.

    ``fluid`` is ``"air"`` or ``"water"`` for a single-phase stream crossing a
    constant-saturation-temperature surface (``Q = eps C dT``,
    ``eps = 1 - exp(-UA / C)``), or ``"tank"`` for a boiler condenser without
    circulating water (``Q = UA dT``), as in the models' own cycles.

    ``rho_cp`` is the stream's volumetric heat capacity ``rho c_p``
    [J/(m³ K)]. Left out, the stream is standard air or water (the constants
    of :mod:`tmhp.constants`). A source loop filled with an antifreeze
    mixture is a ``"water"`` (liquid) side that carries the mixture's own
    value -- ``SourceFluid.rho * SourceFluid.cp``, what the model's cycle
    uses on that side -- so that the reference state and the cycle solve the
    rating point with one heat capacity rate. (The default 25 % ethylene
    glycol holds 8 % less heat per litre than water.)
    """

    fluid: Fluid
    T_in_C: float
    UA: float
    volume_flow: float | None = None
    rho_cp: float | None = None

    def __post_init__(self) -> None:
        if not math.isfinite(self.T_in_C):
            raise ValueError("Rating inlet temperature must be finite")
        if not (math.isfinite(self.UA) and self.UA > 0):
            raise ValueError("Rating heat-exchanger UA must be positive and finite")
        if self.fluid != "tank" and not (
            self.volume_flow is not None and math.isfinite(self.volume_flow) and self.volume_flow > 0
        ):
            raise ValueError("Rating reference flow must be positive and finite")
        if self.rho_cp is not None and not (self.fluid != "tank" and math.isfinite(self.rho_cp) and self.rho_cp > 0):
            raise ValueError("Rating stream rho_cp must be positive and finite (and is not used for a tank)")

    @property
    def conductance(self) -> float:
        """Duty per kelvin of approach, ``eps C`` (or ``UA`` for a tank) [W/K]."""
        if self.fluid == "tank":
            return self.UA
        assert self.volume_flow is not None
        rho_cp = self.rho_cp
        if rho_cp is None:
            rho_cp = c_a * rho_a if self.fluid == "air" else c_w * rho_w
        C = rho_cp * self.volume_flow
        return C * (1.0 - math.exp(-self.UA / C))


@dataclass(frozen=True)
class RatingCondition:
    """Rating point: mode, both secondary sides and the standard it follows."""

    mode: Mode
    source: HXSide
    load: HXSide
    standard: str

    def __post_init__(self) -> None:
        if self.mode not in ("heating", "cooling"):
            raise ValueError("Rating mode must be 'heating' or 'cooling'")


@dataclass(frozen=True)
class ReferenceState:
    """Self-consistent compressor reference state."""

    rps_rated: float
    m_dot_ref_rated: float
    condition: RatingCondition
    hp_capacity: float
    V_cmp_ref: float
    T_evap_sat_C: float
    T_cond_sat_C: float
    pressure_ratio: float
    Q_cond: float
    Q_evap: float
    E_cmp_ref: float
    E_cmp: float
    eta_v: float
    eta_ov: float
    f_loss: float
    rps_rated_solved: bool = field(default=True)

    @property
    def cop(self) -> float:
        """Load-side duty over compressor electrical input at the reference state."""
        return self.hp_capacity / self.E_cmp


def rating_condition(
    family: str,
    *,
    source: Callable[[Mode, float], HXSide],
    load: Callable[[Mode, float], HXSide],
    default_mode: Mode,
    overrides: Mapping[str, Any] | RatingCondition | None = None,
) -> RatingCondition:
    """Resolve a family's rating condition, applying caller overrides.

    ``source`` / ``load`` build the model's own heat-exchanger side for a mode
    and an inlet temperature (rated UA, reference flow). ``overrides`` is a
    complete :class:`RatingCondition`, or a mapping with any of ``mode``,
    ``source_T_C``, ``load_T_C`` and ``standard``. Changing ``mode`` switches
    the defaults to that mode's standard point.
    """
    if isinstance(overrides, RatingCondition):
        return overrides
    table = RATING_STANDARDS[family]
    overrides = dict(overrides or {})
    unknown = set(overrides) - {"mode", "source_T_C", "load_T_C", "standard"}
    if unknown:
        raise ValueError(f"Unknown rated_condition keys: {sorted(unknown)}")
    mode = overrides.get("mode", default_mode)
    if mode not in table:
        raise ValueError(f"{family} has no {mode!r} rating condition; available: {sorted(table)}")
    base = table[mode]
    custom = {"source_T_C", "load_T_C"} & set(overrides)
    standard = overrides.get("standard", "user-specified rating condition" if custom else base.standard)
    return RatingCondition(
        mode=mode,
        source=source(mode, float(overrides.get("source_T_C", base.source_T_C))),
        load=load(mode, float(overrides.get("load_T_C", base.load_T_C))),
        standard=standard,
    )


_CACHE: dict[tuple, ReferenceState] = {}
_CACHE_MAX = 256


def solve_reference_state(
    *,
    ref: str,
    V_cmp_ref: float,
    hp_capacity: float,
    condition: RatingCondition,
    compressor_scale: CompressorMapScale | None,
    dT_superheat: float,
    dT_subcool: float,
    dT_hx_min: float,
    rps_min: float,
    rps_max: float,
    rps_rated: float | None = None,
    cache_key: tuple | None = None,
) -> ReferenceState:
    """Solve the reference state at ``condition``.

    With ``rps_rated=None`` the speed delivering ``hp_capacity`` is solved and
    becomes the rated speed. With an explicit ``rps_rated`` the same state is
    solved with the model's compressor maps, so ``m_dot_ref_rated`` can still
    be derived; ``rps_rated`` itself is then left as supplied.

    ``cache_key`` (hashable, describing the compressor maps) enables a
    process-wide cache, so identical constructions solve once.
    """
    if not all(math.isfinite(v) and v > 0 for v in (V_cmp_ref, hp_capacity)):
        raise ValueError("V_cmp_ref and hp_capacity must be positive and finite")
    key = None
    if cache_key is not None:
        key = (
            ref,
            V_cmp_ref,
            hp_capacity,
            condition,
            dT_superheat,
            dT_subcool,
            dT_hx_min,
            rps_min,
            rps_max,
            rps_rated,
            cache_key,
        )
        if key in _CACHE:
            return _CACHE[key]
    try:
        state = _solve(
            ref=ref,
            V_cmp_ref=V_cmp_ref,
            Q_rated=hp_capacity,
            condition=condition,
            scale=resolve_scale(compressor_scale),
            dT_superheat=dT_superheat,
            dT_subcool=dT_subcool,
            dT_hx_min=dT_hx_min,
            rps_bounds=(rps_min, rps_max),
            rps_rated=rps_rated,
        )
    except InvalidCompressorEfficiency as exc:
        raise ReferenceStateError(
            f"compressor efficiency out of range at {condition.standard} ({exc}); "
            "supply a supported rated_condition or other compressor scale factors"
        ) from exc
    if key is not None:
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = state
    return state


def _solve(
    *,
    ref: str,
    V_cmp_ref: float,
    Q_rated: float,
    condition: RatingCondition,
    scale: CompressorMapScale,
    dT_superheat: float,
    dT_subcool: float,
    dT_hx_min: float,
    rps_bounds: tuple[float, float],
    rps_rated: float | None,
) -> ReferenceState:
    rps_min, rps_max = rps_bounds
    heating = condition.mode == "heating"
    T_crit_K = float(CP.PropsSI("Tcrit", ref))
    cond_side, evap_side = (condition.load, condition.source) if heating else (condition.source, condition.load)

    def saturation(side: HXSide, duty: float, condenser: bool) -> tuple[float, float]:
        approach = duty / side.conductance
        if not condenser:
            # An evaporator larger than the rated duty needs runs at the approach its superheat needs.
            approach = max(approach, superheat_approach(dT_superheat, dT_hx_min))
        T_sat_K = side.T_in_C + 273.15 + (approach if condenser else -approach)
        return T_sat_K, approach

    def supercritical_condensing(T_cond_K: float) -> ReferenceStateError:
        message = (
            f"condensing temperature {T_cond_K - 273.15:.1f} °C at {condition.standard} is at or above "
            f"the critical temperature of {ref} ({T_crit_K - 273.15:.1f} °C); TMHP cycles are subcritical, "
            "so supply rps_rated (and m_dot_ref_rated) or a rated_condition the cycle can reach"
        )
        if cond_side.T_in_C + 273.15 >= T_crit_K:
            # The heat sink is itself above the critical point: no rating
            # condition or speed of this fluid gives a subcritical condenser.
            message += (
                f". The heat sink ({cond_side.T_in_C:g} °C) is itself above it, so no subcritical cycle of {ref} "
                "serves it (a transcritical heat pump is outside TMHP): choose a subcritical refrigerant, "
                "for example R290, R32 or R134a"
            )
        return ReferenceStateError(message)

    def unreachable_rated_capacity(side: int, duties: list[float], n_speeds: int) -> ReferenceStateError:
        """Every sampled speed delivers more (``side > 0``) or less (``side < 0``) than the rated capacity.

        Stated as what the samples show: a caller's fit with a narrow valid
        domain can still close between them (see the module docstring).
        """
        capacity = _exact_watts(Q_rated)
        seen = (
            f"more than that (at least {_bound_between(min(duties), capacity, above=True)} W)"
            if side > 0
            else f"less than that (at most {_bound_between(max(duties), capacity, above=False)} W)"
        )
        return ReferenceStateError(
            f"hp_capacity={capacity} W at {condition.standard} was not reached at any of the {n_speeds} speeds "
            f"sampled inside rps_min={rps_min:g} .. rps_max={rps_max:g}: the condenser delivers {seen} at each "
            f"(V_cmp_ref={V_cmp_ref:.4g} m3/rev); supply V_cmp_ref or rps_rated consistent with the machine"
        )

    cycle_properties: dict[float, dict[str, Any]] = {}

    def cycle(Q_other: float, rps_fixed: float | None = None, *, evaporator_only: bool = False) -> dict[str, Any]:
        Q_cond, Q_evap = (Q_rated, Q_other) if heating else (Q_other, Q_rated)
        T_cond_K, dT_cond = saturation(cond_side, Q_cond, condenser=True)
        T_evap_K, dT_evap = saturation(evap_side, Q_evap, condenser=False)
        if T_cond_K <= T_evap_K:
            raise ReferenceStateError("condensing temperature not above evaporating temperature")
        if T_cond_K >= T_crit_K:
            raise supercritical_condensing(T_cond_K)
        # Superheat and subcooling follow the models' rule (tmhp._superheat).
        # The ideal-fluid state depends on HX duty, not trial speed. Reuse it
        # within this one solve when adaptive speed trials revisit a duty.
        if Q_other not in cycle_properties:
            cycle_properties[Q_other] = calc_ref_state(
                T_evap_K=T_evap_K,
                T_cond_K=T_cond_K,
                refrigerant=ref,
                eta_ov=1.0,
                f_loss=0.0,
                mode=condition.mode,
                dT_superheat=dT_superheat,
                dT_subcool=liquid_subcooling(dT_subcool, dT_cond, dT_hx_min),
                is_active=True,
            )
        states = cycle_properties[Q_other]
        P_cond = states["P_ref_cmp_out [Pa]"]
        PR = P_cond / states["P_ref_cmp_in [Pa]"]
        h1 = states["h_ref_cmp_in [J/kg]"]
        h2s = states["h_ref_cmp_out [J/kg]"]
        dh_isen = h2s - h1
        h3 = states["h_ref_exp_in [J/kg]"]
        h4 = states["h_ref_exp_out [J/kg]"]
        rho = states["rho_ref_cmp_in [kg/m3]"]
        # The states were solved with eta_ov = 1 and f_loss = 0, so
        # h_ref_cmp_out is the isentropic discharge enthalpy.
        work = compression_work(rho, h1, h2s)

        def duties(rps: float) -> tuple[float, float, float, Any]:
            eta = scale.evaluate(PR, rps, P_cond, work)
            m_dot = V_cmp_ref * rho * eta.eta_v * rps
            # energy balance: h2 = h1 + (E_cmp - Q_cmp_loss) / m_dot
            h2 = h1 + (1.0 - eta.f_loss) * dh_isen / eta.eta_ov
            return m_dot, m_dot * (h2 - h3), m_dot * (h1 - h4), eta

        def residual(rps: float) -> float:
            # Evaporator duty fixes mass flow without the overall efficiency.
            # With raw speed-dependent maps, condenser duty can decrease before
            # rising again, so its value at rps_min is not a lower capacity
            # bound.
            eta = scale.evaluate(PR, rps, P_cond, work)
            m_dot = V_cmp_ref * rho * eta.eta_v * rps
            return float(m_dot * (h1 - h4) - Q_evap)

        if rps_fixed is not None and evaporator_only:
            return {"Q_evap": residual(rps_fixed) + Q_evap}
        if rps_fixed is None:
            rps, converged, clamped = solve_compressor_speed(residual, rps_min, rps_max)
        else:
            rps, converged, clamped = rps_fixed, True, None
        in_range = converged and clamped is None
        if not in_range:
            raise ReferenceStateError(
                f"reference evaporator duty={Q_evap:g} W is outside the reachable "
                f"speed range rps_min={rps_min:g} .. rps_max={rps_max:g} "
                f"(V_cmp_ref={V_cmp_ref:.4g} m3/rev)"
            )
        m_dot, Q_cond_c, Q_evap_c, eta = duties(rps)
        return {
            "rps": rps,
            "in_range": in_range,
            "m_dot": m_dot,
            "Q_cond": Q_cond_c,
            "Q_evap": Q_evap_c,
            "PR": PR,
            "dh_isen": dh_isen,
            "eta": eta,
            "T_cond_K": T_cond_K,
            "T_evap_K": T_evap_K,
        }

    # Heating: the evaporator takes Q_rated less the compressor work.
    # Cooling: the condenser rejects Q_rated plus the compressor work.
    lo, hi = (1e-3 * Q_rated, Q_rated) if heating else (Q_rated, 4.0 * Q_rated)
    if heating:
        # Parameterize the actual bounded speed, rather than assuming that
        # condenser duty increases from rps_min. This also retains reference
        # solutions on the descending mass-flow branch of a caller's fit.
        speed_states: dict[float, dict[str, Any]] = {}
        # Per sampled speed with a finite balance: +1 if the condenser there
        # delivers more than the rated capacity, -1 if less.
        speed_verdicts: dict[float, int] = {}
        sampled_speeds: set[float] = set()

        def at_speed(rps: float) -> dict[str, Any]:
            if rps in speed_states:
                return speed_states[rps]

            def evaporator_balance(Q_source: float) -> float:
                return float(cycle(Q_source, rps, evaporator_only=True)["Q_evap"]) - Q_source

            bracket = _evaluable_bracket(evaporator_balance, lo, hi, endpoints_first=True, max_subdivisions=128)
            Q_source = _root_in_bracket(evaporator_balance, bracket, Q_rated)
            state = cycle(Q_source, rps)
            speed_states[rps] = state
            return state

        def heating_balance(rps: float) -> float:
            sampled_speeds.add(rps)
            residual = float(at_speed(rps)["Q_cond"]) - Q_rated
            if math.isfinite(residual) and residual != 0:
                speed_verdicts[rps] = 1 if residual > 0 else -1
            return residual

        # The rated condensing temperature is fixed by the rated duty: refuse a
        # supercritical one here, with its reason, rather than as a speed
        # bracket that found no finite balance.
        T_cond_rated_K, _ = saturation(cond_side, Q_rated, condenser=True)
        if T_cond_rated_K >= T_crit_K:
            raise supercritical_condensing(T_cond_rated_K)
        try:
            bracket = _evaluable_bracket(heating_balance, rps_min, rps_max)
        except ReferenceStateError as exc:
            verdicts = {speed_verdicts[rps] for rps in sampled_speeds if rps in speed_verdicts}
            if sampled_speeds and sampled_speeds <= speed_verdicts.keys() and len(verdicts) == 1:
                # Every sampled speed has a finite balance, all on the same
                # side: report that, not a failed bracket, which reads like an
                # unphysical state.
                duties = [float(speed_states[rps]["Q_cond"]) for rps in sampled_speeds]
                raise unreachable_rated_capacity(verdicts.pop(), duties, len(sampled_speeds)) from exc
            raise ReferenceStateError(
                f"hp_capacity={Q_rated:g} W could not bracket a finite reference balance inside rps_min={rps_min:g} "
                f".. rps_max={rps_max:g} at {condition.standard} ({exc})"
            ) from exc
        speed = _root_in_bracket(heating_balance, bracket, rps_max)
        c = at_speed(speed)
    else:

        def cooling_balance(Q_other: float) -> float:
            return float(cycle(Q_other)["Q_cond"]) - Q_other

        bracket = _evaluable_bracket(cooling_balance, lo, hi)
        Q_other = _root_in_bracket(cooling_balance, bracket, Q_rated)
        c = cycle(Q_other)

    Q_cond_hx = cond_side.conductance * (c["T_cond_K"] - 273.15 - cond_side.T_in_C)
    Q_evap_hx = evap_side.conductance * (evap_side.T_in_C + 273.15 - c["T_evap_K"])
    # At the smallest evaporator approach the exchanger can carry more than the duty.
    Q_evap_carried = max(c["Q_evap"], evap_side.conductance * superheat_approach(dT_superheat, dT_hx_min))
    closure_residuals = (abs(c["Q_cond"] - Q_cond_hx), abs(Q_evap_carried - Q_evap_hx))
    if not all(math.isfinite(value) and value <= 1e-9 * Q_rated for value in closure_residuals):
        raise ReferenceStateError("reference heat exchangers did not close the energy balance")

    if not c["in_range"]:
        raise ReferenceStateError(
            f"hp_capacity={Q_rated:g} W at {condition.standard} needs {c['rps']:.3g} rev/s, "
            f"outside rps_min={rps_min:g} .. rps_max={rps_max:g} "
            f"(V_cmp_ref={V_cmp_ref:.4g} m3/rev); supply V_cmp_ref or rps_rated consistent with the machine"
        )
    rps_ref = c["rps"]
    eta = c["eta"]
    # gas enthalpy rise m_dot (h2 - h1), and the electrical input m_dot (h2s - h1) / eta_ov
    E_cmp_ref = c["Q_cond"] - c["Q_evap"]
    return ReferenceState(
        rps_rated=rps_ref if rps_rated is None else rps_rated,
        m_dot_ref_rated=c["m_dot"],
        condition=condition,
        hp_capacity=Q_rated,
        V_cmp_ref=V_cmp_ref,
        T_evap_sat_C=c["T_evap_K"] - 273.15,
        T_cond_sat_C=c["T_cond_K"] - 273.15,
        pressure_ratio=c["PR"],
        Q_cond=c["Q_cond"],
        Q_evap=c["Q_evap"],
        E_cmp_ref=E_cmp_ref,
        E_cmp=c["m_dot"] * c["dh_isen"] / eta.eta_ov,
        eta_v=eta.eta_v,
        eta_ov=eta.eta_ov,
        f_loss=eta.f_loss,
        rps_rated_solved=rps_rated is None,
    )


def _evaluable_bracket(
    f: Callable[[float], float],
    lo: float,
    hi: float,
    *,
    endpoints_first: bool = False,
    max_subdivisions: int = 1024,
) -> tuple[float, float]:
    """Find adjacent actual, evaluable residuals with opposing signs.

    A caller's fit can be invalid at an endpoint but valid inside the interval.
    Halving that endpoint can jump past a root. Invalid evaluations break a
    bracket instead of contributing a synthetic residual.
    """
    last: ValueError | None = None
    samples: dict[float, float | None] = {}
    all_evaluable = True
    if endpoints_first:
        # Prime the endpoint evaluations but still check adjacent points:
        # opposite endpoint signs can span an invalid interior domain.
        for fraction, candidate in ((0.0, lo), (1.0, hi)):
            try:
                value = f(candidate)
                samples[fraction] = value if math.isfinite(value) else None
            except ValueError as exc:
                last = exc
                samples[fraction] = None
    any_evaluable = False
    # Refine only if the coarser actual samples do not bracket a root. Cached
    # evaluations keep a difficult domain from repeatedly solving one cycle.
    # This bounded search does not promise roots in arbitrarily narrow domains
    # supplied by an arbitrary callable; accepted roots must still close both HXs.
    for subdivisions in (16, 32, 64, 128, 256, 512, 1024):
        if subdivisions > max_subdivisions:
            break
        previous: tuple[float, float] | None = None
        for index in range(subdivisions + 1):
            fraction = index / subdivisions
            candidate = lo + (hi - lo) * fraction
            if fraction not in samples:
                try:
                    value = f(candidate)
                    samples[fraction] = value if math.isfinite(value) else None
                except ValueError as exc:
                    last = exc
                    samples[fraction] = None
            value = samples[fraction]
            if value is None:
                all_evaluable = False
                previous = None
                continue
            any_evaluable = True
            if value == 0:
                return candidate, candidate
            if previous is not None and previous[1] * value < 0:
                return previous[0], candidate
            previous = candidate, value
    if not any_evaluable and isinstance(last, ReferenceStateError):
        raise last
    if all_evaluable and samples:
        # Every sample finite and none zero or of the other sign.
        sign = 1 if next(value for value in samples.values() if value is not None) > 0 else -1
        # The same message as below: only the heating speed search reads the sign.
        raise _OneSignedBalance(
            f"could not bracket a finite energy balance in the reference interval [{lo:g}, {hi:g}] ({last})", sign
        )
    raise ReferenceStateError(
        f"could not bracket a finite energy balance in the reference interval [{lo:g}, {hi:g}] ({last})"
    )


class _OneSignedBalance(ReferenceStateError):
    """Every sample of a reference balance is finite and of one sign (``sign``: +1 or -1)."""

    def __init__(self, message: str, sign: int):
        super().__init__(message)
        self._message = message
        self.sign = sign

    def __reduce__(self):
        return type(self), (self._message, self.sign)


def _exact_watts(value: float) -> str:
    """``value`` as the shortest text that reads back as the same float (whole numbers without ``.0``).

    No six-digit rounding as with ``:g``, so a bound printed against it is honest.
    """
    value = float(value)  # an int capacity has no is_integer() before Python 3.12
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return repr(value)


def _bound_between(duty: float, capacity: str, *, above: bool) -> str:
    """A true bound on ``duty`` that still reads on its side of the printed ``capacity``.

    ``above``: the duty exceeds the capacity, and the result is a lower bound of
    the duty (rounded down) greater than the capacity; otherwise an upper bound
    (rounded up) less than it. Whole watts unless that would meet or cross the
    capacity, then as many decimals as it takes. The comparison uses the exact
    binary value of ``duty``; ``capacity`` is the shortest round-trip text of a
    float, which lies within half a unit in the last place of it, so a distinct
    float duty is always strictly on one side and the search ends.
    """
    with localcontext(Context(prec=1200)):
        exact, limit = Decimal(float(duty)), Decimal(capacity)
        rounding = ROUND_FLOOR if above else ROUND_CEILING
        for decimals in range(1100):
            bound = exact.quantize(Decimal(1).scaleb(-decimals), rounding=rounding)
            if (bound > limit) if above else (bound < limit):
                return f"{bound:f}"
        return f"{exact:f}"


def _root_in_bracket(f: Callable[[float], float], bracket: tuple[float, float], scale: float) -> float:
    if bracket[0] == bracket[1]:
        return bracket[0]
    return float(brentq(f, *bracket, xtol=1e-12 * scale, rtol=1e-12))


@dataclass(frozen=True)
class ExchangerInput:
    """One exchanger's rating-point LMTD input as a model constructor received it (#311).

    ``name`` is the constructor argument of the LMTD [K] and ``LMTD_rated`` its
    value (``None``: not given). ``stratum`` is the exchanger kind and
    refrigerant role whose default stands in
    (:data:`tmhp.default_inputs.RATED_LMTD_DEFAULTS_K`); ``None`` means the
    exchanger has no default and ``missing`` says why. ``UA_name`` and ``UA``
    are the deprecated conductance argument [W/K] and its value, after any
    older alias was folded into it.
    """

    name: str
    LMTD_rated: float | None
    stratum: str | None
    UA_name: str
    UA: float | None = None
    missing: str = ""


def _positive_finite(name: str, value: float) -> float:
    """``value`` as a float; ``ValueError`` naming the argument ``name`` unless it is positive and finite."""
    number = float(value)
    if not (0.0 < number < math.inf):
        raise ValueError(f"{name} must be positive and finite, got {value!r}")
    return number


class ReferenceStateMixin:
    """Shared reference-state initialization for compressor-based models.

    A model sets ``_RATING_FAMILY`` / ``_RATING_DEFAULT_MODE``, implements
    :meth:`_rating_side`, and calls :meth:`_initialize_reference_state` once its
    refrigerant, displacement, rated UA values, reference flows and speed
    limits are known -- and before anything that needs ``m_dot_ref_rated``
    (variable ground-HX UA) is configured.
    """

    _RATING_FAMILY: str
    _RATING_DEFAULT_MODE: Mode

    ref: str
    V_cmp_ref: float
    hp_capacity: float
    dT_superheat: float
    dT_subcool: float
    dT_hx_min: float
    rps_min: float
    #: The rated-speed search bound until :meth:`_initialize_reference_state`
    #: replaces it with ``default_rps_max(rps_rated)`` (when ``_rps_max_derived``).
    rps_max: float
    _rps_max_derived: bool

    @property
    def default_input_estimates(self) -> Mapping[str, DefaultInputEstimate]:
        """Catalogue estimates behind the inputs the caller left out, by constructor argument name.

        An input the caller supplied has no entry; a model built entirely from
        supplied inputs gives an empty mapping. Each
        :class:`~tmhp.default_inputs.DefaultInputEstimate` carries the value,
        the release and stratum it came from, the capacity range the
        catalogues cover, ``extrapolated`` (the capacity lies outside that
        range), the source documents, the assumptions, and ``status``
        (``"provisional"``, with its reason, where the evidence is weak).
        """
        return MappingProxyType(vars(self).get("_default_input_estimates", {}))

    def _use_default_input(self, name: str, estimate: DefaultInputEstimate) -> float:
        """Record the catalogue estimate that stands in for the omitted input ``name``; return its value."""
        vars(self).setdefault("_default_input_estimates", {})[name] = estimate
        return estimate.value

    def _default_displacement(self, hp_capacity: float, ref: str) -> float:
        """Displacement of a machine given only its capacity and refrigerant [m³/rev] (recorded)."""
        return self._use_default_input("V_cmp_ref", estimate_displacement(hp_capacity, ref))

    def _rating_mode(self, rated_condition: Mapping[str, Any] | RatingCondition | None) -> Mode:
        """The duty ``hp_capacity`` names: the mode of the rating condition the caller asked for."""
        if isinstance(rated_condition, RatingCondition):
            return rated_condition.mode
        mode: Mode = (rated_condition or {}).get("mode", self._RATING_DEFAULT_MODE)
        table = RATING_STANDARDS[self._RATING_FAMILY]
        if mode not in table:
            raise ValueError(f"{self._RATING_FAMILY} has no {mode!r} rating condition; available: {sorted(table)}")
        return mode

    def _default_max_airflow(self, name: str, hp_capacity: float, *, side: str, product: str, mode: str) -> float:
        """Largest fan airflow a catalogue gives a product of this class and capacity [m³/s] (recorded).

        ``name`` is the constructor argument it stands in for. ``mode`` is the
        duty ``hp_capacity`` names (:meth:`_rating_mode`): the catalogues print
        cooling and heating capacity separately and each law is fitted against
        its own.
        """
        return self._use_default_input(name, estimate_max_airflow(hp_capacity, side=side, product=product, mode=mode))

    def _rated_conductance(self, given: ExchangerInput, *, nameplate: float) -> tuple[float, float]:
        """Rating-point LMTD [K] and conductance [W/K] of one exchanger: ``UA = nameplate / LMTD`` (#311).

        ``nameplate`` is the model's ``hp_capacity`` [W]. An LMTD the caller
        gave is used; a conductance given through the deprecated argument is
        used as given (the constructor warns that it is deprecated), and its LMTD is
        ``nameplate / UA``. Otherwise the default of the input's stratum
        (:func:`~tmhp.default_inputs.estimate_rated_LMTD`) stands in and is
        recorded in :attr:`default_input_estimates` under the LMTD argument's
        name.

        Raises ``ValueError`` when both an LMTD and the deprecated conductance
        are given, when a given value is not positive and finite, and when
        nothing is given for an exchanger without a default (``stratum`` is
        ``None``; ``missing`` says why).
        """
        if given.LMTD_rated is not None and given.UA is not None:
            raise ValueError(
                f"Give {given.name} [K] or the deprecated {given.UA_name} [W/K], not both "
                f"(UA = hp_capacity / {given.name})"
            )
        if given.UA is not None:
            # The constructor has already warned that the conductance argument is
            # deprecated (tmhp._deprecated_arguments).
            UA = _positive_finite(given.UA_name, given.UA)
            return nameplate / UA, UA
        if given.LMTD_rated is not None:
            LMTD = _positive_finite(given.name, given.LMTD_rated)
        elif given.stratum is None:
            raise ValueError(f"Give {given.name} [K]: {given.missing}")
        else:
            LMTD = self._use_default_input(given.name, estimate_rated_LMTD(given.stratum, nameplate=nameplate))
        return LMTD, nameplate / LMTD

    def _rated_conductance_roles(
        self, condensing: ExchangerInput, evaporating: ExchangerInput, *, nameplate: float
    ) -> tuple[tuple[float, float], tuple[float, float]]:
        """``(LMTD, UA)`` of one exchanger as a condenser and as an evaporator (:meth:`_rated_conductance`).

        A value the caller gives for only one role serves both: a coil value
        is not split into two roles. With nothing given, each role takes its
        own default.
        """
        cond_given = condensing.LMTD_rated is not None or condensing.UA is not None
        evap_given = evaporating.LMTD_rated is not None or evaporating.UA is not None
        if cond_given and not evap_given:
            cond = self._rated_conductance(condensing, nameplate=nameplate)
            return cond, cond
        if evap_given and not cond_given:
            evap = self._rated_conductance(evaporating, nameplate=nameplate)
            return evap, evap
        return (
            self._rated_conductance(condensing, nameplate=nameplate),
            self._rated_conductance(evaporating, nameplate=nameplate),
        )

    def _rating_side(self, role: str, mode: str, T_in_C: float) -> HXSide:
        """The model's own heat exchanger on ``role`` at its rated UA and reference flow."""
        raise NotImplementedError

    def _initialize_reference_state(
        self,
        *,
        rps_rated: float | None,
        m_dot_ref_rated: float | None,
        compressor_scale: CompressorMapScale | None,
        rated_condition: Mapping[str, Any] | RatingCondition | None = None,
    ) -> CompressorMapScale:
        """Resolve ``rps_rated``, ``m_dot_ref_rated`` and the compressor maps.

        ``compressor_scale`` is the caller's :class:`~tmhp.compressor_efficiency.CompressorMapScale`
        (``None``: the default maps as they are). Explicit ``rps_rated`` /
        ``m_dot_ref_rated`` take precedence over solved values. Sets
        ``compressor_scale``, ``rps_rated``, ``m_dot_ref_rated``,
        ``rated_condition`` and ``reference_state`` (``None`` when both were
        supplied and nothing was solved) and returns the resolved scale.

        Order: (1) ``V_cmp_ref`` is already resolved by the caller, (2) rating
        condition, (3) actual rated-point speed, (4)-(5) reference cycle and its mass
        flow.
        """
        scale = resolve_scale(compressor_scale)
        self.compressor_scale: CompressorMapScale = scale
        if rps_rated is not None and not (math.isfinite(rps_rated) and rps_rated > 0):
            raise ValueError("rps_rated must be positive and finite")
        # An omitted rps_max (the default) is derived from the rated speed below;
        # until then the model carries the wide rated-speed search bound.
        derive_rps_max = bool(getattr(self, "_rps_max_derived", False))
        speed_search_max = RATED_SPEED_SEARCH_MAX if derive_rps_max else self.rps_max
        if not 0 < self.rps_min < speed_search_max or not math.isfinite(speed_search_max):
            raise ValueError("Require finite 0 < rps_min < rps_max")
        condition = rating_condition(
            self._RATING_FAMILY,
            source=lambda mode, T: self._rating_side("source", mode, T),
            load=lambda mode, T: self._rating_side("load", mode, T),
            default_mode=self._RATING_DEFAULT_MODE,
            overrides=rated_condition,
        )

        state: ReferenceState | None = None
        if rps_rated is None or m_dot_ref_rated is None:
            # The maps' coefficient version and the scale describe the compressor.
            cache_key = (COEFFICIENT_VERSION, scale)
            kwargs: dict[str, Any] = dict(
                ref=self.ref,
                V_cmp_ref=self.V_cmp_ref,
                hp_capacity=self.hp_capacity,
                condition=condition,
                compressor_scale=scale,
                dT_superheat=self.dT_superheat,
                dT_subcool=self.dT_subcool,
                dT_hx_min=self.dT_hx_min,
                rps_min=self.rps_min,
                rps_max=speed_search_max,
                rps_rated=rps_rated,
                cache_key=cache_key,
            )

            def solve_inside_envelope() -> ReferenceState:
                # A rating point above the condensing limit is not a point the
                # machine runs at: the nameplate cannot be defined there.
                solved = solve_reference_state(**kwargs)
                outside = check_rated_condensing(self, solved.T_cond_sat_C, condition.standard)
                if outside is not None:
                    raise ReferenceStateError(outside)
                return solved

            if rps_rated is None:
                state = solve_inside_envelope()
            else:
                # The caller fixed the machine; only m_dot_ref_rated is derived.
                # A rating point it cannot reach leaves m_dot_ref_rated unset
                # (and fails only if variable ground-HX UA asks for it).
                try:
                    state = solve_inside_envelope()
                except ReferenceStateError as exc:
                    warnings.warn(f"m_dot_ref_rated not derived: {exc}", RuntimeWarning, stacklevel=3)
        self.rated_condition: RatingCondition = condition
        self.reference_state: ReferenceState | None = state
        if rps_rated is None:
            assert state is not None
            rps_rated = state.rps_rated
        self.rps_rated: float = rps_rated
        if derive_rps_max:
            self.rps_max = default_rps_max(rps_rated)
        self.m_dot_ref_rated: float | None = (
            m_dot_ref_rated if m_dot_ref_rated is not None else (state.m_dot_ref_rated if state else None)
        )
        return scale
