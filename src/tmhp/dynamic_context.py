"""Shared dynamic simulation context and control helpers.

Provides reusable dataclasses and pure functions that form the
backbone of time-stepping heat-pump simulations.  Extracted from
``AirSourceHeatPumpBoiler`` so that ``GroundSourceHeatPumpBoiler``
and future models can share the same infrastructure.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol, runtime_checkable

from ._capacity_binding import BINDING_CONDENSING, DISCHARGE_TEMP_ABOVE_MAX, PR_ABOVE_MAX, SOURCE_FLUID_FREEZING
from ._deprecated_arguments import _stacklevel_outside_package
from ._operating_stop import (
    FOUND_REASONS,
    SEARCHED_REASONS,
    STOP_GRID_PER_K,
    STOP_REASON_OF_LIMIT,
    OperatingStop,
    cools_short_of,
    extrapolated_stop,
    limit_behind,
)
from .constants import c_w, rho_w

if TYPE_CHECKING:
    pass

__all__ = [
    "ControlState",
    "CycleSolveOutcome",
    "DutyLimit",
    "DUTY_MATCH_RTOL",
    "DynamicState",
    "InStepRun",
    "EVENT_TIME_TOL_S",
    "StepContext",
    "TEMPERATURE_TOL_K",
    "bound_tolerance",
    "Subsystem",
    "SubsystemExergy",
    "SUBSYSTEM_METHODS",
    "SUBSYSTEM_STATE_KEY",
    "check_hp_schedule_active",
    "collect_subsystem_state",
    "delivered_tank_heat",
    "determine_heat_source_on_off",
    "determine_tank_refill_flow",
    "in_step_stop_reason",
    "resolve_step_operation",
    "scale_running_rates",
    "simulate_thermostat_step",
    "step_hp_result",
    "REDUCED_DUTY_FRACTION_KEY",
    "REDUCED_DUTY_WITHHELD_KEY",
    "STOP_BOILING_LIMIT",
    "STOP_CONDENSING_LIMIT",
    "STOP_DISCHARGE_LIMIT",
    "STOP_PRESSURE_RATIO_LIMIT",
    "T_WATER_BOIL_C",
    "TANK_LEVEL_MIN",
    "TankStepFlows",
    "limit_tank_flows",
    "merge_running_rows",
    "tank_free_heat_rate",
    "tank_mass_energy_residual",
    "tank_step_flows",
    "unphysical_cycle_detail",
    "warn_if_tank_boiling",
]


# ------------------------------------------------------------------
# Per-timestep immutable context
# ------------------------------------------------------------------


@dataclass
class StepContext:
    """Per-timestep immutable context (time, environment, demand).

    Attributes
    ----------
    n : int
        Current step index.
    current_time_s : float
        Elapsed simulation time [s].
    current_hour : float
        Elapsed simulation time [h].
    hour_of_day : float
        Hour within the current day (0–24, repeating).
    T0 : float
        Dead-state / outdoor-air temperature [°C].
    T0_K : float
        Dead-state temperature [K].
    activation_flags : dict[str, bool]
        Per-subsystem schedule activation flags for this step.
        e.g. ``{"stc": True}`` when the STC preheat window is active.
        An empty dict means no subsystem has a schedule constraint.
    T_tank_w_K : float
        Current tank water temperature [K].
    tank_level : float
        Fractional tank fill level (0–1).
    dV_mix_w_out : float
        Service water draw-off flow rate [m³/s].
    I_DN : float
        Direct-normal irradiance on collector plane [W/m²].
    I_dH : float
        Diffuse-horizontal irradiance [W/m²].
    T_sup_w_K : float
        Mains water supply temperature [K].
    """

    n: int
    current_time_s: float
    current_hour: float
    hour_of_day: float
    T0: float
    T0_K: float
    activation_flags: dict  # dict[str, bool] — subsystem schedule keys e.g. {"stc": True}
    T_tank_w_K: float
    tank_level: float
    dV_mix_w_out: float
    I_DN: float = 0.0
    I_dH: float = 0.0
    T_sup_w_K: float = 288.15  # Mains supply water [K]


# ------------------------------------------------------------------
# Control decisions produced by Phase-A helpers
# ------------------------------------------------------------------


@dataclass
class ControlState:
    """Heat-source control decisions for one timestep.

    Model-agnostic container: any boiler model populates
    these fields in its Phase-A helper.  Subsystem states
    are managed separately via ``sub_states: dict[str, dict]``.

    Attributes
    ----------
    is_on : bool
        Whether the heat source is running.
    Q_heat_source : float
        Net heat delivered to the tank from the heat
        source [W].
    dV_tank_w_in_ctrl : float | None
        Refill flow rate [m³/s].  ``None`` = always-full
        sentinel (inflow resolved inside residual).
    result : dict
        Full result dictionary from the model's
        ``_calc_state``.  Contents are model-specific.
    """

    is_on: bool
    Q_heat_source: float
    dV_tank_w_in_ctrl: float | None
    result: dict = field(default_factory=dict)


# ------------------------------------------------------------------
# Carried state for a re-entrant single-timestep advance (step())
# ------------------------------------------------------------------


@dataclass
class DynamicState:
    """Carried state threaded across ``step()`` calls.

    This is exactly the state that ``analyze_dynamic`` used to hold in
    loop-locals (``T_tank_w_K``, ``tank_level``, ``is_refilling``,
    ``hp_is_on_prev``) plus the one cross-step coupling that previously lived
    as a ``self.dV_tank_w_out`` side-effect (``dV_tank_w_out_prev`` here).

    ``step()`` returns a fresh ``DynamicState`` each call and reads none of
    these from ``self``, so a model can be advanced one timestep at a time by
    an external co-simulation master (FMI/EnergyPlus) and re-run independently.

    Attributes
    ----------
    T_tank_w_K : float
        Tank water temperature carried into the next step [K].
    tank_level : float
        Fractional tank fill level (0–1).
    is_refilling : bool
        Refill hysteresis latch.
    hp_is_on_prev : bool
        Call for heat at the end of the previous step (cycling hysteresis).
        A step whose cycle could not be solved keeps the call, so the next
        step retries instead of waiting for the tank to reach its lower bound.
    dV_tank_w_out_prev : float
        Previous step's tank draw-off flow [m³/s]; consumed by the next
        step's refill decision.
    hp_running_prev : bool
        Whether the compressor was running at the end of the previous step.
        Differs from ``hp_is_on_prev`` when the call stands but the cycle
        could not be solved, or a minimum on/off time holds the compressor.
    hp_phase_age_s : float
        Time the compressor has been in its current running state (on or
        off) at the end of the previous step [s]; ``inf`` at the start of a
        run. Read by the minimum on/off time rules.
    hp_held_prev : bool
        Whether the compressor was holding the tank at a cut-out at the end
        of the previous step. Where the source is colder now and the cut-out
        with it, the hold goes on from the lower one: not another start.
    operating_stop_hint : tuple, optional
        Where the search for the tank temperature an operating limit ends a run
        at starts: what it found last. It saves cycle solves. ``None``, as at
        the start of a run, starts without one.
    subsystem_state : dict[str, dict]
        State the subsystems carry from one step to the next, keyed by
        subsystem name (e.g. ``{"stc": {"pump_on": True, ...}}`` for the
        collector-loop controller: pump latch, storage-limit hold,
        stagnation lock-out). Empty at the start of a run. Each value is a
        plain dict of bools and numbers, replaced (never mutated) every
        step, so a ``DynamicState`` can be kept, copied or pickled and a step
        re-run from it gives the same result. See :class:`Subsystem` for how
        a subsystem reads and writes its entry.
    """

    T_tank_w_K: float
    tank_level: float
    is_refilling: bool
    hp_is_on_prev: bool
    dV_tank_w_out_prev: float
    hp_running_prev: bool = False
    hp_phase_age_s: float = math.inf
    subsystem_state: dict = field(default_factory=dict)  # dict[str, dict]
    hp_held_prev: bool = False
    operating_stop_hint: tuple | None = None


# ------------------------------------------------------------------
# Subsystem exergy result (AND type, immutable)
# ------------------------------------------------------------------


@dataclass(frozen=True)
class SubsystemExergy:
    """Subsystem-specific exergy calculation results.

    Each subsystem's ``calc_exergy()`` returns this object
    so that the host boiler can merge subsystem columns into
    the result DataFrame and adjust system-level totals.

    Attributes
    ----------
    columns : dict[str, pd.Series]
        Exergy columns to append (key = column name).
    X_tot_add : pd.Series | float
        Additive contribution to system total exergy input
        ``X_tot [W]`` (e.g. pump electricity).
    X_in_tank_add : pd.Series | float
        Additive exergy entering the tank boundary
        (e.g. heated return water in ``tank_circuit``).
    X_out_tank_add : pd.Series | float
        Additive exergy leaving the tank boundary
        (e.g. water drawn to STC in ``tank_circuit``).
    """

    columns: dict  # dict[str, pd.Series]
    X_tot_add: object = 0.0  # pd.Series | float
    X_in_tank_add: object = 0.0  # pd.Series | float
    X_out_tank_add: object = 0.0  # pd.Series | float


# ------------------------------------------------------------------
# Subsystem Protocol
# ------------------------------------------------------------------


#: Key under which a subsystem's step dict carries its next-step state.
SUBSYSTEM_STATE_KEY: str = "carried_state"


def collect_subsystem_state(previous: Mapping[str, dict], sub_states: Mapping[str, Any]) -> dict[str, dict]:
    """Next ``DynamicState.subsystem_state`` from this step's subsystem dicts.

    Each subsystem whose step dict has a :data:`SUBSYSTEM_STATE_KEY` entry
    contributes a copy of it; a subsystem that reported none keeps its
    previous entry. A new dict is returned and ``previous`` is not modified,
    so the state a step was given can be stepped from again.
    """
    carried: dict[str, dict] = {name: dict(value) for name, value in previous.items()}
    for name, step_state in sub_states.items():
        if isinstance(step_state, Mapping) and step_state.get(SUBSYSTEM_STATE_KEY) is not None:
            carried[name] = dict(step_state[SUBSYSTEM_STATE_KEY])
    return carried


#: The methods a subsystem given to a boiler's ``stc``, ``pv`` or ``uv`` argument must have (:class:`Subsystem`).
SUBSYSTEM_METHODS: tuple[str, ...] = ("step", "assemble_results")


@runtime_checkable
class Subsystem(Protocol):
    """What a subsystem given to a heat-pump boiler's ``stc``, ``pv`` or ``uv`` argument must provide.

    :class:`~tmhp.AirSourceHeatPumpBoiler`, :class:`~tmhp.GroundSourceHeatPumpBoiler` and
    :class:`~tmhp.WaterSourceHeatPumpBoiler` couple a subsystem to the tank the same way: they accept any object
    with the two methods below and step it in every step of a dynamic run, and they refuse at construction
    (``TypeError``), naming the method, an object that lacks either (one inherited unimplemented from this class
    counts as lacking), whose method is asynchronous or a generator, or whose method's signature does not take
    the four positional arguments a step passes. A method whose signature cannot be read (a builtin) is not checked. A
    :class:`~tmhp.subsystems.SolarThermalCollector` and a :class:`~tmhp.subsystems.PhotovoltaicSystem` are physics
    engines without these methods: the solar and battery variants (``ASHPB_STC_*``, ``GSHPB_STC_*``,
    ``*_PV_ESS``) couple them in their own way. A :class:`~tmhp.subsystems.UVLamp` follows this protocol.

    In each step the model calls ``step()`` once, before it solves the tank temperature, then solves the tank
    with the heat that ``step()`` returned held over the step, and then calls ``assemble_results()`` with the
    solved temperature. The subsystems are taken in the order ``stc``, ``pv``, ``uv``.

    Heat and electricity
    --------------------
    The dict ``step()`` returns gives, in watts averaged over the step:

    - ``"E_subsystem"``: the electric power the subsystem draws, at least 0. The tank balance counts it as heat
      into the tank water.
    - ``"Q_contribution"``: any other heat into the tank water, positive when it heats the tank. A subsystem
      whose electricity does not all end up in the tank gives the part that leaves as a negative
      ``Q_contribution``, as :class:`~tmhp.subsystems.UVLamp` does.
    - ``"T_tank_w_in_override_K"``: the temperature [K] of the mains water entering the tank where the
      subsystem changes it (a preheater), else ``None``. The first subsystem that gives one sets it.

    ``E_subsystem`` is not added to ``E_tot [W]``. When the model has a ``uv`` subsystem, ``E_tot`` adds the
    row's ``E_uv [W]``, the column a :class:`~tmhp.subsystems.UVLamp` reports from its ``assemble_results()``;
    without a ``uv`` subsystem no subsystem power joins ``E_tot``. A base
    boiler routes no generated electricity: a photovoltaic system that supplies the heat pump is the PV + ESS
    variants' (:class:`~tmhp.ashpb_pv_ess.ASHPB_PV_ESS`, :class:`~tmhp.gshpb_pv_ess.GSHPB_PV_ESS`).

    What a step gives the subsystem
    -------------------------------
    ``ctx`` is the step's :class:`StepContext`. In ``analyze_dynamic`` its irradiance ``I_DN`` and ``I_dH`` are
    the schedules when the model has an ``stc`` or a ``pv``, and 0 otherwise; ASHPB's ``step()`` passes the
    irradiance of its inputs as given (0 where they have none). ``ctx.activation_flags["stc"]`` is
    ``stc.is_preheat_on(ctx.hour_of_day)`` when the ``stc`` subsystem has that method; ``activation_flags`` is
    empty otherwise.

    Carried state
    -------------
    A base boiler hands a subsystem no state from the previous step. Memory
    between steps (a controller latch, a lock-out) is kept by the hooks of a
    host class, as the solar variants keep their collector loop's; it does
    not live on the subsystem's instance: it is part of the run and travels
    in ``DynamicState.subsystem_state[name]``.

    - *Read*: during a step the host model holds the previous step's states
      in ``host._subsystem_state_in`` (``{}`` at the start of a run); the
      subsystem's entry is ``host._subsystem_state_in.get(name, {})``. It
      must not be modified. The host's hooks (``_run_subsystems``,
      ``_augment_results``) read it there; a subsystem object stepped
      through this protocol has no reference to its host, so the hook that
      calls it hands the entry over.
    - *Write*: the subsystem puts its next state, a new plain dict, under
      :data:`SUBSYSTEM_STATE_KEY` (``"carried_state"``) of the dict its
      ``step()`` returned, at the latest in ``assemble_results()`` (the
      state may depend on the solved tank temperature). The host gathers
      these with :func:`collect_subsystem_state`.

    A ``step()``-driven host (ASHPB and its variants) threads the states
    through the ``DynamicState`` it returns; the GSHPB solar variants, which
    only offer ``analyze_dynamic``, keep them for the run and clear them when
    a run starts. Either way a second run with the same inputs starts from
    empty state. The base GSHPB and WSHPB gather no state.

    Exergy
    ------
    A subsystem may also have ``calc_exergy(df, T0_K)``, returning a :class:`SubsystemExergy` or ``None``; the
    model calls it after the run when the subsystem has it, and adds its columns and terms to the exergy
    balance.
    """

    def step(
        self,
        ctx: StepContext,
        ctrl: ControlState,
        dt: float,
        T_tank_w_in_K: float,
    ) -> dict:
        """The subsystem's heat and electricity for this step.

        Parameters
        ----------
        ctx : StepContext
            Current-step immutable context.
        ctrl : ControlState
            Heat-source control decisions.
        dt : float
            Time-step size [s].
        T_tank_w_in_K : float
            Mains water temperature [K].

        Returns
        -------
        dict
            At least ``"E_subsystem"``, ``"Q_contribution"`` and ``"T_tank_w_in_override_K"``, as the class
            docstring says, and any other entries ``assemble_results()`` needs.
        """
        ...

    def assemble_results(
        self,
        ctx: StepContext,
        ctrl: ControlState,
        step_state: dict,
        T_solved_K: float,
    ) -> dict:
        """The subsystem's columns of the step's result row.

        Parameters
        ----------
        ctx : StepContext
            Current-step immutable context.
        ctrl : ControlState
            HP control decisions.
        step_state : dict
            Dict returned by ``step()``.
        T_solved_K : float
            Solved tank temperature [K].

        Returns
        -------
        dict
            Result entries (``"name [unit]": value``) added to the row.
        """
        ...


# ------------------------------------------------------------------
# Pure helper functions
# ------------------------------------------------------------------


def check_hp_schedule_active(
    hour: float,
    hp_on_schedule: list[tuple[float, float]],
) -> bool:
    """Check whether current hour falls within HP operating schedule.

    Parameters
    ----------
    hour : float
        Current time of day [h] (0.0–24.0).
    hp_on_schedule : list of tuple
        List of ``(start_hour, end_hour)`` operating windows.

    Returns
    -------
    bool
    """
    return any(start_hour <= hour < end_hour for start_hour, end_hour in hp_on_schedule)


#: Temperature width [K] within which the tank counts as *at* a thermostat
#: bound. The tank temperature at a step boundary comes from an implicit
#: root solve, so a tank that ends a step on a bound lands a few 1e-9 K on
#: either side of it depending on the platform's floating-point path. An
#: exact comparison then turns the next step's call -- and with it
#: ``hp_is_on`` and ``hp_starts [-]`` -- on or off by machine. 1e-6 K is far
#: above that noise and far below anything a thermostat resolves.
TEMPERATURE_TOL_K: float = 1e-6

#: Time width [s] within which a switching event counts as at the step end
#: (it then happens at the start of the next step). Event times carry the
#: same root-solve noise (~1e-10 s for a 15 kW / 151 L tank per 1e-9 K), and
#: without this width a stop or start right at a step boundary would be
#: counted in one step or the next by platform.
EVENT_TIME_TOL_S: float = 1e-6


def bound_tolerance(T_lower: float, T_upper: float) -> float:
    """Width [K] for the bound comparisons of a ``[T_lower, T_upper]`` band.

    ``TEMPERATURE_TOL_K``, but at most a quarter of the band, so the "at the
    lower bound" and "at the upper bound" tests never overlap: with an
    overlap the lower test, checked first, would keep the call on at the
    upper bound and the compressor would run past it. A degenerate band
    (``T_lower >= T_upper``) gets no width (exact comparisons).
    """
    return min(TEMPERATURE_TOL_K, max(0.0, 0.25 * (T_upper - T_lower)))


def determine_heat_source_on_off(
    T_tank_w_C: float,
    T_lower: float,
    T_upper: float,
    is_on_prev: bool,
    hour_of_day: float,
    on_schedule: list[tuple[float, float]],
) -> bool:
    """Hysteresis-based heat-source on/off decision.

    Parameters
    ----------
    T_tank_w_C : float
        Current tank water temperature [°C].
    T_lower : float
        Lower hysteresis bound [°C].
    T_upper : float
        Upper hysteresis bound [°C].
    is_on_prev : bool
        Heat-source state at the previous timestep.
    hour_of_day : float
        Hour within the day (0–24).
    on_schedule : list[tuple[float, float]]
        Active operating windows ``(start_h, end_h)``.

    Returns
    -------
    bool
        Whether the heat source should run this timestep.
    """
    # Bounds compared with a width (bound_tolerance): a tank that ended the
    # previous step on a bound is at it, whatever the root solve's last digits.
    tol = bound_tolerance(T_lower, T_upper)
    if T_tank_w_C <= T_lower + tol:
        is_on: bool = True
    elif T_tank_w_C >= T_upper - tol:
        is_on = False
    else:
        is_on = is_on_prev

    return is_on and check_hp_schedule_active(
        hour_of_day,
        on_schedule,
    )


# ------------------------------------------------------------------
# Thermostat events inside one communication step
# ------------------------------------------------------------------

T_WATER_BOIL_C: float = 100.0
"""Boiling point of the stored water at atmospheric pressure [°C].

