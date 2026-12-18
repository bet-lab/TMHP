"""Every figure in the models' constructor argument entries, read off the docstrings and checked against the code.

The API reference renders each model's ``__init__`` docstring: the text before the first group, and each
argument's meaning in the tables (:mod:`tmhp._constructor_docs`). A figure there is read off the docstring through
:func:`~tmhp._constructor_docs.parse_groups`, by the argument's name and a short exact phrase with ``{}`` where the
figure stands, and checked against the code:

* a value (:class:`Bound` with ``value``): what the code gives, from the constructed model, a module constant or
  a run, compared at the digits the page shows (:func:`tests._docs_figures.quotes`);
* a rule (:class:`Bound` with ``rule``): the figures go into a check of what the code does with them, for
  instance that the constructor refuses a value just outside an interval the entry states and takes its closed
  ends.

A figure that states nothing about the code (a standard's name or edition, a citation, a quantity's definition)
is listed in :data:`EXEMPT` with the reason. The last tests count the figures of every entry and intro and require
each to be bound or exempt exactly once, so that a new figure cannot appear unchecked; and they check that the
result literals and result columns the meanings name are ones the code can emit.
"""

from __future__ import annotations

import ast
import contextlib
import functools
import inspect
import io
import math
import re
import warnings
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import scipy.optimize

import tmhp
import tmhp.compressor_efficiency
import tmhp.g_function
from tmhp import (
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPump,
    GroundSourceHeatPumpBoiler,
    WaterSourceHeatPumpBoiler,
)
from tmhp._constructor_docs import parse_groups
from tmhp.air_properties import air_heat_capacity_rate
from tmhp.compressor_envelope import (
    CONDENSING_PRESSURE_MAX_REDUCED,
    DISCHARGE_TEMP_MAX_C,
    DISCHARGE_TEMP_MAX_DEFAULT_C,
    QUALITY_KEY,
    RATED_SPEED_SEARCH_MAX,
    SUPERHEAT_KEY,
    X_SUCTION_MIN,
    X_SUCTION_MIN_DEFAULT,
    default_condensing_temp_max,
    default_discharge_temp_max,
)
from tmhp.constants import water_viscosity
from tmhp.default_inputs import estimate_hx_UA, hx_duty_per_nameplate
from tmhp.defrost import DefrostModel, outdoor_humidity
from tmhp.dynamic_context import DutyLimit, simulate_thermostat_step
from tmhp.ground_defaults import (
    BOREHOLE_DESIGN_LINEAR_LOAD,
    LAMINAR_REYNOLDS_LIMIT,
    RATED_SOURCE_HEAT_FRACTION,
)
from tmhp.heat_exchanger import T_TRIPLE_WATER_K, resolve_fan_flow_limits
from tmhp.hx_fan import calc_fan_power_from_dV_fan
from tmhp.pump import WATT_PER_TON
from tmhp.reference_state import RATING_STANDARDS
from tmhp.source_fluid import PROPERTY_REFERENCE_C, WATER

from ._docs_figures import NUMBER, flat, quotes, value

MODELS: dict[str, type] = {
    "ASHPB": AirSourceHeatPumpBoiler,
    "ASHP": AirSourceHeatPump,
    "GSHP": GroundSourceHeatPump,
    "GSHPB": GroundSourceHeatPumpBoiler,
    "WSHPB": WaterSourceHeatPumpBoiler,
}
ALL = tuple(MODELS)
BOILERS = ("ASHPB", "GSHPB", "WSHPB")
GROUND = ("GSHP", "GSHPB")
#: The "argument" of the text before the first group.
INTRO = "(intro)"

#: A figure as the count reads it: a number, with its sign, that is not the tail of a word or of another number.
FIGURE = re.compile(r"(?<![\w.])[-−]?\d+(?:\.\d+)?")
#: Inline code, where a number is code and not a figure of the text.
CODE = re.compile(r"``.*?``")


# ---------------------------------------------------------------------------
# The docstrings
# ---------------------------------------------------------------------------


@functools.cache
def text(scope: str, arg: str) -> str:
    """The meaning of ``arg`` (or the intro) of ``scope`` as one line, as parse_groups reads it."""
    intro, groups = parse_groups(MODELS[scope].__init__.__doc__ or "")
    if arg == INTRO:
        lines: tuple[str, ...] | list[str] = intro
    else:
        lines = next(entry.meaning for group in groups for entry in group.entries if entry.name == arg)
    return flat(" ".join(line.strip() for line in lines)).strip()


def entries() -> Iterator[tuple[str, str]]:
    for scope, model in MODELS.items():
        yield scope, INTRO
        for group in parse_groups(model.__init__.__doc__ or "")[1]:
            for entry in group.entries:
                yield scope, entry.name


def figures(scope: str, arg: str) -> list[re.Match[str]]:
    """The figures of a text: numbers outside inline code (masked, so that offsets stay those of the text)."""
    masked = CODE.sub(lambda match: " " * len(match.group()), text(scope, arg))
    return list(FIGURE.finditer(masked))


def read(scope: str, arg: str, template: str) -> list[tuple[str, int]]:
    """The figures at the ``{}`` of ``template`` in the entry, with their offsets; the phrase occurs exactly once."""
    pattern = NUMBER.join(re.escape(part) for part in flat(template).split("{}"))
    found = list(re.finditer(pattern, text(scope, arg)))
    assert len(found) == 1, f"{scope} {arg}: the phrase {template!r} occurs {len(found)} times"
    match = found[0]
    return [(match.group(i), match.start(i)) for i in range(1, (match.re.groups or 0) + 1)]


# ---------------------------------------------------------------------------
# The models
# ---------------------------------------------------------------------------


@contextlib.contextmanager
def quiet() -> Iterator[None]:
    with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("ignore")
        yield


def build(scope: str, **kwargs: Any) -> Any:
    with quiet():
        return MODELS[scope](**kwargs)


@functools.cache
def default(scope: str) -> Any:
    return build(scope)


#: A steady call of each model at an ordinary point.
CALLS: dict[str, dict[str, float]] = {
    "ASHPB": dict(T_tank_w=55.0, T0=7.0, Q_ref_tank=10_000.0),
    "ASHP": dict(Q_r_iu=3_000.0, T0=35.0),
    "GSHP": dict(Q_r_iu=3_000.0, T0=25.0),
    "GSHPB": dict(T_tank_w=55.0, T_source=5.0, Q_ref_tank=6_000.0),
    "WSHPB": dict(T_tank_w=55.0, T_source=10.0, Q_ref_tank=6_000.0),
}


