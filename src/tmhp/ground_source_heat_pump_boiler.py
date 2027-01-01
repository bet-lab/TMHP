"""Integrated System Model: Ground Source Heat Pump Boiler (GSHPB).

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
   - **Evaporator:** Coupled to a borehole heat exchanger (BHE) fluid loop, acting as
     a secondary heat exchanger to absorb heat from the circulating ground fluid.
5. **Thermal Storage Tank:**
   Modeled with lumped-capacitance and DHW mixing logic by default
   (``tank_model="lumped"``). ``"stratified"`` and ``"hybrid"`` resolve the
   tank in nodes; the condenser is then a coil that heats only the nodes
   colder than the refrigerant, and the cycle condenses at the temperature
   that coil needs.
6. **Ground Source Heat Exchanger (Borefield):**
   A dynamic multi-borehole simulation using pygfunction-based g-functions. It tracks
   the transient thermal response of the ground, enabling robust modeling of long-term
   ground temperature drift due to continuous heat extraction.

At each time step the model finds the minimum-power operating point via 1D Brent
optimization over the evaporator approach temperature difference, while the
condenser temperature is solved analytically.

.. note::
   See the project paper for the underlying refrigerant-cycle theory and the
   pygfunction-based borehole heat-exchanger model used here.
"""

from __future__ import annotations

import functools
import math
from collections.abc import Callable, Iterable, Mapping
from typing import TYPE_CHECKING, Any, Literal

import numpy as np
import pandas as pd
from tqdm import tqdm

from . import calc_util as cu
from ._boiler_results import (
    complete_capacity_keys,
    fill_missing,
    mixed_water_exergy,
    report_condenser_dew_point,
    step_request,
)
from ._deprecated_arguments import resolve_arguments_without_effect, warn_deprecated_arguments, with_stored_values
from ._model_lock import serialized, state_between_solves
from ._operating_stop import (
    FOUND_REASONS,
    SEARCHED_REASONS,
    STOP_REASON_OF_LIMIT,
    OperatingStop,
    cools_short_of,
    extrapolated_stop,
    limit_behind,
)
from ._source_boiler import (
    APPROACH_MIN_K,
    BOREHOLE_DEPTH_DEFAULT_M,
    approach_bracket,
    close_source_temperature,
    close_tank_hx,
    default_borehole_grid,
    default_pump_power,
    default_source_flow_lpm,
    rated_circulation_flow,
    rated_source_heat,
    solved_point,
    source_carries_cycle,
    warn_if_field_overloaded,
    warn_if_laminar,
    warn_if_setpoint_unreachable,
)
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
    cycle_superheat,
    evaporator_approach_min,
    liquid_subcooling,
    spare_evaporator_area,
)
from ._tank_solve import solve_lumped_tank
from ._validation import validate_ctor, validate_dynamic, validate_steady
from .borehole_capacity import configure_borehole_dynamics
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
    CONTROL_REDUCE_DUTY,
    CONTROL_STOP,
    PR_CYCLE_MAX_SINGLE_STAGE,
    RATED_SPEED_SEARCH_MAX,
    check_pr_envelope,
    condensing_stretch,
    condensing_tank_cutout,
    condensing_tank_reach,
    envelope_checked,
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
from .default_inputs import LIQUID_SOURCE_EVAPORATING_STRATUM
from .dhw import dhw_service_columns, warn_if_dhw_unmet
from .dynamic_context import (
    REDUCED_DUTY_FRACTION_KEY,
    REDUCED_DUTY_WITHHELD_KEY,
    STOP_BOILING_LIMIT,
    STOP_CONDENSING_LIMIT,
    T_WATER_BOIL_C,
    TANK_LEVEL_MIN,
    ControlState,
    CycleSolveOutcome,
    InStepRun,
    SourceTrial,
    StepContext,
    check_hp_schedule_active,
    delivered_tank_heat,
    determine_heat_source_on_off,
    determine_tank_refill_flow,
    in_step_stop_reason,
    match_run_time,
    resolve_step_operation,
    scale_running_rates,
    step_hp_result,
    stopped_for,
    tank_mass_energy_residual,
    tank_step_flows,
    unphysical_cycle_detail,
    warn_if_tank_boiling,
)
from .enex_functions import (
    calc_mixing_valve_flows,
    calc_mixing_valve_temp,
)
from .g_function import precompute_gfunction
from .ground_coupling import (
    AggregateGFunctionCoupler,
    GroundCoupler,
    physical_wall_rise,
    reset_ground_coupler,
    run_window_preview,
)
from .ground_flow_control import (
    close_ground_temperature,
    select_ground_flow,
    solve_ground_approach,
    solved_ground_point,
)
from .ground_loop import (
    calc_borefield_linear_load,
    calc_borehole_count,
    calc_total_borehole_length,
    configure_ground_flow,
    ground_flow_state,
    ground_hx_UA,
    ground_result_diagnostics,
    resolve_ground_flow_rates,
)
from .heat_exchanger import (
    calc_phase_change_hx_effectiveness,
    calc_tank_hx_conductance,
    tank_hx_input,
    tank_hx_rating_side,
)
from .heat_transfer import calc_simple_tank_UA
from .hybrid_tank import HybridStratifiedTank
from .min_capacity import MIN_CAPACITY_KEY, is_below_min_capacity, steady_min_capacity, steady_part_load
from .operating_limits import dynamic_notice, note_refusal, steady_notice
from .pump import resolve_aux_pressure_drop
from .reference_state import ExchangerInput, HXSide, RatingCondition, ReferenceStateMixin
from .refrigerant import (
    calc_ref_state,
    calc_ref_state_without_discharge,
    props_si,
    reportable_state,
    with_discharge_state,
)
from .source_fluid import (
    GROUND_LOOP_DESIGN_INLET_C,
    GROUND_LOOP_FLUID_DEFAULT,
    SOURCE_FLUID_FREEZING,
    SourceFluid,
    freeze_violation,
    limit_duty_to_source_freeze,
    resolve_source_fluid,
    source_freeze_limited,
    warn_if_loop_modelled_as_water,
)
from .standard_conditions import StandardCondition
from .standard_conditions import operating_range as _operating_range
from .stratified_tank import StratifiedTank
from .thermodynamics import calc_exergy_flow

if TYPE_CHECKING:
    from .dynamic_context import Subsystem

#: Multi-node tank backends of ``tank_model`` (``"lumped"`` is the single node).
NODAL_TANK_MODELS: tuple[str, ...] = ("stratified", "hybrid")

#: The mixing valve of a multi-node tank is set on the water that leaves the
#: top during the step; the draw flow is iterated until that temperature moves
#: by less than this [K], at most :data:`NODAL_DRAW_ITERATIONS` times.
NODAL_DRAW_TOL_K: float = 1.0e-3
NODAL_DRAW_ITERATIONS: int = 6

#: The condensing level of a multi-node tank's coil is averaged over the run
#: (:meth:`GroundSourceHeatPumpBoiler._coil_run_levels`) by Simpson's rule on
#: this many equal intervals of the run (even), each sample a trial tank step.
NODAL_RUN_INTERVALS: int = 2

#: The hold at the envelope stop never delivers more than the nameplate duty
#: at any moment: the heat it needs is read on this many equal parts of the
#: hold (:meth:`GroundSourceHeatPumpBoiler._envelope_stop`), and from the
#: first part that needs more the compressor runs flat out.
NODAL_HOLD_INTERVALS: int = 8

#: Result key of a multi-node tank's step: the highest condensing temperature
#: (bubble point) the step's run reached [°C]. ``T_ref_cond_sat_l [°C]`` is
#: the run's mean, which the step's power belongs to.
COIL_PEAK_KEY: str = "T_ref_cond_sat_l_peak [°C]"

#: Share of the step's condenser heat below which a multi-node tank that could
#: not take it counts as having taken none (the compressor did not run).
NODAL_MIN_RUN_SHARE: float = 1.0e-6

#: A multi-node tank's coil water counts as at its envelope stop when its
#: condensing level is within this of the limit [K]
#: (:meth:`GroundSourceHeatPumpBoiler._envelope_stop`).
ENVELOPE_STOP_TOL_K: float = 1.0e-3

#: Run time [s] to which the trial tank steps resolve when the water around a
#: multi-node tank's coil reaches the envelope stop (0.1 s at 8 kW is 0.8 kJ).
ENVELOPE_STOP_TIME_TOL_S: float = 0.1

#: A multi-node tank's coil that reaches its envelope stop with the mean
#: temperature within this of the upper set point [K] has satisfied the
#: thermostat: the call ends there and the hysteresis decides the next start
#: (:meth:`GroundSourceHeatPumpBoiler._setpoint_at_coil_stop`). The two
#: coincide whenever the set point is the envelope's own (a requested set
#: point above the envelope stop is capped at it) and the coil spans the
#: tank; far below a thermostat's differential.
NODAL_SETPOINT_TIE_K: float = 0.5

#: Times a multi-node tank's step is resolved, at most, for one run time of the
#: ground when the discharge or the pressure-ratio limit ends its run: how the
#: coil's water gets to the stop is found for a duty, and the step has to
#: deliver it (:meth:`GroundSourceHeatPumpBoiler._resolve_nodal_step`).
NODAL_STOP_PASSES: int = 8
#: ... and how closely that duty has to be the step's. It sets how long the coil's water takes to the stop, not what
#: the run delivers. The largest duty inside the envelope is itself found to about 1 % (a step of the reduction).
NODAL_STOP_DUTY_RTOL: float = 0.02


