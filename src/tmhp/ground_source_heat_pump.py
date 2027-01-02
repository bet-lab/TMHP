"""Ground source heat pump — physics-based cycle model with indoor unit.

Resolves a vapour-compression refrigerant cycle coupled to a borehole
heat exchanger (BHE) on the source side and an indoor-air heat exchanger
on the load side.  Supports both **cooling** (``Q_r_iu > 0``) and
**heating** (``Q_r_iu < 0``) modes.

At each time step the model finds the operating point of least electrical
input per unit of delivered heat (compressor + BHE pump + indoor fan). The
indoor approach temperature is searched (coarse grid, then a bounded
refinement); the ground-side approach follows from the ground heat-exchanger
balance at the fixed loop flow.

Borehole thermal response is tracked with pygfunction-based multi-borehole
g-functions, enabling robust long-term ground temperature drift modelling.
The effective borehole thermal resistance ``R_b*`` linking the borehole wall to
the circulating fluid is derived from the U-tube cross-section geometry unless it
is supplied explicitly.

Architecture mirrors ``GroundSourceHeatPumpBoiler`` for the BHE side
and ``AirSourceHeatPump`` for the indoor-unit side.
"""

from __future__ import annotations

import contextlib
import math
import warnings
from collections.abc import Callable, Iterable, Mapping
from typing import Any, Literal

import numpy as np
import pandas as pd
from scipy.optimize import brentq, minimize_scalar
from tqdm import tqdm

from . import calc_util as cu
from ._boiler_results import fill_missing, report_condenser_dew_point
from ._deprecated_arguments import resolve_arguments_without_effect, warn_deprecated_arguments, with_stored_values
from ._exergy_accounting import net_source_exergy
from ._model_lock import serialized, state_between_solves
from ._opt_utils import (
    OBJ_CAPACITY_LIMITED,
    OBJ_INFEASIBLE,
    margin_feasible_interval,
    operating_point_objective,
)
from ._superheat import (
    EVAPORATOR_APPROACH_MAX_K,
    approach_samples,
    cycle_superheat,
    evaporator_approach_min,
    liquid_subcooling,
    spare_evaporator_area,
)
from ._validation import validate_ctor, validate_dynamic, validate_steady
from .air_properties import air_heat_capacity_rate
from .borehole_capacity import configure_borehole_dynamics
from .compressor_efficiency import (
    CompressorMapScale,
    compression_work,
    compressor_power,
    reject_invalid_efficiency,
)
from .compressor_envelope import (
    BINDING_DISCHARGE,
    CONTROL_KEY,
    DISCHARGE_TEMP_ABOVE_MAX,
    ENVELOPE_REJECTIONS,
    PR_CYCLE_MAX_SINGLE_STAGE,
    QUALITY_KEY,
    RATED_SPEED_SEARCH_MAX,
    SUPERHEAT_KEY,
    check_pr_envelope,
    envelope_checked,
    resolve_condensing_temp_max,
    resolve_discharge_temp_max,
    resolve_x_suction_min,
    steady_envelope,
    superheat_rule,
)
from .compressor_plots import CompressorMapPlotMixin
from .compressor_speed import CAPACITY_CLAMPED_MAX, solve_compressor_speed
from .default_inputs import (
    LIQUID_SOURCE_CONDENSING_STRATUM,
    LIQUID_SOURCE_EVAPORATING_STRATUM,
    WATER_TO_AIR_INDOOR_STRATUM,
)
from .enex_functions import (
    calc_energy_flow,
    calc_exergy_flow,
    calc_fan_power_from_dV_fan,
    calc_HX_perf_for_target_heat,
)
from .g_function import g_step_mean, precompute_gfunction
from .ground_defaults import (
    BOREHOLE_DEFAULT_DEPTH,
    calc_rated_linear_load,
    default_borefield_layout,
    default_ground_flow_lpm,
    warn_if_borefield_undersized,
    warn_if_laminar_ground_flow,
)
from .ground_flow_control import (
    close_ground_temperature,
    select_ground_flow,
    solve_ground_approach,
)
from .ground_loop import (
    calc_bhe_fluid_temperatures,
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
    AirCoilSide,
    calc_phase_change_hx_effectiveness,
    resolve_fan_flow_limits,
    resolve_fan_rated_power,
)
from .hx_fan import SINGLE_ZONE_VAV_COEFFICIENTS, is_generic_fan_curve
from .min_capacity import (
    BELOW_MIN_CAPACITY,
    MIN_CAPACITY_KEY,
    below_min_capacity,
    is_below_min_capacity,
    mark_below_min_capacity,
)
from .operating_limits import dynamic_notice, note_refusal, steady_notice
from .pump import default_ground_pump_power, resolve_aux_pressure_drop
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
    resolve_source_fluid,
    source_freeze_limited,
    warn_if_loop_modelled_as_water,
)
from .standard_conditions import StandardCondition
from .standard_conditions import operating_range as _operating_range


def _require_finite(**values: float | None) -> None:
    """Reject NaN/inf inputs with a named ValueError (``None`` means omitted)."""
    for name, value in values.items():
        if value is None:
            continue
        try:
            finite = bool(np.isfinite(float(value)))
        except (TypeError, ValueError):
            finite = False
        if not finite:
            raise ValueError(f"{name} must be a finite number, got {value!r}")


#: Borehole-wall temperature seen by a ground closure [K]: a fixed value, or a
#: function of the borefield load ``Q_bhe`` [W] of the point being evaluated
#: (a dynamic step, whose own load moves the wall within the step).
WallTemperature = float | Callable[[float], float]

#: Signed indoor-coil capacity margins at the fan flow limits (row keys).
_IU_MARGIN_AT_MAX_FLOW = "iu_hx_max_flow_margin [W]"
_IU_MARGIN_AT_MIN_FLOW = "iu_hx_min_flow_margin [W]"


class _StepWall:
    """Borehole wall of one dynamic step as a function of the step's own load.

    Calling it with a borefield load [W] returns the wall [K] of the step for
    that load held over the whole step: the response to the earlier pulses
    is fixed, and the candidate adds its own step-mean response. With a
    dynamic borehole it is the fluid-referenced wall. Nothing is recorded.

    """

    def __init__(
        self,
        model: GroundSourceHeatPump,
        n: int,
        time_arr: np.ndarray,
        history_rise: float,
        previous_q: float,
        own_step_response: float,
    ) -> None:
        self._model, self._n, self._time = model, n, time_arr
        self._history, self._previous_q, self._own = history_rise, previous_q, own_step_response

    def __call__(self, q_total: float) -> float:
        rise = self._history
        delta = q_total / self._model.total_borehole_length - self._previous_q
        if abs(delta) > 1e-6:
            rise += delta * self._own
        return self._model.Ts_K - rise


def _evaporator_point(model: Any, row: Mapping[str, Any]) -> tuple[Mapping[str, Any], float] | None:
    """Running row and its evaporator approach [K], for :func:`~tmhp.compressor_envelope.superheat_rule`.

    The evaporator is the ground heat exchanger in heating and the indoor coil in cooling.
    """
    if not row.get("hp_is_on") or row.get("failure_reason", "none") != "none":
        return None
    if row["mode"] == "heating":
        return row, float(row["ground_approach [K]"])
    return row, float(row["T_a_room [°C]"]) - float(row["T_ref_evap_sat [°C]"])


class _IndoorSearch:
    """Cached candidate operating points over the indoor approach for one request.

    Each candidate closes the ground side (:meth:`GroundSourceHeatPump.
    _close_ground_side`) and is ranked on the three-band objective. Calling the
    instance returns that objective, so it can be handed to a scalar minimiser.
    """

    def __init__(
        self,
        model: GroundSourceHeatPump,
        Q_r_iu: float,
        T0: float,
        T_a_room: float,
        wall_K: WallTemperature | None,
        warm: dict[str, float] | None = None,
        ground_flow_ratio: float = 1.0,
    ) -> None:
        self.model = model
        self.Q_r_iu, self.T0, self.T_a_room, self.wall_K = Q_r_iu, T0, T_a_room, wall_K
        #: Loop flow over the reference flow at which every candidate is closed.
        self.ground_flow_ratio = float(ground_flow_ratio)
        self.rows: dict[float, tuple[float, str, dict | None]] = {}
        self.warm: dict[str, float] = dict(warm or {})
        self.pr_ceiling_seen = False
        self.envelope_reason: str | None = None

    def entry(self, load_approach: float) -> tuple[float, str, dict | None]:
        load_approach = float(load_approach)
        if load_approach not in self.rows:
            model = self.model
            status, row, g, T_out = model._close_ground_side(
                load_approach,
                self.Q_r_iu,
                self.T0,
                self.T_a_room,
                self.wall_K,
                self.warm,
                ground_flow_ratio=self.ground_flow_ratio,
            )
            if status == "invalid" and model._last_pr_event is not None:
                self.pr_ceiling_seen = self.pr_ceiling_seen or model._last_pr_event[0] == "pr_above_max"
                if model._last_pr_event[0] in ENVELOPE_REJECTIONS:
                    self.envelope_reason = model._last_pr_event[0]
            value = OBJ_INFEASIBLE
            if row is not None and status in model._BALANCED:
                self.warm.update(g=g, T_out=T_out)
                row = {
                    **row,
                    "ground_approach [K]": g,
                    "indoor_approach [K]": load_approach,
                    "ground_balance": status,
                }
                if (
                    row.get("converged", False)
                    and row.get("converged_rps", True)
                    and row.get("indoor_heat_direction_valid", True)
                ):
                    value = operating_point_objective(
                        float(row["E_tot [W]"]),
                        float(row["Q_ref_iu [W]"]),
                        self.Q_r_iu,
                        row.get("capacity_clamped"),
                    )
            self.rows[load_approach] = (value, status, row)
        return self.rows[load_approach]

    def __call__(self, load_approach: float) -> float:
        return self.entry(load_approach)[0]

    def feasible(self, load_approach: float) -> bool:
        return self.entry(load_approach)[0] < OBJ_INFEASIBLE

    def balanced(self, load_approach: float) -> bool:
        _, status, row = self.entry(load_approach)
        return row is not None and status in self.model._BALANCED and _IU_MARGIN_AT_MAX_FLOW in row

    def margin(self, load_approach: float, key: str) -> float:
        if not self.balanced(load_approach):
            raise ValueError("No balanced cycle at this indoor approach")
        row = self.entry(load_approach)[2]
        assert row is not None
        return float(row[key])

    def best(self) -> tuple[float, str, dict | None]:
        return min(self.rows.values(), key=lambda item: item[0])