def steady(scope: str, model: Any) -> dict[str, Any]:
    with quiet():
        return model.analyze_steady(**CALLS[scope])


def running(result: dict[str, Any]) -> bool:
    return bool(result["hp_is_on"])


@functools.cache
def discharge_limit(scope: str) -> float:
    """A ``T_dis_max`` 12 K below the discharge of the uncontrolled point: the control has to wet the suction."""
    return float(steady(scope, default(scope))["T_ref_cmp_out [°C]"]) - 12.0


def controlled(scope: str, x_suction_min: float) -> dict[str, Any]:
    return steady(scope, build(scope, T_dis_max=discharge_limit(scope), x_suction_min=x_suction_min))


@functools.cache
def superheat_when_wet(scope: str) -> float:
    """The suction superheat of a point the discharge-temperature control holds with a wet suction."""
    result = controlled(scope, 0.5)
    assert running(result) and result[QUALITY_KEY] < 1.0, result
    return float(result[SUPERHEAT_KEY])


def superheat_only(scope: str, x_suction_min: float) -> None:
    """``x_suction_min`` = the figure: where the control needs a wet suction, it does not wet it."""
    assert superheat_when_wet(scope) == 0.0  # the point needs a wet suction
    result = controlled(scope, x_suction_min)
    assert not running(result) or result[QUALITY_KEY] == 1.0, result


def capped_superheat(scope: str) -> float:
    """The superheat when the approach less ``dT_hx_min`` is negative."""
    result = steady(scope, build(scope, dT_hx_min=60.0))
    assert running(result), result
    return float(result[SUPERHEAT_KEY])


def ua_with_air(arg: str, stratum: str, mode: str | None, flow: str) -> Callable[..., None]:
    """The default conductance ``arg`` is the estimate for air at the figure [°C] at the rated airflow."""

    def rule(scope: str, T_air: float) -> None:
        model = default(scope)
        ratio = 1.0 if mode is None else hx_duty_per_nameplate(stratum, mode)
        C = air_heat_capacity_rate(getattr(model, flow), T_air)
        estimate = estimate_hx_UA(stratum, duty=ratio * model.hp_capacity, heat_capacity_rate=C)
        assert getattr(model, arg) == pytest.approx(estimate.value, rel=1e-9), (arg, T_air)

    return rule


def rating(family: str, mode: str) -> tuple[float, float]:
    standard = RATING_STANDARDS[family][mode]
    return standard.source_T_C, standard.load_T_C


def standard_point(scope: str) -> tuple[float, float]:
    """The source and load temperatures of the model's own default rating point (a boiler's water outlet)."""
    condition = default(scope).reference_state.condition
    source, load = rating(scope, condition.mode)
    assert condition.source.T_in_C == source
    return source, load


def fan_range() -> tuple[float, float]:
    """The share of the reference airflow the generic ASHRAE curve holds the airflow within."""
    low = resolve_fan_flow_limits(1.0, 0.0, 1.0)[0]
    high = resolve_fan_flow_limits(1.0, 0.0, 10.0)[1]
    return low, high


def fan_power_ratio(scope: str, side: str) -> float:
    """The fan power at the rated airflow over the rated fan power, with the default curve."""
    model = default(scope)
    suffix = {"": "", "ou": "_ou", "iu": "_iu"}[side]
    flow = getattr(model, f"dV{suffix}_fan_a_rated")
    params = getattr(model, f"fan_params{suffix}") if side else model.fan_params
    curve = getattr(model, f"vsd_coeffs{suffix}") if side else model.vsd_coeffs
    power = getattr(model, f"E{suffix}_fan_rated")
    return calc_fan_power_from_dV_fan(flow, params, curve) / power


def missing_power_min_ratio() -> float:
    """The power ratio of a curve that gives none, where its polynomial is negative."""
    curve = dict(c1=-1.0, c2=0.0, c3=0.0, c4=0.0, c5=0.0, curve_type="custom")
    return calc_fan_power_from_dV_fan(1.0, {"fan_ref_flow_rate": 1.0, "fan_ref_power": 1.0}, curve)


def step(x: float, direction: int) -> float:
    """``x`` moved by a gap far below any rounding of a stated bound (1e-9 of its size, at least 1e-9).

    A bound is pinned by values this close on either side, so a figure off by any amount a page could show
    (one in its last digit) fails.
    """
    return x + direction * 1e-9 * max(1.0, abs(x))


def power_min_ratio_range(arg: str, *, raises: bool) -> Callable[..., None]:
    """A solve refuses a ``power_min_ratio`` outside the interval and runs at its ends.

    ``raises``: the entry says the solve raises ValueError; otherwise a refusal may also be a unit left off
    (GroundSourceHeatPump's search catches the error and reports no operating point).
    """

    def attempt(scope: str, ratio: float) -> dict[str, Any]:
        curve = dict(default(scope).__dict__[arg], power_min_ratio=ratio)
        return steady(scope, build(scope, **{arg: curve}))

    def rule(scope: str, low: float, high: float) -> None:
        for outside in (step(low, -1), step(high, 1)):
            if raises:
                with pytest.raises(ValueError, match="power_min_ratio"):
                    attempt(scope, outside)
                continue
            try:
                result = attempt(scope, outside)
            except ValueError as error:
                assert "power_min_ratio" in str(error)
            else:
                assert not running(result), outside
        for end in (low, high):
            assert running(attempt(scope, end)), end

    return rule


def rejects(scope: str, match: str, **kwargs: Any) -> None:
    with pytest.raises(ValueError, match=match):
        build(scope, **kwargs)


def interval(
    arg: str,
    *,
    open_low: bool = False,
    open_high: bool = False,
    take: tuple[bool, bool] = (True, True),
    match: str | None = None,
    others: Callable[[float], dict[str, Any]] | None = None,
) -> Callable[..., None]:
    """The constructor refuses ``arg`` just outside the interval and at an open end, and takes a closed end.

    Each end is pinned from both sides: a value just outside is refused, and the end itself (closed) or a
    value just inside it (open) is taken, so that an end stated too far out or too far in fails.
    ``take`` says which closed ends are taken as they are: an end another rule excludes (a lower fill level
    must lie below the upper one) is pinned by a value just inside it instead. ``others`` gives the other
    arguments for a value.
    """

    def kwargs(v: float) -> dict[str, Any]:
        return {arg: v, **(others(v) if others else {})}

    def rule(scope: str, low: float, high: float) -> None:
        pattern = match or re.escape(arg)
        for outside in (step(low, -1), step(high, 1)):
            rejects(scope, pattern, **kwargs(outside))
        for end, inward, is_open, taken in ((low, 1, open_low, take[0]), (high, -1, open_high, take[1])):
            if is_open:
                rejects(scope, pattern, **kwargs(end))
            build(scope, **kwargs(end if taken and not is_open else step(end, inward)))

    return rule