class GroundSourceHeatPumpBoiler(ReferenceStateMixin, CompressorMapPlotMixin):
    """Ground source heat pump boiler with BHE and lumped-tank model.

    The refrigerant cycle is resolved via CoolProp with user-specified
    superheat / subcool margins. An optimizer minimises total cycle
    electrical input subject to NTU-based evaporator constraints and
    analytical condenser temperature relations.

    ``hp_capacity`` and ``ref`` are enough to build a machine; the sizes left
    as ``None`` follow the capacity (:mod:`tmhp._source_boiler`), so the rated
    cycle is the same at every capacity:

    - ``LMTD_tank_hx_rated`` (4.0 K): a plate condenser at the rated
      circulation flow ``m_dot_w_rated = hp_capacity / (c_w dT_w_rated)`` (5 K
      rise), the tank water entering it, ``UA_tank_hx = hp_capacity /
      LMTD_tank_hx_rated`` (:func:`tmhp.default_inputs.estimate_rated_LMTD`,
      #311);
    - ``LMTD_ground_rated`` (6.5 K): the brine-to-refrigerant evaporator at the
      rated loop flow, ``UA_ground = hp_capacity / LMTD_ground_rated`` (both
      recorded in ``default_input_estimates``; giving ``UA_tank_hx`` or
      ``UA_ground`` instead is deprecated);
    - source-loop flow ``ground_flow_ref_lpm = 0.75 * hp_capacity / (rho c * 3 K)``
      (3.84 L/min per kW of the default glycol, 3.58 of water);
    - ``E_pmp = 75 W/ton * hp_capacity`` (21.3 W per kW, ASHRAE pumping grade B
      upper bound; used when ``hydraulic_pump`` is off);
    - ``N_1``, ``N_2``, ``H_b``: with none given, 200 m boreholes on a
      near-square grid, as many as keep the rated source-side heat
      (``0.75 * hp_capacity``) at or below 50 W/m (one borehole at 8 kW).

    A value the caller gives is used as given. ``UserWarning`` is raised for a
    caller's field above 80 W/m, for a laminar default flow in the U-tubes, and
    for an upper tank set point whose condensing temperature
    (``T_tank_w_upper_bound + hp_capacity / K_tank_hx``) is at or above the
    refrigerant's critical temperature.

    In every running result the evaporator approach is at least
    ``dT_superheat + dT_hx_min`` and the suction superheat is
    ``dT_superheat``, or less where the discharge-temperature control
    (``x_suction_min`` below 1) lowers it; on a compressor speed bound the
    tank heat exchanger is closed on the heat actually delivered (``dT_ref_tank [K]``,
    ``tank_hx_residual [W]``); and each dynamic step's cycle is solved against
    the ground fluid of that same step.

    ``source_fluid`` names the liquid of the ground loop
    (:mod:`tmhp.source_fluid`): 25 % ethylene glycol by default
    (``"MEG-25%"``, freezing at -11.0 °C), or ``"water"``, another mixture
    such as ``"MPG-30%"``, or a :class:`~tmhp.source_fluid.SourceFluid`. The
    loop liquid is never colder than its operating limit, the freezing point
    plus 3 K (-8.0 °C for the default, 3 °C for water): a duty that would
    chill it further is reduced to a smaller one that does not, found by a
    search that need not reach the largest (``capacity_binding ==
    "source_fluid_freezing"``), and when the search finds none the compressor
    stays off with ``failure_reason == "source_fluid_freezing"``.
    The EN 14511 brine point B0 (liquid in at 0 °C, out at -3 °C) runs on
    the default; a loop filled with water does not.

    **A request without an operating point.** ``analyze_steady`` searches
    each request for an operating point that delivers it exactly; there is
    no minimum output set beforehand. Where the compressor at ``rps_min``
    delivers more than the request at every point tried, the unit is off:
    the off row with ``failure_reason == "compressor_min_speed"``,
    ``capacity_clamped == "min"``, ``Q_ref_tank [W]`` zero against
    ``Q_request [W]``, and the least of those deliveries in ``Q_min [W]``, a
    diagnostic (:mod:`tmhp.min_capacity`). In a dynamic run the
    tank thermostat switches the compressor, which runs at ``hp_capacity``
    (or the duty a limit leaves) for ``runtime_fraction [-]`` of a step; that
    control is not part of this rule.

    **Borehole dynamics.** ``borehole_dynamics=None`` (default) adds the heat
    capacity of fluid, pipe and grout and the fluid transit through the
    U-tube to the ground response, from the geometry and properties already
    given (:mod:`tmhp.borehole_capacity`): the fluid no longer moves by
    ``q' R_b`` (3 to 5 K) the instant the compressor starts or stops. It is
    used wherever the model can use it; with ``variable_Rb``, a variable
    ground flow, a ``ground_coupler`` of the caller's, a flow too low for the
    loop to be calibrated to ``R_b`` or a cross-section that cannot be mapped,
    the model keeps the steady borehole.
    ``model.borehole_dynamics`` (``"transit"`` or ``"off"``) and
    ``model.borehole_dynamics_note`` say which and why. ``True`` raises
    instead of falling back; ``False`` is the steady borehole (a resistance
    without heat capacity), with the results the model gave before this
    default. ``T_bhe [°C]`` is the physical borehole wall in both.

    **Charging at the condensing limit.** ``condensing_limit_control`` says
    what a dynamic run does where the nameplate duty condenses on
    ``T_cond_max`` (the tank at ``T_cond_max`` less ``hp_capacity /
    K_tank_hx``). ``"reduce_duty"``, the default of a lumped tank, is an
    inverter unit: the compressor slows down and keeps charging at the largest
    duty inside the limit, ``K_tank_hx (T_reach - T)``, which is the duty
    ``analyze_steady`` reports there, down to the smallest duty it runs at
    continuously. ``"stop"``, the default of a multi-node tank, ends the
    charge there and caps the set points at it: a fixed-speed unit, or a
    controller that stops on its high-pressure protection.

    With reduced duty the tank's first-order approach to the limit is solved
    inside each step (:func:`tmhp.dynamic_context.resolve_step_operation`,
    which also says how far the result is independent of the step); rows carry
    ``reduced_duty_fraction [-]``. That covers the steps in which the
    condensing limit governs the whole stretch down to the smallest duty,
    checked with three cycles against the ground as the step finds it
    (:func:`tmhp.compressor_envelope.condensing_stretch`). Where another limit
    governs on it (the ground loop's freezing limit), reduced-duty charging is
    withheld: the step is solved exactly as ``"stop"`` solves it, and
    ``reduced_duty_withheld`` names what withheld it. The set points are
    capped where the smallest continuous duty meets the limit, evaluated with
    the fluid from the ground at ``Ts`` (``charge_limit_reference_C``); each
    step applies the limit of its own source. If the reduced duty is withheld
    with that fluid, they are capped where ``"stop"`` caps them, and the unit
    charges as with ``"stop"``. ``analyze_steady`` is the same
    with either value. Reduced duty is the lumped tank's only: a multi-node
    tank (``tank_model="stratified"`` / ``"hybrid"``) holds the water around
    its coil at the coil's own cut-out, and ``"reduce_duty"`` is refused there.
    """

    # Heat and power rates of the running cycle; a step reports them
    # multiplied by the fraction of the step the compressor ran. Ground-loop
    # flows stay at their running values (an off step reports the nominal
    # loop flow too).
    _RUNTIME_SCALED_KEYS: tuple[str, ...] = (
        "E_cmp [W]",
        "Q_cmp_loss [W]",
        "E_cmp_plus_pmp [W]",
        "E_pmp [W]",
        "E_tot [W]",
        "Q_bhe [W]",
        "Q_ref_ground [W]",
        "Q_ref_tank [W]",
        "m_dot_ref [kg/s]",
    )
    _RATING_FAMILY = "GSHPB"
    _RATING_DEFAULT_MODE = "heating"
    # Solar scenarios install their own subsystem after this constructor runs,
    # outside _subsystems. They declare the tank restriction on the class.
    _REQUIRES_LUMPED_TANK = False

    #: A copy or a pickle waits for the end of a solve (tmhp._model_lock).
    __getstate__ = state_between_solves

    def __init__(
        self,
        # 1. Refrigerant / cycle / compressor
        ref: str = "R290",
        V_cmp_ref: float | None = None,
        # 2. Heat exchanger UA
        UA_tank_hx: float | None = None,
        UA_ground: float | None = None,
        # 3. Tank / control / load
        T0: float | None = None,
        Ts: float = 16.0,
        T_tank_w_upper_bound: float = 65.0,
        T_tank_w_lower_bound: float = 55.0,
        T_mix_w_out: float = 40.0,
        T_tank_w_in: float = 15.0,
        hp_capacity: float = 8000.0,
        dV_mix_w_out_max: float | None = None,
        # Tank / insulation
        r0: float = 0.2,
        H: float = 0.8,
        x_shell: float = 0.01,
        x_ins: float = 0.05,
        k_shell: float = 25,
        k_ins: float = 0.03,
        h_o: float = 15,
        # Tank model: "lumped" (single node, default), "stratified" (multi-node
        # finite volume) or "hybrid" (multi-node with a tracked thermocline).
        tank_model: str = "lumped",
        n_tank_nodes: int = 10,
        condenser_node: int | None = None,
        # 4. Borehole heat exchanger (Field + Params)
        N_1: int | None = None,
        N_2: int | None = None,
        B: float = 6.0,
        D_b: float = 0,
        H_b: float | None = None,
        r_b: float = 0.08,
        R_b: float | None = None,
        k_g: float = 1.5,
        k_p: float = 0.4,
        r_out: float = 0.016,
        r_in: float = 0.013,
        D_s: float = 0.025,
        dV_b_f_lpm: float | None = None,  # deprecated alias for ground_flow_ref_lpm
        k_s: float = 2.0,
        c_s: float = 800,
        rho_s: float = 2000,
        E_pmp: float | None = None,
        # 6. Superheat / subcool
        dT_superheat: float = 5.0,
        dT_subcool: float = 3.0,
        # 7. Tank fluid limits
        tank_always_full: bool = True,
        prevent_simultaneous_flow: bool = False,
        tank_level_lower_bound: float = 0.5,
        tank_level_upper_bound: float = 1.0,
        dV_tank_w_in_refill: float = 0.001,
        # 8. Operation Schedule
        hp_on_schedule: list[tuple[float, float]] | None = None,
        min_on_time_s: float = 0.0,
        min_off_time_s: float = 0.0,
        # 9. Subsystems
        stc: Subsystem | None = None,
        pv: Subsystem | None = None,
        uv: Subsystem | None = None,
        # 10. Simulation scope (for precomputing g-functions)
        t_max_s: float = 8760 * 3600,
        dt_s: float = 3600,
        boundary_condition: str = "uniform_temperature",
        # Ground response backend (dependency inversion). None: the field-average
        # g-function. Inject a richer coupler (e.g. geolink's resolved
        # multi-borehole network) to replace it with full borehole-to-borehole
        # superposition.
        ground_coupler: GroundCoupler | None = None,
        T_sur: float = 20.0,
        dT_hx_min: float = 0.5,
        # Compressor pressure-ratio envelope (PR = P_cond / P_evap); the
        # ceiling is the single-stage scroll limit (see compressor_envelope).
        PR_cycle_min: float = 1.5,
        PR_cycle_max: float = PR_CYCLE_MAX_SINGLE_STAGE,
        # Compressor speed bounds [rev/s]; rps_max=None -> default_rps_max(rps_rated)
        rps_min: float = 15.0,
        rps_max: float | None = None,
        *,
        # Rating-point LMTD of each heat exchanger [K]; its conductance is
        # UA = hp_capacity / LMTD (#311). None: the default of
        # tmhp.default_inputs.estimate_rated_LMTD. Giving UA_tank_hx /
        # UA_ground (positional above) instead is deprecated.
        LMTD_tank_hx_rated: float | None = None,
        LMTD_ground_rated: float | None = None,
        compressor_scale: CompressorMapScale | None = None,
        rps_rated: float | None = None,
        T_dis_max: float | Literal["auto"] | None = "auto",
        x_suction_min: float | Literal["auto"] | None = 1.0,
        T_cond_max: float | Literal["auto"] | None = "auto",
        # Borehole heat capacity and fluid transit: None = on where the model
        # can use them, True = required, False = steady borehole. Keyword-only:
        # the positional order of the arguments above is unchanged.
        borehole_dynamics: bool | None = None,
        # Older names (deprecated):
        refrigerant: str | None = None,
        V_disp_cmp: float | None = None,
        UA_tank: float | None = None,  # deprecated alias for UA_tank_hx
        UA_cond_design: float | None = None,
        UA_evap_design: float | None = None,
        # Ground-loop flow, pump and conductance options
        ground_flow_ref_lpm: float | None = None,
        ground_flow_constant_lpm: float | None = None,
        ground_flow_min_lpm: float | None = None,
        ground_flow_max_lpm: float | None = None,
        ground_flow_control: str = "constant",
        variable_ground_flow: bool = False,
        variable_ground_hx_UA: bool = False,
        variable_Rb: bool = False,
        hydraulic_pump: bool = False,
        pump_efficiency: float = 0.6,
        pump_map: Mapping[str, Any] | None = None,
        pipe_inner_diameter: float | None = None,
        pipe_roughness: float = 1e-6,
        dp_common: float | None = None,  # deprecated, taken as dp_aux_ref
        dp_aux_ref: float = 0.0,
        dp_aux_exponent: float = 2.0,
        ground_flow_min_ratio: float | None = None,  # deprecated, give ground_flow_min_lpm
        ground_flow_max_ratio: float | None = None,  # deprecated, give ground_flow_max_lpm
        m_dot_ref_rated: float | None = None,
        rated_condition: Mapping[str, Any] | RatingCondition | None = None,
        # Tank heat exchanger: an external plate condenser fed with tank water
        # by a circulation pump. dT_w_rated [K] is the water temperature rise
        # across it at hp_capacity (EN 14511 30/35 degC rating), m_dot_w_rated
        # [kg/s] the circulation flow (None: hp_capacity / (c_w dT_w_rated);
        # 0.0: no flow, a coil working against the tank temperature, whose
        # LMTD_tank_hx_rated must then be given).
        dT_w_rated: float = 5.0,
        m_dot_w_rated: float | None = None,
        ground_hx_fluid_fraction: float = 0.5,
        ground_hx_refrigerant_fraction: float = 0.3,
        ground_hx_constant_fraction: float = 0.2,
        ground_hx_fluid_exponent: float = 0.8,
        ground_hx_refrigerant_exponent: float = 0.8,
        source_fluid: str | SourceFluid | None = None,
        # What a dynamic run does where the nameplate duty meets the condensing
        # limit: "reduce_duty" (an inverter: the compressor slows down and keeps
        # charging; None: this one with a lumped tank) or "stop" (the charge ends
        # there; None: this one with a multi-node tank). See the class docstring.
        condensing_limit_control: str | None = None,
    ) -> None:
        """Set up a ground-source heat pump boiler: its refrigerant cycle, ground loop, borefield, tank and controls.

        Every argument has a default, so ``GroundSourceHeatPumpBoiler()`` is an 8 kW R290 machine on one 200 m borehole.
        An argument left as None is derived as its entry says; the values estimated from equipment data are recorded in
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
            Nameplate capacity: the heating duty to the tank water at the rating condition (``rated_condition``,
            B0/W55 by default), at which ``rps_rated`` is solved. It sizes the defaults of ``V_cmp_ref``,
            ``m_dot_w_rated``, ``UA_tank_hx``, ``UA_ground`` and ``E_pmp``, and through the rated source-side heat
            ``0.75 hp_capacity`` those of ``ground_flow_ref_lpm`` and the borefield (``N_1``, ``N_2``). A dynamic run
            charges the tank at this duty, or at the smaller duty an operating limit leaves.
        compressor_scale
            Scaling of the compressor maps, a :class:`~tmhp.compressor_efficiency.CompressorMapScale`. The maps
            (volumetric efficiency ``eta_v``, overall efficiency ``eta_ov`` and heat-loss share ``f_loss``) are
            fitted to one measured 46 cm³ R290 scroll; a scale matches them to another machine, and
            :func:`tmhp.calibrate_compressor` fits one to a catalogue. None: the maps as they are. Anything else, a
            subclass of CompressorMapScale included, raises TypeError.
        rps_min [rev/s]
            Lowest compressor speed of every solve, the solve of the rated speed included. Give it positive and
            below ``rps_max`` (below 150 when ``rps_max`` is None); otherwise ValueError. A steady request smaller than
            what the compressor delivers at this speed leaves the unit off
            (``failure_reason == "compressor_min_speed"``); a dynamic run meets smaller loads by switching the
            compressor on and off.
        rps_max [rev/s]
            Highest compressor speed. None: ``max(120, 1.5 rps_rated)``, set once ``rps_rated`` is known; the rated
            speed itself is then searched up to 150. A given value also bounds the search for the rated speed. A steady
            request that needs more is delivered short or leaves the unit off, as the introduction says. With the
            coupled ground-flow solver (see ``ground_flow_control``), or a ``ground_flow_lpm`` given to
            ``analyze_steady``, it leaves the unit off instead, with ``failure_reason == "compressor_max_speed"`` or the
            reason of a heat exchanger that fails first, such as ``"ground_hx_capacity_insufficient"``.
        rps_rated [rev/s]
            Compressor speed of the reference state, at which the machine delivers ``hp_capacity`` at the rating
            condition. None: solved there between ``rps_min`` and ``rps_max``; a capacity that no speed in that
            range delivers, or a rating point that condenses above ``T_cond_max``, raises ``ReferenceStateError``.
            A given value is used as given. It sets the default ``rps_max`` and is the denominator of the reported
            speed ratio ``n_star [-]``.
        m_dot_ref_rated [kg/s]
            Refrigerant mass flow of the reference state, the refrigerant flow at which ``variable_ground_hx_UA``
            states ``UA_ground``. None: the mass flow of the state that delivers ``hp_capacity`` at the rating
            condition, solved even when ``rps_rated`` is given (that solve does not use the given speed); with
            ``rps_rated`` given, a state that cannot be solved leaves it None and issues a RuntimeWarning. With both
            given, nothing is solved and ``reference_state`` is None.
        rated_condition
            Rating condition of the reference state. None: the model's standard point, EN 14511-2 B0/W55 (loop
            liquid entering the ground-loop evaporator at 0 °C at ``ground_flow_ref_lpm``, water leaving the tank
            heat exchanger at 55 °C). A mapping with any of the keys ``mode``, ``source_T_C``, ``load_T_C`` and
            ``standard`` changes that point (other keys raise ValueError, and a changed temperature without
            ``standard`` is named "user-specified rating condition"); a
            :class:`~tmhp.reference_state.RatingCondition` is used as given, its heat-exchanger sides included and
            its mode not checked. ``"heating"`` is the only mode a mapping accepts; another raises ValueError.

        Operating limits
        ----------------
        PR_cycle_min
            Lowest compressor pressure ratio, condensing over evaporating pressure. A cycle below it is raised onto
            it: the condensing pressure becomes ``PR_cycle_min`` times the evaporating pressure. Must be at least 1
            and below ``PR_cycle_max``.
        PR_cycle_max
            Highest compressor pressure ratio; the default is the limit of a single-stage scroll. A cycle above it has
            no operating point; a request that needs one is delivered short or leaves the unit off, as the introduction
            says (``failure_reason == "pr_above_max"`` when this limit leaves it off). With the coupled ground-flow
            solver, or a ``ground_flow_lpm`` given to ``analyze_steady``, such a request leaves the unit off instead:
            ``failure_reason == "pressure_ratio_limit"`` when no ground-side approach tried gives a cycle inside it, and
            another reason, such as ``"ground_hx_capacity_insufficient"``, when some do but none delivers the request.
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
            smallest duty meets the limit with the loop liquid entering at ``Ts`` (``charge_limit_reference_C``), or,
            where another limit withholds the reduced duty there or the search finds no continuous duty below
            ``hp_capacity`` there at the tank temperature of ``"stop"``, to that temperature; each step applies the
            limit of its own source. Where another limit
            governs that stretch (the ground loop's freezing limit) or no cycle runs on it, a step is solved as with
            ``"stop"`` and ``reduced_duty_withheld`` names why. It needs ``tank_model="lumped"`` (ValueError
            otherwise). ``"stop"``: the charge ends where ``hp_capacity`` meets the limit, and an upper set point
            above that tank temperature is lowered to it; a multi-node tank stops where the water around the coil
            gets there and holds that water there while the thermostat calls. None: ``"reduce_duty"`` with
            ``tank_model="lumped"``, ``"stop"`` with a multi-node tank. A lowered set point comes with an
            :class:`~tmhp.operating_limits.OperatingLimitWarning`, and the values asked for stay in
            ``T_tank_w_setpoints_requested``. ``analyze_steady`` is the same with either value. Any other value
            raises ValueError.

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
            ``m_dot_w_rated`` is 0: None then raises ValueError. Must be positive and finite. A multi-node tank places
            ``K_tank_hx`` in its nodes (``condenser_node``).
        dT_w_rated [K]
            Water temperature rise across the tank heat exchanger at ``hp_capacity``, used only for the default
            ``m_dot_w_rated``.
        m_dot_w_rated [kg/s]
            Water flow through the tank heat exchanger (the circulation flow) at which ``UA_tank_hx`` is stated and
            with which the model runs, in ``analyze_steady``, in a dynamic run and at the rating condition. None:
            ``hp_capacity / (c_w dT_w_rated)``. 0: no circulating water, a coil in or around the tank whose
            ``UA_tank_hx`` works against the tank temperature.
        LMTD_ground_rated [K]
            Rating-point LMTD of the ground-loop evaporator (loop liquid to refrigerant) at ``ground_flow_ref_lpm``. Its
            conductance is ``UA_ground = hp_capacity / LMTD_ground_rated`` [W/K]. The LMTD is the nameplate divided by
            the conductance, so it is the exchanger's log-mean temperature difference at the rating point only where the
            exchanger carries the nameplate there. The evaporator absorbs the nameplate less the compressor work, so its
            LMTD at the rating point is smaller than this value by that ratio. None: 6.5 K
            (:func:`tmhp.default_inputs.estimate_rated_LMTD`), recorded in ``default_input_estimates``. Must be positive
            and finite.
        variable_ground_hx_UA
            True scales the ground-loop evaporator's conductance with both flows through it,
            ``UA = UA_ground / (f_fluid (V / V_rated)^-n_fluid + f_ref (m_ref / m_ref_rated)^-n_ref + f_const)``,
            with ``V`` the ground-loop flow, ``V_rated`` the flow ``ground_flow_ref_lpm``, ``m_ref`` the refrigerant
            mass flow, ``m_ref_rated`` the flow ``m_dot_ref_rated`` and the fractions and exponents the
            ``ground_hx_*`` arguments. It needs ``m_dot_ref_rated``, given or derived (ValueError otherwise), and
            makes the model use the coupled ground-flow solver (``ground_flow_control``). False keeps ``UA_ground``
            at every flow.
        ground_hx_fluid_fraction
            Share of the rated ground heat-exchanger resistance on the loop-liquid side (``f_fluid`` of
            ``variable_ground_hx_UA``), in [0, 1]. The three fractions must sum to 1 (ValueError otherwise), which
            is checked even when ``variable_ground_hx_UA`` is False.
        ground_hx_refrigerant_fraction
            Share of the rated ground heat-exchanger resistance on the refrigerant side (``f_ref``), in [0, 1].
        ground_hx_constant_fraction
            Share of the rated ground heat-exchanger resistance that changes with neither flow (``f_const``), in
            [0, 1].
        ground_hx_fluid_exponent
            Exponent of the loop-liquid flow ratio (``n_fluid`` of ``variable_ground_hx_UA``). Must be positive.
        ground_hx_refrigerant_exponent
            Exponent of the refrigerant mass-flow ratio (``n_ref`` of ``variable_ground_hx_UA``). Must be positive.

        Ground loop
        -----------
        source_fluid
            Liquid of the ground loop: ``"water"``; an antifreeze mixture by mass ``"<base>-<percent>%"`` with base
            ``MEG`` (ethylene glycol), ``MPG`` (propylene glycol) or ``ethanol`` and 5 to 60 %, whose freezing point
            and properties CoolProp gives at 0 °C; or a :class:`~tmhp.source_fluid.SourceFluid`. None:
            ``"MEG-25%"``, which freezes at -11.0 °C. Anything else raises ValueError. Its density, heat capacity,
            viscosity and conductivity enter the source-side heat balance, the defaults of ``ground_flow_ref_lpm``
            and ``UA_ground``, the laminar-flow check and the computed ``R_b``. The loop liquid is kept at or above
            its operating limit (the freezing point plus 3 K unless a ``SourceFluid`` sets its own): a heating duty
            that would cool it further is reduced (``capacity_binding == "source_fluid_freezing"``), and with no
            such duty the unit is off (``failure_reason == "source_fluid_freezing"``). The pump pressure loss,
            ``variable_Rb``, the loop-temperature closure of the coupled ground-flow solver and the dynamic borehole
            use the properties of water; a fluid other than water chosen explicitly with one of the first three
            issues a UserWarning.
        ground_flow_ref_lpm [L/min]
            Ground-loop flow of the whole field at the rated point, shared equally by the parallel boreholes.
            ``UA_ground``, the computed ``R_b``, ``dp_aux_ref`` and the source side of the rating condition are
            stated at this flow, the variable conductance and the auxiliary pressure loss scale with the flow
            divided by it, and the other ``ground_flow_*_lpm`` default from it. None:
            ``0.75 hp_capacity / (rho c_p 3 K)`` with the density and heat capacity of ``source_fluid``, the flow at
            which the rated source-side heat changes the loop temperature by 3 K. This default issues a UserWarning
            when its U-tube flow is laminar (Reynolds number below 2300, with the viscosity of ``source_fluid`` at
            0 °C and the bore ``2 r_in``); a given flow is not checked.
        ground_flow_constant_lpm [L/min]
            Ground-loop flow of the whole field under ``ground_flow_control="constant"``. None:
            ``ground_flow_ref_lpm``. It must lie within ``[ground_flow_min_lpm, ground_flow_max_lpm]`` (ValueError
            otherwise). A value other than ``ground_flow_ref_lpm`` makes the model use the coupled ground-flow
            solver. The dynamic borehole is built for this flow.
        ground_flow_min_lpm [L/min]
            Lowest ground-loop flow of the whole field the flow control may choose, and the lowest flow
            ``analyze_steady(ground_flow_lpm=...)`` accepts. None: ``0.2 ground_flow_ref_lpm``. Require it
            positive and below ``ground_flow_max_lpm``.
        ground_flow_max_lpm [L/min]
            Highest ground-loop flow of the whole field the flow control may choose, and the highest flow
            ``analyze_steady(ground_flow_lpm=...)`` accepts. None: ``1.2 ground_flow_ref_lpm``.
        ground_flow_control
            How the ground-loop flow is chosen at each operating point. ``"constant"``: ``ground_flow_constant_lpm``.
            ``"optimal_power"``: the flow within ``[ground_flow_min_lpm, ground_flow_max_lpm]`` that minimises the
            total electric input ``E_tot``; nine evenly spaced flows are tried, with ``ground_flow_ref_lpm`` and
            ``ground_flow_constant_lpm`` where they lie in that range, then a bounded minimisation refines the best,
            and the hydraulic pump model is on. Under either value, a flow given to ``analyze_steady``
            (``ground_flow_lpm`` or ``ground_flow_ratio``) is used as given. Any other string raises ValueError,
            whatever ``variable_ground_flow`` says. ``"optimal_power"``, ``variable_ground_hx_UA``,
            ``variable_Rb``, the hydraulic pump model and a ``ground_flow_constant_lpm`` other than
            ``ground_flow_ref_lpm`` each make every operating point solve the loop flow, the pump power and the loop
            temperatures together (the coupled ground-flow solver).
        variable_ground_flow
            True selects ``ground_flow_control="optimal_power"`` whatever valid value ``ground_flow_control`` has;
            an invalid one still raises ValueError. False leaves the choice to ``ground_flow_control``.
        E_pmp [W]
            Electric power of the ground-loop pump while the compressor runs; the pump is off with the unit. It is
            counted in ``E_tot``, and its heat warms the loop liquid by ``E_pmp / (m_dot c_p)`` before it reaches
            the heat pump. With the hydraulic pump model on (``hydraulic_pump``) the power comes from the pressure
            loss instead and this value is not used. None: 75 W per ton of ``hp_capacity`` (21.3 W per kW, ASHRAE
            pumping grade B). Must not be negative.
        hydraulic_pump
            True computes the pump power from the loop pressure loss, ``E_pmp = dp V / pump_efficiency`` (or from
            ``pump_map``), instead of using the fixed ``E_pmp``. ``dp`` is the Darcy-Weisbach loss of one U-tube
            branch of length ``2 H_b`` (water properties, ``pipe_inner_diameter``, ``pipe_roughness``) plus
            ``dp_aux_ref (V / V_rated)^dp_aux_exponent``, with ``V_rated`` the flow ``ground_flow_ref_lpm``.
            ``pump_map``, ``ground_flow_control="optimal_power"`` and ``dp_aux_ref > 0`` switch the model on
            whatever this says. True makes the model use the coupled ground-flow solver.
        pump_efficiency
            Overall efficiency of the ground-loop pump (electric input to hydraulic power) in the hydraulic pump
            model without ``pump_map``, in (0, 1].
        pump_map
            Catalogue fit of the ground-loop pump: a mapping with ``head_coefficients`` (six, head in m over
            ``[s**2, q s, q**2, q**3 / s, s, 1]``), ``power_coefficients`` (seven, electric input in W over
            ``[1, s, s**2, s**3, q s**2, q**2 s, q**3]``), ``speed_min``, ``speed_max``,
            ``flow_per_speed_min_m3_h`` and ``flow_per_speed_max_m3_h``, with ``q`` the flow in m³/h and ``s`` the
            speed fraction. When given, the hydraulic pump model is on and the pump power is read from the map at
            the speed that delivers the loop pressure loss at the loop flow, without extrapolating past its domain.
            At construction a map without one of these keys raises KeyError, and one with the wrong number of
            coefficients, a value that is not finite or bounds that are not positive and ordered raises ValueError.
        pipe_inner_diameter [m]
            Inner diameter of the U-tube pipe in the pump pressure loss. None: ``2 r_in``; a value given must equal
            ``2 r_in`` (ValueError otherwise).
        pipe_roughness [m]
            Absolute roughness of the U-tube pipe wall in the friction factor of the pump pressure loss. It does not
            enter ``R_b``. Must not be negative.
        dp_aux_ref [Pa]
            Pressure loss of the loop outside the boreholes (header, heat exchanger, valves, piping) at
            ``ground_flow_ref_lpm``, added to the U-tube loss as ``dp_aux_ref (V / V_rated)^dp_aux_exponent``. A
            positive value switches the hydraulic pump model on. Must not be negative.
        dp_aux_exponent
            Exponent of the flow ratio in the auxiliary pressure loss; 2 describes a turbulent system resistance.
            Must be positive.

        Boreholes
        ---------
        N_1
            Number of boreholes along the first side of the rectangular field. None: when ``N_1``, ``N_2`` and
            ``H_b`` are all None, the smallest near-square field of 200 m boreholes that keeps the rated
            source-side heat ``0.75 hp_capacity`` within 50 W/m; otherwise 1. When any of the three is given, a
            field that carries more than 80 W/m at that heat issues a UserWarning.
        N_2
            Number of boreholes along the second side of the rectangular field. None: as for ``N_1``.
        B [m]
            Distance between neighbouring boreholes, the same along both sides.
        D_b [m]
            Buried depth: the distance from the ground surface to the top of each borehole, for the g-function.
        H_b [m]
            Length of each borehole below ``D_b``. It sets the total borehole length, the g-function, the axial
            correction of ``R_b`` and the U-tube length of the pump pressure loss. None: 200 m, whether or not
            ``N_1`` or ``N_2`` is given.
        r_b [m]
            Borehole radius, for the g-function and the computed ``R_b``. Require ``r_out < r_b``.
        r_out [m]
            Outer radius of each U-tube pipe. Require ``r_in < r_out < r_b``.
        r_in [m]
            Inner radius of each U-tube pipe; ``2 r_in`` is the pipe diameter of the convection inside it, of the
            pump pressure loss and of the laminar-flow check of the default ``ground_flow_ref_lpm``.
        D_s [m]
            Shank spacing: half the distance between the centres of the two U-tube legs, which sit at ``+D_s`` and
            ``-D_s`` from the borehole axis.
        k_p [W/(m·K)]
            Thermal conductivity of the pipe wall, for the computed ``R_b`` and the dynamic borehole.
        k_g [W/(m·K)]
            Thermal conductivity of the grout, for the computed ``R_b``.
        R_b [m·K/W]
            Effective borehole thermal resistance ``R_b*`` between the mean loop-liquid temperature and the borehole
            wall. None: computed from the cross-section by the multipole method for a single U-tube (pygfunction;
            ``k_s``, ``k_g``, ``k_p``, ``r_b``, ``r_out``, ``r_in``, ``D_s`` and the properties of ``source_fluid``,
            its viscosity at 0 °C, at the flow per borehole at ``ground_flow_ref_lpm``), then corrected for the
            thermal short-circuit along the borehole as ``boundary_condition`` says. A value given is used at every
            flow; do not combine it with ``variable_Rb`` (ValueError).
        boundary_condition
            Axial condition of the short-circuit correction that turns the local resistance into ``R_b*`` when
            ``R_b`` is computed: ``"uniform_temperature"`` gives ``R_b eta coth(eta)`` and ``"uniform_heat_flux"``
            gives ``R_b (1 + eta^2 / 3)``, with ``eta = H_b / (m_dot c_p sqrt(R_b R_a))`` per borehole. Any other
            string raises ValueError. It does not change the g-function, which is always computed for a uniform
            borehole-wall temperature, and has no effect when ``R_b`` is given.
        variable_Rb
            True evaluates ``R_b*`` at each ground-loop flow from the borehole cross-section, interpolated over the
            configured flow range and computed with the heat capacity of water. It needs ``R_b`` left None
            (ValueError otherwise), makes the model use the coupled ground-flow solver and keeps the borehole steady
            (``borehole_dynamics``). False uses one ``R_b*`` at every flow.
        borehole_dynamics
            Whether the ground response includes the heat capacity of fluid, pipe and grout and the fluid transit
            through the U-tube (:mod:`tmhp.borehole_capacity`). None: included wherever the model can use it, the
            steady borehole otherwise, as with a ``ground_coupler``, ``variable_Rb``, a ``ground_flow_control``
            other than ``"constant"``, a loop flow too low to calibrate against ``R_b`` or a cross-section that
            cannot be mapped onto the equivalent cylinder. The outcome is ``model.borehole_dynamics``
            (``"transit"`` or ``"off"``) and the reason ``model.borehole_dynamics_note``. True raises ValueError
            with that reason instead of falling back. False is the steady borehole (a resistance without heat
            capacity). Any other value raises ValueError.

        Ground
        ------
        k_s [W/(m·K)]
            Thermal conductivity of the ground. With ``c_s`` and ``rho_s`` it sets the diffusivity
            ``k_s / (c_s rho_s)`` of the g-function; it also enters the computed ``R_b`` and the dynamic borehole.
        c_s [J/(kg·K)]
            Specific heat capacity of the ground.
        rho_s [kg/m³]
            Density of the ground.
        Ts [°C]
            Undisturbed ground temperature. The borehole wall and the loop liquid start at it, and the wall
            temperature is ``Ts`` less the ground's response to the borehole load history (that of the g-function,
            or of ``ground_coupler``). The ``"reduce_duty"`` set-point cap is evaluated with the loop liquid
            entering the heat pump at ``Ts`` (``charge_limit_reference_C``).
        t_max_s [s]
            Run length the g-function grid is prepared for at construction; the grid extends to
            ``max(1.5 t_max_s, 3636)`` s. A run that goes past the grid's end recomputes it instead of
            extrapolating. Above 2424 s the grid's nodes depend on it, so the borehole wall temperature of a run
            changes slightly with it through the interpolation between them. With a ``ground_coupler`` the model
            does not use this grid, and ``t_max_s`` has no effect.
        dt_s [s]
            Time step kept with the g-function at construction. It does not shape the grid or any response;
            ``analyze_dynamic`` steps with the ``dt_s`` passed to it. Until the first dynamic run it is the step
            with which ``postprocess_exergy`` turns the tank temperature change into ``Xst_tank [W]``; after a run,
            that run's step is.
        ground_coupler
            Ground-response backend, an object with the ``reset(n_steps, time_arr)`` and
            ``wall_temperature_rise(n, time_arr, q_unit)`` methods of :class:`~tmhp.ground_coupling.GroundCoupler`.
            It takes over the borehole-wall response from the model's g-function: the wall is ``Ts`` less the rise
            it returns for the step's ground load per metre of borehole. None: the g-function of the rectangular
            field, with the dynamic borehole of ``borehole_dynamics``. A coupler given keeps the borehole steady
            (``borehole_dynamics``).

        Tank
        ----
        r0 [m]
            Inner radius of the cylindrical tank. With ``H`` it gives the full volume ``pi r0^2 H`` and the water's
            heat capacity; the wall layers start at it.
        H [m]
            Height of the tank, of its water and of its side wall.
        T_tank_w_upper_bound [°C]
            Upper set point of the tank thermostat: a running compressor stops when the tank water (the volume
            average of a multi-node tank) reaches it. A value above the tank temperature the compressor envelope
            allows is lowered to that temperature, as ``condensing_limit_control`` says. An
            :class:`~tmhp.operating_limits.OperatingLimitWarning` is issued when
            ``T_tank_w_upper_bound + hp_capacity / K_tank_hx`` is at or above the critical temperature of ``ref``.
            Must be above ``T_tank_w_lower_bound``.
        T_tank_w_lower_bound [°C]
            Lower set point of the tank thermostat: the compressor is called when the tank water falls to it, within
            ``hp_on_schedule``. When the upper set point is lowered to a limit, a lower set point that is not below
            that limit is moved down to keep the band's width.
        tank_model
            Tank model. ``"lumped"``: one fully mixed node. ``"stratified"``: ``n_tank_nodes`` stacked nodes
            (:class:`~tmhp.stratified_tank.StratifiedTank`, finite volumes sub-stepped to a Courant number of at
            most 1). ``"hybrid"``: the same nodes with a tracked thermocline
            (:class:`~tmhp.hybrid_tank.HybridStratifiedTank`). A multi-node tank has the volume, height and wall
            conductance of the lumped one; its thermostat reads the volume-average temperature, the hot-water draw
            leaves the top node, and the condenser is a coil in the tank (``condenser_node``) that heats only nodes
            colder than the condensing temperature. It needs ``tank_always_full=True`` and no ``stc``, ``pv`` or
            ``uv`` (NotImplementedError otherwise), and refuses ``prevent_simultaneous_flow=True`` and
            ``condensing_limit_control="reduce_duty"`` (ValueError). Any other string raises ValueError.
        n_tank_nodes
            Number of nodes of a multi-node tank (``tank_model`` ``"stratified"`` or ``"hybrid"``). The lumped tank
            does not use it, but it must be a positive integer with every tank model.
        condenser_node
            Node of a multi-node tank that holds the whole condenser coil, ``K_tank_hx``: 0 is the top node,
            ``n_tank_nodes - 1`` the bottom one, and a negative index counts from the bottom. It must index one of
            the ``n_tank_nodes`` nodes (ValueError otherwise). None: ``K_tank_hx`` spread evenly over the nodes, a
            coil spanning the tank. The lumped tank does not use it.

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
            conduction through the top and the bottom) with ``h_o`` outside. It is the value a dynamic run uses
            when ``analyze_dynamic`` gets no ``T_sur_schedule``. Each step of a run keeps its own value on the
            model, so a later run without a schedule uses the last step's value. ``analyze_steady`` has no wall
            loss.

        Tank water level
        ----------------
        tank_always_full
            Whether mains water replaces every draw at once, so that the tank stays full. False: the level varies;
            the draw lowers it, a refill valve opens when it falls to ``tank_level_lower_bound`` and closes when it
            is back at ``tank_level_upper_bound``, and a draw the tank cannot pass at its lowest level is reported
            as ``dV_mix_w_out_unmet [m3/s]``. A multi-node tank needs True.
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
            changes nothing. A multi-node tank refuses True (ValueError).

        Hot-water draw
        --------------
        T_mix_w_out [°C]
            Delivery temperature of the mixing valve at the tank outlet: the valve mixes tank water (the water
            leaving the top of a multi-node tank) with mains water to reach it. It delivers mains water alone when
            the mains water is not colder than it, and otherwise tank water unmixed when the tank water is not
            hotter than it. A refrigerant whose critical temperature is not above it raises ValueError. A
            warning is issued when it is above ``T_tank_w_upper_bound`` or not above ``T_tank_w_in``.
        T_tank_w_in [°C]
            Mains water temperature: the make-up water entering the tank and the cold side of the mixing valve. It
            is the value a dynamic run uses when ``analyze_dynamic`` gets no ``T_sup_w_schedule``; with a schedule
            every step takes the schedule's, and reports it as ``T_tank_w_in [°C]`` unless a subsystem warms the
            water on its way to the tank. ``analyze_steady`` draws no water and only reports it.
        Heat-pump schedule
        ------------------
        hp_on_schedule
            Hours of the day in which the heat pump may run, a list of ``(start_hour, end_hour)`` windows with
            ``0 <= start_hour <= end_hour <= 24``. The hour is a step's start time in the run modulo 24 h, and it is
            in a window when ``start_hour <= hour < end_hour``. Outside every window the compressor is off,
            whatever the tank temperature and the minimum run time. None: ``[(0.0, 24.0)]``, always. An empty list
            has no window, so the heat pump never runs. Split a window across midnight in two;
            ``start_hour == end_hour`` is an empty window.
        min_on_time_s [s]
            Minimum compressor run time: a compressor that started runs at least this long, past the upper set
            point if need be, but not past the tank cut-out, 100 °C at most: with ``"stop"`` the tank temperature
            at which ``hp_capacity`` condenses on ``T_cond_max`` (in a multi-node tank, the water around the coil
            reaching it), with ``"reduce_duty"`` the one at which the smallest continuous duty does, or the
            ``"stop"`` one in a step where reduced-duty charging is withheld (``reduced_duty_withheld``). Nor does it
            run past the hottest tank for which the pressure ratio and the discharge temperature leave a duty
            (``hp_stop_reason``). 0: no minimum.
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
            discharge temperature or the pressure ratio ends a charge (``hp_stop_reason``). A multi-node tank is held
            at each of these limits while the call lasts, whatever this time is.

        Solar and battery subsystems
        ----------------------------
        stc
            Subsystem on the tank in the place of a solar thermal collector: an object with the ``step`` and
            ``assemble_results`` methods of :class:`~tmhp.dynamic_context.Subsystem`. None: none. Each step of a dynamic
            run passes it the irradiance schedules and adds the heat and electric power it reports to the tank water. A
            :class:`~tmhp.subsystems.SolarThermalCollector` has neither method and raises TypeError. A collector is
            modelled by the solar variants: :class:`~tmhp.gshpb_stc_preheat.GSHPB_STC_preheat` (the collector preheats
            the mains water), :class:`~tmhp.gshpb_stc_tank.GSHPB_STC_tank` (a collector loop on the tank),
            :class:`~tmhp.gshpb_stc_ground.GSHPB_STC_ground` (a collector loop on the borehole field) or
            :class:`~tmhp.gshpb_stc_routed.GSHPB_STC_routed` (each step sends the collector heat to the tank or the
            borehole field). A multi-node tank refuses a subsystem (NotImplementedError).
        pv
            Subsystem on the tank in the place of a photovoltaic system, with the same methods and the same coupling as
            ``stc``. None: none. A :class:`~tmhp.subsystems.PhotovoltaicSystem` has neither method and raises TypeError.
            The battery variant :class:`~tmhp.gshpb_pv_ess.GSHPB_PV_ESS` supplies the heat pump from a photovoltaic
            system, a battery and the grid. A multi-node tank refuses a subsystem (NotImplementedError).
        uv
            UV disinfection lamp in the tank, a :class:`~tmhp.subsystems.UVLamp` or another subsystem with the same
            methods. None: no lamp. Each step adds the lamp's step-average electric power to ``E_tot`` and
            ``heat_to_water_fraction`` of it to the tank water as heat. A multi-node tank refuses it
            (NotImplementedError).

        Arguments without effect
        ------------------------
        T0 [°C]
            Dead-state temperature of the exergy analysis, stored as ``T0_K``. No calculation uses it:
            ``analyze_steady`` takes the dead state from its own ``T0`` argument and a dynamic run from the
            ``T0_schedule`` of ``analyze_dynamic``. None: the model stores 0 °C. Giving it raises DeprecationWarning.
        dV_mix_w_out_max [m³/s]
            Largest hot-water flow at the mixing-valve outlet, stored as ``dV_mix_w_out_max``. No calculation uses
            it: the draw of a dynamic run is the ``dhw_usage_schedule`` of ``analyze_dynamic``. None: the model
            stores 0.0001. Giving it raises DeprecationWarning. Must be positive.
        """
        validate_ctor("GSHPB", with_stored_values("GSHPB", locals()))
        warn_deprecated_arguments("GSHPB", locals())
        without_effect = resolve_arguments_without_effect("GSHPB", locals())
        if condensing_limit_control is None:
            condensing_limit_control = CONTROL_REDUCE_DUTY if tank_model == "lumped" else CONTROL_STOP
        self.condensing_limit_control: str = resolve_condensing_limit_control(condensing_limit_control)
        if self.condensing_limit_control == CONTROL_REDUCE_DUTY and tank_model != "lumped":
            raise ValueError(
                f"condensing_limit_control='reduce_duty' is the lumped tank's (tank_model='lumped'); with "
                f"tank_model={tank_model!r} the coil's own water has its own cut-out, at which the compressor "
                "holds it (hp_stop_reason='condensing_limit'): use condensing_limit_control='stop' there"
            )
        #: The stretch on the condensing limit against the ground as one step finds it (:meth:`_charge_stretch`).
        self._charge_stretch_cache: tuple[int, float | None, str | None] | None = None
        self._operating_stop = OperatingStop()
        # Liquid of the ground loop: its properties enter the source-side
        # balances, its freezing point the operating limit (tmhp.source_fluid).
        fluid = resolve_source_fluid(source_fluid, GROUND_LOOP_FLUID_DEFAULT)
        self.source_fluid: SourceFluid = fluid
        # Capacity-scaled defaults (tmhp._source_boiler): a machine given only
        # hp_capacity and a refrigerant keeps the same rated performance at any
        # capacity. Every value the caller supplies is used as given.
        flow_defaulted = dV_b_f_lpm is None and ground_flow_ref_lpm is None
        if N_1 is None and N_2 is None and H_b is None:
            H_b = BOREHOLE_DEPTH_DEFAULT_M
            N_1, N_2 = default_borehole_grid(hp_capacity, H_b)
        else:
            N_1 = 1 if N_1 is None else N_1
            N_2 = 1 if N_2 is None else N_2
            H_b = BOREHOLE_DEPTH_DEFAULT_M if H_b is None else H_b
            warn_if_field_overloaded(hp_capacity, calc_borehole_count(N_1, N_2), H_b, "GroundSourceHeatPumpBoiler")
        if E_pmp is None:
            E_pmp = default_pump_power(hp_capacity)
        ground_rates = resolve_ground_flow_rates(
            default_ref_lpm=default_source_flow_lpm(hp_capacity, fluid.rho, fluid.cp),
            legacy_ref_lpm=dV_b_f_lpm,
            min_ratio=ground_flow_min_ratio,
            max_ratio=ground_flow_max_ratio,
            ref_lpm=ground_flow_ref_lpm,
            constant_lpm=ground_flow_constant_lpm,
            min_lpm=ground_flow_min_lpm,
            max_lpm=ground_flow_max_lpm,
            warn=False,
        )
        self.ground_flow_ref_lpm = ground_rates["ref_lpm"]
        self.ground_flow_constant_lpm = ground_rates["constant_lpm"]
        self.ground_flow_min_lpm = ground_rates["min_lpm"]
        self.ground_flow_max_lpm = ground_rates["max_lpm"]
        dV_b_f_lpm = self.ground_flow_ref_lpm
        if refrigerant is not None:
            ref = refrigerant

        # Resolve deprecated mapping
        if V_cmp_ref is None:
            # No displacement given: the one a compressor catalogue gives for this capacity
            # and refrigerant (tmhp.default_inputs), recorded in default_input_estimates.
            V_cmp_ref = V_disp_cmp if V_disp_cmp is not None else self._default_displacement(hp_capacity, ref)
        # Older aliases of the deprecated conductance inputs, folded into them.
        if UA_tank_hx is None:
            UA_tank_hx = UA_tank if UA_tank is not None else UA_cond_design
        if UA_ground is None:
            UA_ground = UA_evap_design
        # Heat exchangers from their rating-point LMTD, UA = hp_capacity / LMTD
        # (#311). Tank: the plate condenser at the rated circulation flow
        # (tmhp._source_boiler); the tank water entering it is the tank
        # temperature. Source: the evaporator at the rated loop flow.
        self.dT_w_rated: float = float(dT_w_rated)
        self.m_dot_w_rated: float = rated_circulation_flow(hp_capacity, self.dT_w_rated, m_dot_w_rated)
        self.LMTD_tank_hx_rated, UA_tank_hx = self._rated_conductance(
            tank_hx_input(LMTD_tank_hx_rated, UA_tank_hx, self.m_dot_w_rated), nameplate=hp_capacity
        )
        self.LMTD_ground_rated, UA_ground = self._rated_conductance(
            ExchangerInput(
                "LMTD_ground_rated", LMTD_ground_rated, LIQUID_SOURCE_EVAPORATING_STRATUM, "UA_ground", UA_ground
            ),
            nameplate=hp_capacity,
        )

        self.tank_physical = {
            "r0": r0,
            "H": H,
            "x_shell": x_shell,
            "x_ins": x_ins,
            "k_shell": k_shell,
            "k_ins": k_ins,
            "h_o": h_o,
        }
        self.UA_tank_wall = calc_simple_tank_UA(**self.tank_physical)
        self.T_sur_K = cu.C2K(T_sur)
        self.V_tank_full: float = math.pi * r0**2 * H
        self.C_tank = c_w * rho_w * self.V_tank_full

        self.ref = ref
        self.V_cmp_ref = V_cmp_ref

        self.UA_tank_hx = UA_tank_hx
        self.UA_ground = UA_ground

        self.T0_K = cu.C2K(without_effect["T0"])
        self.Ts = Ts
        self.Ts_K = cu.C2K(self.Ts)
        self.T_bhe_f_in = Ts
        self.T_bhe_f_in_K = self.Ts_K

        self.hp_capacity = hp_capacity
        # None: always scheduled. An empty list has no window, so the heat pump is
        # never scheduled (as ASHPB reads it; it used to mean "always" here).
        self.hp_on_schedule = [(0.0, 24.0)] if hp_on_schedule is None else list(hp_on_schedule)
        # Validated by validate_ctor (finite, >= 0).
        self.min_on_time_s: float = float(min_on_time_s)
        self.min_off_time_s: float = float(min_off_time_s)
        self.dV_mix_w_out_max = without_effect["dV_mix_w_out_max"]
        self.T_tank_w_upper_bound = T_tank_w_upper_bound
        self.T_tank_w_lower_bound = T_tank_w_lower_bound
        self.T_mix_w_out = T_mix_w_out
        self.T_mix_w_out_K = cu.C2K(T_mix_w_out)
        self.T_tank_w_in = T_tank_w_in
        self.T_tank_w_in_K = cu.C2K(T_tank_w_in)

        self.tank_always_full = tank_always_full
        self.prevent_simultaneous_flow = prevent_simultaneous_flow
        self.tank_level_lower_bound = tank_level_lower_bound
        self.tank_level_upper_bound = tank_level_upper_bound
        self.dV_tank_w_in_refill = dV_tank_w_in_refill

        self.dT_superheat = dT_superheat
        self.dT_subcool = dT_subcool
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
        limit_tank_setpoints_to_envelope(self, "GroundSourceHeatPumpBoiler")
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

        # BHE properties
        self.n_boreholes = calc_borehole_count(N_1, N_2)
        self.total_borehole_length = calc_total_borehole_length(self.n_boreholes, H_b)
        self.N_1 = N_1
        self.N_2 = N_2
        self.B = B
        self.D_b = D_b
        self.H_b = H_b
        self.r_b = r_b
        self.k_s = k_s
        self.c_s = c_s
        self.rho_s = rho_s
        self.alp_s = k_s / (c_s * rho_s)
        self.E_pmp = E_pmp
        self.dV_b_f_m3s = dV_b_f_lpm / 60000
        #: Loop-liquid viscosity of the source-side Reynolds number [Pa s], at
        #: the design liquid temperature (heating rating inlet, 0 °C; see
        #: :mod:`tmhp.source_fluid`).
        self.mu_bhe_f_design: float = fluid.viscosity(GROUND_LOOP_DESIGN_INLET_C)
        mu_design = self.mu_bhe_f_design
        if flow_defaulted:
            warn_if_laminar(self.dV_b_f_m3s, self.n_boreholes, r_in, "GroundSourceHeatPumpBoiler", fluid.rho, mu_design)

        if R_b is None:
            from .borehole import (
                calc_effective_borehole_thermal_resistance,
                calc_local_borehole_thermal_resistance,
            )

            n_boreholes = max(1, self.N_1 * self.N_2)
            m_flow_total = self.dV_b_f_m3s * fluid.rho
            m_flow_pipe = m_flow_total / n_boreholes

            R_b_local, R_a = calc_local_borehole_thermal_resistance(
                k_s=self.k_s,
                k_g=k_g,
                k_p=k_p,
                r_b=self.r_b,
                r_out=r_out,
                r_in=r_in,
                D_s=D_s,
                m_flow_pipe=m_flow_pipe,
                rho_f=fluid.rho,
                mu_f=mu_design,
                cp_f=fluid.cp,
                k_f=fluid.k,
            )
            self.R_b = calc_effective_borehole_thermal_resistance(
                R_b=R_b_local,
                R_a=R_a,
                H=self.H_b,
                m_flow_pipe=m_flow_pipe,
                cp_f=fluid.cp,
                boundary_condition=boundary_condition,
            )
        else:
            self.R_b = R_b

        if not all(np.isfinite(v) and v > 0 for v in (self.UA_tank_hx, self.UA_ground)):
            raise ValueError("Heat exchanger UA values must be positive and finite")
        warn_if_setpoint_unreachable(
            what="GroundSourceHeatPumpBoiler",
            ref=ref,
            T_tank_w_upper_bound=T_tank_w_upper_bound,
            hp_capacity=hp_capacity,
            K_tank_hx=self.K_tank_hx,
        )
        if not 0 < self.rps_min < self.rps_max or not np.isfinite(self.rps_max):
            raise ValueError("Require finite 0 < rps_min < rps_max")
        # Compressor reference state at rated (fixed) UA, before variable
        # ground-HX UA is configured with the m_dot_ref_rated it produces.
        self._initialize_reference_state(
            rps_rated=rps_rated,
            m_dot_ref_rated=m_dot_ref_rated,
            compressor_scale=compressor_scale,
            rated_condition=rated_condition,
        )
        if dp_common is not None:
            # Warned about above, with the other older arguments.
            dp_aux_ref = resolve_aux_pressure_drop(dp_common, dp_aux_ref, dp_aux_exponent, warn=False)
            dp_common = None
        self._ground_settings = configure_ground_flow(
            control=ground_flow_control,
            variable_ground_flow=variable_ground_flow,
            variable_UA=variable_ground_hx_UA,
            variable_Rb=variable_Rb,
            hydraulic_pump=hydraulic_pump,
            volume_flow_ref=self.dV_b_f_m3s,
            volume_flow_constant=self.ground_flow_constant_lpm / 60000,
            volume_flow_min=self.ground_flow_min_lpm / 60000,
            volume_flow_max=self.ground_flow_max_lpm / 60000,
            n_boreholes=self.n_boreholes,
            H_b=self.H_b,
            R_b=self.R_b,
            R_b_supplied=R_b is not None,
            pump_power=self.E_pmp,
            pump_efficiency=pump_efficiency,
            pump_map=dict(pump_map) if pump_map is not None else None,
            pipe_inner_diameter=pipe_inner_diameter if pipe_inner_diameter is not None else 2 * r_in,
            pipe_roughness=pipe_roughness,
            dp_common=dp_common,
            dp_aux_ref=dp_aux_ref,
            dp_aux_exponent=dp_aux_exponent,
            m_dot_ref_rated=self.m_dot_ref_rated,
            ua_fractions=(
                ground_hx_fluid_fraction,
                ground_hx_refrigerant_fraction,
                ground_hx_constant_fraction,
            ),
            ua_exponents=(ground_hx_fluid_exponent, ground_hx_refrigerant_exponent),
            boundary_condition=boundary_condition,
            geometry=dict(
                k_s=k_s,
                k_g=k_g,
                k_p=k_p,
                r_b=r_b,
                r_out=r_out,
                r_in=r_in,
                D_s=D_s,
                rho_f=fluid.rho,
                mu_f=mu_design,
                k_f=fluid.k,
            ),
        )
        self.ground_flow_control = self._ground_settings["control"]
        warn_if_loop_modelled_as_water(
            fluid, self._ground_settings, "GroundSourceHeatPumpBoiler", chosen=source_fluid is not None
        )

        # Subsystems (tmhp.dynamic_context.Subsystem)
        self._subsystems: dict[str, Any] = coupled_subsystems(
            type(self).__name__, SUBSYSTEM_ALTERNATIVES["GSHPB"], stc=stc, pv=pv, uv=uv
        )
        # Read by _needs_solar_input: a run passes the irradiance when either is given.
        self.stc: Any = stc
        self.pv: Any = pv

        self.Q_tank_LOAD_OFF_TOL: float = 50.0  # W

        # Tank backend selection (swappable). Default "lumped" keeps the
        # single-node path (self._tank stays None). "stratified" (multi-node
        # finite volume, sub-stepped to Courant <= 1) and "hybrid" (the same
        # with a tracked thermocline) build a multi-node tank from the same
        # geometry for the always-full buffer-tank case. The condenser acts as a
        # coil in the tank: its K_tank_hx spread over the nodes
        # (condenser_node=None) or at one node; it heats only nodes colder
        # than the condensing temperature (see _solve_nodal_tank). The
        # thermostat reads the volume-average temperature, the hot draw leaves
        # the top. Subsystems and partial fill are not supported in these modes.
        self.tank_model = tank_model
        self.condenser_node = condenser_node
        self._tank: StratifiedTank | HybridStratifiedTank | None = None
        #: Result of the multi-node tank's last step (None for the lumped tank).
        self._tank_step: dict | None = None
        # Of the step in progress (set by analyze_dynamic): the envelope stop
        # of the water around the coil (None: no condensing limit), the run
        # time to it (_envelope_stop), and the condensing temperature of a
        # cycle that only starts the run (_solve_cycle_for_tank; None: the
        # cycle of the run's mean).
        self._envelope_cutout: float | None = None
        self._coil_run_limit_s: float = math.inf
        self._coil_cap_C: float | None = None
        # The same for a step the discharge or the pressure-ratio limit ends
        # (_resolve_nodal_step): the duty the coil's condensing level is judged
        # at (hp_capacity at the condensing limit), the hp_stop_reason, whether
        # a cycle that only starts the run may stand in for a refused one, and
        # where the last cycle was solved: the coil's tank-side temperature,
        # how far the run's hottest lies above it, and the run time.
        self._coil_duty: float = float(hp_capacity)
        self._coil_stop_reason: str | None = None
        self._source_fraction: float | None = None
        self._coil_start_cycle: bool = True
        self._coil_solved: tuple[float, float, float] = (math.nan, 0.0, 0.0)
        # Tank draw of the step's trial tank steps (_trial_draw_flow; None: not
        # found yet) and the tank steps already worked out from the step's
        # start state (_coil_step: the trial at the nameplate duty is the
        # row's own step when the compressor runs through at that duty).
        self._trial_flow: float | None = None
        self._coil_step_memo: dict[tuple[float, float, float, float], tuple[dict, dict, bool]] = {}
        # End of the step's hold the compressor cannot keep up with
        # (_envelope_stop): its length [s] and the condensing level it ends on.
        self._hold_tail: tuple[float, float] = (0.0, math.inf)
        # Mean tank temperature at which the step's coil reaches its envelope
        # stop (_envelope_stop; NaN: not in this step).
        self._coil_stop_mean_C: float = math.nan
        if tank_model in NODAL_TANK_MODELS:
            if self._subsystems or self._REQUIRES_LUMPED_TANK:
                raise NotImplementedError(
                    f"tank_model={tank_model!r} does not yet support subsystems (stc/pv/uv). Use tank_model='lumped'."
                )
            if not tank_always_full:
                raise NotImplementedError(
                    f"{tank_model} tank_model assumes an always-full tank (tank_always_full=True)"
                )
            if condenser_node is not None and not -n_tank_nodes <= condenser_node < n_tank_nodes:
                raise ValueError(f"condenser_node must index one of the {n_tank_nodes} nodes — got {condenser_node}")
            geometry: dict[str, Any] = dict(
                n_nodes=n_tank_nodes,
                volume=self.V_tank_full,
                height=self.tank_physical["H"],
                ua=self.UA_tank_wall,
            )
            if tank_model == "stratified":
                self._tank = StratifiedTank(**geometry, max_courant=1.0)
            else:
                self._tank = HybridStratifiedTank(**geometry)
        elif tank_model != "lumped":
            raise ValueError(f"tank_model must be 'lumped', 'stratified' or 'hybrid' — got {tank_model!r}")

        # Precompute g-function
        self.dt_s: float = dt_s
        self._gfunc_interp = precompute_gfunction(
            N_1=N_1,
            N_2=N_2,
            B=B,
            H_b=H_b,
            D_b=D_b,
            r_b=r_b,
            alpha_s=self.alp_s,
            k_s=k_s,
            t_max_s=t_max_s,
            dt_s=dt_s,
        )

        # Ground-response backend: default wraps the single field-average
        # g-function above (byte-identical to the legacy inline superposition);
        # an injected coupler takes over the borehole-wall temperature response.
        self._ground_coupler: GroundCoupler = (
            ground_coupler if ground_coupler is not None else AggregateGFunctionCoupler(self._gfunc_interp)
        )
        # Borehole heat capacity and fluid transit (tmhp.borehole_capacity):
        # on wherever the model can use them, see the class docstring.
        #: ``"transit"``, ``"lumped"`` or ``"off"``: the borehole response in use.
        self.borehole_dynamics: str = "off"
        #: Why it is not ``"transit"`` (empty otherwise).
        self.borehole_dynamics_note: str = ""
        configure_borehole_dynamics(self, borehole_dynamics, injected_coupler=ground_coupler is not None)
        # The coupler's run-window preview for the run in progress (set by
        # analyze_dynamic; None with a steady borehole, see _running_wall_K).
        self._run_window: Callable[[int, np.ndarray, float, float], float] | None = None

        # Simulation state tracking (dynamically updated in analyze_dynamic)
        self.time: np.ndarray = np.array([])
        self.dt: float = dt_s
        self._opt_evals: int = 0
        self.T_bhe_f: float = self.Ts
        self.T_bhe: float = self.Ts
        self.T_bhe_f_out: float = self.Ts
        self.T_bhe_f_out_K: float = self.Ts_K
        self.Q_bhe: float = 0.0

        # NOTE: Removed self.dV_mix_w_out, self.dV_tank_w_in, self.dV_mix_sup_w_in
        # They will be passed inside `flow_state: dict`.

        # Reduced-duty charging: the thermostat's cap is the charging limit
        # with the fluid from the ground at its undisturbed temperature ``Ts``
        # (it solves cycles, so it comes last).
        #: Source temperature the thermostat's cap was evaluated at [degC].
        self.charge_limit_reference_C: float = float(self.Ts)
        if self.condensing_limit_control == CONTROL_REDUCE_DUTY:
            limit_tank_setpoints_to_charge_limit(
                self,
                "GroundSourceHeatPumpBoiler",
                steady_smallest_duty(self, T_source=self.charge_limit_reference_C),
                f"with the fluid from the ground at Ts={self.charge_limit_reference_C:g} °C",
                steady_cycle(self, T_source=self.charge_limit_reference_C),
            )

    @staticmethod
    def _calc_tank_flow_context(
        dV_mix_w_out: float,
        T_tank_w_K: float,
        T_tank_w_in_K: float,
        T_mix_w_out_K: float,
        dV_tank_w_in_override: float | None = None,
    ) -> dict:
        mix_state = calc_mixing_valve_temp(T_tank_w_K, T_tank_w_in_K, T_mix_w_out_K)
        flows = calc_mixing_valve_flows(dV_mix_w_out, mix_state["alp"])
        dV_tank_w_out = flows["dV_hot_in"]
        dV_tank_w_in = dV_tank_w_out if dV_tank_w_in_override is None else dV_tank_w_in_override
        return {
            "alp": mix_state["alp"],
            "dV_mix_w_out": dV_mix_w_out,
            "dV_tank_w_out": dV_tank_w_out,
            "dV_tank_w_in": dV_tank_w_in,
            "dV_mix_sup_w_in": flows["dV_cold_in"],
        }

    @property
    def K_tank_hx(self) -> float:
        """Heat the tank heat exchanger carries per kelvin of condensing temperature above the tank water [W/K].

        ``C_w (1 - exp(-UA_tank_hx / C_w))`` with ``C_w = m_dot_w_rated c_w`` (the
        plate condenser at its rated circulation flow, the tank water entering
        it), or ``UA_tank_hx`` without circulating water (``m_dot_w_rated = 0``).
        """
        return calc_tank_hx_conductance(self.UA_tank_hx, self.m_dot_w_rated)

    def _rating_side(self, role: str, mode: str, T_in_C: float) -> HXSide:
        """Ground-loop evaporator (source) and the tank heat exchanger (load, rated at the standard's water outlet)."""
        if role == "source":
            return HXSide(
                "water", T_in_C, self.UA_ground, self.dV_b_f_m3s, self.source_fluid.rho * self.source_fluid.cp
            )
        return tank_hx_rating_side(T_in_C, self.UA_tank_hx, self.m_dot_w_rated, self.hp_capacity)

    @envelope_checked(reject=False)
    @reject_invalid_efficiency
    def _calc_state(
        self,
        dT_ref_ground: float,
        T_tank_w: float,
        Q_tank_load: float,
        T0: float,
        *,
        flow_state: dict,
        ground_flow_ratio: float = 1.0,
        source_temperature_K: float | None = None,
    ) -> dict | None:
        self._last_pr_event = None
        loop = ground_flow_state(self._ground_settings, ground_flow_ratio)
        is_active = Q_tank_load > 0

        # 1. Analytical Condenser Approach Temperature
        dT_ref_tank = Q_tank_load / self.K_tank_hx if is_active else 0.0
        T_tank_w_K = cu.C2K(T_tank_w)
        _t_bhe = getattr(self, "T_bhe_f_out_K", None)
        T_b_out_K = float(_t_bhe) if _t_bhe is not None else cu.C2K(15.0)
        if source_temperature_K is not None:
            T_b_out_K = source_temperature_K
        fluid = self.source_fluid
        m_dot_cp_b = loop["dV"] * fluid.rho * fluid.cp
        T_ground_in_K = T_b_out_K + (loop["E_pmp"] / m_dot_cp_b)
        T_ground_sat_K = T_ground_in_K - dT_ref_ground
        T_tank_sat_K = T_tank_w_K + dT_ref_tank

        if not is_active:
            # Flow state (explicit parameter, no side-effect reads)
            dV_tank_w_out = flow_state.get("dV_tank_w_out", 0.0)
            dV_tank_w_in = flow_state.get("dV_tank_w_in", 0.0)
            dV_mix_sup_w_in = flow_state.get("dV_mix_sup_w_in", 0.0)
            dV_mix_w_out_val = flow_state.get("dV_mix_w_out", 0.0)

            if dV_mix_w_out_val == 0:
                T_mix_w_out_val = np.nan
            else:
                mix = calc_mixing_valve_temp(
                    T_tank_w_K,
                    self.T_tank_w_in_K,
                    self.T_mix_w_out_K,
                )
                T_mix_w_out_val = cu.K2C(mix["T_mix_w_out_K"])

            cs = calc_ref_state(
                T_evap_K=T_ground_sat_K,
                T_cond_K=T_tank_sat_K,
                refrigerant=self.ref,
                eta_ov=1.0,
                f_loss=0.0,
                mode="heating",
                dT_superheat=self.dT_superheat,
                dT_subcool=self.dT_subcool,
                is_active=False,
            )

            inactive_result = reportable_state(cs)
            inactive_result.update(
                {
                    "hp_is_on": False,
                    "converged": True,
                    "converged_rps": True,
                    "capacity_clamped": None,
                    "source_hx_residual [W]": 0.0,
                    # Temperatures [°C]
                    "T_tank_w [°C]": T_tank_w,
                    "T0 [°C]": T0,
                    "T_mix_w_out [°C]": T_mix_w_out_val,
                    "T_tank_w_in [°C]": self.T_tank_w_in,
                    "Ts [°C]": self.Ts,
                    "T_bhe [°C]": getattr(self, "T_bhe", self.Ts),
                    "T_bhe_f [°C]": getattr(self, "T_bhe_f", self.Ts),
                    "T_bhe_f_in [°C]": cu.K2C(getattr(self, "T_bhe_f_in_K", self.Ts_K)),
                    "T_bhe_f_out [°C]": cu.K2C(getattr(self, "T_bhe_f_out_K", self.Ts_K)),
                    # No condensing pressure on a stopped compressor: undefined (result-keys.rst).
                    # Volume flow rates [m3/s]
                    "dV_mix_w_out [m3/s]": (dV_mix_w_out_val if dV_mix_w_out_val > 0 else np.nan),
                    "dV_tank_w_out [m3/s]": (dV_tank_w_out if dV_tank_w_out > 0 else np.nan),
                    "dV_tank_w_in [m3/s]": (dV_tank_w_in if dV_tank_w_in > 0 else np.nan),
                    "dV_mix_sup_w_in [m3/s]": (dV_mix_sup_w_in if dV_mix_sup_w_in > 0 else np.nan),
                    "dV_bhe_f [m3/s]": loop["dV"],
                    "m_dot_ref [kg/s]": 0.0,
                    "cmp_rpm [rpm]": 0.0,
                    # Energy rates [W]
                    "Q_bhe [W]": 0.0,
                    "Q_ref_tank [W]": 0.0,
                    "Q_ref_ground [W]": 0.0,
                    "E_cmp [W]": 0.0,
                    "Q_cmp_loss [W]": 0.0,
                    "E_pmp [W]": 0.0,
                    "E_tot [W]": 0.0,
                    # COP metrics
                    "cop_ref [-]": np.nan,
                    "cop_sys [-]": np.nan,
                }
            )
            ground_result_diagnostics(
                inactive_result,
                self._ground_settings,
                loop,
                0.0,
                self.UA_ground,
                0.0,
                0.0,
            )
            return inactive_result

        actual_dT_superheat = cycle_superheat(self, dT_ref_ground)

        def _cycle_unchecked(dT_tank: float, rps_fixed: float | None = None) -> dict | None:
            """Refrigerant cycle at one tank-side approach [K]; ``None`` if infeasible.

            ``rps_fixed`` holds the compressor at a given speed instead of
            solving it for the requested duty (the speed-bound closure below).
            """
            # Low-lift feasibility is enforced downstream by the compressor
            # pressure-ratio floor (PR_cycle_min); a separate fixed minimum lift is
            # redundant and non-transferable across refrigerants/operating levels.
            actual_dT_subcool = liquid_subcooling(self.dT_subcool, dT_tank, self.dT_hx_min)
            T_cond_K = T_tank_w_K + dT_tank

            cs_i, h_cmp_out_isen = calc_ref_state_without_discharge(
                T_evap_K=T_ground_sat_K,
                T_cond_K=T_cond_K,
                refrigerant=self.ref,
                mode="heating",
                dT_superheat=actual_dT_superheat,
                x_suction=self._x_suction,
                dT_subcool=actual_dT_subcool,
            )
            P_evap = cs_i["P_ref_cmp_in [Pa]"]
            P_cond = cs_i["P_ref_cmp_out [Pa]"]
            ratio = P_cond / P_evap if P_evap > 0 else 1.0

            # Compressor pressure-ratio envelope guard (see compressor_envelope.py).
            # Ceiling -> reject; floor -> clamp the cycle onto PR_cycle_min by holding
            # the evaporator (ground) pressure and projecting the condensing
            # (tank-side) pressure, then refresh the state. Recorded for the
            # analyze_steady hint; no print here (runs inside the optimiser loop).
            self._last_pr_event = None
            pr_event_i: tuple[str, float, float] | None = None
            pr_kind = check_pr_envelope(ratio, self.PR_cycle_min, self.PR_cycle_max)
            if pr_kind == "pr_above_max":
                self._last_pr_event = ("pr_above_max", ratio, self.PR_cycle_max)
                return None
            if pr_kind == "pr_below_min":
                pr_event_i = ("pr_below_min", ratio, self.PR_cycle_min)
                self._last_pr_event = pr_event_i
                P_cond_clamp = self.PR_cycle_min * P_evap
                T_cond_K = props_si("T", "P", P_cond_clamp, "Q", 0, self.ref)
                cs_i, h_cmp_out_isen = calc_ref_state_without_discharge(
                    T_evap_K=T_ground_sat_K,
                    T_cond_K=T_cond_K,
                    refrigerant=self.ref,
                    mode="heating",
                    dT_superheat=actual_dT_superheat,
                    x_suction=self._x_suction,
                    dT_subcool=actual_dT_subcool,
                )
                P_evap = cs_i["P_ref_cmp_in [Pa]"]
                P_cond = cs_i["P_ref_cmp_out [Pa]"]
                ratio = P_cond / P_evap if P_evap > 0 else self.PR_cycle_min

            h_cmp_in = cs_i["h_ref_cmp_in [J/kg]"]
            h_exp_in = cs_i["h_ref_exp_in [J/kg]"]
            rho_cmp_in = cs_i["rho_ref_cmp_in [kg/m3]"]
            if h_cmp_in - h_exp_in <= 0:
                return None

            scale = self.compressor_scale
            work = compression_work(rho_cmp_in, h_cmp_in, h_cmp_out_isen)

            def _residual_rps(rps):
                eta_r = scale.evaluate(ratio, rps, P_cond, work)
                h_cmp_out_local = discharge_enthalpy(h_cmp_in, h_cmp_out_isen, eta_r.eta_ov, eta_r.f_loss)
                dh_cond_local = h_cmp_out_local - h_exp_in
                m_dot = self.V_cmp_ref * rho_cmp_in * eta_r.eta_v * rps
                return (m_dot * dh_cond_local) - Q_tank_load

            if rps_fixed is None:
                rps_i, converged_i, clamped_i = solve_compressor_speed(_residual_rps, self.rps_min, self.rps_max)
            else:
                rps_i, converged_i, clamped_i = rps_fixed, True, None

            eta_i = scale.evaluate(ratio, rps_i, P_cond, work)

            cs_i = with_discharge_state(cs_i, h_cmp_out_isen, eta_i.eta_ov, eta_i.f_loss, self.ref)
            m_dot_i = self.V_cmp_ref * rho_cmp_in * eta_i.eta_v * rps_i
            E_cmp_i = compressor_power(m_dot_i, h_cmp_in, h_cmp_out_isen, eta_i.eta_ov)
            return {
                "cs": cs_i,
                "rps": rps_i,
                "converged_rps": converged_i,
                "capacity_clamped": clamped_i,
                "pr_event": pr_event_i,
                "pr": ratio,
                "eta": eta_i,
                "m_dot_ref": m_dot_i,
                # The approach the cycle actually runs at: equal to the input
                # unless the pressure-ratio floor moved the condensing state.
                "dT_tank": T_cond_K - T_tank_w_K,
                "Q_tank": m_dot_i * (cs_i["h_ref_cmp_out [J/kg]"] - h_exp_in),
                "Q_source": m_dot_i * (h_cmp_in - cs_i["h_ref_exp_out [J/kg]"]),
                "E_cmp": E_cmp_i,
                "Q_cmp_loss": eta_i.f_loss * E_cmp_i,
            }

        def _cycle(dT_tank: float, rps_fixed: float | None = None) -> dict | None:
            """:func:`_cycle_unchecked`, with a state CoolProp cannot evaluate counted as infeasible."""
            try:
                return _cycle_unchecked(dT_tank, rps_fixed)
            except InvalidCompressorEfficiency:
                raise
            except ValueError:
                return None

        # 2. Refrigerant cycle at the approach of the requested duty
        state = _cycle_unchecked(dT_ref_tank)
        if state is None:
            return None
        if state["capacity_clamped"] is not None:
            # On a speed bound the compressor delivers a different heat than
            # was requested: re-solve the tank-side approach against the heat
            # it actually delivers (tmhp._source_boiler.close_tank_hx). When
            # the balance cannot be bracketed the request-based state stands
            # and `tank_hx_residual [W]` reports the open balance.
            closed_state = close_tank_hx(_cycle, state, dT_ref_tank, self.K_tank_hx)
            if closed_state is not None:
                state = closed_state
        self._last_pr_event = state["pr_event"]

        cs = state["cs"]
        cmp_rps = state["rps"]
        converged_rps = state["converged_rps"]
        capacity_clamped = state["capacity_clamped"]
        ratio_P_cmp = state["pr"]
        eta = state["eta"]
        m_dot_ref = state["m_dot_ref"]
        dT_ref_tank = state["dT_tank"]
        Q_ref_tank = state["Q_tank"]
        Q_ref_ground = state["Q_source"]
        E_cmp = state["E_cmp"]
        h_ref_exp_in = cs["h_ref_exp_in [J/kg]"]
        # Residual of the tank-side closure: zero wherever the compressor meets
        # the request, and driven to zero on a speed bound.
        tank_hx_residual = Q_ref_tank - self.K_tank_hx * dT_ref_tank

        UA_ground_actual = ground_hx_UA(self._ground_settings, self.UA_ground, ground_flow_ratio, m_dot_ref)

        # 4. NTU Evaporator Analysis
        eps = calc_phase_change_hx_effectiveness(UA_ground_actual, loop["dV"] * fluid.rho, fluid.cp)
        Q_ground_actual = eps * m_dot_cp_b * (T_ground_in_K - T_ground_sat_K)

        # 5. BHE state
        Q_bhe = Q_ref_ground - loop["E_pmp"]
        Q_bhe_unit = calc_borefield_linear_load(Q_bhe, self.n_boreholes, self.H_b)

        # Fluid enters BHE at T_bhe_f_in_K
        T_bhe_f_in_K = T_ground_in_K - Q_ref_ground / m_dot_cp_b
        T_bhe_f_out_K = T_b_out_K

        T_bhe_f = (cu.K2C(T_bhe_f_in_K) + cu.K2C(T_bhe_f_out_K)) / 2
        T_bhe = T_bhe_f + Q_bhe_unit * loop["R_b"]

        # 6. Assemble
        active_result: dict = reportable_state(cs)
        active_result.update(
            {
                "hp_is_on": True,
                "converged": converged_rps,
                "converged_rps": converged_rps,
                "capacity_clamped": capacity_clamped,
                "source_hx_residual [W]": Q_ref_ground - Q_ground_actual,
                "T_ref_evap_sat [°C]": cu.K2C(cs.get("T_ref_evap_sat_K", np.nan)),
                "T_ref_cond_sat_v [°C]": cu.K2C(cs.get("T_ref_cond_sat_l_K", np.nan)),
                "T_ref_cond_sat_l [°C]": cu.K2C(cs.get("T_ref_cond_sat_l_K", np.nan)),
                "T0 [°C]": T0,
                "T_ref_cmp_in [°C]": cu.K2C(cs.get("T_ref_cmp_in_K", np.nan)),
                "T_ref_cmp_out [°C]": cu.K2C(cs.get("T_ref_cmp_out_K", np.nan)),
                "T_ref_exp_in [°C]": cu.K2C(cs.get("T_ref_exp_in_K", np.nan)),
                "T_ref_exp_out [°C]": cu.K2C(cs.get("T_ref_exp_out_K", np.nan)),
                "T_tank_w [°C]": T_tank_w,
                "T_mix_w_out [°C]": self.T_mix_w_out,
                "T_tank_w_in [°C]": self.T_tank_w_in,
                "Ts [°C]": self.Ts,
                "T_bhe [°C]": T_bhe,
                "T_bhe_f [°C]": T_bhe_f,
                "T_bhe_f_in [°C]": cu.K2C(T_bhe_f_in_K),
                "T_bhe_f_out [°C]": cu.K2C(T_bhe_f_out_K),
                "dV_bhe_f [m3/s]": loop["dV"],
                "dV_mix_w_out [m3/s]": flow_state.get("dV_mix_w_out", 0.0),
                "dV_tank_w_in [m3/s]": flow_state.get("dV_tank_w_in", 0.0),
                "dV_tank_w_out [m3/s]": flow_state.get("dV_tank_w_out", 0.0),
                "dV_mix_sup_w_in [m3/s]": flow_state.get("dV_mix_sup_w_in", 0.0),
                "P_ref_evap_sat [Pa]": cs.get("P_ref_cmp_in [Pa]", np.nan),
                "P_ref_cond_sat_l [Pa]": cs.get("P_ref_exp_in [Pa]", np.nan),
                "m_dot_ref [kg/s]": m_dot_ref,
                "cmp_rpm [rpm]": cmp_rps * 60,
                "pr_cmp [-]": ratio_P_cmp,
                "eta_v [-]": eta.eta_v,
                "eta_ov [-]": eta.eta_ov,
                "f_loss [-]": eta.f_loss,
                "n_star [-]": cmp_rps / self.rps_rated,
                "h_ref_evap_sat [J/kg]": props_si("H", "P", cs.get("P_ref_cmp_in [Pa]", 1e5), "Q", 1, self.ref),
                "h_ref_cond_sat_l [J/kg]": h_ref_exp_in,
                # Tank heat-exchanger closure: the approach the cycle ran at and
                # how far the condenser is from carrying the delivered duty.
                "dT_ref_tank [K]": dT_ref_tank,
                "tank_hx_residual [W]": tank_hx_residual,
                "Q_ref_tank [W]": Q_ref_tank,
                "Q_ref_ground [W]": Q_ref_ground,
                "Q_bhe [W]": Q_bhe,
                "E_cmp [W]": E_cmp,
                "Q_cmp_loss [W]": state["Q_cmp_loss"],
                "E_pmp [W]": loop["E_pmp"],
                "E_tot [W]": E_cmp + loop["E_pmp"],
                "cop_ref [-]": (Q_ref_tank / E_cmp) if E_cmp > 0 else np.nan,
                "cop_sys [-]": (Q_ref_tank / (E_cmp + loop["E_pmp"])) if (E_cmp + loop["E_pmp"]) > 0 else np.nan,
            }
        )
        ground_result_diagnostics(
            active_result,
            self._ground_settings,
            loop,
            ground_flow_ratio,
            UA_ground_actual,
            Q_ground_actual,
            Q_ref_ground,
            spare_area=spare_evaporator_area(self, dT_ref_ground, APPROACH_MIN_K),
        )
        return active_result

    def _solve_ground_flow_point(
        self,
        ratio: float,
        T_tank_w: float,
        Q_tank_load: float,
        T0: float,
        flow_state: dict,
        wall_K: float | Callable[[float], float] | None,
    ) -> dict:
        def evaluate(approach: float) -> dict | None:
            if wall_K is None:
                try:
                    return self._calc_state(
                        approach,
                        T_tank_w,
                        Q_tank_load,
                        T0,
                        flow_state=flow_state,
                        ground_flow_ratio=ratio,
                    )
                except (ValueError, OverflowError, ZeroDivisionError):
                    return None
            return close_ground_temperature(
                lambda temperature: self._calc_state(
                    approach,
                    T_tank_w,
                    Q_tank_load,
                    T0,
                    flow_state=flow_state,
                    ground_flow_ratio=ratio,
                    source_temperature_K=temperature,
                ),
                wall_K,
                self.n_boreholes,
                self.H_b,
            )

        result = solve_ground_approach(
            evaluate, "Q_ref_tank [W]", Q_tank_load, (evaporator_approach_min(self, 1.0), EVAPORATOR_APPROACH_MAX_K)
        )
        if result.get("failure_reason") == "cycle_invalid" and self._last_pr_event is not None:
            result["failure_reason"] = "pressure_ratio_limit"
        return result

    @superheat_rule(solved_ground_point)
    def _solve_ground_flow(
        self,
        T_tank_w: float,
        Q_tank_load: float,
        T0: float,
        *,
        flow_state: dict,
        ground_flow_ratio: float | None = None,
        T_bhe_wall: float | None = None,
        wall_response: Callable[[float], float] | None = None,
    ) -> dict:
        if Q_tank_load <= 0:
            row = self._calc_state(5, T_tank_w, 0, T0, flow_state=flow_state)
            assert row is not None
            row.update({"failure_reason": "none", "hx_feasible": True})
            return row
        wall_K = (
            wall_response if wall_response is not None else (cu.C2K(T_bhe_wall) if T_bhe_wall is not None else None)
        )
        selected = select_ground_flow(
            lambda ratio: self._solve_ground_flow_point(ratio, T_tank_w, Q_tank_load, T0, flow_state, wall_K),
            self._ground_settings,
            ground_flow_ratio,
        )
        if "h_ref_cmp_in [J/kg]" not in selected:
            off = self._calc_state(5, T_tank_w, 0, T0, flow_state=flow_state) or {}
            off.update(selected)
            selected = off
        if selected.get("hp_is_on") and selected.get("failure_reason") == "none":
            detail = unphysical_cycle_detail(selected, self.hp_capacity)
            if detail is not None:
                selected = self._failed_cycle_result(T_tank_w, T0, flow_state, "cycle_invalid", detail)
            elif (envelope := envelope_violation(selected, self)) is not None:
                selected = self._failed_cycle_result(T_tank_w, T0, flow_state, envelope)
        return selected

    def _infeasible_cycle_reason(self) -> str:
        """Reason for a ``None`` cycle: the pressure-ratio ceiling or plain infeasibility."""
        event = getattr(self, "_last_pr_event", None)
        return "pr_above_max" if event is not None and event[0] == "pr_above_max" else "cycle_invalid"

    @superheat_rule(solved_point)
    def _optimize_operation(
        self,
        T_tank_w: float,
        Q_tank_load: float,
        T0: float,
        *,
        flow_state: dict,
        source_temperature_K: float | None = None,
    ) -> CycleSolveOutcome:
        """Solve the evaporator approach at which the ground HX carries the cycle.

        The approach is at least the one the superheat needs
        (:mod:`tmhp._superheat`): a heat exchanger that would carry the cycle
        at a smaller one runs there with area to spare.

        Returns a :class:`CycleSolveOutcome`; on failure it names the reason
        instead of swallowing it, so callers can report the step.
        ``source_temperature_K`` is the fluid temperature entering the heat
        pump (default: the model's current ``T_bhe_f_out_K``).

        A request the cycle cannot meet is a failed outcome, never an
        exception: no approach gives a cycle (``cycle_invalid`` or
        ``pr_above_max``), none balances the ground HX
        (``hx_not_converged``), the solved cycle is not an operating point
        (``cycle_invalid`` with ``detail``) or lies outside the compressor
        envelope (the envelope's reason), or the search did not settle
        (``optimizer_failed``). A numerical failure -- ``ValueError``
        (CoolProp, SciPy), ``RuntimeError`` (a SciPy root finder out of
        iterations) or ``ArithmeticError`` (``FloatingPointError`` under
        ``np.errstate``, ``OverflowError``, ``ZeroDivisionError``) -- is
        such a failed outcome: a ``ValueError`` while bracketing the
        approach is ``hx_not_converged`` or the no-cycle reason, every other
        one ``optimizer_failed``. Any other exception (``KeyError``,
        ``TypeError``, ``AttributeError``, ...) is a code error and
        propagates (#283). Effects: sets ``_opt_evals`` and, through
        :meth:`_calc_state`, ``_last_pr_event``.
        """
        from scipy.optimize import brentq

        self._opt_evals = 0
        evaluable = above_ceiling = False

        def _objective(dT_ground):
            nonlocal evaluable, above_ceiling
            self._opt_evals += 1
            above_ceiling = False
            perf = self._calc_state(
                dT_ref_ground=dT_ground,
                T_tank_w=T_tank_w,
                Q_tank_load=Q_tank_load,
                T0=T0,
                flow_state=flow_state,
                source_temperature_K=source_temperature_K,
            )
            if perf is None:
                above_ceiling = self._infeasible_cycle_reason() == "pr_above_max"
                raise ValueError(f"Cycle impossible at dT_ground={dT_ground}")

            err = perf.get("source_hx_residual [W]", np.nan)
            if np.isnan(err):
                raise ValueError(f"NaN error at dT_ground={dT_ground}")

            evaluable = True
            return err

        def failed(reason: str, detail: str | None = None) -> CycleSolveOutcome:
            """The failed outcome: no approach (NaN), ``reason`` and ``detail``."""
            return CycleSolveOutcome(False, float("nan"), reason, detail)

        try:
            bracket = approach_bracket(
                _objective,
                evaporator_approach_min(self, APPROACH_MIN_K),
                lambda: above_ceiling,
            )
        except ValueError:
            # Some approach gave a cycle, yet no approach in the searched
            # band (tmhp._source_boiler.approach_bracket) balances it
            # against the ground HX: the HX cannot carry the duty.
            # Otherwise no approach gave a cycle at all.
            return failed("hx_not_converged" if evaluable else self._infeasible_cycle_reason())
        except (RuntimeError, ArithmeticError):
            # An inner root finder (the compressor speed) out of iterations,
            # or the arithmetic of a state: the search did not settle.
            return failed("optimizer_failed")
        try:
            # Closed far below the energy-balance check that follows (0.01 W at
            # small duties): with the capacity-scaled source conductance an
            # approach known to 1e-4 K leaves about 0.1 W open.
            opt_x = (
                bracket[0]
                if bracket[0] == bracket[1]
                else brentq(_objective, *bracket, xtol=1e-9, rtol=1e-12, maxiter=100)
            )
            final = self._calc_state(
                opt_x, T_tank_w, Q_tank_load, T0, flow_state=flow_state, source_temperature_K=source_temperature_K
            )
            if final is None:
                return failed(self._infeasible_cycle_reason())
            if not final.get("converged_rps", False):
                # The reference operating speed did not converge.
                return failed("optimizer_failed")
            # Use the existing ground-HX feasibility tolerance, including for
            # the default constant-flow path.
            residual = float(final["source_hx_residual [W]"])
            required = float(final["Q_ref_ground [W]"])
            if not (math.isfinite(residual) and math.isfinite(required) and required > 0):
                # The ground heat exchanger has no finite energy balance.
                return failed("hx_not_converged")
            if not source_carries_cycle(self, opt_x, residual, required):
                # The ground heat exchanger did not close the energy balance.
                return failed("hx_not_converged")
            detail = unphysical_cycle_detail(final, self.hp_capacity)
            if detail is not None:
                # The solved cycle is not an operating point.
                return failed("cycle_invalid", detail)
            envelope = envelope_violation(final, self)
            if envelope is not None:
                # The solved cycle is outside the compressor envelope.
                return failed(envelope)
            return CycleSolveOutcome(True, float(opt_x), "none", state=final)
        except (ValueError, RuntimeError, ArithmeticError):
            # The cycle existed but the search did not settle: brentq ran out
            # of iterations (RuntimeError) or met an approach without a cycle
            # (ValueError), or CoolProp / the arithmetic of the state or of
            # its checks failed.
            return failed("optimizer_failed")

    def _failed_cycle_result(
        self, T_tank_w: float, T0: float, flow_state: dict, reason: str, detail: str | None = None
    ) -> dict:
        """Off-mode row for a step the heat pump was asked to run but could not.

        No heat, no power, no COP: the compressor did not run. ``hp_is_on`` is
        ``False`` and ``failure_reason`` carries why.
        """
        result = self._calc_state(5.0, T_tank_w, 0.0, T0, flow_state=flow_state) or {}
        result.update({"hp_is_on": False, "converged": False, "failure_reason": reason})
        if detail is not None:
            result["failure_detail"] = detail
        return result

    def _thermostat_call(self, ctx: StepContext, is_on_prev: bool) -> bool:
        """Thermostat call for heat at the start of the step.

        Hysteresis on the tank temperature with the operating schedule
        applied (and no call when ``hp_capacity`` is below the off
        tolerance). :func:`tmhp.dynamic_context.resolve_step_operation`
        follows the call through the step.
        """
        call = determine_heat_source_on_off(
            T_tank_w_C=cu.K2C(ctx.T_tank_w_K),
            T_lower=self.T_tank_w_lower_bound,
            T_upper=self.T_tank_w_upper_bound,
            is_on_prev=is_on_prev,
            hour_of_day=ctx.hour_of_day,
            on_schedule=self.hp_on_schedule,
        )
        return call and self.hp_capacity > self.Q_tank_LOAD_OFF_TOL

    def _step_flow_state(self, ctx: StepContext, T_tank_w: float) -> dict:
        """Mixing-valve flows of the step evaluated at tank temperature ``T_tank_w`` [°C]."""
        # The step-start temperature keeps its exact Kelvin value.
        T_tank_w_K = ctx.T_tank_w_K if T_tank_w == cu.K2C(ctx.T_tank_w_K) else cu.C2K(T_tank_w)
        return self._calc_tank_flow_context(
            dV_mix_w_out=ctx.dV_mix_w_out,
            T_tank_w_K=T_tank_w_K,
            T_tank_w_in_K=ctx.T_sup_w_K,
            T_mix_w_out_K=self.T_mix_w_out_K,
        )

    def _ground_flow_result(
        self, ctx: StepContext, T_tank_w: float, Q_tank_load: float, runtime_fraction: float = 1.0
    ) -> dict:
        """Coupled ground-flow solve (``ground_flow_control`` active) for one request.

        The fluid-to-wall resistance and the loop temperature difference act
        on the running extraction inside the flow solve. The wall they start
        from is that of :meth:`_running_wall_K`: with the steady borehole the
        step mean under the step-average load (a compressor that runs
        ``runtime_fraction`` of the step loads the ground with that fraction
        of its running extraction, #108), with the dynamic borehole the mean
        over the run under the running load.
        """
        preview = getattr(self._ground_coupler, "preview_wall_temperature_rise", None)
        if preview is None:
            raise ValueError("Coupled ground flow requires a coupler with preview_wall_temperature_rise")
        fraction = min(1.0, max(0.0, float(runtime_fraction)))

        def wall_response(q_total):
            return self._running_wall_K(ctx.n, q_total, fraction * q_total, fraction)

        return self._solve_ground_flow(
            T_tank_w,
            Q_tank_load,
            cu.K2C(ctx.T0_K),
            flow_state=self._step_flow_state(ctx, T_tank_w),
            wall_response=wall_response,
        )

    def _off_cycle_result(self, ctx: StepContext, T_tank_w: float) -> dict:
        """Off-mode row (compressor stopped, nothing asked of it) at ``T_tank_w`` [°C]."""
        if self._ground_settings["active"]:
            return self._ground_flow_result(ctx, T_tank_w, 0.0)
        flow_state = self._step_flow_state(ctx, T_tank_w)
        perf = self._calc_state(5.0, T_tank_w, 0.0, cu.K2C(ctx.T0_K), flow_state=flow_state) or {}
        perf.update({"converged": True, "failure_reason": "none"})
        return perf

    def _solve_cycle_at(
        self, ctx: StepContext, T_tank_w: float, runtime_fraction: float = 1.0, Q_request: float | None = None
    ) -> dict:
        """Cycle delivering ``hp_capacity`` to a tank at ``T_tank_w`` [°C].

        A running result, or an off-mode row (no heat to the tank, no heat
        from the ground, no power) carrying the reason the call could not run.
        The condenser heat is what the solved cycle delivers, never the
        requested capacity. ``runtime_fraction`` is the expected run time of
        the step, for the coupled ground-flow path (see
        :meth:`_ground_flow_result`). Outside the discharge limit the step
        runs at the largest duty inside it, as ``analyze_steady`` does
        (:func:`reduce_duty_within_envelope`), and likewise at the largest
        duty that keeps the ground-loop liquid on its freezing limit
        (:meth:`_duty_within_limits`). ``Q_request`` [W] is another duty to
        ask for than the nameplate (the stretch a reduced-duty step runs on
        the condensing limit).
        """
        return self._duty_within_limits(
            ctx, T_tank_w, lambda q: self._solve_cycle_at_duty(ctx, T_tank_w, q, runtime_fraction), Q_request
        )

    def _refusal_at(self, ctx: StepContext, T_tank_w: float, runtime_fraction: float) -> str | None:
        """Why no duty runs for a tank (the water around the coil) at ``T_tank_w`` [°C], ``None`` where one does.

        What :meth:`_solve_cycle_at` would say, without closing on the largest duty that runs. Where the loop's
        liquid is below its limit at a duty that runs otherwise it is asked itself: a narrow band of duties between
        the two limits is one it does not find.
        """

        def at_duty(q: float) -> dict:
            return self._solve_cycle_at_duty(ctx, T_tank_w, q, runtime_fraction)

        result = reduce_duty_within_envelope(self, at_duty(self.hp_capacity), at_duty, self.hp_capacity, any_duty=True)
        if freeze_violation(result, self.source_fluid) is not None:
            result = self._solve_cycle_at(ctx, T_tank_w, runtime_fraction)
        return None if delivered_tank_heat(result) > 0.0 else limit_behind(result)

    # ---- reduced-duty charging (condensing_limit_control="reduce_duty") ----

    def _duty_line(self) -> tuple[float, float] | None:
        """Duty the condensing limit lets the running compressor deliver: ``(T_zero_C, K)`` of ``K (T_zero_C - T)``.

        ``K_tank_hx (T_reach - T)`` (:func:`condensing_tank_reach`); ``None``
        without a condensing limit.
        """
        T_reach = condensing_tank_reach(self)
        return None if T_reach is None else (T_reach, self.K_tank_hx)

    def _charge_stretch(self, ctx: StepContext) -> tuple[float | None, str | None]:
        """The stretch on the condensing limit in this step: its smallest continuous duty [W], or what withholds it.

        The duty is :func:`smallest_duty_on_condensing_limit` with the step's
        cycle at the lowest duty that runs, against the ground as this step
        finds it (the compressor running the whole step at that duty). It is
        returned with ``None`` when the condensing limit governs the stretch
        from the nameplate duty down to it (:func:`condensing_stretch`,
        three cycles against the same ground, each running the whole step).
        Otherwise reduced-duty charging is withheld: ``None`` and what
        withholds it. The ground is another one in every step, so both are
        kept for the step only.
        """
        cached = self._charge_stretch_cache
        if cached is None or cached[0] != ctx.n:
            line = self._duty_line()
            assert line is not None
            T_zero, K = line
            cached = (
                ctx.n,
                *condensing_stretch(
                    lambda T_tank_w, q: self._solve_cycle_at(ctx, T_tank_w, 1.0, q),
                    *line,
                    self.hp_capacity,
                    lambda: smallest_duty_on_condensing_limit(
                        self,
                        lambda T_tank_w: smallest_continuous_duty(
                            self,
                            lambda q: self._solve_cycle_at_duty(ctx, T_tank_w, q),
                            at_most=K * (T_zero - T_tank_w),
                        ),
                        line,
                        lambda T_tank_w, q: self._solve_cycle_at_duty(ctx, T_tank_w, q),
                    ),
                ),
            )
            self._charge_stretch_cache = cached
        return cached[1], cached[2]

    def _solve_cycle_on_limit(
        self, ctx: StepContext, T_tank_w: float, Q_request: float, runtime_fraction: float
    ) -> dict:
        """Cycle of the stretch a step runs on the condensing limit: ``Q_request`` [W] at ``T_tank_w`` [°C]."""
        result = self._solve_cycle_at(ctx, T_tank_w, runtime_fraction, Q_request)
        return on_condensing_limit(self, result, self.hp_capacity)

    def _duty_within_limits(
        self,
        ctx: StepContext,
        T_tank_w: float,
        at_duty: Callable[[float], dict],
        Q_request: float | None = None,
    ) -> dict:
        """``hp_capacity``, or the largest duty below it inside the envelope and the freezing limit.

        ``at_duty(q)`` is the step's cycle at duty ``q`` [W]. The compressor
        envelope reduces first (:func:`reduce_duty_within_envelope`); the
        result is then held on the source fluid's operating limit
        (:func:`tmhp.source_fluid.limit_duty_to_source_freeze`), each duty it
        tries being reduced into the envelope the same way. A step that no
        duty saves is the off row with ``failure_reason =
        "source_fluid_freezing"``; such steps and the reduced ones are counted
        in the run's end-of-run warning (:mod:`tmhp.operating_limits`).
        """

        request = self.hp_capacity if Q_request is None else float(Q_request)

        def within_envelope(q: float) -> dict:
            return reduce_duty_within_envelope(self, at_duty(q), at_duty, q)

        return limit_duty_to_source_freeze(
            self,
            within_envelope(request),
            within_envelope,
            request,
            lambda detail: self._failed_cycle_result(
                T_tank_w, cu.K2C(ctx.T0_K), self._step_flow_state(ctx, T_tank_w), SOURCE_FLUID_FREEZING, detail
            ),
        )

    def _solve_cycle_at_duty(
        self, ctx: StepContext, T_tank_w: float, Q_tank_load: float, runtime_fraction: float = 1.0
    ) -> dict:
        """:meth:`_solve_cycle_at` for a requested duty ``Q_tank_load`` [W]."""
        if self._ground_settings["active"]:
            return self._ground_flow_result(ctx, T_tank_w, Q_tank_load, runtime_fraction)

        T0_C = cu.K2C(ctx.T0_K)
        flow_state = self._step_flow_state(ctx, T_tank_w)
        opt_res, solved = self._solve_at_step_source(ctx, T_tank_w, Q_tank_load, T0_C, flow_state, runtime_fraction)
        if solved is None:
            # The compressor did not run: no condenser heat to the tank, no
            # heat drawn from the ground, no power.
            reason = opt_res.failure_reason if not opt_res.success else "cycle_invalid"
            return self._failed_cycle_result(T_tank_w, T0_C, flow_state, reason, opt_res.detail)
        solved.update({"converged": True, "failure_reason": "none"})
        return solved

    def _running_source_K(self, n: int, Q_bhe_run: float, fraction: float, R_b: float, m_cp_b: float) -> float:
        """Fluid temperature leaving the borefield while the compressor extracts ``Q_bhe_run`` [W].

        The same relations :meth:`_compute_bhe_superposition` reports the
        running fluid with: the wall of :meth:`_running_wall_K` (the
        coupler's uncommitted preview, a compressor running ``fraction`` of
        the step), and the fluid-to-wall resistance and the loop temperature
        difference acting on the running net extraction.
        """
        Q_inj = float(self._ground_injection_W())
        T_wall_K = self._running_wall_K(n, Q_bhe_run - Q_inj, fraction * Q_bhe_run - Q_inj, fraction)
        return self._borehole_fluid_K(T_wall_K, Q_bhe_run - Q_inj, R_b, m_cp_b)[2]

    def _running_wall_K(self, n: int, Q_run: float, Q_avg: float, fraction: float) -> float:
        """Wall temperature [K] the running fluid of step ``n`` is computed from (uncommitted).

        ``Q_run`` [W] is the net field load while the compressor runs,
        ``Q_avg`` [W] its average over the step, ``fraction`` the part of the
        step the compressor runs.

        *Steady borehole* (and any coupler without a run window): the step
        mean of the wall under ``Q_avg``. The wall of a borehole without heat
        capacity hardly moves within a step, and the fluid follows the
        running load at once through ``q' R_b``.

        *Dynamic borehole* (a fluid-referenced response, see
        :mod:`tmhp.ground_coupling`): the mean over the run,
        ``[t_n, t_n + fraction·dt]``, under ``Q_run``. The response then
        cancels the ``q' R_b`` and ``Q / (2 m c_p)`` the host applies to the
        same ``Q_run``, so the running fluid starts from the fluid of the
        step before and is continuous in ``fraction``. With the step-average
        load only that share would cancel, and ``(1 − fraction)`` of the
        steady drop would appear at once. The run is taken as one block at
        the start of the step; the history keeps the step-average load.
        """
        window = self._run_window
        if window is not None:
            q_run = calc_borefield_linear_load(Q_run, self.n_boreholes, self.H_b)
            return float(self.Ts_K - window(n, self.time, q_run, fraction * self.dt))
        preview = self._ground_coupler.preview_wall_temperature_rise  # type: ignore[attr-defined]
        q_avg = calc_borefield_linear_load(Q_avg, self.n_boreholes, self.H_b)
        return float(self.Ts_K - float(preview(n, self.time, q_avg)))

    def _source_drop_K(
        self, n: int, cycle: Mapping[str, Any], solved_for: float, runs_for: float, as_first_resolved: bool
    ) -> float:
        """How much colder [K] the loop's liquid is in step ``n`` if the compressor runs ``runs_for`` of it.

        Than at the part ``solved_for`` that ``cycle`` was solved for, at the extraction of ``cycle``: the wall of
        :meth:`_running_wall_K` moves, the drop from the wall to the liquid is that of the running extraction in
        both. 0 for a coupler without a preview, whose cycle reads the liquid of the step before.

        0 also for a step no limit acts in: as its first events give it (``as_first_resolved``), with a cycle that
        delivers the nameplate duty and whose liquid stays above its operating limit on the longer run. Only the
        confirmation by the implicit tank balance can have changed its run time, and it keeps the source it was
        solved for.
        """
        if getattr(self._ground_coupler, "preview_wall_temperature_rise", None) is None:
            return 0.0
        Q_run, Q_inj = float(cycle.get("Q_bhe [W]", 0.0)), float(self._ground_injection_W())
        before, after = (self._running_wall_K(n, Q_run - Q_inj, f * Q_run - Q_inj, f) for f in (solved_for, runs_for))
        drop = before - after
        full_duty = not cycle.get("capacity_binding") and delivered_tank_heat(cycle) >= self.hp_capacity * (1.0 - 1e-9)
        if as_first_resolved and full_duty:
            coldest = float(cycle.get("T_bhe_f_in [°C]", math.nan))
            return drop if coldest - drop < self.source_fluid.limit_C else 0.0
        return drop

    def _above_freezing_K(self, cycle: Mapping[str, Any]) -> float:
        """How far [K] the loop's liquid of ``cycle`` is above its operating limit; infinite for a cycle without one."""
        coldest = float(cycle.get("T_bhe_f_in [°C]", math.nan)) if delivered_tank_heat(cycle) > 0.0 else math.nan
        return coldest - self.source_fluid.limit_C if math.isfinite(coldest) else math.inf

    def _solve_at_step_source(
        self,
        ctx: StepContext,
        T_tank_w: float,
        Q_tank_load: float,
        T0_C: float,
        flow_state: dict,
        runtime_fraction: float,
    ) -> tuple[CycleSolveOutcome, dict | None]:
        """Cycle of a step, fed with the ground fluid its own extraction produces (#96 G1).

        The evaporator used to read the fluid temperature the previous step
        left behind, so a row could report an evaporating temperature above
        its own source fluid. The cycle and the borefield are now closed
        inside the step (:func:`tmhp._source_boiler.close_source_temperature`).
        A ground coupler without ``preview_wall_temperature_rise`` (a legacy
        external backend) cannot evaluate an uncommitted load; with it the
        cycle keeps reading the previous step's outlet.
        """

        def solve(T_source_K: float | None) -> tuple[CycleSolveOutcome, dict | None]:
            opt = self._optimize_operation(
                T_tank_w, Q_tank_load, T0_C, flow_state=flow_state, source_temperature_K=T_source_K
            )
            if not opt.success:
                return opt, None
            return opt, self._calc_state(
                opt.x, T_tank_w, Q_tank_load, T0_C, flow_state=flow_state, source_temperature_K=T_source_K
            )

        if getattr(self._ground_coupler, "preview_wall_temperature_rise", None) is None:
            return solve(None)
        fraction = min(1.0, max(0.0, float(runtime_fraction)))
        loop = ground_flow_state(self._ground_settings, 1.0)
        m_cp_b = self.source_fluid.cp * self.source_fluid.rho * loop["dV"]

        def outlet_K(result: dict) -> float:
            return self._running_source_K(ctx.n, float(result["Q_bhe [W]"]), fraction, loop["R_b"], m_cp_b)

        # First guess: the extraction of a COP-4 cycle at this duty.
        Q_guess = max(0.0, rated_source_heat(Q_tank_load) - loop["E_pmp"])
        outcome, solved = close_source_temperature(
            solve,
            outlet_K,
            self._running_source_K(ctx.n, Q_guess, fraction, loop["R_b"], m_cp_b),
            self._running_source_K(ctx.n, 0.0, fraction, loop["R_b"], m_cp_b),
        )
        if solved is None and outcome.success:
            # Every cycle solve succeeded but the loop did not close.
            outcome = CycleSolveOutcome(False, float("nan"), "hx_not_converged")
        return outcome, solved

    # =============================================================
    # Hooks
    # =============================================================

    def _get_activation_flags(self, hour_of_day: float) -> dict[str, bool]:
        return activation_flags(self.stc, hour_of_day)

    def _needs_solar_input(self) -> bool:
        return self.stc is not None or self.pv is not None

    def _build_residual_fn(
        self,
        ctx: StepContext,
        ctrl: ControlState,
        dt_s: float,
        T_tank_w_in_K_n: float,
        T_sup_w_K_n: float,
        tank_level: float,
        sub_states: dict,
    ):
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
        ctx: StepContext,
        ctrl: ControlState,
        dt: float,
        T_tank_w_in_K: float,
    ) -> dict[str, dict]:
        return step_subsystems(self._subsystems, ctx, ctrl, dt, T_tank_w_in_K)

    def _augment_results(
        self,
        r: dict,
        ctx: StepContext,
        ctrl: ControlState,
        sub_states: dict[str, dict],
        T_solved_K: float,
    ) -> dict:
        return assemble_subsystem_results(self._subsystems, r, ctx, ctrl, sub_states, T_solved_K)

    def _postprocess(self, df: pd.DataFrame) -> pd.DataFrame:
        return self.postprocess_exergy(df)

    def _assemble_core_results(
        self,
        ctx: StepContext,
        ctrl: ControlState,
        T_solved_K: float,
        level_solved: float,
        perf: dict,
        flow_state: dict,
    ) -> dict:
        r = perf.copy()
        r["T_tank_w [°C]"] = cu.K2C(T_solved_K)
        r["T0 [°C]"] = cu.K2C(ctx.T0_K)
        r["hp_is_on"] = ctrl.is_on

        Q_tank_loss = self.UA_tank_wall * (T_solved_K - self.T_sur_K)
        # The mains water of this step (T_sup_w_schedule, or the constructor's T_tank_w_in), as the tank was solved.
        r["T_tank_w_in [°C]"] = cu.K2C(ctx.T_sup_w_K)
        mix = calc_mixing_valve_temp(T_solved_K, ctx.T_sup_w_K, self.T_mix_w_out_K)
        T_mix_K = mix["T_mix_w_out_K"]
        r["T_mix_w_out [°C]"] = cu.K2C(T_mix_K)

        # The mixed water delivered: the demand, less what a level-varying tank
        # stopped at its lowest level could not supply.
        dV_mix_w_out = flow_state["dV_mix_w_out"]
        r["Q_tank_loss [W]"] = Q_tank_loss
        r["dV_mix_w_out [m3/s]"] = dV_mix_w_out
        r["dV_tank_w_in [m3/s]"] = flow_state["dV_tank_w_in"]
        r["dV_tank_w_out [m3/s]"] = flow_state["dV_tank_w_out"]
        r["dV_mix_sup_w_in [m3/s]"] = flow_state["dV_mix_sup_w_in"]
        r["tank_level [-]"] = 1.0  # lumped capacitance

        if not self.tank_always_full or (self.tank_always_full and self.prevent_simultaneous_flow):
            r["tank_level [-]"] = level_solved
            r["dV_mix_w_out_unmet [m3/s]"] = flow_state.get("dV_mix_w_out_unmet", 0.0)

        if self._tank is not None and self._tank_step is not None:
            # Multi-node tank: T_tank_w is the volume average (what the stored
            # energy and the thermostat use). The water accounts use what the
            # tank step itself did: its wall loss and the temperature of the
            # water that left the top, which is also what the mixing valve got.
            tank = self._tank_step
            T_out_K = cu.C2K(tank["T_draw_out"])
            alp = flow_state["alp"]
            r["Q_tank_loss [W]"] = tank["Q_loss"]
            T_mix_K = alp * T_out_K + (1.0 - alp) * tank["T_makeup_K"]
            r["T_mix_w_out [°C]"] = cu.K2C(T_mix_K)
            r["T_tank_w_in [°C]"] = cu.K2C(tank["T_makeup_K"])
            r["T_tank_w_out [°C]"] = tank["T_draw_out"]
            r["T_tank_w_top [°C]"] = tank["T_top"]
            r["T_tank_w_bottom [°C]"] = tank["T_outlet"]
            # Highest condensing temperature of the step's run (the row's
            # T_ref_cond_sat_l is its mean); NaN on a step without a run.
            r[COIL_PEAK_KEY] = float(r.get(COIL_PEAK_KEY, math.nan)) if r.get("hp_is_on") else math.nan

        # Hot-water service: the heat the draw schedule asked for at the set
        # point and the part not delivered (water below the set point, or a
        # draw the tank could not supply).
        r.update(dhw_service_columns(ctx.dV_mix_w_out, dV_mix_w_out, T_mix_K, self.T_mix_w_out_K, ctx.T_sup_w_K))
        if not dV_mix_w_out > 0.0:
            # Nothing is drawn: there is no mixed water, so it has no temperature (as ASHPB).
            r["T_mix_w_out [°C]"] = math.nan

        # A diagnostic of the steady solve, not a time-series quantity: keep it
        # on the analyze_steady dict and out of the dynamic frame.
        # `failure_reason` stays: it is always a string, one per step. The
        # capacity keys, `capacity_clamped` with them, are on every step
        # (_complete_dynamic_row).
        r.pop("failure_detail", None)

        return self._complete_dynamic_row(r, ctx)

    #: Keys a running ``analyze_steady`` row has and an off or failed one lacks, with that row's value.
    _STEADY_ROW_DEFAULTS: dict[str, Any] = {
        "eta_v [-]": math.nan,
        "eta_ov [-]": math.nan,
        "f_loss [-]": math.nan,
        "n_star [-]": math.nan,
        "pr_cmp [-]": math.nan,
        "dT_ref_tank [K]": math.nan,
        "tank_hx_residual [W]": math.nan,
        "failure_detail": None,
    }

    #: Keys a running step has and an off step lacks, with the off step's value.
    _DYNAMIC_ROW_DEFAULTS: dict[str, Any] = {
        **{key: value for key, value in _STEADY_ROW_DEFAULTS.items() if key != "failure_detail"},
        "dT_ref_superheat [K]": math.nan,
        "quality_ref_cmp_in [-]": math.nan,
        "discharge_control": False,
    }

    def _complete_dynamic_row(self, r: dict, ctx: StepContext) -> dict:
        """The keys every step carries, whatever the step did (in place).

        Time at the start of the step (``time [s]``, ``time [h]``, as ASHP and
        GSHP), the capacity keys (:func:`tmhp._boiler_results.complete_capacity_keys`:
        the request is ``hp_capacity`` on a step the thermostat called the
        compressor, 0 otherwise), the running-only keys of
        :attr:`_DYNAMIC_ROW_DEFAULTS` and the condenser dew point.
        """
        complete_capacity_keys(r, step_request(r, self.hp_capacity), step_average=True)
        fill_missing(r, self._DYNAMIC_ROW_DEFAULTS)
        report_condenser_dew_point(r, self.ref)
        r["time [s]"] = float(ctx.current_time_s)
        r["time [h]"] = float(ctx.current_hour)
        return r

    def _complete_steady_result(self, result: dict, Q_ref_tank: float) -> dict:
        """The keys every ``analyze_steady`` row carries, whatever the point (in place).

        The capacity keys (``Q_request [W]`` is the requested ``Q_ref_tank``
        on every row), the running-only keys of :attr:`_STEADY_ROW_DEFAULTS` and
        the condenser dew point.
        """
        complete_capacity_keys(result, Q_ref_tank)
        fill_missing(result, self._STEADY_ROW_DEFAULTS)
        return report_condenser_dew_point(result, self.ref)

    def _ground_injection_W(self) -> float:
        """Heat other sources inject into the borehole field this step [W].

        Step average, extraction-negative in ``Q_bhe`` (a solar collector loop
        charging the ground returns it here). The base model has none.
        """
        return 0.0

    def _borehole_fluid_K(
        self, T_bhe_K: float, Q_load_W: float, R_b: float, m_cp_b: float
    ) -> tuple[float, float, float]:
        """Mean, inlet and outlet borehole fluid temperature [K] for a field load [W]."""
        q_unit = calc_borefield_linear_load(Q_load_W, self.n_boreholes, self.H_b)
        T_f_K = T_bhe_K - q_unit * R_b
        # Assume symmetrical temperature approach around average BHE fluid temperature
        dT_half = float((q_unit * self.total_borehole_length / m_cp_b) / 2) if m_cp_b > 0 else 0.0
        return T_f_K, T_f_K - dT_half, T_f_K + dT_half

    def _compute_bhe_superposition(
        self,
        n: int,
        time_arr: np.ndarray,
        hp_result: dict,
        hp_is_on: bool,
    ) -> None:
        """Ground response and borehole fluid temperatures for one step.

        Loads are kept by source. The compressor extracts only while it runs:
        its step average is the row's ``Q_bhe [W]``, its running extraction
        that divided by ``runtime_fraction [-]``. Heat other sources inject
        (:meth:`_ground_injection_W`) flows for the whole step. The borehole
        loop circulates at the source-loop flow whenever either load is on.

        - Ground history and wall (#108 step-mean response): the step-average
          net load.
        - Reported fluid temperatures ``T_bhe_f``/``_in``/``_out``: step-time
          averages. The fluid-to-wall drop (borehole resistance) and the loop
          temperature difference are linear in the load, so the average is the
          net average load's value; it is continuous in the run fraction and
          tends to the injection-only state as the compressor's run vanishes.
        - The cycle of the step was solved against the running fluid of this
          same step (:meth:`_solve_at_step_source`); no row reads the fluid
          of the step before it.
        - ``T_bhe_f*_running``: the fluid while the compressor runs (its
          running extraction net of the injection); NaN when it did not run.
          The source-side exergy of the evaporator uses these. They start
          from the wall of :meth:`_running_wall_K`, as the cycle did.
        - ``T_bhe``: the borehole wall, step mean. With the dynamic borehole
          the coupler's value is fluid-referenced (the wall that gives the
          dynamic fluid through the steady relations, which is what the
          fluid temperatures above are computed from); the reported wall is
          the coupler's ``borehole_wall_rise``.
        """
        Q_inj = float(self._ground_injection_W())
        ran = bool(hp_is_on)
        fraction = float(hp_result.get("runtime_fraction [-]", 1.0)) if ran else 0.0
        Q_hp_avg = float(hp_result.get("Q_bhe [W]", 0.0)) if ran else 0.0
        Q_net_avg = Q_hp_avg - Q_inj
        if Q_inj != 0.0:
            hp_result["Q_bhe [W]"] = Q_net_avg  # net field load, extraction-positive
        Q_bhe_unit = calc_borefield_linear_load(Q_net_avg, self.n_boreholes, self.H_b)
        running_load = ran and fraction > 0.0
        Q_run = Q_hp_avg / fraction - Q_inj if running_load else 0.0
        # The run's wall is a preview: read it before this step's load is recorded.
        T_run_wall_K = (
            self._running_wall_K(n, Q_run, Q_net_avg, fraction)
            if running_load and self._run_window is not None
            else None
        )

        # Ground thermal response (pulse-history temporal superposition) is
        # delegated to the swappable ground coupler; the default reproduces the
        # legacy single-g-function superposition byte-for-byte, while an injected
        # backend (e.g. geolink's network) replaces it with resolved
        # borehole-to-borehole superposition. See ground_coupling.py.
        coupler = self._ground_coupler
        dT_bhe = coupler.wall_temperature_rise(n, time_arr, Q_bhe_unit)

        # Fluid-referenced wall (the physical wall for a steady borehole).
        T_bhe_K = cu.C2K(self.Ts - dT_bhe)
        self.T_bhe = self.Ts - physical_wall_rise(coupler, n, time_arr, dT_bhe)
        R_b = hp_result.get("R_b_eff [mK/W]", self.R_b)
        m_cp_b = self.source_fluid.cp * self.source_fluid.rho * hp_result.get("dV_bhe_f [m3/s]", self.dV_b_f_m3s)
        self.Q_bhe = Q_bhe_unit * self.total_borehole_length

        T_bhe_f_K, self.T_bhe_f_in_K, T_bhe_f_out_K = self._borehole_fluid_K(T_bhe_K, Q_net_avg, R_b, m_cp_b)
        self.T_bhe_f = cu.K2C(T_bhe_f_K)
        self.T_bhe_f_in = cu.K2C(self.T_bhe_f_in_K)
        # Sync the Kelvin attribute too. _calc_state reads self.T_bhe_f_out_K to set
        # the evaporator condition; without this it stays at its __init__ default (Ts_K),
        # so in multi-step analyze_dynamic the evaporator/COP never follow the g-driven
        # ground temperature drift. (analyze_steady sets this attribute explicitly,
        # which is why only the dynamic path was affected.)
        self.T_bhe_f_out_K = T_bhe_f_out_K
        self.T_bhe_f_out = cu.K2C(T_bhe_f_out_K)

        # Apply BHE state to hp_result (so it is visible correctly)
        hp_result["T_bhe [°C]"] = self.T_bhe
        hp_result["T_bhe_f [°C]"] = self.T_bhe_f
        hp_result["T_bhe_f_in [°C]"] = self.T_bhe_f_in
        hp_result["T_bhe_f_out [°C]"] = self.T_bhe_f_out
        if running_load:
            run = self._borehole_fluid_K(T_bhe_K if T_run_wall_K is None else T_run_wall_K, Q_run, R_b, m_cp_b)
            running = tuple(cu.K2C(x) for x in run)
        else:
            running = (np.nan, np.nan, np.nan)
        hp_result["T_bhe_f_running [°C]"] = running[0]
        hp_result["T_bhe_f_in_running [°C]"] = running[1]
        hp_result["T_bhe_f_out_running [°C]"] = running[2]

    # =============================================================
    # Tank backends (swappable)
    # =============================================================

    def _solve_lumped_tank(
        self,
        ctx,
        ctrl,
        dt_s,
        T_sup_w_K_n,
        tank_level_solve,
        sub_states,
        dV_tank_w_out_prev,
    ):
        """Single-node tank: implicit solve of the energy balance over the step.

        Returns the end temperature, the flows of the step at that temperature
        and the end level. The reported flows and level are the ones the
        balance was solved with; they used to be the unlimited draw, so a tank
        drained below its make-up reported level 0 and water it did not hold
        (#96 T1: +9.9 kWh, +32 %, in 1 h).

        A solve that does not return a root is recovered by
        :func:`tmhp._tank_solve.recover_tank_temperature` with the same
        residual, so the heat pump, the draw-off, the loss and the subsystem
        heat stay in the balance, and a step that cannot be solved is named in
        a warning instead of being replaced silently.
        """
        res_fn = self._build_residual_fn(
            ctx=ctx,
            ctrl=ctrl,
            dt_s=dt_s,
            T_tank_w_in_K_n=T_sup_w_K_n,
            T_sup_w_K_n=T_sup_w_K_n,
            tank_level=tank_level_solve,
            sub_states=sub_states,
        )
        T_solved_K = solve_lumped_tank(
            res_fn,
            ctx.T_tank_w_K,
            T_start_K=ctx.T_tank_w_K,
            dt=dt_s,
            C_curr=self.C_tank * max(TANK_LEVEL_MIN, ctx.tank_level),
            C_next=self.C_tank * max(TANK_LEVEL_MIN, tank_level_solve),
            C_tank=self.C_tank,
            who=type(self).__name__,
            step=ctx.n,
        )

        # Flows and end level the solved balance carried
        # (tmhp.dynamic_context.tank_step_flows, the function the residual
        # itself uses): a level-varying tank stops the draw at TANK_LEVEL_MIN
        # and the make-up at full, and what the draw could not supply is unmet
        # hot water. An always-full tank takes in what it gives.
        flows = tank_step_flows(T_solved_K, ctx, ctrl, dt_s, T_sup_w_K_n, self.T_mix_w_out_K, self.V_tank_full)
        return T_solved_K, flows.as_flow_state(), flows.level_next

    # ---- multi-node tank ("stratified", "hybrid") -----------------------------

    def _tank_is_one_mixed_node(self) -> bool:
        """A one-node stratified tank is the fully mixed (lumped) tank; a one-node hybrid tank is plug flow."""
        return isinstance(self._tank, StratifiedTank) and self._tank.n == 1

    def _condenser_ua(self) -> np.ndarray:
        """Conductance of the condenser in each tank node [W/K].

        ``K_tank_hx`` (the heat the tank heat exchanger carries per kelvin
        above the tank water) spread evenly over the nodes (a coil spanning
        the tank), or all of it at ``condenser_node``. With circulating water
        this lumps the plate condenser's water loop into the nodes it would
        draw from: the multi-node tank does not model the loop itself.
        """
        assert self._tank is not None
        n = self._tank.n
        if self.condenser_node is None:
            return np.full(n, self.K_tank_hx / n)
        ua = np.zeros(n)
        ua[self.condenser_node] = self.K_tank_hx
        return ua

    @staticmethod
    def _condensing_level(T_nodes: np.ndarray, ua: np.ndarray, q: float) -> float:
        """Condensing temperature [°C] at which the coil passes ``q`` [W] to these nodes.

        The ``L`` with ``Σ ua_i·(L − T_i)⁺ = q``: the coil heats only the nodes
        colder than the refrigerant, so the colder the water around it, the
        lower the condensing temperature the duty needs.
        """
        has = ua > 0.0
        order = np.argsort(T_nodes[has], kind="stable")
        T_sorted, ua_sorted = T_nodes[has][order], ua[has][order]
        ua_cum = np.cumsum(ua_sorted)
        level = (q + np.cumsum(ua_sorted * T_sorted)) / ua_cum  # with the j+1 coldest nodes heated
        for j in range(T_sorted.size - 1):
            if level[j] <= T_sorted[j + 1]:
                return float(level[j])
        return float(level[-1])

    def _coil_run_levels(
        self, T_mean_C: float, q: float, run_s: float, draw_flow: float, T_makeup_C: float
    ) -> tuple[float, float]:
        """Mean and highest condensing level [°C] of the step's run: ``run_s`` seconds at duty ``q`` [W].

        A compressor that runs through a step condenses against water that
        warms (or, with a draw bringing cold water to the coil, cools) while it
        runs, and its condensing temperature follows: at each moment it is the
        level of the node profile then (:meth:`_condensing_level`). The power
        of a step is the mean of the power along that path, which is, to first
        order, the power at the path's mean condensing temperature -- not at
        the temperature the run ends on. That is what the lumped tank does: it
        solves the cycle at the mean tank temperature of the run
        (``T_on_mean_C`` of :func:`tmhp.dynamic_context.resolve_step_operation`),
        here ``T_mean_C``.

        The level is that mean tank temperature plus how far the coil's level
        lies above the tank's mean, and that distance is what the node
        profile adds: ``q / K_tank_hx`` in a mixed tank, less with cold water
        around the coil, more with a coil in hot water (a top coil). It is
        read from trial tank steps (:meth:`StratifiedTank.preview`) that run
        the coil at ``q`` from the tank as it stands, with the step's draw:
        after each of :data:`NODAL_RUN_INTERVALS` equal parts of the run,
        averaged by Simpson's rule. (The thermostat's mean, not the trial's,
        carries the tank: the run may start late in the step or in several
        parts, which the thermostat's events resolve and one trial run does
        not.) The run time past the envelope stop (:meth:`_envelope_stop`) is
        not such a run: the compressor then holds the coil's water at the
        cut-out, where duty ``q`` condenses at ``cutout + q / K_tank_hx``.

        No level is taken above the condensing limit
        (``cutout + hp_capacity / K_tank_hx``): the in-step thermostat stops
        the run, or holds it, when the water around the coil gets there.
        (Where the discharge or the pressure-ratio limit ends the run, the
        water itself is what does not pass ``cutout``, so the highest level is
        that of the duty asked about, ``cutout + q / K_tank_hx``.) The
        highest level is the mean raised by the trial run's own rise above its
        mean; it is the envelope's concern, the mean is the power's.
        """
        tank = self._tank
        assert tank is not None
        ua = self._condenser_ua()
        cutout = self._envelope_cutout
        q_at_stop = self.hp_capacity if self._coil_stop_reason is None else q
        level_max = math.inf if cutout is None else cutout + q_at_stop / self.K_tank_hx
        trial = dict(draw_flow=draw_flow, T_makeup=T_makeup_C, T_amb=cu.K2C(self.T_sur_K))
        start = self._condensing_level(tank.T, ua, q)
        above = start - float(np.mean(tank.T))  # the level above the tank's mean temperature
        if run_s <= 0.0:
            level = min(T_mean_C + above, level_max)
            return level, level
        full_s = min(run_s, self._coil_run_limit_s)
        mean = peak = min(T_mean_C + above, level_max)
        if full_s > 0.0:
            levels, aboves = [start], [above]
            for j in range(1, NODAL_RUN_INTERVALS + 1):
                profile = tank.preview(full_s * j / NODAL_RUN_INTERVALS, hx_ua=ua, q_hx=q, **trial)["T"]
                levels.append(self._condensing_level(profile, ua, q))
                aboves.append(levels[-1] - float(np.mean(profile)))
            weights = [1.0] + [4.0 if j % 2 else 2.0 for j in range(1, NODAL_RUN_INTERVALS)] + [1.0]

            def simpson(values: list[float]) -> float:
                return sum(w * v for w, v in zip(weights, values, strict=True)) / sum(weights)

            mean = min(T_mean_C + simpson(aboves), level_max)
            peak = min(mean + max(levels) - simpson(levels), level_max)
        if full_s < run_s and cutout is not None:
            hold = min(cutout + q / self.K_tank_hx, level_max)
            # The end of a hold the compressor could not keep up with: it runs
            # flat out while the coil's water cools from the cut-out.
            tail_s, tail_end = self._hold_tail
            tail_s = min(tail_s, run_s - full_s)
            tail = 0.5 * (hold + min(hold, tail_end))
            mean = (full_s * mean + (run_s - full_s - tail_s) * hold + tail_s * tail) / run_s
            peak = max(peak, hold)
        return mean, peak

    def _nodal_sink_temperature(
        self,
        T_mean_C: float,
        q: float,
        runtime_fraction: float,
        dt_s: float,
        draw_flow: float,
        T_makeup_C: float,
    ) -> float:
        """Tank-side temperature [°C] the cycle condenses against for duty ``q`` [W].

        The cycle model takes one tank temperature ``T`` and condenses at
        ``T + q / K_tank_hx``. For a multi-node tank the condensing
        temperature the coil needs is its level ``L``
        (:meth:`_condensing_level`), so the cycle is given ``L − q / K_tank_hx``
        and condenses exactly at ``L``: the mean level of the step's run
        (:meth:`_coil_run_levels`), so that the step's power is that of the
        condensing temperatures the run passes through, whatever the step
        length. ``T_mean_C`` is the mean tank temperature the thermostat model
        gives for the run. With no run time ``L`` is the level of the profile
        as it stands, carried to ``T_mean_C``.

        With one fully mixed node the result is ``T_mean_C``: the lumped tank.
        """
        if self._tank_is_one_mixed_node():
            return T_mean_C
        fraction = min(1.0, max(0.0, runtime_fraction))
        return self._coil_run_levels(T_mean_C, q, fraction * dt_s, draw_flow, T_makeup_C)[0] - q / self.K_tank_hx

    def _envelope_stop(self, ctx: StepContext, cutout: float | None, dt_s: float) -> tuple[float, float, float]:
        """Envelope stop of this step: ``(T_limit_C, run_limit_s, Q_hold)`` of the in-step thermostat.

        ``cutout`` is :func:`tmhp.compressor_envelope.condensing_tank_cutout`:
        the temperature of the water around the coil above which the nameplate
        duty condenses above ``T_cond_max``. The in-step thermostat
        (:func:`tmhp.dynamic_context.simulate_thermostat_step`) stops the
        compressor there whatever its minimum run time.

        Lumped tank (or one mixed node): the water around the coil is the
        tank, so the stop is a tank temperature, the cut-out itself (the set
        points are capped at it, :func:`limit_tank_setpoints_to_envelope`);
        there the thermostat holds the tank against its losses while it calls.

        Multi-node tank: the coil's water can be hotter than the mean the
        thermostat follows (a coil in the top node), and with a large draw it
        warms while the mean falls, so the stop is not a mean temperature. It
        is a run time: how long the compressor runs at the nameplate duty from
        the start of the step before the coil's condensing level
        (:meth:`_condensing_level`) reaches ``cutout + hp_capacity / K_tank_hx``
        -- found on trial tank steps (:meth:`StratifiedTank.preview`); 0 if the
        coil's water is already there, ``inf`` if it does not get there within
        the step. While the thermostat still calls, the compressor then holds
        the coil's water at the cut-out: ``Q_hold`` is what a step run at the
        nameplate duty with the coil's water capped at ``cutout``
        (:meth:`_coil_water_max`) delivers after the stop, per second of the
        rest of the step. The tank cut-out is then the boiling point. Without
        a condensing limit: no stop but boiling.

        The hold never delivers more than the nameplate duty at any moment.
        A step's mean alone does not say so: while a cold front reaches the
        coil, holding its water takes more than the compressor has, after a
        stretch that took little. The hold's heat is therefore read on
        :data:`NODAL_HOLD_INTERVALS` equal parts of the hold (trial steps of
        growing length); from the first part that needs more than the
        nameplate duty the compressor runs flat out to the end of the step
        and the coil's water cools from the cut-out. ``_hold_tail`` keeps
        that stretch's length and the condensing level it ends on, for the
        run's mean level (:meth:`_coil_run_levels`).

        The trial steps draw what the step itself will
        (:meth:`_trial_draw_flow`).
        """
        if cutout is None:
            return T_WATER_BOIL_C, math.inf, 0.0
        tank = self._tank
        if tank is None or self._tank_is_one_mixed_node():
            return min(T_WATER_BOIL_C, cutout), math.inf, 0.0
        from scipy.optimize import brentq

        ua = self._condenser_ua()
        q = self._coil_duty
        level_max = cutout + q / self.K_tank_hx
        draw_flow = self._trial_draw_flow(ctx, dt_s)
        trial = dict(draw_flow=draw_flow, T_makeup=cu.K2C(ctx.T_sup_w_K), T_amb=cu.K2C(self.T_sur_K))

        def excess(tau: float) -> float:
            profile = tank.preview(tau, hx_ua=ua, q_hx=q, **trial)["T"] if tau > 0.0 else tank.T
            return self._condensing_level(profile, ua, q) - level_max

        def capped_heat(t: float) -> float:
            """Heat [J] of ``t`` seconds at the nameplate duty, the coil's water held at the stop once it is there."""
            if excess(t) <= ENVELOPE_STOP_TOL_K:
                return q * t
            return float(tank.preview(t, hx_ua=ua, T_hx=cutout, q_hx=q, **trial)["Q_hx"]) * t

        def hold_heat(tau: float) -> float:
            """Heat [J] of the hold from ``tau`` to the end of the step, never above ``q`` at any moment."""
            total = max(0.0, capped_heat(dt_s) - q * tau)
            span = dt_s - tau
            if total < q * span / NODAL_HOLD_INTERVALS:
                return total  # no part of the hold can be above the nameplate duty
            done, heat = q * tau, 0.0
            for j in range(1, NODAL_HOLD_INTERVALS + 1):
                t = tau + span * j / NODAL_HOLD_INTERVALS
                upto = capped_heat(t) if j < NODAL_HOLD_INTERVALS else total + q * tau
                part = upto - done
                if part > q * span / NODAL_HOLD_INTERVALS * (1.0 + 1e-9):
                    # From here the hold asks for more than the compressor
                    # has: it runs flat out and the coil's water cools.
                    tail = dt_s - (t - span / NODAL_HOLD_INTERVALS)
                    heat += q * tail
                    share = (q * tau + heat) / (q * dt_s)
                    end = tank.preview(dt_s, hx_ua=share * ua, q_hx=share * q, **trial)["T"]
                    self._hold_tail = (tail, min(self._condensing_level(end, ua, q), level_max))
                    return heat
                heat += max(0.0, part)
                done = upto
            return heat

        self._hold_tail = (0.0, level_max)
        self._coil_stop_mean_C = math.nan
        if excess(0.0) >= -ENVELOPE_STOP_TOL_K:
            held = hold_heat(0.0)
            if self._coil_stop_reason is not None and held >= q * dt_s * (1.0 - 1e-9):
                # All the compressor has for the whole step, and the coil's water cools from the stop all the same:
                # not a hold at it but a run below it, at the levels the run passes through (_coil_run_levels).
                return T_WATER_BOIL_C, math.inf, 0.0
            self._coil_stop_mean_C = float(np.mean(tank.T))
            return T_WATER_BOIL_C, 0.0, held / dt_s
        if excess(dt_s) < 0.0:
            return T_WATER_BOIL_C, math.inf, 0.0
        tau = float(brentq(excess, 0.0, dt_s, xtol=ENVELOPE_STOP_TIME_TOL_S))
        at_stop = tank.preview(tau, hx_ua=ua, q_hx=q, **trial)["T"] if tau > 0.0 else tank.T
        self._coil_stop_mean_C = float(np.mean(at_stop))
        hold = hold_heat(tau) / max(dt_s - tau, ENVELOPE_STOP_TIME_TOL_S)
        return T_WATER_BOIL_C, tau, hold

    def _setpoint_at_coil_stop(self, run_limit_s: float, Q_hold: float) -> tuple[float, float, float]:
        """``(T_upper, run_limit_s, Q_hold)`` of the step's thermostat, the coil's stop and the set point told apart.

        A coil that reaches its envelope stop while the mean the thermostat
        reads is at its upper set point (within :data:`NODAL_SETPOINT_TIE_K`)
        has satisfied the thermostat: the call ends at that mean temperature
        and the next start waits for the lower bound, as in the lumped tank.
        Holding the coil's water at the stop instead would keep the mean
        just below a set point it cannot reach (no node is heated past the
        stop, which is the set point), at the condensing limit, for as long
        as a draw lasts -- and for how long depended on the step. Below the
        set point by more than that, the stop is the coil's (a top coil over
        cold water): the run time and the holding heat stand.
        """
        T_upper = float(self.T_tank_w_upper_bound)
        at_stop = self._coil_stop_mean_C
        if math.isfinite(run_limit_s) and math.isfinite(at_stop) and at_stop >= T_upper - NODAL_SETPOINT_TIE_K:
            return min(T_upper, at_stop), math.inf, 0.0
        return T_upper, run_limit_s, Q_hold

    def _nodal_draw_flow(self, ctx: StepContext, T_out_C: float, T_sup_w_K_n: float) -> dict:
        """Mixing-valve flows for hot water leaving the tank at ``T_out_C`` [°C]."""
        return self._calc_tank_flow_context(
            dV_mix_w_out=ctx.dV_mix_w_out,
            T_tank_w_K=cu.C2K(T_out_C),
            T_tank_w_in_K=T_sup_w_K_n,
            T_mix_w_out_K=self.T_mix_w_out_K,
        )

    def _settle_draw(self, ctx: StepContext, T_sup_w_K_n: float, dt_s: float, tank_args: dict) -> dict:
        """Mixing-valve flows of a tank step, set on the water that leaves the top during it.

        ``tank_args`` are the step's other arguments (make-up, ambient, heat).
        The valve is set on a temperature ``T`` and the trial step then gives
        the temperature that left; ``T`` is moved until the two agree within
        :data:`NODAL_DRAW_TOL_K` (a secant iteration from the top node's
        temperature, at most :data:`NODAL_DRAW_ITERATIONS` trial steps; a
        plain repetition closes only half the gap per trial step when a long
        step draws most of the tank).
        """
        tank = self._tank
        assert tank is not None
        T_out_C = float(tank.T[0])
        if ctx.dV_mix_w_out > 0.0:

            def miss(T_C: float) -> float:
                flow = self._nodal_draw_flow(ctx, T_C, T_sup_w_K_n)["dV_tank_w_out"]
                return float(tank.preview(dt_s, draw_flow=flow, **tank_args)["T_draw_out"]) - T_C

            T_prev, gap_prev = T_out_C, miss(T_out_C)
            T_out_C = T_prev + gap_prev
            for _ in range(NODAL_DRAW_ITERATIONS - 1):
                if abs(T_out_C - T_prev) < NODAL_DRAW_TOL_K:
                    break
                gap = miss(T_out_C)
                slope = (gap - gap_prev) / (T_out_C - T_prev)
                T_prev, gap_prev = T_out_C, gap
                # The gap falls as T rises (slope -1 when the valve is fully
                # open); anything else is round-off: repeat plainly.
                T_out_C += -gap / slope if slope < -1.0e-6 else gap
        return self._nodal_draw_flow(ctx, T_out_C, T_sup_w_K_n)

    def _nodal_free_residual(self, ctx: StepContext, lumped: Callable[[float], float], dt_s: float):
        """Tank residual without the heat pump for the in-step thermostat of a multi-node tank.

        The thermostat follows the mean temperature with the boiler's
        implicit residual (:func:`tmhp.dynamic_context.resolve_step_operation`).
        The lumped residual ``lumped`` draws hot water at that mean; a
        multi-node tank gives it from the top. The two take the same heat
        while both temperatures are above the mixing set point (the valve
        then delivers the scheduled heat either way) and part once a draw has
        left the mean below it under a top that is still hot: the lumped
        residual would give the lukewarm water of a mixed tank, and the
        thermostat a mean that rises while the tank's falls. So the draw is
        evaluated at the mean plus what the top node is above it at the start
        of the step: with ``D(T) = ρc·V̇_mix·(min(T, T_mix) − T_makeup)⁺`` the
        valve's heat for water leaving at ``T``, the residual is the lumped
        one with ``D(T)`` replaced by ``D(T + T_top − T_mean)``. One mixed
        node is the lumped tank.
        """
        tank = self._tank
        if tank is None or self._tank_is_one_mixed_node() or ctx.dV_mix_w_out <= 0.0:
            return lumped
        above = max(0.0, float(tank.T[0]) - float(np.mean(tank.T)))
        rate = c_w * rho_w * float(ctx.dV_mix_w_out)
        T_mix_K, T_sup_K, C = self.T_mix_w_out_K, ctx.T_sup_w_K, self.C_tank

        def drawn(T_K: float) -> float:
            return float(rate * max(0.0, min(T_K, T_mix_K) - T_sup_K))

        def residual(T_K: float) -> float:
            return float(lumped(T_K)) + dt_s * (drawn(T_K + above) - drawn(T_K)) / C

        return residual

    def _coil_level_max(self) -> float:
        """Highest condensing level the coil may reach [°C].

        The envelope's (``cutout + hp_capacity / K_tank_hx``: the nameplate
        duty on ``T_cond_max``), and never above the tank's boiling limit:
        the coil heats no liquid water past it.
        """
        tank = self._tank
        assert tank is not None
        cutout = self._envelope_cutout
        return tank.T_boil if cutout is None else min(tank.T_boil, cutout + self._coil_duty / self.K_tank_hx)

    def _coil_water_max(self) -> float:
        """Hottest the compressor may leave the water around the coil [°C].

        The envelope stop (``cutout``: there the nameplate duty condenses on
        ``T_cond_max``); without one the tank's boiling limit. A compressor on
        its limit holds the coil's water there: it heats the coil's nodes
        that are colder, and none past it. For a coil in one node that is the
        condensing level on its limit; a coil over several nodes can reach
        the limit level with some of them hotter than the stop (they are then
        left alone) and others colder, which the hold goes on heating -- so a
        mean the thermostat reads keeps rising to its upper set point, which
        is never above the stop, and the call ends there.
        """
        tank = self._tank
        assert tank is not None
        cutout = self._envelope_cutout
        return tank.T_boil if cutout is None else min(tank.T_boil, cutout)

    def _coil_step(
        self, ctx: StepContext, T_sup_w_K_n: float, dt_s: float, q_run: float, fraction: float
    ) -> tuple[dict, dict, bool]:
        """Tank step of a compressor that runs ``fraction`` of the step at duty ``q_run`` [W].

        Returns the tank-step arguments, the mixing-valve flows
        (:meth:`_settle_draw`) and whether the coil was held on its limit.

        The coil exchanges while the compressor runs: over the step its
        conductance is ``fraction·UA_i`` and the tank solves the exchanger
        temperature at which the nodes, as they end the step, receive the
        step's heat ``fraction·q_run`` -- the condensing level the run ends
        on. If that is above :meth:`_coil_level_max` the compressor holds the
        coil's water at the envelope stop instead (:meth:`_coil_water_max`):
        the step's heat goes to the coil's nodes below it, none of them
        heated past it, and what they cannot take is not delivered (the draw
        is settled again on the top that then leaves).
        """
        tank = self._tank
        assert tank is not None
        key = (float(q_run), float(fraction), float(T_sup_w_K_n), float(dt_s))
        if key in self._coil_step_memo:
            return self._coil_step_memo[key]
        ua = self._condenser_ua()
        level_max = self._coil_level_max()
        free = dict(T_makeup=cu.K2C(T_sup_w_K_n), T_amb=cu.K2C(self.T_sur_K))
        delivered: dict[str, Any] = dict(free, hx_ua=fraction * ua, q_hx=fraction * q_run)
        args, held = delivered, False
        flow_state = self._settle_draw(ctx, T_sup_w_K_n, dt_s, args)
        end = tank.preview(dt_s, draw_flow=flow_state["dV_tank_w_out"], **args)
        # Neither the exchanger temperature the step's heat goes in at nor the
        # level the nodes end on (they differ when the tank sub-steps a draw).
        if max(float(end["T_hx"]), self._condensing_level(end["T"], ua, q_run)) > level_max + ENVELOPE_STOP_TOL_K:
            args = dict(free, hx_ua=ua, T_hx=self._coil_water_max(), q_hx=fraction * q_run)
            flow_state = self._settle_draw(ctx, T_sup_w_K_n, dt_s, args)
            held = bool(tank.preview(dt_s, draw_flow=flow_state["dV_tank_w_out"], **args)["hx_limited"])
        self._coil_step_memo[key] = (args, flow_state, held)
        return args, flow_state, held

    def _trial_draw_flow(self, ctx: StepContext, dt_s: float) -> float:
        """Tank draw [m³/s] of the step's trial tank steps (found once per step).

        The trial steps that read the coil's condensing level
        (:meth:`_envelope_stop`, :meth:`_coil_run_levels`) draw what the step
        itself will: the mixing valve takes less tank water the hotter the top
        is, so a draw set on the top temperature at the start of the step is
        too small while a cold front reaches the top (the trial then keeps the
        coil's water, and the condensing level, too hot) and too large while
        the coil heats it. It is the draw of the step run through at the
        nameplate duty (:meth:`_coil_step`: held on the limit if it gets
        there), the tank step the row itself will take when it does.
        """
        if self._trial_flow is None:
            self._trial_flow = 0.0
            if ctx.dV_mix_w_out > 0.0:
                flows = self._coil_step(ctx, ctx.T_sup_w_K, dt_s, self._coil_duty, 1.0)[1]
                self._trial_flow = float(flows["dV_tank_w_out"])
        return self._trial_flow

    def _solve_cycle_for_tank(self, ctx: StepContext, T_C: float, runtime_fraction: float, dt_s: float) -> dict:
        """Cycle of the step for the tank backend in use (``T_C``: run-mean tank temperature [°C]).

        Lumped tank: :meth:`_solve_cycle_at`. Multi-node tank: the same solve
        against the coil's tank-side temperature for each duty tried
        (:meth:`_nodal_sink_temperature`: the run's mean condensing level). The
        result carries :data:`COIL_PEAK_KEY`, the highest condensing
        temperature of the run: the cycle's, raised by how far the highest
        level of the run lies above its mean (:meth:`_coil_run_levels`). If the
        cycle has no operating point against the run's mean, the cycle that
        starts the run is used; the tank step then stops the compressor when
        the water around the coil reaches that cycle's condensing temperature
        (``_coil_cap_C``, see :meth:`_solve_nodal_tank`).
        """
        tank = self._tank
        if tank is None:
            return self._solve_cycle_at(ctx, T_C, runtime_fraction)
        source_fraction = runtime_fraction if self._source_fraction is None else self._source_fraction
        T_makeup_C = cu.K2C(ctx.T_sup_w_K)
        one_node = self._tank_is_one_mixed_node()
        # The draw of the step the row is expected to take: the nameplate duty
        # for the run time the thermostat's first pass gives.
        draw_flow = 0.0
        if ctx.dV_mix_w_out > 0.0:
            share = min(1.0, max(0.0, runtime_fraction))
            if share > 0.0 and not one_node:
                flows = self._coil_step(ctx, ctx.T_sup_w_K, dt_s, self._coil_duty, share)[1]
            else:
                free = dict(T_makeup=T_makeup_C, T_amb=cu.K2C(self.T_sur_K))
                flows = self._settle_draw(ctx, ctx.T_sup_w_K, dt_s, free)
            draw_flow = float(flows["dV_tank_w_out"])

        def solve(fraction_seen: float) -> dict:
            def at_duty(q: float) -> dict:
                mean, peak = self._coil_run_levels(T_C, q, fraction_seen * dt_s, draw_flow, T_makeup_C)
                T_sink = T_C if one_node else mean - q / self.K_tank_hx
                result = self._solve_cycle_at_duty(ctx, T_sink, q, source_fraction)
                sinks[q] = (T_sink, peak - mean, source_fraction)
                if delivered_tank_heat(result) > 0.0:
                    T_cond = min(float(result["T_ref_cond_sat_v [°C]"]), float(result["T_ref_cond_sat_l [°C]"]))
                    result[COIL_PEAK_KEY] = T_cond + (peak - mean)
                return result

            sinks: dict[float, tuple[float, float, float]] = {}
            result = self._duty_within_limits(ctx, T_C, at_duty)
            asked = delivered_tank_heat(result)
            self._coil_solved = sinks[min(sinks, key=lambda q: abs(q - asked))] if asked > 0.0 else sinks[max(sinks)]
            return result

        self._coil_cap_C = None
        result = solve(runtime_fraction)
        if (
            delivered_tank_heat(result) <= 0.0
            and not one_node
            and runtime_fraction > 0.0
            and (self._coil_start_cycle or limit_behind(result) not in SEARCHED_REASONS)
        ):
            at_start = solve(0.0)
            if delivered_tank_heat(at_start) > 0.0:
                result = at_start
                self._coil_cap_C = float(result[COIL_PEAK_KEY])
        return result

    def _resolve_nodal_step(
        self,
        ctx: StepContext,
        cutout: float | None,
        dt_s: float,
        resolve: Callable[..., tuple[InStepRun, dict | None, float, float]],
    ) -> tuple[InStepRun, dict | None, float, float]:
        """The step of a multi-node tank, ended where the discharge or the pressure-ratio limit refuses every duty.

        ``resolve(stop_C, Q_first, source_fraction)`` resolves the step with
        the coil's water stopped at ``stop_C`` (:meth:`_envelope_stop`), its
        events first with the heat ``Q_first`` [W] (left out: ``hp_capacity``)
        and its cycle against the ground of a run of ``source_fraction`` of
        the step (left out: of its own run), and returns the run, its cycle
        and the cut-outs the thermostat was given. What
        :func:`tmhp.dynamic_context.resolve_step_operation` does with the
        temperature of a mixed tank is done here with that of the water around
        the coil: the cycle condenses against it (:meth:`_nodal_sink_temperature`),
        so the hottest water a cycle runs for is the same whatever the tank's
        profile, the one a mixed tank would have
        (:meth:`tmhp._operating_stop.OperatingStop.find`).

        The step is first resolved with the condensing limit's own stop,
        ``cutout``. A cycle that runs at the run's mean is checked at the
        hottest water of the run and of the tank as the step leaves it
        (:meth:`_coil_end`), one refused at the mean is looked for down to the
        coldest water of the step. Where the hottest is refused the step is
        resolved again with the coil's water stopped at the hottest that is
        not. Each time a cycle that delivers less than the heat its events
        were resolved with has them resolved again with its own
        (``settled``). All of that is for the ground of one run time, and the
        run time is the one that gives itself
        (:func:`tmhp.dynamic_context.match_run_time`).
        """
        tank = self._tank
        assert tank is not None
        stop = self._operating_stop
        capacity = float(self.hp_capacity)
        found_at: list[tuple[float, float]] = []  # (run time, stop [°C]) of the trials so far
        grounds: set[float] = set()  # run times whose ground a cycle was solved for

        def refusal(T_C: float, fraction: float) -> str | None:
            stop.at_source(("run time", ctx.n, fraction))
            return stop.refusal(T_C, lambda T: self._refusal_at(ctx, T, fraction))

        @functools.cache
        def resting() -> tuple[float, float]:
            """The water [°C] the coil could condense against at the start of this step, and after a rest through it."""
            ua, q = self._condenser_ua(), capacity
            free = dict(T_makeup=cu.K2C(ctx.T_sup_w_K), T_amb=cu.K2C(self.T_sur_K))
            drawn = self._settle_draw(ctx, ctx.T_sup_w_K, dt_s, free)["dV_tank_w_out"]
            ends = (tank.T, tank.preview(dt_s, draw_flow=drawn, **free)["T"])
            start, end = (self._condensing_level(T, ua, q) - q / self.K_tank_hx for T in ends)
            return start, end

        def settled(
            stop_C: float | None, Q_first: float, fraction: float | None
        ) -> tuple[InStepRun, dict | None, float, float]:
            """The step stopped at ``stop_C`` whose events are resolved with the duty its cycle delivers."""
            duty = Q_first
            more: tuple[float, float] | None = None  # (duty the events were given, what the cycle has above it) ...
            less: tuple[float, float] | None = None  # ... and one the cycle falls short of
            missed = math.inf
            for _ in range(NODAL_STOP_PASSES):
                given = duty or capacity
                self._coil_duty = capacity if self._coil_stop_reason is None else given
                out = resolve(stop_C, given, fraction)
                grounds.add(self._coil_solved[2])
                duty = 0.0 if out[1] is None else delivered_tank_heat(out[1])
                miss = duty - given
                if abs(miss) <= NODAL_STOP_DUTY_RTOL * duty or duty <= 0.0:
                    break
                if miss > 0.0:
                    more = (given, miss)
                else:
                    less = (given, miss)
                if more is not None and less is not None:
                    if abs(less[0] - more[0]) <= NODAL_STOP_DUTY_RTOL * duty:
                        break  # the coil's water is held at one of the two and cools at the other
                    # The secant between the two, or half-way where the last one did not come half as close.
                    share = 0.5 if abs(miss) > 0.5 * missed else more[1] / (more[1] - less[1])
                    duty = more[0] + (less[0] - more[0]) * share
                missed = abs(miss)
            return out

        last: SourceTrial | None = None

        def whole_step(fraction: float | None) -> SourceTrial:
            """The step with the ground of a run of ``fraction`` of it (``None``: of its first events)."""

            def ended(out: tuple[InStepRun, dict | None, float, float]) -> SourceTrial:
                nonlocal last
                first = fraction is None and self._coil_stop_reason is None
                last = SourceTrial(self._coil_end(ctx, out[0], out[1], dt_s)[0], out[1], (fraction, out), first)
                return last

            self._coil_stop_reason, self._coil_start_cycle = None, False
            out = settled(cutout, capacity, fraction)
            cycle = out[1]
            if cycle is None:
                return ended(out)
            T_solved, above, solved_for = self._coil_solved
            f = solved_for if fraction is None else fraction
            duty = delivered_tank_heat(cycle)
            if duty > 0.0:
                T_hot = max(T_solved + above, self._coil_end(ctx, out[0], cycle, dt_s)[1])
                if T_hot <= T_solved or self._coil_cap_C is not None or stop.clear(cycle, T_hot - T_solved):
                    return ended(out)
                T_runs, reason = T_solved, refusal(T_hot, f)
            else:
                refused_by = limit_behind(cycle)
                if refused_by not in SEARCHED_REASONS:
                    return ended(out)
                T_runs, T_hot, reason = min(resting()), T_solved, refused_by
                if T_runs >= T_hot or refusal(T_runs, f) is not None:
                    return ended(self._nodal_start_cycle(out, refused_by, lambda: resolve(cutout, capacity, fraction)))
            if reason is None or reason not in SEARCHED_REASONS:
                return ended(out)
            near = extrapolated_stop(found_at, f)
            found = stop.find(lambda T: refusal(T, f), T_runs, T_hot, reason, near)
            if found is None or found[1] not in FOUND_REASONS:
                return ended(self._nodal_start_cycle(out, reason, lambda: resolve(cutout, capacity, fraction)))
            stop_C, limit = found
            if limit == SOURCE_FLUID_FREEZING:
                limit = stop.limit_near(self._solve_cycle_at(ctx, stop_C, f))
            found_at.append((f, stop_C))
            self._coil_stop_reason = STOP_REASON_OF_LIMIT[limit]
            if duty <= 0.0:
                duty = delivered_tank_heat(self._solve_cycle_at(ctx, stop_C, f))
            stopped = ended(settled(stop_C, duty, f))
            if not stopped.runs and cools_short_of(stop_C, *resting()):
                self._coil_duty, self._coil_stop_reason = capacity, None
                refused = cycle if delivered_tank_heat(cycle) <= 0.0 else self._solve_cycle_at(ctx, T_hot, f)
                return ended(resolve(cutout, source_fraction=f, solve_cycle=lambda T_C, fraction: refused))
            return stopped

        first = whole_step(None)
        # One refused on the way from one ground to another is not yet the step for the last of them.
        known = None if not first.runs and len(grounds) > 1 else first
        drop_K = functools.partial(self._source_drop_K, ctx.n)
        trial = match_run_time(whole_step, self._coil_solved[2], drop_K, known, self._above_freezing_K)
        if trial is not last:
            trial = whole_step(trial.step[0])  # the coil's side of a trial is that of the last one solved
        out: tuple[InStepRun, dict | None, float, float] = trial.step[1]
        return out

    def _coil_end(
        self, ctx: StepContext, run: InStepRun, cycle: Mapping[str, Any] | None, dt_s: float
    ) -> tuple[float, float]:
        """Part of the step the coil is heated for, and the water around it [°C] as the step leaves it.

        Of the tank step the row will take with the ``cycle`` of ``run`` (:meth:`_coil_step`): a coil held on its
        limit takes less than the run, and the row's run time is cut to that (:meth:`_solve_nodal_tank`).
        """
        duty = 0.0 if cycle is None else delivered_tank_heat(cycle)
        fraction = float(run.runtime_fraction)
        tank = self._tank
        if duty <= 0.0 or fraction <= 0.0 or tank is None or self._coil_cap_C is not None:
            return fraction if duty > 0.0 else 0.0, -math.inf
        args, flows, held = self._coil_step(ctx, ctx.T_sup_w_K, dt_s, duty, fraction)
        end = tank.preview(dt_s, draw_flow=flows["dV_tank_w_out"], **args)
        taken = min(1.0, float(end["Q_hx"]) / (fraction * duty)) if held or end["hx_limited"] else 1.0
        return fraction * taken, self._condensing_level(end["T"], self._condenser_ua(), duty) - duty / self.K_tank_hx

    def _nodal_start_cycle(
        self,
        out: tuple[InStepRun, dict | None, float, float],
        reason: str,
        resolve: Callable[[], tuple[InStepRun, dict | None, float, float]],
    ) -> tuple[InStepRun, dict | None, float, float]:
        """A step without an operating stop: as resolved, or with the cycle that starts the run where none exists at all.

        A mean an operating limit, or the freezing limit of the loop, refuses
        leaves the compressor off. One without any cycle (``cycle_invalid``) is
        resolved with the cycle that starts the run (:meth:`_solve_cycle_for_tank`).
        """
        if reason != "cycle_invalid":
            return out
        self._coil_duty, self._coil_stop_reason, self._coil_start_cycle = float(self.hp_capacity), None, True
        return resolve()

    def _solve_nodal_tank(self, ctx, ctrl, dt_s, T_sup_w_K_n, hp_result):
        """Advance the multi-node tank one step; returns the (possibly cut) heat-pump row too.

        Condenser heat: the coil exchanges while the compressor runs, so over
        the step node ``i`` receives ``f·UA_i·(T_end − T_i)⁺`` with ``f`` the
        row's run-time fraction, ``T_i`` the node's end-of-step temperature
        and ``T_end`` the exchanger temperature at which the nodes receive the
        step's condenser heat, solved by the tank step: the condensing
        temperature the run ends on. That is not the temperature the cycle
        (and the row's ``T_ref_cond_sat_l``) is solved at, the mean of the
        run's path (:meth:`_coil_run_levels`): water a run has warmed by more
        than the coil's approach ends the step hotter than the run's mean
        condensing temperature. A node as hot as the refrigerant receives
        nothing and no node is heated past ``T_end``. The row's
        :data:`COIL_PEAK_KEY` is the highest of ``T_end`` and the run's
        highest level.

        ``T_end`` is not taken above the condensing limit
        (``cutout + hp_capacity / K_tank_hx``, :meth:`_envelope_stop`; without
        one, the tank's boiling limit). A step whose heat would need more is
        held instead (:meth:`_coil_step`): the heat goes to the coil's nodes
        below the envelope stop, none heated past it; if they cannot take all
        of it the row's run time, heat and power are cut to what they took,
        its ``hp_stop_reason`` names the limit, and the thermostat call stands.
        With the cycle that starts the run (:meth:`_solve_cycle_for_tank`)
        the limit is that cycle's condensing temperature, the whole coil
        acting until the water reaches it. (A single fully mixed node has
        nothing to split: the heat goes in as in the lumped tank.)

        Draw-off: the mixing valve is set on the water that actually leaves
        the top during the step (iterated, :data:`NODAL_DRAW_TOL_K`).
        """
        tank = self._tank
        assert tank is not None
        common = dict(T_makeup=cu.K2C(T_sup_w_K_n), T_amb=cu.K2C(self.T_sur_K))
        q_step = float(ctrl.Q_heat_source)
        one_node = self._tank_is_one_mixed_node()
        coil = q_step > 0.0 and not one_node
        fraction = float(hp_result.get("runtime_fraction [-]", 1.0))
        cutout = self._envelope_cutout
        held = False
        if coil and self._coil_cap_C is None:
            common, flow_state, held = self._coil_step(ctx, T_sup_w_K_n, dt_s, q_step / fraction, fraction)
        else:
            if coil:
                # The cycle that starts the run: the whole coil, up to its condensing temperature.
                common.update(hx_ua=self._condenser_ua(), T_hx=min(self._coil_cap_C, tank.T_boil), q_hx=q_step)
            elif q_step > 0.0:
                common.update(q_source=np.array([q_step]))
            flow_state = self._settle_draw(ctx, T_sup_w_K_n, dt_s, common)

        out = tank.step(dt_s, draw_flow=flow_state["dV_tank_w_out"], **common)
        out["T_makeup_K"] = T_sup_w_K_n
        self._tank_step = out

        if q_step > 0.0 and one_node:
            out["q_hx"], out["Q_hx"] = np.array([q_step]), q_step  # the node's heat, as the coil's
        if coil and hp_result.get(COIL_PEAK_KEY) is not None:
            hp_result[COIL_PEAK_KEY] = max(float(hp_result[COIL_PEAK_KEY]), float(out["T_hx"]))
        limited = bool(q_step > 0.0 and (held or out["hx_limited"]))
        stop_reason = hp_result.get("hp_stop_reason")
        if held:
            stop_reason = self._coil_stop_reason
            if stop_reason is None:
                stop_reason = STOP_CONDENSING_LIMIT if cutout is not None else STOP_BOILING_LIMIT
        if limited:
            share = out["Q_hx"] / q_step
            if share < NODAL_MIN_RUN_SHARE:
                # Nothing could be delivered: the compressor did not run. On
                # its limit that is a normal stop; with the cycle that starts
                # the run, a cycle that could not be closed on the coil.
                T_start_C = cu.K2C(ctx.T_tank_w_K)
                if held:
                    hp_result = self._off_cycle_result(ctx, T_start_C)
                else:
                    hp_result = self._failed_cycle_result(
                        T_start_C, cu.K2C(ctx.T0_K), self._step_flow_state(ctx, T_start_C), "hx_not_converged"
                    )
                hp_result["runtime_fraction [-]"] = 0.0
                hp_result["hp_starts [-]"] = 0
            else:
                scale_running_rates(hp_result, share, self._RUNTIME_SCALED_KEYS)
                hp_result["runtime_fraction [-]"] = fraction * share
        elif coil and out["Q_hx"] != q_step:
            # The tank's solve gives the step's heat to its tolerance (1e-9
            # of it): the row reports what went in, so the run's balance
            # closes to round-off.
            scale_running_rates(hp_result, out["Q_hx"] / q_step, self._RUNTIME_SCALED_KEYS)
            hp_result["runtime_fraction [-]"] = fraction
        hp_result["hp_stop_reason"] = stop_reason

        T_solved_K = cu.C2K(float(np.mean(out["T"])))
        return T_solved_K, flow_state, 1.0, hp_result, limited

    # =============================================================
    # Orchestration
    # =============================================================

    def step(self, state, inputs: dict, dt_s: float):
        """Reject point-state stepping — GSHPB is history-dependent.

        ``_compute_bhe_superposition`` reads the *entire* past borehole
        load-pulse history each timestep, so a point-state ``step()`` kernel
        (as defined for ASHP/ASHPB) would silently corrupt the ground
        temperature drift. Use ``analyze_dynamic()``, or implement a ``step()``
        that carries the borehole pulse vector inside its state.
        """
        raise NotImplementedError(
            "GroundSourceHeatPumpBoiler is history-dependent (borehole "
            "superposition reads the full past load history each step) and "
            "cannot be driven by a point-state step() kernel; use "
            "analyze_dynamic(), or carry the borehole pulse vector in state."
        )

    def _reset_run_state(self) -> None:
        """Hook: restore the per-run state the model carries from one step to the next.

        Called once at the very start of every :meth:`analyze_dynamic`, before
        its arguments are validated, so what it restores is restored even when
        the run is then rejected.  ``analyze_dynamic`` is the only way to run a
        ground-source model (:meth:`step` is refused), so this is the single
        place a run's start is defined for the scenario classes.

        The base class restores the Kelvin borehole outlet temperature
        ``T_bhe_f_out_K`` to the undisturbed ground temperature (#96 T13).
        A step's cycle reads it as the source temperature when the ground
        coupler cannot preview the wall temperature (no
        ``preview_wall_temperature_rise``: the first step then starts from this
        value), and so does :meth:`_calc_state` called without a source
        temperature; with a coupler that previews it, a step hands its cycle
        the source temperature of its own extraction.  The other borehole
        temperatures, the ground coupler's pulse history and the tank are
        restored by ``analyze_dynamic`` after validation.  A subclass extends
        the hook, calling ``super()`` first, to restore what it carries between
        steps (a battery's state of charge, the collector controller flags); it
        must not read the model's earlier results.
        """
        self.T_bhe_f_out_K = self.Ts_K

    @serialized
    @dynamic_notice
    def analyze_dynamic(
        self,
        simulation_period_sec: float,
        dt_s: float,
        T_tank_w_init_C: float,
        dhw_usage_schedule,
        T0_schedule,
        I_DN_schedule=None,
        I_dH_schedule=None,
        T_sup_w_schedule=None,
        tank_level_init: float = 1.0,
        result_save_csv_path=None,
        T_sur_schedule=None,
    ) -> pd.DataFrame:
        """Run a time-stepping dynamic simulation, one table row per step.

        The model's state at the start of a run is its start-of-run state, not
        what an earlier run left: the hook :meth:`_reset_run_state` runs first,
        then the borehole temperatures, the ground coupler's pulse history and
        the tank are restored.  Running the same model twice with the same
        arguments therefore gives the same table, with one exception: without
        ``T_sur_schedule`` the surroundings temperature is the model's
        ``T_sur_K``, which each step of a run overwrites, so a run without
        ``T_sur_schedule`` that follows a run with one uses the surroundings
        temperature of that run's last step.

        Parameters
        ----------
        simulation_period_sec, dt_s : float
            Run length and step [s].
        T_tank_w_init_C : float
            Initial tank temperature [°C].
        dhw_usage_schedule : array-like
            DHW volumetric flow per step [m³/s]; one value per step.
        T0_schedule : array-like
            Outdoor temperature per step [°C]; one value per step.
        I_DN_schedule : array-like | None
            Direct-normal irradiance per step [W/m²]; the default is zero.
        I_dH_schedule : array-like | None
            Diffuse-horizontal irradiance per step [W/m²]; the default is zero.
        T_sup_w_schedule : array-like | None
            Mains water temperature per step [°C]; the default is the model's own.
        T_sur_schedule : array-like | None
            Temperature around the tank per step [°C]; the default is the model's own.
        tank_level_init : float
            Initial tank water fraction [-]; at least ``TANK_LEVEL_MIN`` when
            the tank level varies.
        result_save_csv_path : str | None
            If given, the table is also written there as CSV.

        Returns
        -------
        pandas.DataFrame
            One row per step.

        Raises
        ------
        ValueError
            Invalid arguments (``validate_dynamic``), a schedule whose length
            is not the number of steps, or a variable-level tank started
            below ``TANK_LEVEL_MIN``.  The run-state hook has already run when
            this is raised.
        """
        self._reset_run_state()
        validate_dynamic(locals())

        time = np.arange(0, simulation_period_sec, dt_s)
        tN = len(time)
        T0_schedule = np.array(T0_schedule)

        I_DN_schedule = np.zeros(tN) if I_DN_schedule is None else np.asarray(I_DN_schedule, dtype=float)
        I_dH_schedule = np.zeros(tN) if I_dH_schedule is None else np.asarray(I_dH_schedule, dtype=float)

        if T_sup_w_schedule is not None:
            T_sup_w_arr = np.array(T_sup_w_schedule, dtype=float)
        else:
            T_sup_w_arr = np.full(tN, cu.K2C(self.T_tank_w_in_K))

        if T_sur_schedule is not None:
            T_sur_arr = np.array(T_sur_schedule, dtype=float)
        else:
            T_sur_arr = np.full(tN, cu.K2C(self.T_sur_K))

        results_data = []

        self.time = time
        self.dt = dt_s

        T_tank_w_K = cu.C2K(T_tank_w_init_C)
        tank_level = tank_level_init
        level_varies = not self.tank_always_full or self.prevent_simultaneous_flow
        if level_varies and tank_level_init < TANK_LEVEL_MIN:
            raise ValueError(
                f"tank_level_init={tank_level_init!r}: a tank whose level varies starts with at least "
                f"TANK_LEVEL_MIN={TANK_LEVEL_MIN} of water (an empty tank has no temperature)"
            )
        is_on_prev = False
        running_prev = False
        phase_age_s = math.inf
        held_prev = False
        is_refilling = False

        self.T_bhe_f = self.Ts
        self.T_bhe = self.Ts
        self.T_bhe_f_in = self.Ts
        self.T_bhe_f_in_K = self.Ts_K
        self.T_bhe_f_out = self.Ts
        # ``T_bhe_f_out_K`` was restored by ``_reset_run_state`` at the top.
        self.Q_bhe = 0.0

        # Initialise the ground coupler's pulse-history state for this run.
        reset_ground_coupler(self._ground_coupler, tN, time, dt_s)
        self._run_window = run_window_preview(self._ground_coupler)

        # Initialise the multi-node tank profile (uniform at the init temp).
        if self._tank is not None:
            self._tank.reset(T_tank_w_init_C)
            self._tank_step = None

        # DHW schedule handling: direct m³/s flow array
        dhw_flow_m3s = np.asarray(dhw_usage_schedule, dtype=float)
        if len(dhw_flow_m3s) != tN:
            raise ValueError(f"dhw_usage_schedule length ({len(dhw_flow_m3s)}) != tN ({tN})")

        _use_solar = self._needs_solar_input()
        cutout = condensing_tank_cutout(self)
        self._envelope_cutout = cutout
        # Reduced-duty charging (lumped tank): past the cut-out the compressor
        # runs on the condensing limit, down to its smallest continuous duty --
        # where that limit governs the stretch against the ground of the step;
        # where it does not, the step is the one "stop" solves (T_limit_C).
        reducing = self.condensing_limit_control == CONTROL_REDUCE_DUTY
        duty_line = self._duty_line() if reducing else None
        self._charge_stretch_cache = None
        # Tank temperature the discharge or the pressure-ratio limit ends a run at, against the ground of the step.
        self._operating_stop = OperatingStop().within(self.T_dis_max, self.PR_cycle_max)

        for n in tqdm(range(tN), desc="GSHPB Simulating"):
            t_s = time[n]
            hr = t_s * cu.s2h
            hour_of_day = (t_s % (24 * 3600)) * cu.s2h

            self.T_sur_K = cu.C2K(T_sur_arr[n])

            T0_K = cu.C2K(T0_schedule[n])
            T_sup_w_n = T_sup_w_arr[n]
            T_sup_w_K_n = cu.C2K(T_sup_w_n)

            # Subsystem activation
            activation_flags = self._get_activation_flags(hour_of_day)

            dV_mix_w_out = dhw_flow_m3s[n]

            ctx = StepContext(
                n=n,
                current_time_s=t_s,
                current_hour=hr,
                hour_of_day=hour_of_day,
                T0=T0_schedule[n],
                T0_K=T0_K,
                activation_flags=activation_flags,
                T_tank_w_K=T_tank_w_K,
                tank_level=tank_level,
                dV_mix_w_out=dV_mix_w_out,
                I_DN=I_DN_schedule[n] if _use_solar else 0.0,
                I_dH=I_dH_schedule[n] if _use_solar else 0.0,
                T_sup_w_K=T_sup_w_K_n,
            )

            # --- Phase A: Control Decisions ---
            # The thermostat call carries the hysteresis; the compressor runs
            # only when the cycle was solved, and only then heats the tank and
            # loads the ground.
            call_start = self._thermostat_call(ctx, is_on_prev)
            T_start_C = cu.K2C(ctx.T_tank_w_K)

            # Refill logic
            flow_state_guess = self._calc_tank_flow_context(
                dV_mix_w_out=ctx.dV_mix_w_out,
                T_tank_w_K=ctx.T_tank_w_K,
                T_tank_w_in_K=T_sup_w_K_n,
                T_mix_w_out_K=self.T_mix_w_out_K,
            )
            dV_tank_w_in_ctrl, is_refilling = determine_tank_refill_flow(
                dt=dt_s,
                tank_level=ctx.tank_level,
                dV_tank_w_out=flow_state_guess["dV_tank_w_out"],
                V_tank_full=self.V_tank_full,
                tank_always_full=self.tank_always_full,
                prevent_simultaneous_flow=self.prevent_simultaneous_flow,
                tank_level_lower_bound=self.tank_level_lower_bound,
                tank_level_upper_bound=self.tank_level_upper_bound,
                dV_tank_w_in_refill=self.dV_tank_w_in_refill,
                is_refilling=is_refilling,
            )

            # Heat-source-free control state: subsystems do not depend on the
            # compressor, and the free tank balance is read from its residual.
            ctrl_free = ControlState(is_on=False, Q_heat_source=0.0, dV_tank_w_in_ctrl=dV_tank_w_in_ctrl)
            sub_states = self._run_subsystems(ctx, ctrl_free, dt_s, T_sup_w_K_n)

            alp_prev: float = min(
                1.0,
                max(
                    0.0,
                    (self.T_mix_w_out_K - T_sup_w_K_n) / max(1e-6, ctx.T_tank_w_K - T_sup_w_K_n),
                ),
            )
            dV_tank_w_out_prev = alp_prev * ctx.dV_mix_w_out
            dV_tank_w_in_prev = dV_tank_w_out_prev if dV_tank_w_in_ctrl is None else dV_tank_w_in_ctrl
            tank_vol_change_prev = (dV_tank_w_in_prev - dV_tank_w_out_prev) * dt_s
            level_next_approx = min(1.0, max(0.0, ctx.tank_level + tank_vol_change_prev / self.V_tank_full))
            tank_level_solve = max(TANK_LEVEL_MIN, level_next_approx)

            # Thermostat events inside the step (#96 T6): the compressor runs
            # until the tank reaches the upper bound and starts when it
            # reaches the lower bound, not for whole steps. It stops at the
            # envelope stop temperature whatever its minimum run time, and in
            # a multi-node tank when the water around the coil gets there.
            scheduled = check_hp_schedule_active(ctx.hour_of_day, self.hp_on_schedule)
            on_limit: dict[str, Any] = {}
            if duty_line is not None:
                on_limit = dict(
                    duty_line=duty_line,
                    min_duty=lambda ctx=ctx: self._charge_stretch(ctx)[0],
                    solve_cycle_at_duty=lambda T_C, q, fraction, ctx=ctx: self._solve_cycle_on_limit(
                        ctx, T_C, q, fraction
                    ),
                    rate_keys=self._RUNTIME_SCALED_KEYS,
                )
            step_args: dict[str, Any] = dict(
                T_start_K=ctx.T_tank_w_K,
                call_start=call_start,
                running_prev=running_prev,
                phase_age_s=phase_age_s,
                held_prev=held_prev,
                scheduled=scheduled,
                T_lower=self.T_tank_w_lower_bound,
                dt=dt_s,
                C_curr=self.C_tank * max(TANK_LEVEL_MIN, ctx.tank_level),
                C_next=self.C_tank * max(TANK_LEVEL_MIN, tank_level_solve),
                C_tank=self.C_tank,
                residual_free=self._nodal_free_residual(
                    ctx,
                    self._build_residual_fn(
                        ctx=ctx,
                        ctrl=ctrl_free,
                        dt_s=dt_s,
                        T_tank_w_in_K_n=T_sup_w_K_n,
                        T_sup_w_K_n=T_sup_w_K_n,
                        tank_level=tank_level_solve,
                        sub_states=sub_states,
                    ),
                    dt_s,
                ),
                solve_cycle=lambda T_C, fraction, ctx=ctx: self._solve_cycle_for_tank(ctx, T_C, fraction, dt_s),
                min_on_time_s=self.min_on_time_s,
                min_off_time_s=self.min_off_time_s,
                **on_limit,
            )

            def resolve(
                stop_C: float | None,
                Q_first: float = float(self.hp_capacity),
                source_fraction: float | None = None,
                ctx: StepContext = ctx,
                scheduled: bool = scheduled,
                step_args: dict = step_args,
                **instead: Any,
            ) -> tuple[InStepRun, dict | None, float, float]:
                """The step with the water around the coil stopped at ``stop_C``: run, cycle, tank and coil cut-out.

                ``source_fraction``: the run time the ground is taken at, instead of the one the step gives;
                ``instead``: arguments of :func:`resolve_step_operation` in place of the step's own.
                """
                self._source_fraction = source_fraction
                self._envelope_cutout = stop_C
                self._trial_flow = None
                self._coil_step_memo.clear()
                self._coil_stop_mean_C = math.nan
                T_limit_C, run_limit_s, Q_hold = (
                    self._envelope_stop(ctx, stop_C, dt_s) if scheduled else (T_WATER_BOIL_C, math.inf, 0.0)
                )
                T_upper_step, run_limit_s, Q_hold = self._setpoint_at_coil_stop(run_limit_s, Q_hold)
                self._coil_run_limit_s, self._coil_cap_C = run_limit_s, None
                run, cycle_result = resolve_step_operation(
                    Q_request=Q_first,
                    T_upper=T_upper_step,
                    T_limit_C=T_limit_C,
                    run_limit_s=run_limit_s,
                    Q_hold=Q_hold,
                    **{**step_args, **instead},
                )
                return run, cycle_result, T_limit_C, run_limit_s

            if self._tank is None or self._tank_is_one_mixed_node():
                step_args["operating_stop"] = self._operating_stop.at_source(("step", n))
                step_args["refusal_at"] = lambda T_C, fraction, ctx=ctx: self._refusal_at(ctx, T_C, fraction)
                step_args["source_drop_K"] = functools.partial(self._source_drop_K, n)
                step_args["above_freezing_K"] = self._above_freezing_K
                run, cycle_result, T_limit_C, run_limit_s = resolve(cutout)
            else:
                run, cycle_result, T_limit_C, run_limit_s = self._resolve_nodal_step(ctx, cutout, dt_s, resolve)
                if run.limit_stop and self._coil_stop_reason is not None:
                    run = stopped_for(run, cycle_result, self._coil_stop_reason)
            hp_result = step_hp_result(
                run,
                cycle_result,
                lambda ctx=ctx, T_start_C=T_start_C: self._off_cycle_result(ctx, T_start_C),
                self._RUNTIME_SCALED_KEYS,
            )
            hp_result["hp_stop_reason"] = in_step_stop_reason(run, T_limit_C, run_limit_s)
            if reducing:
                ran = bool(hp_result.get("hp_is_on", False))
                hp_result[REDUCED_DUTY_FRACTION_KEY] = float(run.reduced_fraction) if ran else 0.0
                # What withheld reduced-duty charging in a step that got to the
                # limit (the stretch's verdict, or a cycle that did not run on it).
                withheld = (self._charge_stretch(ctx)[1] or BINDING_CYCLE) if run.reduced_withheld else None
                hp_result[REDUCED_DUTY_WITHHELD_KEY] = withheld
            is_on_prev = run.call_end
            running_prev = run.running_end
            phase_age_s = run.phase_age_end_s
            held_prev = run.held
            hp_is_on = bool(hp_result.get("hp_is_on", False))

            ctrl = ControlState(
                is_on=hp_is_on,
                Q_heat_source=delivered_tank_heat(hp_result),
                dV_tank_w_in_ctrl=dV_tank_w_in_ctrl,
            )

            # --- Phase B: Implicit Solving ---
            # Tank update — swappable backend: the single-node implicit balance,
            # or the multi-node tank ("stratified", "hybrid").
            if self._tank is None:
                T_solved_K, flow_state_final, level_next = self._solve_lumped_tank(
                    ctx,
                    ctrl,
                    dt_s,
                    T_sup_w_K_n,
                    tank_level_solve,
                    sub_states,
                    dV_tank_w_out_prev,
                )
            else:
                T_solved_K, flow_state_final, level_next, hp_result, cut_out = self._solve_nodal_tank(
                    ctx, ctrl, dt_s, T_sup_w_K_n, hp_result
                )
                # The row is what the tank took.
                hp_is_on = bool(hp_result.get("hp_is_on", False))
                ctrl = ControlState(
                    is_on=hp_is_on,
                    Q_heat_source=delivered_tank_heat(hp_result),
                    dV_tank_w_in_ctrl=dV_tank_w_in_ctrl,
                )
                if cut_out:
                    # The coil's water reached the condensing temperature before
                    # the thermostat was satisfied: the call for heat stands.
                    # A compressor that delivered part of the step's heat held
                    # that water there (the hold of the in-step thermostat,
                    # found late), so it is the same run in the next step: not
                    # a new start, and no minimum rest before it. One that
                    # delivered nothing did not run.
                    is_on_prev = True
                    if not hp_is_on:
                        running_prev, phase_age_s = False, 0.0
            warn_if_tank_boiling(T_solved_K)

            # --- Phase C: BHE Temporal Superposition ---
            self._compute_bhe_superposition(
                n=n,
                time_arr=time,
                hp_result=hp_result,
                hp_is_on=hp_is_on,
            )

            # Assemble step results
            step_record = self._assemble_core_results(ctx, ctrl, T_solved_K, level_next, hp_result, flow_state_final)
            self._augment_results(step_record, ctx, ctrl, sub_states, T_solved_K)
            results_data.append(step_record)

            # Step forward
            T_tank_w_K = T_solved_K
            tank_level = level_next

        # No forward fill: a NaN here is a quantity that does not exist on that
        # step (COP, compressor and refrigerant states while the compressor is
        # stopped). Tank, ground and flow columns are written on every step.
        results_df = pd.DataFrame(results_data)
        results_df = self._postprocess(results_df)

        if result_save_csv_path:
            results_df.to_csv(result_save_csv_path, index=False)

        warn_if_dhw_unmet(results_df, dt_s, type(self).__name__, cu.K2C(self.T_mix_w_out_K))
        return results_df

    def _steady_freeze_off(self, arguments: Mapping[str, Any], detail: str) -> dict:
        """Off-state ``analyze_steady`` result of a point the freezing limit refuses."""
        flow_state = {"dV_mix_w_out": 0.0, "dV_tank_w_out": 0.0, "dV_tank_w_in": 0.0, "dV_mix_sup_w_in": 0.0}
        result = self._failed_cycle_result(
            arguments["T_tank_w"], arguments["T0"], flow_state, SOURCE_FLUID_FREEZING, detail
        )
        result.update({"Q_tank_loss [W]": 0.0, "tank_level [-]": 1.0})
        return result

    def _report_part_load(self, result: dict, Q_ref_tank: float) -> None:
        """Write the part-load keys of an ``analyze_steady`` row (in place).

        ``Q_request [W]`` is the request on every row, and ``Q_min [W]`` the
        least floor delivery on the off row of a request without an operating
        point (:func:`tmhp.min_capacity.steady_min_capacity` built that row),
        NaN on every other row; then the keys every row carries
        (:meth:`_complete_steady_result`).
        """
        if is_below_min_capacity(result):
            result["Q_request [W]"] = float(Q_ref_tank)
            if "PLR_request [-]" in result:
                result["PLR_request [-]"] = float(Q_ref_tank) / self.hp_capacity
        else:
            result[MIN_CAPACITY_KEY] = math.nan
        self._complete_steady_result(result, Q_ref_tank)

    @serialized
    @steady_notice()
    @steady_part_load(duty_arg="Q_ref_tank")
    @source_freeze_limited(duty_arg="Q_ref_tank", off="_steady_freeze_off")
    @steady_min_capacity(duty_arg="Q_ref_tank", report=False)
    @steady_envelope(duty_arg="Q_ref_tank")
    def analyze_steady(
        self,
        T_tank_w: float,
        T_source: float,
        Q_ref_tank: float,
        T0: float = 0.0,
        *,
        return_dict: bool = True,
        ground_flow_ratio: float | None = None,
        ground_flow_lpm: float | None = None,
        T_bhe_wall: float | None = None,
    ) -> dict | pd.DataFrame:
        """Run a steady-state performance snapshot.

        Evaluates the refrigerant cycle at a given operating point
        (``T_tank_w``, ``T_source``, ``Q_ref_tank``) **without** solving the tank energy
        balance or tracking dynamic flows.

        Parameters
        ----------
        T_tank_w : float
            Tank water temperature [°C] — treated as a given input.
        T_source : float
            Source fluid temperature entering the heat pump [°C].
        Q_ref_tank : float
            Target condenser heat rate [W].
        T0 : float
            Dead-state / outdoor-air temperature [°C] (for exergy calculations).
        return_dict : bool
            If ``True`` return dict; else single-row DataFrame.
        ground_flow_ratio : float | None
            Deprecated fraction of the reference loop flow. Supply this
            or ``ground_flow_lpm``, never both.
        ground_flow_lpm : float | None
            Prescribed total ground-loop flow [L/min]. Supplying a flow
            selects the coupled ground-flow solver.
        T_bhe_wall : float | None
            Borehole wall temperature [°C] for the coupled ground-flow
            solver. With a prescribed flow or active flow control, this
            lets the solver determine the fluid temperature from the wall.
            The default constant-flow path uses ``T_source``.

        Returns
        -------
        dict | pd.DataFrame
            Cycle state plus diagnostic flags. Notable keys:

            - ``"converged"`` (bool) — True only when the evaporator approach
              closed the ground heat exchanger and the cycle is an operating
              point.
            - ``"failure_reason"`` (str) — ``"none"`` for a solved point;
              otherwise ``"cycle_invalid"`` (no cycle, or a cycle that is
              not an operating point, see
              :func:`tmhp.dynamic_context.unphysical_cycle_detail`),
              ``"pr_above_max"`` (pressure-ratio ceiling),
              ``"discharge_temp_above_max"`` (the discharge exceeds
              ``T_dis_max`` down to the smallest duty tried; a request above
              the limit that a smaller duty meets returns that duty with
              ``capacity_clamped="max"`` and
              ``capacity_binding="discharge_temperature"``; a request refused
              at low speed is off with this reason, no larger duty is run in
              its place),
              ``"condensing_temp_above_max"`` (the same for the condensing
              limit ``T_cond_max``: the tank is too hot for any duty; a
              reduced duty reports ``capacity_binding="condensing_temperature"``),
              ``"hx_not_converged"`` (the ground heat exchanger cannot
              carry the duty at any approach), ``"optimizer_failed"`` or
              ``"source_fluid_freezing"`` (the ground-loop liquid would run
              below its operating limit, 3 °C for water, at every duty; a
              request that a smaller duty keeps on the limit returns that
              duty with ``capacity_clamped="max"`` and
              ``capacity_binding="source_fluid_freezing"``; see
              :mod:`tmhp.source_fluid`).
              With the coupled ground-flow controller the reasons of
              :mod:`tmhp.ground_flow_control` apply.
            - ``"failure_detail"`` (str, failures only) — which check
              rejected a ``"cycle_invalid"`` point.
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

            Every reason other than ``"none"`` comes with an off-mode state:
            ``hp_is_on=False``, ``Q_ref_tank [W] = E_cmp [W] = 0`` and NaN
            COP. No unsolved point is returned with cycle numbers. Only a
            numerical failure (``ValueError``, ``RuntimeError`` or ``ArithmeticError``) becomes
            a reason; any other exception in the cycle search (a code error)
            propagates (#283).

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
        import contextlib
        import warnings

        # Empty flow state as steady state ignores dynamic withdrawal/refill
        flow_state = {
            "dV_mix_w_out": 0.0,
            "dV_tank_w_out": 0.0,
            "dV_tank_w_in": 0.0,
            "dV_mix_sup_w_in": 0.0,
            "alp": 0.0,
        }

        # Override T_bhe_f_out_K so that _calc_state uses T_source correctly
        self.T_bhe_f_out_K = cu.C2K(T_source)

        if ground_flow_ratio is not None and ground_flow_lpm is not None:
            raise ValueError("Supply ground_flow_lpm or deprecated ground_flow_ratio, not both")
        if ground_flow_lpm is not None:
            ground_flow_ratio = ground_flow_lpm / self.ground_flow_ref_lpm
        elif ground_flow_ratio is not None:
            import warnings

            warnings.warn(
                "ground_flow_ratio is deprecated; use ground_flow_lpm (ratio is always to reference).",
                DeprecationWarning,
                stacklevel=2,
            )
        if self._ground_settings["active"] or ground_flow_ratio is not None:
            result = self._solve_ground_flow(
                T_tank_w,
                Q_ref_tank,
                T0,
                flow_state=flow_state,
                ground_flow_ratio=ground_flow_ratio,
                T_bhe_wall=T_bhe_wall,
            )
            result.update({"Q_tank_loss [W]": 0.0, "tank_level [-]": 1.0})
            return result if return_dict else pd.DataFrame([result])

        if Q_ref_tank <= 0:
            result = self._calc_state(
                dT_ref_ground=5.0,
                T_tank_w=T_tank_w,
                Q_tank_load=0.0,
                T0=T0,
                flow_state=flow_state,
            )
        else:
            opt_result = self._optimize_operation(
                T_tank_w=T_tank_w,
                Q_tank_load=Q_ref_tank,
                T0=T0,
                flow_state=flow_state,
            )
            result = None
            if opt_result.success:
                with contextlib.suppress(Exception):
                    result = self._calc_state(
                        dT_ref_ground=opt_result.x,
                        T_tank_w=T_tank_w,
                        Q_tank_load=Q_ref_tank,
                        T0=T0,
                        flow_state=flow_state,
                    )

            # A successful search has already checked that the cycle closes
            # both heat exchangers and is an operating point; anything else is
            # reported with the search's own reason and an off-mode state.
            if result is None:
                failure_reason = opt_result.failure_reason if not opt_result.success else "cycle_invalid"
                detail = opt_result.detail
                # Not a warning here: this solve may be a trial of the duty
                # reduction. The call that owns the result words it
                # (tmhp.operating_limits.steady_notice).
                pr_event = self._last_pr_event
                above_ceiling = (
                    failure_reason == "pr_above_max" and pr_event is not None and pr_event[0] == failure_reason
                )
                note_refusal(
                    failure_reason,
                    Q_ref_tank,
                    pr_event[1] if above_ceiling and pr_event is not None else None,
                    detail,
                )
                try:
                    result = self._failed_cycle_result(T_tank_w, T0, flow_state, failure_reason, detail)
                except (ValueError, RuntimeError, ArithmeticError):
                    # The off-mode state failed numerically (CoolProp raises
                    # ValueError); a code error propagates (#283).
                    result = {
                        "hp_is_on": False,
                        "converged": False,
                        "failure_reason": failure_reason,
                        "Q_ref_tank [W]": 0.0,
                        "Q_ref_ground [W]": 0.0,
                        "Q_bhe [W]": 0.0,
                        "E_cmp [W]": 0.0,
                        "Q_cmp_loss [W]": 0.0,
                        "E_pmp [W]": 0.0,
                        "E_tot [W]": 0.0,
                        "T_tank_w [°C]": T_tank_w,
                        "T0 [°C]": T0,
                    }
            else:
                result["converged"] = True
                result["failure_reason"] = "none"

        if result is not None:
            # Steady state doesn't have tank loss because we don't solve tank mass/energy balance
            result["Q_tank_loss [W]"] = 0.0
            result.setdefault("failure_reason", "none")  # zero load: a valid off result, not a failure
            result["tank_level [-]"] = 1.0  # steady-state: always_full

        if result is None:
            result = {}
        if return_dict:
            return result
        return pd.DataFrame([result])

    @serialized
    def postprocess_exergy(self, df: pd.DataFrame) -> pd.DataFrame:
        """Compute GSHPB-specific exergy variables."""
        from .thermodynamics import (
            calc_energy_flow,
            calc_refrigerant_exergy,
            convert_electricity_to_exergy,
            source_loop_exergy_flows,
        )

        df = df.copy()
        T0_K = cu.C2K(df["T0 [°C]"])
        T_tank_K = cu.C2K(df["T_tank_w [°C]"])

        # Water leaves a multi-node tank at its top (T_tank_w_out), not at the mean.
        T_tank_out_K = cu.C2K(df["T_tank_w_out [°C]"]) if "T_tank_w_out [°C]" in df.columns else T_tank_K

        df["Q_tank_w_out [W]"] = calc_energy_flow(
            c_w * rho_w * df["dV_tank_w_out [m3/s]"].fillna(0), T_tank_out_K, T0_K
        )

        # 1. Refrigerant state points
        df = calc_refrigerant_exergy(df, self.ref, T0_K)
        df = convert_electricity_to_exergy(df)

        # 2. Exergy flows of the source loop: evaluated at the running state
        # and averaged over the step like the heat and power in the row.
        X_bhe_in, X_bhe_out, X_ground_in, X_ground_out = source_loop_exergy_flows(df, T0_K)
        # Loop boundary flows (step averages) so the source-side balance can be read from the frame.
        df["X_bhe_f_in [W]"] = X_bhe_in
        df["X_bhe_f_out [W]"] = X_bhe_out

        Q_ref_tank = df["Q_ref_tank [W]"].fillna(0)
        Q_ref_ground = df["Q_ref_ground [W]"].fillna(0)
        df["X_ref_tank [W]"] = np.where(
            Q_ref_tank > 0,
            # Condenser heat at the bubble-point condensing temperature: the value
            # T_ref_cond_sat_v repeated before it reported a zeotrope's dew point.
            Q_ref_tank * (1 - T0_K / cu.C2K(df["T_ref_cond_sat_l [°C]"])),
            0.0,
        )
        df["X_ref_ground [W]"] = np.where(
            Q_ref_ground > 0,
            Q_ref_ground * (1 - T0_K / cu.C2K(df["T_ref_evap_sat [°C]"])),
            0.0,
        )

        df["X_tank_w_in [W]"] = calc_exergy_flow(
            c_w * rho_w * df["dV_tank_w_in [m3/s]"].fillna(0),
            cu.C2K(df["T_tank_w_in [°C]"]),
            T0_K,
        )
        df["X_tank_w_out [W]"] = calc_exergy_flow(
            c_w * rho_w * df["dV_tank_w_out [m3/s]"].fillna(0), T_tank_out_K, T0_K
        )

        df["X_mix_w_out [W]"] = mixed_water_exergy(df, T0_K)
        df["X_mix_sup_w_in [W]"] = calc_exergy_flow(
            c_w * rho_w * df["dV_mix_sup_w_in [m3/s]"].fillna(0),
            cu.C2K(df["T_tank_w_in [°C]"]),
            T0_K,
        )

        df["X_tank_loss [W]"] = df["Q_tank_loss [W]"] * (1 - T0_K / T_tank_K)

        tank_lvl = df["tank_level [-]"].fillna(1.0) if "tank_level [-]" in df.columns else 1.0
        C_tank_actual = self.C_tank * tank_lvl
        T_tank_K_prev = T_tank_K.shift(1)
        df["Xst_tank [W]"] = (1 - T0_K / T_tank_K) * C_tank_actual * (T_tank_K - T_tank_K_prev) / self.dt
        df.loc[df.index[0], "Xst_tank [W]"] = 0.0

        import typing

        # Subsystems exergy
        sub_exergy = subsystem_exergy(self._subsystems, df, T0_K)
        X_sub_tot_add: typing.Any = 0.0 if sub_exergy is None else sub_exergy.X_tot_add
        X_sub_in_tank_add: typing.Any = 0.0 if sub_exergy is None else sub_exergy.X_in_tank_add
        X_sub_out_tank_add: typing.Any = 0.0 if sub_exergy is None else sub_exergy.X_out_tank_add

        # Components Destruction
        df["X_tot [W]"] = df["E_cmp [W]"] + df["E_pmp [W]"] + df.get("X_uv [W]", 0.0) + X_sub_tot_add

        df["Xc_cmp [W]"] = df["X_cmp [W]"] + df["X_ref_cmp_in [W]"] - df["X_ref_cmp_out [W]"]
        ref_tank_active = Q_ref_tank > 0
        df["Xc_ref_tank [W]"] = np.where(
            ref_tank_active,
            (df["X_ref_cmp_out [W]"] - df["X_ref_exp_in [W]"]) - df["X_ref_tank [W]"],
            0.0,
        )
        df["Xc_exp [W]"] = df["X_ref_exp_in [W]"] - df["X_ref_exp_out [W]"]
        df["Xc_ground [W]"] = (X_ground_in - X_ground_out) - df["X_ref_ground [W]"]
        df["Xc_pmp [W]"] = df["E_pmp [W]"] - (X_ground_in - X_bhe_out)

        X_in_tank = (
            df["X_ref_tank [W]"].fillna(0)
            + df["X_tank_w_in [W]"].fillna(0)
            + df.get("X_uv [W]", 0.0)
            + X_sub_in_tank_add
        )
        X_out_tank = df["Xst_tank [W]"] + df["X_tank_w_out [W]"].fillna(0) + X_sub_out_tank_add
        df["Xc_tank [W]"] = X_in_tank - X_out_tank

        df["Xc_mix [W]"] = (
            df["X_tank_w_out [W]"].fillna(0) + df["X_mix_sup_w_in [W]"].fillna(0) - df["X_mix_w_out [W]"].fillna(0)
        )

        # Efficiency
        df["X_eff_ref [-]"] = df["X_ref_tank [W]"] / df["X_cmp [W]"].replace(0, np.nan)
        df["X_eff_sys [-]"] = df["X_ref_tank [W]"] / df["X_tot [W]"].replace(0, np.nan)

        return df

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
            Conditions to solve; :data:`tmhp.standard_conditions.BRINE_TO_WATER`
            (B0/W35, B0/W55, B-5/W45 at the nameplate duty) when omitted.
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
        return _operating_range(self, "brine_to_water", conditions, sink_offset_K=sink_offset_K)