class GroundSourceHeatPump(ReferenceStateMixin, CompressorMapPlotMixin):
    """Ground source heat pump with BHE and indoor-unit air heat exchange.

    The refrigerant cycle is resolved via CoolProp. The operating point
    minimises total electrical input (``E_cmp + E_pmp + E_iu_fan``) per unit
    of delivered heat over the indoor approach temperature, with the
    ground-side approach closed by the ground heat-exchanger balance.

    When the requested duty exceeds what the unit can deliver, the result is
    the delivered ceiling with ``capacity_clamped == "max"`` and
    ``Q_ref_iu [W]`` below the request; the difference is unmet load, not a
    solver failure.

    **A request without an operating point.** There is no minimum output set
    beforehand: each request is searched for an operating point that
    delivers it exactly, as by :class:`~tmhp.AirSourceHeatPump`. Where the
    compressor at its minimum speed delivers more than the request at every
    point the search tries, the unit is off for it: the off row (no heat, no
    power -- the loop pump is off with the compressor --, NaN COP) with
    ``failure_reason == "compressor_min_speed"``, ``capacity_clamped ==
    "min"``, the whole request in ``Q_unmet [W]`` and the least of those
    deliveries in ``Q_min [W]``, a diagnostic (:mod:`tmhp.min_capacity`).
    The borefield carries no load in such a dynamic step. The coupled
    ground-flow solver (a prescribed ground flow, or ``ground_flow_control``
    other than plain constant flow) answers the same way: a request whose
    closure puts the compressor on its speed floor at every flow it tries is
    the same off row.

    **Defaults that follow the capacity.** With only ``hp_capacity`` (and
    ``ref``) given, the ground side and the indoor airflow are sized from it.
    The airflow grows more slowly than the capacity, so a larger machine has
    a lower COP at its rating point. The defaults:

    - loop flow ``ground_flow_ref_lpm``:
      ``0.75 * hp_capacity / (rho c * 3 K)``
      (:func:`~tmhp.ground_defaults.default_ground_flow_lpm`; 15.4 L/min of the default glycol for
      4 kW), shared equally by the parallel boreholes;
    - pump power ``E_pmp``: ASHRAE pumping grade B, 75 W per ton of capacity
      (:func:`~tmhp.pump.default_ground_pump_power`; 85 W for 4 kW);
    - borefield: when none of ``N_1``, ``N_2`` and ``H_b`` is given, the
      smallest near-square field of 100 m boreholes that keeps the rated
      source-side heat (``0.75 * hp_capacity``) within 50 W/m
      (:func:`~tmhp.ground_defaults.default_borefield_layout`; one borehole up to
      6.67 kW, 3 x 2 for 30 kW). Giving any of the three fixes the field as
      given (the others default to 1, 1 and 100 m);
    - rated indoor airflow ``dV_iu_fan_a_rated``: the largest blower airflow
      water-to-air units of this capacity publish
      (:func:`~tmhp.default_inputs.estimate_max_airflow`);
    - heat exchangers, each given by its rating-point LMTD [K] with the
      conductance ``UA = hp_capacity / LMTD`` (#311): the coaxial ground
      exchanger at the rated loop flow, one value as a condenser
      (``LMTD_ground_cond_rated``, cooling, 5.0 K) and one as an evaporator
      (``LMTD_ground_evap_rated``, heating, 6.5 K; a value given for only one
      role serves both), and the indoor coil at the rated airflow
      (``LMTD_iu_rated``, both modes, 7.5 K) -- the defaults of
      :func:`~tmhp.default_inputs.estimate_rated_LMTD`. The duty in the ratio
      is the nameplate for every exchanger, so an exchanger's LMTD at a rating
      point is its input times the duty it carries there per watt of
      nameplate. ``UA_ground_rated``, ``UA_ground_evap_rated`` and
      ``UA_iu_rated`` remain readable as the computed conductances; giving
      them, or ``ground_hx_ua_per_capacity`` (the proportional rule
      ``coefficient * hp_capacity``, an LMTD of ``1 / coefficient``), is
      deprecated.

    A supplied value always replaces its default. Two sizing slips are
    reported with a ``UserWarning`` instead of being solved silently: a
    U-tube that is laminar at the reference flow (``Re < 2300``; the model
    attribute ``Re_bhe_ref``) and a caller-sized borefield above 80 W/m at the
    rated source-side heat (``q_bhe_rated``).

    **Dynamic steps.** :meth:`analyze_dynamic` closes the ground-fluid
    temperature inside each step against the borehole wall, including the
    wall's response to that step's own load. The refrigerant cycle, the
    fluid temperatures and the wall temperature of one row therefore belong
    to the same step.

    **Ground-loop liquid.** ``source_fluid`` (:mod:`tmhp.source_fluid`) is
    25 % ethylene glycol by default (``"MEG-25%"``, freezing at -11.0 °C);
    ``"water"``, another mixture such as ``"MPG-30%"`` or a
    :class:`~tmhp.source_fluid.SourceFluid` replace it. The loop liquid is
    never colder than its operating limit, the freezing point plus 3 K
    (-8.0 °C for the default, 3 °C for water): a heating duty that would
    chill it further is reduced to a smaller one that does not, found by a
    search that need not reach the largest (``capacity_clamped == "max"``,
    ``capacity_binding == "source_fluid_freezing"``), and when the search
    finds none the unit is off with ``failure_reason ==
    "source_fluid_freezing"``. A compressor on its speed
    floor has no smaller running state: against a prescribed wall or fluid
    temperature a minimum-speed machine that leaves the liquid below the
    limit is off at every request. The liquid's density, heat
    capacity, viscosity and conductivity enter the loop balance, the default
    flow and the borehole resistance.

    **Borehole dynamics.** ``borehole_dynamics=None`` (default) adds the heat
    capacity of fluid, pipe and grout and the fluid transit through the
    U-tube to the ground response, from the geometry and properties already
    given (:mod:`tmhp.borehole_capacity`), wherever the model can use it;
    with ``variable_Rb``, a variable ground flow, a flow too low for the loop
    to be calibrated to ``R_b`` or a cross-section that cannot be mapped it
    keeps the steady borehole.
    ``model.borehole_dynamics`` (``"transit"`` or ``"off"``) and
    ``model.borehole_dynamics_note`` say which and why. ``True`` raises
    instead of falling back; ``False`` is the steady borehole (a resistance
    without heat capacity). ``T_bhe [°C]`` is the physical borehole wall in
    both.
    """

    _RATING_FAMILY = "GSHP"
    _RATING_DEFAULT_MODE = "cooling"

    #: A copy or a pickle waits for the end of a solve (tmhp._model_lock).
    __getstate__ = state_between_solves

    def __init__(
        self,
        # 1. Refrigerant / cycle / compressor -----------
        ref: str = "R32",
        V_cmp_ref: float | None = None,
        dT_superheat: float = 5.0,
        dT_subcool: float = 5.0,
        # 2. Heat exchanger UA ---------------------------
        UA_cond: float | None = None,
        UA_evap: float | None = None,
        # 3. Indoor unit fan -----------------------------
        dV_iu_fan_a_rated: float | None = None,
        dP_iu_fan_rated: float | None = None,
        A_cross_iu: float | None = None,
        eta_iu_fan_rated: float | None = None,
        vsd_coeffs_iu: dict | None = None,
        # 4. BHE (Borehole Heat Exchanger) ---------------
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
        boundary_condition: str = "uniform_temperature",
        dV_b_f_lpm: float | None = None,
        k_s: float = 2.0,
        c_s: float = 800,
        rho_s: float = 2000,
        Ts: float = 16.0,
        E_pmp: float | None = None,
        # 5. System capacity / room ----------------------
        hp_capacity: float = 4000.0,
        T_a_room: float = 27.0,
        # 6. Cycle guard ---------------------------------
        dT_hx_min: float = 0.5,
        # Compressor pressure-ratio envelope (PR = P_cond / P_evap); the
        # ceiling is the single-stage scroll limit, as for ASHP (see compressor_envelope).
        PR_cycle_min: float = 1.5,
        PR_cycle_max: float = PR_CYCLE_MAX_SINGLE_STAGE,
        # 7. Simulation scope ----------------------------
        t_max_s: float = 8760 * 3600,
        dt_s: float | None = None,
        # Deprecated:
        V_disp_cmp: float | None = None,
        UA_cond_design: float | None = None,
        UA_evap_design: float | None = None,
        dV_iu_fan_a_design: float | None = None,
        dP_iu_fan_design: float | None = None,
        eta_iu_fan_design: float | None = None,
        *,
        compressor_scale: CompressorMapScale | None = None,
        # Rating-point LMTD of each heat exchanger [K]; its conductance is
        # UA = hp_capacity / LMTD (#311). The ground exchanger has one value as
        # a condenser (cooling) and one as an evaporator (heating); a value
        # given for only one role serves both. None: the default of
        # tmhp.default_inputs.estimate_rated_LMTD.
        LMTD_ground_cond_rated: float | None = None,
        LMTD_ground_evap_rated: float | None = None,
        LMTD_iu_rated: float | None = None,
        # Deprecated: the ground exchanger's conductance as a condenser and as
        # an evaporator [W/K], the proportional rule (conductance per watt of
        # capacity [1/K], both roles: an LMTD of 1 / coefficient) and the
        # indoor coil's conductance [W/K]. Give the LMTD inputs above.
        UA_ground_rated: float | None = None,
        UA_ground_evap_rated: float | None = None,
        ground_hx_ua_per_capacity: float | None = None,
        UA_iu_rated: float | None = None,
        indoor_approach_min_K: float = 1.0,
        indoor_approach_max_K: float = 25.0,
        rps_rated: float | None = None,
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
        dp_common: float | None = None,
        dp_aux_ref: float = 0.0,
        dp_aux_exponent: float = 2.0,
        ground_flow_min_ratio: float | None = None,
        ground_flow_max_ratio: float | None = None,
        m_dot_ref_rated: float | None = None,
        rated_condition: Mapping[str, Any] | RatingCondition | None = None,
        ground_hx_fluid_fraction: float = 0.5,
        ground_hx_refrigerant_fraction: float = 0.3,
        ground_hx_constant_fraction: float = 0.2,
        ground_hx_fluid_exponent: float = 0.8,
        ground_hx_refrigerant_exponent: float = 0.8,
        rps_min: float = 15.0,
        rps_max: float | None = None,
        dV_iu_fan_a_ref: float | None = None,  # deprecated alias for dV_iu_fan_a_rated
        dV_iu_fan_a_min: float | None = None,
        dV_iu_fan_a_max: float | None = None,
        T_dis_max: float | Literal["auto"] | None = "auto",
        x_suction_min: float | Literal["auto"] | None = 1.0,
        borehole_dynamics: bool | None = None,
        # Maximum condensing temperature of the compressor envelope [degC]
        # ("auto": by refrigerant; None: off). Keyword-only, after the
        # arguments above, whose positional order is unchanged.
        T_cond_max: float | Literal["auto"] | None = "auto",
        # Ground-loop liquid (None: 25 % ethylene glycol). Keyword-only.
        source_fluid: str | SourceFluid | None = None,
        # Electric power of the indoor fan at its rated (largest) air flow [W],
        # e.g. a catalogue fan power; None: dV_iu_fan_a_rated x dP_iu_fan_rated / eta_iu_fan_rated.
        E_iu_fan_rated: float | None = None,
    ):
        """Set up the refrigerant cycle, the indoor unit, the ground loop and the borefield of the heat pump.

        An argument whose entry gives a capacity-based default is sized from ``hp_capacity`` when left at None, so a
        model can be built from ``hp_capacity`` and ``ref`` alone. A value given always replaces its default. A request
        that an operating limit refuses is delivered short at a smaller duty that runs (``capacity_clamped == "max"``),
        or leaves the unit off when the model finds none (``failure_reason`` names why); a request below what the
        compressor delivers at ``rps_min`` is off, as that entry says. The smaller duty is found by a search, which need
        not reach the largest duty that runs, so a smaller request can run where a larger one is delivered short or off;
        ``capacity_binding`` names what the model found to bind it. A request is compared with what the unit delivers
        within the tolerance of the solve, so one within that tolerance of a limit can be met in full, even on a row
        marked ``capacity_clamped == "max"``.

        Compressor
        ----------
        ref
            Refrigerant, as a CoolProp fluid name. Through ``"auto"`` it also selects the values of ``T_cond_max``
            and ``T_dis_max``.
        V_cmp_ref [m³/rev]
            Compressor displacement per revolution. None: the displacement compressor catalogues give for
            ``hp_capacity`` and ``ref``, ``hp_capacity / (rho_1 * dh * eta_v * N)`` at the catalogue rating point of
            inverter twin-rotary compressors, recorded in ``default_input_estimates["V_cmp_ref"]``.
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
            20 K in heating and below ``indoor_approach_max_K`` in cooling (ValueError otherwise). In the
            condenser it caps the subcooling.
        hp_capacity [W]
            Rated capacity: the indoor-coil duty the unit delivers at the rating condition (``rated_condition``)
            at the rated speed. It fixes ``rps_rated`` when that is None and sizes every capacity-based default
            (displacement, ground-loop flow, pump power, borefield, indoor airflow, conductances). It is not a
            ceiling on the delivered duty, which ``rps_max`` and the operating limits set.
        compressor_scale
            Scale factors on the default compressor maps of ``eta_v``, ``eta_ov`` and ``f_loss``, a
            :class:`~tmhp.CompressorMapScale`, the only way to change the model's compressor maps. None: the maps as
            they are. Anything else, a subclass included, raises TypeError. The rated speed and ``m_dot_ref_rated`` are
            solved with the scaled maps.
        rps_min [rev/s]
            Lowest compressor speed. A request that the compressor at this speed exceeds at every point the search
            tries leaves the unit off (``failure_reason == "compressor_min_speed"``). Require finite
            ``0 < rps_min < rps_max``.
        rps_max [rev/s]
            Highest compressor speed. None: the rated speed is searched up to 150, after which ``rps_max`` becomes
            ``max(120, 1.5 * rps_rated)``. A request above the most heat the compressor gives up to this speed is
            delivered short or leaves the unit off, as the introduction says. With the coupled ground-flow solver
            (see ``ground_flow_control``), or a ``ground_flow_lpm`` given to ``analyze_steady``, it leaves the unit off
            instead; ``failure_reason`` names what refused it, for example ``"compressor_max_speed"``,
            ``"discharge_temp_above_max"``, ``"ground_hx_capacity_insufficient"`` or ``"cycle_invalid"``.
        rps_rated [rev/s]
            Compressor speed at the rating condition. None: the speed at which the cycle delivers ``hp_capacity``
            at ``rated_condition``, searched within ``[rps_min, rps_max]`` (``[rps_min, 150]`` when ``rps_max`` is
            None); no such speed, or a rating point above ``T_cond_max``, raises ``ReferenceStateError`` (a
            ValueError). A value given is used as given and only ``m_dot_ref_rated`` is derived; when that rating
            point cannot be solved a RuntimeWarning is issued and ``m_dot_ref_rated`` stays None. It normalises the
            reported speed ratio ``n_star [-]`` and sets the derived ``rps_max``.
        m_dot_ref_rated [kg/s]
            Refrigerant mass flow at the rating condition, the refrigerant flow at which ``variable_ground_hx_UA``
            states the ground heat-exchanger conductance. None: the mass flow of the solved compressor reference
            state. When ``rps_rated`` and ``m_dot_ref_rated`` are both given nothing is solved and
            ``reference_state`` is None.
        rated_condition
            Rating condition at which ``hp_capacity`` is stated. None: the ISO 13256-1 ground-loop cooling point
            (liquid entering at 25 °C, indoor air at 27 °C dry bulb). A mapping may give ``mode`` (``"cooling"`` or
            ``"heating"``, whose point is liquid entering at 0 °C and indoor air at 20 °C), ``source_T_C``,
            ``load_T_C`` and ``standard``; a changed mode switches to that mode's standard point, and any other key
            raises ValueError. A ``RatingCondition`` is used as given. Its mode also selects the duty behind the
            defaults of ``dV_iu_fan_a_rated``, ``UA_ground_rated`` and ``UA_ground_evap_rated``.

        Operating limits
        ----------------
        PR_cycle_min
            Lowest compressor pressure ratio ``P_cond / P_evap``. A cycle below it is clamped: the evaporating
            pressure is kept, the condensing pressure becomes ``PR_cycle_min * P_evap`` and the subcooling is limited
            again. Require ``1 <= PR_cycle_min < PR_cycle_max``.
        PR_cycle_max
            Highest compressor pressure ratio, the single-stage scroll limit unless given. A candidate operating
            point above it is rejected.
        T_cond_max [°C]
            Highest condensing temperature (saturation temperature, dew point for a blend), compared as a pressure.
            ``"auto"``: by refrigerant, 65 for R410A, R32 and R407C, 70 for R717, 75 for R290 and R1234yf, 80 for R134a,
            90 for R1234ze(E) and 100 for R600a, never above the dew point at 0.9 times the critical pressure, which
            alone is the value for any other refrigerant. None switches the check off. A number must lie below the
            critical temperature of ``ref``. A candidate operating point above it is rejected; a request that needs one
            is delivered short or leaves the unit off, as the introduction says (``failure_reason ==
            "condensing_temp_above_max"`` when this limit leaves it off); with the coupled ground-flow solver such a
            request leaves the unit off.
        T_dis_max [°C]
            Highest compressor discharge temperature. ``"auto"``: 150 for R32 and 135 for every other refrigerant.
            None switches the limit off. A number must lie within [0, 300]. A candidate above it is rejected.
            ``x_suction_min`` lets the model cool the suction first.
        x_suction_min
            Lowest suction vapour quality, in (0, 1]. 1, the default for every refrigerant (``"auto"`` and None mean it
            too): the suction stays dry at ``dT_superheat``, and a discharge above ``T_dis_max`` is answered by the duty
            alone. Below 1 the discharge-temperature control is on: a cycle that discharges above ``T_dis_max`` is
            solved again with the superheat lowered towards 0 K and then with a wet suction down to this quality, as in
            a machine that cools its suction (some R32 rotary units do). The compressor maps extrapolate to a wet
            suction, and the reliability of the compressor (liquid slugging, oil dilution) is not evaluated. A row the
            control acted on has ``discharge_control`` True and its quality in ``quality_ref_cmp_in [-]``.

        Heat exchangers
        ---------------
        LMTD_ground_cond_rated [K]
            Rating-point LMTD of the ground heat exchanger (coaxial, loop liquid to refrigerant) as a condenser, in
            cooling, at ``ground_flow_ref_lpm``. Its conductance is ``UA_ground_rated = hp_capacity /
            LMTD_ground_cond_rated`` [W/K]. The LMTD is the nameplate divided by the conductance, so it is the
            exchanger's log-mean temperature difference at the rating point only where the exchanger carries the
            nameplate there. None: 5.0 K (:func:`tmhp.default_inputs.estimate_rated_LMTD`), recorded in
            ``default_input_estimates``. A value given alone serves both roles: the evaporator's too when
            ``LMTD_ground_evap_rated`` is None. Must be positive and finite. No LMTD input is taken together with
            the deprecated ``UA_cond``, ``UA_evap``, ``UA_cond_design`` or ``UA_evap_design``, and this one not
            together with ``ground_hx_ua_per_capacity`` either (ValueError).
        LMTD_ground_evap_rated [K]
            Rating-point LMTD of the ground heat exchanger as an evaporator, in heating, at ``ground_flow_ref_lpm``. Its
            conductance is ``UA_ground_evap_rated = hp_capacity / LMTD_ground_evap_rated`` [W/K]. None:
            ``LMTD_ground_cond_rated`` when that is given, otherwise 6.5 K
            (:func:`tmhp.default_inputs.estimate_rated_LMTD`), recorded in ``default_input_estimates``. A value given
            also serves as the condenser's when ``LMTD_ground_cond_rated`` is None. Must be positive and finite.
        LMTD_iu_rated [K]
            Rating-point LMTD of the indoor coil at ``dV_iu_fan_a_rated``, one value in both modes. Its conductance is
            ``UA_iu_rated = hp_capacity / LMTD_iu_rated`` [W/K]; in operation it scales with the fan airflow as
            ``UA_iu_rated * (dV / dV_iu_fan_a_rated)**0.71``. The LMTD is the nameplate divided by the conductance, so
            it is the exchanger's log-mean temperature difference at the rating point only where the exchanger carries
            the nameplate there. None: 7.5 K, the value of the indoor coil of a water-to-air unit
            (:func:`tmhp.default_inputs.estimate_rated_LMTD`), recorded in ``default_input_estimates``. Must be positive
            and finite.
        indoor_approach_min_K [K]
            Smallest indoor-coil approach the operating-point search tries: the condensing temperature above the
            room air in heating, the room air above the evaporating temperature in cooling, where the search starts at
            ``dT_superheat + dT_hx_min`` if that is larger. Require finite
            ``0 < indoor_approach_min_K < indoor_approach_max_K`` (ValueError otherwise).
        indoor_approach_max_K [K]
            Largest indoor-coil approach the operating-point search tries.
        variable_ground_hx_UA
            True scales the ground heat-exchanger conductance with both flows through it,
            ``UA = UA_rated / (f_fluid * (V / V_rated)**-n_fluid + f_ref * (m_ref / m_ref_rated)**-n_ref + f_const)``,
            with ``V`` the ground-loop flow, ``V_rated`` the flow ``ground_flow_ref_lpm``, ``m_ref`` the refrigerant
            mass flow, ``m_ref_rated`` the flow ``m_dot_ref_rated`` and the fractions and exponents the
            ``ground_hx_*`` arguments. It needs
            ``m_dot_ref_rated``, given or derived (ValueError otherwise), and makes the model use the coupled
            ground-flow solver (``ground_flow_control``). False keeps the rated conductance at every flow.
            ``UA_rated`` is ``UA_ground_rated`` in cooling and ``UA_ground_evap_rated`` in heating.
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

        Indoor-unit fan
        ---------------
        dV_iu_fan_a_rated [m³/s]
            Rated indoor airflow: the airflow at which ``UA_iu_rated`` and ``E_iu_fan_rated`` are stated and to
            which the fan-power curve is normalised, and the default of ``dV_iu_fan_a_max``.
            None is the largest blower airflow water-to-air catalogues publish for ``hp_capacity`` (a fit
            against the cooling or the heating capacity, by the mode of ``rated_condition``), recorded in
            ``default_input_estimates["dV_iu_fan_a_rated"]``.
        dV_iu_fan_a_min [m³/s]
            Lowest airflow the indoor fan runs at. None: ``0.15 * dV_iu_fan_a_rated``. Require
            ``0 <= dV_iu_fan_a_min <= dV_iu_fan_a_max``; equal limits describe a constant-speed fan, whose coil duty
            then changes only through the approach. With the generic ASHRAE curve (``vsd_coeffs_iu``) both limits
            are clipped to ``[0.15, 1] * dV_iu_fan_a_rated``, and limits that do not overlap that band raise
            ValueError; with any custom curve, the default included, they are used as given.
        dV_iu_fan_a_max [m³/s]
            Highest airflow the indoor fan runs at. None: ``dV_iu_fan_a_rated``. Must be positive; the rules of
            ``dV_iu_fan_a_min`` apply.
        dP_iu_fan_rated [Pa]
            Fan pressure rise at the rated airflow, used only to compute
            ``E_iu_fan_rated = dV_iu_fan_a_rated * dP_iu_fan_rated / eta_iu_fan_rated`` when ``E_iu_fan_rated`` is
            None; None then takes 60 Pa. Do not give it together with ``E_iu_fan_rated`` (ValueError).
        eta_iu_fan_rated
            Fan and motor efficiency at the rated airflow, in (0, 1], used only to compute ``E_iu_fan_rated`` as
            above; None then takes 0.6. Do not give it together with ``E_iu_fan_rated`` (ValueError).
        E_iu_fan_rated [W]
            Electric power of the indoor fan at the rated airflow, for example a catalogue fan power. None:
            ``dV_iu_fan_a_rated * dP_iu_fan_rated / eta_iu_fan_rated``. The power at other airflows follows
            ``vsd_coeffs_iu``; the default curve gives 0.998 of ``E_iu_fan_rated`` at the rated airflow.
        A_cross_iu [m²]
            Face area of the indoor coil, used only to report the face velocity ``v_iu_a [m/s]`` (airflow over
            area). None: ``dV_iu_fan_a_rated / 2``.
        vsd_coeffs_iu
            Fan-power curve of the indoor fan: a dict of ``c1`` to ``c5``, optionally ``curve_type`` and
            ``power_min_ratio``. The fan draws
            ``E_iu_fan_rated * max(0, c1 + c2 x + c3 x**2 + c4 x**3 + c5 x**4, power_min_ratio)`` at
            ``x = dV / dV_iu_fan_a_rated``; a missing coefficient takes its ASHRAE 90.1 Appendix G value, a missing
            ``power_min_ratio`` 0 (it must lie in [0, 1]). None or an empty dict: the single-zone VAV curve of
            PNNL-26917 (``c1 = 0.027828``, ``c2 = 0.026583``, ``c3 = -0.087069``, ``c4 = 1.030920``, ``c5 = 0``,
            ``power_min_ratio = 0.10``, ``curve_type = "custom"``). A dict whose coefficients are the ASHRAE values
            and whose ``curve_type`` is not ``"custom"`` is the generic ASHRAE curve, which confines the airflow
            limits (``dV_iu_fan_a_min``).

        Room air
        --------
        T_a_room [°C]
            Room air temperature at the indoor-coil inlet, used when a call gives none: by ``analyze_steady`` when
            its ``T_a_room`` is None and by ``analyze_dynamic`` when ``T_a_room_schedule`` is None.
            It does not enter the rating condition, which has its own indoor temperature.

        Ground loop
        -----------
        source_fluid
            Liquid of the ground loop: ``"water"``; an antifreeze mixture by mass ``"<base>-<percent>%"`` with base
            ``MEG`` (ethylene glycol), ``MPG`` (propylene glycol) or ``ethanol`` and 5 to 60 %, whose freezing point
            and properties CoolProp gives at 0 °C; or a :class:`~tmhp.source_fluid.SourceFluid`. None:
            ``"MEG-25%"``, which freezes at -11.0 °C. Anything else raises ValueError. Its density, heat capacity,
            viscosity and conductivity enter the source-side heat balance, the default ground-loop flow and the
            computed ``R_b``. The loop liquid is kept at or above its operating limit (the freezing point plus 3 K
            unless a ``SourceFluid`` sets its own): a heating duty that would cool it further is reduced
            (``capacity_binding == "source_fluid_freezing"``), and with no such duty the unit is off
            (``failure_reason == "source_fluid_freezing"``). The pump pressure loss, ``variable_Rb``, the
            loop-temperature closure of the coupled ground-flow solver and the dynamic borehole use the properties
            of water; a fluid other than water chosen explicitly with one of the first three issues a UserWarning.
        ground_flow_ref_lpm [L/min]
            Ground-loop flow of the whole field at the rated point, shared equally by the parallel boreholes. The
            ground heat-exchanger conductance, the computed ``R_b`` and ``dp_aux_ref`` are stated at this flow, the
            variable conductance and the auxiliary pressure loss scale with the flow divided by it, and the other
            ``ground_flow_*_lpm`` default from it.
            None is ``0.75 * hp_capacity / (rho * c_p * 3 K)`` with the density and heat capacity of
            ``source_fluid``, the flow at which the rated source-side heat changes the loop temperature by 3 K. A
            U-tube flow that is laminar at it (Reynolds number below 2300, with the viscosity of ``source_fluid``
            at 0 °C) issues a UserWarning, as does a laminar ``ground_flow_constant_lpm``.
        ground_flow_constant_lpm [L/min]
            Ground-loop flow of the whole field under ``ground_flow_control="constant"``. None:
            ``ground_flow_ref_lpm``. It must lie within ``[ground_flow_min_lpm, ground_flow_max_lpm]`` (ValueError
            otherwise). A value other than ``ground_flow_ref_lpm`` makes the model use the coupled ground-flow
            solver.
        ground_flow_min_lpm [L/min]
            Lowest ground-loop flow of the whole field the flow control may choose, and the lowest flow
            ``analyze_steady(ground_flow_lpm=...)`` accepts. None: ``0.2 * ground_flow_ref_lpm``. Require it
            positive and below ``ground_flow_max_lpm``.
        ground_flow_max_lpm [L/min]
            Highest ground-loop flow of the whole field the flow control may choose, and the highest flow
            ``analyze_steady(ground_flow_lpm=...)`` accepts. None: ``1.2 * ground_flow_ref_lpm``.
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
            ``operating_range`` raises ValueError for a model that uses the coupled ground-flow solver.
        variable_ground_flow
            True selects ``ground_flow_control="optimal_power"`` whatever valid value ``ground_flow_control`` has;
            an invalid one still raises ValueError. False leaves the choice to ``ground_flow_control``.
        E_pmp [W]
            Electric power of the ground-loop pump while the compressor runs; the pump is off with the unit. It is
            counted in ``E_tot``, and its heat warms the loop liquid by ``E_pmp / (m_dot * c_p)`` before it reaches
            the heat pump. With the hydraulic pump model on (``hydraulic_pump``) the power comes from the pressure
            loss instead and this value is not used. Must not be negative.
            None is 75 W per ton of ``hp_capacity`` (21.3 W per kW, ASHRAE pumping grade B).
        hydraulic_pump
            True computes the pump power from the loop pressure loss, ``E_pmp = dp * V / pump_efficiency`` (or from
            ``pump_map``), instead of using the fixed ``E_pmp``. ``dp`` is the Darcy-Weisbach loss of one U-tube
            branch of length ``2 * H_b`` (water properties, ``pipe_inner_diameter``, ``pipe_roughness``) plus
            ``dp_aux_ref * (V / V_rated)**dp_aux_exponent``, with ``V_rated`` the flow ``ground_flow_ref_lpm``.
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
            Inner diameter of the U-tube pipe in the pump pressure loss. None: ``2 * r_in``; a value given must
            equal ``2 * r_in`` (ValueError otherwise).
            It is also the diameter of the laminar-flow check (``ground_flow_ref_lpm``).
        pipe_roughness [m]
            Absolute roughness of the U-tube pipe wall in the friction factor of the pump pressure loss. It does not
            enter ``R_b``. Must not be negative.
        dp_aux_ref [Pa]
            Pressure loss of the loop outside the boreholes (header, heat exchanger, valves, piping) at
            ``ground_flow_ref_lpm``, added to the U-tube loss as ``dp_aux_ref * (V / V_rated)**dp_aux_exponent``. A
            positive value switches the hydraulic pump model on. Must not be negative.
        dp_aux_exponent
            Exponent of the flow ratio in the auxiliary pressure loss; 2 describes a turbulent system resistance.
            Must be positive.

        Boreholes
        ---------
        N_1
            Number of boreholes along the first side of the rectangular field. None: 1 when ``N_2`` or ``H_b`` is
            given.
            When ``N_1``, ``N_2`` and ``H_b`` are all None the field is the smallest near-square one of
            100 m boreholes that keeps the rated source-side heat ``0.75 * hp_capacity`` within 50 W/m; a field
            sized by the caller above 80 W/m at that heat issues a UserWarning (``q_bhe_rated``).
        N_2
            Number of boreholes along the second side of the rectangular field. None: 1 when ``N_1`` or ``H_b`` is
            given.
            The field default of ``N_1`` applies.
        B [m]
            Distance between neighbouring boreholes, the same along both sides.
        D_b [m]
            Buried depth: the distance from the ground surface to the top of each borehole, for the g-function.
        H_b [m]
            Length of each borehole below ``D_b``. It sets the total borehole length, the g-function, the axial
            correction of ``R_b`` and the U-tube length of the pump pressure loss.
            None is 100 m.
        r_b [m]
            Borehole radius, for the g-function and the computed ``R_b``. Require ``r_out < r_b``.
        r_out [m]
            Outer radius of each U-tube pipe. Require ``r_in < r_out < r_b``.
        r_in [m]
            Inner radius of each U-tube pipe; ``2 * r_in`` is the pipe diameter of the convection inside it and of
            the pump pressure loss.
        D_s [m]
            Shank spacing: half the distance between the centres of the two U-tube legs, which sit at ``+D_s`` and
            ``-D_s`` from the borehole axis.
        k_p [W/(m·K)]
            Thermal conductivity of the pipe wall, for the computed ``R_b``.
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
            ``R_b`` is computed: ``"uniform_temperature"`` gives ``R_b * eta * coth(eta)`` and
            ``"uniform_heat_flux"`` gives ``R_b * (1 + eta**2 / 3)``, with ``eta = H_b / (m_dot c_p sqrt(R_b R_a))``
            per borehole. Any other string raises ValueError. It does not change the g-function, which is always
            computed for a uniform borehole-wall temperature, and has no effect when ``R_b`` is given.
        variable_Rb
            True evaluates ``R_b*`` at each ground-loop flow from the borehole cross-section, interpolated over the
            configured flow range and computed with the heat capacity of water. It needs ``R_b`` left
            None (ValueError otherwise), makes the model use the coupled ground-flow solver and keeps the borehole
            steady (``borehole_dynamics``). False uses one ``R_b*`` at every flow.
        borehole_dynamics
            Whether the ground response includes the heat capacity of fluid, pipe and grout and the fluid transit
            through the U-tube (:mod:`tmhp.borehole_capacity`). None: included wherever the model can use it, the
            steady borehole otherwise, as with ``variable_Rb``, a ``ground_flow_control`` other than ``"constant"``,
            a loop flow too low to calibrate against ``R_b`` or a cross-section that cannot be mapped onto the
            equivalent cylinder. The outcome is ``model.borehole_dynamics`` (``"transit"`` or ``"off"``) and the
            reason ``model.borehole_dynamics_note``. True raises ValueError with that reason instead of falling
            back. False is the steady borehole (a resistance without heat capacity).

        Ground
        ------
        k_s [W/(m·K)]
            Thermal conductivity of the ground. With ``c_s`` and ``rho_s`` it sets the diffusivity
            ``k_s / (c_s * rho_s)`` of the g-function; it also enters the computed ``R_b`` and the dynamic borehole.
        c_s [J/(kg·K)]
            Specific heat capacity of the ground.
        rho_s [kg/m³]
            Density of the ground.
        Ts [°C]
            Undisturbed ground temperature. The borehole wall and the loop liquid start at it, and the wall
            temperature is ``Ts`` less the g-function response to the borehole load history.
        t_max_s [s]
            Run length the g-function grid is prepared for at construction; the grid extends to
            ``max(1.5 * t_max_s, 3636)`` s. A run that goes past the grid's end recomputes it instead of
            extrapolating. Above 2424 s the grid's nodes depend on it, so the borehole wall temperature of a run
            changes slightly with it through the interpolation between them.

        Arguments without effect
        ------------------------
        dt_s [s]
            Time step kept with the g-function at construction, stored as ``dt_s``. No result depends on it:
            ``analyze_dynamic`` steps with the ``dt_s`` passed to it. None: the model stores 3600 s. Giving it raises DeprecationWarning. Must
            be positive and finite.
        """
        validate_ctor("GSHP", with_stored_values("GSHP", locals()))
        warn_deprecated_arguments("GSHP", locals())
        # A rating-point LMTD is refused, not dropped, beside an older input that would
        # be used in its place (#311). Checked before those inputs are resolved below, so
        # that the message names what the caller gave.
        lmtds = {
            "LMTD_ground_cond_rated": LMTD_ground_cond_rated,
            "LMTD_ground_evap_rated": LMTD_ground_evap_rated,
            "LMTD_iu_rated": LMTD_iu_rated,
        }
        roles = {
            "UA_cond": UA_cond,
            "UA_evap": UA_evap,
            "UA_cond_design": UA_cond_design,
            "UA_evap_design": UA_evap_design,
        }
        lmtds_given = ", ".join(name for name, value in lmtds.items() if value is not None)
        roles_given = ", ".join(name for name, value in roles.items() if value is not None)
        if lmtds_given and roles_given:
            raise ValueError(f"Give {lmtds_given} [K] or the deprecated {roles_given} [W/K], not both")
        if LMTD_ground_cond_rated is not None and ground_hx_ua_per_capacity is not None:
            raise ValueError(
                "Give LMTD_ground_cond_rated [K] or the deprecated ground_hx_ua_per_capacity [W/K per W], not both "
                "(LMTD = 1 / ground_hx_ua_per_capacity)"
            )
        dt_s = resolve_arguments_without_effect("GSHP", locals())["dt_s"]
        # Liquid of the ground loop: its properties enter the source-side
        # balances, its freezing point the operating limit (tmhp.source_fluid).
        fluid = resolve_source_fluid(source_fluid, GROUND_LOOP_FLUID_DEFAULT)
        self.source_fluid: SourceFluid = fluid
        # Ground side sized from the capacity when the caller gives none of it
        # (see tmhp.ground_defaults): flow, pump power and the borefield.
        borefield_defaulted = N_1 is None and N_2 is None and H_b is None
        if H_b is None:
            H_b = BOREHOLE_DEFAULT_DEPTH
        if borefield_defaulted:
            N_1, N_2 = default_borefield_layout(hp_capacity, H_b)
        else:
            N_1 = 1 if N_1 is None else N_1
            N_2 = 1 if N_2 is None else N_2
        if E_pmp is None:
            E_pmp = default_ground_pump_power(hp_capacity)
        ground_rates = resolve_ground_flow_rates(
            default_ref_lpm=default_ground_flow_lpm(hp_capacity, rho=fluid.rho, cp=fluid.cp),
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
        if dV_iu_fan_a_ref is not None:
            dV_iu_fan_a_rated = dV_iu_fan_a_ref
        if (
            not all(np.isfinite(v) for v in (indoor_approach_min_K, indoor_approach_max_K))
            or not 0 < indoor_approach_min_K < indoor_approach_max_K
        ):
            raise ValueError("Require finite 0 < indoor_approach_min_K < indoor_approach_max_K")
        self.indoor_approach_min_K = indoor_approach_min_K
        self.indoor_approach_max_K = indoor_approach_max_K
        # Resolve deprecated mapping
        if V_cmp_ref is None:
            # No displacement given: the one a compressor catalogue gives for this capacity
            # and refrigerant (tmhp.default_inputs), recorded in default_input_estimates.
            V_cmp_ref = V_disp_cmp if V_disp_cmp is not None else self._default_displacement(hp_capacity, ref)
        if UA_cond is None:
            UA_cond = UA_cond_design
        if UA_evap is None:
            UA_evap = UA_evap_design
        if dV_iu_fan_a_rated is None:
            dV_iu_fan_a_rated = dV_iu_fan_a_design
        if dP_iu_fan_rated is None:
            dP_iu_fan_rated = dP_iu_fan_design
        if eta_iu_fan_rated is None:
            eta_iu_fan_rated = eta_iu_fan_design

        if not vsd_coeffs_iu:
            vsd_coeffs_iu = SINGLE_ZONE_VAV_COEFFICIENTS.copy()

        # --- 1. Refrigerant / cycle / compressor ---
        self.ref: str = ref
        self.V_cmp_ref: float = V_cmp_ref
        self.dT_superheat: float = dT_superheat
        self.dT_subcool: float = dT_subcool
        self.dT_hx_min: float = dT_hx_min
        # Compressor pressure-ratio envelope (floor -> clamp, ceiling -> reject)
        self.PR_cycle_min: float = PR_cycle_min
        self.PR_cycle_max: float = PR_cycle_max
        self._last_pr_event: tuple[str, float, float] | None = None
        self.hp_capacity: float = hp_capacity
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

        # --- 3. Indoor unit fan ---
        # The rated airflow is the unit's largest: with none given it is the
        # largest blower airflow water-to-air units of this capacity publish
        # (tmhp.default_inputs), for the duty the nameplate names.
        if dV_iu_fan_a_rated is None:
            self.dV_iu_fan_a_rated = self._default_max_airflow(
                "dV_iu_fan_a_rated",
                hp_capacity,
                side="indoor",
                product="water_to_air",
                mode=self._rating_mode(rated_condition),
            )
        else:
            self.dV_iu_fan_a_rated = dV_iu_fan_a_rated

        self.dV_iu_fan_a_ref = self.dV_iu_fan_a_rated
        self.dV_iu_fan_a_min, self.dV_iu_fan_a_max = resolve_fan_flow_limits(
            self.dV_iu_fan_a_ref,
            dV_iu_fan_a_min,
            dV_iu_fan_a_max,
            custom_curve=not is_generic_fan_curve(vsd_coeffs_iu),
        )
        # Rated fan power: given, or rated flow x pressure / efficiency (None when the power is given).
        self.E_iu_fan_rated: float
        self.dP_iu_fan_rated: float | None
        self.eta_iu_fan_rated: float | None
        self.E_iu_fan_rated, self.dP_iu_fan_rated, self.eta_iu_fan_rated = resolve_fan_rated_power(
            self.dV_iu_fan_a_rated,
            E_iu_fan_rated,
            dP_iu_fan_rated,
            eta_iu_fan_rated,
            names=("E_iu_fan_rated", "dP_iu_fan_rated", "eta_iu_fan_rated"),
        )

        if A_cross_iu is None:
            self.A_cross_iu = self.dV_iu_fan_a_rated / 2.0
        else:
            self.A_cross_iu = A_cross_iu

        self.vsd_coeffs_iu: dict = vsd_coeffs_iu
        self.fan_params_iu: dict = {
            "fan_min_flow_rate": self.dV_iu_fan_a_min,
            "fan_max_flow_rate": self.dV_iu_fan_a_max,
            "fan_ref_flow_rate": self.dV_iu_fan_a_rated,
            "fan_rated_flow_rate": self.dV_iu_fan_a_rated,
            "fan_ref_power": self.E_iu_fan_rated,
            "fan_rated_power": self.E_iu_fan_rated,
        }

        # --- 2. Physical heat exchangers: rating-point LMTD -> UA = hp_capacity / LMTD (#311) ---
        # Each conductance is stated at the rated flow of its fluid. The duty in
        # the ratio is the nameplate for every exchanger.
        #
        # Ground heat exchanger (coaxial liquid-to-refrigerant, at the rated loop
        # flow of the loop liquid): one value as a condenser (cooling) and another
        # as an evaporator (heating); a value given for only one role serves both.
        # ground_hx_ua_per_capacity (deprecated) is the proportional rule
        # UA = coefficient * hp_capacity, an LMTD of 1 / coefficient for both roles.
        if ground_hx_ua_per_capacity is not None and LMTD_ground_cond_rated is None and UA_ground_rated is None:
            LMTD_ground_cond_rated = 1.0 / ground_hx_ua_per_capacity
        (
            (self.LMTD_ground_cond_rated, self.UA_ground_rated),
            (self.LMTD_ground_evap_rated, self.UA_ground_evap_rated),
        ) = self._rated_conductance_roles(
            ExchangerInput(
                "LMTD_ground_cond_rated",
                LMTD_ground_cond_rated,
                LIQUID_SOURCE_CONDENSING_STRATUM,
                "UA_ground_rated",
                UA_ground_rated,
            ),
            ExchangerInput(
                "LMTD_ground_evap_rated",
                LMTD_ground_evap_rated,
                LIQUID_SOURCE_EVAPORATING_STRATUM,
                "UA_ground_evap_rated",
                UA_ground_evap_rated,
            ),
            nameplate=hp_capacity,
        )
        self.ground_hx_ua_per_capacity = ground_hx_ua_per_capacity
        # Indoor coil of a water-to-air unit at the rated airflow: one value in
        # both modes (the sources' cooling coils run wet, so there is no dry
        # evaporating stratum).
        self.LMTD_iu_rated, self.UA_iu_rated = self._rated_conductance(
            ExchangerInput("LMTD_iu_rated", LMTD_iu_rated, WATER_TO_AIR_INDOOR_STRATUM, "UA_iu_rated", UA_iu_rated),
            nameplate=hp_capacity,
        )
        rated = (self.UA_ground_rated, self.UA_ground_evap_rated, self.UA_iu_rated)
        if not all(np.isfinite(v) and v > 0 for v in rated):
            raise ValueError("Physical heat exchanger rated UA values must be positive and finite")
        legacy_ua = UA_cond is not None or UA_evap is not None
        self._legacy_ground_ua = legacy_ua and UA_ground_rated is None
        self._legacy_indoor_ua = legacy_ua and UA_iu_rated is None
        if legacy_ua:
            # Compatibility only: retain explicitly requested old role mapping.
            self.UA_cond = hp_capacity / 10.0 if UA_cond is None else UA_cond
            self.UA_evap = 0.8 * self.UA_cond if UA_evap is None else UA_evap
        else:
            # Read-compatible cooling-role aliases; no cycle computation uses
            # these aliases unless the caller explicitly used the legacy API.
            self.UA_cond, self.UA_evap = self.UA_ground_rated, self.UA_iu_rated

        # --- 4. BHE ---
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
        self.E_pmp: float = E_pmp
        self.dV_b_f_m3s: float = dV_b_f_lpm / 60000
        #: Specific borehole load at the rated source-side heat [W/m]. A field
        #: the caller sized is reported when it exceeds 80 W/m.
        self.q_bhe_rated: float = (
            calc_rated_linear_load(hp_capacity, self.n_boreholes, H_b)
            if borefield_defaulted
            else warn_if_borefield_undersized(hp_capacity, self.n_boreholes, H_b, stacklevel=3)
        )
        #: Loop-liquid viscosity of the source-side Reynolds number [Pa s], at
        #: the design liquid temperature (heating rating inlet, 0 °C; see
        #: :mod:`tmhp.source_fluid`).
        self.mu_bhe_f_design: float = fluid.viscosity(GROUND_LOOP_DESIGN_INLET_C)
        mu_design = self.mu_bhe_f_design
        #: U-tube Reynolds number at the reference flow (laminar below 2300: warned).
        pipe_diameter = pipe_inner_diameter if pipe_inner_diameter is not None else 2 * r_in
        self.Re_bhe_ref: float = warn_if_laminar_ground_flow(
            self.dV_b_f_m3s, self.n_boreholes, pipe_diameter, rho=fluid.rho, mu=mu_design, stacklevel=3
        )
        if self.ground_flow_constant_lpm != self.ground_flow_ref_lpm:
            warn_if_laminar_ground_flow(
                self.ground_flow_constant_lpm / 60000,
                self.n_boreholes,
                pipe_diameter,
                rho=fluid.rho,
                mu=mu_design,
                label="constant setpoint",
                stacklevel=3,
            )

        # Effective borehole thermal resistance R_b* [mK/W].
        # Mirrors GroundSourceHeatPumpBoiler: when R_b is not given explicitly,
        # derive it from the borehole cross-section (multipole method) and then
        # apply the axial short-circuit correction, so T_bhe_f = T_bhe - q_b*R_b*
        # reflects the actual U-tube geometry instead of a fixed literature value.
        if R_b is None:
            from .borehole import (
                calc_effective_borehole_thermal_resistance,
                calc_local_borehole_thermal_resistance,
            )

            n_boreholes = max(1, self.N_1 * self.N_2)
            m_flow_pipe = self.dV_b_f_m3s * fluid.rho / n_boreholes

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
            self.R_b_local: float = R_b_local
            self.R_a: float = R_a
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

        if not all(np.isfinite(v) and v > 0 for v in (self.UA_cond, self.UA_evap)):
            raise ValueError("Heat exchanger UA values must be positive and finite")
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
            fluid, self._ground_settings, "GroundSourceHeatPump", chosen=source_fluid is not None
        )

        self.Ts: float = Ts
        self.Ts_K: float = cu.C2K(Ts)

        # --- 5. Room temperature ---
        self.T_a_room: float = T_a_room

        # --- Precompute g-function ---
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
        # Borehole heat capacity and fluid transit (tmhp.borehole_capacity):
        # on wherever the model can use them, see the class docstring.
        #: ``"transit"``, ``"lumped"`` or ``"off"``: the borehole response in use.
        self.borehole_dynamics: str = "off"
        #: Why it is not ``"transit"`` (empty otherwise).
        self.borehole_dynamics_note: str = ""
        configure_borehole_dynamics(self, borehole_dynamics)

        # --- Simulation state ---
        self.time: np.ndarray = np.array([])
        self.dt: float = dt_s
        self.T_bhe_f: float = Ts
        self.T_bhe: float = Ts
        self.T_bhe_f_in: float = Ts
        self.T_bhe_f_in_K: float = self.Ts_K
        self.T_bhe_f_out: float = Ts
        self.T_bhe_f_out_K: float = self.Ts_K
        self.Q_bhe: float = 0.0

    # =============================================================

    # =============================================================
    # Refrigerant cycle physics
    # =============================================================

    @envelope_checked(reject=True)
    @reject_invalid_efficiency
    def _calc_state(
        self,
        dT_ref_evap: float,
        dT_ref_cond: float,
        Q_r_iu: float,
        T0: float,
        T_a_room: float,
        *,
        ground_flow_ratio: float = 1.0,
        source_temperature_K: float | None = None,
        speed_clamp_is_failure: bool | None = None,
    ) -> dict | None:
        """Evaluate refrigerant cycle at a given operating point.

        Parameters
        ----------
        dT_ref_evap, dT_ref_cond : float
            Approach ΔT [K].
        Q_r_iu : float
            Indoor thermal load [W]. >0 cooling, <0 heating, 0 off.
        T0 : float
            Dead-state / ambient temperature [°C].
        T_a_room : float
            Room air temperature [°C].
        source_temperature_K : float | None
            Ground-fluid temperature leaving the borefield [K]; the model state
            ``T_bhe_f_out_K`` when omitted.
        speed_clamp_is_failure : bool | None
            Whether a compressor speed clamp marks the state as failed. The
            default keeps the coupled-solver rule (failed when the coupled loop
            is active or a source temperature is given); the standard solver
            passes ``False`` and reports the clamp as ``capacity_clamped``.
        """
        self._last_pr_event = None
        loop = ground_flow_state(self._ground_settings, ground_flow_ratio)
        T_a_room_K = cu.C2K(T_a_room)
        T_bhe_f_out_K = float(getattr(self, "T_bhe_f_out_K", self.Ts_K))

        if source_temperature_K is not None:
            T_bhe_f_out_K = source_temperature_K

        is_active = Q_r_iu != 0.0
        fluid = self.source_fluid
        m_dot_cp_b = loop["dV"] * fluid.rho * fluid.cp

        if Q_r_iu < 0:
            # Heating: BHE = evaporator (absorb from ground), IU = condenser (heat room)
            mode = "heating"
            T_source_K = T_bhe_f_out_K + (loop["E_pmp"] / m_dot_cp_b)
            T_evap_sat_K = T_source_K - dT_ref_evap
            T_cond_sat_K = T_a_room_K + dT_ref_cond
            Q_ref_iu = abs(Q_r_iu)
        elif Q_r_iu > 0:
            # Cooling: IU = evaporator (cool room), BHE = condenser (reject to ground)
            mode = "cooling"
            T_source_K = T_bhe_f_out_K + (loop["E_pmp"] / m_dot_cp_b)
            T_evap_sat_K = T_a_room_K - dT_ref_evap
            T_cond_sat_K = T_source_K + dT_ref_cond
            Q_ref_iu = Q_r_iu
        else:
            mode = "off"
            T_evap_sat_K = self.Ts_K
            T_cond_sat_K = self.Ts_K
            Q_ref_iu = 0.0

        # Low-lift feasibility is enforced downstream by the compressor
        # pressure-ratio floor (PR_cycle_min); a separate fixed minimum lift is
        # redundant and non-transferable across refrigerants/operating levels.

        actual_dT_subcool = liquid_subcooling(self.dT_subcool, dT_ref_cond, self.dT_hx_min)
        actual_dT_superheat = cycle_superheat(self, dT_ref_evap)

        # The cycle without its discharge state: pressures, suction state and
        # isentropic discharge enthalpy are what the speed solve needs, and the
        # discharge state follows from the efficiency at the solved speed.
        h_isen = math.nan
        if is_active:
            cycle_states, h_isen = calc_ref_state_without_discharge(
                T_evap_sat_K,
                T_cond_sat_K,
                self.ref,
                mode=mode,
                dT_superheat=actual_dT_superheat,
                x_suction=self._x_suction,
                dT_subcool=actual_dT_subcool,
            )
        else:
            cycle_states = calc_ref_state(
                T_evap_K=T_evap_sat_K,
                T_cond_K=T_cond_sat_K,
                refrigerant=self.ref,
                eta_ov=1.0,
                f_loss=0.0,
                mode=mode,
                dT_superheat=actual_dT_superheat,
                x_suction=self._x_suction,
                dT_subcool=actual_dT_subcool,
                is_active=False,
            )

        # Compressor pressure-ratio envelope guard (PR = P_cond / P_evap), the
        # physically primary lift limit. Ceiling -> reject (outside the
        # single-stage envelope); floor -> clamp the cycle onto PR_cycle_min by
        # holding P_evap and projecting P_cond, then refresh the cycle state.
        self._last_pr_event = None
        if is_active:
            P_evap = cycle_states["P_ref_cmp_in [Pa]"]
            P_cond = cycle_states["P_ref_cmp_out [Pa]"]
            ratio_P_cmp = P_cond / P_evap if P_evap > 0 else 1.0
            pr_event = check_pr_envelope(ratio_P_cmp, self.PR_cycle_min, self.PR_cycle_max)
            if pr_event == "pr_above_max":
                self._last_pr_event = ("pr_above_max", ratio_P_cmp, self.PR_cycle_max)
                return None
            if pr_event == "pr_below_min":
                self._last_pr_event = ("pr_below_min", ratio_P_cmp, self.PR_cycle_min)
                P_cond = self.PR_cycle_min * P_evap
                T_cond_sat_K = props_si("T", "P", P_cond, "Q", 0, self.ref)
                # Projection changes the condenser's physical approach. Its
                # available subcooling must follow that projected temperature,
                # not the pre-projection trial approach used by the HX search.
                sink_K = cu.C2K(T_a_room) if mode == "heating" else T_source_K
                actual_dT_subcool = liquid_subcooling(self.dT_subcool, T_cond_sat_K - sink_K, self.dT_hx_min)
                cycle_states, h_isen = calc_ref_state_without_discharge(
                    T_evap_sat_K,
                    T_cond_sat_K,
                    self.ref,
                    mode=mode,
                    dT_superheat=actual_dT_superheat,
                    x_suction=self._x_suction,
                    dT_subcool=actual_dT_subcool,
                )

        if is_active:
            # Diagnostic temperatures follow the same cycle and caller-supplied
            # room temperature as the indoor HX, including pressure-ratio clamps.
            indoor_sat_K = T_cond_sat_K if mode == "heating" else T_evap_sat_K
            ground_sat_K = T_evap_sat_K if mode == "heating" else T_cond_sat_K
            self.T_r_iu = cu.K2C(indoor_sat_K)
            self.dT_r_iu = self.T_r_iu - T_a_room
            self.dT_r_ghx = ground_sat_K - T_bhe_f_out_K

        cmp_rps = 0.0
        converged_rps = True
        capacity_clamped = None
        eta_v = eta_ov = f_loss = np.nan
        ratio_P_cmp = np.nan
        if is_active:
            # Unit isentropic state supplies pressure, suction density and work.
            # Each speed candidate evaluates the efficiencies before predicting duty.
            P_evap = cycle_states["P_ref_cmp_in [Pa]"]
            P_cond = cycle_states["P_ref_cmp_out [Pa]"]
            ratio_P_cmp = P_cond / P_evap
            rho_suction = cycle_states["rho_ref_cmp_in [kg/m3]"]
            h_in = cycle_states["h_ref_cmp_in [J/kg]"]
            # Isentropic enthalpy rise, rounded as the unit-efficiency discharge
            # enthalpy minus the suction enthalpy (the form the solved states
            # have always been computed with).
            dh_isen = (h_in + (h_isen - h_in)) - h_in
            h_liquid = cycle_states["h_ref_exp_in [J/kg]"]
            h_expansion = cycle_states["h_ref_exp_out [J/kg]"]

            scale = self.compressor_scale
            work = compression_work(rho_suction, h_in, h_isen)

            def residual(rps: float) -> float:
                eta_r = scale.evaluate(ratio_P_cmp, rps, P_cond, work)
                m_dot = self.V_cmp_ref * rho_suction * eta_r.eta_v * rps
                # energy balance: h_out = h_in + (E_cmp - Q_cmp_loss) / m_dot
                h_out = h_in + (1.0 - eta_r.f_loss) * dh_isen / eta_r.eta_ov
                dh = h_in - h_expansion if mode == "cooling" else h_out - h_liquid
                return float(m_dot * dh - Q_ref_iu)

            cmp_rps, converged_rps, capacity_clamped = solve_compressor_speed(residual, self.rps_min, self.rps_max)
            eta_v, eta_ov, f_loss = scale.evaluate(ratio_P_cmp, cmp_rps, P_cond, work)
            cycle_states = with_discharge_state(cycle_states, h_isen, eta_ov, f_loss, self.ref)
            m_dot_ref = self.V_cmp_ref * rho_suction * eta_v * cmp_rps
        else:
            m_dot_ref = 0.0

        h_cmp_out = cycle_states["h_ref_cmp_out [J/kg]"]
        h_cmp_in = cycle_states["h_ref_cmp_in [J/kg]"]
        h_exp_in = cycle_states["h_ref_exp_in [J/kg]"]
        h_exp_out = cycle_states["h_ref_exp_out [J/kg]"]
        Q_ref_cond = m_dot_ref * (h_cmp_out - h_exp_in) if is_active else 0.0
        Q_ref_evap = m_dot_ref * (h_cmp_in - h_exp_out) if is_active else 0.0
        E_cmp_ref = m_dot_ref * (h_cmp_out - h_cmp_in) if is_active else 0.0
        E_cmp = compressor_power(m_dot_ref, h_cmp_in, h_isen, eta_ov) if is_active else 0.0
        Q_cmp_loss = f_loss * E_cmp if is_active else 0.0
        E_cmp_loss = E_cmp - E_cmp_ref

        if is_active and E_cmp <= 0:
            return None

        # ── BHE energy balance ──
        if mode == "heating":
            Q_bhe = Q_ref_evap - loop["E_pmp"]
            T_bhe_f_in_K = T_source_K - Q_ref_evap / m_dot_cp_b
        elif mode == "cooling":
            Q_bhe = -(Q_ref_cond + loop["E_pmp"])  # negative = heat into ground
            T_bhe_f_in_K = T_source_K + Q_ref_cond / m_dot_cp_b
        else:
            Q_bhe = 0.0
            T_bhe_f_in_K = self.T_bhe_f_in_K

        Q_bhe_unit = calc_borefield_linear_load(Q_bhe, self.n_boreholes, self.H_b) if is_active else 0.0
        T_bhe_f = (cu.K2C(T_bhe_f_in_K) + cu.K2C(T_bhe_f_out_K)) / 2
        T_bhe = T_bhe_f + Q_bhe_unit * loop["R_b"]

        UA_ground_rated, UA_iu_rated = self._rated_hx_UAs(mode)
        # ── Indoor unit HX ──
        if mode == "cooling":
            iu_hx = calc_HX_perf_for_target_heat(
                Q_ref_target=Q_ref_evap,
                T_a_in_C=T_a_room,
                T_ref_sat_K=T_evap_sat_K,
                A_cross=self.A_cross_iu,
                UA_rated=UA_iu_rated,
                dV_fan_ref=self.dV_iu_fan_a_ref,
                dV_fan_min=self.dV_iu_fan_a_min,
                dV_fan_max=self.dV_iu_fan_a_max,
                custom_fan_curve=not is_generic_fan_curve(self.vsd_coeffs_iu),
                is_active=is_active,
                rho_air="inlet",
                spare_area=spare_evaporator_area(self, dT_ref_evap, self.indoor_approach_min_K),
            )
        elif mode == "heating":
            iu_hx = calc_HX_perf_for_target_heat(
                Q_ref_target=Q_ref_cond,
                T_a_in_C=T_a_room,
                T_ref_sat_K=T_cond_sat_K,
                A_cross=self.A_cross_iu,
                UA_rated=UA_iu_rated,
                dV_fan_ref=self.dV_iu_fan_a_ref,
                dV_fan_min=self.dV_iu_fan_a_min,
                dV_fan_max=self.dV_iu_fan_a_max,
                custom_fan_curve=not is_generic_fan_curve(self.vsd_coeffs_iu),
                is_active=is_active,
                rho_air="inlet",
            )
        else:
            iu_hx = {
                "dV_fan": 0.0,
                "T_a_mid_C": T_a_room,
                "converged": True,
                "min_limit": False,
                "max_limit": False,
            }

        dV_iu_a = iu_hx["dV_fan"]
        T_iu_a_mid = iu_hx["T_a_mid_C"]
        E_iu_fan = calc_fan_power_from_dV_fan(
            dV_fan=dV_iu_a,
            fan_params=self.fan_params_iu,
            vsd_coeffs=self.vsd_coeffs_iu,
            is_active=is_active,
        )
        if not is_active:
            E_iu_fan = 0.0
        # The fan heat warms the air mass the coil exchanged heat with: the
        # fan's volume flow at the density of the room air it draws in.
        C_iu_a: float = float(air_heat_capacity_rate(dV_iu_a, T_a_room))
        T_iu_a_out = T_iu_a_mid + E_iu_fan / C_iu_a if is_active and dV_iu_a > 0 else T_a_room
        v_iu_a = dV_iu_a / self.A_cross_iu if is_active else 0.0

        UA_ground_actual = ground_hx_UA(self._ground_settings, UA_ground_rated, ground_flow_ratio, m_dot_ref)
        Q_ground_available = 0.0
        # BHE NTU check (heating: evaporator constraint)
        if mode == "heating" and is_active:
            eps = calc_phase_change_hx_effectiveness(UA_ground_actual, loop["dV"] * fluid.rho, fluid.cp)
            T_source_K_local = T_bhe_f_out_K + (loop["E_pmp"] / m_dot_cp_b)
            Q_evap_max = eps * m_dot_cp_b * (T_source_K_local - T_evap_sat_K)
            Q_ground_available = Q_evap_max
            err_Q_evap = Q_ref_evap - Q_evap_max
        elif mode == "cooling" and is_active:
            eps = calc_phase_change_hx_effectiveness(UA_ground_actual, loop["dV"] * fluid.rho, fluid.cp)
            T_source_K_local = T_bhe_f_out_K + (loop["E_pmp"] / m_dot_cp_b)
            Q_cond_max = eps * m_dot_cp_b * (T_cond_sat_K - T_source_K_local)
            Q_ground_available = Q_cond_max
            err_Q_evap = Q_ref_cond - Q_cond_max
        else:
            err_Q_evap = 0.0

        # Total electrical input
        E_pmp_active = loop["E_pmp"] if is_active else 0.0
        E_tot = E_cmp + E_pmp_active + E_iu_fan
        # Air-stream energy uses the actual flow and final fan-heated outlet.
        # It does not replace the coil duty used by the compressor/load solver.
        G_iu_a = C_iu_a
        T0_K = cu.C2K(T0)
        Q_a_iu_in = calc_energy_flow(G_iu_a, T_a_room_K, T0_K)
        Q_a_iu_out = calc_energy_flow(G_iu_a, cu.C2K(T_iu_a_out), T0_K)
        Q_air = Q_a_iu_out - Q_a_iu_in
        heat_direction_valid = bool(
            not is_active or (dV_iu_a > 0 and (Q_air <= 0 if mode == "cooling" else Q_air >= 0))
        )

        result = reportable_state(cycle_states)
        result.update(
            {
                "hp_is_on": is_active,
                "mode": mode,
                "converged": bool(iu_hx.get("converged", True)),
                "Q_iu_HX_available [W]": iu_hx.get("Q_air", 0.0),
                "Q_iu_ref_required [W]": Q_ref_evap if mode == "cooling" else Q_ref_cond,
                "iu_hx_capacity_margin [W]": iu_hx.get("capacity_margin_W", 0.0),
                "iu_hx_min_flow_margin [W]": iu_hx.get("min_flow_capacity_margin_W", 0.0),
                "iu_hx_max_flow_margin [W]": iu_hx.get("max_flow_capacity_margin_W", 0.0),
                "converged_rps": converged_rps,
                "capacity_clamped": capacity_clamped,
                "iu_fan_flow_min_limit": iu_hx.get("min_limit", False),
                "iu_fan_flow_max_limit": iu_hx.get("max_limit", False),
                "source_hx_residual [W]": err_Q_evap,
                # Temperatures [°C]
                "T_iu_a_in [°C]": T_a_room,
                "T_iu_a_mid [°C]": T_iu_a_mid,
                "T_iu_a_out [°C]": T_iu_a_out,
                "T_a_room [°C]": T_a_room,
                "T0 [°C]": T0,
                "Ts [°C]": self.Ts,
                "T_bhe [°C]": T_bhe,
                "T_bhe_f [°C]": T_bhe_f,
                "T_bhe_f_in [°C]": cu.K2C(T_bhe_f_in_K),
                "T_bhe_f_out [°C]": cu.K2C(T_bhe_f_out_K),
                # Volume flow rates
                "dV_iu_a [m3/s]": dV_iu_a,
                "v_iu_a [m/s]": v_iu_a,
                "dV_bhe_f [m3/s]": loop["dV"] if is_active else 0.0,
                "m_dot_ref [kg/s]": m_dot_ref,
                "cmp_rpm [rpm]": cmp_rps * 60,
                "n_star [-]": cmp_rps / self.rps_rated,
                "pr_cmp [-]": ratio_P_cmp,
                "pr_floor_active": self._last_pr_event is not None and self._last_pr_event[0] == "pr_below_min",
                # Energy rates [W]
                "E_iu_fan [W]": E_iu_fan,
                "E_pmp [W]": E_pmp_active,
                # Heat duties by physical location (mode-mapped): in heating the indoor
                # unit is the condenser and the ground loop the evaporator; in cooling
                # the roles swap. Reported by location so the labels are mode-independent
                # and the consumer never sees the cond/evap bookkeeping (the
                # refrigerant-perspective cond/evap remain only in the refrigerant-state
                # keys T/P/h/s_ref_*_sat and in refrigerant.py).
                "Q_ref_iu [W]": Q_ref_cond if mode == "heating" else Q_ref_evap,
                "Q_a_iu_in [W]": Q_a_iu_in,
                "Q_a_iu_out [W]": Q_a_iu_out,
                "indoor_heat_direction_valid": heat_direction_valid,
                "Q_ref_ground [W]": Q_ref_evap if mode == "heating" else Q_ref_cond,
                "Q_bhe [W]": Q_bhe,
                "E_cmp [W]": E_cmp,
                # The shell heat loss leaves the refrigerant cycle: condenser
                # duty includes the gas's enthalpy rise E_cmp_ref, not the loss.
                "Q_cmp_loss [W]": Q_cmp_loss,
                "E_cmp_ref [W]": E_cmp_ref,
                "E_cmp_loss [W]": E_cmp_loss,
                "eta_v [-]": eta_v,
                "eta_ov [-]": eta_ov,
                "f_loss [-]": f_loss,
                "UA_ground_rated [W/K]": UA_ground_rated,
                "UA_iu_rated [W/K]": UA_iu_rated,
                "E_tot [W]": E_tot,
                # Refrigerant COP uses coil duty; system COP uses final air delivery.
                "cop_ref [-]": (
                    (Q_ref_cond if mode == "heating" else Q_ref_evap) / E_cmp if (is_active and E_cmp > 0) else np.nan
                ),
                "cop_sys [-]": (abs(Q_air) / E_tot if (is_active and E_tot > 0 and heat_direction_valid) else np.nan),
            }
        )
        ground_result_diagnostics(
            result,
            self._ground_settings,
            loop,
            ground_flow_ratio,
            UA_ground_actual,
            Q_ground_available,
            result["Q_ref_ground [W]"],
            spare_area=mode == "heating" and spare_evaporator_area(self, dT_ref_evap, self._GROUND_APPROACH_BOUNDS[0]),
        )
        if speed_clamp_is_failure is None:
            speed_clamp_is_failure = bool(self._ground_settings["active"] or source_temperature_K is not None)
        if speed_clamp_is_failure and is_active and (capacity_clamped is not None or not converged_rps):
            result["converged_rps"] = False
            result["failure_reason"] = "compressor_min_speed" if capacity_clamped == "min" else "compressor_max_speed"
        return result

    def _rating_side(self, role: str, mode: str, T_in_C: float) -> HXSide:
        """Ground loop is the source side, indoor coil the load side, in either mode."""
        UA_ground, UA_iu = self._rated_hx_UAs(mode)
        if role == "source":
            # The loop liquid the cycle uses on this side (25 % glycol by default), not water.
            fluid = self.source_fluid
            return HXSide("water", T_in_C, UA_ground, self.dV_b_f_m3s, fluid.rho * fluid.cp)
        return AirCoilSide("air", T_in_C, UA_iu, self.dV_iu_fan_a_ref)

    def _rated_hx_UAs(self, mode: str) -> tuple[float, float]:
        """Return the rated ground and indoor conductances in ``mode``; old explicit role inputs use an adapter.

        The ground heat exchanger is a condenser in cooling (``UA_ground_rated``)
        and an evaporator in heating (``UA_ground_evap_rated``); the indoor coil
        has one value. Deprecated role-based inputs preserve the old mode swap.
        """
        ground = self.UA_ground_evap_rated if mode == "heating" else self.UA_ground_rated
        indoor = self.UA_iu_rated
        if self._legacy_ground_ua:
            ground = self.UA_evap if mode == "heating" else self.UA_cond
        if self._legacy_indoor_ua:
            indoor = self.UA_cond if mode == "heating" else self.UA_evap
        return ground, indoor

    # =============================================================
    # 2D Optimisation
    # =============================================================

    def _solve_ground_flow_point(
        self,
        ratio: float,
        Q_r_iu: float,
        T0: float,
        T_a_room: float,
        wall_K: float | Callable[[float], float],
    ) -> dict:
        """Operating point of the coupled solver at one loop flow.

        The coupled closure (:meth:`_coupled_flow_point`) solves the request
        in continuous operation and reports a compressor on its speed floor
        as the failure ``compressor_min_speed``: below the smallest
        continuous duty the unit does not run (:mod:`tmhp.min_capacity`).
        """
        return self._coupled_flow_point(ratio, Q_r_iu, T0, T_a_room, wall_K)

    def _coupled_flow_point(
        self,
        ratio: float,
        Q_r_iu: float,
        T0: float,
        T_a_room: float,
        wall_K: float | Callable[[float], float],
    ) -> dict:
        """At fixed flow, close the ground HX and optimize the indoor approach."""
        cache: dict[float, dict] = {}
        minimum_ground_cache: dict[float, dict | None] = {}
        ground_bounds = self._ground_approach_range(Q_r_iu)

        def evaluate_ground(load_approach: float, ground_approach: float) -> dict | None:
            evap, cond = (ground_approach, load_approach) if Q_r_iu < 0 else (load_approach, ground_approach)
            return close_ground_temperature(
                lambda temperature: self._calc_state(
                    evap,
                    cond,
                    Q_r_iu,
                    T0,
                    T_a_room,
                    ground_flow_ratio=ratio,
                    source_temperature_K=temperature,
                ),
                wall_K,
                self.n_boreholes,
                self.H_b,
            )

        def evaluate_load_approach(load_approach: float) -> dict:
            if load_approach not in cache:
                cache[load_approach] = solve_ground_approach(
                    lambda ground: evaluate_ground(load_approach, ground),
                    "Q_ref_iu [W]",
                    abs(Q_r_iu),
                    ground_bounds,
                )
                if cache[load_approach].get("failure_reason") == "cycle_invalid" and self._last_pr_event is not None:
                    cache[load_approach]["failure_reason"] = (
                        self._last_pr_event[0]
                        if self._last_pr_event[0] in ENVELOPE_REJECTIONS
                        else "pressure_ratio_limit"
                    )
            return cache[load_approach]

        def objective(x: float) -> float:
            row = evaluate_load_approach(float(x))
            return float(row["E_tot [W]"]) if row.get("converged", False) else 1e30

        grid = self._indoor_samples(Q_r_iu, 7)
        powers = [objective(x) for x in grid]

        # PR-floor projection makes the ground-HX duty residual flat in ground
        # approach, creating a narrow feasible boundary in indoor approach.
        # Resolve that physical equality explicitly: a bounded smooth search
        # can otherwise miss it and return a higher-power point just above PRmin.
        def minimum_ground_residual(load_approach: float) -> float:
            if load_approach not in minimum_ground_cache:
                minimum_ground_cache[load_approach] = evaluate_ground(load_approach, ground_bounds[0])
            row = minimum_ground_cache[load_approach]
            if row is None:
                raise ValueError("Invalid cycle at minimum ground approach")
            return float(row["Q_ref_required [W]"] - row["Q_HX_available [W]"])

        previous = None
        for x in grid:
            x = float(x)
            try:
                residual = minimum_ground_residual(x)
            except ValueError:
                previous = None
                continue
            if previous is not None and previous[1] * residual <= 0:
                with contextlib.suppress(ValueError, RuntimeError):
                    root = float(brentq(minimum_ground_residual, previous[0], x, xtol=1e-10))
                    row = minimum_ground_cache[root]
                    if row is not None and row.get("pr_floor_active", False):
                        objective(root)
            previous = (x, residual)
        # A clamped fan can satisfy both HX duties only on the airflow
        # boundary. Solve its signed capacity margin, avoiding the zero
        # plateau of the already solved indoor duty.
        for margin_key in ("iu_hx_min_flow_margin [W]", "iu_hx_max_flow_margin [W]"):
            previous_fan = None
            for x in grid:
                x = float(x)
                margin = evaluate_load_approach(x).get(margin_key, np.nan)
                if not np.isfinite(margin):
                    previous_fan = None
                    continue
                if previous_fan is not None and previous_fan[1] * margin < 0:
                    with contextlib.suppress(ValueError, RuntimeError):
                        root = float(
                            brentq(
                                lambda approach, key=margin_key: evaluate_load_approach(float(approach))[key],
                                previous_fan[0],
                                x,
                                xtol=1e-10,
                            )
                        )
                        objective(root)
                previous_fan = (x, margin)
        feasible = [i for i, power in enumerate(powers) if power < 1e30]
        if not feasible:
            boundary = [r for r in cache.values() if r.get("converged", False)]
            if boundary:
                return min(boundary, key=lambda r: r["E_tot [W]"])
            rows = list(cache.values())
            return next(
                (r for r in rows if r["failure_reason"] == "load_hx_capacity_insufficient"),
                next(
                    (r for r in rows if r["failure_reason"] == "ground_hx_capacity_insufficient"),
                    rows[0],
                ),
            )
        best = min(feasible, key=lambda i: powers[i])
        optimum = minimize_scalar(
            objective,
            bounds=(
                float(grid[max(0, best - 1)]),
                float(grid[min(len(grid) - 1, best + 1)]),
            ),
            method="bounded",
            options={"xatol": 1e-3, "maxiter": 30},
        )
        objective(float(optimum.x))
        return min(
            (r for r in cache.values() if r.get("converged", False)),
            key=lambda r: r["E_tot [W]"],
        )

    def _freeze_off(self, arguments: Mapping[str, Any], detail: str) -> dict:
        """Off state of a point the source fluid's freezing limit refuses."""
        result = self._failed_operating_point(
            SOURCE_FLUID_FREEZING, arguments["Q_r_iu"], arguments["T0"], arguments["T_a_room"]
        )
        result["failure_detail"] = detail
        return self._report_part_load(result, arguments["Q_r_iu"])

    @source_freeze_limited(duty_arg="Q_r_iu", off="_freeze_off", delivered_key="Q_ref_iu [W]")
    @superheat_rule(_evaporator_point)
    def _solve_ground_flow(
        self,
        Q_r_iu: float,
        T0: float,
        T_a_room: float,
        *,
        ground_flow_ratio: float | None = None,
        T_bhe_wall: float | None = None,
        wall_response: Callable[[float], float] | None = None,
    ) -> dict:
        if Q_r_iu == 0:
            result = self._calc_state(5, 5, 0, T0, T_a_room)
            assert result is not None
            result.update({"failure_reason": "none", "hx_feasible": True})
            result["E_iu_fan [W]"] = result["E_tot [W]"] = 0.0
            return result
        wall_K = (
            wall_response if wall_response is not None else cu.C2K(self.T_bhe if T_bhe_wall is None else T_bhe_wall)
        )
        selected = select_ground_flow(
            lambda ratio: self._solve_ground_flow_point(ratio, Q_r_iu, T0, T_a_room, wall_K),
            self._ground_settings,
            ground_flow_ratio,
        )
        if "h_ref_cmp_in [J/kg]" not in selected:
            off = self._calc_state(5, 5, 0, T0, T_a_room) or {}
            off.update(selected)
            selected = off
        return selected

    # =============================================================
    # Standard (fixed ground flow) operating-point solver
    # =============================================================

    #: Ground-side approach search range [K]; the coupled solver uses the same.
    #: In heating it starts where the superheat admits it (:meth:`_ground_approach_range`).
    _GROUND_APPROACH_BOUNDS: tuple[float, float] = (1.0, EVAPORATOR_APPROACH_MAX_K)
    #: Coarse indoor-approach samples. They only locate the feasible band; its
    #: edges are then solved from the fan capacity margins, so a band narrower
    #: than the spacing (narrow or fixed fan range) is not missed.
    _INDOOR_GRID_POINTS = 7
    #: Root tolerance for band edges and the inward step taken off them [K].
    _BAND_EDGE_XTOL_K = 1e-7
    _BAND_EDGE_STEP_K = 1e-6
    #: Resolution of the edge between ground-balanced and unbalanced approaches [K].
    _BALANCED_EDGE_TOL_K = 1e-3
    _GROUND_CLOSURE_MAX_ITER = 24
    #: Width [K] to which the approach at the compressor envelope edge is resolved.
    _ENVELOPE_APPROACH_TOL_K = 1e-2
    #: Ground-fluid temperature closure tolerance [K] (as the coupled solver).
    _FLUID_TEMPERATURE_TOL_K = 1e-5
    #: Ground-side closures that describe a physical operating state. Spare
    #: ground-HX capacity is accepted in two places only: at the smallest
    #: approach searched (in heating the one the superheat needs,
    #: :mod:`tmhp._superheat`), and in cooling at the compressor pressure-ratio
    #: floor, where the condensing pressure is held up (head-pressure control:
    #: the condenser runs partly flooded) instead of following the ground loop.
    _BALANCED = frozenset({"equality", "slack_bound", "slack_floor"})

    def _ground_approach_range(self, Q_r_iu: float) -> tuple[float, float]:
        """Ground-side approaches searched for a request [K]: an evaporator in heating, a condenser in cooling."""
        lo, hi = self._GROUND_APPROACH_BOUNDS
        return (evaporator_approach_min(self, lo) if Q_r_iu < 0 else lo), hi

    def _indoor_approach_range(self, Q_r_iu: float) -> tuple[float, float]:
        """Indoor approaches searched for a request [K]: an evaporator in cooling, a condenser in heating."""
        lo = self.indoor_approach_min_K
        return (evaporator_approach_min(self, lo) if Q_r_iu > 0 else lo), self.indoor_approach_max_K

    def _indoor_samples(self, Q_r_iu: float, count: int) -> tuple[float, ...]:
        """Coarse indoor approaches of a search [K]."""
        bounds = (self.indoor_approach_min_K, self.indoor_approach_max_K)
        return approach_samples(bounds, self._indoor_approach_range(Q_r_iu)[0], count)

    def _ground_conductance(self, mode: str, ground_flow_ratio: float = 1.0) -> tuple[dict, float]:
        """Loop state and ε·ṁ·c_p of the ground HX at a fixed loop flow [W/K] (the reference flow by default)."""
        loop = ground_flow_state(self._ground_settings, ground_flow_ratio)
        fluid = self.source_fluid
        m_dot = loop["dV"] * fluid.rho
        UA_ground, _ = self._rated_hx_UAs(mode)
        return loop, float(calc_phase_change_hx_effectiveness(UA_ground, m_dot, fluid.cp) * m_dot * fluid.cp)

    def _close_ground_side(
        self,
        load_approach: float,
        Q_r_iu: float,
        T0: float,
        T_a_room: float,
        wall_K: WallTemperature | None,
        warm: dict,
        *,
        ground_flow_ratio: float = 1.0,
    ) -> tuple[str, dict | None, float, float]:
        """Close the ground-side heat balance at one indoor approach.

        With a fixed loop flow and heat-exchanger UA the ground-side saturation
        temperature is not a free control: the evaporator (heating) or the
        condenser (cooling) settles where the refrigerant duty equals the duty
        the ground HX can carry, ``ε·ṁc_p·ΔT``. Treating it as an independent
        search variable with an inequality (the former solver) let the optimiser
        rest on any point with spare HX capacity. Here a Newton/secant iteration
        on the approach closes the equality.

        When ``wall_K`` is given, the fluid temperature leaving the borefield is
        closed at the same time from the borehole relation used by the coupled
        solver, ``T_out = T_wall - q' R_b* + Q_bhe / (2 ṁ c_p)``
        (:func:`calc_bhe_fluid_temperatures`). ``wall_K`` may be a function of
        the borefield load ``Q_bhe`` [W]: a dynamic step passes the wall
        response to the step's own load, so the fluid temperature of the row
        belongs to the same step as its cycle (#96 G1). Otherwise the fluid
        leaves the borefield at the model state ``T_bhe_f_out_K``.

        Returns ``(status, row, ground_approach, T_out_K)``. ``status`` is
        ``"equality"`` (duty balance closed), ``"slack_bound"`` (spare ground HX
        capacity already at the smallest approach), ``"slack_floor"`` (cooling
        at the pressure-ratio floor: the condensing pressure is held at the
        floor and the condenser has spare capacity, see :attr:`_BALANCED`),
        ``"ground_limit"`` (duty
        exceeds the ground HX at the largest approach), ``"invalid"`` or
        ``"not_closed"``.
        """
        heating = Q_r_iu < 0
        fluid = self.source_fluid
        lo, hi = self._ground_approach_range(Q_r_iu)
        loop, conductance = self._ground_conductance("heating" if heating else "cooling", ground_flow_ratio)
        # Ground duty is the indoor duty minus (heating) or plus (cooling) the
        # compressor work; a COP near 4 is a starting guess only.
        g = float(warm.get("g", abs(Q_r_iu) * (0.75 if heating else 1.25) / conductance))
        g = min(max(g, lo), hi)
        if "T_out" in warm:
            T_out = float(warm["T_out"])
        elif wall_K is None:
            T_out = float(self.T_bhe_f_out_K)
        else:
            # Start the fluid closure from the guessed borefield load, not from
            # the wall temperature itself.
            q_ground = g * conductance
            Q_bhe_guess = q_ground - loop["E_pmp"] if heating else -(q_ground + loop["E_pmp"])
            T_out = calc_bhe_fluid_temperatures(
                wall_K(Q_bhe_guess) if callable(wall_K) else wall_K,
                Q_bhe_guess,
                self.n_boreholes,
                self.H_b,
                loop["R_b"],
                loop["dV"] * fluid.rho,
                fluid.cp,
            )[2]
        # The compressor envelope (pressure-ratio ceiling) limits the absolute
        # ground-side saturation temperature, not the approach: as the fluid
        # temperature closes, the approach at that limit moves with it.
        pump_rise = float(loop["E_pmp"]) / (float(loop["dV"]) * fluid.rho * fluid.cp)

        def saturation(approach: float, fluid: float) -> float:
            source = fluid + pump_rise
            return source - approach if heating else source + approach

        def approach_at(sat_K: float, fluid: float) -> float:
            source = fluid + pump_rise
            return source - sat_K if heating else sat_K - source

        previous: tuple[float, float] | None = None
        # Previous (fluid temperature, closure error) pair for the secant step.
        previous_fluid: tuple[float, float] | None = None
        # Last valid evaluation (approach, residual, row, fluid temperature) and
        # the nearest invalid saturation temperature seen (outside the envelope).
        last: tuple[float, float, dict, float] | None = None
        bad_sat: float | None = None
        row: dict | None = None
        for _ in range(self._GROUND_CLOSURE_MAX_ITER):
            evap, cond = (g, load_approach) if heating else (load_approach, g)
            try:
                row = self._calc_state(
                    evap,
                    cond,
                    Q_r_iu,
                    T0,
                    T_a_room,
                    ground_flow_ratio=ground_flow_ratio,
                    source_temperature_K=T_out,
                    speed_clamp_is_failure=False,
                )
            except (ValueError, OverflowError, ZeroDivisionError):
                row = None
            if row is None:
                # A larger approach raises the lift into the pressure-ratio
                # ceiling: retry at the smallest approach, or bisect between the
                # last valid saturation temperature and this one.
                sat = saturation(g, T_out)
                if bad_sat is not None:
                    # Keep the invalid temperature closest to the valid side.
                    sat = max(bad_sat, sat) if heating else min(bad_sat, sat)
                bad_sat = sat
                if last is None:
                    if g <= lo + 1e-9:
                        return "invalid", None, g, T_out
                    g = lo
                    continue
                last_sat = saturation(last[0], last[3])
                if abs(last_sat - bad_sat) < self._ENVELOPE_APPROACH_TOL_K:
                    if last[1] > 0:
                        # The duty needs more ground approach than the compressor
                        # envelope allows: a ground-side capacity limit.
                        return "ground_limit", last[2], last[0], last[3]
                    return "invalid", None, g, T_out
                g = max(lo, approach_at(0.5 * (last_sat + bad_sat), T_out))
                continue
            residual = float(row["source_hx_residual [W]"])
            tolerance = max(0.01, 1e-5 * abs(float(row["Q_ref_ground [W]"])))
            if wall_K is None:
                T_next = T_out
            else:
                # The wall answers the load this row puts on the ground.
                _, _, T_next = calc_bhe_fluid_temperatures(
                    wall_K(float(row["Q_bhe [W]"])) if callable(wall_K) else wall_K,
                    float(row["Q_bhe [W]"]),
                    self.n_boreholes,
                    self.H_b,
                    float(row["R_b_eff [mK/W]"]),
                    float(row["dV_bhe_f [m3/s]"]) * fluid.rho,
                    fluid.cp,
                )
            closed = abs(T_next - T_out) <= self._FLUID_TEMPERATURE_TOL_K
            upper = hi if bad_sat is None else min(hi, approach_at(bad_sat, T_out))
            if closed:
                if abs(residual) <= tolerance:
                    return "equality", row, g, T_out
                if residual < 0 and g <= lo + 1e-12:
                    return "slack_bound", row, g, T_out
                if residual < 0 and not heating and row.get("pr_floor_active", False):
                    return "slack_floor", row, g, T_out
                if residual > 0 and (g >= hi - 1e-12 or upper - g < self._ENVELOPE_APPROACH_TOL_K):
                    return "ground_limit", row, g, T_out
            # At the pressure-ratio floor (cooling) the condensing temperature is
            # held above the trial approach, so the residual belongs to that
            # held approach and does not move with ``g``. Stepping from the
            # trial value would creep by residual / conductance per iteration
            # and never leave the floor.
            g_eval = g
            if not heating and row.get("pr_floor_active", False):
                g_eval = max(g, approach_at(cu.C2K(float(row["T_ref_cond_sat_l [°C]"])), T_out))
            # dR/dg = dQ/dg - ε·ṁc_p; the duty term is small, so the conductance
            # is a safe first slope and a secant estimate refines it.
            slope = conductance
            if previous is not None and abs(g_eval - previous[0]) > 1e-9:
                estimate = (previous[1] - residual) / (g_eval - previous[0])
                if estimate > 0.05 * conductance:
                    slope = estimate
            previous, last = (g_eval, residual), (g_eval, residual, row, T_out)
            # Fluid closure: plain substitution oscillates when the duty rises
            # steeply with the source temperature (loop gain near -0.5 at the
            # compressor speed ceiling); a secant step on the closure error
            # removes that, as in the coupled solver's temperature closure.
            error = T_next - T_out
            step = error
            if previous_fluid is not None and abs(error - previous_fluid[1]) > 1e-12:
                secant = -error * (T_out - previous_fluid[0]) / (error - previous_fluid[1])
                if math.isfinite(secant) and abs(secant) < 30.0:
                    step = secant
            previous_fluid = (T_out, error)
            T_out = T_out + step
            # Never step onto an approach already known to leave the envelope.
            upper = hi if bad_sat is None else min(hi, approach_at(bad_sat, T_out))
            target = g_eval + residual / slope
            if target >= upper:
                target = 0.5 * (g_eval + upper) if upper < hi else hi
            g = max(target, lo)
        return "not_closed", row, g, T_out

    @source_freeze_limited(duty_arg="Q_r_iu", off="_freeze_off", delivered_key="Q_ref_iu [W]")
    @superheat_rule(_evaporator_point)
    def _solve_operating_point(
        self,
        Q_r_iu: float,
        T0: float,
        T_a_room: float,
        *,
        wall_K: WallTemperature | None = None,
    ) -> dict:
        """Operating point at a fixed ground flow, or an explicit failure.

        The indoor approach is the free control (the fan modulates); the
        ground-side approach follows from the ground HX balance
        (:meth:`_close_ground_side`). The indoor approaches the fan can serve
        form one band, found from the signed coil capacity margins at the fan
        flow limits (:meth:`_search_indoor`), and candidates in it are ranked
        on the three-band objective of
        :func:`~tmhp._opt_utils.operating_point_objective`: specific energy
        below the capacity ceiling (raw power would pick the starved coil at
        the compressor's minimum speed), largest delivery at ``rps_max``.

        A request above what the unit can deliver returns the delivered ceiling
        with ``capacity_clamped == "max"``: of the candidates at ``rps_max``
        the one of least input among those delivering the largest heat
        (:meth:`_least_power_at_ceiling`). A point that cannot be solved
        returns the off state with ``converged=False`` and the reason: no heat,
        no power, NaN COP.
        """
        search = _IndoorSearch(self, Q_r_iu, T0, T_a_room, wall_K)
        self._search_indoor(search)
        rows = search.rows
        value, _, row = search.best()
        if value < OBJ_INFEASIBLE and row is not None:
            if row.get("capacity_clamped") == CAPACITY_CLAMPED_MAX:
                row = self._least_power_at_ceiling(search, row)
            result = dict(row)
            result.update({"converged": True, "failure_reason": "none", "Q_request [W]": Q_r_iu})
            if result.get("capacity_clamped") == CAPACITY_CLAMPED_MAX:
                result.update({"Q_max [W]": abs(float(result["Q_ref_iu [W]"])), "capacity_binding": "compressor"})
            return self._report_part_load(result, Q_r_iu)

        statuses = {status for _, status, _ in rows.values()}
        indoor_limited = any(
            r is not None and status in self._BALANCED and not r.get("converged", False)
            for _, status, r in rows.values()
        )
        # Only a coil that cannot carry the duty even at its largest airflow is
        # a capacity limit; one that over-delivers at its smallest airflow at
        # every approach cannot turn down, and a smaller duty will not help.
        indoor_short = any(
            r is not None and status in self._BALANCED and float(r.get(_IU_MARGIN_AT_MAX_FLOW, 0.0)) < 0.0
            for _, status, r in rows.values()
        )
        if indoor_short or "ground_limit" in statuses:
            ceiling = self._capacity_limited_operating_point(Q_r_iu, T0, T_a_room, wall_K)
            if ceiling is not None:
                return self._report_part_load(ceiling, Q_r_iu)
        if indoor_limited:
            reason = "hx_not_converged"
        elif "ground_limit" in statuses:
            reason = "ground_hx_capacity_insufficient"
        elif search.pr_ceiling_seen:
            reason = "pr_above_max"
        elif search.envelope_reason is not None:
            reason = search.envelope_reason
        else:
            reason = "cycle_invalid"
        if reason != DISCHARGE_TEMP_ABOVE_MAX and self._runs_without_discharge_limit(Q_r_iu, T0, T_a_room, wall_K):
            reason = DISCHARGE_TEMP_ABOVE_MAX
        return self._report_part_load(self._failed_operating_point(reason, Q_r_iu, T0, T_a_room), Q_r_iu)

    def _runs_without_discharge_limit(
        self, Q_r_iu: float, T0: float, T_a_room: float, wall_K: WallTemperature | None
    ) -> bool:
        """Whether a request without an operating point has one, at its duty or below, once ``T_dis_max`` is lifted.

        A heat exchanger that cannot carry the duty at a small approach carries
        it at a larger one. Where the discharge limit refuses that larger
        approach, it is the limit that keeps the unit off, not the exchanger.
        """
        if self.T_dis_max is None:
            return False
        limit, self.T_dis_max = self.T_dis_max, None
        try:
            search = _IndoorSearch(self, Q_r_iu, T0, T_a_room, wall_K)
            self._search_indoor(search)
            if search.best()[0] < OBJ_INFEASIBLE:
                return True
            return self._capacity_limited_operating_point(Q_r_iu, T0, T_a_room, wall_K) is not None
        finally:
            self.T_dis_max = limit

    # =============================================================
    # Part load: off without an operating point, unmet load above the maximum
    # =============================================================

    @staticmethod
    def _ground_load(heating: bool, Q_ref_ground: float, E_pmp: float) -> float:
        """Borefield load ``Q_bhe`` [W] (extraction positive) from the ground-HX duty and the pump heat."""
        return Q_ref_ground - E_pmp if heating else -(Q_ref_ground + E_pmp)

    def _report_part_load(self, result: dict, Q_r_iu: float) -> dict:
        """Write the part-load keys of a solved row; a request without an operating point is off (in place).

        Every row gets ``Q_request [W]`` (signed, as asked), ``Q_unmet [W]``
        (how far the delivered heat falls short of the request, >= 0) and
        ``Q_min [W]``. A row the search ended on with the compressor at its
        speed floor and more heat than the request -- no candidate delivered
        the request -- is replaced by the off row of its condition, marked
        as the row of a request below what the compressor delivers at its
        minimum speed (:mod:`tmhp.min_capacity`): no heat, no power (the loop
        pump is off with the compressor), NaN COP, the whole request unmet,
        and the heat the row delivered in ``Q_min [W]``. The coupled
        solver's off row of the same case (``failure_reason ==
        "compressor_min_speed"``) keeps the ``Q_min [W]`` it carries. Every
        other row has NaN there.
        """
        q_min = below_min_capacity(result, Q_r_iu, "Q_ref_iu [W]")
        if q_min is not None:
            binding = result.get("capacity_binding")
            T0 = float(result.get("T0 [°C]", math.nan))
            T_a_room = float(result.get("T_a_room [°C]", self.T_a_room))
            off = self._failed_operating_point(BELOW_MIN_CAPACITY, Q_r_iu, T0, T_a_room)
            result.clear()
            result.update(off)
            mark_below_min_capacity(result, q_min, binding)
        elif is_below_min_capacity(result):
            result["capacity_clamped"] = "min"
            result["capacity_binding"] = result.get("capacity_binding") or "compressor"
            result.setdefault(MIN_CAPACITY_KEY, math.nan)
        else:
            result[MIN_CAPACITY_KEY] = math.nan
        running = bool(result.get("hp_is_on", False)) and result.get("failure_reason", "none") == "none"
        request = abs(float(Q_r_iu))
        delivered = abs(float(result.get("Q_ref_iu [W]", 0.0))) if running else 0.0
        unmet = max(request - delivered, 0.0)
        result["Q_request [W]"] = float(Q_r_iu)
        result["Q_unmet [W]"] = unmet if unmet > 1e-9 * request else 0.0
        return result

    #: Keys every row carries whatever path the point took, with the value on
    #: a row they do not apply to (``None``: a name, NaN: a number) -- the
    #: convention of the boilers' rows (:mod:`tmhp._boiler_results`). A
    #: dynamic frame is the union of its rows, so without them its columns
    #: depend on what the run happened to do.
    _ROW_DEFAULTS: Mapping[str, Any] = {
        "capacity_binding": None,
        "Q_max [W]": math.nan,
        "failure_detail": None,
        "indoor_approach [K]": math.nan,
        "ground_approach [K]": math.nan,
        "ground_balance": None,
    }
    #: The same for the diagnostics of the coupled ground-flow solver's rows.
    _COUPLED_ROW_DEFAULTS: Mapping[str, Any] = {
        "ground_temperature_residual [K]": math.nan,
        "candidate_ground_flow_ratio": math.nan,
        "flow_optimizer_method": None,
    }

    def _complete_row(self, result: dict, *, coupled: bool = False) -> dict:
        """Give a finished row the keys every row has, and its condenser dew point (in place).

        Adds what the row's path did not write (:attr:`_ROW_DEFAULTS`; with
        ``coupled`` the coupled solver's diagnostics too) and the suction
        state keys, which a running state has from the envelope check and an
        off or failed row does not.
        ``T_ref_cond_sat_v [°C]`` becomes the dew point of the condensing
        pressure for a zeotropic blend
        (:func:`~tmhp._boiler_results.report_condenser_dew_point`); for a pure
        refrigerant nothing changes. No cycle or control quantity is touched.
        """
        fill_missing(result, self._ROW_DEFAULTS)
        if coupled:
            fill_missing(result, self._COUPLED_ROW_DEFAULTS)
        running = bool(result.get("hp_is_on", False)) and result.get("failure_reason", "none") == "none"
        superheat = math.nan
        if running and "T_ref_cmp_in [°C]" in result and "T_ref_evap_sat [°C]" in result:
            superheat = max(0.0, float(result["T_ref_cmp_in [°C]"]) - float(result["T_ref_evap_sat [°C]"]))
        fill_missing(
            result,
            {
                SUPERHEAT_KEY: superheat,
                QUALITY_KEY: 1.0 if math.isfinite(superheat) else math.nan,
                CONTROL_KEY: False,
            },
        )
        return report_condenser_dew_point(result, self.ref)

    def _balanced_cell(self, search: _IndoorSearch, a: float, b: float) -> tuple[float, float] | None:
        """Shrink ``[a, b]`` to its ground-balanced part (one end must be balanced)."""
        good_a, good_b = search.balanced(a), search.balanced(b)
        if good_a and good_b:
            return a, b
        if not (good_a or good_b):
            return None
        good, bad = (a, b) if good_a else (b, a)
        while abs(bad - good) > self._BALANCED_EDGE_TOL_K:
            mid = 0.5 * (good + bad)
            if search.balanced(mid):
                good = mid
            else:
                bad = mid
        return (a, good) if good_a else (good, b)

    def _fan_band(self, search: _IndoorSearch, a: float, b: float) -> tuple[float, float] | None:
        """Indoor approaches in ``[a, b]`` at which the fan can carry the duty.

        At a larger approach the coil carries more heat at any airflow, so the
        signed capacity margin at the maximum fan flow rises from negative
        (cannot carry the duty) and the margin at the minimum flow rises
        through zero (cannot turn down far enough). The band between the two
        roots is solved, not sampled.
        """
        # Both margins rise with the approach: a band needs the minimum-flow
        # margin <= 0 at the left end and the maximum-flow margin >= 0 at the
        # right end. Check what the balanced ends already tell before paying
        # for the ground-balance edge.
        if search.balanced(a) and search.margin(a, _IU_MARGIN_AT_MIN_FLOW) > 0.0:
            return None
        if search.balanced(b) and search.margin(b, _IU_MARGIN_AT_MAX_FLOW) < 0.0:
            return None
        cell = self._balanced_cell(search, a, b)
        if cell is None:
            return None
        with contextlib.suppress(ValueError, RuntimeError):
            return margin_feasible_interval(
                lambda x: search.margin(x, _IU_MARGIN_AT_MAX_FLOW),
                lambda x: search.margin(x, _IU_MARGIN_AT_MIN_FLOW),
                cell[0],
                cell[1],
                xtol=self._BAND_EDGE_XTOL_K,
            )
        return None

    def _sample_band(
        self,
        search: _IndoorSearch,
        band: tuple[float, float],
        accept: Callable[[float], bool] | None,
    ) -> None:
        """Search a fan band: its inward-stepped edges, then the interior.

        Without ``accept`` the interior is minimised; with it the band is only
        probed (edges and middle) for an accepted point.
        """
        lo, hi = band
        step = self._BAND_EDGE_STEP_K
        check = accept if accept is not None else search.feasible
        if hi - lo <= 2.0 * step:
            # A single point: equal fan limits, or a band at solver resolution.
            for x in (0.5 * (lo + hi), lo, hi):
                if check(x):
                    return
            return
        lo, hi = lo + step, hi - step
        if accept is not None:
            for x in (lo, hi, 0.5 * (lo + hi)):
                if accept(x):
                    return
            return
        search(lo)
        search(hi)
        minimize_scalar(
            search,
            bounds=(lo, hi),
            method="bounded",
            options={"xatol": min(1e-2, (hi - lo) / 20.0), "maxiter": 25},
        )

    def _search_indoor(
        self,
        search: _IndoorSearch,
        *,
        seed: float | None = None,
        accept: Callable[[float], bool] | None = None,
    ) -> None:
        """Locate the feasible indoor-approach band and search it.

        Coarse samples locate the band. Its edges come from the fan capacity
        margins (:meth:`_fan_band`), so an empty sample set is never taken as
        proof that no operating point exists. Without ``accept`` the band
        around the best sample is searched for the least objective; with it
        the search stops at the first accepted point.
        """
        lo_i, hi_i = self._indoor_approach_range(search.Q_r_iu)
        if accept is not None and seed is not None and accept(seed):
            return
        for x in self._indoor_samples(search.Q_r_iu, self._INDOOR_GRID_POINTS):
            if accept is not None and accept(x):
                return
            search(x)
        samples = sorted(x for x in search.rows if lo_i <= x <= hi_i)
        feasible = [x for x in samples if search.feasible(x)]
        if feasible:
            best = min(feasible, key=search)
            k = samples.index(best)
            left = samples[k - 1] if k > 0 else best
            right = samples[k + 1] if k + 1 < len(samples) else best
            lo: float = left
            hi: float = right
            if not search.feasible(left):
                band = self._fan_band(search, left, best)
                lo = band[0] if band is not None else best
            if not search.feasible(right):
                band = self._fan_band(search, best, right)
                hi = band[1] if band is not None else best
            if hi > lo:
                self._sample_band(search, (lo, hi), accept)
            if accept is None:
                return
        for a, b in zip(samples, samples[1:], strict=False):
            if accept is None and (search.feasible(a) or search.feasible(b)):
                continue
            band = self._fan_band(search, a, b)
            if band is None:
                continue
            self._sample_band(search, band, accept)
            if accept is None and search.best()[0] < OBJ_INFEASIBLE:
                return
            if accept is not None and any(accept(x) for x in search.rows if band[0] <= x <= band[1]):
                return

    def _duty_deliverable(
        self,
        Q_r_iu: float,
        T0: float,
        T_a_room: float,
        wall_K: WallTemperature | None,
        seed: float | None,
        warm: dict[str, float] | None = None,
    ) -> tuple[float | None, dict | None]:
        """An indoor approach at which this duty is met exactly, if one exists."""
        search = _IndoorSearch(self, Q_r_iu, T0, T_a_room, wall_K, warm)

        def exact(load_approach: float) -> bool:
            value, _, row = search.entry(load_approach)
            return (
                value < OBJ_INFEASIBLE
                and row is not None
                and row.get("capacity_clamped") is None
                and abs(float(row["Q_ref_iu [W]"]) - abs(Q_r_iu)) <= 1e-6 * abs(Q_r_iu)
            )

        self._search_indoor(search, seed=seed, accept=exact)
        for x in search.rows:
            if exact(x):
                return x, search.entry(x)[2]
        return None, None

    #: Candidates at ``rps_max`` whose delivered heat is within this of the
    #: largest deliver the same ceiling (the resolution to which a ceiling is
    #: solved elsewhere: :meth:`_capacity_limited_operating_point`).
    _CEILING_HEAT_RTOL = 5e-3
    #: Resolution of the indoor approach at which the heat reaches that band [K].
    _CEILING_APPROACH_XTOL_K = 1e-3

    def _least_power_at_ceiling(self, search: _IndoorSearch, best: dict) -> dict:
        """The flat-out candidate of least input among those delivering the largest heat.

        With the compressor at ``rps_max`` the delivered heat hardly depends
        on the indoor approach: across the band the fan can serve it varies
        by about two percent at most, and not always monotonically -- a higher
        condensing temperature takes heat off the refrigerant flow and adds
        compressor work, losses included. The electrical input rises more
        (3.8 % where the heat of an R717 unit with ``rps_max=52`` varies by
        0.07 %: a 0 °C borehole wall and an 18 °C room). Ranking those
        candidates by delivered heat alone would therefore let a difference
        of a few watts decide between the largest airflow and a starved coil,
        and a small change of any input would move the result from one to the
        other.

        Heat within :attr:`_CEILING_HEAT_RTOL` of the largest counts as the
        same ceiling, and among those candidates the one of least total
        input is the operating point: normally the lower edge of the band,
        the fan at its largest airflow and the least lift. Where the lower
        edge delivers less than that, the approach at which the heat reaches
        the band is solved, so the choice moves continuously with the inputs.
        """
        lo_i, hi_i = self._indoor_approach_range(search.Q_r_iu)

        def flat_out(x: float) -> dict | None:
            value, _, row = search.entry(x)
            if row is None or not OBJ_CAPACITY_LIMITED <= value < OBJ_INFEASIBLE:
                return None
            return row if row.get("capacity_clamped") == CAPACITY_CLAMPED_MAX else None

        def heat(row: Mapping[str, Any]) -> float:
            return abs(float(row["Q_ref_iu [W]"]))

        threshold = (1.0 - self._CEILING_HEAT_RTOL) * heat(best)
        samples = sorted(x for x in search.rows if lo_i <= x <= hi_i)
        running = [x for x in samples if flat_out(x) is not None]
        if not running:
            return best
        # The band's lower edge (largest airflow) is solved only next to the
        # search's best sample; solve it where the band reaches further down.
        x_low = running[0]
        below = samples.index(x_low) - 1
        if below >= 0:
            band = self._fan_band(search, samples[below], x_low)
            if band is not None and band[1] - band[0] > 2.0 * self._BAND_EDGE_STEP_K:
                edge = band[0] + self._BAND_EDGE_STEP_K
                if flat_out(edge) is not None:
                    x_low = edge
        low = flat_out(x_low)
        qualifying = [
            (x, row) for x in sorted(search.rows) if (row := flat_out(x)) is not None and heat(row) >= threshold
        ]
        if low is not None and heat(low) < threshold:
            above = [x for x, _ in qualifying if x > x_low]
            if above:
                with contextlib.suppress(ValueError, RuntimeError, TypeError):

                    def short(x: float) -> float:
                        row = flat_out(x)
                        if row is None:
                            raise ValueError("no flat-out candidate inside the band")
                        return heat(row) - threshold

                    root = float(brentq(short, x_low, min(above), xtol=self._CEILING_APPROACH_XTOL_K))
                    for x in (root, root + self._CEILING_APPROACH_XTOL_K):
                        row = flat_out(x)
                        if row is not None and heat(row) >= threshold:
                            qualifying.append((x, row))
                            break
        if not qualifying:
            return best
        return min(qualifying, key=lambda item: float(item[1]["E_tot [W]"]))[1]

    @staticmethod
    def _warm_from(row: dict | None) -> dict[str, float]:
        """Ground-closure warm start taken from a solved row."""
        if row is None:
            return {}
        return {"g": float(row["ground_approach [K]"]), "T_out": cu.C2K(float(row["T_bhe_f_out [°C]"]))}

    def _capacity_limited_operating_point(
        self,
        Q_r_iu: float,
        T0: float,
        T_a_room: float,
        wall_K: WallTemperature | None,
        rel_tol: float = 5e-3,
    ) -> dict | None:
        """Largest deliverable duty below the request, reported as a ceiling.

        A ladder of trial duties brackets the ceiling and a bisection closes on
        it. Each duty is tested by the fan-band search (:meth:`_search_indoor`),
        so a narrow fan range does not turn into an artificial ceiling. Returns
        ``None`` when no duty below the request can be delivered exactly.
        """
        sign = -1.0 if Q_r_iu < 0 else 1.0
        request = abs(Q_r_iu)
        rungs = [
            f * self.hp_capacity
            for f in (0.1, 0.2, 0.35, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0)
            if f * self.hp_capacity < request
        ]
        lo_q, lo_x, lo_row = 0.0, None, None
        hi_q = request
        for q in rungs:
            x, row = self._duty_deliverable(sign * q, T0, T_a_room, wall_K, lo_x, self._warm_from(lo_row))
            if row is not None:
                lo_q, lo_x, lo_row = q, x, row
            elif lo_row is not None:
                hi_q = q
                break
        if lo_row is None:
            return None
        while hi_q - lo_q > rel_tol * hi_q:
            mid = 0.5 * (lo_q + hi_q)
            x, row = self._duty_deliverable(sign * mid, T0, T_a_room, wall_K, lo_x, self._warm_from(lo_row))
            if row is not None:
                lo_q, lo_x, lo_row = mid, x, row
            else:
                hi_q = mid
        assert lo_x is not None
        # Just past the ceiling, did the compressor or a heat exchanger stop it?
        _, probe, _, _ = self._close_ground_side(lo_x, sign * min(request, 1.05 * lo_q), T0, T_a_room, wall_K, {})
        binding = (
            "compressor" if probe is not None and probe.get("capacity_clamped") == CAPACITY_CLAMPED_MAX else "cycle"
        )
        if binding == "cycle" and self.T_dis_max is not None:
            # Refused under the discharge limit, deliverable without it?
            limit, self.T_dis_max = self.T_dis_max, None
            try:
                x_free, _ = self._duty_deliverable(sign * hi_q, T0, T_a_room, wall_K, lo_x, self._warm_from(lo_row))
            finally:
                self.T_dis_max = limit
            if x_free is not None:
                binding = BINDING_DISCHARGE
        # ``lo_row`` is the first approach found to deliver the ceiling duty,
        # which depends on where the bisection came from. The operating point
        # is the one of least input at that duty: solve it the ordinary way.
        search = _IndoorSearch(self, sign * lo_q, T0, T_a_room, wall_K, self._warm_from(lo_row))
        self._search_indoor(search)
        value, _, least = search.best()
        if (
            least is not None
            and value < OBJ_CAPACITY_LIMITED
            and least.get("capacity_clamped") is None
            and abs(float(least["Q_ref_iu [W]"]) - lo_q) <= 1e-6 * lo_q
            and float(least["E_tot [W]"]) < float(lo_row["E_tot [W]"])
        ):
            lo_row = least
        result = dict(lo_row)
        result.update(
            {
                "converged": True,
                "failure_reason": "none",
                "capacity_clamped": CAPACITY_CLAMPED_MAX,
                "Q_request [W]": Q_r_iu,
                "Q_max [W]": lo_q,
                "capacity_binding": binding,
            }
        )
        return result

    def _failed_operating_point(self, reason: str, Q_r_iu: float, T0: float, T_a_room: float) -> dict:
        """Off state carrying the failure: no heat, no power, NaN COP."""
        result = self._calc_state(5.0, 5.0, 0.0, T0, T_a_room)
        if result is None:
            result = {
                "hp_is_on": False,
                "mode": "off",
                "Q_ref_iu [W]": 0.0,
                "Q_ref_ground [W]": 0.0,
                "E_cmp [W]": 0.0,
                "Q_cmp_loss [W]": 0.0,
                "E_tot [W]": 0.0,
                "cop_ref [-]": np.nan,
                "cop_sys [-]": np.nan,
                "T0 [°C]": T0,
                "T_a_room [°C]": T_a_room,
            }
        result.update({"converged": False, "failure_reason": reason, "Q_request [W]": Q_r_iu})
        return result

    # =============================================================
    # BHE g-function superposition
    # =============================================================

    # Step-mean responses of the run in progress, set by analyze_dynamic:
    # (time grid, g-function, step length, ḡ for every lag in reverse order).
    _bhe_step_mean: tuple[np.ndarray, Any, float, np.ndarray] | None = None

    def _bhe_history_rise(self, n: int, time_arr: np.ndarray, pulses: np.ndarray, upto: int) -> float:
        """``Σ_{i<upto} p_i · ḡ(t_n − t_i)`` [K]: wall response at step ``n`` to the first ``upto`` pulses.

        Inside :meth:`analyze_dynamic` the step-mean response of every lag is
        tabulated once and this is one contiguous dot product (as in
        :class:`~tmhp.ground_coupling.AggregateGFunctionCoupler`). Called on
        its own, with another time grid, step or g-function, it evaluates the
        g-function for the recorded pulses.
        """
        if upto <= 0:
            return 0.0
        table = self._bhe_step_mean
        if table is not None and table[0] is time_arr and table[1] is self._gfunc_interp and table[2] == self.dt:
            rev = table[3]
            start = len(rev) - 1 - n  # ḡ[n-i] for i = 0..upto-1 is rev[start + i]
            return float(np.dot(pulses[:upto], rev[start : start + upto]))
        idx = np.flatnonzero(pulses[:upto])
        if len(idx) == 0:
            return 0.0
        return float(np.dot(pulses[idx], g_step_mean(self._gfunc_interp, time_arr[n] - time_arr[idx], self.dt)))

    # Step-mean *wall* responses of the run in progress (dynamic borehole only):
    # (the step-mean table they belong to, W̄ for every lag in reverse order).
    _bhe_wall_mean: tuple[Any, np.ndarray] | None = None

    def _bhe_wall_rise(self, n: int, time_arr: np.ndarray, pulses: np.ndarray, rise: float) -> float:
        """Physical borehole-wall rise [K] at step ``n`` for the pulses recorded up to it.

        ``rise`` is the superposition with the model's g-function. For a
        plain g-function that is the wall. A g-function with borehole heat
        capacity (:class:`~tmhp.borehole_capacity.DynamicGFunction`) is
        fluid-referenced: ``rise`` is the wall that gives the dynamic fluid
        temperature through ``T_f = T_wall − q' R_b``, and the wall itself is
        the same pulse sum with its wall response (``wall_step_mean``).
        """
        wall_mean = getattr(self._gfunc_interp, "wall_step_mean", None)
        if wall_mean is None:
            return rise
        table = self._bhe_step_mean
        if table is not None and table[0] is time_arr and table[1] is self._gfunc_interp and table[2] == self.dt:
            cached = self._bhe_wall_mean
            if cached is None or cached[0] is not table:
                lags = time_arr - time_arr[0]
                cached = (table, np.ascontiguousarray(np.asarray(wall_mean(lags, self.dt), dtype=float)[::-1]))
                self._bhe_wall_mean = cached
            rev = cached[1]
            start = len(rev) - 1 - n
            return float(np.dot(pulses[: n + 1], rev[start : start + n + 1]))
        idx = np.flatnonzero(pulses[: n + 1])
        if len(idx) == 0:
            return 0.0
        return float(np.dot(pulses[idx], wall_mean(time_arr[n] - time_arr[idx], self.dt)))

    def _compute_bhe_superposition(
        self,
        n: int,
        time_arr: np.ndarray,
        Q_bhe_unit_pulse: np.ndarray,
        Q_bhe_unit_old: float,
        hp_result: dict,
        hp_is_on: bool,
    ) -> float:
        """Temporal superposition for BHE — from GSHPB.

        ``T_bhe`` is the borehole wall (step mean). With the dynamic borehole
        the fluid temperatures are computed from the fluid-referenced wall
        (see :meth:`_bhe_wall_rise`), as before; only the reported wall is the
        physical one.

        The ground history takes the row's ``Q_bhe [W]``, recorded once; an off
        step (a request without an operating point among them) adds no load. The fluid temperatures written to the row follow from that
        load and the row's loop flow.
        """
        Q_bhe_unit = (
            calc_borefield_linear_load(hp_result.get("Q_bhe [W]", 0.0), self.n_boreholes, self.H_b) if hp_is_on else 0.0
        )
        dV_loop = float(hp_result.get("dV_bhe_f [m3/s]", self.dV_b_f_m3s)) if hp_is_on else self.dV_b_f_m3s

        if abs(Q_bhe_unit - Q_bhe_unit_old) > 1e-6:
            Q_bhe_unit_pulse[n] = Q_bhe_unit - Q_bhe_unit_old
            Q_bhe_unit_old = Q_bhe_unit

        # Step-mean response over [t_n, t_n + dt], own pulse included (#96 G4).
        dT_bhe = self._bhe_history_rise(n, time_arr, Q_bhe_unit_pulse, n + 1)

        self.T_bhe = self.Ts - self._bhe_wall_rise(n, time_arr, Q_bhe_unit_pulse, dT_bhe)
        # Fluid-referenced wall the fluid is computed from.
        T_bhe_K = cu.C2K(self.Ts - dT_bhe)
        T_bhe_f_K = T_bhe_K - Q_bhe_unit * hp_result.get("R_b_eff [mK/W]", self.R_b)
        self.T_bhe_f = cu.K2C(T_bhe_f_K)
        self.Q_bhe = Q_bhe_unit * self.total_borehole_length
        m_cp_b = self.source_fluid.cp * self.source_fluid.rho * dV_loop

        dT_half = float((Q_bhe_unit * self.total_borehole_length / m_cp_b) / 2) if m_cp_b > 0 else 0.0
        self.T_bhe_f_in_K = T_bhe_f_K - dT_half
        self.T_bhe_f_in = cu.K2C(self.T_bhe_f_in_K)
        self.T_bhe_f_out_K = T_bhe_f_K + dT_half
        self.T_bhe_f_out = cu.K2C(self.T_bhe_f_out_K)

        hp_result["T_bhe [°C]"] = self.T_bhe
        hp_result["T_bhe_f [°C]"] = self.T_bhe_f
        hp_result["T_bhe_f_in [°C]"] = self.T_bhe_f_in
        hp_result["T_bhe_f_out [°C]"] = self.T_bhe_f_out

        return Q_bhe_unit_old

    # =============================================================
    # Steady-state analysis
    # =============================================================

    @serialized
    @steady_notice(delivered_key="Q_ref_iu [W]")
    @steady_envelope()
    def analyze_steady(
        self,
        Q_r_iu: float,
        T0: float,
        T_a_room: float | None = None,
        *,
        return_dict: bool = True,
        ground_flow_ratio: float | None = None,
        ground_flow_lpm: float | None = None,
        T_bhe_wall: float | None = None,
    ) -> dict | pd.DataFrame:
        """Run a steady-state performance snapshot.

        Parameters
        ----------
        Q_r_iu : float
            Indoor thermal load [W]. >0 cooling, <0 heating, 0 off.
        T0 : float
            Dead-state temperature [°C] (exergy reference only).
        T_a_room : float | None
            Room air temperature [°C]. Uses the constructor default if None.
        return_dict : bool
            Return a dictionary by default or a single-row DataFrame if false.
        T_bhe_wall : float | None
            Borehole wall temperature [°C]. The fluid temperature leaving the
            borefield is then closed against it through ``R_b*`` and the loop
            flow, ``T_out = T_wall - q' R_b* + Q_bhe / (2 ṁ c_p)``, the same
            relation the coupled ground-flow solver uses. When omitted, the
            fluid leaves the borefield at the model state ``T_bhe_f_out``
            (the constructor ``Ts`` before any dynamic run).
        ground_flow_ratio : float | None
            Deprecated fraction of the reference loop flow. Supply this
            or ``ground_flow_lpm``, never both.
        ground_flow_lpm : float | None
            Prescribed total ground-loop flow [L/min]. Supplying a flow
            selects the coupled ground-flow solver.

        Returns
        -------
        dict | pd.DataFrame
            Cycle state plus diagnostic flags. Notable keys:

            - ``"converged"`` (bool) — True only when an operating point was
              found that closes the indoor and ground heat balances.
            - ``"failure_reason"`` (str) — ``"none"`` or why no operating point
              exists: ``"hx_not_converged"`` (the indoor coil cannot carry the
              duty within its fan range), ``"ground_hx_capacity_insufficient"``,
              ``"pr_above_max"``, ``"discharge_temp_above_max"`` (no duty keeps
              the discharge temperature within ``T_dis_max``),
              ``"condensing_temp_above_max"`` (none condenses within
              ``T_cond_max``), ``"source_fluid_freezing"`` (no duty keeps the
              ground-loop liquid at or above its operating limit, -8.0 °C for
              the default glycol and 3 °C for water; see
              :mod:`tmhp.source_fluid`) or
              ``"cycle_invalid"`` (coupled solver: see
              :func:`~tmhp.ground_flow_control.failed_ground_point`).
            - ``"capacity_clamped"`` — ``"max"`` when the request exceeds the
              deliverable duty (``Q_ref_iu [W]`` is the ceiling, ``Q_max [W]``
              and ``capacity_binding`` say what bound it: ``"compressor"``,
              ``"cycle"``, ``"discharge_temperature"``,
              ``"condensing_temperature"`` or
              ``"source_fluid_freezing"``), ``"min"`` when the
              compressor at its minimum speed delivers more than the request
              at every point tried and the unit is off for it (below).
            - ``"Q_request [W]"``, ``"Q_unmet [W]"`` and ``"Q_min [W]"`` —
              on every row. A ``"min"`` row is the unit off: no operating
              point delivers the request (``failure_reason ==
              "compressor_min_speed"``), ``Q_unmet [W]`` is the whole request
              and ``Q_min [W]`` the least the search found the floor to
              deliver, a diagnostic (:mod:`tmhp.min_capacity`); NaN on every
              other row.

            Every non-``"none"`` reason returns the HP-off state: heat and
            power are 0 and the COP keys are NaN. Those numbers describe no
            operation and must not be used as performance.

        Raises
        ------
        ValueError
            For a non-finite load, temperature or flow input.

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
        if T_a_room is None:
            T_a_room = self.T_a_room
        _require_finite(
            Q_r_iu=Q_r_iu,
            T0=T0,
            T_a_room=T_a_room,
            T_bhe_wall=T_bhe_wall,
            ground_flow_ratio=ground_flow_ratio,
            ground_flow_lpm=ground_flow_lpm,
        )

        if ground_flow_ratio is not None and ground_flow_lpm is not None:
            raise ValueError("Supply ground_flow_lpm or deprecated ground_flow_ratio, not both")
        if ground_flow_lpm is not None:
            ground_flow_ratio = ground_flow_lpm / self.ground_flow_ref_lpm
        elif ground_flow_ratio is not None:
            warnings.warn(
                "ground_flow_ratio is deprecated; use ground_flow_lpm (ratio is always to reference).",
                DeprecationWarning,
                stacklevel=2,
            )
        if self._ground_settings["active"] or ground_flow_ratio is not None:
            result = self._solve_ground_flow(
                Q_r_iu,
                T0,
                T_a_room,
                ground_flow_ratio=ground_flow_ratio,
                T_bhe_wall=T_bhe_wall,
            )
            self._report_part_load(result, Q_r_iu)
            self._complete_row(result, coupled=True)
            result["T_bhe_wall [°C]"] = math.nan if T_bhe_wall is None else T_bhe_wall
            return result if return_dict else pd.DataFrame([result])

        if Q_r_iu == 0:
            result = self._calc_state(5.0, 5.0, 0.0, T0, T_a_room)
            if result is None:
                result = {
                    "hp_is_on": False,
                    "converged": False,
                    "failure_reason": "cycle_invalid",
                    "Q_ref_iu [W]": 0.0,
                    "Q_ref_ground [W]": 0.0,
                    "T0 [°C]": T0,
                    "T_a_room [°C]": T_a_room,
                }
            else:
                result["failure_reason"] = "none"
            self._report_part_load(result, 0.0)
        else:
            wall_K = None if T_bhe_wall is None else cu.C2K(T_bhe_wall)
            result = self._solve_operating_point(Q_r_iu, T0, T_a_room, wall_K=wall_K)
            if result["failure_reason"] != "none":
                # The off state with its reason; the caller is told by
                # tmhp.operating_limits.steady_notice, not here.
                detail = result.get("failure_detail")
                note_refusal(str(result["failure_reason"]), Q_r_iu, detail=None if detail is None else str(detail))

        self._complete_row(result)
        # Echo of the argument (NaN: not given, the fluid leaves the borefield at the model state).
        result["T_bhe_wall [°C]"] = math.nan if T_bhe_wall is None else T_bhe_wall
        if return_dict:
            return result
        return pd.DataFrame([result])

    # =============================================================
    # Dynamic simulation
    # =============================================================

    @serialized
    @dynamic_notice
    def analyze_dynamic(
        self,
        simulation_period_sec: int,
        dt_s: int,
        Q_r_iu_schedule,
        T0_schedule,
        T_a_room_schedule=None,
        result_save_csv_path: str | None = None,
    ) -> pd.DataFrame:
        """Time-stepping dynamic simulation with BHE superposition.

        Step ``n`` stands for the interval ``[t_n, t_n + dt]``. The borehole
        wall of the step is the step mean of its response to all loads so
        far, the step's own included, and the ground fluid is closed against
        that wall inside the step (``T_out = T_wall - q' R_b* + Q_bhe /
        (2 m c_p)``), so the evaporating temperature of a heating row is
        below the ``T_bhe_f_out [°C]`` of the same row (above it for the
        condensing temperature of a cooling row). Before this closure the
        cycle used the fluid temperature left by the previous step: the first
        step after an off period ran on undisturbed ground, which understated
        the compressor energy of intermittent operation by 4-7 % in heating
        and 11-21 % in cooling (20 min on / 40 min off and 1 h on / 2 h off
        at the default sizing; under 0.5 % in continuous operation).

        A step whose request has no operating point is an off step (below
        the compressor's minimum speed: ``failure_reason ==
        "compressor_min_speed"``, the whole request in ``Q_unmet [W]``;
        :mod:`tmhp.min_capacity`):
        the ground history takes no load for it, and the borehole recovers
        through it as through any other off step.

        Parameters
        ----------
        simulation_period_sec : int
            Total duration [s]. A new run starts a fresh borehole history.
        dt_s : int
            Time step [s]. Supply one schedule value per step.
        Q_r_iu_schedule : array-like
            Indoor coil duty [W]. Negative for heating, positive for
            cooling and zero for off.
        T0_schedule : array-like
            Outdoor air temperature for the exergy reference [°C].
        T_a_room_schedule : array-like | None
            Room air temperature [°C]. Defaults to the model's ``T_a_room``.
        result_save_csv_path : str | None
            Optional path for the result CSV.

        Returns
        -------
        pd.DataFrame
            One row per step with the indoor duty, system power, ground
            response, unmet load and operating limits.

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
        time = np.arange(0, simulation_period_sec, dt_s)
        tN = len(time)

        T0_schedule = np.array(T0_schedule, dtype=float)
        Q_r_iu_schedule = np.array(Q_r_iu_schedule, dtype=float)

        if len(T0_schedule) != tN:
            raise ValueError(f"T0_schedule length ({len(T0_schedule)}) != tN ({tN})")
        if len(Q_r_iu_schedule) != tN:
            raise ValueError(f"Q_r_iu_schedule length ({len(Q_r_iu_schedule)}) != tN ({tN})")

        if T_a_room_schedule is not None:
            T_a_room_arr = np.array(T_a_room_schedule, dtype=float)
        else:
            T_a_room_arr = np.full(tN, self.T_a_room)
        for name, values in (
            ("Q_r_iu_schedule", Q_r_iu_schedule),
            ("T0_schedule", T0_schedule),
            ("T_a_room_schedule", T_a_room_arr),
        ):
            if not np.all(np.isfinite(values)):
                raise ValueError(f"{name} must contain only finite values")

        self.time = time
        self.dt = dt_s

        # Reset BHE state
        self.T_bhe_f = self.Ts
        self.T_bhe = self.Ts
        self.T_bhe_f_in = self.Ts
        self.T_bhe_f_in_K = self.Ts_K
        self.T_bhe_f_out = self.Ts
        self.T_bhe_f_out_K = self.Ts_K
        self.Q_bhe = 0.0

        Q_bhe_unit_pulse = np.zeros(tN)
        Q_bhe_unit_old = 0.0
        # Step-mean response for every lag of the run, once (the grid is uniform):
        # each step's superposition is then a dot product, not a g-function evaluation per pulse.
        gbar = np.asarray(g_step_mean(self._gfunc_interp, time - time[0], dt_s), dtype=float) if tN else np.zeros(0)
        self._bhe_step_mean = (time, self._gfunc_interp, dt_s, np.ascontiguousarray(gbar[::-1]))
        g_own_step = float(gbar[0]) if tN else 0.0

        results_data: list[dict] = []

        for n in tqdm(range(tN), desc="GSHP Simulating"):
            t_s = time[n]
            hr = t_s * cu.s2h
            Q_r_iu_n = Q_r_iu_schedule[n]
            T0_n = T0_schedule[n]
            T_a_room_n = T_a_room_arr[n]

            hp_result: dict | None
            if Q_r_iu_n == 0 and not self._ground_settings["active"]:
                hp_result = self._calc_state(5.0, 5.0, 0.0, T0_n, T_a_room_n)
                if hp_result is not None:
                    hp_result["failure_reason"] = "none"
            else:
                # Borehole wall of this step as a function of the step's own
                # load: the response to the earlier pulses is fixed, and a
                # candidate load adds its own step-mean response. Evaluating
                # it never records a pulse.
                # The history does not depend on the candidate: one dot
                # product with the tabulated step-mean response per step.
                history_rise = self._bhe_history_rise(n, time, Q_bhe_unit_pulse, n)
                wall_response = _StepWall(self, n, time, history_rise, Q_bhe_unit_old, g_own_step)

                if self._ground_settings["active"]:
                    hp_result = self._solve_ground_flow(Q_r_iu_n, T0_n, T_a_room_n, wall_response=wall_response)
                else:
                    # The ground fluid is closed against that wall inside the
                    # step, so the cycle and the fluid temperature of one row
                    # belong to the same step (#96 G1). A failed step comes
                    # back as the off state with its reason.
                    hp_result = self._solve_operating_point(Q_r_iu_n, T0_n, T_a_room_n, wall_K=wall_response)

            if hp_result is None:
                # Off-mode cycle itself failed — fall back to an inert row so
                # downstream BHE superposition / DataFrame assembly don't see
                # a None.
                hp_result = {
                    "hp_is_on": False,
                    "converged": False,
                    "failure_reason": "cycle_invalid",
                    "Q_bhe [W]": 0.0,
                }

            assert hp_result is not None
            # Off steps and the coupled solver's rows get their part-load keys
            # here; on a row that has them the report is the same again.
            self._report_part_load(hp_result, Q_r_iu_n)
            # Every step has the same keys, so the frame's columns do not
            # depend on what the run happened to do.
            self._complete_row(hp_result, coupled=bool(self._ground_settings["active"]))
            hp_is_on = bool(hp_result.get("hp_is_on", False))

            # BHE superposition
            Q_bhe_unit_old = self._compute_bhe_superposition(
                n,
                time,
                Q_bhe_unit_pulse,
                Q_bhe_unit_old,
                hp_result,
                hp_is_on,
            )

            hp_result["time [s]"] = t_s
            hp_result["time [h]"] = hr
            hp_result["dt [s]"] = float(dt_s)
            results_data.append(hp_result)

        self._bhe_step_mean = None
        results_df = pd.DataFrame(results_data)
        results_df = self.postprocess_exergy(results_df)
        if result_save_csv_path:
            results_df.to_csv(result_save_csv_path, index=False)
        return results_df

    # =============================================================
    # Exergy post-processing
    # =============================================================

    def postprocess_exergy(self, df: pd.DataFrame) -> pd.DataFrame:
        """Compute GSHP-specific exergy: 6 subsystems × (X_in, Xc, X_out)."""
        from .enex_functions import (
            calc_refrigerant_exergy,
            convert_electricity_to_exergy,
        )

        df = df.copy()
        if "T0 [°C]" not in df.columns:
            return df

        T0_K = cu.C2K(df["T0 [°C]"])

        # ── 1. Refrigerant exergy ──
        if "h_ref_cmp_in [J/kg]" not in df.columns:
            return df
        df = calc_refrigerant_exergy(df, self.ref, T0_K)

        # ── 2. Electricity = exergy ──
        df = convert_electricity_to_exergy(df)
        if "E_iu_fan [W]" in df.columns:
            df["X_iu_fan [W]"] = df["E_iu_fan [W]"]
        if "E_pmp [W]" in df.columns:
            df["X_pmp [W]"] = df["E_pmp [W]"]

        # ── 3a. Indoor unit air exergy ──
        if "dV_iu_a [m3/s]" in df.columns and "T_iu_a_in [°C]" in df.columns:
            # Same air mass as the cycle solve: density at the coil inlet.
            G_a_iu = air_heat_capacity_rate(df["dV_iu_a [m3/s]"].fillna(0), df["T_iu_a_in [°C]"])
            Tin_iu = cu.C2K(df["T_iu_a_in [°C]"])
            Tmid_iu = cu.C2K(df["T_iu_a_mid [°C]"])
            Tout_iu = cu.C2K(df["T_iu_a_out [°C]"]) if "T_iu_a_out [°C]" in df.columns else Tin_iu
            df["X_a_iu_in [W]"] = calc_exergy_flow(G_a_iu, Tin_iu, T0_K)
            df["X_a_iu_out [W]"] = calc_exergy_flow(G_a_iu, Tout_iu, T0_K)
            df["X_a_iu_mid [W]"] = calc_exergy_flow(G_a_iu, Tmid_iu, T0_K)

        # ── 3b. BHE fluid exergy ──
        if "dV_bhe_f [m3/s]" in df.columns and "T_bhe_f_in [°C]" in df.columns:
            G_b = self.source_fluid.cp * self.source_fluid.rho * df["dV_bhe_f [m3/s]"].fillna(0)
            T_bhe_f_in_K = cu.C2K(df["T_bhe_f_in [°C]"])
            T_bhe_f_out_K = cu.C2K(df["T_bhe_f_out [°C]"])
            df["X_bhe_f_in [W]"] = calc_exergy_flow(G_b, T_bhe_f_in_K, T0_K)
            df["X_bhe_f_out [W]"] = calc_exergy_flow(G_b, T_bhe_f_out_K, T0_K)
            # Evaporator inlet = BHE outlet + pump work
            T_evap_in_K = T_bhe_f_out_K + df["E_pmp [W]"].fillna(0) / G_b.replace(0, np.nan)
            T_evap_in_K = T_evap_in_K.fillna(T_bhe_f_out_K)
            df["X_evap_in [W]"] = calc_exergy_flow(G_b, T_evap_in_K, T0_K)

        # ── 4. Carnot exergy (by physical location, mode-aware) ──
        # The Carnot factor for each location uses the saturation temperature of
        # the refrigerant role it plays: heating -> IU=condenser, ground=evaporator;
        # cooling -> roles swap. Output exergy is labelled by location
        # (X_ref_iu / X_ref_ground); refrigerant-state saturation keys stay cond/evap.
        # The condenser's Carnot factor uses the temperature the cycle
        # condenses at, the bubble point ``T_ref_cond_sat_l`` -- the value
        # ``T_ref_cond_sat_v`` repeated before it reported a zeotrope's dew point.
        if {"T_ref_cond_sat_l [°C]", "T_ref_evap_sat [°C]", "mode"} <= set(df.columns):
            is_heating = df["mode"] == "heating"
            T_iu_sat_K = cu.C2K(df["T_ref_cond_sat_l [°C]"].where(is_heating, df["T_ref_evap_sat [°C]"]))
            T_ground_sat_K = cu.C2K(df["T_ref_evap_sat [°C]"].where(is_heating, df["T_ref_cond_sat_l [°C]"]))
            df["X_ref_iu [W]"] = df["Q_ref_iu [W]"] * (1 - T0_K / T_iu_sat_K)
            df["X_ref_ground [W]"] = df["Q_ref_ground [W]"] * (1 - T0_K / T_ground_sat_K)

        # ── 5. Total exergy input ──
        X_tot = df["E_cmp [W]"] + df["E_pmp [W]"].fillna(0) + df["E_iu_fan [W]"].fillna(0)
        df["X_tot [W]"] = X_tot

        # ── 6. Component exergy destruction (X_in, Xc, X_out) ──
        X_a_iu_in = df.get("X_a_iu_in [W]", pd.Series(0.0, index=df.index)).fillna(0)
        X_a_iu_mid = df.get("X_a_iu_mid [W]", pd.Series(0.0, index=df.index)).fillna(0)
        X_a_iu_out = df.get("X_a_iu_out [W]", pd.Series(0.0, index=df.index)).fillna(0)
        X_bhe_f_in = df.get("X_bhe_f_in [W]", pd.Series(0.0, index=df.index)).fillna(0)
        X_bhe_f_out = df.get("X_bhe_f_out [W]", pd.Series(0.0, index=df.index)).fillna(0)
        X_evap_in = df.get("X_evap_in [W]", pd.Series(0.0, index=df.index)).fillna(0)

        # The service, the electricity bought, and what the ground gives the loop net.
        df["X_serv_net [W]"] = X_a_iu_out - X_a_iu_in
        df["X_grid_fuel [W]"] = X_tot
        df["X_natural_in [W]"] = net_source_exergy(X_bhe_f_out, X_bhe_f_in)

        if "X_cmp [W]" not in df.columns:
            return df

        is_heating = df["mode"] == "heating"
        is_cooling = df["mode"] == "cooling"

        # 6a. Compressor
        df["X_in_cmp [W]"] = df["X_cmp [W]"] + df["X_ref_cmp_in [W]"]
        df["X_out_cmp [W]"] = df["X_ref_cmp_out [W]"]
        df["Xc_cmp [W]"] = df["X_in_cmp [W]"] - df["X_out_cmp [W]"]

        # 6b. Expansion valve
        df["X_in_exp [W]"] = df["X_ref_exp_in [W]"]
        df["X_out_exp [W]"] = df["X_ref_exp_out [W]"]
        df["Xc_exp [W]"] = df["X_in_exp [W]"] - df["X_out_exp [W]"]

        # 6c. Indoor Unit HX (mode-aware)
        X_in_iu_hx = pd.Series(0.0, index=df.index)
        X_out_iu_hx = pd.Series(0.0, index=df.index)
        # Heating: IU = condenser
        X_in_iu_hx[is_heating] = df.loc[is_heating, "X_ref_cmp_out [W]"] + X_a_iu_in[is_heating]
        X_out_iu_hx[is_heating] = df.loc[is_heating, "X_ref_exp_in [W]"] + X_a_iu_mid[is_heating]
        # Cooling: IU = evaporator
        X_in_iu_hx[is_cooling] = df.loc[is_cooling, "X_ref_exp_out [W]"] + X_a_iu_in[is_cooling]
        X_out_iu_hx[is_cooling] = df.loc[is_cooling, "X_ref_cmp_in [W]"] + X_a_iu_mid[is_cooling]
        df["X_in_iu_hx [W]"] = X_in_iu_hx
        df["X_out_iu_hx [W]"] = X_out_iu_hx
        df["Xc_iu_hx [W]"] = X_in_iu_hx - X_out_iu_hx

        # 6d. BHE HX (mode-aware)
        X_in_bhe_hx = pd.Series(0.0, index=df.index)
        X_out_bhe_hx = pd.Series(0.0, index=df.index)
        # Heating: BHE = evaporator → ref(exp_out→cmp_in), fluid(evap_in→bhe_f_in)
        X_in_bhe_hx[is_heating] = df.loc[is_heating, "X_ref_exp_out [W]"] + X_evap_in[is_heating]
        X_out_bhe_hx[is_heating] = df.loc[is_heating, "X_ref_cmp_in [W]"] + X_bhe_f_in[is_heating]
        # Cooling: BHE = condenser → ref(cmp_out→exp_in), fluid(evap_in→bhe_f_in)
        X_in_bhe_hx[is_cooling] = df.loc[is_cooling, "X_ref_cmp_out [W]"] + X_evap_in[is_cooling]
        X_out_bhe_hx[is_cooling] = df.loc[is_cooling, "X_ref_exp_in [W]"] + X_bhe_f_in[is_cooling]
        df["X_in_bhe_hx [W]"] = X_in_bhe_hx
        df["X_out_bhe_hx [W]"] = X_out_bhe_hx
        df["Xc_bhe_hx [W]"] = X_in_bhe_hx - X_out_bhe_hx

        # 6e. Pump
        df["X_in_pmp [W]"] = df["X_pmp [W]"].fillna(0) + X_bhe_f_out
        df["X_out_pmp [W]"] = X_evap_in
        df["Xc_pmp [W]"] = df["X_in_pmp [W]"] - df["X_out_pmp [W]"]

        # 6f. Indoor fan
        df["X_in_iu_fan [W]"] = df["X_iu_fan [W]"].fillna(0) + X_a_iu_mid
        df["X_out_iu_fan [W]"] = X_a_iu_out
        df["Xc_iu_fan [W]"] = df["X_in_iu_fan [W]"] - df["X_out_iu_fan [W]"]

        # ── 7. Efficiencies ──
        df["X_eff_cmp [-]"] = 1 - df["Xc_cmp [W]"] / df["X_in_cmp [W]"].replace(0, np.nan)
        df["X_eff_exp [-]"] = 1 - df["Xc_exp [W]"] / df["X_in_exp [W]"].replace(0, np.nan)
        df["X_eff_iu_hx [-]"] = 1 - df["Xc_iu_hx [W]"] / df["X_in_iu_hx [W]"].replace(0, np.nan)
        df["X_eff_bhe_hx [-]"] = 1 - df["Xc_bhe_hx [W]"] / df["X_in_bhe_hx [W]"].replace(0, np.nan)
        df["X_eff_pmp [-]"] = 1 - df["Xc_pmp [W]"] / df["X_in_pmp [W]"].replace(0, np.nan)
        df["X_eff_iu_fan [-]"] = 1 - df["Xc_iu_fan [W]"] / df["X_in_iu_fan [W]"].replace(0, np.nan)

        return df

    # =============================================================
    # Standard-condition check
    # =============================================================

    def operating_range(self, conditions: Iterable[StandardCondition] | None = None) -> pd.DataFrame:
        """Solve standard rating conditions and tabulate whether the heat pump runs at each.

        Call this before a simulation to solve the cycle at each condition.
        Each row shows whether the compressor runs and meets the request,
        delivers a reduced duty or stays off. It includes ``failure_reason``,
        ``cop_sys [-]`` and a description of the limit. No
        :class:`~tmhp.OperatingLimitWarning` is issued and the model is not
        changed.

        The model has no argument for the brine entering it: a condition is
        solved on a shallow copy whose borefield-outlet fluid
        (``T_bhe_f_out``) is at the condition's brine temperature. With
        ground-flow control the source is solved from the borehole wall and
        no brine temperature can be imposed, so the call raises
        ``ValueError``.

        Parameters
        ----------
        conditions : iterable of StandardCondition, optional
            Conditions to solve; :data:`tmhp.standard_conditions.BRINE_TO_AIR`
            (B0/20 and B25/27 at the nameplate duty) when omitted.

        Returns
        -------
        pd.DataFrame
            Columns :data:`tmhp.standard_conditions.COLUMNS`; see
            :func:`tmhp.standard_conditions.operating_range`.
        """
        return _operating_range(self, "brine_to_air", conditions)