def at_least(arg: str, match: str | None = None) -> Callable[..., None]:
    """The constructor refuses ``arg`` just below the bound and takes the bound itself."""

    def rule(scope: str, low: float) -> None:
        rejects(scope, match or re.escape(arg), **{arg: step(low, -1)})
        build(scope, **{arg: low})

    return rule


def fractions(arg: str) -> Callable[[float], dict[str, Any]]:
    """The other two resistance fractions, sharing what ``arg`` leaves of 1 (within [0, 1])."""
    names = ("ground_hx_fluid_fraction", "ground_hx_refrigerant_fraction", "ground_hx_constant_fraction")
    rest = [name for name in names if name != arg]

    def others(v: float) -> dict[str, Any]:
        share = min(1.0, max(0.0, 1.0 - v))
        return {rest[0]: 0.6 * share, rest[1]: 0.4 * share}

    return others


def fractions_sum(scope: str, total: float) -> None:
    """The fractions are taken when they sum to ``total`` and refused when the sum is off by 1e-9."""
    build(
        scope, ground_hx_fluid_fraction=0.5, ground_hx_refrigerant_fraction=0.3, ground_hx_constant_fraction=total - 0.8
    )
    rejects(
        scope,
        "sum to",
        ground_hx_fluid_fraction=0.5,
        ground_hx_refrigerant_fraction=0.3,
        ground_hx_constant_fraction=step(total, 1) - 0.8,
    )


def mixture_range(scope: str, low: float, high: float) -> None:
    """A mixture name is refused just outside the concentration range and taken at its ends.

    The percentage is written in plain decimals: the name pattern takes no exponent.
    """
    for outside in (step(low, -1), step(high, 1)):
        rejects(scope, "concentration", source_fluid=f"MEG-{outside:.12f}%")
    for end in (low, high):
        build(scope, source_fluid=f"MEG-{end:.12f}%")


def viscosity_at(scope: str, T_C: float) -> None:
    """The design viscosity of the loop liquid (computed ``R_b``, laminar check) is that at the figure [°C]."""
    model = default(scope)
    assert model.mu_bhe_f_design == pytest.approx(model.source_fluid.viscosity(T_C), rel=1e-9), T_C


def design_dT(scope: str) -> float:
    """The loop temperature change at the default flow and the rated source-side heat [K]."""
    model = default(scope)
    fluid = model.source_fluid
    return RATED_SOURCE_HEAT_FRACTION * model.hp_capacity / (fluid.rho * fluid.cp * model.dV_b_f_m3s)


def field_warning(kwargs_at: Callable[[float], dict[str, Any]]) -> Callable[..., None]:
    """A field the caller describes warns above the figure [W/m] of rated source-side heat, and not below it."""

    def warns(scope: str, load: float) -> bool:
        with warnings.catch_warnings(record=True) as caught, contextlib.redirect_stdout(io.StringIO()):
            warnings.simplefilter("always")
            MODELS[scope](**kwargs_at(load))
        return any("W/m" in str(w.message) and "above" in str(w.message) for w in caught)

    def rule(scope: str, limit: float) -> None:
        assert warns(scope, 1.02 * limit)
        assert not warns(scope, 0.98 * limit)

    return rule


def capacity_for(load: float, length: float) -> float:
    """The capacity whose rated source-side heat is ``load`` [W/m] over ``length`` [m]."""
    return load * length / RATED_SOURCE_HEAT_FRACTION


def borefield_default(scope: str, capacity: float) -> Any:
    model = build(scope, hp_capacity=capacity)
    assert model.N_1 * model.N_2 > 1  # the field default, not the single borehole
    return model


def design_load(scope: str, capacity: float) -> float:
    """The constant the default field is sized with [W/m]; the default field keeps within it."""
    model = borefield_default(scope, capacity)
    assert RATED_SOURCE_HEAT_FRACTION * capacity / model.total_borehole_length <= BOREHOLE_DESIGN_LINEAR_LOAD
    return BOREHOLE_DESIGN_LINEAR_LOAD


@functools.cache
def schedule_period(scope: str) -> float:
    """Hours from the start of a run to the next hourly step a one-hour window ``(0, 1)`` lets the compressor run."""
    n = 30
    extra = {"T_source_w_schedule": np.full(n, 10.0)} if scope == "WSHPB" else {}
    kwargs: dict[str, Any] = dict(hp_on_schedule=[(0.0, 1.0)])
    if scope == "GSHPB":
        kwargs["t_max_s"] = 2 * 86_400.0
    model = build(scope, **kwargs)
    with quiet(), contextlib.redirect_stderr(io.StringIO()):
        frame = model.analyze_dynamic(
            n * 3600,
            3600,
            30.0,
            np.full(n, 0.2 / 60.0),  # a draw that keeps the tank calling
            np.full(n, 5.0),
            T_sup_w_schedule=np.full(n, 15.0),
            T_sur_schedule=np.full(n, 20.0),
            **extra,
        )
    on = frame["hp_is_on"].to_numpy(dtype=bool)
    assert on[0]
    return float(np.flatnonzero(on[1:])[0] + 1)


#: The in-step thermostat every boiler runs a step with (dynamic_context.simulate_thermostat_step).
THERMOSTAT = dict(
    T_start_C=50.0,
    call_start=True,
    running_prev=False,
    phase_age_s=math.inf,
    scheduled=True,
    T_lower=60.0,
    T_upper=65.0,
    dt=3600.0,
    C=600_000.0,
    free_heat=((50.0, 0.0), (70.0, 0.0)),
    Q_on=10_000.0,
)


def thermostat(**kwargs: Any) -> Any:
    return simulate_thermostat_step(**{**THERMOSTAT, **kwargs})


def boiling_cutout() -> float:
    """The tank temperature a minimum run time cannot carry a charge past [°C]."""
    run = thermostat(T_start_C=95.0, T_lower=90.0, T_upper=99.0, min_on_time_s=3600.0)
    return 95.0 + run.runtime_fraction * THERMOSTAT["dt"] * THERMOSTAT["Q_on"] / THERMOSTAT["C"]