The heat pump never drives a tank past it: the in-step thermostat treats it as
an absolute cut-out on top of the upper set point. Constructors already refuse
set points above 100 °C (:mod:`tmhp._validation`); the cut-out matters when a
minimum on-time holds the compressor past the set point.
"""


@dataclass(frozen=True)
class InStepRun:
    """Compressor operation inside one step, resolved at thermostat events.

    Attributes
    ----------
    runtime_fraction : float
        Fraction of the step the compressor ran (0-1). Heat, power and
        flow rates of a running cycle are multiplied by it to give the
        step-average rates.
    running_start : bool
        Whether the compressor was running at the start of the step.
    running_end : bool
        Whether it was running at the end of the step.
    call_end : bool
        Thermostat call for heat at the end of the step.
    starts : int
        Off-to-on transitions of the compressor inside the step (a start at
        ``t = 0`` counts when it was off at the end of the previous step).
    phase_age_end_s : float
        Time the compressor has been in its end-of-step running state [s].
    T_on_mean_C : float | None
        Run-time-weighted mean tank temperature while the compressor ran
        [°C]; ``None`` if it did not run.
    T_on_first_C : float | None
        Tank temperature when the compressor first ran in the step (the
        step start if it ran from there) [°C]; ``None`` if it did not run.
    heat_unavailable : bool
        The compressor was to run but had no heat to give (no cycle could
        be solved), so it did not; the call stands for the next step.
    limit_stop : bool
        The cut-out ``T_limit_C`` of :func:`simulate_thermostat_step` stopped
        the compressor, or kept it from starting, while the thermostat (its
        call, or a minimum run time) would have had it run: a protection stop,
        not the thermostat reaching its upper bound.
    reduced_fraction : float
        Fraction of the step the compressor ran on the duty limit, below the
        duty it runs at otherwise (0 without a ``duty_limit``); part of
        ``runtime_fraction``.
    T_reduced_mean_C : float | None
        Run-time-weighted mean tank temperature of that stretch [°C]: the
        limit's duty at it is the stretch's mean duty. ``None`` without one.
    T_full_mean_C : float | None
        Run-time-weighted mean tank temperature of the rest of the run, at
        the full duty [°C]; set only with a ``duty_limit``.
    limit_stop_C : float | None
        The tank cut-out that stopped a run resolved with a ``duty_limit``
        [°C]: the lower of the boiling point and the tank temperature at which
        the limit leaves the smallest continuous duty, which the caller does
        not know before the step is resolved (:func:`in_step_stop_reason`
        names the stop from it). ``None`` without a ``limit_stop``, and for a
        run resolved with the cut-out the caller gave (``T_limit_C``), who
        names it. It labels the run and is not part of comparing two runs.
    reduced_withheld : bool
        Reduced-duty charging was withheld in this step
        (:func:`resolve_step_operation`): it was resolved without the duty
        limit, exactly as for a compressor that stops at the cut-out, and that
        cut-out, below the boiling point, acted in it -- the compressor
        stopped, or stayed off, where it would otherwise have charged on. A
        stop at the boiling point is not marked. Like
        ``limit_stop_C`` it labels the run and is not part of comparing two.
    limit_met : bool
        The tank was at or above the cut-out ``T_limit_C`` while the
        compressor ran or was called, so where the cut-out is has a part in
        this run. ``False``: every higher cut-out gives the same run, to the
        last digit (:func:`resolve_step_operation` rests on it). Set by the
        events without a ``duty_limit``; it labels the run and is not part of
        comparing two.
    T_on_min_C, T_on_max_C : float | None
        Coldest and hottest tank temperature while the compressor ran [°C];
        ``None`` if it did not run. They label the run and are not part of
        comparing two.
    limit_stop_reason : str | None
        ``hp_stop_reason`` of a run that ended where an operating limit
        refuses every duty (:mod:`tmhp._operating_stop`); ``None`` where the
        cut-out is the condensing limit's or the boiling point, which
        :func:`in_step_stop_reason` names. It labels the run and is not part
        of comparing two.
    held : bool
        The step ended with the compressor holding the tank at the cut-out of
        its ``duty_limit``. It labels the run and is not part of comparing two.
    """

    runtime_fraction: float
    running_start: bool
    running_end: bool
    call_end: bool
    starts: int
    phase_age_end_s: float
    T_on_mean_C: float | None
    heat_unavailable: bool
    T_on_first_C: float | None = None
    limit_stop: bool = False
    reduced_fraction: float = 0.0
    T_reduced_mean_C: float | None = None
    T_full_mean_C: float | None = None
    limit_stop_C: float | None = field(default=None, compare=False)
    reduced_withheld: bool = field(default=False, compare=False)
    limit_met: bool = field(default=False, compare=False)
    T_on_min_C: float | None = field(default=None, compare=False)
    T_on_max_C: float | None = field(default=None, compare=False)
    limit_stop_reason: str | None = field(default=None, compare=False)
    held: bool = field(default=False, compare=False)


@dataclass(frozen=True)
class DutyLimit:
    """Largest duty a running compressor gives a mixed tank on an operating limit.

    ``K * (T_zero_C - T)`` [W] at tank temperature ``T`` [°C]: a limit on the
    condensing temperature of a compressor whose tank heat exchanger needs an
    approach proportional to the duty (``T_zero_C``: the tank temperature at
    which the limit leaves no duty; ``K`` [W/K]: the heat the exchanger
    carries per kelvin of approach). ``Q_min`` [W] is the smallest duty the
    compressor runs at continuously: where the limit leaves less
    (:attr:`stop_C`) it stops.
    """

    T_zero_C: float
    K: float
    Q_min: float = 0.0

    def duty(self, T_C: float) -> float:
        """Duty the limit allows at tank temperature ``T_C`` [W].

        ``K (T_zero_C - T_C)``, and at or below :attr:`stop_C` never less than
        ``Q_min``. That is the line's own value there; the bound only keeps
        the last digits from saying otherwise (``stop_C`` is
        ``T_zero_C - Q_min / K`` in floating point, and the line computed back
        from it falls a few 1e-11 W short of ``Q_min`` for most numbers), so
        that a compressor on the limit is never resolved below its smallest
        continuous duty.
        """
        on_line = self.K * (self.T_zero_C - T_C)
        return on_line if self.stop_C < T_C else max(on_line, self.Q_min)

    def knee_C(self, Q_on: float) -> float:
        """Tank temperature above which the limit allows less than ``Q_on`` [°C]."""
        return self.T_zero_C - Q_on / self.K

    @property
    def stop_C(self) -> float:
        """Tank temperature at which the limit allows no more than ``Q_min`` [°C]."""
        return self.T_zero_C - self.Q_min / self.K


def tank_free_heat_rate(
    residual,
    T_K: float,
    *,
    T_start_K: float,
    C_curr: float,
    C_next: float,
    C_tank: float,
    dt: float,
    Q_heat_source: float,
) -> float:
    """Tank heat rate at ``T_K`` from everything but the heat source [W].

    Inverts the implicit energy residual every boiler uses,
    ``r(T) = [C_next·T - C_curr·T_start - dt·(Q_heat_source + P(T))] / C_tank``,
    for ``P(T)``: draw-off enthalpy, envelope loss and subsystem heat (a
    subsystem residual that re-evaluates its physics at ``T`` is included).
    With ``C_next = C_curr`` it returns the temperature-form rate
    ``P(T) - (C_next_true - C_curr)·T/dt`` that drives ``C_curr·dT/dt``
    (see :func:`resolve_step_operation`).
    """
    r = float(residual(T_K))
    return (C_next * T_K - C_curr * T_start_K - C_tank * r) / dt - Q_heat_source


def _time_to_reach(T0: float, X: float, rate_const: float, slope: float, C: float) -> float:
    """Time for ``C·dT/dt = rate_const + slope·T`` to carry ``T0`` to ``X`` (``inf`` if never)."""
    if X == T0:
        return 0.0
    g0 = rate_const + slope * T0  # C·dT/dt at T0
    if g0 == 0.0 or (X - T0) * g0 <= 0.0:
        return math.inf  # at rest, or moving away from X
    if slope == 0.0:
        return C * (X - T0) / g0
    # T(t) = T0 + (g0/slope)·expm1(slope·t/C)  =>  t = C/slope · log1p(slope·(X-T0)/g0)
    arg = slope * (X - T0) / g0
    if arg <= -1.0:
        return math.inf  # X lies beyond the equilibrium temperature
    t = C / slope * math.log1p(arg)
    return t if t >= 0.0 else math.inf


def _advance(T0: float, t: float, rate_const: float, slope: float, C: float) -> float:
    """``T(t)`` for ``C·dT/dt = rate_const + slope·T`` from ``T0``."""
    g0 = rate_const + slope * T0
    if slope == 0.0:
        return T0 + t * g0 / C
    # A positive slope (heat gain growing with temperature) diverges; cap the
    # exponent so a degenerate tank (near-zero capacity) cannot overflow.
    return T0 + g0 / slope * math.expm1(min(slope * t / C, 700.0))


def simulate_thermostat_step(
    *,
    T_start_C: float,
    call_start: bool,
    running_prev: bool,
    phase_age_s: float,
    scheduled: bool,
    T_lower: float,
    T_upper: float,
    dt: float,
    C: float,
    free_heat: tuple[tuple[float, float], tuple[float, float]],
    Q_on: float,
    min_on_time_s: float = 0.0,
    min_off_time_s: float = 0.0,
    T_limit_C: float = T_WATER_BOIL_C,
    run_limit_s: float = math.inf,
    Q_hold: float = 0.0,
    duty_limit: DutyLimit | None = None,
    closing_heat: Callable[[float], float] | None = None,
    close_every_hold: bool = False,
) -> InStepRun:
    """Resolve the on/off thermostat inside one step at its switching events.

    The tank is one fully mixed node, ``C·dT/dt = s(t)·Q_on + P(T)``, where
    ``s`` is the compressor state and ``P`` the heat rate from everything else
    (draw-off, envelope loss, subsystems), taken as the straight line through
    the two ``(T [°C], P [W])`` points in ``free_heat``. Between events the
    temperature follows the exact solution of that linear equation; events
    are the tank reaching the lower bound (call on), the upper bound or
    ``T_limit_C`` (call off), and a minimum on/off time running out. The
    compressor delivers the constant condenser heat ``Q_on`` [W] while it
    runs; ``Q_on <= 0`` means no cycle exists, and a compressor asked to run
    then stays off (``heat_unavailable``).

    Parameters
    ----------
    T_start_C : float
        Tank temperature at the start of the step [°C].
    call_start : bool
        Thermostat call at the start of the step (hysteresis and schedule
        applied, as :func:`determine_heat_source_on_off` gives it).
    running_prev, phase_age_s : bool, float
        Compressor state at the end of the previous step and how long it had
        been in it [s].
    scheduled : bool
        Whether the operating schedule allows the heat pump in this step.
    T_lower, T_upper : float
        Hysteresis bounds [°C].
    dt : float
        Step length [s].
    C : float
        Tank heat capacity [J/K].
    min_on_time_s, min_off_time_s : float
        Minimum compressor run and rest times [s]. A minimum run holds the
        compressor past the upper bound (up to ``T_limit_C``); a minimum rest
        delays a start the call asks for.
    T_limit_C : float
        Tank cut-out [°C], for a tank whose water is the coil's: it stops a
        running compressor whatever its minimum run time, and above it the
        compressor does not start. The call is the thermostat's (``T_lower``,
        ``T_upper``); the cut-out does not end it. While the call stands at
        the cut-out the compressor holds the tank there: it runs the share of
        the time that balances the tank's free heat at ``T_limit_C`` (cycling
        on its protection, or a variable-speed unit at the duty the limit
        allows) until the call ends or the step does, as one run (one start
        at most). That is the limit of a restart with no differential (start
        as soon as the tank is below the cut-out, stop at it), which the
        fast-cycling limit below would reach after 1000 events; a tank above
        the cut-out cools to it first (an event). The default is the boiling
        point (constructors refuse bounds above 100 °C, so it acts when a
        minimum run time holds the compressor past the upper bound); GSHPB
        and WSHPB pass the tank temperature at which their compressor
        envelope stops them (:func:`tmhp.compressor_envelope.condensing_tank_cutout`),
        so the protection stop happens inside the step, not at a step
        boundary.
    run_limit_s, Q_hold : float
        Cut-out of the water around a multi-node tank's coil, which can be
        hotter than the mean ``T`` this model follows: after ``run_limit_s``
        of running in the step [s] (the time the boiler found the coil's
        water to reach its envelope stop; 0: already there; ``inf``: not in
        this step) the compressor stops, and while the call stands it holds
        that water there by giving ``Q_hold`` [W] (running ``Q_hold / Q_on``
        of the time; 0: it stays off for the rest of the step).

    duty_limit : DutyLimit | None
        A compressor that reduces its duty on an operating limit instead of
        stopping (an inverter on its condensing limit). Above the tank
        temperature at which the limit allows ``Q_on``
        (:meth:`DutyLimit.knee_C`) the running compressor delivers the
        limit's duty, ``K (T_zero - T)``, so the tank follows
        ``C dT/dt = K (T_zero - T) + P(T)`` -- again a linear equation,
        solved exactly between events; the knee is an event. The tank cut-out
        is then where the limit leaves no more than the smallest continuous
        duty (:attr:`DutyLimit.stop_C`, never above ``T_limit_C``; the knee
        when the floor is not below ``Q_on``). What a compressor stopped there
        does while the call stands depends on its minimum rest time. With one
        (``min_off_time_s > 0``) the stop is a real one: the compressor rests
        for that time while the tank cools, restarts (an event: a counted
        start, the phase age from it) and runs back to the cut-out, so the run
        time, the starts and the timers describe the same compressor. Without
        one it holds the tank there by cycling at the cut-out's duty, which is
        what those rests and restarts tend to as the rest time goes to zero:
        a mean of on/off cycling without a differential, reported as one run
        (one start, ``running_end`` true, ``phase_age_end_s`` counting from
        that start although the compressor was on for ``runtime_fraction`` of
        the time). Either way, a tank that loses more at the cut-out than the
        duty the limit leaves there is not held and not stopped: the
        compressor runs on, and the tank settles below the cut-out where the
        limit's duty is the loss. Above the cut-out the
        compressor never runs, so it never delivers less than ``Q_min`` on the
        limit (a tank within :data:`TEMPERATURE_TOL_K` above the cut-out is at
        it). A called tank above the cut-out cools to it and is held from
        there; the heat of that hold in the step it begins in is the one the
        implicit balance closing the step needs to end at the cut-out
        (``closing_heat``), so that the next step finds the tank at the
        cut-out and the hold is one start (without it the step ended above
        the cut-out, by the loss the warmer tank had on the way, and the next
        step counted a stop and a start). The run reports the stretch on the limit
        separately (``reduced_fraction``, ``T_reduced_mean_C``,
        ``T_full_mean_C``): the mean duty of the stretch is the limit's duty at
        its mean temperature, exactly, whatever the step. Mixed tanks only:
        not combined with ``run_limit_s`` / ``Q_hold``. ``None``: the
        compressor delivers ``Q_on`` whenever it runs.
    closing_heat : Callable[[float], float] | None
        With a ``duty_limit`` only: the heat [J] the compressor has to give
        in this step for the balance the caller closes the step with to end
        at a tank temperature [°C] (negative: without any heat the step ends
        above it). It decides whether a tank that cooled to the cut-out in
        this step is held in it, and with how much heat; the caller's own
        balance is asked because it need not be the straight line of
        ``free_heat`` (:func:`resolve_step_operation` passes the boiler's
        implicit tank residual). ``None``: the implicit balance of that line,
        ``dt (-P(T)) - C (T_start - T)``.
    close_every_hold : bool
        With ``closing_heat``: every hold that lasts to the end of the step
        gets the heat that balance needs to end at the cut-out, also one the
        compressor charged up to in the step. The free heat of a long charge
        is not the straight line of ``free_heat`` (a mixing valve draws less
        from a hotter tank), and a tank held by the line's heat ended the
        step off the temperature it was held at.

    A stop or a blocked start either cut-out causes while the thermostat
    would have run sets ``limit_stop`` (with a ``duty_limit`` also
    ``limit_stop_C``, the cut-out the limit gave).

    More than 1000 switching events in one step (a band too narrow for the
    step) are closed by the fast-cycling limit: the tank holds the
    temperature it reached and the compressor runs the fraction of the rest
    of the step that balances the tank there.
    """
    if duty_limit is not None and math.isfinite(Q_on) and Q_on > 0.0:
        if math.isfinite(run_limit_s) or Q_hold != 0.0:
            raise ValueError("duty_limit is the mixed tank's: it is not combined with run_limit_s / Q_hold")
        return _simulate_duty_limited_step(
            T_start_C=T_start_C,
            call_start=call_start,
            running_prev=running_prev,
            phase_age_s=phase_age_s,
            scheduled=scheduled,
            T_lower=T_lower,
            T_upper=T_upper,
            dt=dt,
            C=C,
            free_heat=free_heat,
            Q_on=float(Q_on),
            min_on_time_s=min_on_time_s,
            min_off_time_s=min_off_time_s,
            T_limit_C=T_limit_C,
            duty_limit=duty_limit,
            closing_heat=closing_heat,
            close_every_hold=close_every_hold,
        )
    # The call's upper bound. The cut-out is never below it for a tank
    # whose coil water is the tank (it is the boiling point or the envelope
    # stop the set points are capped at); for a multi-node tank it can be.
    T_hi = T_upper
    # Bound width for this band (never more than a quarter of it).
    tol = bound_tolerance(T_lower, T_hi)
    (T_a, P_a), (T_b, P_b) = free_heat
    slope = (P_b - P_a) / (T_b - T_a) if T_b != T_a else 0.0
    p_const = P_a - slope * T_a
    q_on = float(Q_on) if math.isfinite(Q_on) and Q_on > 0.0 else 0.0
    # Holding heat at the tank cut-out: what balances the free heat there.
    q_hold_tank = max(0.0, -(p_const + slope * T_limit_C)) if math.isfinite(T_limit_C) else 0.0
    # Holding heat at the coil cut-out of a multi-node tank: as given.
    q_hold_coil = float(Q_hold) if math.isfinite(Q_hold) and Q_hold > 0.0 else 0.0
    run_limit = float(run_limit_s) if run_limit_s >= 0.0 else 0.0

    t = 0.0
    tw = T_start_C
    running = bool(running_prev)
    age = float(phase_age_s)
    call = bool(call_start)
    on_time = 0.0
    on_T_integral = 0.0
    starts = 0
    running_start = running
    unavailable = False
    limit_stop = False
    limit_met = False
    holding = False
    q_hold = 0.0
    tw_on_first: float | None = None
    on_range = (math.inf, -math.inf)  # coldest and hottest tank while running

    for n_events in range(1_000_001):
        # --- instantaneous transitions at (t, tw) ---
        # Every comparison with a bound or a minimum time carries
        # TEMPERATURE_TOL_K / EVENT_TIME_TOL_S (see their definitions): the
        # booleans and counts this loop produces must not depend on the last
        # digits of a root solve.
        # At t = 0 this repeats the caller's hysteresis on the start
        # temperature, so a call that disagrees with the bounds cannot run
        # the compressor past them.
        if scheduled:
            if tw <= T_lower + tol:
                call = True
            elif tw >= T_hi - tol:
                call = False
        if not scheduled:
            call = False
        if t >= dt:
            break  # a start at the step end belongs to the next step
        want = call and scheduled
        above_cut = tw > T_limit_C + TEMPERATURE_TOL_K
        at_tank_cut = tw >= T_limit_C - TEMPERATURE_TOL_K and not above_cut
        at_coil_cut = on_time >= run_limit - EVENT_TIME_TOL_S
        at_limit = above_cut or at_tank_cut or at_coil_cut
        limit_met = limit_met or ((running or want) and (above_cut or at_tank_cut))
        # The heat that holds the water where it is cut out (none above the tank cut-out).
        q_hold = 0.0 if above_cut else (q_hold_coil if at_coil_cut else q_hold_tank)
        hold = want and at_limit and q_hold > 0.0 and q_on > 0.0
        # Holding is decided again at every event: the call can end meanwhile.
        holding = False
        if running:
            if hold:
                # The call stands at the cut-out: it holds the water there.
                holding, limit_stop = True, True
            elif not scheduled or at_limit or (not want and age >= min_on_time_s - EVENT_TIME_TOL_S):
                if scheduled and at_limit and (want or age < min_on_time_s - EVENT_TIME_TOL_S):
                    # The cut-out, not the thermostat, stopped it.
                    limit_stop = True
                running, age = False, 0.0
            elif q_on <= 0.0:
                # Running at the end of the previous step but no cycle exists
                # at this step's conditions: the compressor stops.
                running, age, unavailable = False, 0.0, True
        elif want and age >= min_off_time_s - EVENT_TIME_TOL_S and not unavailable:
            if hold:
                running, age, holding, limit_stop = True, 0.0, True, True
                starts += 1
            elif at_limit:
                # Called with the water at (or above) the cut-out and nothing
                # to hold: the compressor stays off; above the tank cut-out it
                # waits for the tank to cool to it (an event below).
                limit_stop = True
            elif q_on > 0.0:
                running, age = True, 0.0
                starts += 1
            else:
                unavailable = True
        if t == 0.0:
            running_start = running

        # --- next event ---
        rem = dt - t
        if holding:
            # Held at the cut-out until the call ends (the tank reaches the
            # upper bound) or the step does. At the tank cut-out the hold
            # balances the free heat, so the tank stays there.
            duty = min(1.0, q_hold / q_on)
            drive = p_const + duty * q_on
            step, target = rem, None
            if tw < T_hi - tol:
                t_hi = _time_to_reach(tw, T_hi, drive, slope, C)
                if t_hi < rem - EVENT_TIME_TOL_S:
                    step, target = t_hi, T_hi
            T_new = target if target is not None else _advance(tw, step, drive, slope, C)
            if tw_on_first is None:
                tw_on_first = tw
            on_time += duty * step
            on_T_integral += duty * step * 0.5 * (tw + T_new)
            on_range = (min(on_range[0], tw, T_new), max(on_range[1], tw, T_new))
            tw = T_new
            age += step
            t = t + step if target is not None else dt
            continue
        if n_events >= 1000 and q_on > 0.0 and scheduled:
            # Fast-cycling limit: hold the tank where it is.
            duty = min(1.0, max(0.0, -(p_const + slope * tw) / q_on))
            on_time += duty * rem
            on_T_integral += duty * rem * tw
            if duty > 0.0:
                on_range = (min(on_range[0], tw), max(on_range[1], tw))
            age = 0.0
            t = dt
            continue
        drive = p_const + (q_on if running else 0.0)
        # (time to the event, threshold it reaches or None)
        events: list[tuple[float, float | None]] = [(rem, None)]
        if running:
            if tw < T_limit_C - TEMPERATURE_TOL_K:
                events.append((_time_to_reach(tw, T_limit_C, drive, slope, C), T_limit_C))
            if on_time < run_limit - EVENT_TIME_TOL_S:
                events.append((run_limit - on_time, None))
            if age < min_on_time_s - EVENT_TIME_TOL_S:
                events.append((min_on_time_s - age, None))
            if want and tw < T_hi - tol:
                events.append((_time_to_reach(tw, T_hi, drive, slope, C), T_hi))
        else:
            if want and not unavailable and age < min_off_time_s - EVENT_TIME_TOL_S:
                events.append((min_off_time_s - age, None))
            if scheduled and not call and tw > T_lower + tol:
                events.append((_time_to_reach(tw, T_lower, drive, slope, C), T_lower))
            if scheduled and call and tw < T_hi - tol:
                events.append((_time_to_reach(tw, T_hi, drive, slope, C), T_hi))
            if want and above_cut:
                # Called above the tank cut-out: the tank cools to it, then holds.
                events.append((_time_to_reach(tw, T_limit_C, drive, slope, C), T_limit_C))
        step, target = min((e for e in events if e[0] >= 0.0), key=lambda e: e[0])
        if step >= rem - EVENT_TIME_TOL_S:
            # An event at the step end belongs to the next step (EVENT_TIME_TOL_S).
            step, target = rem, None
        T_new = _advance(tw, step, drive, slope, C)
        if target is not None and step < rem:
            # Land exactly on the threshold this event reaches so the
            # comparisons above fire once.
            T_new = target
        if running:
            if tw_on_first is None:
                tw_on_first = tw
            on_time += step
            on_T_integral += 0.5 * (tw + T_new) * step
            on_range = (min(on_range[0], tw, T_new), max(on_range[1], tw, T_new))
        tw = T_new
        t = t + step if step < rem else dt
        age += step
    else:  # pragma: no cover - defensive: event loop did not terminate
        raise RuntimeError("in-step thermostat did not settle")

    return InStepRun(
        runtime_fraction=min(1.0, max(0.0, on_time / dt)) if dt > 0 else 0.0,
        running_start=running_start,
        running_end=running,
        call_end=call,
        starts=starts,
        phase_age_end_s=age,
        T_on_mean_C=on_T_integral / on_time if on_time > 0.0 else None,
        heat_unavailable=unavailable,
        T_on_first_C=tw_on_first,
        limit_stop=limit_stop,
        limit_met=limit_met,
        T_on_min_C=on_range[0] if on_time > 0.0 else None,
        T_on_max_C=on_range[1] if on_time > 0.0 else None,
    )


def _temperature_integral(T0: float, T1: float, step: float, rate_const: float, slope: float, C: float) -> float:
    """``∫T dt`` over ``step`` seconds of ``C·dT/dt = rate_const + slope·T`` that took ``T0`` to ``T1``.

    Exact: integrating the equation gives ``C (T1 - T0) = rate_const·step +
    slope·∫T dt``. Where the slope is too small for that difference to carry
    digits (``|slope|·step / C < 1e-6``) the temperature is a straight line to
    the same order and the trapezoid is used.
    """
    if abs(slope) * step < 1e-6 * C:
        return 0.5 * (T0 + T1) * step
    return (C * (T1 - T0) - rate_const * step) / slope


def _simulate_duty_limited_step(
    *,
    T_start_C: float,
    call_start: bool,
    running_prev: bool,
    phase_age_s: float,
    scheduled: bool,
    T_lower: float,
    T_upper: float,
    dt: float,
    C: float,
    free_heat: tuple[tuple[float, float], tuple[float, float]],
    Q_on: float,
    min_on_time_s: float,
    min_off_time_s: float,
    T_limit_C: float,
    duty_limit: DutyLimit,
    closing_heat: Callable[[float], float] | None = None,
    close_every_hold: bool = False,
) -> InStepRun:
    """:func:`simulate_thermostat_step` for a compressor that reduces its duty on ``duty_limit``.

    The event model of the mixed tank with one more piece: above the knee the
    running compressor delivers ``K (T_zero - T)`` instead of ``Q_on``. The
    transitions are those of :func:`simulate_thermostat_step`; the cut-out is
    the limit's stop.

    **A hold the tank cools to.** A called compressor does not run above the
    cut-out: a tank that starts the step above it (a start temperature the
    user gave, a source state whose stop is lower than the last step's, heat
    from a subsystem) cools to it, and from there the compressor holds it.
    The events follow that cooling exactly, with the tank losing heat as its
    temperature at each moment says. The boiler closes the step with another
    balance, the implicit one of its tank solve: ``C (T_end - T_start) = heat +
    dt P(T_end)``, the free heat ``P`` of the whole step taken at the end
    temperature. The two agree for a step that is all hold (the tank is at the
    cut-out throughout). They differ for a step that cools first: a tank that
    loses more while it is warmer has, by the events, lost more than
    ``dt P(T_cut)``, and credited with the heat of the events' hold it would
    end the step above the cut-out by the closing balance (1.3e-4 K for the
    15 kW R32 air-source unit cooling 0.5 K to its stop in a 600 s step). A
    hold has no differential, so the next step would read that as a tank above
    the cut-out -- a stop, the cooling of a moment, and a second start, for a
    compressor that started once. The heat of such a hold is therefore the one
    the closing balance needs for the step to end at the cut-out: the loss at
    the cut-out for the whole step, less the heat the tank gave up cooling to
    it. It is asked of the closing balance itself, ``closing_heat(T_cut)`` --
    the boiler's own tank residual, which need not be this function's straight
    line ``P`` -- and is ``dt (-P(T_cut)) - C (T_start - T_cut)`` when the
    caller gives none. The same number decides whether the compressor starts
    in the step at all, so that the decision and the temperature the next
    step starts from come from one balance: decided by the fitted line, a
    tank whose loss is not a straight line could be left without a start in a
    step its own balance closes below the cut-out, or started in one it
    closes above. And where that balance needs more than the compressor
    gives at the cut-out's duty in what is left of the step (its tank got to
    the cut-out earlier than the events' line says), the compressor does not
    cycle: it runs through what is left, the step closes below the cut-out,
    and the run ends as what that is -- running, since the start the events
    gave it -- so that the next step, which finds a called compressor running
    below its cut-out, charges on along the limit without a stop or a start.
    The on-time is that heat over the duty the limit leaves at the cut-out,
    the duty the events take; the cycle solved for the stretch afterwards may
    deliver up to :data:`DUTY_MATCH_RTOL` less (:func:`_resolve_duty_limited`:
    a cycle that has less keeps its own rates, and no run time is changed to
    make up for it, as for every stretch on the limit). Such a hold is short
    of its heat by that fraction and its step closes that much below the
    cut-out -- 3.6 of 4010 J and 6e-6 K in the case tested -- which is the side
    on which the next step charges on without a stop or a start.
    Such a step, like every step in which a called tank waits above the
    cut-out, has ``limit_stop`` set: the flag says the cut-out acted in the
    step -- it kept the compressor from starting while the tank cooled -- not
    that the run which followed ended in a stop.
    The run itself is reported as the events have it, at the cut-out and at
    the duty the limit leaves there: its cycle is solved, and checked, at that
    point, not at the temperatures between it and where the closing balance
    ends the step (0.08 K lower in the case tested, where the limit would
    leave 4 % more duty). A limit that acted only in that gap would not be
    seen by this step; the step after, which starts there, solves its own
    cycle there.
    That is what holding the tank at the cut-out means in the
    balance that sets the temperature the next step starts from; the start of
    the run and its timers stay where the events put them (the moment the
    tank reaches the cut-out), and the run time is that heat over the duty at
    the cut-out. Where that heat is not positive -- the events' tank reaches
    the cut-out in the last moments of the step, and by the closing balance it
    is not there yet -- the compressor stays off through the step and starts
    in the next. The heat of such a step is then the closing balance's and
    not the events': unlike the rest of this function it depends on the step
    length, as that balance does (a long step takes the loss of the cooling
    at the cut-out's temperature, short ones at the temperatures the tank
    passes through). Measured on the R32 unit above over one hour: 3618.00,
    3617.99, 3617.92 and 3617.92 kJ with 10, 60, 600 and 3600 s steps, 0.002 %
    apart, the tank at the cut-out at the end of each. Only a hold the compressor comes to without having run in the
    step is treated so: a step that charges up to the cut-out and holds keeps
    the heat of its events. Its tank was colder than the cut-out on the way,
    so with a loss that grows with the temperature its closing balance ends
    it a little below the cut-out (4e-6 K for the R32 unit with ``rps_min=8``
    at 45 °C outdoor, charging its last 0.2 K in a 1200 s step), where the
    next step charges on without a stop.
    The closing balance is asked only at a start the events give: where the
    events' tank, on the fitted line, does not reach the cut-out within the
    step, the step has no start, also if the caller's own balance would pass
    the cut-out in it (a free heat that is not the line). The compressor is
    then off, called, below its cut-out when the step closes, and starts at
    the beginning of the next -- the event model's answer for every switching
    point of a tank that is not its straight line, with or without a duty
    limit, and not changed here.
    A hold from the start of a step is not treated so either: its heat is the
    fitted line's at the cut-out, which is the closing balance's as far as the
    tank's free heat is a straight line (a tank with a subsystem whose heat is
    not linear in its temperature ends such a step off the cut-out by what the
    line misses, as it does with a compressor that stops).

    With ``close_every_hold`` both of those are closed by ``closing_heat``
    too: the on-time of a hold that lasts to the end of the step is what that
    balance needs to end at the cut-out, less the heat the run gave before it,
    from none to all of what is left of the step. An operating stop
    (:class:`_StoppedStep`) asks for it. Its tank can come from far below in
    one step, with a draw whose loss is not a straight line over that range:
    15 kW R290 at -25 °C outdoor, an hour from 20 °C with 36 L of draw, ended
    2.0 K below the stop it held.
    """
    T_hi = T_upper
    tol = bound_tolerance(T_lower, T_hi)
    (T_a, P_a), (T_b, P_b) = free_heat
    slope = (P_b - P_a) / (T_b - T_a) if T_b != T_a else 0.0
    p_const = P_a - slope * T_a
    q_on = Q_on
    K, T_zero = float(duty_limit.K), float(duty_limit.T_zero_C)
    knee = duty_limit.knee_C(q_on)
    # The cut-out: where the limit leaves no more than the smallest continuous
    # duty. With a floor at or above the running duty there is no reduced
    # stretch and the compressor stops at the knee.
    T_cut = min(T_limit_C, max(duty_limit.stop_C, knee))

    def duty_at(tank: float) -> float:
        return min(q_on, max(0.0, duty_limit.duty(tank)))

    # A stretch on the limit exists only between the knee and a stop above it:
    # with a floor at or above the running duty the compressor has one duty.
    has_stretch = duty_limit.stop_C > knee

    def on_limit(tank: float) -> bool:
        """Whether a compressor running at tank temperature ``tank`` is on the limit (at the knee: if warming)."""
        if not has_stretch:
            return False
        if tank > knee + TEMPERATURE_TOL_K:
            return True
        if tank < knee - TEMPERATURE_TOL_K:
            return False
        return p_const + slope * tank + q_on > 0.0

    # Duty the compressor runs at when it holds the cut-out, and the heat that holds the tank there.
    q_cut = duty_at(T_cut)
    cut_on_limit = has_stretch and T_cut > knee + TEMPERATURE_TOL_K
    q_hold_tank = max(0.0, -(p_const + slope * T_cut)) if math.isfinite(T_cut) else 0.0
    # A stop at the cut-out is followed by the minimum rest time, not by a hold.
    rests = min_off_time_s > EVENT_TIME_TOL_S

    t = 0.0
    tw = T_start_C
    running = bool(running_prev)
    age = float(phase_age_s)
    call = bool(call_start)
    # Run time [s] and ∫T dt [K s] at the full duty (0) and on the limit (1).
    on_time = [0.0, 0.0]
    on_T_integral = [0.0, 0.0]
    starts = 0
    running_start = running
    limit_stop = False
    holding = False
    tw_on_first: float | None = None
    on_range = (math.inf, -math.inf)  # coldest and hottest tank while running

    for n_events in range(1_000_001):
        # --- instantaneous transitions at (t, tw): as simulate_thermostat_step ---
        if scheduled:
            if tw <= T_lower + tol:
                call = True
            elif tw >= T_hi - tol:
                call = False
        if not scheduled:
            call = False
        if t >= dt:
            break
        want = call and scheduled
        above_cut = tw > T_cut + TEMPERATURE_TOL_K
        at_cut = tw >= T_cut - TEMPERATURE_TOL_K
        q_hold = 0.0 if above_cut else q_hold_tank
        # At the cut-out the compressor has ``q_cut``. Where the tank loses
        # less than that, it holds the tank there by cycling. Where the tank
        # loses as much or more, it cannot hold it and is not stopped either:
        # it runs on, and as the tank cools the limit leaves it more duty, so
        # the tank settles below the cut-out where that duty is the loss. (A
        # hold at the constant ``q_cut`` would be right for a compressor with
        # one duty, the model without a limit; here the duty follows the tank.)
        outrun = want and at_cut and not above_cut and q_cut > 0.0 and q_hold >= q_cut
        at_limit = at_cut and not outrun
        hold = want and at_limit and q_hold > 0.0 and q_cut > 0.0 and not rests
        # A hold the tank cooled to in this step, the compressor not having run in
        # it: its heat [J] is what the balance that closes the step needs to end
        # at the cut-out (the docstring of the function has the reason) -- the
        # caller's own balance where it gives one, else that of the fitted line,
        # ``C (T_cut - T_start) = heat + dt P(T_cut)``. Not positive: by that
        # balance the tank is not down at the cut-out when the step ends, so the
        # compressor stays off through the step (the cut-out keeps it off) and
        # starts in the next.
        hold_heat: float | None = None
        if hold and t > 0.0 and on_time[0] + on_time[1] == 0.0:
            if closing_heat is not None:
                hold_heat = float(closing_heat(T_cut))
            else:
                hold_heat = q_hold * dt - C * (T_start_C - T_cut)
            hold = hold_heat > 0.0
        if (outrun or hold) and tw > T_cut:
            # Within the bound width above the cut-out the tank is at it (the
            # last digits of the previous step's root solve): the compressor
            # runs on, or holds, from the cut-out itself, never from above it,
            # where the limit leaves less than the smallest continuous duty.
            tw = T_cut
        holding, stopped_before = False, limit_stop
        if running:
            if hold:
                holding, limit_stop = True, True
            elif not scheduled or at_limit or (not want and age >= min_on_time_s - EVENT_TIME_TOL_S):
                if scheduled and at_limit and (want or age < min_on_time_s - EVENT_TIME_TOL_S):
                    limit_stop = True
                running, age = False, 0.0
        elif want and age >= min_off_time_s - EVENT_TIME_TOL_S:
            if hold:
                running, age, holding, limit_stop = True, 0.0, True, True
                starts += 1
            elif at_limit:
                limit_stop = True
            else:
                running, age = True, 0.0
                starts += 1
        if t == 0.0:
            running_start = running

        # --- next event ---
        rem = dt - t
        if holding:
            # Held at the cut-out, cycling at the duty the limit leaves there
            # (which covers the loss: ``q_hold < q_cut``), until the call ends
            # or the step does.
            share = q_hold / q_cut
            drive = p_const + share * q_cut
            step, target = rem, None
            if tw < T_hi - tol:
                t_hi = _time_to_reach(tw, T_hi, drive, slope, C)
                if t_hi < rem - EVENT_TIME_TOL_S:
                    step, target = t_hi, T_hi
            T_new = target if target is not None else min(_advance(tw, step, drive, slope, C), max(tw, T_cut))
            if tw_on_first is None:
                tw_on_first = tw
            index = 1 if cut_on_limit else 0
            on = share * step
            if hold_heat is not None and target is None:
                # Cooled to the cut-out and held to the step's end: the on-time
                # that gives the heat of the step's closing balance.
                on = hold_heat / q_cut
                if on > step:
                    # That balance needs more than the compressor gives at the
                    # cut-out's duty in what is left of the step. Not a hold
                    # then: it runs through what is left, the step closes
                    # below the cut-out, and the state (running since this
                    # start) is that of a compressor below its cut-out, which
                    # the next step charges on from.
                    on = step
                    if close_every_hold:
                        holding, limit_stop = False, stopped_before
            elif close_every_hold and closing_heat is not None and target is None:
                given = q_on * on_time[0] + K * (T_zero * on_time[1] - on_T_integral[1])
                needed = float(closing_heat(T_cut)) - given
                if needed > 0.0 or given > 0.0:
                    on = max(0.0, needed / q_cut)
                if on > step:
                    # More than the compressor has: as above, no hold but a run that ends below the cut-out.
                    on, holding, limit_stop = step, False, stopped_before
            on_time[index] += on
            on_T_integral[index] += on * 0.5 * (tw + T_new)
            on_range = (min(on_range[0], tw, T_new), max(on_range[1], tw, T_new))
            tw = T_new
            age += step
            t = t + step if target is not None else dt
            continue
        if n_events >= 1000 and scheduled:
            # Fast-cycling limit: hold the tank where it is, at the duty the
            # limit leaves there. Above the cut-out the compressor does not
            # run; within the bound width of it, it has the cut-out's duty.
            T_here = min(tw, T_cut)
            q_here = 0.0 if above_cut else duty_at(T_here)
            share = min(1.0, max(0.0, -(p_const + slope * tw) / q_here)) if q_here > 0.0 else 0.0
            index = 1 if on_limit(T_here) else 0
            on_time[index] += share * rem
            on_T_integral[index] += share * rem * T_here
            if share > 0.0:
                on_range = (min(on_range[0], T_here), max(on_range[1], T_here))
            age = 0.0
            t = dt
            continue
        reduced = running and on_limit(tw)
        if reduced:
            # C·dT/dt = K·(T_zero - T) + P(T)
            rate_const, rate_slope = p_const + K * T_zero, slope - K
        else:
            rate_const, rate_slope = p_const + (q_on if running else 0.0), slope
        events: list[tuple[float, float | None]] = [(rem, None)]
        if running:
            if tw < T_cut - TEMPERATURE_TOL_K:
                events.append((_time_to_reach(tw, T_cut, rate_const, rate_slope, C), T_cut))
            if age < min_on_time_s - EVENT_TIME_TOL_S:
                events.append((min_on_time_s - age, None))
            if want and tw < T_hi - tol:
                events.append((_time_to_reach(tw, T_hi, rate_const, rate_slope, C), T_hi))
            if abs(tw - knee) > TEMPERATURE_TOL_K:
                # Onto the limit from below, or back off it when a draw cools the tank.
                events.append((_time_to_reach(tw, knee, rate_const, rate_slope, C), knee))
        else:
            if want and age < min_off_time_s - EVENT_TIME_TOL_S:
                events.append((min_off_time_s - age, None))
            if scheduled and not call and tw > T_lower + tol:
                events.append((_time_to_reach(tw, T_lower, rate_const, rate_slope, C), T_lower))
            if scheduled and call and tw < T_hi - tol:
                events.append((_time_to_reach(tw, T_hi, rate_const, rate_slope, C), T_hi))
            if want and above_cut:
                events.append((_time_to_reach(tw, T_cut, rate_const, rate_slope, C), T_cut))
            if rests and want and at_cut and not above_cut:
                # Resting at the cut-out: it may start once the tank is clear of it.
                T_clear = T_cut - 2.0 * TEMPERATURE_TOL_K
                events.append((_time_to_reach(tw, T_clear, rate_const, rate_slope, C), T_clear))
        step, target = min((e for e in events if e[0] >= 0.0), key=lambda e: e[0])
        if step >= rem - EVENT_TIME_TOL_S:
            step, target = rem, None
        T_new = _advance(tw, step, rate_const, rate_slope, C)
        if target is not None and step < rem:
            T_new = target
        if running:
            # A running compressor is at or below the cut-out (above it, it was
            # stopped) and the cut-out is an event: the stretch ends there at
            # the latest, whatever the last digit of the exponential says.
            T_new = min(T_new, max(tw, T_cut))
            if tw_on_first is None:
                tw_on_first = tw
            index = 1 if reduced else 0
            on_time[index] += step
            on_T_integral[index] += _temperature_integral(tw, T_new, step, rate_const, rate_slope, C)
            on_range = (min(on_range[0], tw, T_new), max(on_range[1], tw, T_new))
        tw = T_new
        t = t + step if step < rem else dt
        age += step
    else:  # pragma: no cover - defensive: event loop did not terminate
        raise RuntimeError("in-step thermostat did not settle")

    total = on_time[0] + on_time[1]
    # Every temperature of the stretch on the limit is at or below the cut-out,
    # so its mean is too: the division's last digit must not say otherwise
    # (the limit's duty at that mean is the stretch's duty, never below ``Q_min``).
    T_reduced_mean = min(on_T_integral[1] / on_time[1], T_cut) if on_time[1] > 0.0 else None
    return InStepRun(
        runtime_fraction=min(1.0, max(0.0, total / dt)) if dt > 0 else 0.0,
        running_start=running_start,
        running_end=running,
        call_end=call,
        starts=starts,
        phase_age_end_s=age,
        T_on_mean_C=(on_T_integral[0] + on_T_integral[1]) / total if total > 0.0 else None,
        heat_unavailable=False,
        T_on_first_C=tw_on_first,
        limit_stop=limit_stop,
        reduced_fraction=min(1.0, max(0.0, on_time[1] / dt)) if dt > 0 else 0.0,
        T_reduced_mean_C=T_reduced_mean,
        T_full_mean_C=on_T_integral[0] / on_time[0] if on_time[0] > 0.0 else None,
        limit_stop_C=T_cut if limit_stop else None,
        T_on_min_C=on_range[0] if total > 0.0 else None,
        T_on_max_C=on_range[1] if total > 0.0 else None,
        held=holding,
    )


CYCLE_RETRY_SPAN_K: float = 1.0
"""A step whose cycle failed at the run's mean tank temperature, for another
reason than an operating limit, retries at the run's start temperature when
that is more than this much colder [K] (see :func:`resolve_step_operation`).
Where an operating limit refuses the mean, the temperature it lets go at is
found instead (:mod:`tmhp._operating_stop`)."""

SOURCE_MATCH_TOL_K: float = 1.0 / STOP_GRID_PER_K
"""How much the source of a step's run may differ from the source its cycle was solved for [K].

