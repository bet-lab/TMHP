"""Integrated System Model: Air Source Heat Pump Boiler (ASHPB).

This system class orchestrates the dynamic interaction between distinct thermodynamic
sub-components to simulate the overall heating performance. While implemented as an
integrated model, its physical calculations represent the behavior of:

1. **Refrigerant Cycle (Vapor-Compression):**
   Evaluates thermodynamic states using CoolProp, enforcing superheat/subcool margins.
2. **Heat Pump Compressor:**
   Models the compressor with three quantities of the default maps
   (:mod:`tmhp.compressor_efficiency`, scaled by ``compressor_scale``): the
   volumetric efficiency ``eta_v`` sets the mass flow, the overall efficiency
   ``eta_ov`` the power ``E_cmp = m_dot (h_2s - h_1) / eta_ov``, and the heat-loss
   share ``f_loss`` the shell loss ``Q_cmp_loss = f_loss E_cmp``; the discharge
   enthalpy follows from the energy balance.
3. **Expansion Valve:**
   Modeled as an isenthalpic expansion device (constant enthalpy) that throttles the
   refrigerant from the condensing pressure down to the evaporating pressure.
4. **Heat Exchangers (Condenser & Evaporator):**

   - **Condenser:** An external plate condenser the tank water is pumped through
     (circulation flow ``m_dot_w_rated``, rating-point LMTD ``LMTD_tank_hx_rated``,
     conductance ``UA_tank_hx = hp_capacity / LMTD_tank_hx_rated``); the tank
     temperature is the water entering it. ``m_dot_w_rated=0`` selects a coil
     without circulating water, ``UA_tank_hx`` working against the tank temperature.
   - **Evaporator:** Air-coupled outdoor unit, utilizing a dynamic overall heat transfer
     coefficient (UA_ou) that scales non-linearly with fan airflow (Colburn j-factor analogy).
5. **Thermal Storage Tank:**
   Modeled with lumped-capacitance and DHW mixing logic.

At each time step, the model finds the minimum-power operating point
(compressor + fan) via bounded 1-D optimisation (Brent's method) over
the evaporator approach temperature difference.

.. note::
   See the project paper (KJACR 2025) for the underlying refrigerant-cycle
   theory and component-level modelling assumptions of this system.

The ``stc``, ``pv`` and ``uv`` arguments take subsystems that follow
:class:`~tmhp.dynamic_context.Subsystem`, such as a UV lamp
(:class:`~tmhp.subsystems.UVLamp`). A solar thermal collector is modelled by
``ASHPB_STC_preheat`` and ``ASHPB_STC_tank``, a photovoltaic system with a
battery by ``ASHPB_PV_ESS``. Tank-level management is configured through
constructor parameters.
"""

import contextlib
import math
from collections.abc import Callable, Iterable, Mapping
from typing import Any, Literal

import numpy as np
import pandas as pd
from scipy.optimize import OptimizeResult, brentq, minimize_scalar
from tqdm import tqdm

from . import _air_exergy
from . import calc_util as cu
from ._boiler_results import (
    complete_capacity_keys,
    fill_missing,
    mixed_water_enthalpy_flow,
    mixed_water_exergy,
    report_condenser_dew_point,
    step_request,
)
from ._deprecated_arguments import resolve_arguments_without_effect, warn_deprecated_arguments, with_stored_values
from ._model_lock import serialized, state_between_solves
from ._operating_stop import OperatingStop, limit_behind
from ._opt_utils import PENALTY, margin_feasible_interval, over_delivers, safe_float_attr, specific_energy_objective
from ._subsystem_coupling import (
    SUBSYSTEM_ALTERNATIVES,
    activation_flags,
    assemble_subsystem_results,
    coupled_subsystems,
    step_subsystems,
    subsystem_exergy,
)
from ._superheat import (
    EVAPORATOR_APPROACH_MAX_K,
    approach_samples,
    cycle_superheat,
    evaporator_approach_min,
    liquid_subcooling,
    spare_evaporator_area,
)
from ._tank_solve import recover_tank_temperature
from ._validation import validate_ctor, validate_dynamic, validate_initial_state, validate_steady, validate_step
from .air_properties import air_heat_capacity_rate
from .compressor_efficiency import (
    CompressorMapScale,
    InvalidCompressorEfficiency,
    compression_work,
    compressor_power,
    discharge_enthalpy,
    reject_invalid_efficiency,
)
from .compressor_envelope import (
    BINDING_CYCLE,
    BINDING_DISCHARGE,
    BINDING_PRESSURE_RATIO,
    CONDENSING_TEMP_ABOVE_MAX,
    CONTROL_REDUCE_DUTY,
    CYCLE_KEY,
    DISCHARGE_TEMP_ABOVE_MAX,
    PR_ABOVE_MAX,
    PR_CYCLE_MAX_SINGLE_STAGE,
    RATED_SPEED_SEARCH_MAX,
    _other_limit,
    check_pr_envelope,
    condensing_stretch,
    condensing_tank_cutout,
    condensing_tank_reach,
    envelope_checked,
    envelope_excess,
    envelope_violation,
    limit_tank_setpoints_to_charge_limit,
    limit_tank_setpoints_to_envelope,
    on_condensing_limit,
    reduce_duty_within_envelope,
    resolve_condensing_limit_control,
    resolve_condensing_temp_max,
    resolve_discharge_temp_max,
    resolve_x_suction_min,
    smallest_continuous_duty,
    smallest_duty_on_condensing_limit,
    steady_cycle,
    steady_envelope,
    steady_smallest_duty,
    superheat_rule,
)
from .compressor_plots import CompressorMapPlotMixin
from .compressor_speed import solve_compressor_speed
from .constants import c_w, rho_w
from .default_inputs import OUTDOOR_EVAPORATING_STRATUM
from .defrost import (
    NO_FROST,
    DefrostModel,
    FrostCondition,
    FrostState,
    apply_defrost,
    frost_free_keys,
    humidity_ratio,
    outdoor_humidity,
    resolve_defrost,
)
from .dhw import dhw_service_columns, warn_if_dhw_unmet
from .dynamic_context import (
    REDUCED_DUTY_FRACTION_KEY,
    REDUCED_DUTY_WITHHELD_KEY,
    T_WATER_BOIL_C,
    TANK_LEVEL_MIN,
    ControlState,
    DynamicState,
    StepContext,
    Subsystem,
    TankStepFlows,
    check_hp_schedule_active,
    collect_subsystem_state,
    delivered_tank_heat,
    determine_heat_source_on_off,
    determine_tank_refill_flow,
    in_step_stop_reason,
    resolve_step_operation,
    step_hp_result,
    tank_mass_energy_residual,
    tank_step_flows,
    unphysical_cycle_detail,
    warn_if_tank_boiling,
)
from .enex_functions import (
    calc_HX_perf_for_target_heat,
    calc_mixing_valve_flows,
    calc_mixing_valve_temp,
)
from .heat_exchanger import (
    AirCoilSide,
    calc_tank_hx_conductance,
    outdoor_coil_moisture_keys,
    resolve_fan_flow_limits,
    resolve_fan_rated_power,
    tank_hx_input,
    tank_hx_rating_side,
)
from .heat_transfer import calc_simple_tank_UA
from .hx_fan import SINGLE_ZONE_VAV_COEFFICIENTS, calc_fan_power_from_dV_fan, is_generic_fan_curve
from .min_capacity import MIN_CAPACITY_KEY, is_below_min_capacity, steady_min_capacity
from .operating_limits import dynamic_notice, note_refusal, steady_notice
from .reference_state import ExchangerInput, HXSide, RatingCondition, ReferenceStateMixin
from .refrigerant import (
    calc_ref_state,
    calc_ref_state_without_discharge,
    props_si,
    reportable_state,
    with_discharge_state,
)
from .standard_conditions import StandardCondition
from .standard_conditions import operating_range as _operating_range
from .thermodynamics import calc_energy_flow

#: Objective tiers above the specific-energy scale of
#: :func:`~tmhp._opt_utils.specific_energy_objective` (a feasible candidate
#: ranks below ``PENALTY``, one short of the request at the speed ceiling
#: between ``PENALTY`` and ``2 PENALTY``). Ordered so the search never prefers
#: a worse class of candidate, and so that among candidates none of which is an
#: operating point it returns the one closest to being one.
#: A candidate on the compressor's speed floor that delivers more than the
#: request (:func:`~tmhp._opt_utils.over_delivers`): not an operating point of
#: the request, so never preferred to one, and among such candidates the one
#: that delivers least first (+ delivered heat [W]), which moves the search
#: towards where the operating points of a small request lie. A search that
#: ends here found none: the unit is off for the request
#: (:mod:`tmhp.min_capacity`).
_OBJ_ABOVE_REQUEST = 0.5 * PENALTY
#: A solved, physical cycle outside the compressor envelope (discharge above
#: ``T_dis_max``, or condensing
#: above ``T_cond_max``); graded by how far
#: outside, so the search moves towards the smaller lift that may be inside.
#: It is not an operating point, but closer to one than an unphysical state.
_OBJ_OUTSIDE_ENVELOPE = 2.5 * PENALTY
_OBJ_UNPHYSICAL = 3.0 * PENALTY  # solved cycle, not an operating point
_OBJ_SPEED_UNSOLVED = 3.5 * PENALTY  # compressor speed root did not settle
_OBJ_COIL_UNMATCHED = 4.0 * PENALTY  # outdoor coil cannot carry the duty (+ deficit [W])
_OBJ_NO_CYCLE = 5.0 * PENALTY  # no refrigerant cycle at this approach

#: Cycles :meth:`AirSourceHeatPumpBoiler._frost_mean_terms` solves at most for the knee of a frosting unit's duty line ...
_KNEE_ITERATIONS = 8
#: ... and the move of the knee at which it is settled [K]: a tenth of the
#: tolerance of the condensing limit it sits on
#: (:data:`tmhp.compressor_envelope.CONDENSING_TOL_K`). The next move would be
#: about a hundredth of the last one, the ratio of successive moves.
_KNEE_CLOSE_K = 1e-3
#: The limits (as ``capacity_binding`` or ``failure_reason``) that a hotter tank only tightens. At the same duty and
#: evaporating temperature it raises the condensing pressure, and with it the pressure ratio and the discharge
#: temperature. (Not the outdoor coil's: at the same duty a hotter tank leaves the coil less heat to absorb.)
_TIGHTER_AT_A_HOTTER_TANK = frozenset(
    {BINDING_DISCHARGE, DISCHARGE_TEMP_ABOVE_MAX, BINDING_PRESSURE_RATIO, PR_ABOVE_MAX}
)
#: How far below the knee of the coldest possible coil the lower bound of the
#: knee is taken [K] (:meth:`AirSourceHeatPumpBoiler._coldest_knee`): the step
#: of the saturation humidity at the triple point moves a knee by 1e-4 K.
_KNEE_MARGIN_K = 0.01

#: ``capacity_binding`` of a duty reduced to what the outdoor coil absorbs
#: (the family's name for the shared ``"source_heat_exchanger"``).
BINDING_OUTDOOR_COIL = "outdoor_coil"
_CAPACITY_BINDINGS = {"hx_not_converged": BINDING_OUTDOOR_COIL}

OUTDOOR_COIL_SHORT = "outdoor_coil_short_at_max_airflow"
OUTDOOR_COIL_NO_BAND = "outdoor_coil_no_band"


class _NoCycle(Exception):
    """A coil margin was asked for at an approach with no refrigerant cycle."""


class _OutdoorSearch:
    """Cached evaluations of one ASHPB request over the outdoor approach.

    Each approach is evaluated once; the coarse samples, the margin roots and
    the minimiser share the cache. Calling the object returns the objective.
    """

    def __init__(
        self,
        model: "AirSourceHeatPumpBoiler",
        T_tank_w: float,
        Q_ref_tank: float,
        T0: float,
        flow_state: dict,
        m_dot_w: float | None,
        w_ou_a_in: float | None = None,
        frost: FrostCondition | None = None,
    ) -> None:
        self.model = model
        self.T_tank_w = T_tank_w
        #: The request [W]: with ``frost`` the mean over frosting and defrost each candidate delivers.
        self.Q_ref_tank = Q_ref_tank
        self.T0 = T0
        self.flow_state = flow_state
        self.m_dot_w = m_dot_w
        #: Humidity ratio of the outdoor air [kg/kg] (the wet coil's margins depend on it).
        self.w_ou_a_in = w_ou_a_in
        #: The outdoor air of a frosting coil (None: frost-free candidates).
        self.frost = frost
        #: approach -> (objective, max-flow margin [W], min-flow margin [W])
        self.rows: dict[float, tuple[float, float, float]] = {}
        #: approach -> (cycle state, pressure-ratio event, cycle failure reason) as evaluated
        self.states: dict[float, tuple[dict | None, tuple[str, float, float] | None, str | None]] = {}
        #: approach -> frost state of the candidate (at its evaporating temperature)
        self.frosts: dict[float, FrostState] = {}

    def entry(self, x: float) -> tuple[float, float, float]:
        x = float(x)
        hit = self.rows.get(x)
        if hit is not None:
            return hit
        diag: dict = {}
        model = self.model
        # The frost of this candidate: its coil is at its own evaporating
        # temperature, and the frost-free cycle is solved at the duty whose
        # mean over frosting and defrost is the request. The capacity margins
        # the band edges are solved from are those of that duty.
        frost = NO_FROST
        duty = self.Q_ref_tank
        if self.frost is not None:
            frost = self.frost.state(cu.K2C(cu.C2K(self.T0) - x))
            duty = self.frost.gross_duty(frost, self.Q_ref_tank)
        self.frosts[x] = frost
        try:
            perf = model._calc_state(
                dT_ref_ou=x,
                T_tank_w=self.T_tank_w,
                Q_ref_tank=duty,
                T0=self.T0,
                flow_state=self.flow_state,
                w_ou_a_in=self.w_ou_a_in,
                m_dot_w=self.m_dot_w,
                hx_diag=diag,
            )
        except (ValueError, ArithmeticError):
            perf = None
        self.states[x] = (perf, model._last_pr_event, model._last_cycle_failure_reason)
        m_max = float(diag.get("max_flow_capacity_margin_W", math.nan)) if perf is not None else math.nan
        m_min = float(diag.get("min_flow_capacity_margin_W", math.nan)) if perf is not None else math.nan
        row = (self._rank(perf, m_max, m_min, frost), m_max, m_min)
        self.rows[x] = row
        return row

    def _rank(self, perf: dict | None, m_max: float, m_min: float, frost: FrostState = NO_FROST) -> float:
        if perf is None or not (math.isfinite(m_max) and math.isfinite(m_min)):
            return _OBJ_NO_CYCLE
        if not perf.get("converged", False):
            if "_hx_diag" in perf:
                deficit = max(-m_max, m_min, 0.0)
                return _OBJ_COIL_UNMATCHED + min(deficit, 0.5 * PENALTY)
            return _OBJ_SPEED_UNSOLVED
        if unphysical_cycle_detail(perf, self.model.hp_capacity) is not None:
            return _OBJ_UNPHYSICAL
        outside = envelope_excess(perf, self.model)
        if outside > 0.0:
            return _OBJ_OUTSIDE_ENVELOPE + min(outside, 0.45 * PENALTY)
        # With a frosting coil the heat and the input are the mean over
        # frosting and defrost of the candidate's own frost (the input that
        # is paid for the heat that arrives), so the search weighs a warmer
        # coil's lighter frost against what the cycle pays for it; the request
        # is such a mean too.
        heat = float(perf.get("Q_ref_tank [W]", 0.0))
        power = float(perf.get("E_tot [W]", math.nan))
        if self.frost is not None and frost.active:
            heat, power = self.frost.mean(frost, heat, float(perf.get("E_cmp [W]", math.nan)), power)
        if over_delivers(perf.get("capacity_clamped"), heat, self.Q_ref_tank):
            # On the speed floor above the request: not an operating point of
            # it. Ranked by what it delivers, after every one that is.
            return _OBJ_ABOVE_REQUEST + min(abs(heat), 0.45 * PENALTY)
        # Cost of the requested heat: ``E_tot`` wherever the request is met.
        return specific_energy_objective(power, heat, self.Q_ref_tank, math.inf)

    def __call__(self, x: float) -> float:
        return self.entry(x)[0]

    def frost_kinks(self) -> list[float]:
        """Approaches [K] at which the frost correction of the candidates has a kink (:meth:`FrostCondition.kinks`)."""
        if self.frost is None:
            return []
        return [self.T0 - T_coil for T_coil in self.frost.kinks()]

    def feasible(self, x: float) -> bool:
        """A solved operating point (possibly short of the request at ``rps_max``)."""
        return self.entry(x)[0] < _OBJ_OUTSIDE_ENVELOPE

    def has_cycle(self, x: float) -> bool:
        return math.isfinite(self.entry(x)[1])

    def margin_max_flow(self, x: float) -> float:
        value = self.entry(x)[1]
        if not math.isfinite(value):
            raise _NoCycle
        return value

    def margin_min_flow(self, x: float) -> float:
        value = self.entry(x)[2]
        if not math.isfinite(value):
            raise _NoCycle
        return value

    def best(self) -> tuple[float, float]:
        """``(objective, approach)`` of the best candidate evaluated so far."""
        value, x = min((row[0], x) for x, row in self.rows.items())
        return value, x

    def all_at_speed_floor(self) -> bool:
        """Every approach with a cycle has the compressor on its speed floor.

        The request is then below what the machine delivers at ``rps_min`` at
        every approach, and a smaller request is the same set of cycles: the
        speed stays on the floor and the tank-side approach follows the heat
        delivered there, not the request.
        """
        clamps = [state.get("capacity_clamped") for state, _, _ in self.states.values() if isinstance(state, dict)]
        return bool(clamps) and all(clamp == "min" for clamp in clamps)

    def coil_failure(self) -> str | None:
        """Why the outdoor coil carries the duty at no evaluated approach, if it does not."""
        margins = [(m_max, m_min) for _, m_max, m_min in self.rows.values() if math.isfinite(m_max)]
        if not margins:
            return None
        if any(m_max >= 0.0 and m_min <= 0.0 for m_max, m_min in margins):
            return None
        if all(m_max < 0.0 for m_max, _ in margins):
            return OUTDOOR_COIL_SHORT
        return OUTDOOR_COIL_NO_BAND


def _outdoor_point(model: Any, opt: OptimizeResult) -> tuple[Mapping[str, Any], float] | None:
    """Running state and outdoor approach [K] of the search, for :func:`~tmhp.compressor_envelope.superheat_rule`."""
    state = opt.solved[0]
    return (state, float(opt.x)) if state is not None and opt.fun < _OBJ_OUTSIDE_ENVELOPE else None