def no_minimum_run(scope: str, seconds: float) -> None:
    """A compressor that has just started stops at the set point as one with no minimum run time does."""
    kw = dict(T_start_C=64.9, running_prev=True, phase_age_s=0.0)
    assert thermostat(min_on_time_s=seconds, **kw) == thermostat(**kw)


def no_minimum_rest(scope: str, seconds: float) -> None:
    """A compressor that has just stopped starts at a call as one with no minimum rest time does."""
    kw = dict(running_prev=False, phase_age_s=0.0)
    assert thermostat(min_off_time_s=seconds, **kw) == thermostat(min_off_time_s=0.0, phase_age_s=math.inf)


def holds_at_cutout(scope: str, seconds: float) -> None:
    """With this minimum rest time a tank that loses some heat, less than the duty at the cut-out, is held there."""
    limit = DutyLimit(T_zero_C=65.0, K=2_000.0, Q_min=2_000.0)
    loss = ((50.0, -500.0), (70.0, -500.0))
    run = thermostat(
        T_start_C=63.9, T_lower=55.0, T_upper=64.5, free_heat=loss, duty_limit=limit, min_off_time_s=seconds
    )
    assert run.starts == 1 and run.running_end and run.limit_stop


def coil_on_top(scope: str, node: float) -> None:
    """The node ``condenser_node`` names is the one the hot-water draw leaves: the top."""
    model = build(scope, tank_model="stratified", condenser_node=int(node))
    index = int(np.argmax(model._condenser_ua()))
    profile = np.full(model._tank.n, 20.0)
    profile[index] = 60.0
    model._tank.reset(profile)
    assert model._tank.step(1.0, draw_flow=1e-6, T_makeup=20.0)["T_draw_out"] == pytest.approx(60.0, abs=0.01)


def river_temperature() -> float:
    """The temperature [°C] of the water whose viscosity the coil's outside convection takes."""
    source = inspect.getsource(tmhp.g_function.calc_submerged_coil_thermal_resistance)
    mu = float(re.search(r"\bmu_w = ([\d.e-]+)", source).group(1))  # type: ignore[union-attr]
    return float(scipy.optimize.brentq(lambda T: water_viscosity(T) - mu, 0.0, 40.0))


def measured_displacement_cm3() -> float:
    """The displacement of the compressor the default maps were fitted to, as the map module records it [cm³]."""
    doc = tmhp.compressor_efficiency.__doc__ or ""
    return float(re.search(r"points of a (\d+) cm3\s+R290 scroll", doc).group(1))  # type: ignore[union-attr]


def one(values: Any) -> float:
    """The value all of ``values`` share."""
    distinct = set(values)
    assert len(distinct) == 1, distinct
    return float(distinct.pop())


def condensing_defaults(*groups: tuple[str, ...]) -> tuple[float, ...]:
    return tuple(one(default_condensing_temp_max(ref) for ref in group) for group in groups)


def discharge_defaults() -> tuple[float, float]:
    others = [v for ref, v in DISCHARGE_TEMP_MAX_C.items() if ref != "R32"] + [DISCHARGE_TEMP_MAX_DEFAULT_C]
    return default_discharge_temp_max("R32"), one(others)


def quality_default() -> float:
    return one([*X_SUCTION_MIN.values(), X_SUCTION_MIN_DEFAULT])


def attr(name: str) -> Callable[[str], float]:
    return lambda scope: float(getattr(default(scope), name))


def const(number: float) -> Callable[[str], float]:
    return lambda scope: float(number)


# ---------------------------------------------------------------------------
# The rows
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Bound:
    """Figures at the ``{}`` of ``template`` in ``arg`` of ``scope``, checked against the code.

    ``value(scope)`` gives the figures (one number or a tuple), or ``rule(scope, *figures)`` checks what the
    code does with them.
    """

    scope: str
    arg: str
    template: str
    value: Callable[[str], Any] | None = None
    rule: Callable[..., None] | None = None


@dataclass(frozen=True)
class Exempt:
    """Figures that state nothing about the code, with the reason."""

    scope: str
    arg: str
    template: str
    reason: str


def each(scopes: tuple[str, ...], arg: str, template: str, **how: Any) -> list[Bound]:
    return [Bound(scope, arg, template, **how) for scope in scopes]


def exempt(scopes: tuple[str, ...], arg: str, template: str, reason: str) -> list[Exempt]:
    return [Exempt(scope, arg, template, reason) for scope in scopes]


NOT_GSHP = ("ASHPB", "ASHP", "GSHPB", "WSHPB")
#: The refrigerants of the T_cond_max list, as the boilers and the air-to-air unit group them.
CONDENSING_LIST = "(R290 {}, R32, R410A and R407C {}, R134a {}, R1234yf {}, R1234ze(E) {}, R600a {}, R717 {})"
CONDENSING_GROUPS = (
    ("R290",),
    ("R32", "R410A", "R407C"),
    ("R134a",),
    ("R1234yf",),
    ("R1234ze(E)",),
    ("R600a",),
    ("R717",),
)
GSHP_CONDENSING_LIST = "{} for R410A, R32 and R407C, {} for R717, {} for R290 and R1234yf, {} for R134a, {} for R1234ze(E) and {} for R600a"
GSHP_CONDENSING_GROUPS = (
    ("R410A", "R32", "R407C"),
    ("R717",),
    ("R290", "R1234yf"),
    ("R134a",),
    ("R1234ze(E)",),
    ("R600a",),
)
COEFFICIENTS = "``c1`` {}, ``c2`` {}, ``c3`` {}, ``c4`` {}, ``c5`` {} and ``power_min_ratio`` {}."


def curve_values(arg: str) -> Callable[[str], tuple[float, ...]]:
    def value(scope: str) -> tuple[float, ...]:
        curve = getattr(default(scope), arg)
        return tuple(float(curve[key]) for key in ("c1", "c2", "c3", "c4", "c5", "power_min_ratio"))

    return value