For a source that follows the run (``source_drop_K`` of
:func:`resolve_step_operation`, a borehole field). The grid of the operating
stop: a source this much colder moves the stop by about as much, so two runs
closer than this can have the same stop."""

FREEZE_MATCH_TOL_K: float = 0.002
"""... and how much colder it may be where the cycle is held on the source's freezing limit [K].

The duty is found for a liquid within ``FREEZE_TOL_K`` (0.01 K) of the limit,
and the run that carries the duty cools it by no more than this besides."""

RUN_MEAN_TOL_K: float = 0.05
"""How far the mean tank temperature of a run may be from the one its cycle is solved at [K].

Where a run ends at an operating stop, or its source follows it and it has less than the requested
duty. Elsewhere the cycle is solved once, at the mean of the run with the requested duty.

A reduced duty is found to 1 % of the requested one, so it changes in steps of up to that, and on the two
sides of one a long run can have means further apart than this. The cycle is then that of the hotter of two
tank temperatures this close around the step; the run is colder than it."""

#: Cycle solves that bring a cycle and the mean of its run together, at most.
_RUN_MEAN_PASSES: int = 12
#: Trials of the step that bring its run and its source together, at most.
_RUN_TIME_PASSES: int = 40
#: ... and how many of them, all from one side of the run time sought, before each goes twice as far as the last.
_RUN_TIME_ONE_SIDED: int = 6
#: Run time [part of the step] below which a source is not told from that of a step without a run.
_RUN_TIME_MIN: float = 1e-4
#: Run times [part of the step] closer than this are not told apart, whatever the source makes of them.
_RUN_TIME_RESOLUTION: float = 1e-9
#: A duty limit no tank reaches: the events of a compressor with one duty that stops at ``T_limit_C``.
_ONE_DUTY: DutyLimit = DutyLimit(T_zero_C=1.0e9, K=1.0)

#: ``source_drop_K(cycle, solved_for, runs_for, as_first_resolved)`` of :func:`resolve_step_operation`. An empty
#: ``cycle`` takes nothing from the source.
SourceDrop = Callable[[Mapping[str, Any], float, float, bool], float]
#: ``above_freezing_K(cycle)``: how far [K] the source of ``cycle`` is above its freezing limit.
SourceSpare = Callable[[Mapping[str, Any]], float]

DUTY_MATCH_RTOL: float = 1e-3
"""Fraction by which a cycle may miss the duty asked of it and still count as
delivering it, in reduced-duty charging.