class AirSourceHeatPumpBoiler(ReferenceStateMixin, CompressorMapPlotMixin):
    """Air source heat pump boiler with outdoor-air evaporator.

    The refrigerant cycle is resolved via CoolProp with
    user-specified superheat / subcool margins.  The condenser
    approach temperature is determined analytically: tank water entering a
    plate condenser at the circulation flow (constant-surface-temperature
    ε-NTU; ``m_dot_w_rated`` by default, ``m_dot_w`` of a call), or, without
    flow, ``dT_ref_tank = Q_ref_tank / UA_tank_hx``. A bounded
    1-D optimiser (Brent's method) minimises total electrical
    input (``E_cmp + E_ou_fan``) over the evaporator approach.

    **Heat exchangers from their rating-point LMTD (#311).** Each exchanger
    is given by its LMTD at the rating point [K], and its conductance is
    ``UA = hp_capacity / LMTD``: ``LMTD_tank_hx_rated`` for the plate
    condenser at the rated circulation flow (``hp_capacity / (c_w
    dT_w_rated)``, 5 K rise by default) and ``LMTD_ou_rated`` for the outdoor
    coil as an evaporator at its rated airflow. The condenser carries the
    nameplate at the rating point, so its value is its LMTD there; the
    outdoor coil absorbs less (the nameplate minus the compressor work), so
    its LMTD at the rating point is smaller than its input by that ratio.
    Left out, they are the defaults of
    :func:`tmhp.default_inputs.estimate_rated_LMTD` (4.0 K and 6.5 K),
    recorded in ``default_input_estimates``. ``UA_tank_hx`` and
    ``UA_ou_rated`` remain readable as the computed conductances; giving
    them (or ``UA_tank``, ``UA_cond_design``, ``UA_evap_design``) is
    deprecated.

    **Compressor.** The compressor is described by the three maps of
    :mod:`tmhp.compressor_efficiency`, fitted to 134 measured points of one
    46 cm3 R290 scroll: the volumetric efficiency ``eta_v``, the overall
    efficiency ``eta_ov`` (electrical input at the inverter) and the heat-loss
    share ``f_loss``. Each depends on the pressure ratio and the shaft speed in
    rev/s. ``eta_ov`` also depends on the refrigerant and its pressures, through
    the discharge pressure and the isentropic work of 1 m3 of suction gas. No
    isentropic or electromechanical efficiency is defined, and the model takes
    no efficiencies of its own: a target machine is matched by scaling the maps,
    with ``compressor_scale`` (a
    :class:`~tmhp.compressor_efficiency.CompressorMapScale`) or a scale that
    :func:`tmhp.calibrate_compressor` fits to a catalogue.

    **A request without an operating point.** ``analyze_steady`` searches
    each request for an operating point that delivers it exactly; there is
    no minimum output set beforehand. Where the compressor at ``rps_min``
    delivers more than the request at every point tried, the unit is off:
    the off row with ``failure_reason == "compressor_min_speed"``,
    ``capacity_clamped == "min"``, ``Q_ref_tank [W]`` zero against
    ``Q_request [W]``, and the least of those deliveries in ``Q_min [W]``, a
    diagnostic (:mod:`tmhp.min_capacity`). The
    outdoor fan still has a range at the speed floor: the search moves
    towards the approach at which the floor delivers least, where the
    operating points of a small request lie (the coil turned down to its
    smallest airflow). In a dynamic run the tank thermostat switches the
    compressor, which runs at ``hp_capacity`` (or the duty a limit leaves) for
    ``runtime_fraction [-]`` of a step; that control is not part of this
    rule.

    **Frost and defrost.** At and below 5 degC outdoor the coil frosts and the
    unit stops heating from time to time to melt it. ``analyze_steady`` and
    the cycle of a dynamic step then report the mean over frosting and
    defrost (:mod:`tmhp.defrost`, the EnergyPlus / DOE-2.1E adjustment), as
    :class:`~tmhp.AirSourceHeatPump` does. The coil temperature of the
    correction is the evaporating temperature of the operating point: the
    outdoor-approach search evaluates it for every candidate, solves the
    candidate's frost-free cycle at the larger duty
    ``(Q_ref_tank + Q_defrost) / frost_capacity_factor`` of its own frost and
    ranks the candidates by the mean. The compressor draws its power
    while it defrosts too, and a reverse-cycle defrost takes
    ``Q_defrost [W]`` from the tank. A request the unit cannot meet under
    frost is delivered short (``capacity_clamped == "max"``).
    ``defrost=False`` (or ``None``) returns the frost-free steady state;
    ``RH_out`` (``RH_out_schedule`` in a dynamic run, ``inputs["RH_out"]`` in
    ``step``) is the outdoor relative humidity, 0.84 when not given.

    **Wet outdoor coil.** The outdoor coil takes water out of the outdoor air
    where it is below the air's dew or frost point (``outdoor_wet_coil=True``,
    the default): ``Q_ref_ou [W]`` is ``Q_ou_sensible [W]`` plus
    ``Q_ou_latent [W]`` (sublimation below 0.01 degC), with
    ``m_dot_ou_condensate [kg/s]`` and ``w_ou_a_in`` / ``w_ou_a_out [kg/kg]``,
    by the coil of :func:`tmhp.heat_exchanger.calc_HX_perf_for_target_heat`
    at the humidity the frost correction sees. The frost layer is the frost
    correction's, not the coil's. ``outdoor_wet_coil=False`` is the dry coil.
    The rated state and the default inputs are those of the dry coil.

    **Charging at the condensing limit.** ``condensing_limit_control`` says
    what a dynamic run does where the nameplate duty condenses on
    ``T_cond_max`` (the tank at ``T_cond_max`` less ``hp_capacity /
    K_tank_hx``). ``"reduce_duty"``, the default, is an inverter unit: the
    compressor slows down and keeps charging at the largest duty inside the
    limit, ``K_tank_hx (T_reach - T)``, which is the duty ``analyze_steady``
    reports there, down to the smallest duty it runs at continuously.
    ``"stop"`` ends the charge there and caps the set points at it: a
    fixed-speed unit, or a controller that stops on its high-pressure
    protection.

    With reduced duty the tank's first-order approach to the limit is solved
    inside each step (:func:`tmhp.dynamic_context.resolve_step_operation`,
    which also says how far the result is independent of the step); rows carry
    ``reduced_duty_fraction [-]``. That covers the outdoor states in which the
    condensing limit governs the whole stretch down to the smallest duty,
    checked once per outdoor state with three cycles
    (:func:`tmhp.compressor_envelope.condensing_stretch`). Where another limit
    governs on it (the pressure ratio in cold air, a discharge-temperature
    limit, a low speed ceiling), reduced-duty charging is withheld: the step
    is solved exactly as ``"stop"`` solves it, and ``reduced_duty_withheld``
    names what withheld it. The set points are capped where the smallest
    continuous duty meets the limit, evaluated at the rating point's outdoor
    air (``charge_limit_reference_C``); each step applies the limit of its own
    source. If the reduced duty is withheld at that outdoor air, they are
    capped where ``"stop"`` caps them, and the unit charges as with ``"stop"``
    in warmer air too. ``analyze_steady`` is the same with either value. With a
    frosting coil the limit binds the frost-free cycle and the heat delivered
    is its mean over frosting and defrost.
    """

    _RATING_FAMILY = "ASHPB"
    # Heat, power and flow rates of the running cycle; a step reports them
    # multiplied by the fraction of the step the compressor ran.
    _RUNTIME_SCALED_KEYS: tuple[str, ...] = (
        "E_cmp [W]",
        "Q_cmp_loss [W]",
        "E_ou_fan [W]",
        "E_tot [W]",
        "Q_ou_a [W]",
        "Q_ou_sensible [W]",
        "Q_ou_latent [W]",
        "Q_ref_ou [W]",
        "Q_ref_tank [W]",
        "dV_ou_a [m3/s]",
        "m_dot_ou_condensate [kg/s]",
        "m_dot_ref [kg/s]",
        # Frost: the defrost power and heat, and the frost-free cycle of the row.
        "E_defrost [W]",
        "Q_defrost [W]",
        "Q_ref_tank_frost_free [W]",
        "E_tot_frost_free [W]",
    )
    #: Heat and flow rates averaged with the delivered-heat factor under frost.
    _FROST_RATE_KEYS: tuple[str, ...] = (
        "Q_ref_tank [W]",
        "m_dot_ref [kg/s]",
    )
    #: Rates of the outdoor coil and its air, averaged so that the cycle's energy balance closes.
    _FROST_OUTDOOR_RATE_KEYS: tuple[str, ...] = (
        "Q_ref_ou [W]",
        "Q_ou_a [W]",
        "Q_ou_sensible [W]",
        "Q_ou_latent [W]",
        "dV_ou_a [m3/s]",
        "m_dot_ou_condensate [kg/s]",
    )
    #: Delivered heat and electrical input of the frost-free cycle a row was solved at [W].
    _FROST_FREE_HEAT_KEY = "Q_ref_tank_frost_free [W]"
    _FROST_FREE_POWER_KEY = "E_tot_frost_free [W]"
    #: EnergyPlus / DOE-2.1E frost adjustment (None: frost-free steady state).
    #: Set by the constructor.
    defrost: DefrostModel | None = None
    _RATING_DEFAULT_MODE = "heating"

    #: A copy or a pickle waits for the end of a solve (tmhp._model_lock).
    __getstate__ = state_between_solves

    def __init__(
        self,
        # 1. Refrigerant / cycle / compressor -----------
        ref: str = "R290",
        V_cmp_ref: float | None = None,
        dT_superheat: float = 5.0,
        dT_subcool: float = 5.0,
        # 2. Heat exchanger -----------------------------
        UA_tank_hx: float | None = None,
        UA_ou_rated: float | None = None,
        n_ou: float = 0.65,
        # 3. Outdoor unit fan ---------------------------
        dV_fan_a_rated: float | None = None,
        dP_fan_rated: float | None = None,
        A_cross: float | None = None,
        eta_fan_rated: float | None = None,
        # 4. Tank / control / load ----------------------
        T_tank_w_upper_bound: float = 65.0,
        T_tank_w_lower_bound: float = 60.0,
        T_mix_w_out: float = 40.0,
        T_sup_w: float = 15.0,
        hp_capacity: float = 15000.0,
        dV_mix_w_out_max: float | None = None,
        # Tank insulation
        r0: float = 0.2,
        H: float = 1.2,
        x_shell: float = 0.005,
        x_ins: float = 0.05,
        k_shell: float = 25,
        k_ins: float = 0.03,
        h_o: float = 15,
        # 5. Tank water level management ----------------
        tank_always_full: bool = True,
        tank_level_lower_bound: float = 0.5,
        tank_level_upper_bound: float = 1.0,
        dV_tank_w_in_refill: float = 0.001,
        prevent_simultaneous_flow: bool = False,
        # 7. HP operating schedule ----------------------
        hp_on_schedule: list[tuple[float, float]] | None = None,
        min_on_time_s: float = 0.0,
        min_off_time_s: float = 0.0,
        # 8. Subsystems (class-based injection) ---------
        stc: Subsystem | None = None,
        pv: Subsystem | None = None,
        uv: Subsystem | None = None,
        # Part-airflow power curve of the outdoor fan (None: the single-zone VAV curve)
        vsd_coeffs: dict | None = None,
        # Surrounding temperature parameter
        T_sur: float = 20.0,
        # Smallest temperature difference between the refrigerant leaving a heat exchanger and the fluid entering it [K].
        dT_hx_min: float = 0.5,
        # Compressor pressure-ratio envelope (PR = P_cond / P_evap); the
        # ceiling is the single-stage scroll limit (see compressor_envelope).
        PR_cycle_min: float = 1.5,
        PR_cycle_max: float = PR_CYCLE_MAX_SINGLE_STAGE,
        # Compressor speed bounds [rev/s]; rps_max=None -> default_rps_max(rps_rated)
        rps_min: float = 15.0,
        rps_max: float | None = None,
        # Deprecated compat arguments (UA_tank_hx and UA_ou_rated above are
        # deprecated as inputs too: give LMTD_tank_hx_rated / LMTD_ou_rated):
        V_disp_cmp: float | None = None,
        UA_tank: float | None = None,  # deprecated alias for UA_tank_hx
        UA_cond_design: float | None = None,
        UA_evap_design: float | None = None,
        dV_ou_fan_a_design: float | None = None,
        dP_ou_fan_design: float | None = None,
        A_cross_ou: float | None = None,
        eta_ou_fan_design: float | None = None,
        vsd_coeffs_ou: dict | None = None,
        *,
        # Rating-point LMTD of each heat exchanger [K]; its conductance is
        # UA = hp_capacity / LMTD (#311). None: the default of
        # tmhp.default_inputs.estimate_rated_LMTD.
        LMTD_tank_hx_rated: float | None = None,
        LMTD_ou_rated: float | None = None,
        compressor_scale: CompressorMapScale | None = None,
        rps_rated: float | None = None,
        m_dot_ref_rated: float | None = None,
        rated_condition: Mapping[str, Any] | RatingCondition | None = None,
        # Tank heat exchanger: an external plate condenser fed with tank water
        # by a circulation pump. dT_w_rated [K] is the water temperature rise
        # across it at hp_capacity (EN 14511 30/35 degC rating), m_dot_w_rated
        # [kg/s] the circulation flow (None: hp_capacity / (c_w dT_w_rated);
        # 0.0: no flow, an immersed or wrapped coil working against the tank
        # temperature, whose LMTD_tank_hx_rated must then be given).
        dT_w_rated: float = 5.0,
        m_dot_w_rated: float | None = None,
        dV_fan_a_ref: float | None = None,  # deprecated alias for dV_fan_a_rated
        dV_fan_a_min: float | None = None,
        dV_fan_a_max: float | None = None,
        # Electric power of the outdoor fan at its rated (largest) air flow [W],
        # e.g. a catalogue fan power; None: dV_fan_a_rated x dP_fan_rated / eta_fan_rated.
        E_fan_rated: float | None = None,
        T_dis_max: float | Literal["auto"] | None = "auto",
        x_suction_min: float | Literal["auto"] | None = 1.0,
        # Maximum condensing temperature of the compressor envelope [degC]
        # ("auto": by refrigerant; None: off). Last, so the positional order
        # of the arguments above is unchanged.
        T_cond_max: float | Literal["auto"] | None = "auto",
        # Frost on the outdoor coil and its defrost (None / False: off).
        defrost: DefrostModel | bool | None = True,
        # What a dynamic run does where the nameplate duty meets the condensing
        # limit: "reduce_duty" (an inverter: the compressor slows down and keeps
        # charging) or "stop" (the charge ends there). See the class docstring.
        condensing_limit_control: str = CONTROL_REDUCE_DUTY,
        # Outdoor coil (evaporator) as a wet coil: it takes water out of the
        # outdoor air below its dew / frost point (False: the dry coil).
        outdoor_wet_coil: bool = True,
    ):
        """Set up an air-source heat pump boiler: its refrigerant cycle, outdoor unit, tank and controls.

        Every argument has a default, so ``AirSourceHeatPumpBoiler()`` is a 15 kW R290 machine. An argument left as None
        is derived as its entry says; the values estimated from equipment catalogues are recorded in
        ``default_input_estimates``. A request that an operating limit refuses is delivered short at a smaller duty that
        runs (``capacity_clamped == "max"``), or leaves the unit off when the model finds none (``failure_reason`` names
        why); a request below what the compressor delivers at ``rps_min`` is off, as that entry says. The smaller duty
        is found by a search, which need not reach the largest duty that runs, so a smaller request can run where a
        larger one is delivered short or off; ``capacity_binding`` names what the model found to bind it. A request is
        compared with what the unit delivers within the tolerance of the solve, so one within that tolerance of a limit
        can be met in full, even on a row marked ``capacity_clamped == "max"``.

        Compressor
        ----------
        ref
            Refrigerant, as a CoolProp fluid name. The defaults of ``V_cmp_ref``, ``T_cond_max`` and ``T_dis_max``
            depend on it. The cycle is subcritical, so a refrigerant whose critical temperature is not above
            ``T_mix_w_out`` raises ValueError.
        V_cmp_ref [m³/rev]
            Swept displacement of the compressor per revolution: the refrigerant mass flow is
            ``V_cmp_ref rho_suc eta_v rps`` (suction density ``rho_suc``, volumetric efficiency ``eta_v``, speed
            ``rps``). None: the displacement that catalogue inverter twin-rotary compressors of ``ref`` have for
            ``hp_capacity`` taken as their catalogue cooling capacity
            (:func:`tmhp.default_inputs.estimate_displacement`), recorded in ``default_input_estimates``.
        dT_superheat [K]
            Suction superheat the expansion valve holds at the evaporator outlet. Every operating point has it, so the
            evaporator approach (the fluid entering the evaporator less the evaporating temperature) is at least
            ``dT_superheat + dT_hx_min``: a heat exchanger that would carry the duty at a smaller one runs there, and the
            evaporating temperature is lower for it. A discharge above ``T_dis_max`` lowers the superheat only where
            ``x_suction_min`` is below 1.
        dT_subcool [K]
            Liquid subcooling at the condenser outlet, capped at the condenser approach less ``dT_hx_min``: a small
            condenser approach runs with less subcooling, down to 0.
        dT_hx_min [K]
            Smallest temperature difference between the refrigerant leaving a heat exchanger and the fluid entering it.
            In the evaporator it sets the smallest approach, ``dT_superheat + dT_hx_min``, which must be below
            20 K, the largest the operating-point search tries (ValueError otherwise). In the
            condenser it caps the subcooling.
        hp_capacity [W]
            Nameplate capacity: the load-side duty the machine delivers at the rating condition
            (``rated_condition``), at which ``rps_rated`` is solved. The catalogue defaults of the arguments left as
            None are sized from it. It is the heating duty to the tank water at the rating condition
            (A7/W55 by default); it sizes the defaults of ``V_cmp_ref``, ``dV_fan_a_rated``, ``UA_ou_rated``,
            ``m_dot_w_rated`` and ``UA_tank_hx`` and the defrost heat, and a dynamic run charges the tank at this
            duty, or at the smaller duty an operating limit leaves.
        compressor_scale
            Scaling of the compressor maps, a :class:`~tmhp.compressor_efficiency.CompressorMapScale`. The maps
            (volumetric efficiency ``eta_v``, overall efficiency ``eta_ov`` and heat-loss share ``f_loss``) are
            fitted to one measured 46 cm³ R290 scroll; a scale matches them to another machine, and
            :func:`tmhp.calibrate_compressor` fits one to a catalogue. None: the maps as they are. Anything else, a
            subclass of CompressorMapScale included, raises TypeError.
        rps_min [rev/s]
            Lowest compressor speed of every solve, the solve of the rated speed included. Give it below
            ``rps_max`` (below 150 when ``rps_max`` is None). A steady request smaller than what the
            compressor delivers at this speed leaves the unit off (``failure_reason == "compressor_min_speed"``);
            a dynamic run meets smaller loads by switching the compressor on and off.
        rps_max [rev/s]
            Highest compressor speed. None: ``max(120, 1.5 rps_rated)``, set once ``rps_rated`` is known; the rated
            speed itself is then searched up to 150. A given value also bounds the search for the rated speed.
        rps_rated [rev/s]
            Compressor speed of the reference state, at which the machine delivers ``hp_capacity`` at the rating
            condition. None: solved there between ``rps_min`` and ``rps_max``; a capacity that no speed in that
            range delivers, or a rating point that condenses above ``T_cond_max``, raises ``ReferenceStateError``.
            A given value is used as given. It sets the default ``rps_max``. It is also the denominator
            of the reported speed ratio ``n_star [-]``.
        m_dot_ref_rated [kg/s]
            Refrigerant mass flow of the reference state. None: the mass flow of the state that delivers
            ``hp_capacity`` at the rating condition, solved even when ``rps_rated`` is given (that solve does not
            use the given speed); with ``rps_rated`` given, a state that cannot be solved leaves it None and issues
            a RuntimeWarning. With both given, nothing is solved and ``reference_state`` is None. It is
            stored only: no calculation uses it.
        rated_condition
            Rating condition of the reference state. None: the model's standard point. A mapping with any of the
            keys ``mode``, ``source_T_C``, ``load_T_C`` and ``standard`` changes that point (other keys raise
            ValueError, and a changed temperature without ``standard`` is named "user-specified rating
            condition"); a :class:`~tmhp.reference_state.RatingCondition` is used as given, its heat-exchanger
            sides included and its mode not checked. The standard point is EN 14511-2 A7/W55 (outdoor air at 7 °C,
            water leaving the tank heat exchanger at 55 °C), and ``"heating"`` is the only mode a mapping accepts
            (another raises ValueError). Its outdoor air temperature is
            where the ``"reduce_duty"`` set-point cap is evaluated (``charge_limit_reference_C``).

        Operating limits
        ----------------
        PR_cycle_min
            Lowest compressor pressure ratio, condensing over evaporating pressure. A cycle below it is raised onto
            it: the condensing pressure becomes ``PR_cycle_min`` times the evaporating pressure. Must be at least 1
            and below ``PR_cycle_max``.
        PR_cycle_max
            Highest compressor pressure ratio; the default is the limit of a single-stage scroll. A cycle above it has
            no operating point; a request that needs one is delivered short or leaves the unit off, as the introduction
            says (``failure_reason == "pr_above_max"`` when this limit leaves it off).
        T_cond_max [°C]
            Highest condensing temperature of the compressor envelope (a dew point for a blend). ``"auto"``: the
            refrigerant's value (R290 75, R32, R410A and R407C 65, R134a 80, R1234yf 75, R1234ze(E) 90, R600a 100, R717
            70), never above the dew point at 0.9 of the critical pressure, which alone is the value for a refrigerant
            not listed. None: no limit. A given value is used as given and must lie below the critical temperature. When
            the reference state is solved, a rating point that condenses above it is refused (see ``rps_rated``). A duty
            that condenses above it is refused: the request is delivered short or leaves the unit off, as the
            introduction says (``failure_reason == "condensing_temp_above_max"`` when this limit leaves it off). The
            tank set points are capped below it as ``condensing_limit_control`` says.
        T_dis_max [°C]
            Highest compressor discharge temperature. ``"auto"``: the refrigerant's protection value, 150 for R32 and
            135 for every other refrigerant. None: no limit. A number must lie within [0, 300]. A state above it is
            refused, and the request is delivered short or leaves the unit off, as the introduction says
            (``failure_reason == "discharge_temp_above_max"`` when this limit leaves it off). ``x_suction_min`` lets
            the model cool the suction first.
        x_suction_min
            Lowest suction vapour quality, in (0, 1]. 1, the default for every refrigerant (``"auto"`` and None mean it
            too): the suction stays dry at ``dT_superheat``, and a discharge above ``T_dis_max`` is answered by the duty
            alone. Below 1 the discharge-temperature control is on: a cycle that discharges above ``T_dis_max`` is
            solved again with the superheat lowered towards 0 K and then with a wet suction down to this quality, as in
            a machine that cools its suction (some R32 rotary units do). The compressor maps extrapolate to a wet
            suction, and the reliability of the compressor (liquid slugging, oil dilution) is not evaluated. A row the
            control acted on has ``discharge_control`` True and its quality in ``quality_ref_cmp_in [-]``.
        condensing_limit_control
            What a dynamic run does where ``hp_capacity`` condenses on ``T_cond_max``, which happens with the tank
            at ``T_cond_max`` (the bubble point of that pressure for a blend) less ``hp_capacity / K_tank_hx``.
            ``"reduce_duty"``: an inverter unit that slows down and keeps charging at the largest duty inside the
            limit, down to its smallest continuous duty; a ``T_tank_w_upper_bound`` is lowered only where that
            smallest duty meets the limit, or, where another limit withholds the reduced duty or the search finds no
            continuous duty below ``hp_capacity`` at the tank temperature of ``"stop"``, to that temperature.
            ``"stop"``: the charge ends where ``hp_capacity`` meets the limit, and an upper set point above that tank
            temperature is lowered to it. A lowered set point comes with an
            :class:`~tmhp.operating_limits.OperatingLimitWarning`, and the values asked for stay in
            ``T_tank_w_setpoints_requested``. ``analyze_steady`` is the same with either value. Any other value
            raises ValueError. The ``"reduce_duty"`` cap is evaluated at the rating point's outdoor air
            (``charge_limit_reference_C``), each step applies the limit of its own outdoor air, and the class
            docstring says where another limit withholds the reduced duty.

        Heat exchangers
        ---------------
        LMTD_tank_hx_rated [K]
            Rating-point LMTD of the tank heat exchanger, an external plate condenser fed with tank water by a
            circulation pump (the tank water is the water entering it). Its conductance is ``UA_tank_hx = hp_capacity /
            LMTD_tank_hx_rated`` [W/K], stated at ``m_dot_w_rated``; per kelvin of condensing temperature above the tank
            water it carries ``K_tank_hx = C_w (1 - exp(-UA_tank_hx / C_w))`` with ``C_w = m_dot_w_rated c_w``, or
            ``UA_tank_hx`` itself without circulating water (``m_dot_w_rated`` 0). The condenser carries the nameplate
            at the rating point, so this is its LMTD there. A smaller value is a larger exchanger. None: 4.0 K
            (:func:`tmhp.default_inputs.estimate_rated_LMTD`), recorded in ``default_input_estimates``. Give it when
            ``m_dot_w_rated`` is 0: None then raises ValueError. Must be positive and finite.
        dT_w_rated [K]
            Water temperature rise across the tank heat exchanger at ``hp_capacity``, used only for the default
            ``m_dot_w_rated``.
        m_dot_w_rated [kg/s]
            Water flow through the tank heat exchanger (the circulation flow) at which ``UA_tank_hx`` is stated and
            with which the model runs. None: ``hp_capacity / (c_w dT_w_rated)``. 0: no circulating water, a coil in
            or around the tank whose ``UA_tank_hx`` works against the tank temperature. A dynamic run
            uses this flow throughout, and ``analyze_steady`` takes another one through its ``m_dot_w``.
        LMTD_ou_rated [K]
            Rating-point LMTD of the outdoor coil, the evaporator, at ``dV_fan_a_rated``. Its conductance is
            ``UA_ou_rated = hp_capacity / LMTD_ou_rated`` [W/K]; at another airflow ``dV`` it is ``UA_ou_rated (dV /
            dV_fan_a_rated)^n_ou``. The LMTD is the nameplate divided by the conductance, so it is the exchanger's
            log-mean temperature difference at the rating point only where the exchanger carries the nameplate there.
            The outdoor coil absorbs the nameplate less the compressor work, so its LMTD at the rating point is smaller
            than this value by that ratio. None: 6.5 K (:func:`tmhp.default_inputs.estimate_rated_LMTD`), recorded in
            ``default_input_estimates``; that of a dry coil. Must be positive and finite.
        n_ou
            Exponent of the airflow ratio in the outdoor coil's conductance,
            ``UA = UA_ou_rated (dV / dV_fan_a_rated)^n_ou``.
        outdoor_wet_coil
            Whether the outdoor coil takes water out of the outdoor air where the evaporating temperature is below
            the air's dew or frost point. True: the coil duty is the sensible heat plus the latent heat of the water
            condensed, or frozen below 0.01 °C, at the outdoor relative humidity of the call (``RH_out``). False: a
            dry coil, sensible heat only. Anything other than True or False raises ValueError. The rating point and
            the defaults are those of the dry coil either way.

        Outdoor-unit fan
        ----------------
        dV_fan_a_rated [m³/s]
            Rated airflow of the outdoor fan, by default its largest (see ``dV_fan_a_max``): ``UA_ou_rated``,
            ``E_fan_rated`` and the default airflow limits are stated at it. None: the largest fan airflow that
            air-to-water outdoor units of this heating capacity publish
            (:func:`tmhp.default_inputs.estimate_max_airflow`), recorded in ``default_input_estimates``.
        dV_fan_a_min [m³/s]
            Smallest airflow of the outdoor fan. None: ``0.15 dV_fan_a_rated``. With the generic ASHRAE curve in
            ``vsd_coeffs`` a smaller value is raised to ``0.15 dV_fan_a_rated``, and limits that do not overlap 0.15
            to 1.0 of ``dV_fan_a_rated`` raise ValueError; any other curve, the default one included, takes it as
            given. Equal to ``dV_fan_a_max`` it describes a constant-speed fan. Must be at
            least 0 and not above ``dV_fan_a_max``.
        dV_fan_a_max [m³/s]
            Largest airflow of the outdoor fan. None: ``dV_fan_a_rated``. With the generic ASHRAE curve a larger
            value is lowered to ``dV_fan_a_rated``; any other curve takes it as given. Must be positive.
        E_fan_rated [W]
            Electric power of the outdoor fan at ``dV_fan_a_rated``, for example a catalogue fan power. None:
            ``dV_fan_a_rated dP_fan_rated / eta_fan_rated``. The fan draws it times the curve of ``vsd_coeffs``; the
            default curve gives 0.998 of it at ``dV_fan_a_rated``. Do not give it together with ``dP_fan_rated`` or
            ``eta_fan_rated``: that raises ValueError.
        dP_fan_rated [Pa]
            Pressure rise of the outdoor fan at ``dV_fan_a_rated``, used only to compute ``E_fan_rated`` when that
            is None. None: 60.
        eta_fan_rated
            Efficiency of the outdoor fan from electric power to air power at ``dV_fan_a_rated``, used only to
            compute ``E_fan_rated`` when that is None. None: 0.6. Must lie in (0, 1].
        A_cross [m²]
            Face area of the outdoor coil. It gives only the reported face velocity ``v_ou_a [m/s]``, the airflow
            over ``A_cross``; the coil's conductance does not depend on it. None: ``dV_fan_a_rated / (2 m/s)``.
        vsd_coeffs
            Part-airflow power curve of the outdoor fan, a dict: the power is
            ``E_fan_rated max(0, c1 + c2 x + c3 x^2 + c4 x^3 + c5 x^4, power_min_ratio)`` with ``x`` the airflow
            over ``dV_fan_a_rated``. A missing coefficient ``c1`` to ``c5`` takes the ASHRAE 90.1 Appendix G
            Method 2 value, a missing ``power_min_ratio`` is 0, and ``curve_type="custom"`` marks a custom curve.
            None or an empty dict: the PNNL-26917 single-zone VAV curve, a custom curve with ``c1`` 0.027828,
            ``c2`` 0.026583, ``c3`` -0.087069, ``c4`` 1.030920, ``c5`` 0 and ``power_min_ratio`` 0.10. Coefficients
            equal to the ASHRAE ones, without ``curve_type="custom"``, are the generic ASHRAE curve, which holds the
            airflow within 0.15 to 1.0 of ``dV_fan_a_rated``.

        Frost and defrost
        -----------------
        defrost
            Frost on the outdoor coil and its reverse-cycle defrost, the EnergyPlus / DOE-2.1E adjustment of a
            :class:`~tmhp.defrost.DefrostModel`. True: ``DefrostModel()`` with its defaults (frost at and below
            5 °C outdoor air). A DefrostModel is used as given. None or False: no frost, the frost-free steady
            state. Any other value raises ValueError. With frost, ``analyze_steady`` and each dynamic step report
            the mean over frosting and defrost, the defrost takes its heat from the tank, and an outdoor relative
            humidity that a call does not give is the model's ``RH_out``.

        Tank
        ----
        r0 [m]
            Inner radius of the cylindrical tank. With ``H`` it gives the full volume ``pi r0^2 H`` and the water's
            heat capacity; the wall layers start at it.
        H [m]
            Height of the tank, of its water and of its side wall.
        T_tank_w_upper_bound [°C]
            Upper set point of the tank thermostat: a running compressor stops when the tank water reaches it. A
            value above the tank temperature the compressor envelope allows is lowered to that temperature, as
            ``condensing_limit_control`` says. Must be above ``T_tank_w_lower_bound``.
        T_tank_w_lower_bound [°C]
            Lower set point of the tank thermostat: the compressor is called when the tank water falls to it, within
            ``hp_on_schedule``. When the upper set point is lowered to a limit, a lower set point that is not below
            that limit is moved down to keep the band's width.

        Tank wall
        ---------
        x_shell [m]
            Thickness of the tank shell, the inner layer of the side wall, the top and the bottom.
        x_ins [m]
            Thickness of the insulation outside the shell.
        k_shell [W/(m·K)]
            Thermal conductivity of the shell.
        k_ins [W/(m·K)]
            Thermal conductivity of the insulation.
        h_o [W/(m²·K)]
            Heat transfer coefficient from the outer surface of the tank to the surrounding air.
        T_sur [°C]
            Temperature of the air around the tank. The tank loses ``UA_tank_wall (T_tank - T_sur)``, where
            ``UA_tank_wall`` combines the shell and the insulation (radial conduction through the side wall, plane
            conduction through the top and the bottom) with ``h_o`` outside. It is the value a dynamic
            run uses when ``analyze_dynamic`` gets no ``T_sur_schedule``. A ``step`` takes it from its inputs and
            keeps it on the model, so a later run without a schedule uses the last step's value.
            ``analyze_steady`` has no wall loss.

        Tank water level
        ----------------
        tank_always_full
            Whether mains water replaces every draw at once, so that the tank stays full. False: the level varies;
            the draw lowers it, a refill valve opens when it falls to ``tank_level_lower_bound`` and closes when it
            is back at ``tank_level_upper_bound``, and a draw the tank cannot pass at its lowest level is reported
            as ``dV_mix_w_out_unmet [m3/s]``.
        tank_level_lower_bound
            Fill level, as a fraction of the full volume, at which the refill valve opens. Used only when
            ``tank_always_full`` is False. Must lie in [0, 1] and below ``tank_level_upper_bound``.
        tank_level_upper_bound
            Fill level, as a fraction of the full volume, at which the refill valve closes. Used only when
            ``tank_always_full`` is False. Must lie in [0, 1].
        dV_tank_w_in_refill [m³/s]
            Make-up water flow while the refill valve is open: with ``tank_always_full`` False, and between draws
            with ``prevent_simultaneous_flow``. A step in which this flow would overshoot the target level takes
            the part that reaches it.
        prevent_simultaneous_flow
            Whether make-up water and the hot-water draw are kept apart in a tank kept full
            (``tank_always_full=True``): a step that draws takes no make-up, and a step without a draw refills at
            ``dV_tank_w_in_refill`` until the tank is full, so the level varies. With ``tank_always_full=False`` it
            changes nothing.

        Hot-water draw
        --------------
        T_mix_w_out [°C]
            Delivery temperature of the mixing valve at the tank outlet: the valve mixes tank water with mains
            water to reach it. It delivers mains water alone when the mains water is not colder than it, and
            otherwise tank water unmixed when the tank is not hotter than it. A refrigerant whose
            critical temperature is not above it raises ValueError. A warning is issued when it is above
            ``T_tank_w_upper_bound`` or not above the mains water temperature. The mains water is at
            ``T_sup_w``.
        T_sup_w [°C]
            Mains water temperature: the make-up water entering the tank and the cold side of the mixing valve. It
            is the value a dynamic run uses when ``analyze_dynamic`` gets no ``T_sup_w_schedule``. A ``step`` takes
            it from its inputs and keeps it on the model, so a later run without a schedule uses the last step's
            value. ``analyze_steady`` draws no water and only reports it.
        Heat-pump schedule
        ------------------
        hp_on_schedule
            Hours of the day in which the heat pump may run, a list of ``(start_hour, end_hour)`` windows with
            ``0 <= start_hour <= end_hour <= 24``. The hour is a step's ``current_time_s`` modulo 24 h, and it is
            in a window when ``start_hour <= hour < end_hour``. Outside every window the compressor is off,
            whatever the tank temperature and the minimum run time. None: ``[(0.0, 24.0)]``, always. Split a
            window across midnight in two; ``start_hour == end_hour`` is an empty window.
        min_on_time_s [s]
            Minimum compressor run time: a compressor that started runs at least this long, past the upper set
            point if need be, but not past the tank cut-out, 100 °C at most: with ``"stop"`` the tank temperature
            at which ``hp_capacity`` condenses on ``T_cond_max``, with ``"reduce_duty"`` the one at which the
            smallest continuous duty does, or the ``"stop"`` one in a step where reduced-duty charging is withheld
            (``reduced_duty_withheld``). Nor does it run past the hottest tank for which the pressure ratio and the
            discharge temperature leave a duty (``hp_stop_reason``). 0: no minimum.
        min_off_time_s [s]
            Minimum compressor rest time: after a stop the compressor waits at least this long before a call can start
            it again. 0: no minimum. With ``"reduce_duty"``, where reduced-duty charging is not withheld, it also sets
            what the compressor does once a call brings the tank to the condensing cut-out, by the heat the tank loses
            there without the compressor (losses and draws, less any other heat it takes in). Where it loses as much as
            the compressor delivers at the cut-out, or more, the compressor runs on while the call lasts, and the tank
            stays at the cut-out or, losing more, settles below it. Where it loses less, but some, a value of 0, or one
            too small to count as a switching time (the step solve treats times below a microsecond as instants), holds
            the tank at the cut-out while the call lasts, and a larger value stops the compressor there and starts it
            again once this time has passed, the call still lasts and the tank has cooled below the cut-out. Where it
            loses none, the compressor stops. With either option the same holds at the colder tank at which the
            discharge temperature or the pressure ratio ends a charge (``hp_stop_reason``).

        Solar and battery subsystems
        ----------------------------
        stc
            Subsystem on the tank in the place of a solar thermal collector: an object with the ``step`` and
            ``assemble_results`` methods of :class:`~tmhp.dynamic_context.Subsystem`. None: none. Each step of a dynamic
            run passes it the irradiance schedules and adds the heat and electric power it reports to the tank water. A
            :class:`~tmhp.subsystems.SolarThermalCollector` has neither method and raises TypeError. A collector is
            modelled by the solar variants, :class:`~tmhp.ashpb_stc_preheat.ASHPB_STC_preheat` (the collector preheats
            the mains water) and :class:`~tmhp.ashpb_stc_tank.ASHPB_STC_tank` (a collector loop on the tank).
        pv
            Subsystem on the tank in the place of a photovoltaic system, with the same methods and the same coupling as
            ``stc``. None: none. A :class:`~tmhp.subsystems.PhotovoltaicSystem` has neither method and raises TypeError.
            The battery variant :class:`~tmhp.ashpb_pv_ess.ASHPB_PV_ESS` supplies the heat pump from a photovoltaic
            system, a battery and the grid.
        uv
            UV disinfection lamp in the tank, a :class:`~tmhp.subsystems.UVLamp` or another subsystem with the same
            methods. None: no lamp. Each step adds the lamp's step-average electric power to ``E_tot`` and
            ``heat_to_water_fraction`` of it to the tank water as heat.

        Arguments without effect
        ------------------------
        dV_mix_w_out_max [m³/s]
            Largest hot-water flow at the mixing-valve outlet, stored as ``dV_mix_w_out_max``. No calculation uses
            it: the draw of a dynamic run is the ``dhw_usage_schedule`` of ``analyze_dynamic`` or the inputs of a
            ``step``. None: the model stores 0.0045. Giving it raises DeprecationWarning. Must be positive.
        """
        validate_ctor("ASHPB", with_stored_values("ASHPB", locals()))
        warn_deprecated_arguments("ASHPB", locals())
        without_effect = resolve_arguments_without_effect("ASHPB", locals())
        self.condensing_limit_control: str = resolve_condensing_limit_control(condensing_limit_control)
        #: The stretch on the condensing limit of the step's outdoor state (:meth:`_charge_stretch`).
        self._charge_stretch_cache: tuple[tuple[float, float | None], float | None, str | None] | None = None
        #: Why no duty runs, by tank temperature, in the outdoor state and with the limits last asked about
        #: (:meth:`_refusal_at`).
        self._refusals: tuple[tuple, dict[float, str | None]] = ((), {})
        self.defrost = resolve_defrost(defrost)
        if not isinstance(outdoor_wet_coil, bool):
            raise ValueError(f"outdoor_wet_coil must be True or False, got {outdoor_wet_coil!r}")
        #: Whether the outdoor coil takes water out of the outdoor air (the wet coil).
        self.outdoor_wet_coil: bool = outdoor_wet_coil
        #: Outdoor relative humidity of the step being solved (None: the frost model's default).
        self._RH_out_step: float | None = None
        #: Frost terms ``(m, Q_defrost)`` of the duty line at the step's outdoor state, and the limit that made them
        #: unnecessary (:meth:`_frost_mean_terms`).
        self._frost_terms_cache: tuple[tuple[float, float | None], tuple[float, float], str | None] | None = None
        if dV_fan_a_ref is not None:
            dV_fan_a_rated = dV_fan_a_ref
        # Resolve deprecated mapping
        if V_cmp_ref is None:
            # No displacement given: the one a compressor catalogue gives for this capacity
            # and refrigerant (tmhp.default_inputs), recorded in default_input_estimates.
            V_cmp_ref = V_disp_cmp if V_disp_cmp is not None else self._default_displacement(hp_capacity, ref)
        # Older aliases of the deprecated conductance inputs, folded into them
        # (the warning names the argument the value now comes through).
        if UA_tank_hx is None:
            UA_tank_hx = UA_tank if UA_tank is not None else UA_cond_design
        if UA_ou_rated is None:
            UA_ou_rated = UA_evap_design
        if dV_fan_a_rated is None:
            dV_fan_a_rated = dV_ou_fan_a_design
        if dP_fan_rated is None:
            dP_fan_rated = dP_ou_fan_design
        if A_cross is None:
            A_cross = A_cross_ou
        if eta_fan_rated is None:
            eta_fan_rated = eta_ou_fan_design
        if vsd_coeffs is None:
            vsd_coeffs = vsd_coeffs_ou

        if hp_on_schedule is None:
            hp_on_schedule = [(0.0, 24.0)]
        if not vsd_coeffs:
            vsd_coeffs = SINGLE_ZONE_VAV_COEFFICIENTS.copy()

        # --- 1. Refrigerant / cycle / compressor ---
        self.ref: str = ref
        self.V_cmp_ref: float = V_cmp_ref

        self.dT_superheat: float = dT_superheat
        self.dT_subcool: float = dT_subcool
        self.dT_hx_min: float = dT_hx_min
        # Compressor pressure-ratio envelope (floor -> clamp, ceiling -> reject)
        self.PR_cycle_min: float = PR_cycle_min
        self.PR_cycle_max: float = PR_cycle_max
        # Compressor speed search bounds [rev/s]
        self.rps_min: float = rps_min
        # rps_max=None: searched up to RATED_SPEED_SEARCH_MAX for the rated
        # speed, then replaced by default_rps_max(rps_rated) (reference_state).
        self._rps_max_derived: bool = rps_max is None
        self.rps_max: float = RATED_SPEED_SEARCH_MAX if rps_max is None else rps_max
        # Discharge-temperature limit [degC] ("auto": refrigerant default; None: off)
        self.T_dis_max: float | None = resolve_discharge_temp_max(T_dis_max, ref)
        # Maximum condensing temperature [degC] ("auto": refrigerant default; None: off)
        self.T_cond_max: float | None = resolve_condensing_temp_max(T_cond_max, ref)
        # Lowest suction quality of the discharge-temperature control (1: dry suction, no control)
        self.x_suction_min: float = resolve_x_suction_min(x_suction_min)
        #: Suction quality of the cycle being evaluated (< 1 only inside the control).
        self._x_suction: float = 1.0
        #: Suction superheat the control holds in it [K] (None: the control does not act).
        self._superheat_held: float | None = None
        #: Smallest evaporator approach of the search [K] (None: the one ``dT_superheat`` needs; `superheat_rule`).
        self._evaporator_floor: float | None = None
        # Records the PR-envelope event of the most recent _calc_state call
        # (None | ("pr_below_min", pr, bound) | ("pr_above_max", pr, bound)).
        self._last_pr_event: tuple[str, float, float] | None = None
        # Records an active-cycle infeasibility that must survive the HP-off
        # fallback long enough for analyze_steady() to expose it to adapters.
        self._last_cycle_failure_reason: str | None = None
        # Whether the last outdoor-approach search found every cycle on the speed floor.
        self._solve_bound_at_speed_floor: bool = False
        self.hp_capacity: float = hp_capacity

        self.n_ou: float = n_ou

        # --- 3. Outdoor unit fan ---
        # The rated airflow is the unit's largest: with none given it is the
        # largest fan step air-to-water outdoor units of this heating capacity
        # publish (tmhp.default_inputs), recorded in default_input_estimates.
        # The fan modulates below it; the outdoor coil's conductance and the
        # fan power are stated at it.
        if dV_fan_a_rated is None:
            self.dV_fan_a_rated = self._default_max_airflow(
                "dV_fan_a_rated",
                hp_capacity,
                side="outdoor",
                product="air_to_water",
                mode=self._rating_mode(rated_condition),
            )
        else:
            self.dV_fan_a_rated = dV_fan_a_rated

        self.dV_fan_a_ref = self.dV_fan_a_rated
        self.dV_fan_a_min, self.dV_fan_a_max = resolve_fan_flow_limits(
            self.dV_fan_a_ref,
            dV_fan_a_min,
            dV_fan_a_max,
            custom_curve=not is_generic_fan_curve(vsd_coeffs),
        )
        # Rated fan power: given, or rated flow x pressure / efficiency (None when the power is given).
        self.E_fan_rated: float
        self.dP_fan_rated: float | None
        self.eta_fan_rated: float | None
        self.E_fan_rated, self.dP_fan_rated, self.eta_fan_rated = resolve_fan_rated_power(
            self.dV_fan_a_rated,
            E_fan_rated,
            dP_fan_rated,
            eta_fan_rated,
            names=("E_fan_rated", "dP_fan_rated", "eta_fan_rated"),
        )

        # Default coil face area: a frontal air velocity of 2.0 m/s, typical of plain fin-and-tube coils
        # (Wang et al., 2000, DOI: 10.1016/S0017-9310(99)00333-6). It gives only the reported face velocity
        # v_ou_a; the coil's conductance and the fan power do not depend on it.
        if A_cross is None:
            self.A_cross = self.dV_fan_a_rated / 2.0  # Reference face velocity 2.0 m/s; not a maximum
        else:
            self.A_cross = A_cross

        self.vsd_coeffs: dict = vsd_coeffs
        self.fan_params: dict = {
            "fan_min_flow_rate": self.dV_fan_a_min,
            "fan_max_flow_rate": self.dV_fan_a_max,
            "fan_ref_flow_rate": self.dV_fan_a_rated,
            "fan_rated_flow_rate": self.dV_fan_a_rated,
            "fan_ref_power": self.E_fan_rated,
            "fan_rated_power": self.E_fan_rated,
        }

        # --- 2. Heat exchangers: rating-point LMTD -> UA = hp_capacity / LMTD (#311) ---
        # Each conductance is stated at the rated flow of its fluid.
        #
        # Tank side: an external plate condenser fed with tank water at the
        # rated circulation flow. The tank water the pump draws enters the
        # condenser, so the tank temperature is the condenser's water inlet; it
        # carries the heating nameplate at the rating point. With
        # m_dot_w_rated = 0 the no-flow form (an immersed coil against the tank
        # temperature) is used, whose LMTD depends on the installation: it has
        # no default.
        # (dT_w_rated > 0 and m_dot_w_rated >= 0 are checked by validate_ctor.)
        self.dT_w_rated: float = float(dT_w_rated)
        self.m_dot_w_rated: float = float(
            hp_capacity / (c_w * self.dT_w_rated) if m_dot_w_rated is None else m_dot_w_rated
        )
        self.LMTD_tank_hx_rated, self.UA_tank_hx = self._rated_conductance(
            tank_hx_input(LMTD_tank_hx_rated, UA_tank_hx, self.m_dot_w_rated), nameplate=hp_capacity
        )

        # Outdoor coil: an evaporator at the rated airflow; it absorbs less than
        # the heating nameplate at the rating point (the nameplate minus the
        # compressor work).
        self.LMTD_ou_rated, self.UA_ou_rated = self._rated_conductance(
            ExchangerInput("LMTD_ou_rated", LMTD_ou_rated, OUTDOOR_EVAPORATING_STRATUM, "UA_ou_rated", UA_ou_rated),
            nameplate=hp_capacity,
        )

        # --- Compressor reference state (rated speed, rated mass flow) ---
        self._initialize_reference_state(
            rps_rated=rps_rated,
            m_dot_ref_rated=m_dot_ref_rated,
            compressor_scale=compressor_scale,
            rated_condition=rated_condition,
        )

        # --- 4. Tank geometry and thermal props ---
        self.tank_physical: dict = {
            "r0": r0,
            "H": H,
            "x_shell": x_shell,
            "x_ins": x_ins,
            "k_shell": k_shell,
            "k_ins": k_ins,
            "h_o": h_o,
        }
        self.UA_tank_wall: float = calc_simple_tank_UA(
            **self.tank_physical,
        )
        self.T_sur_K: float = cu.C2K(T_sur)
        self.V_tank_full: float = math.pi * r0**2 * H
        self.C_tank: float = c_w * rho_w * self.V_tank_full

        self.dV_mix_w_out_max: float = without_effect["dV_mix_w_out_max"]
        self.T_tank_w_upper_bound: float = T_tank_w_upper_bound
        self.T_tank_w_lower_bound: float = T_tank_w_lower_bound
        limit_tank_setpoints_to_envelope(self, "AirSourceHeatPumpBoiler")
        self.T_sup_w: float = T_sup_w
        self.T_sup_w_K: float = cu.C2K(T_sup_w)
        self.T_tank_w_in: float = T_sup_w
        self.T_mix_w_out: float = T_mix_w_out
        self.T_tank_w_in_K: float = cu.C2K(T_sup_w)
        self.T_mix_w_out_K: float = cu.C2K(T_mix_w_out)

        # --- 5. Tank water level management ---
        self.tank_always_full: bool = tank_always_full
        self.tank_level_lower_bound: float = tank_level_lower_bound
        self.tank_level_upper_bound: float = tank_level_upper_bound
        self.dV_tank_w_in_refill: float = dV_tank_w_in_refill
        self.prevent_simultaneous_flow: bool = prevent_simultaneous_flow

        # --- 6. HP operating schedule ---
        self.hp_on_schedule: list[tuple[float, float]] = hp_on_schedule
        # Validated by validate_ctor (finite, >= 0).
        self.min_on_time_s: float = float(min_on_time_s)
        self.min_off_time_s: float = float(min_off_time_s)

        # --- 7. Subsystems (tmhp.dynamic_context.Subsystem) ---
        self._subsystems: dict[str, Any] = coupled_subsystems(
            type(self).__name__, SUBSYSTEM_ALTERNATIVES["ASHPB"], stc=stc, pv=pv, uv=uv
        )
        # Read by _needs_solar_input: a run passes the irradiance when either is given.
        self.stc: Any = stc
        self.pv: Any = pv

        # Flow-rate sync variables
        self.dV_tank_w_in: float = 0.0
        self.dV_tank_w_out: float = 0.0
        self.dV_mix_sup_w_in: float = 0.0
        self.dV_mix_w_out: float = 0.0

        # Reduced-duty charging: the thermostat's cap is the charging limit at
        # the rating point's outdoor air (it solves cycles, so it comes last).
        #: Source temperature the thermostat's cap was evaluated at [degC].
        self.charge_limit_reference_C: float = float(self.rated_condition.source.T_in_C)
        if self.condensing_limit_control == CONTROL_REDUCE_DUTY:
            limit_tank_setpoints_to_charge_limit(
                self,
                "AirSourceHeatPumpBoiler",
                self._frost_free_steady_floor(self.charge_limit_reference_C),
                f"at the rating point's {self.charge_limit_reference_C:g} °C outdoor air",
                self._frost_free_steady_cycle(self.charge_limit_reference_C),
            )

    def _frost_free(self, solve: Callable[..., Any]) -> Callable[..., Any]:
        """``solve`` with the frost correction switched off for the duration of each call.

        The condensing limit binds the frost-free cycle (the mean over frost
        and defrost is taken afterwards), so the steady solves that find the
        charging limit run without it.
        """

        def frost_free(*args: float) -> Any:
            defrost, self.defrost = self.defrost, None
            try:
                return solve(*args)
            finally:
                self.defrost = defrost

        return frost_free

    def _frost_free_steady_floor(self, T0: float) -> Callable[[float], float | None]:
        """Smallest continuous duty of the frost-free cycle at outdoor ``T0`` [°C], by tank temperature.

        :func:`~tmhp.compressor_envelope.steady_smallest_duty` without the
        frost correction. The outdoor humidity is resolved before the frost
        model is switched off: the wet coil sees the air the model sees.
        """
        return self._frost_free(steady_smallest_duty(self, T0=T0, RH_out=outdoor_humidity(None, self.defrost)))

    def _frost_free_steady_cycle(self, T0: float) -> Callable[[float, float], dict]:
        """The frost-free cycle at outdoor ``T0`` [°C], by tank temperature and duty asked for (as the floor above)."""
        return self._frost_free(steady_cycle(self, T0=T0, RH_out=outdoor_humidity(None, self.defrost)))

    def _rating_side(self, role: str, mode: str, T_in_C: float) -> HXSide:
        """Outdoor-air evaporator (source) and the tank heat exchanger (load).

        The load temperature of a rating condition is the standard's water
        *outlet* (``W55``). The plate condenser is rated with water entering at
        that outlet less the rise the rated flow takes at ``hp_capacity``; the
        no-flow form (``m_dot_w_rated = 0``) works against a tank at it.
        """
        if role == "source":
            return AirCoilSide("air", T_in_C, self.UA_ou_rated, self.dV_fan_a_ref)
        return tank_hx_rating_side(T_in_C, self.UA_tank_hx, self.m_dot_w_rated, self.hp_capacity)

    @property
    def K_tank_hx(self) -> float:
        """Heat the tank heat exchanger carries per kelvin of condensing temperature above the tank water [W/K].

        ``C_w (1 - exp(-UA_tank_hx / C_w))`` with ``C_w = m_dot_w_rated c_w`` (the
        plate condenser at its rated circulation flow, the tank water entering
        it), or ``UA_tank_hx`` for the no-flow form (``m_dot_w_rated = 0``).
        """
        return calc_tank_hx_conductance(self.UA_tank_hx, self.m_dot_w_rated)

    def _circulation_flow(self, m_dot_w: float | None) -> float:
        """Condenser water flow of one call [kg/s]: ``None`` is the rated circulation flow."""
        return self.m_dot_w_rated if m_dot_w is None else float(m_dot_w)

    # =============================================================
    # Refrigerant cycle physics (ASHP-specific)
    # =============================================================

    @envelope_checked(reject=False)
    @reject_invalid_efficiency
    def _calc_state(
        self,
        dT_ref_ou: float,
        T_tank_w: float,
        Q_ref_tank: float,
        T0: float,
        *,
        flow_state: dict,
        w_ou_a_in: float | None = None,
        m_dot_w: float | None = None,
        hx_diag: dict | None = None,
    ) -> dict | None:
        """Evaluate refrigerant cycle at a given operating point.

        Parameters
        ----------
        dT_ref_ou : float
            Evaporator approach ΔT [K].
        T_tank_w : float
            Tank water temperature [°C].
        Q_ref_tank : float
            Target condenser heat rate [W].
        T0 : float
            Dead-state / outdoor-air temperature [°C].
        flow_state : dict
            Explicit mixing-valve / tank-flow context. Must contain:
            ``dV_mix_w_out``, ``dV_tank_w_out``, ``dV_tank_w_in``,
            ``dV_mix_sup_w_in``. Replaces former implicit ``self.dV_*`` reads.
        w_ou_a_in : float | None
            Humidity ratio of the outdoor air entering the coil [kg water /
            kg dry air] (:meth:`_outdoor_humidity_ratio`). With
            ``outdoor_wet_coil`` the coil takes water out of it where the
            evaporating temperature is below its dew or frost point
            (:func:`~tmhp.heat_exchanger.calc_HX_perf_for_target_heat`,
            ``w_a_in``); otherwise it is only reported. ``None`` (no
            humidity: the dry coil, NaN humidity keys) is for a caller that
            evaluates a cycle by itself; the solves pass it.
        m_dot_w : float | None
            Water flow through the condenser [kg/s]; ``T_tank_w`` is the water
            entering it. ``None`` is the rated circulation flow
            (``m_dot_w_rated``); ``0`` the no-flow form, the conductance
            working against the tank temperature. The water specific heat is
            the shared constant ``c_w`` (``tmhp.constants``).
        hx_diag : dict | None
            When given, receives the outdoor-coil solution of an active
            cycle, including its signed capacity margins at the fan flow
            limits (``min_flow_capacity_margin_W``,
            ``max_flow_capacity_margin_W``) that the outdoor-approach search
            solves its band edges from. Left untouched when no cycle exists.

        Returns
        -------
        dict | None
            Cycle performance dictionary; ``None`` if infeasible.
        """
        m_dot_w = self._circulation_flow(m_dot_w)
        if m_dot_w > 0:
            # Flow-dependent ε-NTU: circulating water passing a constant
            # condensing-temperature surface (same physics as the outdoor-side HX,
            # cf. enex_functions.calc_HX_perf_for_target_heat)
            C_w_tank = m_dot_w * c_w
            eps_tank_hx = 1.0 - math.exp(-self.UA_tank_hx / C_w_tank)
            K_tank_hx = C_w_tank * eps_tank_hx
        else:
            # No flow (an immersed or wrapped coil): there is no water-side
            # capacity rate, so no effectiveness to define either -- the
            # conductance carries the whole description.
            C_w_tank = float("nan")
            eps_tank_hx = float("nan")
            K_tank_hx = self.UA_tank_hx

        # Heat transferred per kelvin of tank-side approach. The approach that
        # goes into the cycle is the one implied by the *requested* duty; when
        # the compressor turns out to be outside its modulating band, the
        # closure below re-solves it against the heat actually delivered.
        dT_ref_tank = Q_ref_tank / K_tank_hx if Q_ref_tank > 0 else 0.0

        T_tank_w_K: float = cu.C2K(T_tank_w)
        T0_K: float = cu.C2K(T0)

        T_ou_sat_K: float = T0_K - dT_ref_ou
        T_tank_sat_K: float = T_tank_w_K + dT_ref_tank

        is_active: bool = Q_ref_tank > 0.0

        if not is_active:
            # Flow state (explicit parameter, no side-effect reads)
            dV_tank_w_out: float = flow_state["dV_tank_w_out [m3/s]"]
            dV_tank_w_in: float = flow_state["dV_tank_w_in [m3/s]"]
            dV_mix_sup_w_in: float = flow_state["dV_mix_sup_w_in [m3/s]"]
            dV_mix_w_out_val: float = flow_state["dV_mix_w_out [m3/s]"]

            if dV_mix_w_out_val == 0:
                T_mix_w_out_val: float = np.nan
                T_mix_w_out_val_K: float = np.nan
            else:
                mix: dict = calc_mixing_valve_temp(
                    T_tank_w_K,
                    self.T_sup_w_K,
                    self.T_mix_w_out_K,
                )
                T_mix_w_out_val = mix["T_mix_w_out"]
                T_mix_w_out_val_K = mix["T_mix_w_out_K"]

            # Energy balance: Q_tank_w_in + Q_ref_tank = Q_tank_w_out + Q_tank_loss + dU_tank/dt
            Q_tank_w_in: float = calc_energy_flow(G=c_w * rho_w * dV_tank_w_in, T=self.T_tank_w_in_K, T0=T0_K)
            Q_tank_w_out: float = calc_energy_flow(G=c_w * rho_w * dV_tank_w_out, T=T_tank_w_K, T0=T0_K)
            Q_mix_sup_w_in: float = calc_energy_flow(G=c_w * rho_w * dV_mix_sup_w_in, T=self.T_sup_w_K, T0=T0_K)
            Q_mix_w_out: float = mixed_water_enthalpy_flow(dV_mix_w_out_val, T_mix_w_out_val_K, T0_K)

            cs = calc_ref_state(
                T_evap_K=T_ou_sat_K,
                T_cond_K=T_tank_sat_K,
                refrigerant=self.ref,
                eta_ov=1.0,
                f_loss=0.0,
                mode="heating",
                dT_superheat=self.dT_superheat,
                dT_subcool=0.0,
                is_active=False,
            )

            result: dict = reportable_state(cs)
            result.update(
                {
                    "hp_is_on": False,
                    "converged": True,
                    "converged_rps": True,
                    "capacity_clamped": None,
                    "pr_floor_active": False,
                    "ou_fan_flow_min_limit": False,
                    "ou_fan_flow_max_limit": False,
                    # Temperatures [°C]
                    "T_ou_a_in [°C]": T0,
                    "T_ou_a_mid [°C]": T0,
                    "T_ou_a_out [°C]": T0,
                    "T_tank_w [°C]": T_tank_w,
                    "T_sup_w [°C]": self.T_sup_w,
                    "T_tank_w_in [°C]": self.T_tank_w_in,
                    "T_mix_w_out [°C]": T_mix_w_out_val,
                    "T0 [°C]": T0,
                    # Volume flow rates [m3/s]
                    "dV_ou_a [m3/s]": 0.0,
                    "v_ou_a [m/s]": 0.0,
                    "dV_mix_w_out [m3/s]": max(dV_mix_w_out_val, 0.0),
                    "dV_tank_w_out [m3/s]": max(dV_tank_w_out, 0.0),
                    "dV_tank_w_in [m3/s]": max(dV_tank_w_in, 0.0),
                    "dV_mix_sup_w_in [m3/s]": max(dV_mix_sup_w_in, 0.0),
                    "m_dot_ref [kg/s]": 0.0,
                    "cmp_rpm [rpm]": 0.0,
                    # Energy rates [W]
                    "E_ou_fan [W]": 0.0,
                    "Q_ref_ou [W]": 0.0,
                    "Q_ou_a [W]": 0.0,
                    **outdoor_coil_moisture_keys(w_ou_a_in),
                    "E_cmp [W]": 0.0,
                    "Q_cmp_loss [W]": 0.0,
                    "Q_ref_tank [W]": 0.0,
                    "Q_tank_w_in [W]": Q_tank_w_in,
                    "Q_tank_w_out [W]": Q_tank_w_out,
                    "Q_mix_sup_w_in [W]": Q_mix_sup_w_in,
                    "Q_mix_w_out [W]": Q_mix_w_out,
                    "E_tot [W]": 0.0,
                    # COP metrics
                    "cop_ref [-]": np.nan,
                    "cop_sys [-]": np.nan,
                }
            )
            return result

        # --- Active state calculations ---
        self._last_cycle_failure_reason = None

        def _cycle_unchecked(dT_tank: float, rps_fixed: float | None = None) -> dict | None:
            """Refrigerant cycle for one tank-side approach temperature.

            ``rps_fixed`` holds the compressor at a given speed instead of
            solving for the requested duty; the speed-floor closure below runs
            the machine at its bound and lets the approach move instead.
            Returns ``None`` when the cycle is infeasible.
            """
            # Low-lift feasibility is enforced downstream by the compressor
            # pressure-ratio floor (PR_cycle_min); a separate fixed minimum lift is
            # redundant and non-transferable across refrigerants/operating levels.
            actual_dT_subcool = liquid_subcooling(self.dT_subcool, dT_tank, self.dT_hx_min)
            actual_dT_superheat = cycle_superheat(self, dT_ref_ou)
            T_cond_K = T_tank_w_K + dT_tank

            cs_i, h_cmp_out_isen = calc_ref_state_without_discharge(
                T_evap_K=T_ou_sat_K,
                T_cond_K=T_cond_K,
                refrigerant=self.ref,
                mode="heating",
                dT_superheat=actual_dT_superheat,
                x_suction=self._x_suction,
                dT_subcool=actual_dT_subcool,
            )

            ratio = cs_i["P_ref_cmp_out [Pa]"] / cs_i["P_ref_cmp_in [Pa]"] if cs_i["P_ref_cmp_in [Pa]"] > 0 else 1.0

            # Compressor pressure-ratio envelope guard (see compressor_envelope.py).
            # Ceiling -> reject; floor -> clamp the cycle onto PR_cycle_min by holding
            # the evaporator (outdoor) pressure and projecting the condensing
            # (tank-side) pressure, then refresh the state. Recorded for the
            # analyze_steady hint; no print here (runs inside the optimiser loop).
            self._last_pr_event = None
            pr_event = check_pr_envelope(ratio, self.PR_cycle_min, self.PR_cycle_max)
            pr_clamped_i = pr_event == "pr_below_min"
            if pr_event == "pr_above_max":
                self._last_pr_event = ("pr_above_max", ratio, self.PR_cycle_max)
                return None
            if pr_event == "pr_below_min":
                self._last_pr_event = ("pr_below_min", ratio, self.PR_cycle_min)
                P_evap_clamp = cs_i["P_ref_cmp_in [Pa]"]
                P_cond_clamp = self.PR_cycle_min * P_evap_clamp
                T_cond_K = props_si("T", "P", P_cond_clamp, "Q", 0, self.ref)
                cs_i, h_cmp_out_isen = calc_ref_state_without_discharge(
                    T_evap_K=T_ou_sat_K,
                    T_cond_K=T_cond_K,
                    refrigerant=self.ref,
                    mode="heating",
                    dT_superheat=actual_dT_superheat,
                    x_suction=self._x_suction,
                    dT_subcool=actual_dT_subcool,
                )
                ratio = (
                    cs_i["P_ref_cmp_out [Pa]"] / cs_i["P_ref_cmp_in [Pa]"]
                    if cs_i["P_ref_cmp_in [Pa]"] > 0
                    else self.PR_cycle_min
                )

            if T_cond_K <= T_tank_w_K:
                # Condensing temperature at/below tank/loop inlet temperature:
                # heat transfer to the circulating water is thermodynamically infeasible.
                self._last_cycle_failure_reason = "t_cond_below_t_in"
                return None

            h_cmp_in = cs_i["h_ref_cmp_in [J/kg]"]
            h_exp_in = cs_i["h_ref_exp_in [J/kg]"]

            scale = self.compressor_scale
            P_cond = cs_i["P_ref_cmp_out [Pa]"]
            work = compression_work(cs_i["rho_ref_cmp_in [kg/m3]"], h_cmp_in, h_cmp_out_isen)

            def _residual_rps(rps):
                eta_r = scale.evaluate(ratio, rps, P_cond, work)

                h_cmp_out = discharge_enthalpy(h_cmp_in, h_cmp_out_isen, eta_r.eta_ov, eta_r.f_loss)
                dh_cond_local = h_cmp_out - h_exp_in

                m_dot = self.V_cmp_ref * cs_i["rho_ref_cmp_in [kg/m3]"] * eta_r.eta_v * rps
                return (m_dot * dh_cond_local) - Q_ref_tank

            if rps_fixed is None:
                rps_i, converged_i, clamped_i = solve_compressor_speed(_residual_rps, self.rps_min, self.rps_max)
            else:
                rps_i, converged_i, clamped_i = rps_fixed, True, None

            eta_i = scale.evaluate(ratio, rps_i, P_cond, work)

            # Discharge state from the compressor's energy balance at the final speed
            cs_i = with_discharge_state(cs_i, h_cmp_out_isen, eta_i.eta_ov, eta_i.f_loss, self.ref)

            m_dot_i = self.V_cmp_ref * cs_i["rho_ref_cmp_in [kg/m3]"] * eta_i.eta_v * rps_i
            E_cmp_i = compressor_power(m_dot_i, h_cmp_in, h_cmp_out_isen, eta_i.eta_ov)
            return {
                "cs": cs_i,
                "rps": rps_i,
                "converged_rps": converged_i,
                "capacity_clamped": clamped_i,
                "pr_floor_active": pr_clamped_i,
                "pr": ratio,
                "eta": eta_i,
                "m_dot_ref": m_dot_i,
                # The approach the cycle actually runs at: equal to the input
                # unless the pressure-ratio floor moved the condensing state.
                "dT_tank": T_cond_K - T_tank_w_K,
                "Q_tank": m_dot_i * (cs_i["h_ref_cmp_out [J/kg]"] - cs_i["h_ref_exp_in [J/kg]"]),
                "Q_ou": m_dot_i * (cs_i["h_ref_cmp_in [J/kg]"] - cs_i["h_ref_exp_out [J/kg]"]),
                "E_cmp": E_cmp_i,
                "Q_cmp_loss": eta_i.f_loss * E_cmp_i,
            }

        def _cycle(dT_tank: float, rps_fixed: float | None = None) -> dict | None:
            """:func:`_cycle_unchecked`, with no saturation state counted as infeasible.

            A condensing temperature at or above the critical point (tank
            temperature plus approach, or an approach widened by the closure
            below) has no saturation state, and CoolProp raises. There is no
            condenser there, so the cycle is infeasible -- the same answer the
            GSHPB/WSHPB cycles give -- rather than an error escaping
            ``analyze_steady`` / ``step()``.
            """
            try:
                return _cycle_unchecked(dT_tank, rps_fixed)
            except ValueError as exc:
                if isinstance(exc, InvalidCompressorEfficiency):
                    raise
                return None

        def _close_tank_hx(state0: dict) -> dict | None:
            """Re-solve the approach against the heat the machine delivers.

            Outside the modulating band the compressor no longer meets the
            request, so an approach derived from the request describes a
            condenser transferring a different duty than the cycle produces.
            The speed is held at the bound it clamped onto and the approach
            becomes the unknown of

                Q_delivered(dT) = K_tank_hx * dT

            which is the same closure the outdoor coil already runs on. No
            correction factor enters; the root is the operating point at which
            the two descriptions of the condenser agree.
            """
            rps_bound = state0["rps"]

            def _residual(dT: float) -> float:
                st = _cycle(dT, rps_fixed=rps_bound)
                if st is None:
                    return float("nan")
                return float(st["Q_tank"] - K_tank_hx * st["dT_tank"])

            lo = hi = dT_ref_tank
            r0 = state0["Q_tank"] - K_tank_hx * state0["dT_tank"]
            if r0 > 0.0:
                # Over-delivery (speed floor): the approach has to widen.
                for _ in range(12):
                    hi = hi * 1.5 + 0.5
                    r_hi = _residual(hi)
                    if not math.isfinite(r_hi):
                        return None
                    if r_hi <= 0.0:
                        break
                else:
                    return None
            elif r0 < 0.0:
                # Shortfall (speed ceiling): the approach has to narrow.
                for _ in range(12):
                    lo = lo * 0.6
                    if lo < 1.0e-3:
                        return None
                    r_lo = _residual(lo)
                    if not math.isfinite(r_lo):
                        return None
                    if r_lo >= 0.0:
                        break
                else:
                    return None
            else:
                return state0

            try:
                dT_closed = brentq(_residual, lo, hi, xtol=1.0e-6, rtol=1.0e-12, maxiter=100)
            except (ValueError, RuntimeError):
                return None
            closed = _cycle(dT_closed, rps_fixed=rps_bound)
            if closed is None:
                return None
            closed["capacity_clamped"] = state0["capacity_clamped"]
            closed["converged_rps"] = state0["converged_rps"]
            return closed

        state = _cycle(dT_ref_tank)
        if state is None:
            return None

        if state["capacity_clamped"] is not None:
            saved_failure = self._last_cycle_failure_reason
            closed_state = _close_tank_hx(state)
            if closed_state is None:
                # The closure could not be bracketed. Keep the request-based
                # state; the non-zero `tank_hx_residual [W]` reported below is
                # what tells a caller the condenser balance is not closed.
                self._last_cycle_failure_reason = saved_failure
            else:
                state = closed_state

        cs = state["cs"]
        cmp_rps = state["rps"]
        converged_rps = state["converged_rps"]
        capacity_clamped = state["capacity_clamped"]
        pr_clamped = state["pr_floor_active"]
        m_dot_ref = state["m_dot_ref"]
        dT_ref_tank = state["dT_tank"]
        Q_ref_tank_calc = state["Q_tank"]
        Q_ref_ou = state["Q_ou"]
        E_cmp = state["E_cmp"]
        # Residual of the tank-side closure: zero by construction wherever the
        # compressor meets the request, and driven to zero at a speed bound.
        tank_hx_residual = Q_ref_tank_calc - K_tank_hx * dT_ref_tank

        HX_perf_ou: dict = calc_HX_perf_for_target_heat(
            Q_ref_target=Q_ref_ou,
            T_ou_a_in_C=T0,
            T_ref_evap_sat_K=cs["T_ref_evap_sat_K"],
            T_ref_cond_sat_l_K=cs["T_ref_cond_sat_l_K"],
            A_cross=self.A_cross,
            UA_rated=self.UA_ou_rated,
            dV_fan_ref=self.dV_fan_a_ref,
            dV_fan_min=self.dV_fan_a_min,
            dV_fan_max=self.dV_fan_a_max,
            custom_fan_curve=not is_generic_fan_curve(self.vsd_coeffs),
            is_active=True,
            exponent=self.n_ou,
            rho_air="inlet",
            # The wet coil: water leaves the outdoor air where the evaporating
            # temperature is below its dew or frost point (None: the dry coil).
            w_a_in=w_ou_a_in if self.outdoor_wet_coil else None,
            spare_area=spare_evaporator_area(self, dT_ref_ou, self._OUTDOOR_APPROACH_BOUNDS[0]),
        )
        if hx_diag is not None:
            hx_diag.update(HX_perf_ou)

        if HX_perf_ou.get("converged", True) is False:
            return {
                "converged": False,
                "_hx_diag": HX_perf_ou,
                # The cycle exists; only the coil does not carry it. The envelope
                # check judges it, and the discharge-temperature control, where
                # it is on, acts on it: the coil margins the search reads are
                # then those of the controlled cycle.
                CYCLE_KEY: reportable_state(cs),
                "converged_rps": bool(converged_rps),
                "capacity_clamped": capacity_clamped,
                "pr_floor_active": pr_clamped,
                "ou_fan_flow_min_limit": HX_perf_ou.get("min_limit", False),
                "ou_fan_flow_max_limit": HX_perf_ou.get("max_limit", False),
            }

        dV_ou_a: float = HX_perf_ou["dV_fan"]
        v_ou_a: float = dV_ou_a / self.A_cross
        # The flags say where the fan runs, not which branch the coil solve took.
        # At an optimum on a fan limit the coil balance is a root at that limit,
        # and the airflow lands a few 1e-9 either side of it depending on the
        # platform; a relative 1e-6 band makes both report the limit.
        at_min_airflow = bool(HX_perf_ou.get("min_limit", False)) or dV_ou_a <= self.dV_fan_a_min * (1.0 + 1e-6)
        at_max_airflow = bool(HX_perf_ou.get("max_limit", False)) or dV_ou_a >= self.dV_fan_a_max * (1.0 - 1e-6)
        T_ou_a_mid: float = HX_perf_ou["T_ou_a_mid"]
        Q_ou_a: float = HX_perf_ou["Q_ou_air"]

        E_ou_fan: float = calc_fan_power_from_dV_fan(
            dV_fan=dV_ou_a,
            fan_params=self.fan_params,
            vsd_coeffs=self.vsd_coeffs,
            is_active=True,
        )

        # The fan heat warms the same air mass the coil exchanged heat with
        # (density of the outdoor air drawn in, `air_properties`).
        C_ou_a: float = air_heat_capacity_rate(dV_ou_a, T0)
        T_ou_a_out: float = T_ou_a_mid + E_ou_fan / C_ou_a

        # --- Flow state (explicit parameter, no side-effect reads) ---
        # No type annotations here on purpose: the inactive branch above
        # (around L316) already binds these names; redeclaring with
        # `name: float = ...` triggers mypy [no-redef] even though the
        # earlier branch returns unconditionally.
        dV_tank_w_out = flow_state["dV_tank_w_out [m3/s]"]
        dV_tank_w_in = flow_state["dV_tank_w_in [m3/s]"]
        dV_mix_sup_w_in = flow_state["dV_mix_sup_w_in [m3/s]"]
        dV_mix_w_out_val = flow_state["dV_mix_w_out [m3/s]"]

        if dV_mix_w_out_val == 0:
            T_mix_w_out_val = np.nan
            T_mix_w_out_val_K = np.nan
        else:
            mix = calc_mixing_valve_temp(
                T_tank_w_K,
                self.T_sup_w_K,
                self.T_mix_w_out_K,
            )
            T_mix_w_out_val = mix["T_mix_w_out"]
            T_mix_w_out_val_K = mix["T_mix_w_out_K"]

        # Energy balance: Q_tank_w_in + Q_ref_tank = Q_tank_w_out + Q_tank_loss + dU_tank/dt
        Q_tank_w_in = calc_energy_flow(G=c_w * rho_w * dV_tank_w_in, T=self.T_tank_w_in_K, T0=T0_K)
        Q_tank_w_out = calc_energy_flow(G=c_w * rho_w * dV_tank_w_out, T=T_tank_w_K, T0=T0_K)
        Q_mix_sup_w_in = calc_energy_flow(G=c_w * rho_w * dV_mix_sup_w_in, T=self.T_sup_w_K, T0=T0_K)
        Q_mix_w_out = mixed_water_enthalpy_flow(dV_mix_w_out_val, T_mix_w_out_val_K, T0_K)

        result = reportable_state(cs)

        result.update(
            {
                "hp_is_on": True,
                "converged": bool(converged_rps),
                "converged_rps": bool(converged_rps),
                "capacity_clamped": capacity_clamped,
                "pr_floor_active": pr_clamped,
                # Heat-exchanger closure diagnostics. `dT_ref_tank` is the
                # approach the cycle ran at, `tank_hx_residual` how far the
                # condenser is from carrying the delivered duty.
                "dT_ref_tank [K]": dT_ref_tank,
                "UA_tank_hx [W/K]": self.UA_tank_hx,
                "C_w_tank [W/K]": C_w_tank,
                "epsilon_tank_hx [-]": eps_tank_hx,
                "tank_hx_residual [W]": tank_hx_residual,
                "UA_ou [W/K]": HX_perf_ou.get("UA", np.nan),
                "NTU_ou [-]": (HX_perf_ou.get("UA", np.nan) / C_ou_a if dV_ou_a > 0 else np.nan),
                "epsilon_ou [-]": HX_perf_ou.get("epsilon", np.nan),
                "PLR_request [-]": (Q_ref_tank / self.hp_capacity if self.hp_capacity > 0 else np.nan),
                "PLR_delivered [-]": (Q_ref_tank_calc / self.hp_capacity if self.hp_capacity > 0 else np.nan),
                "ou_fan_flow_min_limit": at_min_airflow,
                "ou_fan_flow_max_limit": at_max_airflow,
                # Temperatures [°C]
                "T_ou_a_in [°C]": T0,
                "T_ou_a_mid [°C]": T_ou_a_mid,
                "T_ou_a_out [°C]": T_ou_a_out,
                "T_tank_w [°C]": T_tank_w,
                "T_sup_w [°C]": self.T_sup_w,
                "T_tank_w_in [°C]": self.T_tank_w_in,
                "T_mix_w_out [°C]": T_mix_w_out_val,
                "T0 [°C]": T0,
                # Volume flow rates [m3/s]
                "dV_ou_a [m3/s]": dV_ou_a,
                "v_ou_a [m/s]": v_ou_a,
                "dV_mix_w_out [m3/s]": max(dV_mix_w_out_val, 0.0),
                "dV_tank_w_out [m3/s]": max(dV_tank_w_out, 0.0),
                "dV_tank_w_in [m3/s]": max(dV_tank_w_in, 0.0),
                "dV_mix_sup_w_in [m3/s]": max(dV_mix_sup_w_in, 0.0),
                "m_dot_ref [kg/s]": m_dot_ref,  # Mass flow rate [kg/s]
                "cmp_rpm [rpm]": cmp_rps * 60,
                "n_star [-]": cmp_rps / self.rps_rated,
                "pr_cmp [-]": state["pr"],
                "eta_v [-]": state["eta"].eta_v,
                "eta_ov [-]": state["eta"].eta_ov,
                "f_loss [-]": state["eta"].f_loss,
                # Energy rates [W]
                "E_ou_fan [W]": E_ou_fan,
                "Q_ref_ou [W]": Q_ref_ou,
                "Q_ou_a [W]": Q_ou_a,
                **outdoor_coil_moisture_keys(w_ou_a_in, HX_perf_ou),
                "E_cmp [W]": E_cmp,
                "Q_cmp_loss [W]": state["Q_cmp_loss"],
                "Q_ref_tank [W]": Q_ref_tank_calc,
                "Q_tank_w_in [W]": Q_tank_w_in,
                "Q_tank_w_out [W]": Q_tank_w_out,
                "Q_mix_sup_w_in [W]": Q_mix_sup_w_in,
                "Q_mix_w_out [W]": Q_mix_w_out,
                "E_tot [W]": E_cmp + E_ou_fan,
                # COP metrics (analogous to X_eff_ref / X_eff_sys)
                "cop_ref [-]": (Q_ref_tank_calc / E_cmp if E_cmp > 0 else np.nan),
                "cop_sys [-]": (Q_ref_tank_calc / (E_cmp + E_ou_fan) if (E_cmp + E_ou_fan) > 0 else np.nan),
            }
        )

        return result

    # -------------------------------------------------------------
    # Outdoor-approach search
    # -------------------------------------------------------------

    #: Outdoor (evaporator) approach search range [K]. It starts at the approach
    #: the superheat needs where that is larger (:mod:`tmhp._superheat`).
    _OUTDOOR_APPROACH_BOUNDS: tuple[float, float] = (1.0, EVAPORATOR_APPROACH_MAX_K)
    #: Coarse outdoor-approach samples. They only locate the band the fan can
    #: serve; its edges are solved from the coil capacity margins at the fan
    #: flow limits, so a band narrower than the spacing is not missed.
    _OUTDOOR_GRID_POINTS = 5
    #: Tolerance of the first solve of the band edges [K]. Candidates start
    #: this far inside them; an edge is solved to ``_BAND_EDGE_XTOL_K`` (and
    #: the candidate stepped ``_BAND_EDGE_STEP_K`` off it) only when the best
    #: candidate sits on it.
    _BAND_COARSE_XTOL_K = 5e-2
    _BAND_EDGE_XTOL_K = 1e-8
    _BAND_EDGE_STEP_K = 2e-8
    #: Resolution of the edge between approaches with and without a cycle [K].
    _CYCLE_EDGE_TOL_K = 1e-3
    #: In-band candidates are no farther apart than the band width over this.
    #: The objective is not unimodal in the band -- the speed floor puts a
    #: kink in it, and so can an efficiency model the caller supplies -- so the
    #: minimiser starts from the best of these, not from the band.
    _BAND_SCAN_INTERVALS = 4
    #: Tolerance of the minimisation around the best candidate [K]. Below it
    #: the objective is flat to the inner solvers' noise.
    _BAND_XATOL_K = 1e-5
    #: Scan valleys polished: those within this fraction of the best, at most this many.
    _VALLEY_SPREAD = 1e-2
    _MAX_VALLEYS = 3
    #: Distance inside a band edge at which an edge minimum is checked [K].
    _EDGE_PROBE_K = 1e-3

    @superheat_rule(_outdoor_point)
    def _optimize_operation(
        self,
        T_tank_w: float,
        Q_ref_tank: float,
        T0: float,
        *,
        flow_state: dict,
        w_ou_a_in: float | None = None,
        m_dot_w: float | None = None,
        frost: FrostCondition | None = None,
    ) -> OptimizeResult:
        """Find the least specific-energy operating point over the outdoor approach.

        The outdoor fan modulates between its flow limits, so only a band of
        outdoor approaches can carry the evaporator duty: below it the coil
        cannot absorb the duty even at the largest airflow, above it the coil
        absorbs more than the duty even at the smallest airflow. At the
        smallest approach the superheat admits, a coil with area to spare
        carries the duty at the smallest airflow
        (:func:`tmhp._superheat.spare_evaporator_area`). The band's
        edges are the roots of the coil capacity margins at those two flows
        (:func:`~tmhp._opt_utils.margin_feasible_interval`); coarse samples
        only locate it (:meth:`_search_outdoor`). Candidates in the band are
        ranked on :func:`~tmhp._opt_utils.specific_energy_objective`, and a
        solved cycle that is not an operating point
        (:func:`~tmhp.dynamic_context.unphysical_cycle_detail`) is never
        preferred to one that is.

        Parameters
        ----------
        T_tank_w : float
            Tank water temperature [°C].
        Q_ref_tank : float
            Target condenser heat rate [W].
        T0 : float
            Dead-state temperature [°C].
        flow_state : dict
            Explicit flow context passed through to ``_calc_state()``.
        w_ou_a_in : float | None
            Humidity ratio of the outdoor air [kg water / kg dry air], passed
            through to ``_calc_state()``: the band edges are the wet coil's
            capacity margins where the coil takes water out of the air.
        m_dot_w : float | None
            Water flow through the condenser [kg/s] (``None``: the rated circulation flow).
        frost : FrostCondition | None
            The outdoor air of a frosting coil (``None``: no frost). Every
            candidate approach is then evaluated with its own frost state, at
            its evaporating temperature ``T0 - x``: its frost-free cycle is
            solved at the duty whose mean over frosting and defrost is
            ``Q_ref_tank`` (the band edges are the margins of that duty), and
            it is ranked on the mean heat and input
            (:meth:`FrostCondition.mean <tmhp.defrost.FrostCondition.mean>`).

        Returns
        -------
        scipy.optimize.OptimizeResult
            ``x`` is the outdoor approach [K] of the best candidate and
            ``fun`` its objective. ``frost_state`` is the frost state of
            that candidate (:data:`~tmhp.defrost.NO_FROST` without
            ``frost``). ``success`` is ``True`` once the search
            ran; whether ``x`` is an operating point is read from the cycle
            state there, as before. ``failure_detail`` is set when no
            approach lets the outdoor coil carry the duty:
            ``"outdoor_coil_short_at_max_airflow"`` (it absorbs too little
            even at the largest airflow at every approach the cycle reaches)
            or ``"outdoor_coil_no_band"`` (the two flow limits leave no
            approach between them); otherwise ``None``.
        """
        search = _OutdoorSearch(self, T_tank_w, Q_ref_tank, T0, flow_state, m_dot_w, w_ou_a_in, frost)
        self._search_outdoor(search)
        value, x = search.best()
        # Read by the duty reduction (`reduce_duty_within_envelope`): below
        # this request every approach is the same machine state.
        self._solve_bound_at_speed_floor = search.all_at_speed_floor()
        return OptimizeResult(
            x=x,
            fun=value,
            success=True,
            nfev=len(search.rows),
            failure_detail=search.coil_failure() if value >= _OBJ_OUTSIDE_ENVELOPE else None,
            # The cycle state the search evaluated at ``x`` (:meth:`_state_at_optimum`).
            solved=search.states[x],
            frost_state=search.frosts.get(x, NO_FROST),
        )

    def _state_at_optimum(
        self,
        opt: object,
        T_tank_w: float,
        Q_ref_tank: float,
        T0: float,
        *,
        flow_state: dict,
        w_ou_a_in: float | None = None,
        m_dot_w: float | None = None,
    ) -> dict | None:
        """Cycle state at the best approach of :meth:`_optimize_operation`.

        The search has already evaluated that approach, so its state is taken
        from the search (with the pressure-ratio event and the cycle failure
        reason of that evaluation restored) instead of being solved a second
        time. A result without it (a substituted search) is evaluated here.
        """
        solved = getattr(opt, "solved", None)
        if solved is None:
            self._solve_bound_at_speed_floor = False
            return self._calc_state(
                dT_ref_ou=safe_float_attr(opt, "x", 5.0),
                T_tank_w=T_tank_w,
                Q_ref_tank=Q_ref_tank,
                T0=T0,
                flow_state=flow_state,
                w_ou_a_in=w_ou_a_in,
                m_dot_w=m_dot_w,
            )
        state, self._last_pr_event, self._last_cycle_failure_reason = solved
        return state if isinstance(state, dict) else None

    def _cycle_cell(self, search: "_OutdoorSearch", a: float, b: float) -> tuple[float, float] | None:
        """Shrink ``[a, b]`` to its part where a cycle exists (one end must have one)."""
        good_a, good_b = search.has_cycle(a), search.has_cycle(b)
        if good_a and good_b:
            return a, b
        if not (good_a or good_b):
            return None
        good, bad = (a, b) if good_a else (b, a)
        while abs(bad - good) > self._CYCLE_EDGE_TOL_K:
            mid = 0.5 * (good + bad)
            if search.has_cycle(mid):
                good = mid
            else:
                bad = mid
        return (a, good) if good_a else (good, b)

    def _coarse_bands(self, search: "_OutdoorSearch") -> list[tuple[float, float, float, float]]:
        """Outdoor-approach bands the fan can serve, edges solved coarsely.

        The sampled approaches are split into runs that have a refrigerant
        cycle (the pressure-ratio ceiling or a condensing temperature below
        the tank removes it at the ends of the range); each run is extended
        to where its cycle ends. A larger approach lowers the evaporating
        temperature, so the coil absorbs more heat at any airflow while the
        cycle hands it less (more of the condenser duty comes from compressor
        work): the signed margin at the maximum fan flow rises from negative
        (the coil is short) and the margin at the minimum flow rises through
        zero (the fan cannot turn down far enough). The band is the interval
        between the two roots. Returns ``(low, high, run_low, run_high)``
        per band, with ``low``/``high`` within ``_BAND_COARSE_XTOL_K`` of the
        roots unless they are the run ends.
        """
        samples = sorted(search.rows)
        runs: list[tuple[float, float]] = []
        i = 0
        while i < len(samples):
            if not search.has_cycle(samples[i]):
                i += 1
                continue
            j = i
            while j + 1 < len(samples) and search.has_cycle(samples[j + 1]):
                j += 1
            first, last = samples[i], samples[j]
            if i > 0:
                cell = self._cycle_cell(search, samples[i - 1], first)
                first = cell[0] if cell is not None else first
            if j + 1 < len(samples):
                cell = self._cycle_cell(search, last, samples[j + 1])
                last = cell[1] if cell is not None else last
            runs.append((first, last))
            i = j + 1
        bands = []
        for first, last in runs:
            band = self._band_edges(search, first, last, self._BAND_COARSE_XTOL_K)
            if band is not None:
                bands.append((band[0], band[1], first, last))
        return bands

    def _band_edges(
        self, search: "_OutdoorSearch", first: float, last: float, xtol: float
    ) -> tuple[float, float] | None:
        """:func:`margin_feasible_interval` on ``[first, last]``, brackets narrowed by the cache."""
        known = [x for x in search.rows if first < x < last and search.has_cycle(x)]
        with contextlib.suppress(_NoCycle, ValueError, RuntimeError, StopIteration):
            return margin_feasible_interval(
                search.margin_max_flow,
                search.margin_min_flow,
                first,
                last,
                xtol=xtol,
                samples=known,
            )
        return None

    def _minimize_in_band(self, search: "_OutdoorSearch", band: tuple[float, float, float, float]) -> None:
        """Scan a band, then polish its best valleys.

        Candidates are spread over the band no farther apart than
        ``1 / _BAND_SCAN_INTERVALS`` of its width (cached samples count). The
        scan's local minima within ``_VALLEY_SPREAD`` of the best are polished
        (:meth:`_polish_valley`), at most ``_MAX_VALLEYS`` of them: the
        objective has more than one valley, and the sampled values of two
        valleys can rank them the wrong way round.
        """
        lo_c, hi_c, first, last = band
        coarse = 1.01 * self._BAND_COARSE_XTOL_K
        # A coarse root is within `coarse` of the true edge; a run end is exact.
        lo = lo_c if lo_c <= first else lo_c + coarse
        hi = hi_c if hi_c >= last else hi_c - coarse
        if hi - lo <= 2.0 * coarse:
            precise = self._band_edges(search, first, last, self._BAND_EDGE_XTOL_K)
            if precise is not None:
                self._sample_precise_band(search, precise)
            return
        search(lo)
        search(hi)
        # A frosting coil's correction has kinks in the evaporating
        # temperature (the triple point of water, the frost point of the air): a minimum can sit
        # on one, between scan points.
        for x in search.frost_kinks():
            if lo < x < hi:
                search(x)
        width = (hi - lo) / self._BAND_SCAN_INTERVALS
        points = sorted(x for x in search.rows if lo <= x <= hi)
        for a, b in zip(points, points[1:], strict=False):
            n = math.ceil((b - a) / width - 1e-9)
            for k in range(1, n):
                search(a + k * (b - a) / n)
        points = sorted(x for x in search.rows if lo <= x <= hi)
        values = [search(x) for x in points]
        valleys = [
            k
            for k in range(len(points))
            if (k == 0 or values[k] <= values[k - 1]) and (k + 1 == len(points) or values[k] <= values[k + 1])
        ]
        best = min(values[k] for k in valleys)
        if best >= _OBJ_OUTSIDE_ENVELOPE:
            return
        valleys = sorted(
            (k for k in valleys if values[k] <= best + self._VALLEY_SPREAD * abs(best)), key=values.__getitem__
        )
        for k in valleys[: self._MAX_VALLEYS]:
            self._polish_valley(search, points, k, first, last)

    def _polish_valley(self, search: "_OutdoorSearch", points: list[float], k: int, first: float, last: float) -> None:
        """Refine the valley of the band scan at ``points[k]``.

        A valley on a band edge first gets the edge solved precisely, plus a
        probe ``_EDGE_PROBE_K`` inside it. Within the valley's window (its
        scan neighbours, or the solved edge) the best candidate is then
        either on the window's end -- the edge is the minimum -- or bracketed
        by its neighbours, and a Brent minimisation starts from that triple.
        """
        x = points[k]
        lo_w = points[k - 1] if k > 0 else x
        hi_w = points[k + 1] if k + 1 < len(points) else x
        if k == 0:
            if x > first:
                solved = self._band_edges(search, first, x, self._BAND_EDGE_XTOL_K)
                if solved is not None and solved[0] + self._BAND_EDGE_STEP_K < x:
                    lo_w = solved[0] + self._BAND_EDGE_STEP_K
                    search(lo_w)
            search(min(lo_w + self._EDGE_PROBE_K, hi_w))
        if k + 1 == len(points):
            if x < last:
                solved = self._band_edges(search, x, last, self._BAND_EDGE_XTOL_K)
                if solved is not None and solved[1] - self._BAND_EDGE_STEP_K > x:
                    hi_w = solved[1] - self._BAND_EDGE_STEP_K
                    search(hi_w)
            search(max(hi_w - self._EDGE_PROBE_K, lo_w))
        window = sorted(p for p in search.rows if lo_w <= p <= hi_w)
        j = min(range(len(window)), key=lambda i: (search(window[i]), window[i]))
        if j == 0 or j + 1 == len(window):
            return
        a, b, c = window[j - 1], window[j], window[j + 1]
        try:
            minimize_scalar(
                search,
                bracket=(a, b, c),
                method="brent",
                options={"xtol": self._BAND_XATOL_K / max(abs(b), 1.0), "maxiter": 30},
            )
        except ValueError:
            # Ties with a neighbour: no strict bracketing triple.
            minimize_scalar(
                search,
                bounds=(a, c),
                method="bounded",
                options={"xatol": min(self._BAND_XATOL_K, (c - a) / 20.0), "maxiter": 30},
            )

    def _sample_precise_band(self, search: "_OutdoorSearch", band: tuple[float, float]) -> None:
        """Search a band whose edges are solved precisely: its inward-stepped edges, then the interior."""
        lo, hi = band
        step = self._BAND_EDGE_STEP_K
        if hi - lo <= 2.0 * step:
            # A single point: equal fan limits, or a band at solver resolution.
            for x in (0.5 * (lo + hi), lo, hi):
                if search.feasible(x):
                    return
            return
        lo, hi = lo + step, hi - step
        search(lo)
        search(hi)
        minimize_scalar(
            search,
            bounds=(lo, hi),
            method="bounded",
            options={"xatol": min(self._BAND_XATOL_K, (hi - lo) / 20.0), "maxiter": 30},
        )

    def _search_outdoor(self, search: "_OutdoorSearch") -> None:
        """Locate the outdoor-approach bands the fan can serve and minimise over them.

        Coarse samples locate the band; its edges come from the coil capacity
        margins (:meth:`_coarse_bands`), so a band that no sample falls into
        is still found. Each band is then scanned and minimised
        (:meth:`_minimize_in_band`).
        """
        bounds = self._OUTDOOR_APPROACH_BOUNDS
        for x in approach_samples(bounds, evaporator_approach_min(self, bounds[0]), self._OUTDOOR_GRID_POINTS):
            search(x)
        for band in self._coarse_bands(search):
            self._minimize_in_band(search, band)

    # =============================================================
    # Steady-state analysis
    # =============================================================

    # -------------------------------------------------------------
    # Outdoor air humidity (the wet outdoor coil)
    # -------------------------------------------------------------

    def _outdoor_humidity_ratio(self, T0: float, RH_out: float | None) -> float:
        """Humidity ratio of the outdoor air at ``T0`` [°C] [kg water / kg dry air].

        At the relative humidity ``RH_out`` (0-1) and one standard atmosphere
        (:func:`tmhp.defrost.humidity_ratio`); ``None`` is the humidity the
        frost correction uses (:func:`tmhp.defrost.outdoor_humidity`: the
        frost model's ``RH_out``, 0.84 without one).
        """
        return humidity_ratio(T0, outdoor_humidity(RH_out, self.defrost))

    # -------------------------------------------------------------
    # Frost on the outdoor coil and its defrost
    # -------------------------------------------------------------

    def _frost_condition(
        self, T0: float, RH_out: float | None, w_ou_a_in: float | None = None
    ) -> FrostCondition | None:
        """The outdoor air of a search whose coil may frost (``None`` with the frost model off).

        ``w_ou_a_in`` is the humidity ratio of the outdoor air [kg/kg] the
        wet coil already has (:meth:`_outdoor_humidity_ratio`), shared with
        the frost correction.
        """
        if self.defrost is None:
            return None
        return FrostCondition(self.defrost, T0, outdoor_humidity(RH_out, self.defrost), self.hp_capacity, w_ou_a_in)

    @staticmethod
    def _searched_frost(condition: FrostCondition | None) -> FrostCondition | None:
        """The condition the outdoor search evaluates candidates with: ``None`` where the coil cannot frost."""
        return condition if condition is not None and condition.frosts else None

    def _write_frost_free(self, result: dict, frost: FrostState = NO_FROST) -> None:
        """Frost keys of a row the correction left alone (in place)."""
        frost_free_keys(result, frost)
        result[self._FROST_FREE_HEAT_KEY] = float(result.get("Q_ref_tank [W]", 0.0))
        result[self._FROST_FREE_POWER_KEY] = float(result.get("E_tot [W]", 0.0))

    def _average_over_frost(self, result: dict, frost: FrostState, T0: float) -> float:
        """Turn a running frost-free row into the mean over frosting and defrost (in place).

        Returns the mean heat delivered to the tank [W]: the frost-free heat
        times the capacity multiplier, less what a reverse-cycle defrost takes
        back from the water.
        """
        model = self.defrost
        assert model is not None
        q_defrost = model.defrost_load(frost, T0, self.hp_capacity)
        heat_frost_free = float(result["Q_ref_tank [W]"])
        power_frost_free = float(result["E_tot [W]"])
        delivered = max(frost.capacity_multiplier * heat_frost_free - q_defrost, 0.0)
        apply_defrost(
            result,
            frost,
            heat_factor=delivered / heat_frost_free,
            Q_defrost=q_defrost,
            rate_keys=self._FROST_RATE_KEYS,
            outdoor_power_keys=("E_ou_fan [W]",),
            delivered_heat_key="Q_ref_tank [W]",
            outdoor_rate_keys=self._FROST_OUTDOOR_RATE_KEYS,
        )
        result[self._FROST_FREE_HEAT_KEY] = heat_frost_free
        result[self._FROST_FREE_POWER_KEY] = power_frost_free
        result["cop_ref [-]"] = delivered / result["E_cmp [W]"] if result["E_cmp [W]"] > 0 else np.nan
        result["cop_sys [-]"] = delivered / result["E_tot [W]"] if result["E_tot [W]"] > 0 else np.nan
        if "PLR_delivered [-]" in result and self.hp_capacity > 0:
            result["PLR_delivered [-]"] = delivered / self.hp_capacity
        return delivered

    def _report_frost(
        self, result: dict, condition: FrostCondition | None, frost: FrostState, request: float, T0: float
    ) -> None:
        """Frost keys of a solved row; the mean over frosting and defrost if it runs frosted (in place).

        ``frost`` is the frost state the outdoor search found for the chosen
        candidate, at its evaporating temperature. A running row whose coil
        frosts is averaged (:meth:`_average_over_frost`). Every other row gets
        the keys of a row the correction left alone: the coil temperature of
        the candidate where one ran, none where nothing ran.
        """
        running = bool(result.get("hp_is_on", False)) and result.get("failure_reason", "none") == "none"
        if condition is None:
            self._write_frost_free(result, NO_FROST)
            return
        if not running:
            self._write_frost_free(result, condition.no_frost())
            return
        if not frost.active:
            T_evap = float(result.get("T_ref_evap_sat [°C]", math.nan))
            state = frost if math.isfinite(frost.T_coil_C) else condition.state(T_evap)
            self._write_frost_free(result, state)
            return
        self._average_over_frost(result, frost, T0)
        # The row was solved at the frost-free duty whose mean is the request:
        # the request it reports is the caller's.
        if "PLR_request [-]" in result and self.hp_capacity > 0:
            result["PLR_request [-]"] = request / self.hp_capacity

    def _restate_below_min_capacity(self, result: dict, arguments: Mapping[str, Any]) -> None:
        """The off row of a request without an operating point: the outdoor air it was asked under (in place).

        Built from a zero duty (:func:`tmhp.min_capacity.steady_min_capacity`),
        it would carry the frost keys of a row nothing was asked of. A request
        was asked, as on a row a limit refuses: the frost keys of a coil the
        correction left alone, with the request's outdoor humidity.
        """
        T0 = float(arguments["T0"])
        RH_out = arguments.get("RH_out")
        condition = self._frost_condition(T0, RH_out, self._outdoor_humidity_ratio(T0, RH_out))
        if condition is not None:
            self._write_frost_free(result, condition.no_frost())

    def _report_part_load(self, result: dict, Q_ref_tank: float) -> None:
        """Write the part-load keys of an ``analyze_steady`` row (in place).

        ``Q_request [W]`` is the request on every row, and ``Q_min [W]`` the
        least floor delivery on the off row of a request without an operating
        point (:func:`tmhp.min_capacity.steady_min_capacity` built that row),
        NaN on every other row. With a frosting coil that delivery is the mean
        over frosting and defrost of the floor candidate the search ended on,
        the request's basis. Then the keys every row carries
        (:meth:`_complete_steady_result`).
        """
        if is_below_min_capacity(result):
            result["Q_request [W]"] = float(Q_ref_tank)
            result["PLR_request [-]"] = float(Q_ref_tank) / self.hp_capacity
        else:
            result[MIN_CAPACITY_KEY] = math.nan
        self._complete_steady_result(result, Q_ref_tank)

    def _refused_value(
        self, failure_reason: str, refused_state: dict | None, pr_event: tuple[str, float, float] | None
    ) -> float | None:
        """The quantity that broke the limit at a refused operating point, for the warning text (``None``: unknown)."""
        if failure_reason == "pr_above_max" and pr_event is not None and pr_event[0] == "pr_above_max":
            return float(pr_event[1])
        if refused_state is None:
            return None
        if failure_reason == DISCHARGE_TEMP_ABOVE_MAX:
            return float(refused_state.get("T_ref_cmp_out [°C]", math.nan))
        if failure_reason == CONDENSING_TEMP_ABOVE_MAX:
            return float(getattr(self, "_condensing_refused_C", math.nan))
        return None

    @serialized
    @steady_notice()
    @steady_min_capacity(duty_arg="Q_ref_tank")
    @steady_envelope(duty_arg="Q_ref_tank", bindings=_CAPACITY_BINDINGS)
    def analyze_steady(
        self,
        T_tank_w: float,
        T0: float,
        Q_ref_tank: float,
        *,
        m_dot_w: float | None = None,
        return_dict: bool = True,
        RH_out: float | None = None,
    ) -> dict | pd.DataFrame:
        """Run a steady-state performance snapshot.

        Evaluates the refrigerant cycle at a given operating point
        (T_tank_w, T0, Q_ref_tank) **without** solving the tank energy
        balance or tracking dynamic flows.

        Parameters
        ----------
        T_tank_w : float
            Tank water temperature [°C] — treated as a given input. With
            circulating water (the default) it is the temperature of the water
            *entering* the condenser: the tank water the pump draws. The water
            leaves at ``T_tank_w + Q_ref_tank / (m_dot_w c_w)``.
        T0 : float
            Dead-state / outdoor-air temperature [°C].
        Q_ref_tank : float
            Target condenser heat rate [W].
        m_dot_w : float | None
            Water flow through the condenser [kg/s]. ``None`` (default) is the
            rated circulation flow ``m_dot_w_rated``; a positive value is that
            flow, the condenser a constant-surface-temperature ε-NTU exchanger
            with the shared water specific heat ``c_w`` (``tmhp.constants``).
            ``0`` is the no-flow form: ``UA_tank_hx`` works against the tank
            temperature (an immersed coil). A model built with
            ``m_dot_w_rated=0`` uses that form for ``None`` too.
        return_dict : bool
            If True return dict; else single-row DataFrame.
        RH_out : float | None
            Outdoor relative humidity as a fraction (0-1), used by the frost
            correction. None: the frost model's default (0.84).

        Returns
        -------
        dict | pd.DataFrame
            Cycle state plus diagnostic flags.

            Three keys are useful for branching:

            - ``"converged"`` (bool) — True only when the HX optimisation and
              the SciPy optimiser both succeeded.
            - ``"failure_reason"`` (str) — one of ``"none"``,
              ``"cycle_invalid"``, ``"t_cond_below_t_in"``,
              ``"pr_above_max"``, ``"discharge_temp_above_max"`` (the
              discharge exceeds ``T_dis_max`` down to the smallest duty tried;
              a request refused at low speed is off with this reason, no
              larger duty is run in its place),
              ``"condensing_temp_above_max"`` (even a reduced duty condenses
              above ``T_cond_max``: the tank is too hot),
              ``"compressor_min_speed"`` (the compressor at ``rps_min``
              delivers more than the request at every point tried: the unit
              off, below),
              ``"hx_not_converged"``, or ``"optimizer_failed"``.
            - ``"failure_detail"`` (str, failures only) — on
              ``"cycle_invalid"``, which check of
              :func:`tmhp.dynamic_context.unphysical_cycle_detail` rejected a
              solved cycle; on ``"hx_not_converged"``, which fan limit the
              outdoor coil fails at every approach the cycle reaches
              (``"outdoor_coil_short_at_max_airflow"`` or
              ``"outdoor_coil_no_band"``).
            - ``"capacity_clamped"`` (str | None) — ``"min"`` when the
              compressor at ``rps_min`` delivered more than the request at
              every point tried and the unit is off for it,
              ``"max"`` for the corresponding ceiling case, ``None`` when the
              request was met exactly. A ``"max"`` point is **converged**: the
              request lay above the machine's deliverable band, and the unit
              runs at its limit. A ``"min"`` row is the unit off: the request
              lay below the band (below); at a
              ``"max"`` point compare ``"Q_ref_tank [W]"`` against
              ``"Q_request [W]"`` for the shortfall. A ``"max"`` point carries
              ``"capacity_binding"``, the limit active at the point returned:
              ``"compressor"`` (``rps_max``; also for a reduced point that
              already runs at it), or the operating limit the request ran into
              when a smaller duty runs --
              ``"discharge_temperature"`` (``T_dis_max``),
              ``"condensing_temperature"`` (``T_cond_max``),
              ``"pressure_ratio"`` (``PR_cycle_max``) or ``"outdoor_coil"``
              (the coil is short at the fan's largest airflow). The
              largest duty that runs is then returned, with ``"Q_max [W]"``
              and ``"Q_request [W]"``; see
              :func:`tmhp.compressor_envelope.reduce_duty_within_envelope`.
            - ``"capacity_clamped"``, ``"capacity_binding"``, ``"Q_max [W]"``
              and ``"Q_request [W]"`` are on every row (``None`` or NaN where
              they do not apply; ``"Q_request [W]"`` is the ``Q_ref_tank``
              asked for), and an off or failed row carries every key of a
              running one (NaN where it has no value): the keys do not depend
              on the point. ``"T_ref_cond_sat_v [°C]"`` is the dew point of
              the condensing pressure, above ``"T_ref_cond_sat_l [°C]"`` by
              the glide for a zeotropic blend.
            - ``"Q_min [W]"`` — on every row. A request no operating point
              delivers because the compressor at ``rps_min`` delivers more at
              every point tried is answered with the unit off: the off row
              (no heat, no power, NaN COP) with ``"failure_reason" ==
              "compressor_min_speed"``, ``"capacity_clamped" == "min"``,
              ``"Q_request [W]"`` the request and the least of those
              deliveries in ``"Q_min [W]"``, a diagnostic
              (:mod:`tmhp.min_capacity`). NaN on every other row.
            - ``"efficiency_extrapolated"`` (bool) — a default efficiency model
              is evaluated outside its data at this point.
            - ``"discharge_control"`` (bool), ``"dT_ref_superheat [K]"``,
              ``"quality_ref_cmp_in [-]"`` — whether the discharge-temperature
              control held ``T_dis_max`` (only with ``x_suction_min`` below 1)
              and the suction state the cycle used: ``dT_superheat`` and a
              quality of 1, unless the control cooled the suction; see
              :mod:`tmhp.compressor_envelope`.
            - ``"defrost_fraction [-]"``, ``"frost_capacity_factor [-]"``,
              ``"frost_power_factor [-]"``, ``"E_defrost [W]"``,
              ``"Q_defrost [W]"``, ``"RH_out [-]"``, ``"T_frost_coil [°C]"``,
              ``"Q_ref_tank_frost_free [W]"`` and ``"E_tot_frost_free [W]"``
              — on every row. At and below the frost model's outdoor limit
              (5 degC) a running row is the mean over frosting and defrost
              (:mod:`tmhp.defrost`), at the coil temperature
              ``T_frost_coil [°C]`` (the row's own ``T_ref_evap_sat [°C]`` by
              default; NaN on a row that does not run):
              ``defrost_fraction [-]`` is the share of the runtime spent
              defrosting, the two factors the multipliers of the frosted
              coil, ``E_defrost [W]`` and ``Q_defrost [W]`` the mean power
              and the tank heat the defrost takes, and the last two the
              frost-free cycle the row was solved at (heat, flow rates and
              ``E_ou_fan [W]`` are its values scaled; temperatures, pressures
              and speed are its values). ``Q_ref_ou [W]`` closes the energy
              balance with the mean heat and power. ``Q_ref_tank [W]`` is the mean heat
              delivered: the request, or less with
              ``capacity_clamped == "max"`` when the unit cannot make up for
              the frost. Without frost, and with ``defrost=False``, the
              fraction is 0, the factors 1 and the last two repeat
              ``Q_ref_tank [W]`` and ``E_tot [W]``.

            Every failure -- an infeasible cycle, a solved cycle that is not
            an operating point, an outdoor coil that cannot carry the duty,
            a search that did not settle -- returns the same off-mode state:
            ``hp_is_on = False``, ``converged = False``, ``E_cmp = 0``,
            ``Q_ref_tank = 0``, NaN COP, with ``failure_reason`` (and
            ``failure_detail`` where there is one). A request that fails on a
            limit a smaller duty cures is not a failure when such a duty
            runs (``capacity_clamped = "max"`` above); ``"cycle_invalid"``
            with no cycle at all (a condensing temperature at or above the
            critical point) is not reduced. When the off-mode state itself
            fails numerically (``ValueError``, ``RuntimeError`` or ``ArithmeticError``), the row is the
            zero-power placeholder with the reason; any other exception
            while building it (a code error) propagates (#283).

        Warns
        -----
        OperatingLimitWarning
            Once, when the compressor was asked to run and the result is the
            off state (``failure_reason`` other than ``"none"``) or a running
            point that delivers less than the request (``capacity_clamped ==
            "max"``): the request, what is delivered, the limit in words and
            what removes it. Issued once per model and limit unless the
            ``"always"`` filter is set (:mod:`tmhp.operating_limits`).
        """
        validate_steady(locals())
        # Humidity ratio of the outdoor air: the wet coil's, and reported on every row.
        w_ou_a_in = self._outdoor_humidity_ratio(T0, RH_out)
        # The frost correction: each candidate of the search frosts at its own
        # evaporating temperature (`_optimize_operation`).
        condition = self._frost_condition(T0, RH_out, w_ou_a_in) if Q_ref_tank > 0 else None
        frost = NO_FROST

        # Empty flow state as steady state ignores dynamic withdrawal/refill
        flow_state = {
            "dV_mix_w_out [m3/s]": 0.0,
            "dV_tank_w_out [m3/s]": 0.0,
            "dV_tank_w_in [m3/s]": 0.0,
            "dV_mix_sup_w_in [m3/s]": 0.0,
            "alp": 0.0,
        }

        if Q_ref_tank <= 0:
            result = self._calc_state(
                dT_ref_ou=5.0,
                T_tank_w=T_tank_w,
                Q_ref_tank=0.0,
                T0=T0,
                flow_state=flow_state,
                w_ou_a_in=w_ou_a_in,
                m_dot_w=m_dot_w,
            )
        else:
            opt_result = self._optimize_operation(
                T_tank_w=T_tank_w,
                Q_ref_tank=Q_ref_tank,
                T0=T0,
                flow_state=flow_state,
                w_ou_a_in=w_ou_a_in,
                m_dot_w=m_dot_w,
                frost=self._searched_frost(condition),
            )
            frost = getattr(opt_result, "frost_state", NO_FROST)
            result = None
            with contextlib.suppress(Exception):
                result = self._state_at_optimum(
                    opt_result, T_tank_w, Q_ref_tank, T0, flow_state=flow_state, w_ou_a_in=w_ou_a_in, m_dot_w=m_dot_w
                )

            # A solved cycle that is not an operating point (undefined
            # discharge state, speed-floor duty above the nameplate) is
            # rejected like an infeasible one; see unphysical_cycle_detail.
            invalid_detail: str | None = None
            envelope_reason: str | None = None
            refused_state: dict | None = None  # the solved state a check refuses, for the caller's warning
            if isinstance(result, dict) and result.get("hp_is_on") and result.get("converged", False):
                invalid_detail = unphysical_cycle_detail(result, self.hp_capacity)
                if invalid_detail is None:
                    envelope_reason = envelope_violation(result, self)
                if invalid_detail is not None or envelope_reason is not None:
                    refused_state, result = result, None

            # Pressure-ratio envelope event of the final operating point.
            # Floor -> the ratio is held on it and the cycle is solved (the
            # row says so: ``pr_floor_active``); ceiling -> rejected, the off
            # state with ``pr_above_max`` below. Nothing is printed.
            pr_event = self._last_pr_event
            cycle_failure_reason = self._last_cycle_failure_reason

            # Diagnose what (if anything) went wrong. failure_reason is a
            # *report*; the fallback trigger condition is preserved as
            # `result is None or not isinstance(result, dict)` to match
            # the historical behaviour of this branch.
            opt_success = bool(getattr(opt_result, "success", False))
            if result is None or not isinstance(result, dict):
                if invalid_detail is not None:
                    failure_reason = "cycle_invalid"
                elif envelope_reason is not None:
                    failure_reason = envelope_reason
                elif cycle_failure_reason is not None:
                    failure_reason = cycle_failure_reason
                elif pr_event is not None and pr_event[0] == "pr_above_max":
                    failure_reason = "pr_above_max"
                else:
                    failure_reason = "cycle_invalid"
            elif not result.get("converged", False):
                # `_hx_diag` marks the outdoor-coil branch; otherwise the speed
                # root find inside the cycle failed numerically.
                failure_reason = "hx_not_converged" if "_hx_diag" in result else "optimizer_failed"
            elif not opt_success:
                failure_reason = "optimizer_failed"
            else:
                failure_reason = "none"

            if failure_reason != "none":
                # No operating point: every failure reports the same off-mode
                # row (no heat, no power, NaN COP) with the reason, never a
                # half-filled active one.
                if failure_reason == "hx_not_converged":
                    # Which fan limit the outdoor coil fails at every approach.
                    invalid_detail = getattr(opt_result, "failure_detail", None)
                # Not a warning here: this solve may be a trial of a larger
                # search. The call that owns the result words it
                # (tmhp.operating_limits.steady_notice).
                note_refusal(
                    failure_reason,
                    Q_ref_tank,
                    self._refused_value(failure_reason, refused_state, pr_event),
                    invalid_detail,
                )
                try:
                    result = self._calc_state(
                        dT_ref_ou=5.0,
                        T_tank_w=T_tank_w,
                        Q_ref_tank=0.0,
                        T0=T0,
                        flow_state=flow_state,
                        w_ou_a_in=w_ou_a_in,
                        m_dot_w=m_dot_w,
                    )
                except (ValueError, RuntimeError, ArithmeticError):
                    # The off-mode state failed numerically (CoolProp raises
                    # ValueError); a code error propagates (#283).
                    # `dict[str, object]` so the later string-valued
                    # `failure_reason` assignment doesn't violate inferred
                    # `dict[str, bool | float]`.
                    result = {
                        "hp_is_on": False,
                        "converged": False,
                        "failure_reason": failure_reason,
                        "Q_ref_tank [W]": 0.0,
                        "Q_ref_ou [W]": 0.0,
                        "E_cmp [W]": 0.0,
                        "Q_cmp_loss [W]": 0.0,
                        "E_ou_fan [W]": 0.0,
                        "E_tot [W]": 0.0,
                        "T_tank_w [°C]": T_tank_w,
                        "T0 [°C]": T0,
                    }
                if isinstance(result, dict):
                    result["converged"] = False
                    result["failure_reason"] = failure_reason
                    if invalid_detail is not None:
                        result["failure_detail"] = invalid_detail
            else:
                assert isinstance(result, dict)
                result["failure_reason"] = failure_reason

        if result is None or not isinstance(result, dict):
            raise RuntimeError("Simulation failed to produce a valid result dictionary.")
        # The mean over frosting and defrost of the chosen candidate's frost.
        self._report_frost(result, condition, frost, Q_ref_tank, T0)

        # Steady state doesn't have tank loss because we don't solve tank mass/energy balance
        result["Q_tank_loss [W]"] = 0.0
        result.setdefault("failure_reason", "none")  # zero load: a valid off result, not a failure
        result["tank_level [-]"] = 1.0  # steady-state: always_full

        if return_dict:
            return result
        return pd.DataFrame([result])

    # =============================================================
    # Private helpers for analyze_dynamic
    # =============================================================

    @staticmethod
    def _calc_tank_flow_context(
        dV_mix_w_out: float,
        T_tank_w_K: float,
        T_sup_w_K: float,
        T_mix_w_out_K: float,
        dV_tank_w_in_override: float | None = None,
    ) -> dict:
        """Compute mixing-valve / tank-flow context (no side-effects).

        Parameters
        ----------
        dV_mix_w_out : float
            Service-water draw-off volumetric flow rate [m³/s].
        T_tank_w_K : float
            Current tank water temperature [K].
        T_sup_w_K : float
            Mains supply temperature [K].
        T_mix_w_out_K : float
            Mixing-valve target outlet temperature [K].
        dV_tank_w_in_override : float | None
            If not None, overrides the symmetry assumption
            ``dV_tank_w_in = dV_tank_w_out`` (e.g. refill control).

        Returns
        -------
        dict
            Keys: ``dV_mix_w_out``, ``dV_tank_w_out``, ``dV_tank_w_in``,
            ``dV_mix_sup_w_in``.
        """
        mix_state = calc_mixing_valve_temp(T_tank_w_K, T_sup_w_K, T_mix_w_out_K)
        flows = calc_mixing_valve_flows(dV_mix_w_out, mix_state["alp"])
        dV_tank_w_out: float = flows["dV_hot_in"]
        dV_tank_w_in: float = dV_tank_w_out if dV_tank_w_in_override is None else dV_tank_w_in_override
        return {
            "dV_mix_w_out [m3/s]": dV_mix_w_out,
            "dV_tank_w_out [m3/s]": dV_tank_w_out,
            "dV_tank_w_in [m3/s]": dV_tank_w_in,
            "dV_mix_sup_w_in [m3/s]": flows["dV_cold_in"],
            "alp": mix_state["alp"],
        }

    def _thermostat_call(self, ctx: StepContext, hp_is_on_prev: bool) -> bool:
        """Thermostat call for heat at the start of the step.

        Hysteresis on the tank temperature with the operating schedule
        applied. The compressor itself runs only while the call stands and a
        cycle exists; :func:`tmhp.dynamic_context.resolve_step_operation`
        follows the call through the step.
        """
        return determine_heat_source_on_off(
            T_tank_w_C=cu.K2C(ctx.T_tank_w_K),
            T_lower=self.T_tank_w_lower_bound,
            T_upper=self.T_tank_w_upper_bound,
            is_on_prev=hp_is_on_prev,
            hour_of_day=ctx.hour_of_day,
            on_schedule=self.hp_on_schedule,
        )

    def _step_flow_state(self, ctx: StepContext, T_tank_w: float) -> dict:
        """Mixing-valve flows of the step evaluated at tank temperature ``T_tank_w`` [°C]."""
        # The step-start temperature keeps its exact Kelvin value.
        T_tank_w_K = ctx.T_tank_w_K if T_tank_w == cu.K2C(ctx.T_tank_w_K) else cu.C2K(T_tank_w)
        return self._calc_tank_flow_context(
            dV_mix_w_out=ctx.dV_mix_w_out,
            T_tank_w_K=T_tank_w_K,
            T_sup_w_K=self.T_sup_w_K,
            T_mix_w_out_K=self.T_mix_w_out_K,
        )

    def _off_cycle_result(self, ctx: StepContext, T_tank_w: float) -> dict:
        """Off-mode row (compressor stopped, nothing asked of it) at ``T_tank_w`` [°C]."""
        off_result = self._calc_state(
            5.0,
            T_tank_w,
            0.0,
            ctx.T0,
            flow_state=self._step_flow_state(ctx, T_tank_w),
            w_ou_a_in=self._outdoor_humidity_ratio(ctx.T0, self._RH_out_step),
        )
        hp_result = off_result if off_result is not None else {}
        hp_result["failure_reason"] = "none"
        self._write_frost_free(hp_result, self._step_no_frost(ctx))
        return hp_result

    def _step_frost_condition(self, ctx: StepContext) -> FrostCondition | None:
        """The outdoor air of the step, for the frost correction of its cycles (``None`` with it off)."""
        return self._frost_condition(ctx.T0, self._RH_out_step, self._outdoor_humidity_ratio(ctx.T0, self._RH_out_step))

    def _step_no_frost(self, ctx: StepContext) -> FrostState:
        """Frost state of a step whose compressor does not run (the step's humidity, no coil temperature)."""
        condition = self._step_frost_condition(ctx)
        return NO_FROST if condition is None else condition.no_frost()

    def _solve_cycle_at(self, ctx: StepContext, T_tank_w: float, Q_delivered: float | None = None) -> dict:
        """Cycle delivering ``hp_capacity`` to a tank at ``T_tank_w`` [°C].

        A running result (``failure_reason='none'``), or an off-mode row (no
        heat, no power, NaN COP) carrying the reason the call could not run.
        When an operating limit refuses the nameplate duty and a smaller duty
        runs, the step runs at the largest such duty, as ``analyze_steady``
        does (:func:`reduce_duty_within_envelope`). ``Q_delivered`` [W] is
        another duty to deliver than the nameplate (the stretch a
        reduced-duty step runs on the condensing limit); the request the row
        reports stays the nameplate.

        With a frosting outdoor coil the duty is the mean over frosting and
        defrost, again as ``analyze_steady`` solves it
        (:meth:`_solve_cycle_at_duty`): every candidate of the search frosts
        at its own evaporating temperature, and the row is the mean of the
        chosen one. The thermostat runs the compressor at its nameplate duty,
        never on its speed floor, so nothing cycles here. A request held at a
        capacity ceiling runs at the ceiling's operating point, with the frost
        of that point.
        """
        duty = self.hp_capacity if Q_delivered is None else float(Q_delivered)
        result = self._solve_cycle_at_duty(ctx, T_tank_w, duty)
        result = reduce_duty_within_envelope(
            self,
            result,
            lambda q: self._solve_cycle_at_duty(ctx, T_tank_w, q),
            duty,
            bindings=_CAPACITY_BINDINGS,
        )
        condition = self._step_frost_condition(ctx)
        if Q_delivered is not None and condition is not None and condition.frosts:
            self._restore_request(result, self.hp_capacity)
        return result

    def _refusal_at(self, ctx: StepContext, T_tank_w: float) -> str | None:
        """Why no duty runs for a tank at ``T_tank_w`` [°C], ``None`` where one does.

        What :meth:`_solve_cycle_at` would say, without closing on the largest
        duty that runs. The outdoor state decides it, and the answers are kept
        for that state: a tank held at the stop asks about the same two
        temperatures in every step.
        """
        key = (float(ctx.T0), self._RH_out_step, self.T_dis_max, self.PR_cycle_max)
        if self._refusals[0] != key:
            self._refusals = (key, {})
        refusals = self._refusals[1]
        if T_tank_w not in refusals:
            duty = self.hp_capacity
            result = reduce_duty_within_envelope(
                self,
                self._solve_cycle_at_duty(ctx, T_tank_w, duty),
                lambda q: self._solve_cycle_at_duty(ctx, T_tank_w, q),
                duty,
                bindings=_CAPACITY_BINDINGS,
                any_duty=True,
            )
            refusals[T_tank_w] = None if delivered_tank_heat(result) > 0.0 else limit_behind(result)
        return refusals[T_tank_w]

    def _restore_request(self, result: dict, Q_ref_tank: float) -> None:
        """Request keys of a row solved at another duty: the caller's request (in place)."""
        if "Q_request [W]" in result:
            result["Q_request [W]"] = float(Q_ref_tank)
        if "PLR_request [-]" in result and self.hp_capacity > 0:
            result["PLR_request [-]"] = Q_ref_tank / self.hp_capacity

    # ---- reduced-duty charging (condensing_limit_control="reduce_duty") ----

    def _knee_at(self, T_reach: float, multiplier: float, q_defrost: float) -> float:
        """Tank temperature at which the condensing limit leaves the nameplate duty with that frost [°C]."""
        return T_reach - (self.hp_capacity + q_defrost) / (multiplier * self.K_tank_hx)

    def _coldest_knee(self, ctx: StepContext) -> float:
        """A tank temperature the knee of the step's duty line is never below [°C], known without a cycle.

        The line carries the frost of a cycle the model solves
        (:meth:`_frost_mean_terms`). That cycle's coil is no colder than the
        outdoor air less the largest approach the search looks at
        (``_OUTDOOR_APPROACH_BOUNDS``), and a colder coil frosts more: the
        capacity multiplier falls, the defrost heat rises, and the knee is at
        a colder tank. The frost of the coldest coil therefore gives the
        coldest knee. It is taken :data:`_KNEE_MARGIN_K` lower, for the last
        digits of the saturation humidity (:meth:`FrostCondition.kinks`).
        Without frost the line has one knee, the nameplate cut-out. ``inf``
        without a condensing limit.
        """
        T_reach = condensing_tank_reach(self)
        condition = self._step_frost_condition(ctx)
        if T_reach is None:
            return math.inf
        if condition is None or not condition.frosts:
            return self._knee_at(T_reach, 1.0, 0.0) - _KNEE_MARGIN_K
        coldest = condition.state(ctx.T0 - self._OUTDOOR_APPROACH_BOUNDS[1])
        return self._knee_at(T_reach, coldest.capacity_multiplier, condition.defrost_load(coldest)) - _KNEE_MARGIN_K

    def _frost_mean_terms(self, ctx: StepContext) -> tuple[float, float]:
        """``(m, Q_defrost)`` of the step's duty line: the heat delivered is ``m`` times the frost-free heat less ``Q_defrost``.

        The frost of a running cycle is that of its own evaporating
        temperature, which moves with its duty. The duty line
        (:meth:`_duty_line`) is straight in the tank temperature with one
        frost state, so it takes the frost of the cycle at its knee, where the
        nameplate duty meets the condensing limit. That cycle and the knee
        depend on each other. They are solved together, from the coldest the
        knee can be (:meth:`_coldest_knee`): the cycle that delivers
        ``hp_capacity`` there, the knee its frost gives, the cycle at that
        knee, until the knee moves by less than :data:`_KNEE_CLOSE_K`. A knee
        left short of that is above the true one, its cycle condenses on the
        far side of the limit and delivers less than the line says, and the
        whole stretch would be withheld for it (:meth:`_charge_stretch`).
        From the cold side the cycles stay inside the limit, so each pass is
        one solve. The line is exact at the knee; below it the duty falls, the
        coil warms and frosts less, which the line does not follow (the
        stretch's own cycles do, as they are solved with
        :meth:`_solve_cycle_at`). ``(1, 0)`` without frost, and where no cycle
        runs at the knee. Kept per outdoor state.

        The frost is not needed where one of these cycles is held by a limit
        that a hotter tank only tightens
        (:data:`_TIGHTER_AT_A_HOTTER_TANK`): the knee is at a hotter tank, so
        that limit withholds the stretch whatever its frost. The search ends
        there, the terms are ``(1, 0)``, and the limit is kept with them for
        :meth:`_charge_stretch`.
        """
        condition = self._step_frost_condition(ctx)
        T_reach = condensing_tank_reach(self)
        if condition is None or not condition.frosts or T_reach is None:
            return 1.0, 0.0
        key = (float(ctx.T0), self._RH_out_step)
        cached = self._frost_terms_cache
        if cached is not None and cached[0] == key:
            return cached[1]
        terms = (1.0, 0.0)
        withheld = None
        T_knee = self._coldest_knee(ctx)
        for _ in range(_KNEE_ITERATIONS):
            row = self._solve_cycle_at(ctx, min(T_knee, T_WATER_BOIL_C))
            limit = _other_limit(row, self.hp_capacity)
            if limit in _TIGHTER_AT_A_HOTTER_TANK:
                terms, withheld = (1.0, 0.0), limit
                break
            running = bool(row.get("hp_is_on", False)) and row.get("failure_reason", "none") == "none"
            multiplier = float(row.get("frost_capacity_factor [-]", math.nan))
            q_defrost = float(row.get("Q_defrost [W]", math.nan))
            if not (running and multiplier > 0.0 and math.isfinite(q_defrost)):
                break
            terms = (multiplier, q_defrost)
            T_from, T_knee = T_knee, self._knee_at(T_reach, *terms)
            if abs(T_knee - T_from) <= _KNEE_CLOSE_K:
                break
        self._frost_terms_cache = (key, terms, withheld)
        return terms

    def _duty_line(self, ctx: StepContext) -> tuple[float, float] | None:
        """Heat the condensing limit lets the running compressor deliver: ``(T_zero_C, K)`` of ``K (T_zero_C - T)``.

        The limit binds the frost-free cycle, whose duty is
        ``K_tank_hx (T_reach - T)`` (:func:`condensing_tank_reach`). With a
        frosting coil the heat delivered is the mean over frosting and
        defrost, ``m`` times that duty less the defrost heat
        (:meth:`_average_over_frost`), which is again a straight line in the
        tank temperature with the frost of the knee
        (:meth:`_frost_mean_terms`). ``None`` without a condensing limit.
        """
        T_reach = condensing_tank_reach(self)
        if T_reach is None:
            return None
        multiplier, q_defrost = self._frost_mean_terms(ctx)
        K = multiplier * self.K_tank_hx
        return T_reach - q_defrost / K, K

    def _charge_stretch(self, ctx: StepContext) -> tuple[float | None, str | None]:
        """The stretch on the condensing limit in this step: its smallest delivered duty [W], or what withholds it.

        The duty is the floor (:func:`smallest_duty_on_condensing_limit`, the
        step's cycle at the lowest duty that runs) where it meets the duty
        line (:meth:`_duty_line`): with a frosting coil the mean over frosting
        and defrost the floor machine delivers with the frost of its own
        evaporating temperature, lighter than the knee's the line carries. It
        is returned with ``None`` when the condensing limit governs the stretch
        from the nameplate duty down to it (:func:`condensing_stretch`,
        three cycles of this step's outdoor state, as the mean over frosting
        and defrost like the step's own). Otherwise reduced-duty charging is
        withheld: ``None`` and what withholds it. Where the search for the
        line's frost has already met a limit that withholds it, that limit is
        the answer and none of the three is solved. Both depend on the outdoor
        state only, and are kept for it.
        """
        key = (float(ctx.T0), self._RH_out_step)
        cached = self._charge_stretch_cache
        if cached is None or cached[0] != key:
            line = self._duty_line(ctx)
            assert line is not None
            frost = self._frost_terms_cache
            if frost is not None and frost[0] == key and frost[2] is not None:
                self._charge_stretch_cache = (key, None, frost[2])
                return None, frost[2]

            def delivered_floor() -> float | None:
                # The stretch ends where the line meets what the floor machine
                # delivers, the mean over frosting and defrost with its own
                # frost: the line carries the knee's frost, heavier than the
                # floor's, and the floor's frost-free duty is then below the
                # condensing limit (the line is not exceeded by it).
                T_zero, K = line
                return smallest_duty_on_condensing_limit(
                    self,
                    lambda T_tank_w: smallest_continuous_duty(
                        self,
                        lambda q: self._solve_cycle_at_duty(ctx, T_tank_w, q),
                        at_most=K * (T_zero - T_tank_w),
                    ),
                    line,
                    lambda T_tank_w, q: self._solve_cycle_at_duty(ctx, T_tank_w, q),
                )

            cached = (
                key,
                *condensing_stretch(
                    lambda T_tank_w, q: self._solve_cycle_at(ctx, T_tank_w, q), *line, self.hp_capacity, delivered_floor
                ),
            )
            self._charge_stretch_cache = cached
        return cached[1], cached[2]

    def _solve_cycle_on_limit(self, ctx: StepContext, T_tank_w: float, Q_delivered: float) -> dict:
        """Cycle of the stretch a step runs on the condensing limit: ``Q_delivered`` [W] at ``T_tank_w`` [°C]."""
        return on_condensing_limit(self, self._solve_cycle_at(ctx, T_tank_w, Q_delivered), self.hp_capacity)

    def _solve_cycle_at_duty(self, ctx: StepContext, T_tank_w: float, Q_ref_tank: float) -> dict:
        """:meth:`_solve_cycle_at` for a requested duty ``Q_ref_tank`` [W].

        With a frosting coil ``Q_ref_tank`` is the mean over frosting and
        defrost: every candidate of the search is solved frost-free at the
        duty whose mean, with the frost of its own evaporating temperature, is
        the request, and the row is the mean of the chosen one
        (:meth:`_report_frost`).
        """
        flow_state = self._step_flow_state(ctx, T_tank_w)
        w_ou_a_in = self._outdoor_humidity_ratio(ctx.T0, self._RH_out_step)
        condition = self._step_frost_condition(ctx)
        opt = self._optimize_operation(
            T_tank_w,
            Q_ref_tank,
            ctx.T0,
            flow_state=flow_state,
            w_ou_a_in=w_ou_a_in,
            frost=self._searched_frost(condition),
        )
        solved = self._state_at_optimum(opt, T_tank_w, Q_ref_tank, ctx.T0, flow_state=flow_state, w_ou_a_in=w_ou_a_in)
        reason = self._active_step_failure(opt, solved)
        if reason is None:
            assert solved is not None
            hp_result = solved
            hp_result["failure_reason"] = "none"
            self._report_frost(hp_result, condition, getattr(opt, "frost_state", NO_FROST), Q_ref_tank, ctx.T0)
            return hp_result
        # Called but not solved: the compressor does not run. Report an
        # off-mode row (no heat, no power, NaN COP) with the reason instead
        # of a half-filled active row.
        off_result = self._calc_state(5.0, T_tank_w, 0.0, ctx.T0, flow_state=flow_state, w_ou_a_in=w_ou_a_in)
        hp_result = off_result if off_result is not None else {"hp_is_on": False}
        hp_result.update({"converged": False, "failure_reason": reason})
        # The detail `analyze_steady` reports for the same failure; the duty
        # reduction reads it, so a step reduces exactly where the steady solve does.
        detail: str | None = None
        if reason == "hx_not_converged":
            detail = getattr(opt, "failure_detail", None)
        elif reason == "cycle_invalid" and solved is not None:
            detail = unphysical_cycle_detail(solved, self.hp_capacity)
        if detail is not None:
            hp_result["failure_detail"] = detail
        self._write_frost_free(hp_result, NO_FROST if condition is None else condition.no_frost())
        return hp_result

    def _active_step_failure(self, opt: object, solved: dict | None) -> str | None:
        """Why a called step has no operating point, or ``None`` if it has one.

        Uses the same vocabulary as ``analyze_steady``: the cycle's own guard
        (``t_cond_below_t_in``), the pressure-ratio ceiling, plain
        infeasibility, an outdoor coil that did not converge, a compressor
        speed or outer search that did not settle, and the operating-point
        check of :func:`unphysical_cycle_detail`.
        """
        if solved is None:
            if self._last_cycle_failure_reason is not None:
                return self._last_cycle_failure_reason
            event = self._last_pr_event
            return "pr_above_max" if event is not None and event[0] == "pr_above_max" else "cycle_invalid"
        if not solved.get("converged", False):
            # `_hx_diag` marks the outdoor-coil branch; otherwise the speed
            # root find inside the cycle failed numerically.
            return "hx_not_converged" if "_hx_diag" in solved else "optimizer_failed"
        if not bool(getattr(opt, "success", False)):
            return "optimizer_failed"
        if unphysical_cycle_detail(solved, self.hp_capacity) is not None:
            return "cycle_invalid"
        return envelope_violation(solved, self)

    def _assemble_core_results(
        self,
        ctx: StepContext,
        ctrl: ControlState,
        T_solved_K: float,
        level_solved: float,
        ier: int,
        flows: TankStepFlows | None = None,
    ) -> dict:
        """Build HP-core result dict at solved state.

        Subsystem results are appended separately by
        each subsystem's ``assemble_results()``. ``flows`` are the tank flows
        the solved balance of a level-varying tank carried
        (:func:`tmhp.dynamic_context.tank_step_flows`): its draw, make-up and
        the mixed water it delivered (less than the demand when the draw
        stopped at the lowest level, ``dV_mix_w_out_unmet [m3/s]``).
        """
        den: float = max(
            1e-6,
            T_solved_K - self.T_sup_w_K,
        )
        alp: float = min(
            1.0,
            max(
                0.0,
                (self.T_mix_w_out_K - self.T_sup_w_K) / den,
            ),
        )
        dV_tank_w_out: float = alp * ctx.dV_mix_w_out
        dV_tank_w_in: float = dV_tank_w_out if ctrl.dV_tank_w_in_ctrl is None else ctrl.dV_tank_w_in_ctrl
        dV_mix_w_out: float = ctx.dV_mix_w_out
        if flows is not None:
            dV_tank_w_out, dV_tank_w_in, dV_mix_w_out = flows.dV_tank_w_out, flows.dV_tank_w_in, flows.dV_mix_w_out

        self.dV_tank_w_out = dV_tank_w_out
        self.dV_tank_w_in = dV_tank_w_in
        self.dV_mix_w_out = dV_mix_w_out
        self.dV_mix_sup_w_in = (1 - alp) * dV_mix_w_out

        T_mix_w_out_val: float = (
            calc_mixing_valve_temp(
                T_solved_K,
                self.T_sup_w_K,
                self.T_mix_w_out_K,
            )["T_mix_w_out"]
            if dV_mix_w_out > 0
            else np.nan
        )

        r: dict = {}
        r.update(ctrl.result)
        r.update(
            {
                "hp_is_on": ctrl.is_on,
                "Q_tank_loss [W]": (self.UA_tank_wall * (T_solved_K - self.T_sur_K)),
                "T_tank_w [°C]": cu.K2C(T_solved_K),
                "T_mix_w_out [°C]": T_mix_w_out_val,
                "T_tank_w_in [°C]": cu.K2C(self.T_tank_w_in_K),
                "T_sup_w [°C]": cu.K2C(self.T_sup_w_K),
            }
        )
        # Tank-side flows at the solved (end-of-step) tank temperature, as the
        # implicit tank balance uses them. The cycle result carries them at the
        # temperature its cycle was solved at (the run's mean, or the step
        # start on an off step), which T_tank_w and the tank exergy do not use.
        rc = c_w * rho_w
        T_mix_K = cu.C2K(T_mix_w_out_val) if dV_mix_w_out > 0 else np.nan
        dV_mix_sup_w_in = (1 - alp) * dV_mix_w_out
        r.update(
            {
                # A flow that does not run is 0, and so is the heat it carries
                # (the temperature of the water that does not flow is NaN), as
                # in GSHPB and WSHPB.
                "dV_mix_w_out [m3/s]": max(dV_mix_w_out, 0.0),
                "dV_tank_w_out [m3/s]": max(dV_tank_w_out, 0.0),
                "dV_tank_w_in [m3/s]": max(dV_tank_w_in, 0.0),
                "dV_mix_sup_w_in [m3/s]": max(dV_mix_sup_w_in, 0.0),
                "Q_tank_w_in [W]": calc_energy_flow(G=rc * dV_tank_w_in, T=self.T_tank_w_in_K, T0=ctx.T0_K),
                "Q_tank_w_out [W]": calc_energy_flow(G=rc * dV_tank_w_out, T=T_solved_K, T0=ctx.T0_K),
                "Q_mix_sup_w_in [W]": calc_energy_flow(G=rc * dV_mix_sup_w_in, T=self.T_sup_w_K, T0=ctx.T0_K),
                "Q_mix_w_out [W]": mixed_water_enthalpy_flow(dV_mix_w_out, T_mix_K, ctx.T0_K),
            }
        )
        # Hot-water service: the heat the draw schedule asked for at the set
        # point and the part not delivered (water below the set point, or a
        # draw the tank could not supply).
        r.update(dhw_service_columns(ctx.dV_mix_w_out, dV_mix_w_out, T_mix_K, self.T_mix_w_out_K, self.T_sup_w_K))

        if not self.tank_always_full or (self.tank_always_full and self.prevent_simultaneous_flow):
            r["tank_level [-]"] = level_solved
            r["dV_mix_w_out_unmet [m3/s]"] = flows.dV_mix_w_out_unmet if flows is not None else 0.0

        # Diagnostics of the steady solve, not time-series quantities: keep them
        # on the analyze_steady dict and out of the dynamic frame (the
        # heat-exchanger closure terms describe one operating point rather than
        # the tank trajectory). `capacity_clamped` stays: with the other
        # capacity keys it is on every step (_complete_dynamic_row).
        for key in (
            "failure_detail",
            "_hx_diag",
            "dT_ref_tank [K]",
            "UA_tank_hx [W/K]",
            "C_w_tank [W/K]",
            "epsilon_tank_hx [-]",
            "tank_hx_residual [W]",
            "UA_ou [W/K]",
            "NTU_ou [-]",
            "epsilon_ou [-]",
            "PLR_request [-]",
            "PLR_delivered [-]",
        ):
            r.pop(key, None)

        return self._complete_dynamic_row(r, ctx)

    #: Keys a running step has and an off step lacks, with the off step's value.
    _DYNAMIC_ROW_DEFAULTS: dict[str, Any] = {
        "eta_v [-]": math.nan,
        "eta_ov [-]": math.nan,
        "f_loss [-]": math.nan,
        "n_star [-]": math.nan,
        "pr_cmp [-]": math.nan,
        "dT_ref_superheat [K]": math.nan,
        "quality_ref_cmp_in [-]": math.nan,
        "discharge_control": False,
    }

    #: Keys a running ``analyze_steady`` row has and an off or failed one lacks, with that row's value.
    _STEADY_ROW_DEFAULTS: dict[str, Any] = {
        "eta_v [-]": math.nan,
        "eta_ov [-]": math.nan,
        "f_loss [-]": math.nan,
        "n_star [-]": math.nan,
        "pr_cmp [-]": math.nan,
        "dT_ref_tank [K]": math.nan,
        "UA_tank_hx [W/K]": math.nan,
        "C_w_tank [W/K]": math.nan,
        "epsilon_tank_hx [-]": math.nan,
        "tank_hx_residual [W]": math.nan,
        "UA_ou [W/K]": math.nan,
        "NTU_ou [-]": math.nan,
        "epsilon_ou [-]": math.nan,
        "failure_detail": None,
    }

    def _complete_dynamic_row(self, r: dict, ctx: StepContext) -> dict:
        """The keys every step carries, whatever the step did (in place).

        Time at the start of the step (``time [s]``, ``time [h]``, as ASHP and
        GSHP), the capacity keys (:func:`tmhp._boiler_results.complete_capacity_keys`:
        the request is ``hp_capacity`` on a step the thermostat called the
        compressor, 0 otherwise), the running-only keys of
        :attr:`_DYNAMIC_ROW_DEFAULTS`, the frost keys (0 and 1 on a step
        without frost, :meth:`_write_frost_free`) and the condenser dew point.
        """
        request = step_request(r, self.hp_capacity)
        if "defrost_fraction [-]" not in r:
            # A row from a path that did not go through the frost correction
            # (an overridden hook): the keys of a row that was not corrected.
            self._write_frost_free(r, self._step_no_frost(ctx))
        complete_capacity_keys(r, request, step_average=True)
        fill_missing(r, self._DYNAMIC_ROW_DEFAULTS)
        report_condenser_dew_point(r, self.ref)
        r["time [s]"] = float(ctx.current_time_s)
        r["time [h]"] = float(ctx.current_hour)
        return r

    def _complete_steady_result(self, result: dict, Q_ref_tank: float) -> dict:
        """The keys every ``analyze_steady`` row carries, whatever the point (in place).

        The capacity keys (``Q_request [W]`` is the requested ``Q_ref_tank``
        on every row), ``PLR_request [-]`` and
        ``PLR_delivered [-]``, the running-only keys of
        :attr:`_STEADY_ROW_DEFAULTS` and the condenser dew point.
        """
        complete_capacity_keys(result, Q_ref_tank)
        result.setdefault("PLR_request [-]", float(Q_ref_tank) / self.hp_capacity)
        result.setdefault("PLR_delivered [-]", float(result.get("Q_ref_tank [W]", 0.0)) / self.hp_capacity)
        fill_missing(result, self._STEADY_ROW_DEFAULTS)
        return report_condenser_dew_point(result, self.ref)

    # =============================================================
    # Template Method Hooks (override in scenario subclasses)
    # =============================================================

    def _get_activation_flags(
        self,
        hour_of_day: float,
    ) -> dict[str, bool]:
        """Return per-subsystem schedule activation flags for *hour_of_day*.

        Returns a dict mapping subsystem name → ``True`` if the
        subsystem should be active at this hour.

        Default: ``{"stc": self.stc.is_preheat_on(hour_of_day)}`` when the
        ``stc`` subsystem has that method, ``{}`` otherwise.
        Scenario subclasses override to implement custom schedules.
        """
        return activation_flags(self.stc, hour_of_day)

    def _needs_solar_input(self) -> bool:
        """Return True if any subsystem requires solar irradiance (I_DN, I_dH).

        Default: True when the model has an ``stc`` or a ``pv``.
        Scenario subclasses should override this if they don't attach
        components directly to self.stc/self.pv.
        """
        return self.stc is not None or self.pv is not None

    def _build_residual_fn(
        self,
        ctx: "StepContext",
        ctrl: "ControlState",
        dt_s: float,
        T_tank_w_in_K_n: float,
        T_sup_w_K_n: float,
        tank_level: float,
        sub_states: dict,
    ):  # -> Callable[[float], float]
        """Return the 1-D energy-balance residual function for *brentq*.

        Default implementation: passes *sub_states* as fixed values
        (backward-compatible, semi-implicit).

        Scenario subclasses override this to re-evaluate their
        subsystem physics at ``T_cand`` during every iteration
        of the nonlinear solver, achieving a fully implicit solve.

        Parameters
        ----------
        ctx : StepContext
            Current-step immutable context.
        ctrl : ControlState
            HP control decisions.
        dt_s : float
            Time-step size [s].
        T_tank_w_in_K_n : float
            Mains water inlet temperature [K] (fixed for this step).
        T_sup_w_K_n : float
            Mains supply temperature [K] (for mixing valve).
        tank_level : float
            Pre-computed next-step tank level approximation.
        sub_states : dict
            Subsystem states computed by ``_run_subsystems()``
            (frozen at ``T_tank_n``; override to unfreeze).

        Returns
        -------
        Callable[[float], float]
            ``f(T_cand_K) -> residual`` for use with ``root_scalar``.
        """

        def residual(T_cand_K: float) -> float:
            return tank_mass_energy_residual(
                [T_cand_K, tank_level],
                ctx,
                ctrl,
                dt_s,
                T_tank_w_in_K_n,
                T_sup_w_K_n,
                self.T_mix_w_out_K,
                self.C_tank,
                self.UA_tank_wall,
                self.V_tank_full,
                self._subsystems,
                sub_states,
                T_sur_K=self.T_sur_K,
            )[0]

        return residual

    def _run_subsystems(
        self,
        ctx: "StepContext",
        ctrl: "ControlState",
        dt: float,
        T_tank_w_in_K: float,
    ) -> dict[str, dict]:
        """Step all attached subsystems and return their state dicts.

        Default: steps ``self._subsystems`` in the order ``stc``, ``pv``, ``uv``.
        Scenario subclasses override this to call specific subsystems
        without touching ``self._subsystems``.
        """
        return step_subsystems(self._subsystems, ctx, ctrl, dt, T_tank_w_in_K)

    def _augment_results(
        self,
        r: dict,
        ctx: "StepContext",
        ctrl: "ControlState",
        sub_states: dict[str, dict],
        T_solved_K: float,
    ) -> dict:
        """Append subsystem result columns to the step result dict.

        Default: adds the ``assemble_results()`` columns of ``self._subsystems``
        and the UV lamp's power to ``E_tot``.
        Scenario subclasses override to call specific subsystem assemblers.
        """
        return assemble_subsystem_results(self._subsystems, r, ctx, ctrl, sub_states, T_solved_K)

    def _postprocess(self, df: "pd.DataFrame") -> "pd.DataFrame":
        """Post-process the result DataFrame (exergy calculations).

        Default: delegates to ``self.postprocess_exergy()`` (backward-compat).
        Scenario subclasses override to append subsystem-specific exergy columns
        after calling ``super()._postprocess(df)``.
        """
        return self.postprocess_exergy(df)

    # =============================================================
    # Public single-timestep kernel — analyze_dynamic loops over it
    # =============================================================

    def make_initial_state(self, T_tank_w_init_C: float, tank_level_init: float = 1.0) -> DynamicState:
        """Build the initial carried state for a ``step()``-driven run.

        A tank whose level varies (``tank_always_full=False`` or
        ``prevent_simultaneous_flow``) starts with at least
        :data:`~tmhp.dynamic_context.TANK_LEVEL_MIN` of water: an empty tank
        has no temperature to start from.
        """
        validate_initial_state(locals())
        level_varies = not self.tank_always_full or self.prevent_simultaneous_flow
        if level_varies and tank_level_init < TANK_LEVEL_MIN:
            raise ValueError(
                f"tank_level_init={tank_level_init!r}: a tank whose level varies starts with at least "
                f"TANK_LEVEL_MIN={TANK_LEVEL_MIN} of water (an empty tank has no temperature)"
            )
        return DynamicState(
            T_tank_w_K=cu.C2K(T_tank_w_init_C),
            tank_level=tank_level_init,
            is_refilling=False,
            hp_is_on_prev=False,
            dV_tank_w_out_prev=0.0,
        )

    @serialized
    def step(
        self,
        state: DynamicState,
        inputs: dict,
        dt_s: float,
    ) -> tuple[DynamicState, dict]:
        """Advance one timestep from *state* under *inputs*.

        Returns ``(new_state, result_row)``. Re-entrant: every cross-step
        quantity is read from ``state`` (never ``self``), so an external
        co-simulation master (FMI/EnergyPlus) can drive the model one exchange
        at a time and re-run it independently.

        The tank thermostat is followed inside the step
        (:func:`tmhp.dynamic_context.resolve_step_operation`): the compressor
        stops when the tank reaches the upper bound and starts when it falls
        to the lower bound, at any point of the step. It also stops at the
        envelope stop (:func:`tmhp.compressor_envelope.condensing_tank_cutout`:
        the tank temperature at which the nameplate duty condenses on
        ``T_cond_max``) whatever ``min_on_time_s`` says; such a step is a
        normal one with ``hp_stop_reason == "condensing_limit"``
        (``hp_stop_reason`` is on every row, ``None`` otherwise). Where the
        pressure ratio or the discharge temperature leaves no duty at a colder
        tank than that, the compressor stops at the hottest tank for which a
        cycle runs, and ``hp_stop_reason`` names that limit. With
        ``condensing_limit_control="reduce_duty"`` the compressor runs on past
        that temperature at the duty the limit leaves, and stops where it
        leaves less than its smallest continuous duty; the row then has
        ``reduced_duty_fraction [-]``, the part of the step run on the limit,
        and its rates are the mean of the two stretches. In an outdoor state
        in which another limit governs on that stretch the step is the one
        ``"stop"`` solves, and ``reduced_duty_withheld`` names what withheld
        the charging (:meth:`_charge_stretch`). The heat, power and
        refrigerant-flow rates in ``result_row`` are averages over ``dt_s``
        (the running cycle times ``runtime_fraction [-]``), so
        ``rate * dt_s`` is the step's energy; ``hp_is_on`` says the
        compressor ran at some point of the step, ``hp_starts [-]`` how often
        it started, and COP and state points describe the running cycle. The per-step environment is set
        on ``self`` afresh from ``inputs`` each call (transient scratch shared
        with the cycle/tank helpers).

        Parameters
        ----------
        state : DynamicState
            Carried state from ``make_initial_state`` or the previous ``step``.
        inputs : dict
            Per-step drivers: ``n`` (int), ``current_time_s`` [s], ``T0`` [°C],
            ``dV_mix_w_out`` [m³/s], ``T_sup_w`` [°C], ``T_sur`` [°C], and
            optional ``I_DN`` / ``I_dH`` [W/m²] (default 0) and ``RH_out``
            (outdoor relative humidity, 0-1, for the frost correction;
            default: the frost model's 0.84).
        dt_s : float
            Timestep [s].
        """
        validate_step(inputs, dt_s, self.V_tank_full)
        n = inputs["n"]
        t_s: float = inputs["current_time_s"]
        hr: float = t_s * cu.s2h
        hour_of_day: float = (t_s % (24 * cu.h2s)) * cu.s2h

        # Per-step mains water supply temperature
        T_sup_w_n: float = inputs["T_sup_w"]
        T_sup_w_K_n: float = cu.C2K(T_sup_w_n)
        T_tank_w_in_K_n: float = T_sup_w_K_n

        # Sync self fields for _calc_state compat (transient, set fresh per step)
        self.T_sup_w = T_sup_w_n
        self.T_sup_w_K = T_sup_w_K_n
        self.T_tank_w_in = T_sup_w_n
        self.T_tank_w_in_K = T_tank_w_in_K_n

        # Per-step surrounding temperature
        self.T_sur_K = cu.C2K(inputs["T_sur"])
        # Per-step outdoor relative humidity for the frost correction (None: its default)
        RH_out_n = inputs.get("RH_out")
        self._RH_out_step = None if RH_out_n is None else float(RH_out_n)

        # Subsystem activation schedule — delegated to Hook
        activation_flags: dict[str, bool] = self._get_activation_flags(hour_of_day)

        ctx: StepContext = StepContext(
            n=n,
            current_time_s=t_s,
            current_hour=hr,
            hour_of_day=hour_of_day,
            T0=inputs["T0"],
            T0_K=cu.C2K(inputs["T0"]),
            activation_flags=activation_flags,
            T_tank_w_K=state.T_tank_w_K,
            tank_level=state.tank_level,
            dV_mix_w_out=inputs["dV_mix_w_out"],
            I_DN=inputs.get("I_DN", 0.0),
            I_dH=inputs.get("I_dH", 0.0),
            T_sup_w_K=T_sup_w_K_n,
        )

        # --- Phase A: control decisions ---
        # The thermostat call carries the hysteresis; the compressor runs (and
        # heats the tank) only when the called cycle was solved.
        call_start: bool = self._thermostat_call(ctx, state.hp_is_on_prev)
        T_start_C: float = cu.K2C(ctx.T_tank_w_K)

        # Draw expected over this step (mixing valve at the start temperature):
        # the refill decision looks at the level this step's draw leaves, not
        # the previous step's draw (the tank balance then limits both flows).
        alp_prev: float = min(
            1.0, max(0.0, (self.T_mix_w_out_K - T_sup_w_K_n) / max(1e-6, ctx.T_tank_w_K - T_sup_w_K_n))
        )
        dV_tank_w_out_prev = alp_prev * ctx.dV_mix_w_out
        dV_tank_w_in_ctrl, is_refilling = determine_tank_refill_flow(
            dt=dt_s,
            tank_level=ctx.tank_level,
            dV_tank_w_out=dV_tank_w_out_prev,
            V_tank_full=self.V_tank_full,
            tank_always_full=self.tank_always_full,
            prevent_simultaneous_flow=self.prevent_simultaneous_flow,
            tank_level_lower_bound=self.tank_level_lower_bound,
            tank_level_upper_bound=self.tank_level_upper_bound,
            dV_tank_w_in_refill=self.dV_tank_w_in_refill,
            is_refilling=state.is_refilling,
        )

        # Heat-source-free control state: subsystems do not depend on the
        # compressor, and the free tank balance is read from this residual.
        ctrl_free: ControlState = ControlState(is_on=False, Q_heat_source=0.0, dV_tank_w_in_ctrl=dV_tank_w_in_ctrl)

        # --- Phase A-2: subsystem step (via Hook) ---
        # Subsystem state of the previous step, read by the hooks (never
        # written: the next state is gathered from sub_states below).
        self._subsystem_state_in = state.subsystem_state
        sub_states: dict[str, dict] = self._run_subsystems(
            ctx,
            ctrl_free,
            dt_s,
            T_tank_w_in_K_n,
        )

        # Level estimate at the start temperature. An always-full tank keeps
        # its level; a level-varying tank's residual computes the end level
        # from the flows at T^{n+1} itself, and the step takes it from there.
        dV_tank_w_in_prev = dV_tank_w_out_prev if dV_tank_w_in_ctrl is None else dV_tank_w_in_ctrl
        level_next_approx = ctx.tank_level + (dV_tank_w_in_prev - dV_tank_w_out_prev) * dt_s / self.V_tank_full
        tank_level = max(TANK_LEVEL_MIN, min(1.0, level_next_approx))

        # --- Phase A-3: thermostat events inside the step ---
        # Bounds are reached part-way through a step: the compressor runs
        # only until the tank reaches the upper bound, and starts when it
        # reaches the lower bound, instead of holding its start-of-step state
        # for the whole step (#96 T6). It stops at the envelope stop
        # temperature whatever its minimum run time (the tank is one mixed
        # node: the water around the coil is the tank).
        cutout = condensing_tank_cutout(self)
        T_limit_C = T_WATER_BOIL_C if cutout is None else min(T_WATER_BOIL_C, cutout)
        # Reduced-duty charging: past the cut-out the compressor runs on the
        # condensing limit, down to its smallest continuous duty -- where that
        # limit governs the stretch in this step's outdoor state; where it
        # does not, the step is the one "stop" solves (T_limit_C).
        reducing = self.condensing_limit_control == CONTROL_REDUCE_DUTY
        on_limit: dict[str, Any] = {}
        if reducing and cutout is not None:
            on_limit = dict(
                duty_line=lambda: self._duty_line(ctx),
                knee_min_C=self._coldest_knee(ctx),
                min_duty=lambda: self._charge_stretch(ctx)[0],
                solve_cycle_at_duty=lambda T_C, q, _fraction: self._solve_cycle_on_limit(ctx, T_C, q),
                rate_keys=self._RUNTIME_SCALED_KEYS,
            )
        operating_stop = OperatingStop.from_hint(state.operating_stop_hint).within(self.T_dis_max, self.PR_cycle_max)
        run, cycle_result = resolve_step_operation(
            T_start_K=ctx.T_tank_w_K,
            call_start=call_start,
            running_prev=state.hp_running_prev,
            phase_age_s=state.hp_phase_age_s,
            held_prev=state.hp_held_prev,
            scheduled=check_hp_schedule_active(ctx.hour_of_day, self.hp_on_schedule),
            T_lower=self.T_tank_w_lower_bound,
            T_upper=self.T_tank_w_upper_bound,
            dt=dt_s,
            C_curr=self.C_tank * max(TANK_LEVEL_MIN, ctx.tank_level),
            C_next=self.C_tank * max(TANK_LEVEL_MIN, tank_level),
            C_tank=self.C_tank,
            residual_free=self._build_residual_fn(
                ctx, ctrl_free, dt_s, T_tank_w_in_K_n, T_sup_w_K_n, tank_level, sub_states
            ),
            solve_cycle=lambda T_C, _fraction: self._solve_cycle_at(ctx, T_C),
            Q_request=self.hp_capacity,
            min_on_time_s=self.min_on_time_s,
            min_off_time_s=self.min_off_time_s,
            T_limit_C=T_limit_C,
            operating_stop=operating_stop,
            refusal_at=lambda T_C, _fraction: self._refusal_at(ctx, T_C),
            **on_limit,
        )
        hp_result = step_hp_result(
            run,
            cycle_result,
            lambda: self._off_cycle_result(ctx, T_start_C),
            self._RUNTIME_SCALED_KEYS,
        )
        hp_result["hp_stop_reason"] = in_step_stop_reason(run, T_limit_C)
        if reducing:
            ran = bool(hp_result.get("hp_is_on", False))
            hp_result[REDUCED_DUTY_FRACTION_KEY] = float(run.reduced_fraction) if ran else 0.0
            # What withheld reduced-duty charging in a step that got to the
            # limit (the stretch's verdict, or a cycle that did not run on it).
            withheld = (self._charge_stretch(ctx)[1] or BINDING_CYCLE) if run.reduced_withheld else None
            hp_result[REDUCED_DUTY_WITHHELD_KEY] = withheld
        hp_is_on = bool(hp_result.get("hp_is_on", False))
        Q_ref_cond = delivered_tank_heat(hp_result)

        ctrl: ControlState = ControlState(
            is_on=hp_is_on,
            Q_heat_source=Q_ref_cond,
            dV_tank_w_in_ctrl=dV_tank_w_in_ctrl,
            result=hp_result,
        )

        # --- Phase B: implicit solve (1D over T_next since mass is explicit) ---
        residual_1d = self._build_residual_fn(
            ctx,
            ctrl,
            dt_s,
            T_tank_w_in_K_n,
            T_sup_w_K_n,
            tank_level,
            sub_states,
        )

        from scipy.optimize import root_scalar

        try:
            res = root_scalar(residual_1d, bracket=[cu.C2K(0.0), cu.C2K(100.0)], method="brentq")
            solved = bool(res.converged) and math.isfinite(res.root)
        except (ValueError, RuntimeError):
            solved = False  # no root between 0 and 100 °C, or the search did not settle
        if solved:
            T_tank_w_K = float(res.root)
            ier = 1
        else:
            # Same residual, wider range (tmhp._tank_solve): heat pump, draw-off,
            # loss and subsystem heat stay in the balance, and a step that
            # cannot be solved is named in a warning.
            T_tank_w_K = recover_tank_temperature(
                residual_1d,
                T_start_K=ctx.T_tank_w_K,
                dt=dt_s,
                C_curr=self.C_tank * max(TANK_LEVEL_MIN, ctx.tank_level),
                C_next=self.C_tank * max(TANK_LEVEL_MIN, tank_level),
                C_tank=self.C_tank,
                who=type(self).__name__,
                step=n,
            )
            ier = 0
        warn_if_tank_boiling(T_tank_w_K)
        flows = None
        if dV_tank_w_in_ctrl is not None:
            # Level-varying tank: the flows and level the solved balance carried.
            flows = tank_step_flows(T_tank_w_K, ctx, ctrl, dt_s, T_sup_w_K_n, self.T_mix_w_out_K, self.V_tank_full)
            tank_level = flows.level_next

        # --- Phase C: core + subsystem results (via Hook) ---
        r: dict = self._assemble_core_results(
            ctx,
            ctrl,
            T_tank_w_K,
            tank_level,
            ier,
            flows=flows,
        )
        r = self._augment_results(r, ctx, ctrl, sub_states, T_tank_w_K)

        new_state = DynamicState(
            T_tank_w_K=T_tank_w_K,
            tank_level=tank_level,
            is_refilling=is_refilling,
            hp_is_on_prev=run.call_end,
            dV_tank_w_out_prev=self.dV_tank_w_out,
            hp_running_prev=run.running_end,
            hp_phase_age_s=run.phase_age_end_s,
            hp_held_prev=run.held,
            operating_stop_hint=operating_stop.hint(),
            subsystem_state=collect_subsystem_state(state.subsystem_state, sub_states),
        )
        return new_state, r

    # =============================================================
    # Main dynamic simulation
    # =============================================================

    @serialized
    @dynamic_notice
    def analyze_dynamic(
        self,
        simulation_period_sec: int,
        dt_s: int,
        T_tank_w_init_C: float,
        dhw_usage_schedule,
        T0_schedule,
        I_DN_schedule=None,
        I_dH_schedule=None,
        T_sup_w_schedule=None,
        tank_level_init: float = 1.0,
        result_save_csv_path: str | None = None,
        T_sur_schedule=None,
        RH_out_schedule=None,
    ) -> pd.DataFrame:
        """Run a time-stepping dynamic simulation.

        Loops over :meth:`step`: implicit tank balance per step, with the
        thermostat followed inside each step, so heat and power are step
        averages and the result converges as ``dt_s`` shrinks. Below 5 degC
        outdoor the running cycle is the mean over frosting and defrost
        (``defrost_fraction [-]`` and the other frost keys of
        :meth:`analyze_steady`; ``E_defrost [W]`` and ``Q_defrost [W]`` are
        step averages like the other rates).

        Parameters
        ----------
        simulation_period_sec : int
            Total simulation duration [s].
        dt_s : int
            Time step size [s].
        T_tank_w_init_C : float
            Initial tank temperature [°C].
        dhw_usage_schedule : np.ndarray
            DHW volumetric flow rate per step [m³/s].
        T0_schedule : array-like
            Outdoor temperature per step [°C].
        I_DN_schedule : array-like | None
            Direct-normal irradiance per step [W/m²].
        I_dH_schedule : array-like | None
            Diffuse-horizontal irradiance [W/m²].
        T_sup_w_schedule : array-like | None
            Mains water supply temperature per step [°C].
            If ``None``, every step uses the model's ``T_sup_w``: the
            constructor value, or the value of the last ``step`` the model
            ran, which keeps it.
        tank_level_init : float
            Initial fractional tank level (0–1).
        result_save_csv_path : str | None
            Optional CSV output path.
        T_sur_schedule : array-like | None
            Temperature around the tank for heat losses [°C], one value
            per step. If omitted, use the model's current ``T_sur``.
        RH_out_schedule : array-like | None
            Outdoor relative humidity per step, as a fraction (0-1), for the
            frost correction. If None, the frost model's default.

        Returns
        -------
        pd.DataFrame
            Per-timestep result DataFrame, one row per step: ``time [s]`` and
            ``time [h]`` at the start of the step, and the same columns
            whatever the run did (a key a step has no value for is ``None``
            or NaN; a flow that does not run is 0).

        Warns
        -----
        OperatingLimitWarning
            Once, at the end of a run in which the compressor was called but
            did not run on some step, or ran below the request: the steps by
            limit and what they left unserved. The totals are in
            ``df.attrs["operating_limits"]``
            (:func:`tmhp.operating_limits.summarize_operating_limits`).
        """
        validate_dynamic(locals())

        time: np.ndarray = np.arange(
            0,
            simulation_period_sec,
            dt_s,
        )
        tN: int = len(time)

        RH_out_arr: np.ndarray | None = None
        if RH_out_schedule is not None:
            RH_out_arr = np.array(RH_out_schedule, dtype=float)
            if len(RH_out_arr) != tN:
                raise ValueError(f"RH_out_schedule length ({len(RH_out_arr)}) != tN ({tN})")

        T0_schedule = np.array(T0_schedule)
        if len(T0_schedule) != tN:
            raise ValueError(
                f"T0_schedule length ({len(T0_schedule)}) != time length ({tN})",
            )
        I_DN_schedule = None if I_DN_schedule is None else np.asarray(I_DN_schedule, dtype=float)
        I_dH_schedule = None if I_dH_schedule is None else np.asarray(I_dH_schedule, dtype=float)
        if I_DN_schedule is not None and len(I_DN_schedule) != tN:
            raise ValueError(
                f"I_DN_schedule length ({len(I_DN_schedule)}) != tN ({tN})",
            )
        if I_dH_schedule is not None and len(I_dH_schedule) != tN:
            raise ValueError(
                f"I_dH_schedule length ({len(I_dH_schedule)}) != tN ({tN})",
            )

        # T_sup_w schedule: fallback to the model's T_sup_w (a step() overwrites it)
        if T_sup_w_schedule is not None:
            T_sup_w_arr: np.ndarray = np.array(
                T_sup_w_schedule,
                dtype=float,
            )
            if len(T_sup_w_arr) != tN:
                raise ValueError(
                    f"T_sup_w_schedule length ({len(T_sup_w_arr)}) != tN ({tN})",
                )
        else:
            T_sup_w_arr = np.full(tN, self.T_sup_w)

        # T_sur schedule: fallback to constructor constant
        if T_sur_schedule is not None:
            T_sur_arr: np.ndarray = np.array(
                T_sur_schedule,
                dtype=float,
            )
            if len(T_sur_arr) != tN:
                raise ValueError(
                    f"T_sur_schedule length ({len(T_sur_arr)}) != tN ({tN})",
                )
        else:
            T_sur_arr = np.full(tN, cu.K2C(self.T_sur_K))

        self.time: np.ndarray = time
        self.dt: int = dt_s

        # DHW schedule handling: direct m³/s flow array
        self.dhw_flow_m3s: np.ndarray = np.asarray(
            dhw_usage_schedule,
            dtype=float,
        )
        if len(self.dhw_flow_m3s) != tN:
            raise ValueError(
                f"dhw_usage_schedule length ({len(self.dhw_flow_m3s)}) != tN ({tN})",
            )

        results_data: list[dict] = []

        # STC/PV schedule flags — resolve I_DN/I_dH per step before step()
        _use_solar: bool = self._needs_solar_input()

        state: DynamicState = self.make_initial_state(T_tank_w_init_C, tank_level_init)

        for n in tqdm(range(tN), desc="ASHPB Simulating"):
            inputs: dict = {
                "n": n,
                "current_time_s": time[n],
                "T0": T0_schedule[n],
                "dV_mix_w_out": self.dhw_flow_m3s[n],
                "T_sup_w": T_sup_w_arr[n],
                "T_sur": T_sur_arr[n],
                "I_DN": (I_DN_schedule[n] if _use_solar and I_DN_schedule is not None else 0.0),
                "I_dH": (I_dH_schedule[n] if _use_solar and I_dH_schedule is not None else 0.0),
            }
            if RH_out_arr is not None:
                inputs["RH_out"] = float(RH_out_arr[n])
            state, r = self.step(state, inputs, dt_s)
            results_data.append(r)

        results_df: pd.DataFrame = pd.DataFrame(results_data)
        results_df = self._postprocess(results_df)
        if result_save_csv_path:
            results_df.to_csv(
                result_save_csv_path,
                index=False,
            )
        warn_if_dhw_unmet(results_df, dt_s, type(self).__name__, cu.K2C(self.T_mix_w_out_K))
        return results_df

    # =============================================================
    # Exergy post-processing (ASHP-specific)
    # =============================================================

    @serialized
    def postprocess_exergy(self, df: pd.DataFrame) -> pd.DataFrame:
        """Compute ASHP-specific exergy variables.

        Owns the full HP exergy topology:

        1. Refrigerant state-point exergy (CoolProp)
        2. Electricity = exergy (compressor, OU fan, UV)
        3. Air exergy (outdoor unit)
        4. Heat exchanger Carnot exergy (condenser, evaporator)
        5. Water exergy (tank inlet/outlet, mixing valve)
        6. Heat loss exergy, tank stored exergy
        7. Subsystem exergy via ``calc_exergy()`` protocol
        8. Component-level exergy destruction
        9. Exergetic efficiency metrics

        Parameters
        ----------
        df : pd.DataFrame
            Result DataFrame from ``analyze_dynamic()``.

        Returns
        -------
        pd.DataFrame
            DataFrame with exergy columns appended.
        """
        return _air_exergy.boiler_exergy(
            df,
            ref=self.ref,
            C_tank=self.C_tank,
            dt=self.dt,
            air_heat_capacity_rate=air_heat_capacity_rate,
            mixed_water_exergy=mixed_water_exergy,
            subsystem_exergy=lambda frame, T0_K: subsystem_exergy(self._subsystems, frame, T0_K),
        )

    # =============================================================
    # Standard-condition check
    # =============================================================

    def operating_range(
        self,
        conditions: Iterable[StandardCondition] | None = None,
        *,
        sink_offset_K: float | None = None,
    ) -> pd.DataFrame:
        """Solve standard rating conditions and tabulate whether the heat pump runs at each.

        Call this before a simulation to solve the cycle at each condition.
        Each row shows whether the compressor runs and meets the request,
        delivers a reduced duty or stays off. It includes ``failure_reason``,
        ``cop_sys [-]`` and a description of the limit. No
        :class:`~tmhp.OperatingLimitWarning` is issued and the model is not
        changed.

        Parameters
        ----------
        conditions : iterable of StandardCondition, optional
            Conditions to solve; :data:`tmhp.standard_conditions.AIR_TO_WATER`
            (A7/W35 ... A-15/W55 at the nameplate duty) when omitted.
            A condition names the water leaving the heat pump; it is solved with
            the water entering the condenser below it by the temperature rise of
            the rating (:mod:`tmhp.standard_conditions`), the table's ``T_tank_w [°C]``.
        sink_offset_K : float, optional
            The water enters this far below each condition's leaving water [K],
            at the rated circulation flow, instead (0: the tank water at the
            named temperature, a stricter point). ``None``: the EN 14511 rise.

        Returns
        -------
        pd.DataFrame
            Columns :data:`tmhp.standard_conditions.COLUMNS`; see
            :func:`tmhp.standard_conditions.operating_range`.
        """
        return _operating_range(self, "air_to_water", conditions, sink_offset_K=sink_offset_K)