BOUND: list[Bound] = [
    # --- intros ---
    Bound("ASHPB", INTRO, "is a {} kW R290 machine", lambda s: default(s).hp_capacity / 1000.0),
    Bound("ASHP", INTRO, "is a {} kW R32 machine", lambda s: default(s).hp_capacity / 1000.0),
    Bound(
        "GSHPB",
        INTRO,
        "is an {} kW R290 machine on one {} m borehole",
        lambda s: (default(s).hp_capacity / 1000.0, default(s).H_b) if default(s).n_boreholes == 1 else None,
    ),
    Bound("WSHPB", INTRO, "is an {} kW R290 machine", lambda s: default(s).hp_capacity / 1000.0),
    # --- superheat, subcooling and the discharge-temperature control ---
    *each(NOT_GSHP, "dT_superheat", "lowers it towards {} when", value=superheat_when_wet),
    Bound("GSHP", "dT_superheat", "lowers it towards {} K while", superheat_when_wet),
    *each(NOT_GSHP, "dT_hx_min", "neither below {}.", value=capped_superheat),
    Bound("GSHP", "dT_hx_min", "and to {} where that is negative", capped_superheat),
    *each(NOT_GSHP, "T_dis_max", "suction superheat towards {} and then", value=superheat_when_wet),
    Bound("GSHP", "T_dis_max", "superheat lowered towards {} K", superheat_when_wet),
    *each(NOT_GSHP, "T_dis_max", "{} for R32 and {} for every other refrigerant", value=lambda s: discharge_defaults()),
    Bound("GSHP", "T_dis_max", "{} for R32 and {} for every other refrigerant", lambda s: discharge_defaults()),
    *each(tuple(MODELS), "T_dis_max", "within [{}, {}]", rule=interval("T_dis_max")),
    *each(NOT_GSHP, "x_suction_min", "once the superheat is {} (wet", value=superheat_when_wet),
    *each(NOT_GSHP, "x_suction_min", "value, {} for every refrigerant", value=lambda s: quality_default()),
    Bound("GSHP", "x_suction_min", "{} for every refrigerant", lambda s: quality_default()),
    *each(NOT_GSHP, "x_suction_min", "{} limits the control to the superheat", rule=superheat_only),
    Bound("GSHP", "x_suction_min", "{} allows the superheat stage only", rule=superheat_only),
    *each(NOT_GSHP, "x_suction_min", "must lie in ({}, {}]", rule=interval("x_suction_min", open_low=True)),
    Bound("GSHP", "x_suction_min", "may use, in ({}, {}]", rule=interval("x_suction_min", open_low=True)),
    # --- compressor ---
    *each(
        ("ASHPB", "ASHP", "GSHPB", "WSHPB"),
        "compressor_scale",
        "one measured {} cm³ R290",
        value=lambda s: measured_displacement_cm3(),
    ),
    *each(
        ("ASHPB", "ASHP", "GSHPB", "WSHPB"),
        "rps_min",
        "(below {} when ``rps_max`` is None)",
        value=const(RATED_SPEED_SEARCH_MAX),
    ),
    *each(NOT_GSHP, "rps_max", "then searched up to {}.", value=const(RATED_SPEED_SEARCH_MAX)),
    Bound("GSHP", "rps_max", "searched up to {}, after", const(RATED_SPEED_SEARCH_MAX)),
    Bound(
        "GSHP",
        "rps_max",
        "at least {} % of the most heat",
        lambda s: 100.0 * (1.0 - GroundSourceHeatPump._CEILING_HEAT_RTOL),
    ),
    *each(
        ("ASHPB", "ASHP", "GSHPB", "WSHPB"), "PR_cycle_min", "Must be at least {} and", rule=at_least("PR_cycle_min")
    ),
    *each(NOT_GSHP, "T_cond_max", CONDENSING_LIST, value=lambda s: condensing_defaults(*CONDENSING_GROUPS)),
    Bound("GSHP", "T_cond_max", GSHP_CONDENSING_LIST, lambda s: condensing_defaults(*GSHP_CONDENSING_GROUPS)),
    *each(NOT_GSHP, "T_cond_max", "dew point at {} of the critical", value=const(CONDENSING_PRESSURE_MAX_REDUCED)),
    Bound("GSHP", "T_cond_max", "dew point at {} times the critical", const(CONDENSING_PRESSURE_MAX_REDUCED)),
    # --- rating conditions ---
    Bound(
        "ASHPB",
        "rated_condition",
        "(outdoor air at {} °C, water leaving the tank heat exchanger at {} °C)",
        standard_point,
    ),
    Bound(
        "ASHPB",
        "rated_condition",
        "is sized with air at {} °C whatever",
        rule=ua_with_air("UA_ou_rated", "outdoor_coil|fin_tube|evaporating", "heating", "dV_fan_a_rated"),
    ),
    Bound("ASHP", "rated_condition", "T1 cooling (outdoor air at {} °C, indoor air at {} °C)", standard_point),
    Bound(
        "ASHP", "rated_condition", "H1 (outdoor air at {} °C, indoor air at {} °C)", lambda s: rating("ASHP", "heating")
    ),
    Bound(
        "ASHP",
        "rated_condition",
        "take air at {} °C and {} °C whatever",
        rule=lambda s, cooling, heating: (
            ua_with_air("UA_ou_rated", "outdoor_coil|fin_tube|condensing", "cooling", "dV_ou_fan_a_rated")(s, cooling),
            ua_with_air("UA_ou_evap_rated", "outdoor_coil|fin_tube|evaporating", "cooling", "dV_ou_fan_a_rated")(
                s, heating
            ),
        ),
    ),
    Bound("GSHP", "rated_condition", "(liquid entering at {} °C, indoor air at {} °C dry bulb)", standard_point),
    Bound(
        "GSHP",
        "rated_condition",
        "point is liquid entering at {} °C and indoor air at {} °C)",
        lambda s: rating("GSHP", "heating"),
    ),
    Bound(
        "GSHPB",
        "rated_condition",
        "(loop liquid entering the ground-loop evaporator at {} °C at ``ground_flow_ref_lpm``, water leaving the tank "
        "heat exchanger at {} °C)",
        standard_point,
    ),
    Bound(
        "WSHPB",
        "rated_condition",
        "(loop liquid entering the evaporator at {} °C, water leaving the tank heat exchanger at {} °C)",
        standard_point,
    ),
    # --- heat exchangers ---
    *each(BOILERS, "UA_tank_hx", "(``m_dot_w_rated`` {})", rule=lambda s, f: _coil_without_flow(s, f)),
    *each(
        BOILERS,
        "UA_tank_hx",
        "when ``m_dot_w_rated`` is {}: None then raises",
        rule=lambda s, f: _no_flow_needs_ua(s, f),
    ),
    *each(BOILERS, "m_dot_w_rated", "{}: no circulating water", rule=lambda s, f: _coil_without_flow(s, f)),
    Bound(
        "ASHPB",
        "UA_ou_rated",
        "with air at {} °C at",
        rule=ua_with_air("UA_ou_rated", "outdoor_coil|fin_tube|evaporating", "heating", "dV_fan_a_rated"),
    ),
    Bound(
        "ASHP",
        "UA_ou_rated",
        "rate of air at {} °C (the outdoor",
        rule=ua_with_air("UA_ou_rated", "outdoor_coil|fin_tube|condensing", "cooling", "dV_ou_fan_a_rated"),
    ),
    Bound(
        "ASHP",
        "UA_ou_evap_rated",
        "and air at {} °C (the outdoor",
        rule=ua_with_air("UA_ou_evap_rated", "outdoor_coil|fin_tube|evaporating", "cooling", "dV_ou_fan_a_rated"),
    ),
    Bound(
        "GSHP",
        "UA_iu_rated",
        "rate of air at {} °C at",
        rule=ua_with_air("UA_iu_rated", "indoor_coil|water_to_air|fin_tube|condensing", None, "dV_iu_fan_a_rated"),
    ),
    *each(("ASHPB", "ASHP"), "outdoor_wet_coil", "frozen below {} °C", value=const(T_TRIPLE_WATER_K - 273.15)),
    Bound("ASHP", "outdoor_wet_coil", "and {} with ``defrost`` off", lambda s: outdoor_humidity(None, None)),
    *each(
        ("ASHPB", "ASHP"), "defrost", "(frost at and below {} °C outdoor air)", value=lambda s: DefrostModel().T_out_max
    ),
    # --- fans ---
    Bound("ASHPB", "dV_fan_a_min", "do not overlap {} to {} of", lambda s: fan_range()),
    Bound("ASHP", "dV_ou_fan_a_min", "do not overlap {} to {} of", lambda s: fan_range()),
    Bound("ASHPB", "dV_fan_a_min", "Must be at least {} and", rule=at_least("dV_fan_a_min", "0 <= min")),
    Bound("ASHP", "dV_ou_fan_a_min", "Must be at least {} and", rule=at_least("dV_ou_fan_a_min", "0 <= min")),
    Bound("ASHPB", "E_fan_rated", "curve gives {} of it", lambda s: fan_power_ratio(s, "")),
    Bound("ASHP", "E_ou_fan_rated", "curve gives {} of it", lambda s: fan_power_ratio(s, "ou")),
    *each(("ASHP", "GSHP"), "E_iu_fan_rated", "curve gives {} of", value=lambda s: fan_power_ratio(s, "iu")),
    Bound("ASHPB", "dP_fan_rated", "None: {}.", attr("dP_fan_rated")),
    Bound("ASHP", "dP_ou_fan_rated", "None: {}.", attr("dP_ou_fan_rated")),
    Bound("ASHP", "dP_iu_fan_rated", "None then takes {}.", attr("dP_iu_fan_rated")),
    Bound("GSHP", "dP_iu_fan_rated", "None then takes {} Pa.", attr("dP_iu_fan_rated")),
    Bound("ASHPB", "eta_fan_rated", "None: {}.", attr("eta_fan_rated")),
    Bound("ASHP", "eta_ou_fan_rated", "None: {}.", attr("eta_ou_fan_rated")),
    *each(("ASHP", "GSHP"), "eta_iu_fan_rated", "None then takes {}.", value=attr("eta_iu_fan_rated")),
    Bound("ASHPB", "eta_fan_rated", "Must lie in ({}, {}].", rule=interval("eta_fan_rated", open_low=True)),
    Bound("ASHP", "eta_ou_fan_rated", "Must lie in ({}, {}].", rule=interval("eta_ou_fan_rated", open_low=True)),
    *each(("ASHP", "GSHP"), "eta_iu_fan_rated", "in ({}, {}], used", rule=interval("eta_iu_fan_rated", open_low=True)),
    Bound("ASHPB", "vsd_coeffs", "``power_min_ratio`` is {},", lambda s: missing_power_min_ratio()),
    Bound("ASHP", "vsd_coeffs_ou", "``power_min_ratio`` is {} (", lambda s: missing_power_min_ratio()),
    *each(
        ("ASHP", "GSHP"), "vsd_coeffs_iu", "missing ``power_min_ratio`` {} (", value=lambda s: missing_power_min_ratio()
    ),
    Bound(
        "ASHP", "vsd_coeffs_ou", "for one outside [{}, {}])", rule=power_min_ratio_range("vsd_coeffs_ou", raises=True)
    ),
    *each(
        ("ASHP", "GSHP"),
        "vsd_coeffs_iu",
        "(it must lie in [{}, {}])",
        rule=power_min_ratio_range("vsd_coeffs_iu", raises=False),
    ),
    Bound("ASHPB", "vsd_coeffs", COEFFICIENTS, curve_values("vsd_coeffs")),
    Bound("ASHP", "vsd_coeffs_ou", COEFFICIENTS, curve_values("vsd_coeffs_ou")),
    Bound("ASHPB", "vsd_coeffs", "within {} to {} of", lambda s: fan_range()),
    Bound("ASHP", "vsd_coeffs_ou", "within {} to {} of", lambda s: fan_range()),
    # --- tank and controls ---
    *each(
        BOILERS,
        "tank_level_lower_bound",
        "Must lie in [{}, {}] and below",
        rule=interval("tank_level_lower_bound", take=(True, False), others=lambda v: dict(tank_always_full=False)),
    ),
    *each(
        BOILERS,
        "tank_level_upper_bound",
        "Must lie in [{}, {}].",
        rule=interval(
            "tank_level_upper_bound",
            take=(False, True),
            others=lambda v: dict(tank_always_full=False, tank_level_lower_bound=0.0),
        ),
    ),
    *each(BOILERS, "hp_on_schedule", "modulo {} h", value=schedule_period),
    *each(BOILERS, "min_on_time_s", "cut-out, {} °C at most", value=lambda s: boiling_cutout()),
    *each(BOILERS, "min_on_time_s", "{}: no minimum.", rule=no_minimum_run),
    *each(BOILERS, "min_off_time_s", "{}: no minimum.", rule=no_minimum_rest),
    *each(BOILERS, "min_off_time_s", "a value of {} holds the tank at the cut-out", rule=holds_at_cutout),
    Bound(
        "GSHPB",
        "tank_model",
        "Courant number of at most {})",
        lambda s: build(s, tank_model="stratified")._tank.max_courant,
    ),
    Bound("GSHPB", "condenser_node", "{} is the top node", rule=coil_on_top),
    # --- ground loop ---
    *[
        row
        for name in ("ground_hx_fluid_fraction", "ground_hx_refrigerant_fraction", "ground_hx_constant_fraction")
        for row in each(GROUND, name, "in [{}, {}]", rule=interval(name, others=fractions(name)))
    ],
    *each(GROUND, "ground_hx_fluid_fraction", "must sum to {} (", rule=fractions_sum),
    *each((*GROUND, "WSHPB"), "source_fluid", "and {} to {} %", rule=mixture_range),
    *each((*GROUND, "WSHPB"), "source_fluid", "CoolProp gives at {} °C;", value=const(PROPERTY_REFERENCE_C)),
    *each(GROUND, "source_fluid", "which freezes at {} °C.", value=lambda s: default(s).source_fluid.T_freeze_C),
    *each(
        (*GROUND, "WSHPB"),
        "source_fluid",
        "freezing point plus {} K",
        value=lambda s: default(s).source_fluid.limit_C - default(s).source_fluid.T_freeze_C,
    ),
    Bound(
        "WSHPB",
        "source_fluid",
        "{} °C for water,",
        lambda s: WATER.limit_C if default(s).source_fluid is WATER else None,
    ),
    Bound("WSHPB", "source_fluid", "its viscosity at {} °C enters", rule=viscosity_at),
    *each(GROUND, "ground_flow_ref_lpm", "temperature by {} K.", value=design_dT),
    Bound("WSHPB", "dV_b_f_lpm", "temperature by {} K (", design_dT),
    Bound(
        "WSHPB",
        "dV_b_f_lpm",
        "({} L/min per kW of water)",
        lambda s: default(s).dV_b_f_m3s * 60_000.0 / (default(s).hp_capacity / 1000.0),
    ),
    *each(GROUND, "ground_flow_ref_lpm", "(Reynolds number below {},", value=const(LAMINAR_REYNOLDS_LIMIT)),
    Bound("WSHPB", "dV_b_f_lpm", "(Reynolds number below {},", const(LAMINAR_REYNOLDS_LIMIT)),
    *each(GROUND, "ground_flow_ref_lpm", "``source_fluid`` at {} °C", rule=viscosity_at),
    Bound("WSHPB", "dV_b_f_lpm", "``source_fluid`` at {} °C", rule=viscosity_at),
    *each((*GROUND, "WSHPB"), "R_b", "its viscosity at {} °C", rule=viscosity_at),
    *each(
        (*GROUND, "WSHPB"),
        "E_pmp",
        "{} W per ton",
        value=lambda s: default(s).E_pmp * WATT_PER_TON / default(s).hp_capacity,
    ),
    *each(
        (*GROUND, "WSHPB"),
        "E_pmp",
        "({} W per kW",
        value=lambda s: default(s).E_pmp / (default(s).hp_capacity / 1000.0),
    ),
    *each(GROUND, "pump_efficiency", "in ({}, {}].", rule=interval("pump_efficiency", open_low=True)),
    # --- borefield and coil ---
    Bound(
        "GSHP",
        "N_1",
        "None: {} when ``N_2`` or ``H_b`` is given.",
        lambda s: one([build(s, H_b=150.0).N_1, build(s, N_2=3).N_1]),
    ),
    Bound("GSHP", "N_1", "one of {} m boreholes", lambda s: borefield_default(s, 20_000.0).H_b),
    Bound("GSHP", "N_1", "within {} W/m;", lambda s: design_load(s, 20_000.0)),
    Bound(
        "GSHP",
        "N_1",
        "caller above {} W/m",
        rule=field_warning(lambda load: dict(N_1=1, N_2=1, hp_capacity=capacity_for(load, 100.0))),
    ),
    Bound("GSHP", "N_2", "None: {} when", lambda s: build(s, N_1=2).N_2),
    Bound("GSHP", "H_b", "None is {} m.", lambda s: one([default(s).H_b, build(s, N_1=2).H_b])),
    Bound("GSHPB", "N_1", "field of {} m boreholes", lambda s: borefield_default(s, 40_000.0).H_b),
    Bound("GSHPB", "N_1", "within {} W/m;", lambda s: design_load(s, 40_000.0)),
    Bound("GSHPB", "N_1", "otherwise {}.", lambda s: one([build(s, N_2=2).N_1, build(s, H_b=150.0).N_1])),
    Bound(
        "GSHPB",
        "N_1",
        "more than {} W/m",
        rule=field_warning(lambda load: dict(N_1=1, hp_capacity=capacity_for(load, 200.0))),
    ),
    Bound("GSHPB", "H_b", "None: {} m,", lambda s: one([default(s).H_b, build(s, N_2=2).H_b])),
    *each(("WSHPB",), "N_1", "None: {}.", value=attr("N_1")),
    *each(("WSHPB",), "N_2", "None: {}.", value=attr("N_2")),
    Bound(
        "WSHPB",
        "H_b",
        "heat is {} W/m,",
        lambda s: RATED_SOURCE_HEAT_FRACTION * 20_000.0 / build(s, hp_capacity=20_000.0).H_b,
    ),
    Bound(
        "WSHPB", "H_b", "and {} otherwise", lambda s: one([default(s).H_b, build(s, hp_capacity=20_000.0, N_1=2).H_b])
    ),
    Bound(
        "WSHPB",
        "H_b",
        "above {} W per metre",
        rule=field_warning(lambda load: dict(H_b=100.0, hp_capacity=capacity_for(load, 100.0))),
    ),
    Bound("WSHPB", "v_river", "at about {} °C", lambda s: river_temperature()),
    *each(GROUND, "t_max_s", "Above {} s the", value=lambda s: build(s, t_max_s=1.0)._gfunc_interp.t_end / 1.5),
    Bound("WSHPB", "T0", "within [{}, {}].", rule=interval("T0")),
]