A cycle asked for the condensing limit's duty at a tank temperature on the
limit delivers it to the solver's last digits when that limit is the one that
governs (measured ratio 1.000000 on the documented charges of the three boiler
families), and so does a cycle asked for the nameplate duty below the limit.
One that is off by more than this was held by another limit. Used where the
stretch on the limit is qualified
(:func:`tmhp.compressor_envelope.condensing_stretch`) and for the cycles of a
step resolved on the limit (:func:`resolve_step_operation`).
"""


def _solve_tank_end(residual_free, Q: float, dt: float, C_tank: float) -> float | None:
    """End-of-step tank temperature [K] for a constant heat-source rate ``Q``."""
    from scipy.optimize import brentq

    def f(T_K: float) -> float:
        return float(residual_free(T_K)) - dt * Q / C_tank

    lo, hi = 273.15, 473.15
    try:
        if f(lo) * f(hi) > 0.0:
            return None
        return float(brentq(f, lo, hi, xtol=1e-10))
    except (ValueError, RuntimeError):
        return None


def resolve_step_operation(
    *,
    T_start_K: float,
    call_start: bool,
    running_prev: bool,
    phase_age_s: float,
    scheduled: bool,
    T_lower: float,
    T_upper: float,
    dt: float,
    C_curr: float,
    C_next: float,
    C_tank: float,
    residual_free,
    solve_cycle,
    Q_request: float,
    min_on_time_s: float = 0.0,
    min_off_time_s: float = 0.0,
    T_limit_C: float = T_WATER_BOIL_C,
    run_limit_s: float = math.inf,
    Q_hold: float = 0.0,
    duty_line: tuple[float, float] | Callable[[], tuple[float, float]] | None = None,
    knee_min_C: float = -math.inf,
    min_duty: Callable[[], float | None] | None = None,
    solve_cycle_at_duty: Callable[[float, float, float], dict] | None = None,
    rate_keys: tuple[str, ...] = (),
    operating_stop: OperatingStop | None = None,
    refusal_at: Callable[[float, float], str | None] | None = None,
    source_drop_K: SourceDrop | None = None,
    above_freezing_K: SourceSpare | None = None,
    held_prev: bool = False,
) -> tuple[InStepRun, dict | None]:
    """Compressor operation in one step and the cycle it ran.

    ``residual_free(T_K)`` is the boiler's own implicit tank residual built
    with a zero heat-source rate; it supplies the heat the tank gains or
    loses from everything else (:func:`tank_free_heat_rate`), linearised
    between ``min(T_start, T_lower)`` and ``max(T_start, T_upper)``. The
    thermostat integrates ``C_curr·dT/dt`` (the start-of-step capacity); for
    a tank whose level changes in the step the free heat is taken in that
    temperature form, so the make-up enters as ``ρc·V̇_in·(T_in - T)`` and
    the draw, which leaves at the tank temperature, does not change ``T``.
    ``C_next`` is accepted for compatibility and not used.
    ``solve_cycle(T_C)`` returns the boiler's cycle result at tank
    temperature ``T_C`` (a running result, or an off-mode row with a
    ``failure_reason``); ``Q_request`` [W] is the heat it is asked for.

    Two passes, and one cycle solve where no operating limit ends the run and
    the source does not follow it:

    1. the thermostat events with the compressor delivering ``Q_request``,
       which gives when it runs and the mean tank temperature while it does;
    2. the cycle solved once at that mean temperature (midpoint rule: the
       quasi-steady cycle the step's run averages to; if it has no operating
       point there, at the temperature the run starts from, or, with
       ``operating_stop``, as described below), and the events
       again with the heat that cycle delivers (zero if it has no operating
       point).

    ``solve_cycle(T_C, runtime_fraction)`` returns the boiler's cycle result
    at tank temperature ``T_C``; ``runtime_fraction`` is the run time the
    first pass expects, for boilers whose source responds to the
    step-average load. Each step searches its operating point from scratch:
    starting from the previous step's point would change which candidates
    the search evaluates, and so its optimum.

    ``T_limit_C`` (tank cut-out, default the boiling point), ``run_limit_s``
    and ``Q_hold`` (coil cut-out of a multi-node tank and its holding heat)
    are passed to :func:`simulate_thermostat_step`: a boiler gives its
    envelope stop, so the compressor stops there inside the step whatever
    its minimum run time.

    **Operating limits without a tank temperature of their own**
    (``operating_stop``; a mixed tank). The pressure ratio and the discharge
    temperature rise with the tank, and the tank temperature at which they
    leave no duty is known only from cycles. It matters in two places. A cycle
    that runs at the mean of the run may be refused at the hottest tank the
    run reaches: that temperature is checked (unless the running cycle is far
    from both limits). And a cycle refused at the mean may run at the coldest
    tank of the step. In both the hottest tank for which the cycle runs is
    found (:meth:`tmhp._operating_stop.OperatingStop.find`), and the step is
    resolved again from the start with that temperature as its cut-out: the
    compressor stops there whatever its minimum run time, and while the call
    stands it holds the tank there, or rests for ``min_off_time_s`` and
    restarts, as at the limit's stop below. ``refusal_at(T_C,
    runtime_fraction)`` is a cheaper question than ``solve_cycle`` for the
    search: why no duty runs at a tank temperature, ``None`` where one does. The stop depends on the source
    state and not on the step, so a charge ends at the same tank temperature
    whatever the step length. ``InStepRun.limit_stop_reason`` names the limit.
    A step in which no tank temperature it passes has a cycle stays off with
    the ``failure_reason`` of its cycle. ``held_prev``: the step before ended
    with the compressor holding the tank at its stop; a stop that has moved
    down since is the same hold, not another start.

    **A source that follows the run** (``source_drop_K``; a borehole field).
    The cycle of the second pass is solved against the source of the first
    pass's run time. Where it delivers less than ``Q_request`` the compressor
    runs longer than that, and the source of the longer run is colder than
    the one the duty was found for. ``source_drop_K(cycle, solved_for,
    runs_for, as_first_resolved)`` is how much colder [K] the source of
    ``cycle`` is at the run time ``runs_for`` than at ``solved_for``; the last
    argument says that no operating stop ends the step and ``solved_for`` is
    the run time of its first events, so that a boiler can leave a step that
    no limit acts in as those events give it. Beyond
    :data:`SOURCE_MATCH_TOL_K` (down to :data:`FREEZE_MATCH_TOL_K` for a cycle
    whose source is that near to its freezing limit, or held on it:
    ``above_freezing_K(cycle)``) the whole step -- its cycle, its operating
    stop, the balance that closes it -- is solved for another run time, until
    the run it gives is the run it was solved for (:func:`match_run_time`). The
    cycle of such a step is solved at the mean tank temperature of that run, to
    :data:`RUN_MEAN_TOL_K`, or to a step in the duty, which is found to 1 %.

    **Reduced-duty charging** (``duty_line``, ``min_duty``,
    ``solve_cycle_at_duty``, ``rate_keys`` all given; a mixed tank). The
    boiler's compressor does not stop where its requested duty meets an
    operating limit: it runs on at the largest duty the limit allows.
    ``duty_line = (T_zero_C, K)`` is that duty as a function of the tank
    temperature, ``K (T_zero_C - T)`` [W] (:class:`DutyLimit`), and
    ``min_duty()`` the smallest duty the compressor runs at continuously in
    this step's conditions [W], or ``None`` when reduced-duty charging is
    withheld in them (below); it is called -- it costs cycle solves -- only
    for a step that gets to the limit. ``T_limit_C`` is the cut-out of the
    compressor that stops instead, as without these arguments (the tank
    temperature at which the nameplate duty meets the limit, or the boiling
    point); on the limit the cut-out is the limit's stop, at the latest the
    boiling point. A step that gets to the limit is resolved with the events
    of :func:`simulate_thermostat_step` on that limit, and its run has up to
    two stretches, each with one cycle:

    - at the full duty, the cycle ``solve_cycle`` gives at the stretch's mean
      tank temperature (as above);
    - on the limit, ``solve_cycle_at_duty(T_C, Q, runtime_fraction)`` at the
      stretch's mean tank temperature and the limit's duty there. The limit is
      linear in the tank temperature, so that is the stretch's mean duty
      exactly, and the condensing pressure is the limit's all along: only the
      duty varies over the stretch, and the cycle at its mean is the midpoint
      rule in that one variable.

    The cycle returned is then the run-time-weighted mean of the two
    (:func:`merge_running_rows` over ``rate_keys``), which
    :func:`step_hp_result` averages over the step like any other. Each
    stretch's cycle is given the run time that carries the step's mean load at
    its own duty. A step that does not get to the limit is resolved exactly as
    without these arguments, with the cut-out at the limit's knee. The
    round-off confirmation below (the implicit solve of the full step) assumes
    one heat rate for the step and is not applied to a step on the limit.

    ``duty_line`` may be a function that returns the line, for a boiler that
    has to solve cycles to know it (a frosting air-source unit, whose line
    carries the frost of the cycle at the knee). It is then called only for a
    step that needs it, and ``knee_min_C`` [°C] says which those are: a tank
    temperature the knee is never below, known without the line. The events
    are first resolved with the cut-out there. While the compressor neither
    runs nor is called with the tank at it (``InStepRun.limit_met``), nothing
    in the step depends on where above it the cut-out is, so the run and its
    cycle are those the line would give, to the last digit, and the line is
    not asked for. Otherwise it is, and the events are resolved again with
    its knee. The result does not depend on ``knee_min_C``, only the number of
    lines asked for does. Without it the line is asked for in every step.

    The events take the limit's duty for the whole stretch above the knee.
    That is right where this limit is the one that governs the stretch, and
    the caller says so for the step's source conditions: ``min_duty()``
    returns ``None`` where it is not (another limit holds the compressor
    below this one's duty somewhere on the stretch, or leaves it no operating
    point, or no duty runs below the request). Reduced-duty charging is then
    **withheld**: the step is resolved again from the start exactly as without
    these arguments -- the compressor that stops at ``T_limit_C``, the same
    events and the same cycle solves -- and the run says so where that
    cut-out then acts (``reduced_withheld``; ``reduced_fraction`` is 0; with
    the duty its cycle delivers a withheld step may also end below the
    cut-out, and is then an ordinary step; and where ``T_limit_C`` is the
    boiling point the stop that acts is that one, which is not marked). A
    step whose knee lies at or above the boiling point never gets to the
    limit and is resolved as without these arguments. What the caller says of
    the step's conditions does not depend on the step or on where in the
    stretch the tank is. One check of the step itself stands behind it, so
    that no step is credited with heat its cycles do not deliver and none
    under another limit is counted as on this one: each cycle of a step on
    the limit has to deliver the duty the events took for its stretch (the
    request below the knee, the limit's duty at the stretch's mean above it)
    to :data:`DUTY_MATCH_RTOL`, and to name no limit as holding it but this
    one (the condensing limit: ``capacity_binding`` is absent or
    ``"condensing_temperature"``). A step in which one does not -- it has no
    operating point, or another limit holds it although the caller gave a
    duty -- is withheld the same way. That includes a full-duty cycle that
    fails outright: whether the compressor then runs at all is for the step
    resolved without these arguments to say, with its own cycle solves.
    That second check does depend on the step: its cycles are solved at the
    means of the step's own stretches, which move with the step length and
    with the tank temperature the step starts from. Where the caller's
    answer is right for the whole stretch the check never acts, and adds no
    dependence on the step to what the events and the closing balance have
    of their own. Where another limit acts on a part of the
    stretch the caller did not look at, a step is withheld or not by where
    its cycle lands, and the charge then depends on the step size (measured
    in ``docs/source/concepts/shared/condensing-limit-charging.rst``,
    *Where it applies*).

    With ``operating_stop`` a step is not withheld for a discharge-temperature
    or pressure-ratio limit that takes over on the stretch, above its knee:
    the hottest tank at which the cycle still delivers the limit's duty is
    found in the same way, and the charge on the limit ends there
    (:func:`_resolve_duty_limited`).

    A compressor stopped at the limit's stop rests for its minimum rest time
    before it restarts (``duty_limit`` of :func:`simulate_thermostat_step`).

    Returns the :class:`InStepRun` and the cycle result (``None`` if the
    compressor never had to run in this step).

    When the linearised model puts a switching event within round-off of the
    step end, the implicit solve of the full step decides: a step the
    compressor runs through without its tank reaching the upper bound, or
    rests through without reaching the lower bound, keeps its single-rate
    result.
    """
    T0_C = T_start_K - 273.15
    T_a = min(T0_C, T_lower)
    T_b = max(T0_C, T_upper)
    if T_b - T_a < 1.0:
        T_b = T_a + 1.0
    # Temperature form of the balance at the start capacity: inverting the
    # residual with C_next = C_curr leaves P(T) - (C_next - C_curr)·T/dt, i.e.
    # the make-up's heat V̇_in·ρc·(T_in - T) instead of the absolute enthalpy
    # of the water that changes the level. The conservative step
    # C_next·T1 - C_curr·T0 = dt·(Q + P(T1)) is C_curr·(T1 - T0) = dt·(Q + P'(T1)),
    # the thermostat's equation. The two are the same for an always-full tank
    # (C_next == C_curr); ``C_next`` is accepted for the callers and unused.
    free = tuple(
        (
            T,
            tank_free_heat_rate(
                residual_free,
                T + 273.15,
                T_start_K=T_start_K,
                C_curr=C_curr,
                C_next=C_curr,
                C_tank=C_tank,
                dt=dt,
                Q_heat_source=0.0,
            ),
        )
        for T in (T_a, T_b)
    )
    kwargs = dict(
        T_start_C=T0_C,
        call_start=call_start,
        running_prev=running_prev,
        phase_age_s=phase_age_s,
        scheduled=scheduled,
        T_lower=T_lower,
        T_upper=T_upper,
        dt=dt,
        C=C_curr,
        free_heat=free,
        min_on_time_s=min_on_time_s,
        min_off_time_s=min_off_time_s,
        T_limit_C=T_limit_C,
        run_limit_s=run_limit_s,
        Q_hold=Q_hold,
    )
    reduce = duty_line is not None and min_duty is not None and solve_cycle_at_duty is not None
    # The cut-out of the compressor that stops instead of reducing its duty.
    T_limit_stop = T_limit_C
    line: tuple[float, float] = (math.inf, 1.0)
    # Whether the line is still to be asked for. A knee that can be at the
    # thermostat's lower bound saves nothing: a called tank is at it. (Four
    # tolerances above that bound the confirmation at the end of this function
    # takes the same bound tolerance from this cut-out as from the line's knee.)
    line_pending = reduce and callable(duty_line) and knee_min_C > T_lower + 4.0 * TEMPERATURE_TOL_K

    def set_cutout() -> None:
        """Up to the knee the compressor is the one that stops there: the cut-out the step is resolved with first."""
        nonlocal reduce, line, T_limit_C
        if line_pending:
            T_limit_C = min(T_limit_stop, knee_min_C)
        else:
            assert duty_line is not None
            line = duty_line() if callable(duty_line) else duty_line
            knee = DutyLimit(*line).knee_C(Q_request)
            # A knee at or above the boiling point is never reached: the boiling
            # cut-out ends the run first, and the step is resolved as without
            # these arguments (nothing is asked about the stretch, nothing withheld).
            reduce = knee < T_WATER_BOIL_C
            T_limit_C = min(T_limit_stop, knee) if reduce else T_limit_stop
        kwargs["T_limit_C"] = T_limit_C

    def events(Q_on: float) -> InStepRun:
        """The thermostat's events with the heat ``Q_on``, on the limit's own knee where they depend on it."""
        nonlocal line_pending
        run = simulate_thermostat_step(Q_on=Q_on, **kwargs)  # type: ignore[arg-type]
        if line_pending and run.limit_met:
            line_pending = False
            set_cutout()
            run = simulate_thermostat_step(Q_on=Q_on, **kwargs)  # type: ignore[arg-type]
        return run

    def closing_heat(T_C: float) -> float:
        """Heat [J] the compressor gives in the step for its implicit tank balance to end at ``T_C``.

        The residual without a heat source is ``dt Q / C_tank`` at the
        temperature a step with the heat rate ``Q`` ends at
        (:func:`_solve_tank_end` solves the same equation for the temperature).
        """
        return C_tank * float(residual_free(T_C + 273.15))

    if reduce:
        set_cutout()
    if reduce:
        assert min_duty is not None and solve_cycle_at_duty is not None
        floor, at_duty = min_duty, solve_cycle_at_duty

        def to_the_limit() -> tuple[InStepRun, dict | None]:
            """The step on the duty limit; or, reduced-duty charging withheld, as it is resolved without it."""
            on_limit = _resolve_duty_limited(
                {**kwargs, "T_limit_C": T_WATER_BOIL_C, "closing_heat": closing_heat},
                Q_request,
                line,
                floor,
                solve_cycle,
                at_duty,
                rate_keys,
                operating_stop,
                source_drop_K,
                above_freezing_K,
                held_prev,
            )
            if on_limit is not None:
                return on_limit
            stopped, cycle = resolve_step_operation(
                T_start_K=T_start_K,
                call_start=call_start,
                running_prev=running_prev,
                phase_age_s=phase_age_s,
                scheduled=scheduled,
                T_lower=T_lower,
                T_upper=T_upper,
                dt=dt,
                C_curr=C_curr,
                C_next=C_next,
                C_tank=C_tank,
                residual_free=residual_free,
                solve_cycle=solve_cycle,
                Q_request=Q_request,
                min_on_time_s=min_on_time_s,
                min_off_time_s=min_off_time_s,
                T_limit_C=T_limit_stop,
                run_limit_s=run_limit_s,
                Q_hold=Q_hold,
                operating_stop=operating_stop,
                refusal_at=refusal_at,
                source_drop_K=source_drop_K,
                above_freezing_K=above_freezing_K,
                held_prev=held_prev,
            )
            # Marked where the cut-out the charging would have gone past is the
            # one that acted; a stop at the boiling point is not one of those.
            at_cutout = in_step_stop_reason(stopped, T_limit_stop, run_limit_s) == STOP_CONDENSING_LIMIT
            return dataclasses.replace(stopped, reduced_withheld=at_cutout), cycle

    provisional = events(Q_request)
    if reduce and provisional.limit_stop:
        # On the limit's own knee: a run the cut-out stopped has met it.
        return to_the_limit()
    if provisional.T_on_mean_C is None:
        return provisional, None
    T_mean: float = provisional.T_on_mean_C

    stopped_step: _StoppedStep | None = None
    if operating_stop is not None:

        def rest_end_C() -> float:
            """Tank temperature at the end of the step with the compressor off [°C]."""
            T_end = _solve_tank_end(residual_free, 0.0, dt, C_tank)
            return math.inf if T_end is None else T_end - 273.15

        def refusal_of_cycle(T_C: float, fraction: float) -> str | None:
            cycle = solve_cycle(T_C, fraction)
            return None if delivered_tank_heat(cycle) > 0.0 else limit_behind(cycle)

        stopped_step = _StoppedStep(
            {**kwargs, "closing_heat": closing_heat, "close_every_hold": True},
            Q_request,
            solve_cycle,
            refusal_of_cycle if refusal_at is None else refusal_at,
            operating_stop,
            source_drop_K is not None,
            provisional,
            rest_end_C,
            held_prev,
        )

    T_eval_first = T_mean  # where a trial solves its first cycle: at the mean of the run of the trial before
    ended_at_stop = False  # whether an operating stop ended the last trial

    def whole_step(fraction: float) -> SourceTrial:
        """The step with every cycle of it solved against the source of a run of ``fraction`` of the step.

        Its ``step`` is ``None`` where the run gets to the duty limit (``reduce``): that step is resolved on the limit.
        """
        nonlocal T_eval_first, ended_at_stop
        ended_at_stop = False

        def ended(run: InStepRun, cycle: dict | None, at_stop: bool = False) -> SourceTrial:
            nonlocal ended_at_stop
            ended_at_stop = at_stop
            first = not at_stop and fraction == provisional.runtime_fraction
            return SourceTrial(run.runtime_fraction, cycle, (run, cycle), first)

        stopped = None if stopped_step is None else stopped_step.from_last_stop(T_mean, fraction)
        if stopped is not None:
            return ended(*stopped, at_stop=True)
        T_eval = T_eval_first
        cycle = solve_cycle(T_eval, fraction)
        q = delivered_tank_heat(cycle)
        refused_by = limit_behind(cycle) if q <= 0.0 else ""
        if stopped_step is not None and refused_by in SEARCHED_REASONS:
            stopped = stopped_step.refused_at(T_eval, fraction, refused_by)
            if stopped is not None:
                return ended(*stopped, at_stop=True)
        T_first = provisional.T_on_first_C
        if (
            q <= 0.0
            and T_first is not None
            and T_eval - T_first > CYCLE_RETRY_SPAN_K
            and not (stopped_step is not None and refused_by in STOP_REASON_OF_LIMIT)
        ):
            # No cycle at the mean temperature, and not for an operating limit
            # (whose stop was looked for above): the cycle that starts the run,
            # when the run starts well below the mean (a nearby start would fail
            # the same way).
            retry = solve_cycle(T_first, fraction)
            if delivered_tank_heat(retry) > 0.0:
                cycle, q = retry, delivered_tank_heat(retry)
        run = events(q)
        if source_drop_K is not None and 0.0 < q < Q_request and run.T_on_mean_C is not None:
            # Less than the request: the run has another mean than the one the cycle was solved at.
            run, cycle, T_eval = _cycle_at_its_mean(
                events, lambda T_C: solve_cycle(T_C, fraction), run.T_on_mean_C, (T_eval, run, cycle)
            )
            q, T_eval_first = delivered_tank_heat(cycle), T_eval
            if stopped_step is not None and q <= 0.0 and limit_behind(cycle) in SEARCHED_REASONS:
                stopped = stopped_step.refused_at(T_eval, fraction, limit_behind(cycle))
                if stopped is not None:
                    return ended(*stopped, at_stop=True)
        if stopped_step is not None and q > 0.0:
            stopped = stopped_step.ran_from(run, cycle, T_eval, fraction)
            if stopped is not None:
                return ended(*stopped, at_stop=True)
        if reduce and run.limit_stop:
            # The cycle delivers another duty than the request and the run now
            # gets to the limit: resolve it there.
            return SourceTrial(run.runtime_fraction, cycle, None)

        T_hi = min(T_upper, T_limit_C)
        age_through = (phase_age_s if running_prev == run.running_start else 0.0) + dt
        if (
            run.running_start
            and not run.running_end
            and run.starts == (0 if running_prev else 1)
            and min_on_time_s == 0
            and not run.limit_stop
        ):
            # Ran from t = 0 and stopped once at the upper bound: confirm with the
            # implicit full-step solve that the tank really gets there.
            T_end = _solve_tank_end(residual_free, q, dt, C_tank)
            if T_end is not None and T_end - 273.15 < T_hi - bound_tolerance(T_lower, T_hi):
                run = InStepRun(1.0, True, True, True, run.starts, age_through, run.T_on_mean_C, False, T0_C)
        elif (
            not run.running_start
            and run.running_end
            and run.starts == 1
            and not call_start
            and run.runtime_fraction < 1e-3
            and min_off_time_s == 0
        ):
            # Started a moment before the step end at the lower bound: confirm
            # the tank really cools that far within the step.
            T_end = _solve_tank_end(residual_free, 0.0, dt, C_tank)
            if T_end is not None and T_end - 273.15 > T_lower + bound_tolerance(T_lower, T_hi):
                return ended(InStepRun(0.0, False, False, False, 0, age_through, None, False), None)
        return ended(run, cycle)

    fraction = provisional.runtime_fraction
    if source_drop_K is None:
        trial = whole_step(fraction)
    else:
        known: SourceTrial | None = None
        expected = None if stopped_step is None else stopped_step.expected_run_time(T_mean)
        if expected is not None:
            known = whole_step(expected)
            if known.runs and not ended_at_stop:
                # It runs past where it stopped last: resolved from its first events, like any step without a stop.
                known, expected, T_eval_first = None, None, T_mean
        start = fraction if expected is None else expected
        trial = match_run_time(whole_step, start, source_drop_K, known, above_freezing_K)
    if trial.step is None:
        return to_the_limit()
    resolved: tuple[InStepRun, dict | None] = trial.step
    return resolved


def _cycle_at_its_mean(
    events: Callable[[float], InStepRun],
    solve: Callable[[float], dict],
    T_C: float,
    known: tuple[float, InStepRun, dict] | None = None,
) -> tuple[InStepRun, dict, float]:
    """The run whose own mean tank temperature its cycle is solved at, that cycle, and the temperature [°C].

    ``events(q)`` is the run with the heat ``q`` and ``solve(T_C)`` the cycle
    at a tank temperature; the first is solved at ``T_C``, and ``known`` is one
    solved already. A cycle for a hotter tank delivers less, and with less heat
    the run is colder: the mean sought lies between a run hotter than its cycle
    and one colder than it. Repeating the run's mean alone can go back and forth
    between the two (a long step with a large draw: held at its stop with the
    heat of a cold tank, far below it with the heat of a hot one). Ends within
    :data:`RUN_MEAN_TOL_K`, with the first cycle that does not run, or where
    the run jumps over the mean sought because the duty changes in steps: then
    with the cycle of the hotter tank, no further from the jump than that, and
    a run whose mean can be further below it (0.10 K measured, for a step of
    50 W in an hour of run).
    """
    hotter: tuple[float, float] | None = None  # (temperature solved at, how much hotter the run is) ...
    colder: tuple[float, float, InStepRun, dict] | None = None  # ... and a run colder than its cycle
    if known is not None:
        T_known, run, cycle = known
        assert run.T_on_mean_C is not None
        miss = run.T_on_mean_C - T_known
        if abs(miss) <= RUN_MEAN_TOL_K:
            return run, cycle, T_known
        hotter, colder = ((T_known, miss), None) if miss > 0.0 else (None, (T_known, miss, run, cycle))
    before = math.inf
    for _ in range(_RUN_MEAN_PASSES):
        cycle = solve(T_C)
        run = events(delivered_tank_heat(cycle))
        if run.T_on_mean_C is None or delivered_tank_heat(cycle) <= 0.0:
            return run, cycle, T_C
        miss = run.T_on_mean_C - T_C
        if abs(miss) <= RUN_MEAN_TOL_K:
            return run, cycle, T_C
        if miss > 0.0:
            hotter = (T_C, miss)
        else:
            colder = (T_C, miss, run, cycle)
        if hotter is None or colder is None:
            T_C += miss
        elif abs(colder[0] - hotter[0]) <= RUN_MEAN_TOL_K:
            break
        else:
            share = 0.5 if abs(miss) > 0.5 * before else hotter[1] / (hotter[1] - colder[1])
            T_C = hotter[0] + (colder[0] - hotter[0]) * share
        before = abs(miss)
    # The run jumps between two temperatures: the cycle of the hotter tank, which the run does not pass.
    return (run, cycle, T_C) if colder is None else (colder[2], colder[3], colder[0])


class SourceTrial(NamedTuple):
    """A step solved with its cycle against the source of one run time, and the run time that gives."""

    #: Part of the step the compressor then runs (0: no cycle runs).
    runs_for: float
    #: The cycle, for what it takes from the source; ``None`` where none was solved.
    cycle: Mapping[str, Any] | None
    #: The caller's own result for it.
    step: Any
    #: Whether no operating stop ends the step and it is solved for the run time of its first events.
    as_first_resolved: bool = False

    @property
    def runs(self) -> bool:
        return self.runs_for > 0.0 and self.cycle is not None and delivered_tank_heat(self.cycle) > 0.0


def match_run_time(
    solved_for: Callable[[float], SourceTrial],
    fraction: float,
    source_drop_K: SourceDrop,
    first: SourceTrial | None = None,
    above_freezing_K: SourceSpare | None = None,
) -> SourceTrial:
    """The step whose run leaves the source its cycle was solved for.

    ``solved_for(f)`` solves the step against the source of a run of ``f`` of
    the step and says how long the compressor then runs; ``first`` is that for
    ``fraction``, if it is known. A longer run leaves a borehole field colder
    and the cycle less duty, which lengthens the run again. The run time
    sought is the one that gives itself. No run is shorter than nothing or
    longer than the step, so there is one between 0 and 1 as far as the run
    time varies continuously: the trials close on it from both sides, by
    secants, and each is a whole step at its own source, so that any of them
    is a step the compressor can run.

    Some steps have none: a tank that starts just below the upper bound
    reaches it, rests and restarts with a little more duty, and runs through
    the step with a little less. The trial of the longer run is then taken, so
    that the source is never warmer in the cycle than the run leaves it. Under
    less heat than in the step before a borehole recovers, and a longer run
    can leave it warmer: of two trials that both cool their source it is the
    one that cools it less.

    Where no cycle runs for a longer run, the longest that does is taken,
    unless the freezing limit refuses the longer, or holds the cycle of the
    longest or is nearer to it than its run cools the source: the source then
    carries no run of this step, and the compressor stays off. A recovering
    source can refuse a short run and carry a longer one. So before the step is
    left off, a run is sought between a refused trial and, above it, one that
    runs for less than it was solved for; where every trial is refused the
    whole step is tried, if the source could be warmer for it.

    No trial whose run takes the source below its freezing limit
    (``above_freezing_K``) is returned while one that does not is known. The
    trial returned need not be the last one solved.
    """

    def spare(trial: SourceTrial) -> float:
        """How far [K] the source of the trial's cycle is above its freezing limit."""
        return math.inf if above_freezing_K is None or trial.cycle is None else above_freezing_K(trial.cycle)

    def tolerance(trial: SourceTrial) -> float:
        if freezing(trial):
            return FREEZE_MATCH_TOL_K
        return min(SOURCE_MATCH_TOL_K, max(FREEZE_MATCH_TOL_K, spare(trial)))

    def freezing(trial: SourceTrial) -> bool:
        """Whether the source's freezing limit holds the cycle, or refuses it."""
        cycle = trial.cycle or {}
        return SOURCE_FLUID_FREEZING in (cycle.get("failure_reason"), cycle.get("capacity_binding"))

    def colder_by(f: float, trial: SourceTrial) -> float:
        """How much colder [K] the run leaves the source than the one the cycle was solved for."""
        assert trial.cycle is not None
        return source_drop_K(trial.cycle, f, trial.runs_for, trial.as_first_resolved)

    def too_cold(f: float, trial: SourceTrial) -> bool:
        """Whether the run takes the source below its freezing limit."""
        return colder_by(f, trial) - spare(trial) > FREEZE_MATCH_TOL_K

    def longer(f: float, trial: SourceTrial) -> bool:
        """Whether the compressor runs for longer than the trial was solved for."""
        return trial.runs and trial.runs_for > f

    def closed(low: tuple[float, SourceTrial], high: tuple[float, SourceTrial]) -> bool:
        """Whether two neighbouring trials, one of which runs, have the same source: there is nothing between them."""
        running, apart = low[1] if low[1].runs else high[1], high[0] - low[0]
        width = abs(source_drop_K(running.cycle or {}, low[0], high[0], False))
        if width > min(tolerance(low[1]), tolerance(high[1])) and apart > _RUN_TIME_RESOLUTION:
            return False
        # Where the step would be left off for it, a run a little shorter or longer may still do.
        return apart <= _RUN_TIME_MIN or (low[1].runs and taken(low, high)[1].runs)

    def taken(low: tuple[float, SourceTrial], high: tuple[float, SourceTrial]) -> tuple[float, SourceTrial]:
        """Of two neighbours with a longer run than its own below one that is not: the trial taken."""
        if not high[1].runs:
            return high if freezing(high[1]) or freezing(low[1]) or too_cold(*low) else low
        if colder_by(*high) <= 0.0:
            return high
        return min(high, low, key=lambda of: colder_by(*of))

    def not_too_cold(f: float, trial: SourceTrial) -> SourceTrial:
        """The trial, or another that is known if its run takes the source below the freezing limit."""
        if not trial.runs or not too_cold(f, trial):
            return trial
        above = [of for of in known if of[1].runs and not too_cold(*of)]
        if above:
            return min(above, key=lambda of: abs(colder_by(*of)))[1]
        return next((one for _, one in known if not one.runs), trial)

    def unexplored() -> float | None:
        """Where a run may still do after the ones refused; ``None``: nowhere."""
        (shortest, _), (longest, trial) = known[0], known[-1]
        if shortest > _RUN_TIME_MIN and not longer(shortest, known[0][1]):
            return _RUN_TIME_MIN
        for low, high in zip(known, known[1:], strict=False):
            if not low[1].runs and high[1].runs and not closed(low, high):
                return 0.5 * (low[0] + high[0])
        # Without a run the source recovers the most: only if that makes it warmer may the whole step do.
        warmer = source_drop_K(trial.cycle or {}, longest, 1.0, False) < -FREEZE_MATCH_TOL_K
        return 1.0 if longest < 1.0 and warmer and not any(one.runs for _, one in known) else None

    f = fraction
    trial = solved_for(f) if first is None else first
    known: list[tuple[float, SourceTrial]] = []  # every trial, by the run time it was solved for
    before: tuple[float, float] | None = None  # the trial before: its run time, and how much longer it runs
    for left in range(_RUN_TIME_PASSES - 1, -1, -1):
        if trial.runs and -SOURCE_MATCH_TOL_K <= colder_by(f, trial) <= tolerance(trial):
            return trial
        known = sorted([*known, (f, trial)], key=lambda of: of[0])
        miss = trial.runs_for - f
        # The run time sought is between a trial that runs longer and the next one, which runs for less or not at all.
        pairs = [of for of in zip(known, known[1:], strict=False) if longer(*of[0]) and not longer(*of[1])]
        pair = min(pairs, key=lambda of: not of[1][1].runs, default=None)
        refused = next((of for of in known if not of[1].runs), None)
        chosen = taken(*pair) if pair is not None else refused or (f, trial)
        if not left or (pair is not None and chosen[1].runs and closed(*pair)):
            return not_too_cold(*chosen)
        following: float | None
        if pair is not None and not closed(*pair):
            # The secant between them, or half-way where the last trial did not bring the two at least half as
            # close. Where the longer run has no cycle it is on to the run time of the shorter one.
            (a, trial_a), (b, trial_b) = pair
            more, less = trial_a.runs_for - a, trial_b.runs_for - b
            following = a + (b - a) * more / (more - less) if trial_b.runs else a + more
            if (before is not None and abs(miss) > 0.5 * abs(before[1])) or not a < following < b:
                following = 0.5 * (a + b)
        elif refused is None:
            # From one side so far: on to the run it gives, and from the second trial on to where the secant ends.
            slope = 0.0 if before is None else (miss - before[1]) / (f - before[0])
            following = f - miss / slope if slope < 0.0 else trial.runs_for
            if before is not None and left <= _RUN_TIME_PASSES - _RUN_TIME_ONE_SIDED:
                # It creeps: each further step at least twice the last one, until the run time sought is passed.
                stride = 2.0 * abs(f - before[0])
                following = max(following, f + stride) if miss > 0.0 else min(following, f - stride)
            following = min(1.0, max(min(_RUN_TIME_MIN, trial.runs_for), following))
            if following == f:
                return not_too_cold(f, trial)  # at an end of the step: no run is longer, or none as short
        else:
            following = unexplored()
            if following is None:
                return chosen[1]
        before = (f, miss)
        f = following
        trial = solved_for(f)
    raise AssertionError("the last pass returns")


