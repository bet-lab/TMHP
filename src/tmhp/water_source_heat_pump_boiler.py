"""Water source heat pump boiler — physics-based cycle model.

Resolves a vapour-compression refrigerant cycle coupled to a surface-water
source (e.g. river) on the evaporator side and a lumped-capacitance hot-water
tank on the condenser side. At each time step the model finds the
minimum-power operating point via 1D Brent optimization over the evaporator
approach temperature difference, while the condenser temperature is solved
analytically.

The water source is treated as an infinite-capacity thermal boundary: the
evaporator draws heat from the source-water stream through an NTU-based heat
exchanger without depleting it, so no long-term source temperature drift is
tracked. (This distinguishes the model from the ground source variant, which
resolves borehole g-functions.)
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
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
from ._operating_stop import OperatingStop, limit_behind
from ._opt_utils import safe_float_attr
from ._source_boiler import (
    APPROACH_MIN_K,
    BOREHOLE_DEPTH_DEFAULT_M,
    BOREHOLE_LOAD_DESIGN_W_PER_M,
    approach_bracket,
    close_source_temperature,
    close_tank_hx,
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
from ._superheat import cycle_superheat, evaporator_approach_min, liquid_subcooling
from ._tank_solve import solve_lumped_tank
from ._validation import validate_ctor, validate_dynamic, validate_steady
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
    T_WATER_BOIL_C,
    TANK_LEVEL_MIN,
    ControlState,
    CycleSolveOutcome,
    StepContext,
    check_hp_schedule_active,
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
    calc_mixing_valve_flows,
    calc_mixing_valve_temp,
)
from .heat_exchanger import (
    calc_phase_change_hx_effectiveness,
    calc_tank_hx_conductance,
    tank_hx_input,
    tank_hx_rating_side,
)
from .heat_transfer import calc_simple_tank_UA
from .min_capacity import MIN_CAPACITY_KEY, is_below_min_capacity, steady_min_capacity, steady_part_load
from .operating_limits import dynamic_notice, note_refusal, steady_notice
from .reference_state import ExchangerInput, HXSide, RatingCondition, ReferenceStateMixin
from .refrigerant import (
    calc_ref_state,
    calc_ref_state_without_discharge,
    props_si,
    reportable_state,
    with_discharge_state,
)
from .source_fluid import (
    SOURCE_FLUID_FREEZING,
    WATER_LOOP_DESIGN_INLET_C,
    WATER_LOOP_FLUID_DEFAULT,
    SourceFluid,
    freeze_violation,
    limit_duty_to_source_freeze,
    resolve_source_fluid,
    source_freeze_limited,
)
from .standard_conditions import StandardCondition
from .standard_conditions import operating_range as _operating_range
from .thermodynamics import calc_exergy_flow

if TYPE_CHECKING:
    from .dynamic_context import Subsystem


#: Saturation states an off-mode row reports as NaN next to the cycle state points.
_OFF_STATE_NAN_KEYS: tuple[str, ...] = (
    "T_ref_evap_sat [°C]",
    "T_ref_cond_sat_v [°C]",
    "T_ref_cond_sat_l [°C]",
    "P_ref_evap_sat [Pa]",
    "P_ref_cond_sat_v [Pa]",
    "P_ref_cond_sat_l [Pa]",
    "h_ref_evap_sat [J/kg]",
    "h_ref_cond_sat_v [J/kg]",
    "h_ref_cond_sat_l [J/kg]",
)


class WaterSourceHeatPumpBoiler(ReferenceStateMixin, CompressorMapPlotMixin):
    """Water source heat pump boiler with surface-water source and lumped-tank model.

    The refrigerant cycle is resolved via CoolProp with user-specified
    superheat / subcool margins. An optimizer minimises total cycle
    electrical input subject to NTU-based evaporator constraints against the
    source-water temperature and analytical condenser temperature relations.

    ``hp_capacity`` and ``ref`` are enough to build a machine; the sizes left
    as ``None`` follow the capacity (:mod:`tmhp._source_boiler`), so the rated
    cycle is the same at every capacity: ``LMTD_tank_hx_rated`` (4.0 K) a plate
    condenser at the rated circulation flow ``m_dot_w_rated = hp_capacity /
    (c_w dT_w_rated)`` (5 K rise; the tank water enters it) and
    ``LMTD_water_rated`` (6.5 K) the source evaporator at the rated source
    flow, each exchanger's conductance ``UA = hp_capacity / LMTD``
    (:func:`tmhp.default_inputs.estimate_rated_LMTD`, #311, recorded in
    ``default_input_estimates``; giving ``UA_tank_hx`` or ``UA_water`` instead
    is deprecated), source-loop flow ``dV_b_f_lpm =
    0.75 * hp_capacity / (rho c * 3 K)`` (3.58 L/min per kW), ``E_pmp =
    75 W/ton * hp_capacity`` (21.3 W per kW), and a submerged coil ``H_b`` of
    200 m or as long as the rated source-side heat needs at 50 W/m. A value
    the caller gives is used as given. ``UserWarning`` is raised for a
    caller's coil above 80 W/m, for a laminar default flow, and for an upper
    tank set point whose condensing temperature is at or above the
    refrigerant's critical temperature.

    In every running result the evaporator approach is at least
    ``dT_superheat + dT_hx_min`` and the suction superheat is
    ``dT_superheat``, or less where the discharge-temperature control
    (``x_suction_min`` below 1) lowers it; on a compressor speed bound the
    tank heat exchanger is closed on the heat actually delivered (``dT_ref_tank [K]``,
    ``tank_hx_residual [W]``). In ``analyze_dynamic`` the cycle of a step is
    solved against the fluid the coil returns from that step's source water
    (``T_source_w_schedule``) while it carries that step's own extraction.

    ``source_fluid`` names the liquid circulating in the coil
    (:mod:`tmhp.source_fluid`): ``"water"`` (default) or an antifreeze mixture
    such as ``"MPG-25%"``. The loop liquid is never colder than its operating
    limit, the freezing point plus 3 K (3 °C for water): a duty that would
    chill it further is reduced to a smaller one that does not, found by a
    search that need not reach the largest (``capacity_binding ==
    "source_fluid_freezing"``), and when the search finds none the compressor
    stays off with ``failure_reason == "source_fluid_freezing"``.
    Source water colder than about 6 °C at full duty therefore needs an
    antifreeze mixture in the coil.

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
    ``reduced_duty_fraction [-]``. That covers the source-water temperatures
    at which the condensing limit governs the whole stretch down to the
    smallest duty, checked once per temperature with three cycles
    (:func:`tmhp.compressor_envelope.condensing_stretch`). Where another limit
    governs on it (the source water's freezing limit), reduced-duty charging
    is withheld: the step is solved exactly as ``"stop"`` solves it, and
    ``reduced_duty_withheld`` names what withheld it. The set points are
    capped where the smallest continuous duty meets the limit, evaluated with
    the loop liquid entering the heat pump at ``Ts``
    (``charge_limit_reference_C``); each step applies the limit of its own
    source. If the reduced duty is withheld with that liquid, they are capped
    where ``"stop"`` caps them, and the unit charges as with ``"stop"`` on
    warmer source water too. ``analyze_steady`` is the same with either value.
    """

    # Heat and power rates of the running cycle; a step reports them
    # multiplied by the fraction of the step the compressor ran. Source-loop
    # flows stay at their running values.
    _RUNTIME_SCALED_KEYS: tuple[str, ...] = (
        "E_cmp [W]",
        "Q_cmp_loss [W]",
        "E_pmp [W]",
        "E_tot [W]",
        "Q_bhe [W]",
        "Q_ref_tank [W]",
        "Q_ref_water [W]",
        "m_dot_ref [kg/s]",
    )
    _RATING_FAMILY = "WSHPB"
    _RATING_DEFAULT_MODE = "heating"

    #: A copy or a pickle waits for the end of a solve (tmhp._model_lock).
    __getstate__ = state_between_solves

    def __init__(
        self,
        # 1. Refrigerant / cycle / compressor
        ref: str = "R290",
        V_cmp_ref: float | None = None,
        # 2. Heat exchanger UA
        UA_tank_hx: float | None = None,
        UA_water: float | None = None,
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
        # 4. Submerged source-water coil: one coil of length H_b [m]; its N_1 x N_2 pipes share the loop flow
        N_1: int | None = None,
        N_2: int | None = None,
        B: float | None = None,
        D_b: float | None = None,
        H_b: float | None = None,
        r_b: float | None = None,
        R_b: float | None = None,
        k_g: float | None = None,
        k_p: float = 0.4,
        r_out: float = 0.016,
        r_in: float = 0.013,
        D_s: float = 0.025,
        dV_b_f_lpm: float | None = None,
        k_s: float | None = None,
        c_s: float | None = None,
        rho_s: float | None = None,
        E_pmp: float | None = None,
        v_river: float = 0.5,
        # 6. Superheat / subcool
        dT_superheat: float = 5.0,
        dT_subcool: float = 5.0,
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
        # 10. t_max_s has no effect; dt_s is the exergy time step until the first run
        t_max_s: float | None = None,
        dt_s: float = 3600,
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
        # UA_water (positional above) instead is deprecated.
        LMTD_tank_hx_rated: float | None = None,
        LMTD_water_rated: float | None = None,
        compressor_scale: CompressorMapScale | None = None,
        rps_rated: float | None = None,
        T_dis_max: float | Literal["auto"] | None = "auto",
        x_suction_min: float | Literal["auto"] | None = 1.0,
        T_cond_max: float | Literal["auto"] | None = "auto",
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
        # Older names (deprecated):
        refrigerant: str | None = None,
        V_disp_cmp: float | None = None,
        UA_tank: float | None = None,  # deprecated alias for UA_tank_hx
        UA_cond_design: float | None = None,
        UA_evap_design: float | None = None,
        # Liquid of the source loop (None: water)
        source_fluid: str | SourceFluid | None = None,
        # What a dynamic run does where the nameplate duty meets the condensing
        # limit: "reduce_duty" (an inverter: the compressor slows down and keeps
        # charging) or "stop" (the charge ends there). See the class docstring.
        condensing_limit_control: str = CONTROL_REDUCE_DUTY,
    ) -> None:
        """Set up a water-source heat pump boiler: its refrigerant cycle, source-water loop and coil, tank and controls.

        Every argument has a default, so ``WaterSourceHeatPumpBoiler()`` is an 8 kW R290 machine. An argument left as
        None is derived as its entry says; the values estimated from equipment catalogues (``V_cmp_ref``, ``UA_tank_hx``
        and ``UA_water``) are recorded in ``default_input_estimates``. The arguments under *Arguments without effect*
        are checked, no run depends on them, and giving one raises DeprecationWarning. A request that an operating
        limit refuses is delivered short at a smaller duty that runs (``capacity_clamped == "max"``), or leaves the unit
        off when the model finds none (``failure_reason`` names why); a request below what the compressor delivers at
        ``rps_min`` is off, as that entry says. The smaller duty is found by a search, which need not reach the largest
        duty that runs, so a smaller request can run where a larger one is delivered short or off; ``capacity_binding``
        names what the model found to bind it. A request is compared with what the unit delivers within the tolerance
        of the solve, so one within that tolerance of a limit can be met in full, even on a row marked
        ``capacity_clamped == "max"``.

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
            W10/W55 by default), at which ``rps_rated`` is solved. It sizes the defaults of ``V_cmp_ref``,
            ``m_dot_w_rated``, ``UA_tank_hx``, ``UA_water``, ``dV_b_f_lpm``, ``E_pmp`` and ``H_b``, and a dynamic
            run charges the tank at this duty, or at the smaller duty an operating limit leaves.
        compressor_scale
            Scaling of the compressor maps, a :class:`~tmhp.compressor_efficiency.CompressorMapScale`. The maps
            (volumetric efficiency ``eta_v``, overall efficiency ``eta_ov`` and heat-loss share ``f_loss``) are
            fitted to one measured 46 cm³ R290 scroll; a scale matches them to another machine, and
            :func:`tmhp.calibrate_compressor` fits one to a catalogue. None: the maps as they are. Anything else, a
            subclass of CompressorMapScale included, raises TypeError.
        rps_min [rev/s]
            Lowest compressor speed of every solve, the solve of the rated speed included. Give it below
            ``rps_max`` (below 150 when ``rps_max`` is None). A steady request smaller than what the compressor
            delivers at this speed leaves the unit off (``failure_reason == "compressor_min_speed"``); a dynamic run
            meets smaller loads by switching the compressor on and off.
        rps_max [rev/s]
            Highest compressor speed. None: ``max(120, 1.5 rps_rated)``, set once ``rps_rated`` is known; the rated
            speed itself is then searched up to 150. A given value also bounds the search for the rated speed.
        rps_rated [rev/s]
            Compressor speed of the reference state, at which the machine delivers ``hp_capacity`` at the rating
            condition. None: solved there between ``rps_min`` and ``rps_max``; a capacity that no speed in that
            range delivers, or a rating point that condenses above ``T_cond_max``, raises ``ReferenceStateError``.
            A given value is used as given. It sets the default ``rps_max`` and is the denominator of the reported
            speed ratio ``n_star [-]``.
        m_dot_ref_rated [kg/s]
            Refrigerant mass flow of the reference state. None: the mass flow of the state that delivers
            ``hp_capacity`` at the rating condition, solved even when ``rps_rated`` is given (that solve does not
            use the given speed); with ``rps_rated`` given, a state that cannot be solved leaves it None and issues
            a RuntimeWarning. With both given, nothing is solved and ``reference_state`` is None. It is stored
            only: no calculation uses it.
        rated_condition
            Rating condition of the reference state. None: the EN 14511-2 W10/W55 point (loop liquid entering the
            evaporator at 10 °C, water leaving the tank heat exchanger at 55 °C). A
            mapping with any of the keys ``mode``, ``source_T_C``, ``load_T_C`` and ``standard`` changes that point
            (other keys raise ValueError, and a changed temperature without ``standard`` is named "user-specified
            rating condition"), and ``"heating"`` is the only mode it accepts (another raises ValueError); a
            :class:`~tmhp.reference_state.RatingCondition` is used as given, its heat-exchanger sides included and
            its mode not checked. The defaults of ``UA_tank_hx`` and ``UA_water`` do not depend on it.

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
            raises ValueError. The ``"reduce_duty"`` cap is evaluated as ``Ts`` says
            (``charge_limit_reference_C``), each step applies the limit of its own source water, and the class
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
            with which the model runs, in ``analyze_steady`` and ``analyze_dynamic`` alike. None:
            ``hp_capacity / (c_w dT_w_rated)``. 0: no circulating water, a coil in or around the tank whose
            ``UA_tank_hx`` works against the tank temperature.
        LMTD_water_rated [K]
            Rating-point LMTD of the source-water heat exchanger, the evaporator between the loop liquid and the
            refrigerant. Its conductance is ``UA_water = hp_capacity / LMTD_water_rated`` [W/K]. It carries ``eps C
            (T_in - T_evap)`` with ``eps = 1 - exp(-UA_water / C)``, ``C`` the heat-capacity rate of the loop liquid at
            ``dV_b_f_lpm`` and ``T_in`` the loop liquid entering it, warmed by the pump, or less where the evaporator
            runs at the smallest approach ``dT_superheat`` admits. The LMTD is the nameplate
            divided by the conductance, so it is the exchanger's log-mean temperature difference at the rating point
            only where the exchanger carries the nameplate there. The evaporator absorbs the nameplate less the
            compressor work, so its LMTD at the rating point is smaller than this value by that ratio. None: 6.5 K
            (:func:`tmhp.default_inputs.estimate_rated_LMTD`), recorded in ``default_input_estimates``. A duty it cannot
            carry at any approach is delivered short or leaves the unit off, as the introduction says (``failure_reason
            == "hx_not_converged"`` when it leaves it off). Must be positive and finite.

        Source-water loop
        -----------------
        Ts [°C]
            Temperature of the source water around the coil. ``analyze_dynamic`` uses it at every step when
            ``T_source_w_schedule`` is None. The ``"reduce_duty"`` set-point cap of ``condensing_limit_control`` is
            evaluated with ``analyze_steady`` at ``T_source=Ts``, that is with the loop liquid entering the heat
            pump at ``Ts``, and this value is kept as ``charge_limit_reference_C``. ``analyze_steady`` takes the
            loop temperature from its own ``T_source`` (reported as ``T_bhe_f_out [°C]``); its ``Ts [°C]`` is this
            argument.
        source_fluid
            Liquid of the source loop, circulating between the heat pump and the coil: ``"water"``; an antifreeze
            mixture by mass ``"<base>-<percent>%"`` with base ``MEG`` (ethylene glycol), ``MPG`` (propylene glycol)
            or ``ethanol`` and 5 to 60 %, whose freezing point and properties CoolProp gives at 0 °C; or a
            :class:`~tmhp.source_fluid.SourceFluid`. None: ``"water"``. Anything else raises ValueError. Its
            density and heat capacity enter the source-side heat balance, the coil, the default ``dV_b_f_lpm`` and
            the default ``UA_water``; its viscosity at 10 °C enters the computed ``R_b`` and the laminar-flow
            check, and its conductivity the computed ``R_b``. The loop liquid is kept at or above its operating
            limit (the freezing point plus 3 K, 3 °C for water, unless a ``SourceFluid`` sets its own): a duty that
            would cool it further is reduced (``capacity_binding == "source_fluid_freezing"``), and with no such
            duty the unit is off (``failure_reason == "source_fluid_freezing"``).
        dV_b_f_lpm [L/min]
            Flow of the loop liquid through the coil and the evaporator, the same in every result. None:
            ``0.75 hp_capacity / (rho c_p 3 K)`` with ``rho`` and ``c_p`` of ``source_fluid``, the flow at which
            the rated source-side heat changes the loop temperature by 3 K (3.58 L/min per kW of water); a default
            flow that is laminar in the ``N_1 N_2`` coil pipes (Reynolds number below 2300, with the viscosity of
            ``source_fluid`` at 10 °C) issues a UserWarning. The default ``UA_water`` and the computed ``R_b`` are
            stated at this flow. Must be positive.
        E_pmp [W]
            Electric power of the source-loop pump while the compressor runs; the pump is off with the unit. It is
            counted in ``E_tot``, and its heat warms the loop liquid by ``E_pmp / (m_dot c_p)`` before it reaches
            the evaporator, so the source water gives the evaporator duty less ``E_pmp``. None: 75 W per ton of
            ``hp_capacity`` (21.3 W per kW, ASHRAE pumping grade B). Must not be negative.

        Source-water coil
        -----------------
        N_1
            With ``N_2``, the number of parallel pipes of the coil, ``N_1 N_2``, which share the loop flow equally.
            The product enters the computed ``R_b``, through the flow per pipe, and the laminar-flow check of the
            default ``dV_b_f_lpm``; the heat the coil exchanges is that of one coil of length ``H_b`` with ``R_b``
            at the whole loop flow. Giving it changes the default ``H_b`` (see ``H_b``). None: 1. Must be a
            positive integer.
        N_2
            The second factor of the number of parallel pipes ``N_1 N_2`` (see ``N_1``). None: 1. Must be a
            positive integer.
        H_b [m]
            Length of the coil, along which ``R_b`` applies: it returns the loop liquid at ``T_in + Q / (m c_p)``
            with ``Q = eps m c_p (T_water - T_in)`` and ``eps = 1 - exp(-H_b / (R_b m c_p))``, ``m`` the loop mass
            flow and ``T_water`` the source water, so the liquid leaves between ``T_in`` and ``T_water``. With the
            computed ``R_b`` the coil is a U-tube whose two legs each run this length. None:
            ``max(200 m, 0.75 hp_capacity / (50 W/m))`` when ``N_1`` and ``N_2`` are None too, so that the rated
            source-side heat is at most 50 W/m, and 200 otherwise. A coil described by the caller (any of
            ``N_1``, ``N_2``, ``H_b`` given) issues a UserWarning when the rated source-side heat
            ``0.75 hp_capacity`` is above 80 W per metre of ``H_b``.
        r_out [m]
            Outer radius of each coil pipe, for the pipe wall and the outside convection of the computed ``R_b``.
            Require ``r_in < r_out < r_b``.
        r_in [m]
            Inner radius of each coil pipe: ``2 r_in`` is the bore of the convection inside it, in the computed
            ``R_b``, and of the laminar-flow check.
        D_s [m]
            Half the distance between the centres of the coil's two legs, which sit at ``+D_s`` and ``-D_s``, for
            the computed ``R_b``. That computation takes the water around the legs as perfectly conducting, so
            ``D_s`` changes ``R_b`` very little.
        k_p [W/(m·K)]
            Thermal conductivity of the pipe wall, for the computed ``R_b``.
        v_river [m/s]
            Speed of the source water flowing across the coil pipes, for the outside convection of the computed
            ``R_b`` (the Churchill-Bernstein correlation for a cylinder in cross-flow, with water properties at
            about 15 °C). Must be positive.
        R_b [m·K/W]
            Thermal resistance between the loop liquid and the source water per metre of ``H_b``. None: computed
            once at construction for a U-tube whose two legs lie in the source water and act in parallel, each with
            the convection inside it at the flow per pipe (``dV_b_f_lpm`` over ``N_1 N_2``, the properties of
            ``source_fluid``, its viscosity at 10 °C), the conduction through its wall (``k_p``) and the convection
            outside it (``v_river``). A value given is used as given. Must be positive.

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
            ``condensing_limit_control`` says. An :class:`~tmhp.operating_limits.OperatingLimitWarning` is issued
            when charging the tank to it at ``hp_capacity`` needs a condensing temperature (the set point plus
            ``hp_capacity / K_tank_hx``) at or above the critical temperature of ``ref``. Must be above
            ``T_tank_w_lower_bound``.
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
            conduction through the top and the bottom) with ``h_o`` outside. It is the value a dynamic run uses
            when ``analyze_dynamic`` gets no ``T_sur_schedule``. A run with a schedule keeps its last step's value
            on the model, so a later run without a schedule uses that value. ``analyze_steady`` has no wall loss.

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
            ``T_tank_w_upper_bound`` or not above ``T_tank_w_in``.
        T_tank_w_in [°C]
            Mains water temperature: the make-up water entering the tank and the cold side of the mixing valve. It
            is the value a dynamic run uses when ``analyze_dynamic`` gets no ``T_sup_w_schedule``; with a schedule
            every step takes the schedule's, and reports it as ``T_tank_w_in [°C]`` unless a subsystem warms the
            water on its way to the tank. ``analyze_steady`` draws no water and only reports it.
        Heat-pump schedule
        ------------------
        hp_on_schedule
            Hours of the day in which the heat pump may run, a list of ``(start_hour, end_hour)`` windows with
            ``0 <= start_hour <= end_hour <= 24``. The hour of a step is its start time in the run modulo 24 h; the
            step is in a window when ``start_hour <= hour < end_hour``, for the whole step. Outside every window the
            compressor is off, whatever the tank temperature and the minimum run time. None: ``[(0.0, 24.0)]``,
            always; an empty list has no window, so the compressor never runs. Split a window across midnight in
            two; ``start_hour == end_hour`` is an empty window.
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
            :class:`~tmhp.subsystems.SolarThermalCollector` has neither method and raises TypeError. The water-source
            boiler has no solar thermal variant; the air-source and ground-source boilers have them, for example
            :class:`~tmhp.ashpb_stc_preheat.ASHPB_STC_preheat` and :class:`~tmhp.gshpb_stc_tank.GSHPB_STC_tank`.
        pv
            Subsystem on the tank in the place of a photovoltaic system, with the same methods and the same coupling as
            ``stc``. None: none. A :class:`~tmhp.subsystems.PhotovoltaicSystem` has neither method and raises TypeError.
            The water-source boiler has no battery variant; :class:`~tmhp.ashpb_pv_ess.ASHPB_PV_ESS` and
            :class:`~tmhp.gshpb_pv_ess.GSHPB_PV_ESS` supply the heat pump from a photovoltaic system, a battery and the
            grid.
        uv
            UV disinfection lamp in the tank, a :class:`~tmhp.subsystems.UVLamp` or another subsystem with the same
            methods. None: no lamp. Each step adds the lamp's step-average electric power to ``E_tot`` and
            ``heat_to_water_fraction`` of it to the tank water as heat.

        Exergy
        ------
        dt_s [s]
            Time step kept on the model as ``dt`` until the first ``analyze_dynamic``, which steps with the
            ``dt_s`` passed to it and keeps that instead; only ``postprocess_exergy`` reads ``dt``, for the tank's
            stored exergy ``Xst_tank [W]``. Must be positive.

        Arguments without effect
        ------------------------
        T0 [°C]
            Dead-state temperature for the exergy, stored as ``T0_K``. No calculation uses it: ``analyze_steady``
            takes the dead state from its own ``T0`` and ``analyze_dynamic`` from ``T0_schedule``. None: the model
            stores 0 °C. Giving it raises DeprecationWarning. Must lie within [-90, 100].
        dV_mix_w_out_max [m³/s]
            Largest hot-water flow at the mixing-valve outlet, stored as ``dV_mix_w_out_max``. No calculation uses
            it: the draw of a dynamic run is the ``dhw_usage_schedule`` of ``analyze_dynamic``. None: the model
            stores 0.0001. Giving it raises DeprecationWarning. Must be positive.
        B [m]
            Distance between neighbouring boreholes of a borefield. The model has no borefield, and no calculation
            uses it. None: the model stores 6.0. Giving it raises DeprecationWarning. Must be positive.
        D_b [m]
            Buried depth of a borehole. No calculation uses it. None: the model stores 0. Giving it raises DeprecationWarning. Must not be
            negative.
        r_b [m]
            Borehole radius. No calculation uses it: the computed ``R_b`` places the coil's legs in the source
            water itself. None: the model stores 0.08. Giving it raises DeprecationWarning. Must be above ``r_out``.
        k_g [W/(m·K)]
            Thermal conductivity of borehole grout. The coil has no grout: no calculation uses it, and the model
            does not store it. Giving it raises DeprecationWarning. Must be positive.
        k_s [W/(m·K)]
            Thermal conductivity of the ground. The model has no ground: the source water is a boundary of
            unlimited heat capacity at its own temperature, so no calculation uses it. None: the model stores 2.0.
            Giving it raises DeprecationWarning. Must be positive.
        c_s [J/(kg·K)]
            Specific heat capacity of the ground. No calculation uses it. None: the model stores 800. Giving it raises DeprecationWarning. Must
            be positive.
        rho_s [kg/m³]
            Density of the ground. No calculation uses it. None: the model stores 2000. Giving it raises DeprecationWarning. Must be positive.
        t_max_s [s]
            Longest run a g-function grid is prepared for. The model has no g-function and discards the value.
            Giving it raises DeprecationWarning. Must be positive.
        """
        validate_ctor("WSHPB", with_stored_values("WSHPB", locals()))
        warn_deprecated_arguments("WSHPB", locals())
        without_effect = resolve_arguments_without_effect("WSHPB", locals())
        self.condensing_limit_control: str = resolve_condensing_limit_control(condensing_limit_control)
        #: The stretch on the condensing limit at the step's source water (:meth:`_charge_stretch`).
        self._charge_stretch_cache: tuple[float, float | None, str | None] | None = None
        self._operating_stop = OperatingStop()
        # Liquid of the source loop: its properties enter the source-side
        # balances, its freezing point the operating limit (tmhp.source_fluid).
        fluid = resolve_source_fluid(source_fluid, WATER_LOOP_FLUID_DEFAULT)
        self.source_fluid: SourceFluid = fluid
        # Capacity-scaled defaults (tmhp._source_boiler): a machine given only
        # hp_capacity and a refrigerant keeps the same rated performance at any
        # capacity. Every value the caller supplies is used as given.
        flow_defaulted = dV_b_f_lpm is None
        if dV_b_f_lpm is None:
            dV_b_f_lpm = default_source_flow_lpm(hp_capacity, fluid.rho, fluid.cp)
        if N_1 is None and N_2 is None and H_b is None:
            # The coil is as long as the rated source-side heat needs at 50 W/m
            # (never shorter than the 200 m of the default 8 kW machine).
            N_1, N_2 = 1, 1
            H_b = max(BOREHOLE_DEPTH_DEFAULT_M, rated_source_heat(hp_capacity) / BOREHOLE_LOAD_DESIGN_W_PER_M)
        else:
            N_1 = 1 if N_1 is None else N_1
            N_2 = 1 if N_2 is None else N_2
            H_b = BOREHOLE_DEPTH_DEFAULT_M if H_b is None else H_b
            warn_if_field_overloaded(hp_capacity, 1, H_b, "WaterSourceHeatPumpBoiler source-water coil")
        if E_pmp is None:
            E_pmp = default_pump_power(hp_capacity)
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
        if UA_water is None:
            UA_water = UA_evap_design
        # Heat exchangers from their rating-point LMTD, UA = hp_capacity / LMTD
        # (#311). Tank: the plate condenser at the rated circulation flow
        # (tmhp._source_boiler); the tank water entering it is the tank
        # temperature. Source: the evaporator at the rated source flow.
        self.dT_w_rated: float = float(dT_w_rated)
        self.m_dot_w_rated: float = rated_circulation_flow(hp_capacity, self.dT_w_rated, m_dot_w_rated)
        self.LMTD_tank_hx_rated, UA_tank_hx = self._rated_conductance(
            tank_hx_input(LMTD_tank_hx_rated, UA_tank_hx, self.m_dot_w_rated), nameplate=hp_capacity
        )
        self.LMTD_water_rated, UA_water = self._rated_conductance(
            ExchangerInput(
                "LMTD_water_rated", LMTD_water_rated, LIQUID_SOURCE_EVAPORATING_STRATUM, "UA_water", UA_water
            ),
            nameplate=hp_capacity,
        )
        warn_if_setpoint_unreachable(
            what="WaterSourceHeatPumpBoiler",
            ref=ref,
            T_tank_w_upper_bound=T_tank_w_upper_bound,
            hp_capacity=hp_capacity,
            K_tank_hx=calc_tank_hx_conductance(UA_tank_hx, self.m_dot_w_rated),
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
        self.UA_water = UA_water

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
        limit_tank_setpoints_to_envelope(self, "WaterSourceHeatPumpBoiler")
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
        self.N_1 = N_1
        self.N_2 = N_2
        self.B = without_effect["B"]
        self.D_b = without_effect["D_b"]
        self.H_b = H_b
        self.r_b = without_effect["r_b"]
        self.k_s = without_effect["k_s"]
        self.c_s = without_effect["c_s"]
        self.rho_s = without_effect["rho_s"]
        self.alp_s = self.k_s / (self.c_s * self.rho_s)
        self.E_pmp = E_pmp
        self.dV_b_f_m3s = dV_b_f_lpm * cu.L2m3 / cu.m2s
        self.v_river = v_river
        #: Loop-liquid viscosity of the source-side Reynolds number [Pa s], at
        #: the design liquid temperature (heating rating inlet, 10 °C; see
        #: :mod:`tmhp.source_fluid`).
        self.mu_bhe_f_design: float = fluid.viscosity(WATER_LOOP_DESIGN_INLET_C)
        mu_design = self.mu_bhe_f_design
        if flow_defaulted:
            warn_if_laminar(self.dV_b_f_m3s, max(1, N_1 * N_2), r_in, "WaterSourceHeatPumpBoiler", fluid.rho, mu_design)

        if R_b is None:
            from .g_function import calc_submerged_coil_thermal_resistance

            n_boreholes = max(1, self.N_1 * self.N_2)
            m_flow_total = self.dV_b_f_m3s * fluid.rho
            m_flow_pipe = m_flow_total / n_boreholes

            self.R_b = calc_submerged_coil_thermal_resistance(
                r_out=r_out,
                r_in=r_in,
                D_s=D_s,
                k_p=k_p,
                m_flow_pipe=m_flow_pipe,
                rho_f=fluid.rho,
                mu_f=mu_design,
                cp_f=fluid.cp,
                k_f=fluid.k,
                v_river=self.v_river,
            )
        else:
            self.R_b = R_b

        # Compressor reference state (rated speed, rated mass flow)
        self._initialize_reference_state(
            rps_rated=rps_rated,
            m_dot_ref_rated=m_dot_ref_rated,
            compressor_scale=compressor_scale,
            rated_condition=rated_condition,
        )

        # Subsystems (tmhp.dynamic_context.Subsystem)
        self._subsystems: dict[str, Any] = coupled_subsystems(
            type(self).__name__, SUBSYSTEM_ALTERNATIVES["WSHPB"], stc=stc, pv=pv, uv=uv
        )
        # Read by _needs_solar_input: a run passes the irradiance when either is given.
        self.stc: Any = stc
        self.pv: Any = pv

        self.Q_tank_LOAD_OFF_TOL: float = 50.0  # W

        self.dt_s: float = dt_s

        # Simulation state tracking (dynamically updated in analyze_dynamic)
        self.time: np.ndarray = np.array([])
        self.dt: float = dt_s
        self._opt_evals: int = 0
        self.T_bhe_f: float = self.Ts
        self.T_bhe: float = self.Ts
        self.T_bhe_f_out: float = self.Ts
        self.T_bhe_f_out_K: float = self.Ts_K
        self.Q_bhe: float = 0.0
        #: Source-water temperature of the step being simulated [K] (analyze_dynamic).
        self._T_source_w_step_K: float = self.Ts_K

        # Reduced-duty charging: the thermostat's cap is the charging limit
        # with the loop liquid entering the heat pump at ``Ts`` (it solves
        # cycles, so it comes last).
        #: Source temperature the thermostat's cap was evaluated at [degC].
        self.charge_limit_reference_C: float = float(self.Ts)
        if self.condensing_limit_control == CONTROL_REDUCE_DUTY:
            limit_tank_setpoints_to_charge_limit(
                self,
                "WaterSourceHeatPumpBoiler",
                steady_smallest_duty(self, T_source=self.charge_limit_reference_C),
                f"with the loop liquid entering the heat pump at Ts={self.charge_limit_reference_C:g} °C",
                steady_cycle(self, T_source=self.charge_limit_reference_C),
            )

        # NOTE: Removed self.dV_mix_w_out, self.dV_tank_w_in, self.dV_mix_sup_w_in
        # They will be passed inside `flow_state: dict`.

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

    def _calc_off_state(self, T_tank_w: float, T0: float, flow_state: dict) -> dict:
        """Off-mode row: no heat, no power, and no refrigerant state.

        The compressor is stopped, so the cycle state points do not exist:
        they are NaN, as in the other boilers (they used to carry the source
        and tank temperatures as placeholders, which read like a cycle).
        """
        T_tank_w_K = cu.C2K(T_tank_w)
        mix = calc_mixing_valve_temp(T_tank_w_K, self.T_tank_w_in_K, self.T_mix_w_out_K)

        result: dict = reportable_state(
            calc_ref_state(
                T_evap_K=self.T_bhe_f_in_K,
                T_cond_K=T_tank_w_K,
                refrigerant=self.ref,
                eta_ov=1.0,
                f_loss=0.0,
                dT_superheat=self.dT_superheat,
                dT_subcool=self.dT_subcool,
                is_active=False,
            )
        )
        result.update(dict.fromkeys(_OFF_STATE_NAN_KEYS, np.nan))
        result.update(
            {
                "hp_is_on": False,
                "converged": True,
                "converged_rps": True,
                "capacity_clamped": None,
                "T_tank_w [°C]": T_tank_w,
                "T0 [°C]": T0,
                "T_mix_w_out [°C]": cu.K2C(mix["T_mix_w_out_K"]),
                "T_tank_w_in [°C]": self.T_tank_w_in,
                "Ts [°C]": self.Ts,
                "T_bhe [°C]": getattr(self, "T_bhe", self.Ts),
                "T_bhe_f [°C]": getattr(self, "T_bhe_f", self.Ts),
                "T_bhe_f_in [°C]": cu.K2C(getattr(self, "T_bhe_f_in_K", self.Ts_K)),
                "T_bhe_f_out [°C]": cu.K2C(getattr(self, "T_bhe_f_out_K", self.Ts_K)),
                # No condensing pressure on a stopped compressor: undefined (result-keys.rst).
                "dV_mix_w_out [m3/s]": flow_state.get("dV_mix_w_out", 0.0),
                "dV_tank_w_in [m3/s]": flow_state.get("dV_tank_w_in", 0.0),
                "dV_tank_w_out [m3/s]": flow_state.get("dV_tank_w_out", 0.0),
                "dV_mix_sup_w_in [m3/s]": flow_state.get("dV_mix_sup_w_in", 0.0),
                "dV_bhe_f [m3/s]": self.dV_b_f_m3s,
                "Q_bhe [W]": 0.0,
                "Q_ref_tank [W]": 0.0,
                "Q_ref_water [W]": 0.0,
                "E_cmp [W]": 0.0,
                "Q_cmp_loss [W]": 0.0,
                "E_pmp [W]": 0.0,
                "E_tot [W]": 0.0,
                "m_dot_ref [kg/s]": 0.0,
                "cmp_rpm [rpm]": 0.0,
                "cop_ref [-]": np.nan,
                "cop_sys [-]": np.nan,
            }
        )
        return result

    @property
    def K_tank_hx(self) -> float:
        """Heat the tank heat exchanger carries per kelvin of condensing temperature above the tank water [W/K].

        ``C_w (1 - exp(-UA_tank_hx / C_w))`` with ``C_w = m_dot_w_rated c_w`` (the
        plate condenser at its rated circulation flow, the tank water entering
        it), or ``UA_tank_hx`` without circulating water (``m_dot_w_rated = 0``).
        """
        return calc_tank_hx_conductance(self.UA_tank_hx, self.m_dot_w_rated)

    def _rating_side(self, role: str, mode: str, T_in_C: float) -> HXSide:
        """Source-water evaporator (source) and the tank heat exchanger (load, rated at the standard's water outlet)."""
        if role == "source":
            return HXSide("water", T_in_C, self.UA_water, self.dV_b_f_m3s, self.source_fluid.rho * self.source_fluid.cp)
        return tank_hx_rating_side(T_in_C, self.UA_tank_hx, self.m_dot_w_rated, self.hp_capacity)

    @envelope_checked(reject=False)
    @reject_invalid_efficiency
    def _calc_state(
        self,
        dT_ref_water: float,
        T_tank_w: float,
        Q_tank_load: float,
        T0: float,
        *,
        flow_state: dict,
        source_temperature_K: float | None = None,
    ) -> dict | None:
        if Q_tank_load <= 0:
            return self._calc_off_state(T_tank_w, T0, flow_state)

        # 1. Analytical Condenser Approach Temperature
        dT_ref_tank = Q_tank_load / self.K_tank_hx

        T_tank_w_K = cu.C2K(T_tank_w)

        # The source fluid leaving the coil and entering the heat pump
        T_source_K = safe_float_attr(self, "T_bhe_f_out_K", cu.C2K(15.0))
        if source_temperature_K is not None:
            T_source_K = source_temperature_K

        fluid = self.source_fluid
        m_dot_cp_b = self.dV_b_f_m3s * fluid.rho * fluid.cp
        T_water_in_K = T_source_K + (self.E_pmp / m_dot_cp_b)

        T_water_sat_K = T_water_in_K - dT_ref_water

        actual_dT_superheat = cycle_superheat(self, dT_ref_water)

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
                T_evap_K=T_water_sat_K,
                T_cond_K=T_cond_K,
                refrigerant=self.ref,
                dT_superheat=actual_dT_superheat,
                x_suction=self._x_suction,
                dT_subcool=actual_dT_subcool,
            )
            P_evap = cs_i["P_ref_cmp_in [Pa]"]
            P_cond = cs_i["P_ref_cmp_out [Pa]"]
            ratio = P_cond / P_evap if P_evap > 0 else 1.0

            # Compressor pressure-ratio envelope guard (see compressor_envelope.py).
            # Ceiling -> reject; floor -> clamp the cycle onto PR_cycle_min by holding
            # the evaporator (water-source) pressure and projecting the condensing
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
                    T_evap_K=T_water_sat_K,
                    T_cond_K=T_cond_K,
                    refrigerant=self.ref,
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
            if (h_cmp_in - h_exp_in) <= 0:
                return None

            scale = self.compressor_scale
            work = compression_work(rho_cmp_in, h_cmp_in, h_cmp_out_isen)

            # Compressor speed (rev/s) at which the condenser duty matches the requested tank load.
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

            # Final state from the compressor's energy balance at the resolved speed.
            cs_i = with_discharge_state(cs_i, h_cmp_out_isen, eta_i.eta_ov, eta_i.f_loss, self.ref)
            h_cmp_out = cs_i["h_ref_cmp_out [J/kg]"]
            if (h_cmp_out - h_exp_in) <= 0:
                return None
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
                "Q_tank": m_dot_i * (h_cmp_out - h_exp_in),
                "Q_source": m_dot_i * (h_cmp_in - cs_i["h_ref_exp_out [J/kg]"]),
                "E_cmp": E_cmp_i,
                "Q_cmp_loss": eta_i.f_loss * E_cmp_i,
            }

        def _cycle(dT_tank: float, rps_fixed: float | None = None) -> dict | None:
            """:func:`_cycle_unchecked`, with a state CoolProp cannot evaluate counted as infeasible.

            ``None`` on a numerical failure of this one approach -- CoolProp's
            ``ValueError``, a root finder of the speed solve out of iterations
            (``RuntimeError``), a ``FloatingPointError`` from SciPy's bounded
            speed search under ``np.errstate`` or another ``ArithmeticError``
            -- so the search rejects the candidate and goes on.
            :class:`InvalidCompressorEfficiency` and any other exception (a
            code error) propagate (#283).
            """
            try:
                return _cycle_unchecked(dT_tank, rps_fixed)
            except InvalidCompressorEfficiency:
                raise
            except (ValueError, RuntimeError, ArithmeticError):
                return None

        # 2. Refrigerant cycle at the approach of the requested duty
        state = _cycle(dT_ref_tank)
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

        cycle_states = state["cs"]
        cmp_rps = state["rps"]
        converged_rps = state["converged_rps"]
        capacity_clamped = state["capacity_clamped"]
        ratio_P_cmp = state["pr"]
        eta = state["eta"]
        m_dot_ref = state["m_dot_ref"]
        dT_ref_tank = state["dT_tank"]
        Q_ref_tank = state["Q_tank"]
        Q_ref_water = state["Q_source"]
        E_cmp = state["E_cmp"]
        h_ref_exp_in = cycle_states["h_ref_exp_in [J/kg]"]
        # Residual of the tank-side closure: zero wherever the compressor meets
        # the request, and driven to zero on a speed bound.
        tank_hx_residual = Q_ref_tank - self.K_tank_hx * dT_ref_tank

        # 4. NTU Evaporator Analysis
        eps = calc_phase_change_hx_effectiveness(self.UA_water, self.dV_b_f_m3s * fluid.rho, fluid.cp)
        Q_water_actual = eps * m_dot_cp_b * (T_water_in_K - T_water_sat_K)
        err = Q_ref_water - Q_water_actual

        # 5. Source-water coil state
        Q_bhe = Q_ref_water - self.E_pmp

        # Fluid enters the coil at T_bhe_f_in_K
        T_bhe_f_in_K = T_water_in_K - Q_ref_water / m_dot_cp_b
        T_bhe_f_out_K = T_source_K

        T_bhe_f = (cu.K2C(T_bhe_f_in_K) + cu.K2C(T_bhe_f_out_K)) / 2
        # Source water the coil needs to return fluid at T_source with this extraction.
        T_bhe = cu.K2C(T_bhe_f_in_K + Q_bhe / (self._coil_effectiveness() * m_dot_cp_b))

        # 6. Assemble
        result: dict = reportable_state(cycle_states)
        result.update(
            {
                "hp_is_on": True,
                "converged": converged_rps,
                "converged_rps": converged_rps,
                "capacity_clamped": capacity_clamped,
                "source_hx_residual [W]": err,
                "T_ref_evap_sat [°C]": cu.K2C(cycle_states.get("T_ref_evap_sat_K", np.nan)),
                "T_ref_cond_sat_v [°C]": cu.K2C(cycle_states.get("T_ref_cond_sat_l_K", np.nan)),
                "T_ref_cond_sat_l [°C]": cu.K2C(cycle_states.get("T_ref_cond_sat_l_K", np.nan)),
                "T0 [°C]": T0,
                "T_ref_cmp_in [°C]": cu.K2C(cycle_states.get("T_ref_cmp_in_K", np.nan)),
                "T_ref_cmp_out [°C]": cu.K2C(cycle_states.get("T_ref_cmp_out_K", np.nan)),
                "T_ref_exp_in [°C]": cu.K2C(cycle_states.get("T_ref_exp_in_K", np.nan)),
                "T_ref_exp_out [°C]": cu.K2C(cycle_states.get("T_ref_exp_out_K", np.nan)),
                "T_tank_w [°C]": T_tank_w,
                "T_mix_w_out [°C]": self.T_mix_w_out,
                "T_tank_w_in [°C]": self.T_tank_w_in,
                "Ts [°C]": self.Ts,
                "T_bhe [°C]": T_bhe,
                "T_bhe_f [°C]": T_bhe_f,
                "T_bhe_f_in [°C]": cu.K2C(T_bhe_f_in_K),
                "T_bhe_f_out [°C]": cu.K2C(T_bhe_f_out_K),
                "dV_bhe_f [m3/s]": self.dV_b_f_m3s,
                "dV_mix_w_out [m3/s]": flow_state.get("dV_mix_w_out", 0.0),
                "dV_tank_w_in [m3/s]": flow_state.get("dV_tank_w_in", 0.0),
                "dV_tank_w_out [m3/s]": flow_state.get("dV_tank_w_out", 0.0),
                "dV_mix_sup_w_in [m3/s]": flow_state.get("dV_mix_sup_w_in", 0.0),
                "P_ref_evap_sat [Pa]": cycle_states.get("P_ref_cmp_in [Pa]", np.nan),
                "P_ref_cond_sat_l [Pa]": cycle_states.get("P_ref_exp_in [Pa]", np.nan),
                "m_dot_ref [kg/s]": m_dot_ref,
                "cmp_rpm [rpm]": cmp_rps * 60,
                "n_star [-]": cmp_rps / self.rps_rated,
                "pr_cmp [-]": ratio_P_cmp,
                "eta_v [-]": eta.eta_v,
                "eta_ov [-]": eta.eta_ov,
                "f_loss [-]": eta.f_loss,
                "h_ref_evap_sat [J/kg]": props_si(
                    "H", "P", cycle_states.get("P_ref_cmp_in [Pa]", 1e5), "Q", 1, self.ref
                ),
                "h_ref_cond_sat_l [J/kg]": h_ref_exp_in,
                # Tank heat-exchanger closure: the approach the cycle ran at and
                # how far the condenser is from carrying the delivered duty.
                "dT_ref_tank [K]": dT_ref_tank,
                "tank_hx_residual [W]": tank_hx_residual,
                "Q_ref_tank [W]": Q_ref_tank,
                "Q_ref_water [W]": Q_ref_water,
                "Q_bhe [W]": Q_bhe,
                "E_cmp [W]": E_cmp,
                "Q_cmp_loss [W]": state["Q_cmp_loss"],
                "E_pmp [W]": self.E_pmp,
                "E_tot [W]": E_cmp + self.E_pmp,
                "cop_ref [-]": (Q_ref_tank / E_cmp) if E_cmp > 0 else np.nan,
                "cop_sys [-]": (Q_ref_tank / (E_cmp + self.E_pmp) if (E_cmp + self.E_pmp) > 0 else np.nan),
            }
        )
        return result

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
        """Solve the evaporator approach at which the source-water HX carries the cycle.

        The approach is at least the one the superheat needs
        (:mod:`tmhp._superheat`): a heat exchanger that would carry the cycle
        at a smaller one runs there with area to spare.

        Returns a :class:`CycleSolveOutcome` naming the failure reason, if any.
        ``source_temperature_K`` is the fluid temperature entering the heat
        pump (default: the model's current ``T_bhe_f_out_K``).

        A request the cycle cannot meet is a failed outcome, never an
        exception: no approach gives a cycle (``cycle_invalid`` or
        ``pr_above_max``), none balances the source-water HX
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
        self._last_pr_event = None  # of this solve: where no approach gets to its pressure ratio there is none
        evaluable = above_ceiling = False

        def _objective(dT_water):
            nonlocal evaluable, above_ceiling
            self._opt_evals += 1
            above_ceiling, earlier = False, self._last_pr_event
            perf = self._calc_state(
                dT_ref_water=dT_water,
                T_tank_w=T_tank_w,
                Q_tank_load=Q_tank_load,
                T0=T0,
                flow_state=flow_state,
                source_temperature_K=source_temperature_K,
            )
            if perf is None:
                # Of this approach only: one without a state to compress leaves the event of the solve before it.
                own = self._last_pr_event is not earlier
                above_ceiling = own and self._infeasible_cycle_reason() == "pr_above_max"
                raise ValueError(f"Cycle impossible at dT_water={dT_water}")

            err = perf.get("source_hx_residual [W]", np.nan)
            if np.isnan(err):
                raise ValueError(f"NaN error at dT_water={dT_water}")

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
            # A cycle existed at some approach but none balances the
            # source-water HX, or no approach gave a cycle at all.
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
            residual = float(final["source_hx_residual [W]"])
            required = float(final["Q_ref_water [W]"])
            if not (math.isfinite(residual) and math.isfinite(required) and required > 0):
                # The source-water heat exchanger has no finite energy balance.
                return failed("hx_not_converged")
            if not source_carries_cycle(self, opt_x, residual, required):
                # The source-water heat exchanger did not close the energy balance.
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
        """Off-mode row for a step the heat pump was asked to run but could not."""
        result = self._calc_off_state(T_tank_w, T0, flow_state)
        result.update({"converged": False, "failure_reason": reason})
        if detail is not None:
            result["failure_detail"] = detail
        return result

    def _thermostat_call(self, ctx: StepContext, is_on_prev: bool) -> bool:
        """Thermostat call for heat at the start of the step.

        See :meth:`GroundSourceHeatPumpBoiler._thermostat_call`.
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

    def _off_cycle_result(self, ctx: StepContext, T_tank_w: float) -> dict:
        """Off-mode row (compressor stopped, nothing asked of it) at ``T_tank_w`` [°C]."""
        perf = self._calc_off_state(T_tank_w, cu.K2C(ctx.T0_K), flow_state=self._step_flow_state(ctx, T_tank_w))
        perf["failure_reason"] = "none"
        return perf

    def _refusal_at(self, ctx: StepContext, T_tank_w: float) -> str | None:
        """Why no duty runs for a tank at ``T_tank_w`` [°C], ``None`` where one does.

        What :meth:`_solve_cycle_at` would say, without closing on the largest duty that runs; see
        :meth:`GroundSourceHeatPumpBoiler._refusal_at`.
        """

        def at_duty(q: float) -> dict:
            return self._solve_cycle_at_duty(ctx, T_tank_w, q)

        result = reduce_duty_within_envelope(self, at_duty(self.hp_capacity), at_duty, self.hp_capacity, any_duty=True)
        if freeze_violation(result, self.source_fluid) is not None:
            result = self._solve_cycle_at(ctx, T_tank_w)
        return None if delivered_tank_heat(result) > 0.0 else limit_behind(result)

    def _solve_cycle_at(self, ctx: StepContext, T_tank_w: float, Q_request: float | None = None) -> dict:
        """Cycle delivering ``hp_capacity`` to a tank at ``T_tank_w`` [°C].

        A running result, or an off-mode row carrying the reason the call
        could not run; see :meth:`GroundSourceHeatPumpBoiler._solve_cycle_at`
        (including the duty reduction outside the discharge limit and on the
        source fluid's freezing limit). ``Q_request`` [W] is another duty to
        ask for than the nameplate (the stretch a reduced-duty step runs on
        the condensing limit).
        """
        request = self.hp_capacity if Q_request is None else float(Q_request)

        def at_duty(q: float) -> dict:
            return self._solve_cycle_at_duty(ctx, T_tank_w, q)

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
        cycle at the lowest duty that runs. It is returned with ``None`` when
        the condensing limit governs the stretch from the nameplate duty down
        to it (:func:`condensing_stretch`, three cycles at this step's
        source water). Otherwise reduced-duty charging is withheld: ``None``
        and what withholds it. Both depend on the source water only, and are
        kept for its temperature.
        """
        key = float(self._T_source_w_step_K)
        cached = self._charge_stretch_cache
        if cached is None or cached[0] != key:
            line = self._duty_line()
            assert line is not None
            T_zero, K = line
            cached = (
                key,
                *condensing_stretch(
                    lambda T_tank_w, q: self._solve_cycle_at(ctx, T_tank_w, q),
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

    def _solve_cycle_on_limit(self, ctx: StepContext, T_tank_w: float, Q_request: float) -> dict:
        """Cycle of the stretch a step runs on the condensing limit: ``Q_request`` [W] at ``T_tank_w`` [°C]."""
        return on_condensing_limit(self, self._solve_cycle_at(ctx, T_tank_w, Q_request), self.hp_capacity)

    def _solve_cycle_at_duty(self, ctx: StepContext, T_tank_w: float, Q_tank_load: float) -> dict:
        """:meth:`_solve_cycle_at` for a requested duty ``Q_tank_load`` [W]."""
        T0_C = cu.K2C(ctx.T0_K)
        flow_state = self._step_flow_state(ctx, T_tank_w)
        T_water_K = self._T_source_w_step_K

        def solve(T_source_K: float) -> tuple[CycleSolveOutcome, dict | None]:
            opt = self._optimize_operation(
                T_tank_w, Q_tank_load, T0_C, flow_state=flow_state, source_temperature_K=T_source_K
            )
            if not opt.success:
                return opt, None
            return opt, self._calc_state(
                opt.x, T_tank_w, Q_tank_load, T0_C, flow_state=flow_state, source_temperature_K=T_source_K
            )

        # The cycle is fed with the fluid the coil returns while it carries
        # this cycle's own extraction from this step's source water (#96 G1):
        # neither the previous step's fluid nor the constructor's ``Ts``.
        opt_res, solved = close_source_temperature(
            solve,
            lambda result: self._source_fluid_K(T_water_K, float(result["Q_bhe [W]"]))[2],
            # First guess: the extraction of a COP-4 cycle at this duty.
            self._source_fluid_K(T_water_K, max(0.0, rated_source_heat(Q_tank_load) - self.E_pmp))[2],
            T_water_K,
        )
        if solved is None and opt_res.success:
            # Every cycle solve succeeded but the loop did not close.
            opt_res = CycleSolveOutcome(False, float("nan"), "hx_not_converged")
        if solved is None:
            # Called but not solved: the compressor does not run this step.
            reason = opt_res.failure_reason if not opt_res.success else "cycle_invalid"
            return self._failed_cycle_result(T_tank_w, T0_C, flow_state, reason, opt_res.detail)
        solved.update({"converged": True, "failure_reason": "none"})
        return solved

    def _coil_effectiveness(self) -> float:
        """Effectiveness of the submerged coil as a single-stream heat exchanger [-]."""
        m_cp = self.source_fluid.cp * self.source_fluid.rho * self.dV_b_f_m3s
        return -math.expm1(-self.H_b / (self.R_b * m_cp))

    def _source_fluid_K(self, T_water_K: float, Q_load: float) -> tuple[float, float, float]:
        """Mean, coil-inlet and coil-outlet loop fluid temperature [K] for an extraction ``Q_load`` [W].

        A pipe of length ``H_b`` and per-length resistance ``R_b`` lying in
        source water of uniform temperature is a single-stream heat
        exchanger: ``Q = eps * m cp * (T_water - T_in)`` with
        ``eps = 1 - exp(-H_b / (R_b * m cp))``, and ``T_out = T_in + Q / (m cp)``.
        The fluid therefore never leaves the coil warmer than the water it
        takes heat from. (A mean-temperature form, ``T_mean = T_water - q R_b``
        with the loop difference split evenly around it, puts the outlet above
        the source water once ``NTU = H_b / (R_b m cp)`` exceeds 2 -- 2.2 for
        the default coil.)
        """
        m_cp = self.source_fluid.cp * self.source_fluid.rho * self.dV_b_f_m3s
        if m_cp <= 0.0 or Q_load == 0.0:
            return T_water_K, T_water_K, T_water_K
        T_in_K = T_water_K - Q_load / (self._coil_effectiveness() * m_cp)
        T_out_K = T_in_K + Q_load / m_cp
        return 0.5 * (T_in_K + T_out_K), T_in_K, T_out_K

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
        self, ctx: StepContext, ctrl: ControlState, T_solved_K: float, level_solved: float, perf: dict, flow_state: dict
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
        "source_hx_residual [W]": math.nan,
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
        on every row), the running-only keys of :attr:`_STEADY_ROW_DEFAULTS`, and the condenser dew point.
        """
        complete_capacity_keys(result, Q_ref_tank)
        fill_missing(result, self._STEADY_ROW_DEFAULTS)
        return report_condenser_dew_point(result, self.ref)

    # _compute_bhe_superposition removed: river water operates as infinite capacity boundary.

    # =============================================================
    # Orchestration
    # =============================================================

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
        T_source_w_schedule=None,
        tank_level_init: float = 1.0,
        result_save_csv_path=None,
        T_sur_schedule=None,
    ) -> pd.DataFrame:
        """Simulate a hot-water tank heated by a submerged source loop.

        Supply one value per step for each schedule. The water surrounding
        the source coil determines the temperature of the circulating
        fluid together with that step's heat extraction.

        Parameters
        ----------
        simulation_period_sec : float
            Total duration [s].
        dt_s : float
            Time step [s].
        T_tank_w_init_C : float
            Initial tank water temperature [°C].
        dhw_usage_schedule : array-like
            Requested mixed-water draw at the tap [m³/s].
        T0_schedule : array-like
            Outdoor temperature for the exergy reference [°C].
        I_DN_schedule : array-like | None
            Direct-normal irradiance [W/m²] for solar inputs. Defaults to zero.
        I_dH_schedule : array-like | None
            Diffuse-horizontal irradiance [W/m²] for solar inputs. Defaults to zero.
        T_sup_w_schedule : array-like | None
            Mains make-up water temperature [°C]. Defaults to the tank inlet setting.
        T_source_w_schedule : array-like | None
            Temperature of the water around the source coil [°C].
            Defaults to ``Ts`` at every step.
        tank_level_init : float
            Initial fill fraction. Defaults to 1 (full).
        result_save_csv_path : str | None
            Optional path for the result CSV.
        T_sur_schedule : array-like | None
            Temperature around the tank for heat losses [°C]. Defaults
            to the model's current ``T_sur``.

        Returns
        -------
        pd.DataFrame
            One row per interval. ``time [s]`` is the interval start,
            ``T_tank_w [°C]`` the final tank temperature and ``E_tot [W]``
            the mean electrical power over the interval.
        """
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

        if T_source_w_schedule is not None:
            T_source_w_arr = np.array(T_source_w_schedule, dtype=float)
        else:
            T_source_w_arr = np.full(tN, self.Ts)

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

        self.T_bhe = self.Ts
        self.T_bhe_f_in = self.Ts
        self.T_bhe_f_in_K = self.Ts_K
        self.T_bhe_f_out = self.Ts
        # The first step's evaporator reads the Kelvin value: reset it too, or a
        # second run starts from the first run's last source temperature (#96 T13).
        self.T_bhe_f_out_K = self.Ts_K
        self.Q_bhe = 0.0

        # DHW schedule handling: direct m³/s flow array
        dhw_flow_m3s = np.asarray(dhw_usage_schedule, dtype=float)
        if len(dhw_flow_m3s) != tN:
            raise ValueError(f"dhw_usage_schedule length ({len(dhw_flow_m3s)}) != tN ({tN})")

        _use_solar = self._needs_solar_input()
        # The in-step thermostat stops the compressor at the envelope stop
        # temperature (the tank is one mixed node: the water around the coil
        # is the tank).
        cutout = condensing_tank_cutout(self)
        T_limit_C = T_WATER_BOIL_C if cutout is None else min(T_WATER_BOIL_C, cutout)
        # Reduced-duty charging: past the cut-out the compressor runs on the
        # condensing limit, down to its smallest continuous duty -- where that
        # limit governs the stretch at the step's source water; where it does
        # not, the step is the one "stop" solves (T_limit_C).
        reducing = self.condensing_limit_control == CONTROL_REDUCE_DUTY
        duty_line = self._duty_line() if reducing else None
        self._charge_stretch_cache = None
        # Tank temperature the discharge or the pressure-ratio limit ends a run at, for the source water last asked about.
        self._operating_stop = OperatingStop().within(self.T_dis_max, self.PR_cycle_max)

        for n in tqdm(range(tN), desc="WSHPB Simulating"):
            t_s = time[n]
            hr = t_s * cu.s2h
            hour_of_day = (t_s % (24 * 3600)) * cu.s2h

            self.T_sur_K = cu.C2K(T_sur_arr[n])

            T0_K = cu.C2K(T0_schedule[n])
            T_sup_w_n = T_sup_w_arr[n]
            T_sup_w_K_n = cu.C2K(T_sup_w_n)

            # Set boundary condition for water source
            T_source_w_n = T_source_w_arr[n]
            if np.isnan(T_source_w_n):
                # Fallback to last known BHE wall temperature when source schedule has NaN.
                # WARNING: if all schedule values are NaN, this silently uses self.Ts (init value).
                if n == 0 or n % 43200 == 0:  # Log at start and every ~30 days
                    import warnings

                    warnings.warn(
                        f"[WSHPB] T_source_w_schedule[{n}] is NaN — falling back to "
                        f"T_bhe={self.T_bhe:.2f}°C. Check NIER data quality.",
                        RuntimeWarning,
                        stacklevel=2,
                    )
                T_source_w_n = self.T_bhe  # fallback to last known valid

            # Source water of this step, known before the cycle is solved: the
            # coil state every row reports (and the off-mode row reads) is this
            # step's, never the previous step's.
            self.T_bhe = T_source_w_n
            self._T_source_w_step_K = cu.C2K(T_source_w_n)
            self.T_bhe_f_in_K = self.T_bhe_f_out_K = self._T_source_w_step_K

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
            # (and heats the tank) only when the called cycle was solved.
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
                1.0, max(0.0, (self.T_mix_w_out_K - T_sup_w_K_n) / max(1e-6, ctx.T_tank_w_K - T_sup_w_K_n))
            )
            dV_tank_w_out_prev = alp_prev * ctx.dV_mix_w_out
            dV_tank_w_in_prev = dV_tank_w_out_prev if dV_tank_w_in_ctrl is None else dV_tank_w_in_ctrl
            tank_vol_change_prev = (dV_tank_w_in_prev - dV_tank_w_out_prev) * dt_s
            level_next_approx = min(1.0, max(0.0, ctx.tank_level + tank_vol_change_prev / self.V_tank_full))
            tank_level_solve = max(TANK_LEVEL_MIN, level_next_approx)

            res_fn_free = self._build_residual_fn(
                ctx=ctx,
                ctrl=ctrl_free,
                dt_s=dt_s,
                T_tank_w_in_K_n=T_sup_w_K_n,
                T_sup_w_K_n=T_sup_w_K_n,
                tank_level=tank_level_solve,
                sub_states=sub_states,
            )
            # Thermostat events inside the step (#96 T6): the compressor runs
            # until the tank reaches the upper bound and starts when it
            # reaches the lower bound, not for whole steps. It stops at the
            # envelope stop temperature whatever its minimum run time.
            on_limit: dict[str, Any] = {}
            if duty_line is not None:
                on_limit = dict(
                    duty_line=duty_line,
                    min_duty=lambda ctx=ctx: self._charge_stretch(ctx)[0],
                    solve_cycle_at_duty=lambda T_C, q, _fraction, ctx=ctx: self._solve_cycle_on_limit(ctx, T_C, q),
                    rate_keys=self._RUNTIME_SCALED_KEYS,
                )
            run, cycle_result = resolve_step_operation(
                T_start_K=ctx.T_tank_w_K,
                call_start=call_start,
                running_prev=running_prev,
                phase_age_s=phase_age_s,
                held_prev=held_prev,
                scheduled=check_hp_schedule_active(ctx.hour_of_day, self.hp_on_schedule),
                T_lower=self.T_tank_w_lower_bound,
                T_upper=self.T_tank_w_upper_bound,
                dt=dt_s,
                C_curr=self.C_tank * max(TANK_LEVEL_MIN, ctx.tank_level),
                C_next=self.C_tank * max(TANK_LEVEL_MIN, tank_level_solve),
                C_tank=self.C_tank,
                residual_free=res_fn_free,
                solve_cycle=lambda T_C, _fraction, ctx=ctx: self._solve_cycle_at(ctx, T_C),
                Q_request=self.hp_capacity,
                min_on_time_s=self.min_on_time_s,
                min_off_time_s=self.min_off_time_s,
                T_limit_C=T_limit_C,
                operating_stop=self._operating_stop.at_source(float(T_source_w_n)),
                refusal_at=lambda T_C, _fraction, ctx=ctx: self._refusal_at(ctx, T_C),  # type: ignore[misc]
                **on_limit,
            )
            hp_result = step_hp_result(
                run,
                cycle_result,
                lambda ctx=ctx, T_start_C=T_start_C: self._off_cycle_result(ctx, T_start_C),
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
            res_fn = self._build_residual_fn(
                ctx=ctx,
                ctrl=ctrl,
                dt_s=dt_s,
                T_tank_w_in_K_n=T_sup_w_K_n,
                T_sup_w_K_n=T_sup_w_K_n,
                tank_level=tank_level_solve,
                sub_states=sub_states,
            )

            # A solve that does not return a root is recovered with the same
            # residual (tmhp._tank_solve): heat pump, draw-off, loss and
            # subsystem heat stay in the balance, and a step that cannot be
            # solved is named in a warning.
            T_solved_K = solve_lumped_tank(
                res_fn,
                ctx.T_tank_w_K,
                T_start_K=ctx.T_tank_w_K,
                dt=dt_s,
                C_curr=self.C_tank * max(TANK_LEVEL_MIN, ctx.tank_level),
                C_next=self.C_tank * max(TANK_LEVEL_MIN, tank_level_solve),
                C_tank=self.C_tank,
                who=type(self).__name__,
                step=n,
            )
            warn_if_tank_boiling(T_solved_K)

            # Flows and end level the solved balance carried
            # (tmhp.dynamic_context.tank_step_flows, the function the residual
            # itself uses): a level-varying tank stops the draw at
            # TANK_LEVEL_MIN and the make-up at full, and what the draw could
            # not supply is unmet hot water. They used to be the unlimited
            # draw, so a tank drained below its make-up reported level 0 and
            # water it did not hold (#96 T1: +9.9 kWh, +32 %, in 1 h).
            flows = tank_step_flows(T_solved_K, ctx, ctrl, dt_s, T_sup_w_K_n, self.T_mix_w_out_K, self.V_tank_full)
            flow_state_final = flows.as_flow_state()
            level_next = flows.level_next

            # Source-water loop. The row's Q_bhe is the step average of an
            # extraction that flows only while the compressor runs. Reported
            # fluid temperatures are step-time averages (linear in the load,
            # so the average load's values; continuous in the run fraction);
            # T_bhe_f*_running are the fluid while the compressor runs (NaN when
            # it did not), for the evaporator's source-side exergy. The cycle
            # was solved against that running fluid (:meth:`_solve_cycle_at_duty`).
            Q_bhe_avg = hp_result.get("Q_bhe [W]", 0.0) if hp_is_on else 0.0
            self.Q_bhe = Q_bhe_avg

            # Infinite heat capacity boundary (River/Lake), no ground interference
            T_bhe_K = self._T_source_w_step_K

            T_bhe_f_K, self.T_bhe_f_in_K, T_bhe_f_out_K = self._source_fluid_K(T_bhe_K, Q_bhe_avg)
            self.T_bhe_f = cu.K2C(T_bhe_f_K)
            self.T_bhe_f_in = cu.K2C(self.T_bhe_f_in_K)
            self.T_bhe_f_out = cu.K2C(T_bhe_f_out_K)
            self.T_bhe_f_out_K = T_bhe_f_out_K
            fraction = float(hp_result.get("runtime_fraction [-]", 1.0)) if hp_is_on else 0.0
            if hp_is_on and fraction > 0.0:
                running = tuple(cu.K2C(x) for x in self._source_fluid_K(T_bhe_K, Q_bhe_avg / fraction))
            else:
                running = (np.nan, np.nan, np.nan)
            hp_result["T_bhe_f_running [°C]"] = running[0]
            hp_result["T_bhe_f_in_running [°C]"] = running[1]
            hp_result["T_bhe_f_out_running [°C]"] = running[2]

            # Apply BHE state to hp_result
            hp_result["Ts [°C]"] = (
                T_source_w_n  # Override: record timestep-specific river water temp (not the static init value self.Ts)
            )
            hp_result["T_bhe [°C]"] = self.T_bhe
            hp_result["T_bhe_f [°C]"] = self.T_bhe_f
            hp_result["T_bhe_f_in [°C]"] = self.T_bhe_f_in
            hp_result["T_bhe_f_out [°C]"] = self.T_bhe_f_out

            # Assemble step results
            step_record = self._assemble_core_results(ctx, ctrl, T_solved_K, level_next, hp_result, flow_state_final)
            self._augment_results(step_record, ctx, ctrl, sub_states, T_solved_K)
            results_data.append(step_record)

            # Step forward
            T_tank_w_K = T_solved_K
            tank_level = level_next

        # No forward fill: a NaN here is a quantity that does not exist on that
        # step (COP, compressor and refrigerant states while the compressor is
        # stopped). Tank, source and flow columns are written on every step.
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

        Returns
        -------
        dict | pd.DataFrame
            Cycle state plus diagnostic flags. Notable keys:

            - ``"converged"`` (bool) — True only when the evaporator approach
              closed the source-water heat exchanger and the cycle is an
              operating point.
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
              ``"hx_not_converged"`` (the source-water heat exchanger cannot
              carry the duty at any approach), ``"optimizer_failed"`` or
              ``"source_fluid_freezing"`` (the loop liquid would run below its
              operating limit, 3 °C for water, at every duty; a request that
              a smaller duty keeps on the limit returns that duty with
              ``capacity_clamped="max"`` and
              ``capacity_binding="source_fluid_freezing"``; see
              :mod:`tmhp.source_fluid`).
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
            ``Q_ref_tank [W] = E_cmp [W] = 0`` and NaN COP. No unsolved point
            is returned with cycle numbers.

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

        if Q_ref_tank <= 0:
            result = self._calc_off_state(
                T_tank_w=T_tank_w,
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
                        dT_ref_water=opt_result.x,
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
                result = self._failed_cycle_result(T_tank_w, T0, flow_state, failure_reason, detail)
            else:
                result["converged"] = True
                result["failure_reason"] = "none"

        if result is None:
            result = {}

        if result:
            # Steady state doesn't have tank loss because we don't solve tank mass/energy balance
            result["Q_tank_loss [W]"] = 0.0
            result.setdefault("failure_reason", "none")  # zero load: a valid off result, not a failure
            result["tank_level [-]"] = 1.0  # steady-state: always_full

        if return_dict:
            return result
        return pd.DataFrame([result])

    @serialized
    def postprocess_exergy(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add the WSHPB exergy columns to a copy of a result frame of ``analyze_dynamic`` and return it."""
        from .thermodynamics import (
            calc_energy_flow,
            calc_refrigerant_exergy,
            convert_electricity_to_exergy,
            source_loop_exergy_flows,
        )

        df = df.copy()
        T0_K = cu.C2K(df["T0 [°C]"])
        T_tank_K = cu.C2K(df["T_tank_w [°C]"])

        df["Q_tank_w_out [W]"] = calc_energy_flow(c_w * rho_w * df["dV_tank_w_out [m3/s]"].fillna(0), T_tank_K, T0_K)

        # 1. Refrigerant state points
        df = calc_refrigerant_exergy(df, self.ref, T0_K)
        df = convert_electricity_to_exergy(df)

        # 2. Exergy flows of the source loop: evaluated at the running state
        # and averaged over the step like the heat and power in the row.
        X_bhe_in, X_bhe_out, X_water_in, X_water_out = source_loop_exergy_flows(df, T0_K)
        # Loop boundary flows (step averages) so the source-side balance can be read from the frame.
        df["X_bhe_f_in [W]"] = X_bhe_in
        df["X_bhe_f_out [W]"] = X_bhe_out

        Q_ref_tank = df["Q_ref_tank [W]"].fillna(0)
        Q_ref_water = df["Q_ref_water [W]"].fillna(0)
        df["X_ref_tank [W]"] = np.where(
            Q_ref_tank > 0,
            # Condenser heat at the bubble-point condensing temperature: the value
            # T_ref_cond_sat_v repeated before it reported a zeotrope's dew point.
            Q_ref_tank * (1 - T0_K / cu.C2K(df["T_ref_cond_sat_l [°C]"])),
            0.0,
        )
        df["X_ref_water [W]"] = np.where(
            Q_ref_water > 0,
            Q_ref_water * (1 - T0_K / cu.C2K(df["T_ref_evap_sat [°C]"])),
            0.0,
        )

        df["X_tank_w_in [W]"] = calc_exergy_flow(
            c_w * rho_w * df["dV_tank_w_in [m3/s]"].fillna(0), cu.C2K(df["T_tank_w_in [°C]"]), T0_K
        )
        df["X_tank_w_out [W]"] = calc_exergy_flow(c_w * rho_w * df["dV_tank_w_out [m3/s]"].fillna(0), T_tank_K, T0_K)

        df["X_mix_w_out [W]"] = mixed_water_exergy(df, T0_K)
        df["X_mix_sup_w_in [W]"] = calc_exergy_flow(
            c_w * rho_w * df["dV_mix_sup_w_in [m3/s]"].fillna(0), cu.C2K(df["T_tank_w_in [°C]"]), T0_K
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
        df["Xc_water [W]"] = (X_water_in - X_water_out) - df["X_ref_water [W]"]
        df["Xc_pmp [W]"] = df["E_pmp [W]"] - (X_water_in - X_bhe_out)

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
            Conditions to solve; :data:`tmhp.standard_conditions.WATER_TO_WATER`
            (W10/W35, W10/W55 at the nameplate duty) when omitted.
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
        return _operating_range(self, "water_to_water", conditions, sink_offset_K=sink_offset_K)