def _coil_without_flow(scope: str, flow: float) -> None:
    """Without circulating water the tank heat exchanger carries ``UA_tank_hx`` itself per kelvin."""
    assert build(scope, m_dot_w_rated=flow, UA_tank_hx=1000.0).K_tank_hx == 1000.0
    assert default(scope).K_tank_hx < default(scope).UA_tank_hx  # with circulating water it carries less


def _no_flow_needs_ua(scope: str, flow: float) -> None:
    rejects(scope, "m_dot_w_rated", m_dot_w_rated=flow)


EN = "the standard's name and part (EN 14511-2), not a value of the code"
ISO_5151 = "the standard's number (ISO 5151), not a value of the code"
APPENDIX_G = "the standard and method the curve is named after (ASHRAE 90.1 Appendix G Method 2), a citation"
PNNL = "the report number of the curve's source (PNNL-26917), a citation"
DOE = "the name of the program the adjustment comes from (DOE-2.1E), a citation"
TURBULENT = "the exponent that defines a turbulent (quadratic) system resistance, a definition"

EXEMPT: list[Exempt] = [
    *exempt(BOILERS, "rated_condition", "EN {}-{}", EN),
    Exempt("ASHP", "hp_capacity", "ISO {} T1", ISO_5151),
    Exempt("ASHP", "rated_condition", "ISO {} T1", ISO_5151),
    Exempt("ASHP", "UA_ou_rated", "ISO {} T1", ISO_5151),
    Exempt("ASHP", "UA_ou_evap_rated", "ISO {} H1", ISO_5151),
    Exempt(
        "GSHP", "rated_condition", "ISO {}-{}", "the standard's number and part (ISO 13256-1), not a value of the code"
    ),
    Exempt("ASHPB", "vsd_coeffs", "ASHRAE {} Appendix G Method {}", APPENDIX_G),
    Exempt("ASHP", "vsd_coeffs_ou", "ASHRAE {} Appendix G Method {}", APPENDIX_G),
    *exempt(("ASHP", "GSHP"), "vsd_coeffs_iu", "ASHRAE {} Appendix G value", APPENDIX_G),
    Exempt("ASHPB", "vsd_coeffs", "PNNL-{}", PNNL),
    Exempt("ASHP", "vsd_coeffs_ou", "PNNL-{}", PNNL),
    *exempt(("ASHP", "GSHP"), "vsd_coeffs_iu", "PNNL-{}", PNNL),
    *exempt(("ASHPB", "ASHP"), "defrost", "DOE-{}E", DOE),
    *exempt(GROUND, "dp_aux_exponent", "{} describes a turbulent", TURBULENT),
]