class _StoppedStep:
    """One step that may end at an operating limit: looks for its stop and resolves it with that stop as its cut-out.

    The operating-stop part of :func:`resolve_step_operation` (which describes
    it). ``kwargs`` are the thermostat's arguments with the step's own cut-out
    and ``closing_heat``; ``provisional`` is the run of the first pass, and
    ``rest_end_C()`` the tank temperature the step ends at with the compressor
    off. ``refusal_at(T_C, runtime_fraction)`` says why no duty runs for a
    tank at ``T_C`` (``None``: one does). ``follows``: the source follows the
    run, so each run time has a stop of its own.

    Each of the three questions (:meth:`from_last_stop`, :meth:`refused_at`,
    :meth:`ran_from`) is asked for the source of one run time, ``fraction``
    of the step, and returns the resolved step, or ``None`` where no limit
    ends it: the cycle runs at the hottest tank of its run, or it runs nowhere
    the step takes the tank.

    The step's own cut-out (the condensing limit's) is a tank temperature the
    nameplate duty meets its limit at to the last digit, so the hottest tank
    asked about is one grid step below it.
    """

    def __init__(
        self,
        kwargs: dict,
        Q_request: float,
        solve_cycle: Callable[[float, float], dict],
        refusal_at: Callable[[float, float], str | None],
        stop: OperatingStop,
        follows: bool,
        provisional: InStepRun,
        rest_end_C: Callable[[], float],
        held_prev: bool,
    ) -> None:
        self._kwargs = kwargs
        self._Q_request = Q_request
        self._solve_cycle = solve_cycle
        self._refusal_at = refusal_at
        self._stop = stop
        self._follows = follows
        self._provisional = provisional
        self._rest_end_C = rest_end_C
        self._held_prev = held_prev
        self._hottest_C = kwargs["T_limit_C"] - 1.0 / STOP_GRID_PER_K
        self._cold_C: float | None = None
        self._runs_nowhere: float | None = None  # the run time no tank of the step has a cycle for
        self._found_at: list[tuple[float, float]] = []  # (run time, stop [°C]) of this step so far

    def _coldest_C(self) -> float:
        """Coldest tank the compressor could run for in this step: along its run, or after resting through the step."""
        if self._cold_C is None:
            on_min = self._provisional.T_on_min_C
            self._cold_C = min(math.inf if on_min is None else on_min, self._rest_end_C())
        return self._cold_C

    def _at_run_time(self, fraction: float) -> None:
        if self._follows:
            self._stop.at_source(("run time", fraction))

    def _refusal(self, T_C: float, fraction: float) -> str | None:
        self._at_run_time(fraction)
        return self._stop.refusal(T_C, lambda T: self._refusal_at(T, fraction))

    def _events_to(self, T_stop_C: float) -> Callable[[float], InStepRun]:
        on_stop = {**self._kwargs, "T_limit_C": T_stop_C, "duty_limit": _ONE_DUTY}
        return lambda Q_on: simulate_thermostat_step(Q_on=Q_on, **on_stop)

    def _last_stop_below(self, T_mean_C: float) -> float | None:
        """The last stop found, where it is colder than the run's mean would be."""
        near = self._stop.last_C
        return None if near is None or near >= min(T_mean_C, self._hottest_C) else near

    def expected_run_time(self, T_mean_C: float) -> float | None:
        """Part of the step the compressor runs for if it stops where it did last; ``None`` where that says nothing."""
        near = self._last_stop_below(T_mean_C)
        if near is None:
            return None
        return max(_RUN_TIME_MIN, self._events_to(near)(self._stop.last_duty_W or self._Q_request).runtime_fraction)

    def from_last_stop(self, T_mean_C: float, fraction: float) -> tuple[InStepRun, dict | None] | None:
        """The step where the last stop found is near this one's: a charge held there, whose mean would be refused.

        Asked before the cycle is solved at the mean ``T_mean_C``, so that a
        held charge costs the few questions around the last stop instead of a
        cycle and a search from the mean. The stop found is the same one. The
        first question is the coldest tank of the step: where that is refused,
        so is every other.
        """
        near, T_hot, T_cold = self._last_stop_below(T_mean_C), min(T_mean_C, self._hottest_C), self._coldest_C()
        if near is None or T_cold > near + TEMPERATURE_TOL_K or T_cold >= T_hot:
            return None
        if self._refusal(T_cold, fraction) is not None:
            self._runs_nowhere = fraction
            return None
        return self._resolve(fraction, self._stop.last_duty_W or self._Q_request, T_cold, T_hot, None)

    def refused_at(self, T_C: float, fraction: float, reason: str) -> tuple[InStepRun, dict | None] | None:
        """The step of a cycle refused at the tank temperature ``T_C`` for ``reason``."""
        self._at_run_time(fraction)
        self._stop.learn(T_C, reason)
        T_cold = self._coldest_C()
        if self._runs_nowhere == fraction or T_cold >= T_C or self._refusal(T_cold, fraction) is not None:
            return None
        return self._resolve(fraction, self._Q_request, T_cold, T_C, reason)

    def ran_from(
        self, run: InStepRun, cycle: Mapping[str, Any], T_C: float, fraction: float
    ) -> tuple[InStepRun, dict | None] | None:
        """The step of a ``cycle`` that runs at ``T_C`` and whose ``run`` goes on to a hotter tank."""
        T_hot = min(T_C if run.T_on_max_C is None else run.T_on_max_C, self._hottest_C)
        if T_hot <= T_C or self._stop.clear(cycle, T_hot - T_C):
            return None
        self._at_run_time(fraction)
        self._stop.learn(T_C, None)
        reason = self._refusal(T_hot, fraction)
        if reason is None or reason not in SEARCHED_REASONS:
            return None
        return self._resolve(fraction, delivered_tank_heat(cycle), T_C, T_hot, reason)

    def _resolve(
        self, fraction: float, q: float, T_runs: float, T_refused: float, reason: str | None
    ) -> tuple[InStepRun, dict | None] | None:
        """The step with the stop between ``T_runs`` and ``T_refused`` [°C] as its cut-out.

        ``reason``: why the cycle is refused at ``T_refused``, ``None`` if that is still to be asked.
        ``q`` [W]: the heat the events are first resolved with.
        """
        near = extrapolated_stop(self._found_at, fraction)
        found = self._stop.find(lambda T: self._refusal(T, fraction), T_runs, T_refused, reason, near)
        if found is None or found[1] not in FOUND_REASONS:
            return None
        T_stop, limit = found
        self._found_at.append((fraction, T_stop))
        events = self._events_to(T_stop)
        run, cycle = events(q), None
        at_coldest = run.T_on_mean_C is None and T_runs <= self._coldest_C()
        if at_coldest and cools_short_of(T_stop, self._kwargs["T_start_C"], T_runs):
            return None
        if run.T_on_mean_C is not None:
            run, cycle, _ = _cycle_at_its_mean(events, lambda T: self._solve_cycle(T, fraction), run.T_on_mean_C)
            self._stop.last_duty_W = delivered_tank_heat(cycle)
        if run.limit_stop:
            if limit == SOURCE_FLUID_FREEZING:
                runs = {} if cycle is None or delivered_tank_heat(cycle) <= 0.0 else cycle
                limit = self._stop.limit_near(runs or self._solve_cycle(T_stop, fraction))
            run = _hold_that_follows(run, self._kwargs, self._held_prev)
            run = stopped_for(run, cycle, STOP_REASON_OF_LIMIT[limit])
        return run, cycle