def _row_id(row: Bound | Exempt) -> str:
    return f"{row.scope}-{row.arg}-{row.template[:40]}"


# ---------------------------------------------------------------------------
# The tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("row", [pytest.param(row, id=_row_id(row)) for row in BOUND])
def test_a_figure_is_what_the_code_gives(row: Bound) -> None:
    cells = [cell for cell, _ in read(row.scope, row.arg, row.template)]
    what = f"{row.scope} {row.arg}: {row.template!r}"
    if row.rule is not None:
        row.rule(row.scope, *(value(cell) for cell in cells))
        return
    assert row.value is not None
    expected = row.value(row.scope)
    assert expected is not None, what
    numbers = expected if isinstance(expected, tuple) else (expected,)
    assert len(numbers) == len(cells), what
    for cell, number in zip(cells, numbers, strict=True):
        quotes(cell, float(number), what)


@pytest.mark.parametrize("row", [pytest.param(row, id=_row_id(row)) for row in EXEMPT])
def test_an_exempt_figure_is_on_the_page(row: Exempt) -> None:
    assert read(row.scope, row.arg, row.template)
    assert row.reason


def _coverage() -> dict[tuple[str, str], dict[int, list[str]]]:
    """For every entry, each figure's offset -> the kinds ("bound", "exempt") of the rows that read it."""
    covered: dict[tuple[str, str], dict[int, list[str]]] = {}
    for kind, rows in (("bound", BOUND), ("exempt", EXEMPT)):
        for row in rows:
            for _, offset in read(row.scope, row.arg, row.template):
                covered.setdefault((row.scope, row.arg), {}).setdefault(offset, []).append(kind)
    return covered