def stopped_for(run: InStepRun, cycle: Mapping[str, Any] | None, stop_reason: str) -> InStepRun:
    """``run`` with the name of the operating stop that ended it, or as one that had no cycle to run with.

    The compressor was to run, and ``cycle`` does not: a tank colder than the stop takes more from its source, which
    the freezing limit can refuse. The step then reports the cycle's ``failure_reason``, not a stop.
    """
    if cycle is not None and delivered_tank_heat(cycle) <= 0.0:
        return dataclasses.replace(run, limit_stop=False, heat_unavailable=True)
    return dataclasses.replace(run, limit_stop_reason=stop_reason)


def _hold_that_follows(run: InStepRun, kwargs: Mapping[str, Any], held_prev: bool) -> InStepRun:
    """``run`` without the start of a compressor that was held at the stop and follows it down.

    Where the source is a little colder than in the step before, the stop is a
    little lower, and the tank starts the step above it: the compressor waits
    until the tank has cooled to it and holds it there again. Resolved step by
    step that is a rest and a start, in every step; in the boiler the stop
    slides and the hold goes on. It counts as a start where the step before
    did not end in a hold (``held_prev``: a compressor that ran below its stop
    was running, and has stopped), and with a minimum rest to take.
    """
    follows = (
        held_prev
        and kwargs["running_prev"]
        and run.running_end
        and not run.running_start
        and kwargs["min_off_time_s"] <= 0.0
    )
    return dataclasses.replace(run, starts=0) if follows and run.starts == 1 else run


#: The limits that can end a charge on the condensing limit before that limit's own stop.
_TAKES_OVER = frozenset({DISCHARGE_TEMP_ABOVE_MAX, PR_ABOVE_MAX})


def _resolve_duty_limited(
    kwargs: dict,
    Q_request: float,
    duty_line: tuple[float, float],
    min_duty: Callable[[], float | None],
    solve_cycle: Callable[[float, float], dict],
    solve_cycle_at_duty: Callable[[float, float, float], dict],
    rate_keys: tuple[str, ...],
    operating_stop: OperatingStop | None = None,
    source_drop_K: SourceDrop | None = None,
    above_freezing_K: SourceSpare | None = None,
    held_prev: bool = False,
) -> tuple[InStepRun, dict | None] | None:
    """A step that gets to the duty limit: its run and the mean cycle of its two stretches.

    The reduced-duty part of :func:`resolve_step_operation` (which describes
    it). ``kwargs`` are the thermostat's arguments with the cut-out at the
    boiling point.
    ``None`` when reduced-duty charging is withheld: ``min_duty()`` gives no
    continuous duty below the request, or a cycle of the step does not
    deliver the duty the events took for its stretch -- the request below the
    knee, the limit's duty at the stretch's mean above it -- to
    :data:`DUTY_MATCH_RTOL` (no operating point, or another limit holding
    it), or names another limit than this one as holding it. A step resolved
    here therefore never runs above the limit's stop, never on the limit at
    less than the smallest continuous duty, its row's heat is the heat its
    events integrated, and none of its cycles is under another limit.

    The heat is the events' also where the cycle on the limit has more than
    it was asked for, inside the tolerance. That is the compressor at its
    lowest speed near the stop: a cycle there delivers what that speed gives,
    which need not be the duty asked to the last digit (the 15 kW R32
    air-source unit at 35 °C outdoor: 6126.76 W for the 6126.15 W asked at
    the stop, 0.01 % more; up to the tolerance, 0.1 %, for other
    machines -- :func:`_rates_at_duty` has the bound). The stretch then takes that cycle's
    rates at the duty asked: every rate in ``rate_keys`` (heat, power, flows)
    times asked over delivered, the ratios (COP) and the states (speed,
    pressures, temperatures) those of the cycle solved
    (:func:`_rates_at_duty`). The run times stay the events', and so does the
    heat: a compressor that runs through the step ran through it, one that
    holds the tank at the stop is on for the share the events gave it, and in
    neither case does the tank get more than the events took. Without this
    the tank would end a step on the limit above where its events put it --
    above the stop for a hold (1e-5 K in 1200 s there), so that the next step
    would count a stop and a start. A cycle that has less than asked keeps
    its own rates: the row's heat on the limit is the smaller of what its
    cycle delivers and what its events took.

    With an ``operating_stop`` the charge on this limit may end where the
    discharge temperature or the pressure ratio takes over: at the hottest
    tank for which the cycle still delivers this limit's duty. That is looked
    for where the cycle at the stretch's mean is held by one of them, and
    where the one at the stretch's hottest tank is, which is always asked: the
    duty there is another one, so the cycle at the mean bounds nothing. What
    else a cycle there is refused for ends no charge: the stretch ends at the
    condensing limit's own stop, as it does without that question. A source that follows the run
    (``source_drop_K``) has another such tank for every run time; the run time
    is then the one the step gives (:func:`match_run_time`).
    """
    floor = min_duty()
    if floor is None or not (math.isfinite(floor) and 0.0 <= floor < Q_request):
        return None
    limit = DutyLimit(duty_line[0], duty_line[1], float(floor))
    on_limit = {**kwargs, "duty_limit": limit}

    def stretches(run: InStepRun, q_full: float) -> tuple[float, float, float, float]:
        """Run fractions at the full duty and on the limit, the limit's mean duty, the step's mean load [W]."""
        f_reduced = run.reduced_fraction if run.T_reduced_mean_C is not None else 0.0
        f_full = max(0.0, run.runtime_fraction - f_reduced) if run.T_full_mean_C is not None else 0.0
        q_reduced = limit.duty(run.T_reduced_mean_C) if run.T_reduced_mean_C is not None else 0.0
        return f_full, f_reduced, q_reduced, f_full * q_full + f_reduced * q_reduced

    def equivalent_fraction(load: float, q: float) -> float:
        """Run time at duty ``q`` that carries the step's mean load: what the stretch's source sees."""
        return min(1.0, load / q) if q > 0.0 else 1.0

    def delivers(cycle: Mapping[str, Any], q: float) -> bool:
        """Whether the cycle runs as the events took its stretch: at the duty ``q``, under no other limit.

        It delivers ``q`` to :data:`DUTY_MATCH_RTOL`, and the limit it names
        as the one holding it (``capacity_binding``), if any, is this one --
        what :func:`tmhp.compressor_envelope.condensing_stretch` asks of the
        three cycles that qualify the stretch.
        """
        binding = cycle.get("capacity_binding")
        return abs(delivered_tank_heat(cycle) - q) <= DUTY_MATCH_RTOL * q and (
            not binding or binding == BINDING_CONDENSING
        )

    provisional = simulate_thermostat_step(Q_on=Q_request, **on_limit)
    if provisional.T_on_mean_C is None:
        return provisional, None
    f_full, _, _, load = stretches(provisional, Q_request)
    full_result: dict | None = None
    q_full = Q_request
    if f_full > 0.0:
        assert provisional.T_full_mean_C is not None
        T_eval = provisional.T_full_mean_C
        fraction = equivalent_fraction(load, Q_request)
        full_result = solve_cycle(T_eval, fraction)
        q_full = delivered_tank_heat(full_result)
        if not delivers(full_result, Q_request):
            # No operating point at the full duty, or another limit holds the
            # cycle below the request before the tank gets to this one: the
            # stretch above the knee is not this limit's from its start, and
            # the step is resolved without it (with its own cycle solves: the
            # mean and the run time its events give, and the start of the run
            # where the cycle has no operating point at that mean).
            return None
    run = simulate_thermostat_step(Q_on=q_full, **on_limit)
    if run.T_on_mean_C is None:
        return run, full_result
    f_full, f_reduced, q_reduced, load = stretches(run, q_full)
    if f_full > 0.0 and full_result is None:
        # A full-duty stretch the first events did not have: its cycle, read the same way.
        assert run.T_full_mean_C is not None
        full_result = solve_cycle(run.T_full_mean_C, equivalent_fraction(load, q_full))
        if not delivers(full_result, q_full):
            return None
    if f_reduced <= 0.0:
        return run, full_result
    assert run.T_reduced_mean_C is not None
    T_mean = run.T_reduced_mean_C
    fraction = equivalent_fraction(load, q_reduced)
    reduced_result = solve_cycle_at_duty(T_mean, q_reduced, fraction)

    def why(T_C: float, fraction: float) -> str | None:
        """``None`` where the cycle delivers the limit's duty at tank temperature ``T_C``, else what keeps it from it."""
        q = limit.duty(T_C)
        cycle = solve_cycle_at_duty(T_C, q, fraction)
        return None if delivers(cycle, q) else limit_behind(cycle)

    # Another limit that takes over on the stretch: at its mean, or at its hottest tank.
    T_knee = limit.knee_C(q_full)
    T_hot = T_mean if run.T_on_max_C is None else run.T_on_max_C
    span: tuple[float, float, str] | None = None
    if not delivers(reduced_result, q_reduced):
        span = (T_knee, T_mean, limit_behind(reduced_result))
    elif operating_stop is not None and T_hot > T_mean + TEMPERATURE_TOL_K:
        # Always asked: along the stretch the duty falls, and with it the speed, of which no bound speaks.
        reason = why(T_hot, fraction)
        # Another reason there is no news: the stretch ends at this limit's own stop, as without the question.
        span = (T_mean, T_hot, reason) if reason in _TAKES_OVER else None
    if span is not None:
        if operating_stop is None or span[2] not in _TAKES_OVER:
            # No operating point on the limit, or a limit a hotter tank does
            # not tighten holds the cycle off the duty the events integrated.
            return None
        if span[0] == T_knee and why(T_knee, fraction) is not None:
            return None  # it governs the stretch from its start
        stops, at, known = operating_stop.on_stretch(), operating_stop.key, span
        found_at: list[tuple[float, float]] = []

        def solved_for(f: float) -> SourceTrial:
            """The step that ends where the other limit takes over, its stretch against the source of a run of ``f``."""
            if source_drop_K is not None:
                stops.at_source((at, f))
            first = f == fraction
            low, high, why_high = known if first else (T_knee, T_hot, None)
            near = None if first else extrapolated_stop(found_at, f)
            found = stops.find(lambda T: stops.refusal(T, lambda T_C: why(T_C, f)), low, high, why_high, near)
            stop_C, reason = (T_WATER_BOIL_C, None) if found is None else found
            if reason is not None and reason not in STOP_REASON_OF_LIMIT:
                return SourceTrial(0.0, None, None)
            if not first and stop_C <= T_knee:
                return SourceTrial(0.0, None, None)
            found_at.append((f, stop_C))
            its_run = simulate_thermostat_step(
                Q_on=q_full, **{**on_limit, "T_limit_C": stop_C, "close_every_hold": True}
            )
            f_full, f_reduced, q_reduced, load = stretches(its_run, q_full)
            if its_run.T_on_mean_C is None or its_run.T_reduced_mean_C is None or f_reduced <= 0.0:
                off = its_run.T_on_mean_C is None
                return SourceTrial(0.0, None, (its_run, None, 0.0, 0.0, 0.0, reason) if off else None)
            cycle = solve_cycle_at_duty(its_run.T_reduced_mean_C, q_reduced, f)
            if not delivers(cycle, q_reduced):
                return SourceTrial(0.0, None, None)
            gives = equivalent_fraction(load, q_reduced)
            return SourceTrial(gives, cycle, (its_run, cycle, f_full, f_reduced, q_reduced, reason))

        trial = solved_for(fraction)
        if trial.step is None:
            return None
        if source_drop_K is not None:
            matched = match_run_time(solved_for, fraction, source_drop_K, trial, above_freezing_K)
            trial = trial if matched.step is None else matched
        run, ended, f_full, f_reduced, q_reduced, reason = trial.step
        if run.limit_stop and reason is not None:
            run = _hold_that_follows(run, kwargs, held_prev)
            run = dataclasses.replace(run, limit_stop_reason=STOP_REASON_OF_LIMIT[reason])
        if ended is None:
            return run, full_result
        reduced_result = ended
    q_delivered = delivered_tank_heat(reduced_result)
    if q_delivered > q_reduced:
        # The cycle has more than it was asked for (within the tolerance: the
        # compressor at its lowest speed near the stop). Its rates are taken at
        # the duty the events integrated, so that the stretch puts no more
        # heat into the tank than they took; the run times are theirs.
        reduced_result = _rates_at_duty(reduced_result, q_reduced / q_delivered, rate_keys)
    if full_result is None:
        return run, reduced_result
    return run, merge_running_rows(full_result, f_full, reduced_result, f_reduced, rate_keys)


def _rates_at_duty(cycle: Mapping[str, Any], ratio: float, rate_keys: tuple[str, ...]) -> dict:
    """A copy of ``cycle`` with its rates times ``ratio``: the cycle taken at a duty slightly below its own.

    Every finite value in ``rate_keys`` (heat, power, flows) is scaled; the
    duty the row names as its largest (``Q_max [W]``, written with the heat
    by :func:`tmhp.compressor_envelope.on_condensing_limit`) follows the
    heat. Ratios of rates and state quantities are those of ``cycle``: heat
    over power is still the COP the row reports, and the heat is still the
    refrigerant flow times the enthalpy difference of the row's states,
    because the heat, the power and the flow are scaled together.

    **How far.** The one caller (:func:`_resolve_duty_limited`) passes asked
    over delivered for a cycle on the limit that delivers more than the duty
    asked, and has accepted that cycle only within :data:`DUTY_MATCH_RTOL` of
    it. So ``1 / (1 + DUTY_MATCH_RTOL) <= ratio < 1``: the rates are lowered
    by at most 0.0999 % (0.999001), and a cycle further off withholds the step
    instead. Measured, both holding the tank at the stop with the compressor
    at its speed floor (15 kW R32 air-source units with the dry outdoor coil,
    1200 s steps), the excess is 0.01 %:

    - default speed floor (15 rev/s), 35 °C outdoor, stop at 62.14 °C: asked
      6,126.15 W, the cycle delivers 6,126.76 W, ratio 0.99990;
    - ``rps_min=8``, 45.09 °C outdoor, stop at 62.83 °C: asked 4,634.99 W, the
      cycle delivers 4,635.46 W, ratio 0.99990. Before #278 changed how the
      smallest duty is found, the second case had 0.0992 %, against the
      0.0999 % allowed.

    The size of the excess is how far the smallest continuous duty found for
    the source state (:func:`tmhp.compressor_envelope.smallest_duty_on_condensing_limit`)
    is from what the cycle at the speed floor gives at the stop; the tolerance
    is the bound on it, not a property of the cycle.
    """
    row = dict(cycle)
    for key in rate_keys:
        value = row.get(key)
        if _finite_number(value):
            row[key] = float(value) * ratio  # type: ignore[arg-type]
    if _finite_number(row.get("Q_max [W]")) and "Q_max [W]" not in rate_keys:
        row["Q_max [W]"] = float(row["Q_max [W]"]) * ratio
    return row


#: Ratio keys of a boiler row recomputed from merged rates: (key, heat, power).
_MERGED_RATIOS: tuple[tuple[str, str, str], ...] = (
    ("cop_ref [-]", "Q_ref_tank [W]", "E_cmp [W]"),
    ("cop_sys [-]", "Q_ref_tank [W]", "E_tot [W]"),
)
#: Capacity keys a merged row takes from the stretch on the limit.
_MERGED_CAPACITY_KEYS: tuple[str, ...] = ("capacity_clamped", "capacity_binding", "Q_request [W]")


def merge_running_rows(
    full: Mapping[str, Any], f_full: float, reduced: Mapping[str, Any], f_reduced: float, rate_keys: tuple[str, ...]
) -> dict:
    """Mean running cycle of a step that ran ``f_full`` of it on one cycle and ``f_reduced`` on another.

    Every finite rate in ``rate_keys`` (heat, power, flow) is the
    run-time-weighted mean of the two cycles, so the row times the step's run
    time is the step's energy. ``cop_ref [-]`` and ``cop_sys [-]`` are the
    ratios of the merged heat and power. Every other quantity -- temperatures,
    pressures, speed, efficiencies -- is a state of one machine at one moment
    and has no mean: it is that of the cycle that ran longer (the full-duty
    one at a tie). The capacity keys are those of ``reduced`` (the step ran
    below its request for part of the time) with ``Q_max [W]`` the mean running
    duty, so ``Q_max [W] * runtime_fraction [-]`` is the row's step-average
    heat as on every reduced step.
    """
    total = f_full + f_reduced
    row = dict(full if f_full >= f_reduced else reduced)
    for key in rate_keys:
        a, b = full.get(key), reduced.get(key)
        if _finite_number(a) and _finite_number(b):
            row[key] = (f_full * float(a) + f_reduced * float(b)) / total  # type: ignore[arg-type]
    for key, heat_key, power_key in _MERGED_RATIOS:
        heat, power = row.get(heat_key), row.get(power_key)
        if key in row and _finite_number(heat) and _finite_number(power) and float(power) > 0.0:  # type: ignore[arg-type]
            row[key] = float(heat) / float(power)  # type: ignore[arg-type]
    for key in _MERGED_CAPACITY_KEYS:
        if key in reduced:
            row[key] = reduced[key]
    if _finite_number(row.get("Q_ref_tank [W]")):
        row["Q_max [W]"] = float(row["Q_ref_tank [W]"])
    return row


TANK_BOILING_WARNING = (
    "tank water above 100 °C: the heat pump stops at its upper set point (at the latest at 100 °C) and "
    "the solar collector loops at their storage limit (T_stc_tank_max, 85 °C by default), so this heat "
    "comes from another source: a subsystem that heats the tank without a limit of its own (e.g. a UV "
    "lamp), or a collector storage limit set at 100 °C. "
    "The lumped tank model has no boiling or relief valve; temperatures above 100 °C are not physical."
)


def warn_if_tank_boiling(T_tank_K: float) -> None:
    """Emit :data:`TANK_BOILING_WARNING` when the solved tank is above 100 °C."""
    if T_tank_K - 273.15 > T_WATER_BOIL_C + 1e-6:
        import warnings

        warnings.warn(TANK_BOILING_WARNING, RuntimeWarning, stacklevel=_stacklevel_outside_package())


def step_hp_result(run: InStepRun, cycle_result: dict | None, off_row, keys: tuple[str, ...]) -> dict:
    """The heat-pump part of a step's result row.

    A compressor that ran reports its cycle with the rates in ``keys``
    averaged over the step (:func:`scale_running_rates`); one that was to run
    but had no cycle reports the cycle's off-mode failure row; otherwise
    ``off_row()`` gives the off-mode row. Every row carries
    ``runtime_fraction [-]`` and ``hp_starts [-]``.
    """
    if cycle_result is not None and run.runtime_fraction > 0.0 and cycle_result.get("hp_is_on", False):
        result = scale_running_rates(dict(cycle_result), run.runtime_fraction, keys)
    else:
        result = dict(cycle_result) if cycle_result is not None and run.heat_unavailable else off_row()
        result["runtime_fraction [-]"] = 0.0
    result["hp_starts [-]"] = int(run.starts) if result.get("hp_is_on", False) else 0
    return result


#: ``hp_stop_reason`` of a step the compressor envelope stopped inside
#: (:func:`in_step_stop_reason`).
STOP_CONDENSING_LIMIT: str = "condensing_limit"
#: ``hp_stop_reason`` of a step the boiling cut-out stopped inside.
STOP_BOILING_LIMIT: str = "boiling_limit"
#: ``hp_stop_reason`` of a step that ended at the hottest tank ``T_dis_max`` leaves a duty for.
STOP_DISCHARGE_LIMIT: str = STOP_REASON_OF_LIMIT[DISCHARGE_TEMP_ABOVE_MAX]
#: ``hp_stop_reason`` of a step that ended at the hottest tank ``PR_cycle_max`` leaves a duty for.
STOP_PRESSURE_RATIO_LIMIT: str = STOP_REASON_OF_LIMIT[PR_ABOVE_MAX]
#: Row key of a boiler built with ``condensing_limit_control="reduce_duty"``:
#: the fraction of the step the compressor ran at reduced duty on the
#: condensing limit (``InStepRun.reduced_fraction``; 0 when it did not). It is
#: part of ``runtime_fraction [-]``.
REDUCED_DUTY_FRACTION_KEY: str = "reduced_duty_fraction [-]"
#: Row key of the same boilers: ``None``, or what withheld reduced-duty
#: charging in a step that was therefore resolved as
#: ``condensing_limit_control="stop"`` resolves it and in which the nameplate
#: cut-out acted (``InStepRun.reduced_withheld``;
#: :func:`tmhp.compressor_envelope.condensing_stretch` has the values).
REDUCED_DUTY_WITHHELD_KEY: str = "reduced_duty_withheld"


def in_step_stop_reason(run: InStepRun, T_limit_C: float, run_limit_s: float = math.inf) -> str | None:
    """``hp_stop_reason`` of a step: why a cut-out stopped the compressor, ``None`` if none did.

    The stop is the one the step was resolved with (``run.limit_stop_C``;
    ``T_limit_C``, the cut-out the boiler passed, for a run that does not
    carry it). A tank cut-out below the boiling point, or a coil cut-out (a
    finite ``run_limit_s``), is the envelope stop
    (:data:`STOP_CONDENSING_LIMIT`); otherwise it is the boiling point
    (:data:`STOP_BOILING_LIMIT`). With reduced-duty charging the stop that
    acts is the lower of the boiling point and the tank temperature at which
    the condensing limit leaves the smallest continuous duty, which a boiler
    does not know before the step is resolved: the run says which it was.
    Such a stop is a normal end of the run (no ``failure_reason``): the heat
    pump has charged the tank as far as its compressor allows.
    """
    if not run.limit_stop:
        return None
    if run.limit_stop_reason is not None:
        return run.limit_stop_reason
    if run.limit_stop_C is not None:
        T_limit_C = run.limit_stop_C
    envelope = T_limit_C < T_WATER_BOIL_C or math.isfinite(run_limit_s)
    return STOP_CONDENSING_LIMIT if envelope else STOP_BOILING_LIMIT


def scale_running_rates(result: dict, fraction: float, keys: tuple[str, ...]) -> dict:
    """Turn a running cycle's rates into step averages (in place).

    ``keys`` are the heat, power and flow rates of the heat-pump circuit;
    each finite numeric value is multiplied by ``fraction``. State
    quantities (temperatures, pressures, COP, efficiencies, speed) keep the
    running values. Adds ``runtime_fraction [-]``.
    """
    if fraction != 1.0:
        for key in keys:
            value = result.get(key)
            if _finite_number(value):
                result[key] = float(value) * fraction  # type: ignore[arg-type]
    result["runtime_fraction [-]"] = float(fraction)
    return result


@dataclass(frozen=True)
class CycleSolveOutcome:
    """Outcome of a boiler's evaporator-approach search for one request.

    ``success`` is ``True`` only when the returned approach ``x`` gives a
    cycle that closes both heat exchangers and passes
    :func:`unphysical_cycle_detail`. Otherwise ``x`` is NaN and
    ``failure_reason`` says why (``cycle_invalid``, ``pr_above_max``,
    ``hx_not_converged`` or ``optimizer_failed``); ``detail`` refines
    ``cycle_invalid`` when the cycle existed but was not an operating point.
    ``state`` is the solved cycle state at ``x`` of a successful search.
    """

    success: bool
    x: float
    failure_reason: str
    detail: str | None = None
    state: Mapping[str, Any] | None = field(default=None, compare=False, repr=False)


def _finite_number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(value)