def test_every_figure_is_bound_or_exempt_once() -> None:
    covered = _coverage()
    unread, twice, not_figures = [], [], []
    for scope, arg in entries():
        found = {match.start(): match.group() for match in figures(scope, arg)}
        rows = covered.get((scope, arg), {})
        unread += [f"{scope} {arg}: {fig!r} at {at}" for at, fig in found.items() if at not in rows]
        twice += [
            f"{scope} {arg}: {found[at]!r} ({kinds})" for at, kinds in rows.items() if len(kinds) > 1 and at in found
        ]
        not_figures += [f"{scope} {arg}: offset {at}" for at in rows if at not in found]
    assert not unread, "figures neither bound nor exempt:\n" + "\n".join(unread)
    assert not twice, "figures read by two rows:\n" + "\n".join(twice)
    assert not not_figures, "rows that read a number inside code:\n" + "\n".join(not_figures)


def test_the_figure_count() -> None:
    """How many figures each model's entries hold, bound and exempt (the count the review reads)."""
    covered = _coverage()
    counts: dict[str, dict[str, int]] = {scope: {"bound": 0, "exempt": 0} for scope in MODELS}
    for (scope, _), rows in covered.items():
        for kinds in rows.values():
            counts[scope][kinds[0]] += 1
    total = sum(len(figures(scope, arg)) for scope, arg in entries())
    assert sum(c["bound"] + c["exempt"] for c in counts.values()) == total
    print(counts, total)


# ---------------------------------------------------------------------------
# Result literals and columns the meanings name
# ---------------------------------------------------------------------------

LITERAL = re.compile(r'``(failure_reason|capacity_clamped|capacity_binding) == "([^"]+)"``')
#: A result column in inline code: a name and a unit in brackets.
COLUMN = re.compile(r"``([A-Za-z_]\w*(?:\[[\w\"']+\])?) \[([^\]]+)\]``")


@functools.cache
def code_strings() -> frozenset[str]:
    """Every string constant in ``src/tmhp`` outside docstrings and other bare string statements."""
    found: set[str] = set()
    for path in Path(tmhp.__file__).parent.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        bare = {
            id(node.value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        }
        found |= {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in bare
        }
    return frozenset(found)


def _named(pattern: re.Pattern[str]) -> list[tuple[str, str, re.Match[str]]]:
    return [(scope, arg, match) for scope, arg in entries() for match in pattern.finditer(text(scope, arg))]


def test_the_result_literals_a_meaning_names_are_ones_the_code_emits() -> None:
    named = _named(LITERAL)
    assert named
    missing = [f"{scope} {arg}: {match.group()}" for scope, arg, match in named if match[2] not in code_strings()]
    assert not missing, missing


def test_the_result_columns_a_meaning_names_are_ones_the_results_can_hold() -> None:
    named = _named(COLUMN)
    assert named
    missing = [
        f"{scope} {arg}: {match.group()}"
        for scope, arg, match in named
        if f"{match[1]} [{match[2]}]" not in code_strings()
    ]
    assert not missing, missing