def unphysical_cycle_detail(result: Mapping[str, Any], hp_capacity: float) -> str | None:
    """Explain why a cycle state the solver accepted is not an operating point.

    The boiler solvers accept a cycle once its compressor speed meets the
    requested duty (or clamps onto a speed bound). That acceptance says
    nothing about whether the state itself exists. This check rejects the
    states that cannot be a running machine; ``None`` means the state passes.

    ``"duty_or_power_undefined"``
        Delivered heat or compressor power is non-finite or not positive.
        A running compressor does work on the refrigerant and the condenser
        rejects at least that work, so both must be positive numbers.
    ``"discharge_state_undefined"``
        The compressor discharge temperature or enthalpy is non-finite. The
        delivered heat is ``m_dot * (h_discharge - h_liquid)``; without a
        discharge state that heat has no thermodynamic basis. A low overall
        efficiency at a high pressure ratio produces it: ``h_isen - h_suction``
        is divided by ``eta_ov`` (and multiplied by ``1 - f_loss``) and the
        discharge enthalpy leaves the refrigerant's equation-of-state range.
    ``"min_speed_duty_above_capacity"``
        The compressor clamped onto its speed floor (the request was below
        the duty available there) and yet delivers more than the nameplate
        ``hp_capacity``. Mass flow is proportional to speed, so at
        ``rps_min`` (below the speed at which ``hp_capacity`` is rated) the
        compressor pumps the least refrigerant it can; delivering more heat
        than at the rated speed then needs a specific condensing duty several
        times the rated one. That is the signature of the same efficiency
        collapse, not of a real machine. The condenser cannot carry it
        either: its approach temperature was sized for the requested duty,
        so the surplus has no driving temperature difference across the tank
        heat exchanger. ``hp_capacity`` is the bound because it is the only
        capacity the model knows the machine to have; no tolerance is added
        beyond floating-point noise.
    """
    q = result.get("Q_ref_tank [W]")
    e = result.get("E_cmp [W]")
    if not (_finite_number(q) and _finite_number(e)) or float(q) <= 0.0 or float(e) <= 0.0:  # type: ignore[arg-type]
        return "duty_or_power_undefined"
    for key in ("T_ref_cmp_out [°C]", "h_ref_cmp_out [J/kg]"):
        if key in result and not _finite_number(result[key]):
            return "discharge_state_undefined"
    if result.get("capacity_clamped") == "min" and float(q) > hp_capacity * (1.0 + 1e-9):  # type: ignore[arg-type]
        return "min_speed_duty_above_capacity"
    return None


def delivered_tank_heat(result: Mapping[str, Any]) -> float:
    """Condenser heat a step puts into the tank [W].

    The heat the solved cycle rejects (``Q_ref_tank [W]``), and zero unless
    the compressor actually ran. Never the requested capacity: a request the
    cycle could not meet delivers nothing.
    """
    if not result.get("hp_is_on", False):
        return 0.0
    q = result.get("Q_ref_tank [W]", 0.0)
    return float(q) if _finite_number(q) else 0.0  # type: ignore[arg-type]


def determine_tank_refill_flow(
    dt: float,
    tank_level: float,
    dV_tank_w_out: float,
    V_tank_full: float,
    tank_always_full: bool,
    prevent_simultaneous_flow: bool,
    tank_level_lower_bound: float,
    tank_level_upper_bound: float,
    dV_tank_w_in_refill: float,
    is_refilling: bool,
) -> tuple[float | None, bool]:
    """Determine refill flow rate from current level and operational mode.

    Pure tank-level management: all subsystem-specific flow
    overrides (e.g. STC mains-preheat forced refill) are the
    responsibility of the scenario class via
    ``_run_subsystems`` / ``ctrl.dV_tank_w_in_ctrl``.

    Parameters
    ----------
    dt : float
        Time-step size [s].
    tank_level : float
        Current fractional tank level (0–1).
    dV_tank_w_out : float
        Current outflow rate [m³/s].
    V_tank_full : float
        Tank full volume [m³].
    tank_always_full : bool
        Whether the tank is forced to stay full.
    prevent_simultaneous_flow : bool
        Exclusive-flow mode flag.
    tank_level_lower_bound : float
        Level lower bound for refill trigger.
    tank_level_upper_bound : float
        Level upper bound for refill cut-off.
    dV_tank_w_in_refill : float
        Refill flow rate [m³/s].
    is_refilling : bool
        Whether we are currently in a refill cycle.

    Returns
    -------
    tuple[float | None, bool]
        ``(dV_tank_w_in, is_refilling)``.
        ``None`` means always-full sentinel (no PSF).

    Notes
    -----
    ``dV_tank_w_out`` is the draw expected over the step. The returned
    make-up is a step-average rate:

    * ``tank_always_full=False``: the refill valve is followed through the
      step (:func:`_refill_within_step`). It opens when the falling level
      reaches ``tank_level_lower_bound`` and closes when it is back at
      ``tank_level_upper_bound``, at any point of the step, and admits
      ``dV_tank_w_in_refill`` while open.
    * ``prevent_simultaneous_flow``: no make-up in a step that draws;
      otherwise ``dV_tank_w_in_refill`` until the tank is full.

    Either way a step whose full-rate refill would overshoot the target takes
    the part that reaches it. It used to take none: with
    ``dV_tank_w_in_refill·dt`` above the tank volume (the default 1 L/s at
    any step above 151 s) the tank never refilled. The tank balance then
    limits both flows to what the tank can pass (:func:`limit_tank_flows`).
    """
    lv: float = tank_level
    if not tank_always_full or (tank_always_full and prevent_simultaneous_flow):
        lv = max(
            0.0,
            tank_level - (dV_tank_w_out * dt) / V_tank_full,
        )

    dV_tank_w_in: float = 0.0

    if tank_always_full and prevent_simultaneous_flow:
        if dV_tank_w_out > 0:
            is_refilling = False
        elif lv < 1.0:
            dV_tank_w_in = min(dV_tank_w_in_refill, (1.0 - lv) * V_tank_full / dt)
    elif tank_always_full:
        return None, is_refilling  # sentinel
    else:
        return _refill_within_step(
            dt,
            tank_level,
            dV_tank_w_out,
            V_tank_full,
            tank_level_lower_bound,
            tank_level_upper_bound,
            dV_tank_w_in_refill,
            is_refilling,
        )

    return dV_tank_w_in, is_refilling


LEVEL_TOL: float = 1e-6
"""Width of the refill bounds [-]: a level within it of a bound is on it."""


def _refill_within_step(
    dt: float,
    level: float,
    dV_out: float,
    V_tank_full: float,
    lo: float,
    hi: float,
    dV_refill: float,
    refilling: bool,
) -> tuple[float, bool]:
    """Refill valve of a level-varying tank followed through one step.

    The level falls at ``dV_out/V`` (the step's expected draw); the valve
    opens when it reaches ``lo`` and closes at ``hi``, at any point of the
    step, and admits ``dV_refill`` while open. Returns the step-average
    make-up rate and the valve state at the step end. Following the events
    makes the refilled volume, and so the level at each step end, the same
    for any step length (a valve that opened on the level expected at the
    step end filled earlier and more at long steps).
    """
    t = 0.0
    vol_in = 0.0
    for _ in range(1000):
        rem = dt - t
        if rem <= 0.0:
            break
        if refilling and level >= hi - LEVEL_TOL:
            # Carried in open but already at (or above) the upper bound: the
            # previous step latched the valve on its start-temperature draw
            # and solved a smaller one. Close it; a closing time computed
            # from here would be negative.
            refilling = False
            continue
        if refilling:
            net = dV_refill - dV_out
            t_close = (hi - level) * V_tank_full / net if net > 0.0 else math.inf
            if t_close >= rem:
                vol_in += dV_refill * rem
                level += net * rem / V_tank_full
                break
            vol_in += dV_refill * t_close
            t += t_close
            level, refilling = hi, False
        else:
            if level < lo - LEVEL_TOL:
                refilling = True
                continue
            t_open = max(0.0, level - lo) * V_tank_full / dV_out if dV_out > 0.0 else math.inf
            if t_open >= rem:
                break
            t += t_open
            level, refilling = lo, True
    else:
        # Valve cycling faster than the step resolves (a band far narrower than
        # one step of draw): it passes the draw, holding the level.
        vol_in += dV_out * (dt - t)
    if refilling and level >= hi - LEVEL_TOL:
        refilling = False
    return vol_in / dt, refilling


TANK_LEVEL_MIN: float = 0.001
"""Lowest fill level of a tank whose level varies [-].

A level-varying tank (``tank_always_full=False``, or
``prevent_simultaneous_flow``) keeps this much water: a draw that would take
it lower is cut to the water above it plus the step's make-up, and the cut
is reported as unmet hot water (``dV_mix_w_out_unmet [m3/s]``). The value is
the floor the tank heat capacity used to be clamped to; the clamp now has the
water behind it, so it no longer creates energy.
"""


def limit_tank_flows(
    tank_level: float,
    dV_tank_w_in: float,
    dV_tank_w_out: float,
    dt: float,
    V_tank_full: float,
    level_min: float = TANK_LEVEL_MIN,
    level_max: float = 1.0,
) -> tuple[float, float, float]:
    """Make-up and draw a tank can pass in one step, and its end level.

    The draw takes no more than the water above ``level_min`` plus the
    make-up over the step; the make-up adds no more than the room below
    ``level_max`` plus the draw. The end level is
    ``tank_level + (dV_in - dV_out)·dt / V_tank_full`` and stays within
    ``[level_min, level_max]`` (a tank already below ``level_min`` is not
    drawn from until the make-up lifts it).

    Returns
    -------
    tuple[float, float, float]
        ``(dV_tank_w_in, dV_tank_w_out, level_next)`` [m³/s, m³/s, -].
    """
    # Neither port runs backwards.
    dV_tank_w_in = max(0.0, dV_tank_w_in)
    dV_tank_w_out = max(0.0, dV_tank_w_out)
    room_out = (tank_level - level_min) * V_tank_full / dt
    dV_out = min(dV_tank_w_out, max(0.0, room_out + dV_tank_w_in))
    room_in = (level_max - tank_level) * V_tank_full / dt
    dV_in = min(dV_tank_w_in, max(0.0, room_in + dV_out))
    level_next = tank_level + (dV_in - dV_out) * dt / V_tank_full
    # Round-off only: the limits above already keep the level in range.
    level_next = min(level_max, max(min(level_min, tank_level), level_next))
    return dV_in, dV_out, level_next


@dataclass(frozen=True)
class TankStepFlows:
    """Tank-side flows of one step at the end-of-step tank temperature.

    Attributes
    ----------
    alp : float
        Mixing-valve hot share at the end-of-step tank temperature [-].
    dV_tank_w_out : float
        Hot water leaving the tank for the mixing valve [m³/s].
    dV_tank_w_in : float
        Make-up water entering the tank [m³/s].
    level_next : float
        End-of-step fill level [-].
    dV_mix_w_out : float
        Mixed water delivered at the set point [m³/s]: the demand, less what
        the tank could not supply.
    dV_mix_w_out_unmet : float
        Mixed-water demand the tank could not supply [m³/s] (a level-varying
        tank at :data:`TANK_LEVEL_MIN`).
    """

    alp: float
    dV_tank_w_out: float
    dV_tank_w_in: float
    level_next: float
    dV_mix_w_out: float
    dV_mix_w_out_unmet: float

    def as_flow_state(self) -> dict[str, float]:
        """The flows as the ``flow_state`` dict the source boilers report from.

        ``dV_mix_w_out`` is the delivered mixed water and ``dV_mix_sup_w_in``
        the mains water the valve added to it.
        """
        return {
            "alp": self.alp,
            "dV_mix_w_out": self.dV_mix_w_out,
            "dV_tank_w_out": self.dV_tank_w_out,
            "dV_tank_w_in": self.dV_tank_w_in,
            "dV_mix_sup_w_in": (1.0 - self.alp) * self.dV_mix_w_out,
            "dV_mix_w_out_unmet": self.dV_mix_w_out_unmet,
        }


def tank_step_flows(
    T_next_K: float,
    ctx: StepContext,
    ctrl: ControlState,
    dt: float,
    T_sup_w_K: float,
    T_mix_w_out_K: float,
    V_tank_full: float,
) -> TankStepFlows:
    """Tank flows and end level of a step whose tank ends at ``T_next_K``.

    The mixing valve takes the hot share ``alp`` of the demand
    ``ctx.dV_mix_w_out`` from the tank at the end-of-step temperature
    (implicit, as :func:`tank_mass_energy_residual`). An always-full tank
    (``ctrl.dV_tank_w_in_ctrl is None``) takes in what it gives and keeps its
    level. A level-varying tank takes in ``ctrl.dV_tank_w_in_ctrl`` and both
    flows pass :func:`limit_tank_flows`; a draw it cuts delivers
    proportionally less mixed water, at the same set point.
    """
    den: float = max(1e-6, T_next_K - T_sup_w_K)
    alp: float = min(1.0, max(0.0, (T_mix_w_out_K - T_sup_w_K) / den))
    dV_out_request: float = alp * ctx.dV_mix_w_out
    if ctrl.dV_tank_w_in_ctrl is None:
        return TankStepFlows(alp, dV_out_request, dV_out_request, ctx.tank_level, ctx.dV_mix_w_out, 0.0)
    dV_in, dV_out, level_next = limit_tank_flows(
        ctx.tank_level, float(ctrl.dV_tank_w_in_ctrl), dV_out_request, dt, V_tank_full
    )
    delivered = ctx.dV_mix_w_out
    if dV_out < dV_out_request:
        delivered = ctx.dV_mix_w_out * dV_out / dV_out_request
    return TankStepFlows(alp, dV_out, dV_in, level_next, delivered, ctx.dV_mix_w_out - delivered)


def tank_mass_energy_residual(
    x: list[float],
    ctx: StepContext,
    ctrl: ControlState,
    dt: float,
    T_tank_w_in_K: float,
    T_sup_w_K: float,
    T_mix_w_out_K: float,
    C_tank: float,
    UA_tank_wall: float,
    V_tank_full: float,
    subsystems: dict[str, Subsystem],
    sub_states: dict[str, dict],
    T_sur_K: float | None = None,
) -> list[float]:
    """Energy and mass balance residuals at T^{n+1}.

    The 3-way mixing valve ratio α(T) makes the outflow a
    nonlinear function of T^{n+1}, requiring ``fsolve``.

    The energy residual is the conservative implicit balance
    ``C_tank·(L1·T1 - L0·T0) = dt·(Q + ρc·(V̇_in·T_in - V̇_out·T1) - UA·(T1 - T_sur))``
    with ``L1 = L0 + (V̇_in - V̇_out)·dt/V``. An always-full tank keeps
    ``L1 = L0``. A level-varying tank (``ctrl.dV_tank_w_in_ctrl`` set) takes
    ``L1`` and both flows from :func:`tank_step_flows` at ``T1``, so the
    water the balance adds or removes is the water that flows; the draw
    stops at :data:`TANK_LEVEL_MIN` and the make-up at full. The envelope
    loss ``UA·(T1 - T_sur)`` does not depend on the level.

    Subsystem energy contributions and tank-inlet temperature
    overrides are read from ``sub_states``.

    Parameters
    ----------
    x : list[float]
        ``[T_next_K, level_next]``. For a level-varying tank ``level_next``
        enters only the mass residual (the energy residual uses the level its
        flows give).
    ctx : StepContext
        Current-step immutable context.
    ctrl : ControlState
        Current-step HP control decisions.
    dt : float
        Time-step size [s].
    T_tank_w_in_K : float
        Mains water inlet temperature [K].
    T_sup_w_K : float
        Mains water supply temperature [K] (for mixing valve).
    T_mix_w_out_K : float
        Target mixing-valve outlet temperature [K].
    C_tank : float
        Tank thermal capacitance [J/K].
    UA_tank_wall : float
        Tank overall heat-loss coefficient [W/K] (shell/insulation envelope).
    V_tank_full : float
        Tank full volume [m³].
    subsystems : dict[str, Subsystem]
        Registered subsystem instances.
    sub_states : dict[str, dict]
        Per-subsystem state dicts from ``step()``.
    T_sur_K : float | None
        Surrounding temperature [K]. If None, defaults to ctx.T0_K.

    Returns
    -------
    list[float]
        ``[r_energy, r_mass]``.
    """
    T_next: float = x[0]
    level_next: float = x[1]

    if ctrl.dV_tank_w_in_ctrl is None:
        # Always full: the make-up equals the draw and the level holds.
        den: float = max(1e-6, T_next - T_sup_w_K)
        alp: float = min(
            1.0,
            max(0.0, (T_mix_w_out_K - T_sup_w_K) / den),
        )
        dV_tank_w_out: float = alp * ctx.dV_mix_w_out
        dV_tank_w_in: float = dV_tank_w_out

        r_mass: float = level_next - ctx.tank_level - (dV_tank_w_in - dV_tank_w_out) * dt / V_tank_full

        C_curr: float = C_tank * max(TANK_LEVEL_MIN, ctx.tank_level)
        C_next: float = C_tank * max(TANK_LEVEL_MIN, level_next)
    else:
        # Level varies: the mass the energy balance carries comes from the
        # same flows it uses (the draw at T^{n+1}, limited to what the tank
        # holds), so the end level is computed here and ``x[1]`` only enters
        # the mass residual. ``max`` guards a start below TANK_LEVEL_MIN only.
        flows = tank_step_flows(T_next, ctx, ctrl, dt, T_sup_w_K, T_mix_w_out_K, V_tank_full)
        dV_tank_w_out = flows.dV_tank_w_out
        dV_tank_w_in = flows.dV_tank_w_in
        r_mass = level_next - flows.level_next
        C_curr = C_tank * max(TANK_LEVEL_MIN, ctx.tank_level)
        C_next = C_tank * max(TANK_LEVEL_MIN, flows.level_next)
    T_sur_K = T_sur_K if T_sur_K is not None else ctx.T0_K
    Q_loss: float = UA_tank_wall * (T_next - T_sur_K)

    # Effective tank inlet temperature
    # (subsystems may override, e.g. mains preheat)
    T_in_eff: float = T_tank_w_in_K
    for s in sub_states.values():
        override: float | None = s.get(
            "T_tank_w_in_override_K",
        )
        if override is not None:
            T_in_eff = override
            break

    Q_flow_net: float = c_w * rho_w * (dV_tank_w_in * T_in_eff - dV_tank_w_out * T_next)

    # Subsystem energy contributions
    # (e.g. STC tank-circuit heat gain, pump heat)
    Q_sub_total: float = 0.0
    E_sub_total: float = 0.0
    for name in subsystems:
        ss: dict = sub_states.get(name, {})
        Q_sub_total += ss.get("Q_contribution", 0.0)
        E_sub_total += ss.get("E_subsystem", 0.0)

    Q_total: float = ctrl.Q_heat_source + E_sub_total + Q_sub_total + Q_flow_net
    r_energy: float = C_next * T_next - C_curr * ctx.T_tank_w_K - dt * (Q_total - Q_loss)

    # Scale to prevent fsolve Jacobian singularity (r_energy is O(1e5) while r_mass is O(1))
    r_energy_scaled = r_energy / C_tank

    return [r_energy_scaled, r_mass]
