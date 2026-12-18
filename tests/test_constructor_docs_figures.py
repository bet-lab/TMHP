"""Every figure in the models' constructor argument entries, read off the docstrings and checked against the code.

The API reference renders each model's ``__init__`` docstring: the text before the first group, and each
argument's meaning in the tables (:mod:`tmhp._constructor_docs`). A figure there is read off the docstring through
:func:`~tmhp._constructor_docs.parse_groups`, by the argument's name and a short exact phrase with ``{}`` where the
figure stands, and checked against the code:

* a value (:class:`Bound` with ``value``): what the code gives, from the constructed model, a module constant or
  a run, rounded to the digits the page shows and compared exactly (:func:`tests._docs_figures.states`);
* a rule (:class:`Bound` with ``rule``): the figures go into a check of what the code does with them, for
  instance that the constructor refuses a value just outside an interval the entry states and takes its closed
  ends.

A figure inside inline code counts too where the code states a formula: its coefficients, exponents and
defaults are bound like any other figure, to the constants or results of the code. Code that is only a name
holds no figure (the digits of ``c1`` or ``N_1`` are part of the name), but a rating label does: the 7 and 55 of
``A7/W55`` are its temperatures (:data:`LABEL`).

A figure that states nothing about the code (a standard's name or edition, a citation, a quantity's definition)
is listed in :data:`EXEMPT` with the reason. A figure in words ("a microsecond", "six", "half") is bound in
:data:`WORDS`, or listed in :data:`WORDS_EXEMPT` where it is part of a name ("single-stage"). The
last tests count the figures of every entry and intro and require each to be bound or exempt exactly once, so that
a new figure cannot appear unchecked; and they check that the result literals and result columns the meanings name
are ones the code can emit.
"""

from __future__ import annotations

import ast
import contextlib
import functools
import inspect
import io
import math
import re
import sys
import warnings
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import scipy.optimize

import tmhp
import tmhp._source_boiler
import tmhp.borehole
import tmhp.compressor_efficiency
import tmhp.compressor_envelope
import tmhp.default_inputs
import tmhp.dynamic_context
import tmhp.g_function
import tmhp.ground_defaults
import tmhp.ground_flow_control
import tmhp.heat_exchanger
import tmhp.hx_fan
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
from tmhp.constants import c_w, mu_w, rho_w, water_viscosity
from tmhp.default_inputs import _hx_stratum, hx_duty_per_nameplate
from tmhp.defrost import DefrostModel, outdoor_humidity
from tmhp.dynamic_context import EVENT_TIME_TOL_S, T_WATER_BOIL_C, DutyLimit, simulate_thermostat_step
from tmhp.ground_defaults import (
    BOREHOLE_DESIGN_LINEAR_LOAD,
    RATED_SOURCE_HEAT_FRACTION,
    calc_borehole_reynolds,
)
from tmhp.heat_exchanger import T_TRIPLE_WATER_K
from tmhp.pump import WATT_PER_TON, PumpPerformanceMap, calc_pipe_pressure_drop
from tmhp.reference_state import RATING_STANDARDS
from tmhp.source_fluid import PROPERTY_REFERENCE_C, WATER

from ._docs_figures import NUMBER, flat, states, value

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

#: A figure as the count reads it: a number, with its sign, that is not the tail of a word or of another number
#: (in inline code too: the digits of a name such as ``c1`` or ``N_1`` are not a figure).
FIGURE = re.compile(r"(?<![\w.])[-−]?\d+(?:\.\d+)?")
#: A rating condition's label (EN 14511's ``A7/W55``: outdoor air 7 °C, water leaving at 55 °C): the temperatures
#: after the letters are figures, although they are the tails of a word.
LABEL = re.compile(r"(?<![\w.])[ABW](-?\d+)/W(\d+)(?![\w.])")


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


def figures(scope: str, arg: str) -> list[tuple[int, str]]:
    """The figures of a text with their offsets, those of the formulas in inline code and of rating labels
    included."""
    meaning = text(scope, arg)
    labels = list(LABEL.finditer(meaning))
    inside = [(match.start(i), match.group(i)) for match in labels for i in (1, 2)]
    plain = [
        (match.start(), match.group())
        for match in FIGURE.finditer(meaning)
        if not any(label.start() <= match.start() < label.end() for label in labels)
    ]
    return sorted(inside + plain)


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


@functools.cache
def barely_wet_limit(scope: str) -> float:
    """A ``T_dis_max`` the control meets with a suction quality just below 1 (about 0.9995).

    The discharge falls about linearly with the suction quality between the dry point at no superheat and the
    wet point :func:`superheat_when_wet` holds; the limit is put 5e-4 of that quality range below the dry one.
    """
    wet = controlled(scope, 0.5)
    dry = steady(scope, build(scope, dT_superheat=0.0, x_suction_min=None))
    T_dry = float(dry["T_ref_cmp_out [°C]"])
    return T_dry - (T_dry - discharge_limit(scope)) * 5e-4 / (1.0 - float(wet[QUALITY_KEY]))


def wet_stage_bounds() -> tuple[float, float]:
    """The suction quality from which the discharge-temperature control has no wet stage, as both of its paths in
    :mod:`tmhp.compressor_envelope` write it: the predicted one (``u_min = min(x_min - 1.0, 0.0)``, the wet
    stage's lowest step) and the bracketing one (``if x_min >= 1.0``: the dry state)."""
    predicted = inspect.getsource(tmhp.compressor_envelope._control_predicted)
    bracketed = inspect.getsource(tmhp.compressor_envelope._control_bracketed)
    lowest = re.findall(r"\bu_min = min\(x_min - ([\d.]+), 0\.0\)", predicted)
    dry = re.findall(r"\bif x_min >= ([\d.]+):", bracketed)
    assert len(lowest) == 1 and len(dry) == 1, (lowest, dry)
    return float(lowest[0]), float(dry[0])


def superheat_only(scope: str, x_suction_min: float) -> None:
    """``x_suction_min`` = the figure keeps the suction dry where a value just below it lets the control wet it.

    The figure is the quality bound of the code itself (:func:`wet_stage_bounds`), which a run cannot pin: a
    bound a hair below it wets the suction by as little. The run shows what the bound does, with a limit that needs
    a suction quality just below 1: 1e-3 below the figure the control wets the suction and the unit runs, and at
    the figure it does not wet it.
    """
    assert wet_stage_bounds() == (x_suction_min, x_suction_min), wet_stage_bounds()
    limit = barely_wet_limit(scope)
    below = steady(scope, build(scope, T_dis_max=limit, x_suction_min=x_suction_min - 1e-3))
    assert running(below) and below[QUALITY_KEY] < 1.0, below
    at = steady(scope, build(scope, T_dis_max=limit, x_suction_min=x_suction_min))
    assert not running(at) or at[QUALITY_KEY] == 1.0, at


@functools.cache
def capped(scope: str) -> tuple[float, float]:
    """The superheat and the subcooling when both approaches less ``dT_hx_min`` are negative.

    The subcooling is the condensing saturation temperature less the temperature entering the expansion valve.
    """
    result = steady(scope, build(scope, dT_hx_min=60.0))
    assert running(result), result
    return float(result[SUPERHEAT_KEY]), float(result["T_ref_cond_sat_l [°C]"] - result["T_ref_exp_in [°C]"])


def capped_floor(scope: str, floor: float) -> None:
    """Superheat and subcooling both stop at the floor when their approaches less ``dT_hx_min`` are negative."""
    assert capped(scope) == (floor, floor), capped(scope)


def ua_with_air(arg: str, stratum: str, mode: str | None, flow: str) -> Callable[..., None]:
    """The default conductance ``arg`` is the leaving-approach law of ``stratum`` (``C ln(1 + Q / (C dT_out))``, as the
    archive states it) for air at the figure [°C] at the rated airflow."""

    def rule(scope: str, T_air: float) -> None:
        model = default(scope)
        ratio = 1.0 if mode is None else hx_duty_per_nameplate(stratum, mode)
        C = air_heat_capacity_rate(getattr(model, flow), T_air)
        law = _hx_stratum(stratum)[1]["law"]
        assert law["kind"] == "leaving_approach", law
        Q = ratio * model.hp_capacity
        assert getattr(model, arg) == pytest.approx(C * math.log1p(Q / (C * law["dT_out_K"])), rel=1e-9), (arg, T_air)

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


@functools.cache
def rated_model(scope: str, mode: str | None) -> Any:
    """The default model, or one rated in ``mode`` where the default is rated in the other mode."""
    model = default(scope)
    if mode is None or model.reference_state.condition.mode == mode:
        return model
    return build(scope, rated_condition={"mode": mode})


def rated_state_point(scope: str, mode: str | None = None) -> tuple[float, float]:
    """The source and load temperatures of the state the model is rated at, as its rating solve took them.

    The source temperature is the one entering the source side. For a boiler the load temperature is the water
    leaving the tank heat exchanger: the water entering it in the rating state plus the rise the rated
    circulation flow takes at the solved condenser heat (no rise without circulating water, where the coil works
    against a tank at that temperature). For the air-to-air and water-to-air units it is the indoor air entering
    the coil.
    """
    state = rated_model(scope, mode).reference_state
    condition = state.condition
    assert mode is None or condition.mode == mode, condition.mode
    load = condition.load
    T_load = load.T_in_C
    if scope in BOILERS and load.fluid == "water":
        T_load += state.Q_cond / (load.volume_flow * rho_w * c_w)
    return condition.source.T_in_C, T_load


#: The outdoor fan of the air-source models: the argument of its curve and the stem of its airflow arguments.
OUTDOOR_FAN = {"ASHPB": ("vsd_coeffs", "dV_fan_a"), "ASHP": ("vsd_coeffs_ou", "dV_ou_fan_a")}


def outdoor_generic(scope: str, low: float, high: float) -> Any:
    """The model built with the generic ASHRAE curve for its outdoor fan and the limits ``low`` and ``high`` times
    the default rated airflow."""
    curve, stem = OUTDOOR_FAN[scope]
    rated = getattr(default(scope), f"{stem}_rated")
    model = build(
        scope,
        **{curve: dict(tmhp.hx_fan.ASHRAE_VSD_COEFFICIENTS), f"{stem}_min": low * rated, f"{stem}_max": high * rated},
    )
    assert tmhp.hx_fan.is_generic_fan_curve(getattr(model, curve))
    assert getattr(model, f"{stem}_rated") == rated
    return model


@functools.cache
def ou_clipped(scope: str) -> tuple[float, float]:
    """The outdoor fan's lowest and highest airflow a model with the generic ASHRAE curve runs with when given 0.05
    and 1.5 times the rated airflow, over that airflow: the limits its fan model gets."""
    model = outdoor_generic(scope, 0.05, 1.5)
    stem = OUTDOOR_FAN[scope][1]
    params = model.fan_params if scope == "ASHPB" else model.fan_params_ou
    limits = getattr(model, f"{stem}_min"), getattr(model, f"{stem}_max")
    assert (params["fan_min_flow_rate"], params["fan_max_flow_rate"]) == limits
    rated = getattr(model, f"{stem}_rated")
    return limits[0] / rated, limits[1] / rated


def ou_overlap(scope: str, low: float, high: float) -> None:
    """With the generic ASHRAE curve the constructor refuses outdoor limits that lie wholly below ``low`` or wholly
    above ``high`` times the rated airflow, by a hair, and takes limits that touch the band at its ends."""
    for refused in ((0.0, step(low, -1)), (step(high, 1), 2.0 * high)):
        with pytest.raises(ValueError, match="overlap"):
            outdoor_generic(scope, *refused)
    for taken_limits in ((0.0, low), (high, 2.0 * high)):
        outdoor_generic(scope, *taken_limits)


@functools.cache
def iu_clipped(scope: str) -> tuple[float, float]:
    """The indoor fan's lowest and highest airflow a model with the generic ASHRAE curve (``vsd_coeffs_iu``) runs
    with when given 0.05 and 1.5 times ``dV_iu_fan_a_rated``, over that airflow: the limits its fan model gets."""
    rated = default(scope).dV_iu_fan_a_rated
    curve = dict(tmhp.hx_fan.ASHRAE_VSD_COEFFICIENTS)
    model = build(scope, vsd_coeffs_iu=curve, dV_iu_fan_a_min=0.05 * rated, dV_iu_fan_a_max=1.5 * rated)
    assert tmhp.hx_fan.is_generic_fan_curve(model.vsd_coeffs_iu)
    params = model.fan_params_iu
    assert (params["fan_min_flow_rate"], params["fan_max_flow_rate"]) == (model.dV_iu_fan_a_min, model.dV_iu_fan_a_max)
    return model.dV_iu_fan_a_min / rated, model.dV_iu_fan_a_max / rated


#: The airflow and the power a run reports for a fan, by the suffix of the fan's attributes ("" is ASHPB's outdoor
#: fan).
FAN_KEYS = {
    "": ("dV_ou_a [m3/s]", "E_ou_fan [W]"),
    "_ou": ("dV_ou_a [m3/s]", "E_ou_fan [W]"),
    "_iu": ("dV_iu_a [m3/s]", "E_iu_fan [W]"),
}
#: A steady call per model whose fans run off their rated airflow (ASHP's indoor fan is at its largest in CALLS).
FAN_CALLS = {**CALLS, "ASHP": dict(Q_r_iu=1_500.0, T0=35.0)}


def fan_run(
    scope: str, fan: str, curve: dict[str, Any] | None = None, *, off_rated: bool = True
) -> tuple[float, float]:
    """The airflow over the rated airflow and the fan power over the rated fan power that a run reports, for the
    default model or one built with ``curve`` as the fan's curve; ``off_rated``: the airflow lies off the rated one,
    so that every term of a curve counts."""
    model = default(scope) if curve is None else build(scope, **{f"vsd_coeffs{fan}": curve})
    with quiet():
        result = model.analyze_steady(**FAN_CALLS[scope])
    assert running(result), result
    flow, power = FAN_KEYS[fan]
    x = result[flow] / getattr(model, f"dV{fan}_fan_a_rated")
    assert x > 0.0 and (abs(x - 1.0) > 0.05 or not off_rated), (scope, fan, x)
    return x, result[power] / getattr(model, f"E{fan}_fan_rated")


def curve_ratio(curve: dict[str, Any], x: float) -> float:
    """``max(0, c1 + c2 x + c3 x^2 + c4 x^3 + c5 x^4, power_min_ratio)``, the power ratio the page states."""
    c = [float(curve[f"c{k}"]) for k in range(1, 6)]
    return max(0.0, c[0] + c[1] * x + c[2] * x**2 + c[3] * x**3 + c[4] * x**4, float(curve["power_min_ratio"]))


def fan_power_ratio(scope: str, fan: str) -> float:
    """The power the default curve gives at the rated airflow, over the rated fan power: the curve the model's runs
    use, evaluated at 1 (a run of the default model reports the power of that curve at its own airflow)."""
    model = default(scope)
    curve = getattr(model, f"vsd_coeffs{fan}")
    x, ratio = fan_run(scope, fan)
    assert ratio == pytest.approx(curve_ratio(curve, x), rel=1e-9), (scope, fan, x, ratio)
    return curve_ratio(curve, 1.0)


def missing_power_min_ratio(fan: str) -> Callable[[str, float], None]:
    """A run of a curve that gives no ``power_min_ratio`` and whose polynomial is negative draws the figure times
    the rated fan power.

    Compared without rounding: the figure is "0", and rounding to its digits would take any ratio below 0.5.
    """

    def check(scope: str, figure: float) -> None:
        curve = dict(c1=-1.0, c2=0.0, c3=0.0, c4=0.0, c5=0.0, curve_type="custom")
        model = build(scope, **{f"vsd_coeffs{fan}": curve})
        with quiet():
            result = model.analyze_steady(**FAN_CALLS[scope])
        assert running(result) and result[FAN_KEYS[fan][0]] > 0.0, result
        ratio = result[FAN_KEYS[fan][1]] / getattr(model, f"E{fan}_fan_rated")
        assert ratio == pytest.approx(figure, rel=1e-9, abs=1e-12), (scope, fan, ratio)

    return check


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
        assert warns(scope, step(limit, 1))
        assert not warns(scope, step(limit, -1))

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


#: Hourly steps of the schedule run: more than a day, so that the hours of the second day show the period.
SCHEDULE_STEPS = 30


@functools.cache
def schedule_run(scope: str) -> tuple[float, tuple[float, ...]]:
    """A run of hourly steps with a one-hour window ``(0, 1)``: the hours from its start to the next step the window
    lets the compressor run, and the hours of the day the model gives its schedule, in the order it gives them
    (rounded to 1e-6 h; a step that asks more than once counts once)."""
    n = SCHEDULE_STEPS
    extra = {"T_source_w_schedule": np.full(n, 10.0)} if scope == "WSHPB" else {}
    kwargs: dict[str, Any] = dict(hp_on_schedule=[(0.0, 1.0)])
    if scope == "GSHPB":
        kwargs["t_max_s"] = 2 * 86_400.0
    model = build(scope, **kwargs)
    module = sys.modules[MODELS[scope].__module__]
    original = module.check_hp_schedule_active
    hours: list[float] = []

    def spy(hour: float, schedule: list[tuple[float, float]]) -> bool:
        if not hours or hours[-1] != round(hour, 6):
            hours.append(round(hour, 6))
        return original(hour, schedule)

    with quiet(), contextlib.redirect_stderr(io.StringIO()), pytest.MonkeyPatch.context() as patch:
        patch.setattr(module, "check_hp_schedule_active", spy)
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
    return float(np.flatnonzero(on[1:])[0] + 1), tuple(hours)


def schedule_period(scope: str) -> float:
    return schedule_run(scope)[0]


def schedule_repeats(scope: str, period: float) -> None:
    """The hour a step's schedule reads is its start time modulo the figure [h], step by step in order.

    The steps start on the whole hours from 0 to :data:`SCHEDULE_STEPS` - 1, so a period other than 24 h gives
    hours of the second day that differ from those of the first (23.25 h gives 0.75 h at 24 h), and an hour taken
    from another time than the step's start puts the hours out of order.
    """
    stated = tuple(round(k % period, 6) for k in range(SCHEDULE_STEPS))
    assert schedule_run(scope)[1] == stated, (schedule_run(scope)[1], stated)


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


def boiler_run(scope: str, steps: int, dt: float, T_start: float, draw: float, **kwargs: Any) -> Any:
    """A dynamic run of a boiler with a constant draw [m³/s], mains water at 10 °C, outdoor or source at 5 °C (the
    WSHPB's source water at 10 °C) and surroundings at 20 °C; ``kwargs`` go to the constructor."""
    extra = {"T_source_w_schedule": np.full(steps, 10.0)} if scope == "WSHPB" else {}
    model = build(scope, **kwargs)
    with quiet(), contextlib.redirect_stderr(io.StringIO()):
        return model.analyze_dynamic(
            steps * dt,
            dt,
            T_start,
            np.full(steps, draw),
            np.full(steps, 5.0),
            T_sup_w_schedule=np.full(steps, 10.0),
            T_sur_schedule=np.full(steps, 20.0),
            **extra,
        )


@functools.cache
def boiling_cutout(scope: str) -> float:
    """The tank temperature a minimum run time cannot carry a charge past [°C], in the model's own run.

    The cut-out the boiler hands its in-step thermostat (``resolve_step_operation``) is read in a run where the
    coil's condensing cut-out lies above boiling (150 °C), so only the boiling limit can set it; the thermostat
    then runs a charge that a minimum run time would carry far beyond it, and the temperature it stops at is the
    result.
    """
    module = model_module(scope)
    original = module.resolve_step_operation
    limits: list[float] = []

    def spy(*args: Any, **kwargs: Any) -> Any:
        limits.append(kwargs["T_limit_C"])
        return original(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(module, "resolve_step_operation", spy)
        patch.setattr(module, "condensing_tank_cutout", lambda *args, **kwargs: 150.0)
        boiler_run(scope, 2, 3600.0, 50.0, 0.2 / 60.0)
    limit = one(limits)
    run = thermostat(T_start_C=95.0, T_lower=90.0, T_upper=99.0, min_on_time_s=3600.0, T_limit_C=limit)
    return 95.0 + run.runtime_fraction * THERMOSTAT["dt"] * THERMOSTAT["Q_on"] / THERMOSTAT["C"]


def taken(scope: str, **kwargs: Any) -> Any:
    """The model the constructor builds with these arguments, given as the page states them."""
    model = build(scope, **kwargs)
    for name, given in kwargs.items():
        assert getattr(model, name) == given, name
    return model


#: The minimum run and rest times of the in-step thermostat.
MINIMUMS = ("min_on_time_s", "min_off_time_s")


def model_minimums(scope: str, **kwargs: Any) -> dict[str, float]:
    """The minimum run and rest times the boiler built with ``kwargs`` hands its in-step thermostat
    (:func:`tmhp.dynamic_context.simulate_thermostat_step`) in a step of its dynamic run, the same at every call;
    a time it does not hand is the thermostat's default."""
    taken(scope, **kwargs)
    original = tmhp.dynamic_context.simulate_thermostat_step
    defaults = {name: inspect.signature(original).parameters[name].default for name in MINIMUMS}
    calls: list[dict[str, float]] = []

    def spy(**call: Any) -> Any:
        calls.append({name: call.get(name, defaults[name]) for name in MINIMUMS})
        return original(**call)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tmhp.dynamic_context, "simulate_thermostat_step", spy)
        boiler_run(scope, 1, 3600.0, 50.0, 0.2 / 60.0, **kwargs)
    assert calls, scope
    assert all(call == calls[0] for call in calls), calls
    return calls[0]


def no_minimum_run(scope: str, seconds: float) -> None:
    """The constructor takes it, and with the minimum run time the model hands its thermostat, a compressor that has
    just started with the tank at the set point stops at once, as one with no minimum run time does: any minimum
    longer than an instant would run it that long."""
    handed = model_minimums(scope, min_on_time_s=seconds)
    kw = dict(T_start_C=THERMOSTAT["T_upper"], running_prev=True, phase_age_s=0.0)
    run = thermostat(**handed, **kw)
    assert run == thermostat(**kw)
    assert run.runtime_fraction == 0.0, run.runtime_fraction


def no_minimum_rest(scope: str, seconds: float) -> None:
    """The constructor takes it, and with the minimum rest time the model hands its thermostat, a compressor that has
    just stopped starts at a call as one with no minimum rest time does."""
    handed = model_minimums(scope, min_off_time_s=seconds)
    kw = dict(running_prev=False, phase_age_s=0.0)
    assert thermostat(**handed, **kw) == thermostat(min_off_time_s=0.0, phase_age_s=math.inf)


def held(seconds: float) -> bool:
    """Whether, with this minimum rest time, a tank that loses some heat (less than the duty at the cut-out) is
    held at the cut-out: one start, still running at the end of the step."""
    limit = DutyLimit(T_zero_C=65.0, K=2_000.0, Q_min=2_000.0)
    loss = ((50.0, -500.0), (70.0, -500.0))
    run = thermostat(
        T_start_C=63.9, T_lower=55.0, T_upper=64.5, free_heat=loss, duty_limit=limit, min_off_time_s=seconds
    )
    assert run.limit_stop
    return bool(run.starts == 1 and run.running_end)


def holds_at_cutout(scope: str, seconds: float) -> None:
    """The constructor takes it, and with the minimum rest time the model hands its thermostat the tank is held at
    the cut-out."""
    assert held(model_minimums(scope, min_off_time_s=seconds)["min_off_time_s"])


def instant(scope: str, seconds: float) -> None:
    """A rest time given to the model below ``seconds`` is an instant and holds the tank at the cut-out; one above
    it stops the compressor there (``tmhp.dynamic_context.EVENT_TIME_TOL_S``)."""
    assert seconds == EVENT_TIME_TOL_S
    assert held(model_minimums(scope, min_off_time_s=seconds * (1.0 - 1e-3))["min_off_time_s"])
    assert not held(model_minimums(scope, min_off_time_s=seconds * (1.0 + 1e-3))["min_off_time_s"])


def node_index(node: float) -> int:
    """The node a figure names, which has to be a whole number (no truncation)."""
    assert float(node).is_integer(), node
    return int(node)


def coil_on_top(scope: str, node: float) -> None:
    """The node ``condenser_node`` names is the one the hot-water draw leaves: the top."""
    model = taken(scope, tank_model="stratified", condenser_node=node_index(node))
    index = int(np.argmax(model._condenser_ua()))
    profile = np.full(model._tank.n, 20.0)
    profile[index] = 60.0
    model._tank.reset(profile)
    assert model._tank.step(1.0, draw_flow=1e-6, T_makeup=20.0)["T_draw_out"] == pytest.approx(60.0, abs=0.01)


def coil_at_bottom(scope: str, less: float) -> None:
    """``n_tank_nodes`` less the figure is the last node, the one the makeup water enters: the bottom."""
    n = build(scope, tank_model="stratified")._tank.n
    model = taken(scope, tank_model="stratified", condenser_node=n - node_index(less))
    index = int(np.argmax(model._condenser_ua()))
    assert index == n - 1
    rejects(scope, "condenser_node", tank_model="stratified", condenser_node=n - node_index(less) + 1)
    model._tank.reset(np.full(n, 60.0))
    model._tank.step(60.0, draw_flow=1e-4, T_makeup=20.0)
    assert int(np.argmin(model._tank.T)) == index


# --- formulas in inline code ---


def rps_max_default(scope: str, absolute: float, per_rated: float) -> None:
    """``rps_max`` None is ``max(absolute, per_rated rps_rated)``: each term wins at one rated speed."""
    for rated in (40.0, 100.0):
        model = build(scope, rps_rated=rated)
        assert model.rps_max == max(absolute, per_rated * rated), (rated, model.rps_max)


def tank_hx_conductance(scope: str, one: float) -> None:
    """``K_tank_hx = C_w (one - exp(-UA_tank_hx / C_w))`` with ``C_w = m_dot_w_rated c_w``, the heat per kelvin the
    tank heat exchanger carries in a run: the tank heat a run reports over the condenser's approach to the tank
    (``Q_ref_tank [W]`` over ``dT_ref_tank [K]``, with no residual left)."""
    model = default(scope)
    C_w = model.m_dot_w_rated * c_w
    stated = C_w * (one - math.exp(-model.UA_tank_hx / C_w))
    result = steady(scope, model)
    assert running(result) and abs(result["tank_hx_residual [W]"]) < 1e-6, result
    assert result["Q_ref_tank [W]"] / result["dT_ref_tank [K]"] == pytest.approx(stated, rel=1e-9)


def fan_power_floor() -> float:
    """The constant the fan power ratio is held at or above, read from ``tmhp.hx_fan.calc_fan_operating_point``."""
    source = inspect.getsource(tmhp.hx_fan.calc_fan_operating_point)
    found = re.findall(r"\bPLR = max\(([-\d.e]+), raw_power_ratio, power_min_ratio\)", source)
    assert len(found) == 1, found
    return float(found[0])


def fan_curve_form(fan: str) -> Callable[..., None]:
    """The fan power is ``E_rated max(floor, c1 + c2 x + c3 x^a + c4 x^b + c5 x^c, power_min_ratio)``.

    ``fan`` is the suffix of the fan's attributes ("", "_ou", "_iu"). Checked against the fan power a run of a
    model built with the curve reports, at the airflow the run reports (off the rated airflow, so that every term
    counts), for a curve whose five terms all count and for one whose polynomial is negative. The floor is also the
    constant of the code itself: ``power_min_ratio`` must lie in [0, 1], so a floor at or below 0 gives the same
    power, and a run cannot tell a stated -1 from the code's 0.
    """

    def rule(scope: str, floor: float, a: float, b: float, c: float) -> None:
        assert floor == fan_power_floor(), (floor, fan_power_floor())
        for coefficients in ((0.1, 0.2, 0.3, 0.4, 0.5), (-1.0, 0.0, 0.0, 0.0, 0.0)):
            curve: dict[str, Any] = dict(zip(("c1", "c2", "c3", "c4", "c5"), coefficients, strict=True))
            curve.update(curve_type="custom", power_min_ratio=0.0)
            x, ratio = fan_run(scope, fan, curve, off_rated=coefficients[0] > 0)
            c1, c2, c3, c4, c5 = coefficients
            stated = max(floor, c1 + c2 * x + c3 * x**a + c4 * x**b + c5 * x**c, 0.0)
            assert ratio == pytest.approx(stated, rel=1e-9, abs=1e-12), (coefficients, x, ratio)

    return rule


def tank_volume(scope: str, exponent: float) -> None:
    """The full tank volume is ``pi r0^exponent H``."""
    model = default(scope)
    r0, H = model.tank_physical["r0"], model.tank_physical["H"]
    assert model.V_tank_full == pytest.approx(math.pi * r0**exponent * H, rel=1e-12)


def schedule_hours(scope: str, low: float, high: float) -> None:
    """A window must lie within ``[low, high]`` hours: just outside is refused, the ends are taken."""
    rejects(scope, "hp_on_schedule", hp_on_schedule=[(step(low, -1), 1.0)])
    rejects(scope, "hp_on_schedule", hp_on_schedule=[(1.0, step(high, 1))])
    taken(scope, hp_on_schedule=[(low, high)])


def estimates(scope: str) -> dict[str, list[tuple[float, float]]]:
    """The duty and heat-capacity rate the default model's constructor asks the archive's estimate
    (:func:`tmhp.default_inputs.estimate_hx_UA`) for, by stratum, wherever its modules call it."""
    original = tmhp.default_inputs.estimate_hx_UA
    asked: dict[str, list[tuple[float, float]]] = {}

    def spy(stratum: str, *, duty: float, heat_capacity_rate: float, **kwargs: Any) -> Any:
        asked.setdefault(stratum, []).append((duty, heat_capacity_rate))
        return original(stratum, duty=duty, heat_capacity_rate=heat_capacity_rate, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        for module in list(sys.modules.values()):
            if (module.__name__ or "").startswith("tmhp") and getattr(module, "estimate_hx_UA", None) is original:
                patch.setattr(module, "estimate_hx_UA", spy)
        build(scope)
    return asked


def default_window(scope: str) -> tuple[float, ...]:
    """The one window of the default schedule (the page lists one: a second would go unchecked)."""
    windows = default(scope).hp_on_schedule
    assert len(windows) == 1, windows
    return tuple(windows[0])


def leaving_approach(stratum: str, arg: str) -> Callable[..., None]:
    """The default ``arg`` of the model is ``C ln(one + Q / (C dT_out))``, the leaving-approach law of ``stratum``,
    with the duty ``Q`` and the heat-capacity rate ``C`` the constructor states it at."""

    def rule(scope: str, one: float) -> None:
        law = _hx_stratum(stratum)[1]["law"]
        assert law["kind"] == "leaving_approach", law
        asked = estimates(scope).get(stratum, [])
        assert len(set(asked)) == 1, asked
        Q, C = asked[0]
        assert getattr(default(scope), arg) == pytest.approx(C * math.log(one + Q / (C * law["dT_out_K"])), rel=1e-12)

    return rule


def airflow_exponent(scope: str, exponent: float) -> None:
    """In a run the indoor coil's conductance is ``UA_iu_rated (dV / dV_iu_fan_a_rated)^exponent``."""
    model = default(scope)
    original = tmhp.heat_exchanger.calc_UA_from_dV_fan
    calls: list[tuple[float, float, float, float]] = []

    def spy(dV_fan: float, reference: float, A_cross: float, UA: float, *args: Any, **kwargs: Any) -> float:
        result = original(dV_fan, reference, A_cross, UA, *args, **kwargs)
        calls.append((dV_fan, reference, UA, result))
        return result

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tmhp.heat_exchanger, "calc_UA_from_dV_fan", spy)
        assert running(steady(scope, model))
    indoor = [call for call in calls if call[2] == model.UA_iu_rated and call[0] != call[1]]
    assert indoor, calls
    for dV, reference, UA, result in indoor:
        assert result == pytest.approx(UA * (dV / reference) ** exponent, rel=1e-12)


def above(arg: str) -> Callable[..., None]:
    """The constructor refuses ``arg`` at the bound and just below it, and takes a value just above it."""

    def rule(scope: str, low: float) -> None:
        for refused in (low, step(low, -1)):
            rejects(scope, re.escape(arg), **{arg: refused})
        build(scope, **{arg: step(low, 1)})

    return rule


def default_fluid(scope: str, percent: float) -> None:
    """The default loop liquid is the mixture the name ``"MEG-<percent>%"`` gives."""
    assert default(scope).source_fluid == build(scope, source_fluid=f"MEG-{percent:g}%").source_fluid


def reference_flow(scope: str, fraction: float, dT: float) -> None:
    """The default loop flow is ``fraction hp_capacity / (rho c_p dT)``."""
    model = default(scope)
    fluid = model.source_fluid
    assert model.dV_b_f_m3s == pytest.approx(fraction * model.hp_capacity / (fluid.rho * fluid.cp * dT), rel=1e-12)


def signature_default(scope: str, name: str) -> Any:
    return inspect.signature(MODELS[scope].__init__).parameters[name].default


def bore(scope: str, times: float) -> None:
    """The laminar-flow check of the default loop flow takes a bore of ``times r_in``."""
    model = default(scope)
    r_in = signature_default(scope, "r_in")
    rho, mu = model.source_fluid.rho, model.mu_bhe_f_design
    n = model.N_1 * model.N_2  # parallel boreholes or coil pipes
    stated = calc_borehole_reynolds(model.dV_b_f_m3s, n, times * r_in, rho=rho, mu=mu)
    if scope == "GSHP":
        reynolds = model.Re_bhe_ref
    else:  # the Reynolds number the boiler's constructor checks (tmhp._source_boiler.warn_if_laminar)
        original = tmhp._source_boiler.pipe_reynolds
        checked: list[float] = []

        def spy(*args: Any, **kwargs: Any) -> float:
            checked.append(original(*args, **kwargs))
            return checked[-1]

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(tmhp._source_boiler, "pipe_reynolds", spy)
            build(scope)
        reynolds = one(checked)
    assert reynolds == pytest.approx(stated, rel=1e-12)


def laminar_warning(scope: str, limit: float) -> None:
    """The constructor's check of the default loop flow warns of laminar flow at a Reynolds number just below the
    figure and not at one just above it: the Reynolds number the model's check computes (GSHP:
    :func:`tmhp.ground_defaults.warn_if_laminar_ground_flow`; the boilers: :func:`tmhp._source_boiler.warn_if_laminar`)
    is set to each, and the warning the model issues is read."""
    module, name = (
        (tmhp.ground_defaults, "calc_borehole_reynolds") if scope == "GSHP" else (tmhp._source_boiler, "pipe_reynolds")
    )

    def warns(reynolds: float) -> bool:
        with (
            pytest.MonkeyPatch.context() as patch,
            warnings.catch_warnings(record=True) as caught,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            warnings.simplefilter("always")
            patch.setattr(module, name, lambda *args, **kwargs: reynolds)
            MODELS[scope]()
        return any("laminar" in str(w.message) for w in caught)

    assert warns(step(limit, -1))
    assert not warns(step(limit, 1))


def pipe_diameter(scope: str, default_times: float, given_times: float) -> None:
    """None is ``default_times r_in`` (the bore of the laminar check); a value given must be ``given_times r_in``."""
    bore(scope, default_times)
    r_in = signature_default(scope, "r_in")
    build(scope, pipe_inner_diameter=given_times * r_in)
    rejects(scope, "pipe_inner_diameter", pipe_inner_diameter=given_times * r_in * (1.0 + 1e-6))


#: The auxiliary pressure loss of :func:`hydraulic_run` at the reference flow [Pa].
DP_AUX = 500.0


@functools.cache
def hydraulic_run(scope: str) -> tuple[Any, dict[str, Any]]:
    """A model of four boreholes in parallel with the pressure-loss model on, and a run of it."""
    model = build(scope, N_1=2, N_2=2, hydraulic_pump=True, dp_aux_ref=DP_AUX)
    result = steady(scope, model)
    assert running(result), result
    return model, result


def u_tube_loss(scope: str, length: float) -> float:
    """The Darcy-Weisbach loss [Pa] of one U-tube pipe of ``length`` [m] carrying one borehole's share of the flow
    of :func:`hydraulic_run`, with water properties, the bore ``2 r_in`` and ``pipe_roughness`` the page names."""
    model, result = hydraulic_run(scope)
    m_branch = result["ground_flow [m3/s]"] * rho_w / (model.N_1 * model.N_2)
    d = 2.0 * signature_default(scope, "r_in")
    return calc_pipe_pressure_drop(m_branch, length, d, rho_w, mu_w, signature_default(scope, "pipe_roughness"))


def branch_length(scope: str, times: float) -> None:
    """The U-tube loss a run reports is that of one branch of length ``times H_b``."""
    model, result = hydraulic_run(scope)
    assert result["ground_pressure_drop_bhe [Pa]"] == pytest.approx(u_tube_loss(scope, times * model.H_b), rel=1e-9)


def aux_switch(scope: str, zero: float) -> None:
    """A ``dp_aux_ref`` above the figure switches the pressure-loss model on: the run reports a loop pressure loss
    and a pump power other than ``E_pmp``; the figure itself does not: the run takes ``E_pmp``."""
    for dp_aux_ref, on in ((step(zero, 1), True), (zero, False)):
        model = build(scope, dp_aux_ref=dp_aux_ref)
        result = steady(scope, model)
        assert running(result), result
        loss = result["ground_pressure_drop [Pa]"]
        if on:
            assert loss > 0.0 and result["E_pmp [W]"] != pytest.approx(model.E_pmp, rel=1e-3), (dp_aux_ref, result)
        else:
            assert not loss > 0.0 and result["E_pmp [W]"] == model.E_pmp, (dp_aux_ref, result)


#: A pump map with flow and speed where every basis term differs from the others.
PUMP_POINT = dict(flow_m3_h=1.7, speed_ratio=0.8)


def pump_basis(method: str, stated: Callable[..., list[float]]) -> Callable[..., None]:
    """The model's pump map (``pump_map`` as the constructor builds it, the one its runs evaluate) gives the sum of
    the terms the page lists, each times its coefficient, at two points of flow and speed. The coefficients differ
    from each other, so that a term other than the listed one changes the sum."""

    def rule(scope: str, *figures: float) -> None:
        n = len(stated(1.0, 1.0, *figures))
        coefficients = [1.1, 1.3, 1.7, 1.9, 2.3, 2.9, 3.1][:n]
        assert len(coefficients) == n, n
        parameters = dict(
            head_coefficients=coefficients if method == "head" else [0.0] * 6,
            power_coefficients=coefficients if method == "input_power" else [0.0] * 7,
            speed_min=0.1,
            speed_max=1.0,
            flow_per_speed_min_m3_h=0.1,
            flow_per_speed_max_m3_h=10.0,
        )
        pump = build(scope, pump_map=parameters)._ground_settings["pump_map"]
        for q, s in ((PUMP_POINT["flow_m3_h"], PUMP_POINT["speed_ratio"]), (0.6, 0.45)):
            terms = stated(q, s, *figures)
            expected = sum(c * term for c, term in zip(coefficients, terms, strict=True))
            assert getattr(pump, method)(q, s) == pytest.approx(expected, rel=1e-12), (q, s)

    return rule


def head_terms(q: float, s: float, a: float, b: float, c: float, d: float) -> list[float]:
    """``[s**a, q s, q**b, q**c / s, s, d]``."""
    return [s**a, q * s, q**b, q**c / s, s, d]


def power_terms(q: float, s: float, a: float, b: float, c: float, d: float, e: float, f: float) -> list[float]:
    """``[a, s, s**b, s**c, q s**d, q**e s, q**f]``."""
    return [a, s, s**b, s**c, q * s**d, q**e * s, q**f]


def heat_flux_resistance(scope: str, one: float, two: float, three: float) -> None:
    """A model built with ``"uniform_heat_flux"`` has the ``R_b`` ``R_b_local (one + eta^two / three)``,
    ``eta = H_b / (m c_p sqrt(R_b_local R_a))``, with the local and internal resistances its constructor computes
    from the borehole cross-section and ``m`` one borehole's share of the reference flow."""
    original = tmhp.borehole.calc_local_borehole_thermal_resistance
    local: list[tuple[float, float]] = []

    def spy(*args: Any, **kwargs: Any) -> tuple[float, float]:
        local.append(original(*args, **kwargs))
        return local[-1]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tmhp.borehole, "calc_local_borehole_thermal_resistance", spy)
        model = build(scope, boundary_condition="uniform_heat_flux")
    R_b, R_a = one_value(local)
    fluid = model.source_fluid
    m = model.dV_b_f_m3s * fluid.rho / (model.N_1 * model.N_2)
    eta = model.H_b / (m * fluid.cp * math.sqrt(R_b * R_a))
    assert model.R_b == pytest.approx(R_b * (one + eta**two / three), rel=1e-12)
    assert model.R_b != pytest.approx(default(scope).R_b, rel=1e-6)  # the condition changes it


def grid_end(scope: str, t_max_s: float) -> float:
    return float(build(scope, t_max_s=t_max_s)._gfunc_interp.t_end)


def grid_horizon(scope: str, factor: float, floor: float) -> None:
    """The grid extends to ``max(factor t_max_s, floor)``: the floor for a short run, the factor for a long one."""
    assert grid_end(scope, 1.0) == pytest.approx(floor, rel=1e-12)
    assert grid_end(scope, 1e5) == pytest.approx(factor * 1e5, rel=1e-12)


def grid_depends_above(scope: str, boundary: float) -> None:
    """Just below the figure the grid end is that of the shortest run; just above it, it moves with ``t_max_s``."""
    shortest = grid_end(scope, 1.0)
    assert grid_end(scope, step(boundary, -1)) == shortest
    assert grid_end(scope, step(boundary, 1)) > shortest


def source_hx_effectiveness(scope: str, one: float) -> None:
    """The heat the source-water exchanger carries in a run (``Q_ref_water [W]``) is ``eps C (T_in - T_evap)`` with
    ``eps = one - exp(-UA_water / C)``, ``C`` the heat-capacity rate of the loop liquid at ``dV_b_f_lpm`` and
    ``T_in`` the liquid leaving the coil (``T_bhe_f_out [°C]``) warmed by the pump power the run reports."""
    model = default(scope)
    result = steady(scope, model)
    assert running(result), result
    fluid = model.source_fluid
    C = model.dV_b_f_m3s * fluid.rho * fluid.cp
    T_in = result["T_bhe_f_out [°C]"] + result["E_pmp [W]"] / C
    eps = one - math.exp(-model.UA_water / C)
    assert result["Q_ref_water [W]"] == pytest.approx(eps * C * (T_in - result["T_ref_evap_sat [°C]"]), rel=1e-9)


def coil_effectiveness(scope: str, one: float) -> None:
    """The coil returns the liquid with ``eps = one - exp(-H_b / (R_b m c_p))``."""
    model = default(scope)
    m_cp = model.dV_b_f_m3s * model.source_fluid.rho * model.source_fluid.cp
    assert model._coil_effectiveness() == pytest.approx(one - math.exp(-model.H_b / (model.R_b * m_cp)), rel=1e-12)


def coil_length(scope: str, shortest: float, fraction: float, load: float) -> None:
    """``H_b`` None (a single coil) is ``max(shortest m, fraction hp_capacity / (load W/m))``: each term wins once."""
    for capacity in (4_000.0, 40_000.0):
        model = build(scope, hp_capacity=capacity)
        assert model.H_b == pytest.approx(max(shortest, fraction * capacity / load), rel=1e-12), capacity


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
    return float(one_value(values))


def one_value(values: Any) -> Any:
    """The value all of ``values`` share, whatever its type."""
    distinct = set(values)
    assert len(distinct) == 1, distinct
    return distinct.pop()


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

    ``value(scope)`` gives the figures (one number or a tuple), and ``rule(scope, *figures)`` checks what the
    code does with them; a row has one or both. ``result(scope)``, where a figure is a constant of the code and
    also what the model gives (a run, its rating state), is that outcome. Every value and result is rounded to
    the digits the page shows and compared exactly (:func:`tests._docs_figures.states`), those a solve, a run or
    a property call gives included: a figure stands for the values that round to it, so 54.45 is not "55". The
    computed ones lie at least 0.16 of their last digit away from a rounding boundary, far beyond what differs
    between platforms.
    """

    scope: str
    arg: str
    template: str
    value: Callable[[str], Any] | None = None
    rule: Callable[..., None] | None = None
    result: Callable[[str], Any] | None = None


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
COEFFICIENTS_IU = (
    "(``c1 = {}``, ``c2 = {}``, ``c3 = {}``, ``c4 = {}``, ``c5 = {}``, ``power_min_ratio = {}``, ``curve_type"
)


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
    Bound(
        "GSHP",
        "dT_superheat",
        "``min(dT_superheat, max({}, evaporator approach",
        lambda s: capped(s)[0],
    ),
    Bound("GSHP", "dT_subcool", "``min(dT_subcool, max({}, condenser approach", lambda s: capped(s)[1]),
    *each(NOT_GSHP, "dT_hx_min", "neither below {}.", rule=capped_floor),
    Bound("GSHP", "dT_hx_min", "and to {} where that is negative", rule=capped_floor),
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
    *each(NOT_GSHP, "rps_max", "None: ``max({}, {} rps_rated)``", rule=rps_max_default),
    Bound("GSHP", "rps_max", "becomes ``max({}, {} * rps_rated)``", rule=rps_max_default),
    Bound("GSHP", "rps_rated", "(``[rps_min, {}]`` when", const(RATED_SPEED_SEARCH_MAX)),
    Bound("GSHP", "rps_min", "Require finite ``{} < rps_min < rps_max``", rule=above("rps_min")),
    Bound("GSHP", "PR_cycle_min", "Require ``{} <= PR_cycle_min < PR_cycle_max``", rule=at_least("PR_cycle_min")),
    *each(
        ("ASHPB", "ASHP", "GSHPB", "WSHPB"), "PR_cycle_min", "Must be at least {} and", rule=at_least("PR_cycle_min")
    ),
    *each(
        NOT_GSHP,
        "T_cond_max",
        CONDENSING_LIST,
        value=lambda s: condensing_defaults(*CONDENSING_GROUPS),
    ),
    Bound(
        "GSHP",
        "T_cond_max",
        GSHP_CONDENSING_LIST,
        lambda s: condensing_defaults(*GSHP_CONDENSING_GROUPS),
    ),
    *each(NOT_GSHP, "T_cond_max", "dew point at {} of the critical", value=const(CONDENSING_PRESSURE_MAX_REDUCED)),
    Bound("GSHP", "T_cond_max", "dew point at {} times the critical", const(CONDENSING_PRESSURE_MAX_REDUCED)),
    # --- rating conditions ---
    Bound(
        "ASHPB",
        "rated_condition",
        "(outdoor air at {} °C, water leaving the tank heat exchanger at {} °C)",
        standard_point,
        result=rated_state_point,
    ),
    Bound(
        "ASHPB",
        "rated_condition",
        "is sized with air at {} °C whatever",
        rule=ua_with_air("UA_ou_rated", "outdoor_coil|fin_tube|evaporating", "heating", "dV_fan_a_rated"),
    ),
    Bound(
        "ASHP",
        "rated_condition",
        "T1 cooling (outdoor air at {} °C, indoor air at {} °C)",
        standard_point,
        result=rated_state_point,
    ),
    Bound(
        "ASHP",
        "rated_condition",
        "H1 (outdoor air at {} °C, indoor air at {} °C)",
        lambda s: rating("ASHP", "heating"),
        result=lambda s: rated_state_point(s, "heating"),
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
    Bound(
        "GSHP",
        "rated_condition",
        "(liquid entering at {} °C, indoor air at {} °C dry bulb)",
        standard_point,
        result=rated_state_point,
    ),
    Bound(
        "GSHP",
        "rated_condition",
        "point is liquid entering at {} °C and indoor air at {} °C)",
        lambda s: rating("GSHP", "heating"),
        result=lambda s: rated_state_point(s, "heating"),
    ),
    Bound(
        "GSHPB",
        "rated_condition",
        "(loop liquid entering the ground-loop evaporator at {} °C at ``ground_flow_ref_lpm``, water leaving the tank "
        "heat exchanger at {} °C)",
        standard_point,
        result=rated_state_point,
    ),
    Bound(
        "WSHPB",
        "rated_condition",
        "(loop liquid entering the evaporator at {} °C, water leaving the tank heat exchanger at {} °C)",
        standard_point,
        result=rated_state_point,
    ),
    # --- rating labels (EN 14511: the source's letter and temperature, then the leaving water's): the standard's
    # temperatures, and those of the state the model is rated at ---
    *[
        Bound(scope, arg, template, lambda s: rating(s, "heating"), result=lambda s: rated_state_point(s, "heating"))
        for scope, arg, template in (
            ("ASHPB", "hp_capacity", "(A{}/W{} by default)"),
            ("ASHPB", "rated_condition", "EN 14511-2 A{}/W{} (outdoor"),
            ("GSHPB", "hp_capacity", "B{}/W{} by default"),
            ("GSHPB", "rated_condition", "EN 14511-2 B{}/W{} (loop"),
            ("WSHPB", "hp_capacity", "W{}/W{} by default"),
            ("WSHPB", "rated_condition", "EN 14511-2 W{}/W{} point"),
        )
    ],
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
    Bound("ASHPB", "dV_fan_a_min", "do not overlap {} to {} of", ou_clipped, rule=ou_overlap),
    Bound("ASHP", "dV_ou_fan_a_min", "do not overlap {} to {} of", ou_clipped, rule=ou_overlap),
    Bound("ASHPB", "dV_fan_a_min", "Must be at least {} and", rule=at_least("dV_fan_a_min", "0 <= min")),
    Bound("ASHP", "dV_ou_fan_a_min", "Must be at least {} and", rule=at_least("dV_ou_fan_a_min", "0 <= min")),
    Bound("ASHPB", "E_fan_rated", "curve gives {} of it", lambda s: fan_power_ratio(s, "")),
    Bound("ASHP", "E_ou_fan_rated", "curve gives {} of it", lambda s: fan_power_ratio(s, "_ou")),
    *each(("ASHP", "GSHP"), "E_iu_fan_rated", "curve gives {} of", value=lambda s: fan_power_ratio(s, "_iu")),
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
    Bound("ASHPB", "vsd_coeffs", "``power_min_ratio`` is {},", rule=missing_power_min_ratio("")),
    Bound("ASHP", "vsd_coeffs_ou", "``power_min_ratio`` is {} (", rule=missing_power_min_ratio("_ou")),
    *each(("ASHP", "GSHP"), "vsd_coeffs_iu", "missing ``power_min_ratio`` {} (", rule=missing_power_min_ratio("_iu")),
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
    Bound("ASHPB", "vsd_coeffs", "within {} to {} of", ou_clipped),
    Bound("ASHP", "vsd_coeffs_ou", "within {} to {} of", ou_clipped),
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
    *each(BOILERS, "hp_on_schedule", "modulo {} h", rule=schedule_repeats, result=schedule_period),
    *each(
        BOILERS,
        "min_on_time_s",
        "cut-out, {} °C at most",
        value=const(T_WATER_BOIL_C),
        result=boiling_cutout,
    ),
    *each(BOILERS, "min_on_time_s", "{}: no minimum.", rule=no_minimum_run),
    *each(BOILERS, "min_off_time_s", "{}: no minimum.", rule=no_minimum_rest),
    *each(BOILERS, "min_off_time_s", "a value of {}, or one too small to count", rule=holds_at_cutout),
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
    *each(
        GROUND,
        "source_fluid",
        "which freezes at {} °C.",
        value=lambda s: default(s).source_fluid.T_freeze_C,
    ),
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
    *each(GROUND, "ground_flow_ref_lpm", "(Reynolds number below {},", rule=laminar_warning),
    Bound("WSHPB", "dV_b_f_lpm", "(Reynolds number below {},", rule=laminar_warning),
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
    *each(GROUND, "t_max_s", "Above {} s the", rule=grid_depends_above),
    Bound("WSHPB", "T0", "within [{}, {}].", rule=interval("T0")),
    # --- formulas in inline code ---
    *each(BOILERS, "UA_tank_hx", "``K_tank_hx = C_w ({} - exp(-UA_tank_hx / C_w))``", rule=tank_hx_conductance),
    *each(BOILERS, "r0", "``pi r0^{} H``", rule=tank_volume),
    *each(BOILERS, "hp_on_schedule", "``{} <= start_hour <= end_hour <= {}``", rule=schedule_hours),
    *each(BOILERS, "hp_on_schedule", "None: ``[({}, {})]``", value=default_window),
    Bound("GSHPB", "condenser_node", "``n_tank_nodes - {}`` the bottom", rule=coil_at_bottom),
    Bound(
        "ASHPB",
        "dV_fan_a_min",
        "None: ``{} dV_fan_a_rated``.",
        lambda s: attr("dV_fan_a_min")(s) / attr("dV_fan_a_rated")(s),
    ),
    Bound(
        "ASHP",
        "dV_ou_fan_a_min",
        "None: ``{} dV_ou_fan_a_rated``.",
        lambda s: attr("dV_ou_fan_a_min")(s) / attr("dV_ou_fan_a_rated")(s),
    ),
    Bound("ASHPB", "dV_fan_a_min", "is raised to ``{} dV_fan_a_rated``", lambda s: ou_clipped(s)[0]),
    Bound("ASHP", "dV_ou_fan_a_min", "is raised to ``{} dV_ou_fan_a_rated``", lambda s: ou_clipped(s)[0]),
    *each(
        ("ASHP", "GSHP"),
        "dV_iu_fan_a_min",
        "None: ``{} * dV_iu_fan_a_rated``.",
        value=lambda s: attr("dV_iu_fan_a_min")(s) / attr("dV_iu_fan_a_rated")(s),
    ),
    *each(
        ("ASHP", "GSHP"),
        "dV_iu_fan_a_min",
        "Require ``{} <= dV_iu_fan_a_min <= dV_iu_fan_a_max``",
        rule=at_least("dV_iu_fan_a_min", "0 <= min"),
    ),
    *each(("ASHP", "GSHP"), "dV_iu_fan_a_min", "``[{}, {}] * dV_iu_fan_a_rated``", value=iu_clipped),
    Bound(
        "ASHPB",
        "A_cross",
        "None: ``dV_fan_a_rated / ({} m/s)``.",
        lambda s: attr("dV_fan_a_rated")(s) / attr("A_cross")(s),
    ),
    Bound(
        "ASHP",
        "A_cross_ou",
        "None: ``dV_ou_fan_a_rated / ({} m/s)``.",
        lambda s: attr("dV_ou_fan_a_rated")(s) / attr("A_cross_ou")(s),
    ),
    *each(
        ("ASHP", "GSHP"),
        "A_cross_iu",
        "None: ``dV_iu_fan_a_rated / {}``.",
        value=lambda s: attr("dV_iu_fan_a_rated")(s) / attr("A_cross_iu")(s),
    ),
    Bound(
        "ASHPB",
        "vsd_coeffs",
        "``E_fan_rated max({}, c1 + c2 x + c3 x^{} + c4 x^{} + c5 x^{}, power_min_ratio)``",
        rule=fan_curve_form(""),
    ),
    Bound(
        "ASHP",
        "vsd_coeffs_ou",
        "``E_ou_fan_rated max({}, c1 + c2 x + c3 x^{} + c4 x^{} + c5 x^{}, power_min_ratio)``",
        rule=fan_curve_form("_ou"),
    ),
    *each(
        ("ASHP", "GSHP"),
        "vsd_coeffs_iu",
        "``E_iu_fan_rated * max({}, c1 + c2 x + c3 x**{} + c4 x**{} + c5 x**{}, power_min_ratio)``",
        rule=fan_curve_form("_iu"),
    ),
    *each(("ASHP", "GSHP"), "vsd_coeffs_iu", COEFFICIENTS_IU, value=curve_values("vsd_coeffs_iu")),
    Bound("ASHP", "UA_iu_rated", "None: ``{} hp_capacity``", lambda s: attr("UA_iu_rated")(s) / attr("hp_capacity")(s)),
    Bound(
        "ASHP",
        "UA_ou_rated",
        "``C ln({} + Q / (C dT_out))``",
        rule=leaving_approach("outdoor_coil|fin_tube|condensing", "UA_ou_rated"),
    ),
    Bound(
        "GSHP",
        "UA_ground_rated",
        "``C * ln({} + Q / (C * dT_out))``",
        rule=leaving_approach("liquid_source_hx|water_to_air|coaxial|condensing", "UA_ground_rated"),
    ),
    Bound(
        "GSHP",
        "UA_iu_rated",
        "``C * ln({} + Q / (C * dT_out))``",
        rule=leaving_approach("indoor_coil|water_to_air|fin_tube|condensing", "UA_iu_rated"),
    ),
    Bound(
        "GSHPB",
        "UA_ground",
        "``C ln({} + Q / (C dT_out))``",
        rule=leaving_approach(tmhp._source_boiler.SOURCE_HX_STRATUM, "UA_ground"),
    ),
    Bound("GSHP", "UA_iu_rated", "(dV / dV_iu_fan_a_rated)**{}``", rule=airflow_exponent),
    Bound(
        "GSHP",
        "indoor_approach_min_K",
        "``{} < indoor_approach_min_K < indoor_approach_max_K``",
        rule=above("indoor_approach_min_K"),
    ),
    *each(GROUND, "source_fluid", 'None: ``"MEG-{}%"``', rule=default_fluid),
    Bound("GSHP", "ground_flow_ref_lpm", "``{} * hp_capacity / (rho * c_p * {} K)``", rule=reference_flow),
    Bound("GSHPB", "ground_flow_ref_lpm", "``{} hp_capacity / (rho c_p {} K)``", rule=reference_flow),
    Bound("WSHPB", "dV_b_f_lpm", "``{} hp_capacity / (rho c_p {} K)``", rule=reference_flow),
    Bound("GSHPB", "ground_flow_ref_lpm", "the bore ``{} r_in``", rule=bore),
    Bound("GSHP", "ground_flow_min_lpm", "None: ``{} * ground_flow_ref_lpm``", lambda s: _flow_ratio(s, "min")),
    Bound("GSHPB", "ground_flow_min_lpm", "None: ``{} ground_flow_ref_lpm``", lambda s: _flow_ratio(s, "min")),
    Bound("GSHP", "ground_flow_max_lpm", "None: ``{} * ground_flow_ref_lpm``", lambda s: _flow_ratio(s, "max")),
    Bound("GSHPB", "ground_flow_max_lpm", "None: ``{} ground_flow_ref_lpm``", lambda s: _flow_ratio(s, "max")),
    Bound("GSHP", "hydraulic_pump", "of length ``{} * H_b``", rule=branch_length),
    Bound("GSHPB", "hydraulic_pump", "of length ``{} H_b``", rule=branch_length),
    *each(GROUND, "hydraulic_pump", "``dp_aux_ref > {}``", rule=aux_switch),
    *each(GROUND, "pump_map", "``[s**{}, q s, q**{}, q**{} / s, s, {}]``", rule=pump_basis("head", head_terms)),
    *each(
        GROUND,
        "pump_map",
        "``[{}, s, s**{}, s**{}, q s**{}, q**{} s, q**{}]``",
        rule=pump_basis("input_power", power_terms),
    ),
    Bound(
        "GSHP", "pipe_inner_diameter", "None: ``{} * r_in``; a value given must equal ``{} * r_in``", rule=pipe_diameter
    ),
    Bound(
        "GSHPB", "pipe_inner_diameter", "None: ``{} r_in``; a value given must equal ``{} r_in``", rule=pipe_diameter
    ),
    Bound("GSHP", "r_in", "; ``{} * r_in`` is the pipe", rule=bore),
    Bound("GSHPB", "r_in", "; ``{} r_in`` is the pipe", rule=bore),
    Bound("WSHPB", "r_in", "pipe: ``{} r_in`` is the bore", rule=bore),
    Bound("GSHP", "N_1", "source-side heat ``{} * hp_capacity`` within", const(RATED_SOURCE_HEAT_FRACTION)),
    Bound("GSHPB", "N_1", "source-side heat ``{} hp_capacity`` within", const(RATED_SOURCE_HEAT_FRACTION)),
    Bound("GSHPB", "hp_capacity", "source-side heat ``{} hp_capacity`` those", const(RATED_SOURCE_HEAT_FRACTION)),
    Bound("WSHPB", "H_b", "source-side heat ``{} hp_capacity`` is above", const(RATED_SOURCE_HEAT_FRACTION)),
    Bound("WSHPB", "H_b", "None: ``max({} m, {} hp_capacity / ({} W/m))``", rule=coil_length),
    Bound("GSHP", "boundary_condition", "``R_b * ({} + eta**{} / {})``", rule=heat_flux_resistance),
    Bound("GSHPB", "boundary_condition", "``R_b ({} + eta^{} / {})``", rule=heat_flux_resistance),
    Bound("GSHP", "t_max_s", "``max({} * t_max_s, {})``", rule=grid_horizon),
    Bound("GSHPB", "t_max_s", "``max({} t_max_s, {})``", rule=grid_horizon),
    Bound("WSHPB", "UA_water", "``eps = {} - exp(-UA_water / C)``", rule=source_hx_effectiveness),
    Bound("WSHPB", "H_b", "``eps = {} - exp(-H_b / (R_b m c_p))``", rule=coil_effectiveness),
]


def _flow_ratio(scope: str, end: str) -> float:
    model = default(scope)
    return getattr(model, f"ground_flow_{end}_lpm") / model.ground_flow_ref_lpm


def _coil_without_flow(scope: str, flow: float) -> None:
    """Without circulating water the tank heat exchanger carries ``UA_tank_hx`` itself per kelvin."""
    assert taken(scope, m_dot_w_rated=flow, UA_tank_hx=1000.0).K_tank_hx == 1000.0
    assert default(scope).K_tank_hx < default(scope).UA_tank_hx  # with circulating water it carries less


def _no_flow_needs_ua(scope: str, flow: float) -> None:
    """Without circulating water the constructor asks for ``UA_tank_hx`` and takes the flow with it."""
    rejects(scope, "give its UA_tank_hx", m_dot_w_rated=flow)
    taken(scope, m_dot_w_rated=flow, UA_tank_hx=1000.0)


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


#: Time units a figure in words names [s].
TIME_WORDS = {"nanosecond": 1e-9, "microsecond": 1e-6, "millisecond": 1e-3, "second": 1.0}
#: Counts and shares a figure in words names.
COUNT_WORDS = {
    word: float(n)
    for n, word in enumerate(
        ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"), 1
    )
}
WORD_VALUES = {
    **TIME_WORDS,
    **COUNT_WORDS,
    "single": 1.0,
    "both": 2.0,
    "pair": 2.0,
    "dual": 2.0,
    "double": 2.0,
    "triple": 3.0,
    "once": 1.0,
    "twice": 2.0,
    "half": 0.5,
}


def pump_parameters(head: float, power: float) -> dict[str, Any]:
    """A pump map with this many head and input-power coefficients."""
    return dict(
        head_coefficients=[0.0] * int(head),
        power_coefficients=[0.0] * int(power),
        speed_min=0.1,
        speed_max=1.0,
        flow_per_speed_min_m3_h=0.1,
        flow_per_speed_max_m3_h=10.0,
    )


def pump_map_counts(head: float, power: float) -> bool:
    """Whether a pump map with this many head and input-power coefficients is taken."""
    try:
        PumpPerformanceMap(pump_parameters(head, power))
    except ValueError as error:
        assert "coefficients" in str(error), error
        return False
    return True


def pump_coefficients(which: int) -> Callable[..., None]:
    """The map takes the stated number of coefficients of one kind (``which`` 0: head, 1: input power), and
    refuses one fewer and one more whatever the number of the other kind; the model's constructor, given the
    map as ``pump_map``, does the same."""

    def counts(n: float, other: int) -> tuple[float, float]:
        return (n, other) if which == 0 else (other, n)

    def rule(scope: str, n: float) -> None:
        others = range(1, 13)
        taken_with = [other for other in others if pump_map_counts(*counts(n, other))]
        assert taken_with, n
        for wrong in (n - 1, n + 1):
            assert not any(pump_map_counts(*counts(wrong, other)) for other in others), wrong
        other = int(one(taken_with))
        build(scope, pump_map=pump_parameters(*counts(n, other)))
        for wrong in (n - 1, n + 1):
            rejects(scope, "coefficients", pump_map=pump_parameters(*counts(wrong, other)))

    return rule


def whole(n: float) -> int:
    """A count read from the page as a whole number of at least one (no truncation of "half" to 0)."""
    assert float(n).is_integer() and n >= 1, n
    return int(n)


def flows_tried(scope: str, n: float) -> None:
    """``"optimal_power"`` first tries ``n`` evenly spaced flows from ``ground_flow_min_lpm`` to
    ``ground_flow_max_lpm``, with ``ground_flow_ref_lpm`` and ``ground_flow_constant_lpm`` where they lie in that
    range, in increasing order.

    Observed in a run of the model: its flow choice (:func:`tmhp.ground_flow_control.select_ground_flow`) gets the
    model's loop and a callback that evaluates a flow; the callback is wrapped to record each flow and report no
    operating point there, so that no minimisation follows.
    """
    model = build(scope, ground_flow_control="optimal_power")
    module = model_module(scope)
    original = module.select_ground_flow
    choices: list[list[float]] = []

    def spy(evaluate: Callable[[float], dict[str, Any]], settings: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
        tried: list[float] = []
        choices.append(tried)

        def record(ratio: float) -> dict[str, Any]:
            tried.append(ratio * model.ground_flow_ref_lpm)
            return {"converged": False, "failure_reason": "ground_hx_capacity_insufficient"}

        return original(record, settings, *args, **kwargs)

    with quiet(), pytest.MonkeyPatch.context() as patch:
        patch.setattr(module, "select_ground_flow", spy)
        model.analyze_steady(**CALLS[scope])
    assert choices, scope
    lo, hi = model.ground_flow_min_lpm, model.ground_flow_max_lpm
    extra = [v for v in (model.ground_flow_ref_lpm, model.ground_flow_constant_lpm) if lo <= v <= hi]
    stated = sorted(set(np.linspace(lo, hi, whole(n)).tolist() + extra))
    assert len(stated) >= whole(n) >= 2, stated
    assert choices[0] == pytest.approx(stated, rel=1e-12), (choices[0], stated)


FRACTIONS = re.compile(r"ground_hx_\w+_fraction")


def fractions_in_sum(scope: str, n: float) -> None:
    """The constructor has ``n`` resistance fractions, and each of them enters the sum that must be 1."""
    names = [name for name in inspect.signature(MODELS[scope].__init__).parameters if FRACTIONS.fullmatch(name)]
    assert len(names) == n, names
    shares = dict(zip(names, (0.5, 0.3, 0.2), strict=True))
    build(scope, **shares)
    for name in names:
        rejects(scope, "sum to", **{**shares, name: step(shares[name], 1)})


#: The options the sentence names as using the properties of water, in its order, each with the part of the
#: UserWarning that names it: the pump pressure loss, ``variable_Rb``, the coupled ground-flow solver's
#: loop-temperature closure and the dynamic borehole.
WATER_OPTIONS: tuple[tuple[dict[str, Any], str], ...] = (
    (dict(hydraulic_pump=True), "the hydraulic pump model computes the pipe loss"),
    (dict(variable_Rb=True), "the flow-dependent borehole resistance"),
    (dict(ground_flow_control="optimal_power"), "the coupled ground-flow solver"),
    (dict(borehole_dynamics=True), "borehole"),
)


def water_warning(scope: str, **kwargs: Any) -> str:
    """The UserWarning a model with an antifreeze mixture chosen explicitly issues because the loop is evaluated
    as water ("" if none)."""
    with warnings.catch_warnings(record=True) as caught, contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("always")
        MODELS[scope](source_fluid="MEG-25%", **kwargs)
    found = [str(w.message) for w in caught if "is applied to the freezing limit" in str(w.message)]
    assert len(found) <= 1, found
    return found[0] if found else ""


def first_options_warn(scope: str, n: float) -> None:
    """Each of the first ``n`` options of :data:`WATER_OPTIONS` issues the UserWarning, naming that option; the
    others issue none (at least one of the options is not among the first ``n``, so that both checks run)."""
    count = whole(n)
    assert count < len(WATER_OPTIONS), count
    assert not water_warning(scope)
    for i, (option, named) in enumerate(WATER_OPTIONS):
        message = water_warning(scope, **option)
        if i < count:
            assert named in message, (option, message)
        else:
            assert not message, (option, message)


#: The arguments that describe the field: any of them given, the caller's field is checked against the load.
FIELD_ARGS = ("N_1", "N_2", "H_b")


def any_field_argument(scope: str, n: float) -> None:
    """There are ``n`` field arguments, and a field any one of them describes warns above 80 W/m."""
    assert len(FIELD_ARGS) == n
    given = dict(N_1=1, N_2=1, H_b=200.0)
    for name in FIELD_ARGS:
        field_warning(lambda load, name=name: {name: given[name], "hp_capacity": capacity_for(load, 200.0)})(
            scope, 80.0
        )


def outdoor_conductances(scope: str, n: float) -> None:
    """The air-to-air unit has ``n`` outdoor-coil conductances, and its runs solve the outdoor coil with them:
    ``UA_ou_rated`` as the condenser in cooling, ``UA_ou_evap_rated`` as the evaporator in heating."""
    names = [name for name in inspect.signature(MODELS[scope].__init__).parameters if name.startswith("UA_ou")]
    assert len(names) == n, names
    model = default(scope)
    module = model_module(scope)
    original = module.calc_HX_perf_for_target_heat
    seen: dict[str, set[float]] = {}
    mode = [""]

    def spy(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("A_cross") == model.A_cross_ou:
            seen.setdefault(mode[0], set()).add(kwargs["UA_rated"])
        return original(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(module, "calc_HX_perf_for_target_heat", spy)
        for mode[0], call in (("cooling", CALLS[scope]), ("heating", HEATING_CALLS[scope])):
            with quiet():
                result = model.analyze_steady(**call)
            assert running(result) and result["mode"] == mode[0], result
    assert seen == {"cooling": {model.UA_ou_rated}, "heating": {model.UA_ou_evap_rated}}, seen
    assert len(set().union(*seen.values())) == n


def legs(scope: str) -> list[list[tuple[float, float]]]:
    """The leg centres, in units of ``D_s``, of every U-tube the constructor computes ``R_b`` with (pygfunction's
    ``SingleUTube``)."""
    import pygfunction

    original = pygfunction.pipes.SingleUTube
    found: list[list[tuple[float, float]]] = []

    def spy(pos: list[tuple[float, float]], *args: Any, **kwargs: Any) -> Any:
        found.append([tuple(p) for p in pos])
        return original(pos, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pygfunction.pipes, "SingleUTube", spy)
        build(scope)
    assert found, scope
    D_s = signature_default(scope, "D_s")
    return [[(x / D_s, y / D_s) for x, y in pos] for pos in found]


def leg_count(scope: str, n: float) -> None:
    """The computed ``R_b`` is that of a U-tube with ``n`` legs."""
    assert {len(pos) for pos in legs(scope)} == {n}


def shank_spacing(scope: str, share: float, n: float) -> None:
    """``D_s`` is ``share`` of the distance between the centres of the ``n`` legs, on either side of the axis."""
    for pos in legs(scope):
        assert len(pos) == n, pos
        (x0, y0), (x1, y1) = pos
        assert share * math.hypot(x1 - x0, y1 - y0) == pytest.approx(1.0, rel=1e-12), pos
        assert (x0 + x1, y0 + y1) == pytest.approx((0.0, 0.0), abs=1e-12), pos


def u_tubes(scope: str, n: float) -> None:
    """The computed ``R_b`` is that of ``n`` U-tube(s) in the borehole: each cross-section holds ``2 n`` legs."""
    for pos in legs(scope):
        assert len(pos) == 2 * n, pos


def model_module(scope: str) -> Any:
    return sys.modules[MODELS[scope].__module__]


def lumped_tank_nodes(scope: str, n: float) -> None:
    """The lumped tank is ``n`` fully mixed node(s): no multi-node tank is built, and each step of a dynamic run
    solves the energy balance for ``n`` tank temperature(s) holding the heat capacity of the whole tank."""
    model = build(scope, tank_model="lumped")
    assert model._tank is None
    module = model_module(scope)
    original = module.solve_lumped_tank
    solved: list[tuple[int, float]] = []

    def spy(residual: Callable[..., Any], T_guess_K: float, **kwargs: Any) -> float:
        solved.append((int(np.size(T_guess_K)), kwargs["C_tank"]))
        return original(residual, T_guess_K, **kwargs)

    steps = 2
    with quiet(), contextlib.redirect_stderr(io.StringIO()), pytest.MonkeyPatch.context() as patch:
        patch.setattr(module, "solve_lumped_tank", spy)
        model.analyze_dynamic(
            steps * 3600,
            3600,
            50.0,
            np.full(steps, 0.2 / 60.0),
            np.full(steps, 5.0),
            T_sup_w_schedule=np.full(steps, 15.0),
            T_sur_schedule=np.full(steps, 20.0),
        )
    assert len(solved) == steps, solved
    for size, capacity in solved:
        assert size == n, size
        assert capacity == pytest.approx(rho_w * c_w * model.V_tank_full, rel=1e-12)


def coils_at_whole_flow(scope: str, n: float) -> None:
    """The source heat of a coil of six parallel pipes is that of ``n`` coil(s) of length ``H_b`` with ``R_b`` at the
    whole loop flow ``m``: ``Q = n eps m c_p (T_water - T_in)``, ``eps = 1 - exp(-H_b / (R_b m c_p))``."""
    model = build(scope, N_1=2, N_2=3)
    fluid = model.source_fluid
    m_cp = model.dV_b_f_m3s * fluid.rho * fluid.cp
    T_water_K, Q = 283.15, 4_000.0
    T_in_K = model._source_fluid_K(T_water_K, Q)[1]
    eps = -math.expm1(-model.H_b / (model.R_b * m_cp))
    assert n * eps * m_cp * (T_water_K - T_in_K) == pytest.approx(Q, rel=1e-12)


#: A heating call of the air-to-air and the water-to-air unit (CALLS holds a cooling one).
HEATING_CALLS: dict[str, dict[str, float]] = {
    "ASHP": dict(Q_r_iu=-3_000.0, T0=7.0),
    "GSHP": dict(Q_r_iu=-3_000.0, T0=5.0),
}


def indoor_conductances(scope: str, n_values: float, n_modes: float) -> None:
    """The indoor coil is solved with ``n_values`` rated conductance(s), ``UA_iu_rated``, over ``n_modes`` modes: the
    modes the unit is rated in, each run once."""
    model = default(scope)
    module = model_module(scope)
    original = module.calc_HX_perf_for_target_heat
    seen: dict[str, set[float]] = {}
    mode = [""]

    def spy(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("A_cross") == model.A_cross_iu and kwargs.get("dV_fan_ref") == model.dV_iu_fan_a_ref:
            seen.setdefault(mode[0], set()).add(kwargs["UA_rated"])
        return original(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(module, "calc_HX_perf_for_target_heat", spy)
        for mode[0], call in (("cooling", CALLS[scope]), ("heating", HEATING_CALLS[scope])):
            with quiet():
                result = model.analyze_steady(**call)
            assert running(result) and result["mode"] == mode[0], result
    assert set(seen) == set(RATING_STANDARDS[scope]) and len(seen) == n_modes, seen
    conductances = set().union(*seen.values())
    assert conductances == {model.UA_iu_rated} and len(conductances) == n_values, conductances


def branches_in_loss(scope: str, n: float) -> None:
    """The pump power a run reports is ``dp V / pump_efficiency`` with ``dp`` the loss of ``n`` U-tube branch(es)
    of length ``2 H_b`` carrying one borehole's share of the run's flow, in a field of four boreholes in parallel
    (water properties, the bore ``2 r_in`` and ``pipe_roughness``, as the entry says), plus
    ``dp_aux_ref (V / V_rated)^dp_aux_exponent`` with ``V_rated`` the flow ``ground_flow_ref_lpm``."""
    model, result = hydraulic_run(scope)
    assert (model.N_1, model.N_2) == (2, 2)
    V = result["ground_flow [m3/s]"]
    branch = u_tube_loss(scope, 2.0 * model.H_b)
    aux = DP_AUX * (V / (model.ground_flow_ref_lpm / 60_000.0)) ** signature_default(scope, "dp_aux_exponent")
    stated = (n * branch + aux) * V / signature_default(scope, "pump_efficiency")
    assert aux < n * branch  # the branch loss is most of the pump power
    assert result["E_pmp [W]"] == pytest.approx(stated, rel=1e-9), (result["E_pmp [W]"], stated)


def rb_at_every_flow(scope: str, n: float) -> None:
    """With ``variable_Rb`` False runs at the least, the reference and the most loop flow (``ground_flow_min_lpm``,
    ``ground_flow_ref_lpm``, ``ground_flow_max_lpm``) report ``n`` value(s) of ``R_b*`` (``R_b_eff [mK/W]``), the
    model's ``R_b``; with True each of these flows reports its own."""
    for variable in (False, True):
        model = build(scope, variable_Rb=variable)
        flows = [getattr(model, f"ground_flow_{end}_lpm") for end in ("min", "ref", "max")]
        assert len(set(flows)) == len(flows) == 3, flows
        values = set()
        for flow in flows:
            with quiet():
                result = model.analyze_steady(**CALLS[scope], ground_flow_lpm=flow)
            assert running(result) and result["ground_flow [m3/s]"] == pytest.approx(flow / 60_000.0), result
            values.add(result["R_b_eff [mK/W]"])
        if variable:
            assert len(values) == len(flows), values
        else:
            assert values == {model.R_b} and len(values) == n, values


def computed_at_construction(scope: str, n: float) -> None:
    """``R_b`` None is computed ``n`` time(s) by the constructor and not again in a run."""
    original = tmhp.g_function.calc_submerged_coil_thermal_resistance
    calls = [0]

    def spy(*args: Any, **kwargs: Any) -> float:
        calls[0] += 1
        return original(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tmhp.g_function, "calc_submerged_coil_thermal_resistance", spy)
        model = build(scope)
        assert calls[0] == n, calls
        assert running(steady(scope, model))
        assert calls[0] == n, calls


def window_split(scope: str, n: float) -> None:
    """A window across midnight is refused; as ``n`` windows, one up to midnight and one from it, it is taken, and a
    dynamic run of 25 hourly steps with a draw that keeps the tank calling runs the compressor in the hours of
    each window (22 and 23 h, 0 and 1 h, and 0 h again on the next day) and in no other."""
    rejects(scope, "hp_on_schedule", hp_on_schedule=[(22.0, 2.0)])
    pieces = [(22.0, 24.0), (0.0, 2.0)]
    assert len(pieces) == n
    taken(scope, hp_on_schedule=pieces)
    steps = 25
    extra = {"t_max_s": 2 * 86_400.0} if scope == "GSHPB" else {}
    frame = boiler_run(scope, steps, 3600.0, 30.0, 0.2 / 60.0, hp_on_schedule=pieces, **extra)
    hours = np.flatnonzero(frame["hp_is_on"].to_numpy(dtype=bool)).tolist()
    windows = [k for k in range(steps) if any(start <= k % 24 < end for start, end in pieces)]
    assert hours == windows == [0, 1, 22, 23, 24], (hours, windows)


def one_borehole(scope: str, n: float) -> None:
    """The default field is ``n`` borehole(s)."""
    assert default(scope).n_boreholes == n


def ascending(count: int) -> tuple[float, ...]:
    """``count`` increasing positive temperature differences [K]: 2, 3, ..."""
    return tuple(float(k) for k in range(2, 2 + count))


@functools.cache
def approach_count(scope: str) -> int:
    """The number of elements the constructor takes for ``dT_approach_bounds``, of 0 to 5 increasing bounds."""
    counts = []
    for count in range(6):
        try:
            build(scope, dT_approach_bounds=ascending(count))
        except ValueError as error:
            assert "dT_approach_bounds" in str(error), error
        else:
            counts.append(count)
    return int(one(counts))


def approach_pair(scope: str, n: float) -> None:
    """``dT_approach_bounds`` takes ``n`` values and the model keeps them; one fewer or one more is refused."""
    count = whole(n)
    assert count == approach_count(scope), (count, approach_count(scope))
    assert taken(scope, dT_approach_bounds=ascending(count)).dT_approach_bounds == ascending(count)
    for wrong in (count - 1, count + 1):
        rejects(scope, "dT_approach_bounds", dT_approach_bounds=ascending(wrong))


def approach_bounds_positive(scope: str, n: float) -> None:
    """The ``n`` bounds are all the constructor takes, and each of them is refused at 0 on its own, by an error that
    names that bound."""
    count = whole(n)
    assert count == approach_count(scope), (count, approach_count(scope))
    for i in range(count):
        bounds = list(ascending(count))
        bounds[i] = 0.0
        rejects(scope, rf"dT_approach_bounds\[{i}\]", dT_approach_bounds=tuple(bounds))


def coil_approaches(result: dict[str, Any]) -> tuple[float, float]:
    """The approaches of the air-to-air unit's evaporator and condenser in a run [K]: the air entering the
    evaporator less the evaporating temperature, and the condensing temperature less the air entering the
    condenser."""
    indoor, outdoor = result["T_iu_a_in [°C]"], result["T_ou_a_in [°C]"]
    evaporator_air, condenser_air = (indoor, outdoor) if result["mode"] == "cooling" else (outdoor, indoor)
    return evaporator_air - result["T_ref_evap_sat [°C]"], result["T_ref_cond_sat_l [°C]"] - condenser_air


def approach_bounds_coils(scope: str, n: float) -> None:
    """The bounds hold for ``n`` coils, the evaporator and the condenser: with the lower bound raised to 13 K, a
    cooling and a heating run keep both approaches within the bounds, where with the default bounds each of them
    lies below 13 K in one of the runs."""
    low, high = 13.0, 30.0
    free, bounded = default(scope), build(scope, dT_approach_bounds=(low, high))
    runs: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for call in (CALLS[scope], HEATING_CALLS[scope]):
        with quiet():
            results = (free.analyze_steady(**call), bounded.analyze_steady(**call))
        assert all(running(result) for result in results), results
        runs.append((coil_approaches(results[0]), coil_approaches(results[1])))
    assert len(runs[0][0]) == whole(n)
    for coil in range(whole(n)):
        assert min(run[0][coil] for run in runs) < low, (coil, runs)
        for _, approaches in runs:
            assert low - 1e-6 <= approaches[coil] <= high, (coil, runs)


def limits_clipped(scope: str, n: float) -> None:
    """The ``n`` limits given outside the band are each clipped onto it."""
    limits = iu_clipped(scope)
    assert len(limits) == n
    assert limits[0] > 0.05 and limits[1] < 1.5, limits


def solved_unless_both(scope: str, n: float) -> None:
    """Nothing is solved (``reference_state`` None) when the ``n`` arguments are all given; with any of them left
    out the reference state is solved."""
    given = dict(rps_rated=60.0, m_dot_ref_rated=0.02)
    assert len(given) == n
    assert build(scope, **given).reference_state is None
    for name in given:
        assert build(scope, **{k: v for k, v in given.items() if k != name}).reference_state is not None, name


def ground_ua_calls(scope: str, model: Any) -> tuple[dict[str, list[tuple[Any, ...]]], dict[str, dict[str, Any]]]:
    """The arguments a cooling (GSHP only) and a heating run pass to the ground exchanger's conductance, and its
    value, by mode; and the results of the runs."""
    module = model_module(scope)
    original = module.ground_hx_UA
    calls: dict[str, list[tuple[Any, ...]]] = {}
    results: dict[str, dict[str, Any]] = {}
    mode = [""]

    def spy(*args: Any) -> float:
        value = original(*args)
        calls.setdefault(mode[0], []).append((*args[1:], value))
        return value

    modes = (
        (("cooling", CALLS[scope]), ("heating", HEATING_CALLS[scope]))
        if scope == "GSHP"
        else (("heating", CALLS[scope]),)
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(module, "ground_hx_UA", spy)
        for mode[0], call in modes:
            with quiet():
                results[mode[0]] = model.analyze_steady(**call)
            assert running(results[mode[0]]) and results[mode[0]]["mode"] == mode[0], results[mode[0]]
    return calls, results


def ground_ua_roles(scope: str, n: float) -> None:
    """A ``ground_hx_ua_per_capacity`` alone sets the conductance the ground heat exchanger runs with in ``n`` roles:
    the condenser of a cooling run and the evaporator of a heating run (by default the two differ). Each run reports
    it as ``UA_ground [W/K]``, and the ground exchanger's heat it reports is the one that conductance carries
    (:func:`ground_heat`)."""
    model = build(scope, ground_hx_ua_per_capacity=0.05)
    results = ground_ua_calls(scope, model)[1]
    assert len(results) == n, results
    for mode, result in results.items():
        assert result["UA_ground [W/K]"] == pytest.approx(0.05 * model.hp_capacity, rel=1e-12), (mode, result)
        heat = ground_heat(model, result)
        assert heat == pytest.approx(result["Q_HX_available [W]"], rel=1e-9), (mode, heat)
    assert default(scope).UA_ground_evap_rated != default(scope).UA_ground_rated


def ground_heat(model: Any, result: dict[str, Any]) -> float:
    """The heat [W] the ground heat exchanger carries at the conductance, flow and temperatures a run reports:
    ``eps C (T_in - T_evap)`` in heating and ``eps C (T_cond - T_in)`` in cooling, with
    ``eps = 1 - exp(-UA_ground / C)``, ``C`` the heat-capacity rate of ``source_fluid`` at ``ground_flow [m3/s]`` and
    ``T_in`` the loop liquid entering it (``T_bhe_f_out [°C]``) warmed by ``E_pmp [W]``."""
    fluid = model.source_fluid
    C = result["ground_flow [m3/s]"] * fluid.rho * fluid.cp
    T_in = result["T_bhe_f_out [°C]"] + result["E_pmp [W]"] / C
    eps = -math.expm1(-result["UA_ground [W/K]"] / C)
    if result["mode"] == "cooling":
        return eps * C * (result["T_ref_cond_sat_l [°C]"] - T_in)
    return eps * C * (T_in - result["T_ref_evap_sat [°C]"])


def ground_ua_flows(scope: str, n: float) -> None:
    """With ``variable_ground_hx_UA`` the conductance a run reports (``UA_ground [W/K]``) is the stated formula of the
    ``n`` flows the run reports, the loop liquid's (``ground_flow [m3/s]`` over ``ground_flow_ref_lpm``) and the
    refrigerant's (``m_dot_ref [kg/s]`` over the model's ``m_dot_ref_rated``), and it is the conductance the run's
    heat comes from: the heat :func:`ground_heat` gives with it is the ground exchanger's heat the run reports
    (``Q_HX_available [W]``, ``Q_ref_ground [W]``). The coupled solver (``ground_flow_control="optimal_power"``) takes
    both flows off their rated values, far enough that either flow taken at its rated value changes the formula, so
    a flow the model passes wrongly, or fixes at its rated value, changes the conductance."""
    model = build(scope, variable_ground_hx_UA=True, ground_flow_control="optimal_power")
    f = [signature_default(scope, f"ground_hx_{k}_fraction") for k in ("fluid", "refrigerant", "constant")]
    e = [signature_default(scope, f"ground_hx_{k}_exponent") for k in ("fluid", "refrigerant")]
    V_rated, m_rated = model.ground_flow_ref_lpm / 60_000.0, model.m_dot_ref_rated
    rated = {"cooling": model.UA_ground_rated, "heating": model.UA_ground_evap_rated} if scope == "GSHP" else {}

    def stated(UA_rated: float, ratio: float, m_ref: float) -> float:
        return UA_rated / (f[0] * ratio ** -e[0] + f[1] * (m_ref / m_rated) ** -e[1] + f[2])

    results = ground_ua_calls(scope, model)[1]
    assert results, scope
    for mode, result in results.items():
        UA_rated = rated.get(mode, getattr(model, "UA_ground", None))
        ratio = result["ground_flow [m3/s]"] / V_rated
        m_ref = result["m_dot_ref [kg/s]"]
        flows = (ratio, m_ref / m_rated)
        assert len(flows) == n
        value = result["UA_ground [W/K]"]
        assert value == pytest.approx(stated(UA_rated, ratio, m_ref), rel=1e-9), (mode, value)
        for r, m in ((1.0, m_ref), (ratio, m_rated)):  # either flow at its rated value
            assert stated(UA_rated, r, m) != pytest.approx(value, rel=1e-3), (mode, flows)
        heat = ground_heat(model, result)
        assert heat == pytest.approx(result["Q_HX_available [W]"], rel=1e-9), (mode, heat)
        assert heat == pytest.approx(result["Q_ref_ground [W]"], rel=1e-6), (mode, heat)


def spacing_both_sides(scope: str, n: float) -> None:
    """The field the g-function is computed for has the spacing ``B`` along ``n`` sides: a field of 2 by 3
    boreholes with ``B`` = 7 m has them 7 m apart along each."""
    import pygfunction

    original = pygfunction.borefield.Borefield.rectangle_field.__func__
    fields: list[Any] = []

    def spy(cls: type, *args: Any, **kwargs: Any) -> Any:
        fields.append(original(cls, *args, **kwargs))
        return fields[-1]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pygfunction.borefield.Borefield, "rectangle_field", classmethod(spy))
        build(scope, N_1=2, N_2=3, B=7.0)
    assert fields, scope
    for field in fields:
        sides = [np.diff(np.unique(np.round(axis, 9))) for axis in (field.x, field.y)]
        assert len(sides) == n
        for gaps in sides:
            assert gaps.size and gaps == pytest.approx(7.0, rel=1e-12), sides


def schedule_in_both(scope: str, n: float) -> None:
    """A multi-node tank's rows take the mains water of ``T_sup_w_schedule`` (10 °C) in ``n`` columns, whatever
    ``T_tank_w_in`` the constructor got: they report it as ``T_tank_w_in [°C]``, and ``T_mix_w_out [°C]`` is the
    mix of it with the water leaving the top in the flows the valve takes."""
    columns = ("T_tank_w_in [°C]", "T_mix_w_out [°C]")
    assert len(columns) == n
    runs = [boiler_run(scope, 2, 600.0, 60.0, 1e-4, tank_model="stratified", T_tank_w_in=T) for T in (15.0, 10.0)]
    frame = runs[0]
    hot, cold = frame["dV_tank_w_out [m3/s]"].to_numpy(), frame["dV_mix_sup_w_in [m3/s]"].to_numpy()
    assert (hot > 0).all() and (cold > 0).all(), (hot, cold)  # the valve mixes
    mixed = (hot * frame["T_tank_w_out [°C]"].to_numpy() + cold * 10.0) / (hot + cold)
    assert (frame["T_tank_w_in [°C]"].to_numpy() == 10.0).all()
    assert frame["T_mix_w_out [°C]"].to_numpy() == pytest.approx(mixed, rel=1e-9)
    for column in columns:
        assert runs[0][column].to_numpy() == pytest.approx(runs[1][column].to_numpy(), rel=1e-12), column


@dataclass(frozen=True)
class Words:
    """Figures in words at the ``{}`` of ``template`` (words of :data:`WORD_VALUES`), checked by ``rule``."""

    scope: str
    arg: str
    template: str
    rule: Callable[..., None]


WORDS: list[Words] = [
    *[Words(s, "min_off_time_s", "treats times below a {} as instants", instant) for s in BOILERS],
    *[Words(s, "pump_map", "``head_coefficients`` ({}, head", pump_coefficients(0)) for s in GROUND],
    *[Words(s, "pump_map", "``power_coefficients`` ({}, electric", pump_coefficients(1)) for s in GROUND],
    *[Words(s, "ground_flow_control", "; {} evenly spaced flows are tried", flows_tried) for s in GROUND],
    *[Words(s, "ground_hx_fluid_fraction", "The {} fractions must sum", fractions_in_sum) for s in GROUND],
    *[Words(s, "source_fluid", "one of the first {} issues a UserWarning", first_options_warn) for s in GROUND],
    Words("GSHPB", "N_1", "When any of the {} is given", any_field_argument),
    Words("ASHP", "rated_condition", "the {} conductances take air", outdoor_conductances),
    *[Words(s, "D_s", "{} the distance between the centres of the {} U-tube legs", shank_spacing) for s in GROUND],
    Words("WSHPB", "D_s", "{} the distance between the centres of the coil's {} legs", shank_spacing),
    Words("WSHPB", "H_b", "a U-tube whose {} legs each run", leg_count),
    Words("WSHPB", "R_b", "a U-tube whose {} legs lie", leg_count),
    Words("GSHPB", "tank_model", '``"lumped"``: {} fully mixed node', lumped_tank_nodes),
    Words("WSHPB", "N_1", "is that of {} coil of length ``H_b``", coils_at_whole_flow),
    *[
        Words(s, "UA_iu_rated", "``dV_iu_fan_a_rated``, {} value in {} modes", indoor_conductances)
        for s in ("ASHP", "GSHP")
    ],
    *[Words(s, "hydraulic_pump", "Darcy-Weisbach loss of {} U-tube branch", branches_in_loss) for s in GROUND],
    *[Words(s, "R_b", "multipole method for a {} U-tube", u_tubes) for s in GROUND],
    *[Words(s, "variable_Rb", "False uses {} ``R_b*`` at every flow", rb_at_every_flow) for s in GROUND],
    Words("WSHPB", "R_b", "None: computed {} at construction", computed_at_construction),
    *[Words(s, "hp_on_schedule", "Split a window across midnight in {};", window_split) for s in BOILERS],
    Words("GSHPB", INTRO, "machine on {} 200 m borehole", one_borehole),
    Words("ASHP", "dT_approach_bounds", "a ``(min, max)`` {} that bounds", approach_pair),
    Words("ASHP", "dT_approach_bounds", "that bounds {} coils:", approach_bounds_coils),
    Words("ASHP", "dT_approach_bounds", "{} must be positive and", approach_bounds_positive),
    *[
        Words(s, "dV_iu_fan_a_min", "``vsd_coeffs_iu``) {} limits are clipped", limits_clipped)
        for s in ("ASHP", "GSHP")
    ],
    Words("GSHP", "m_dot_ref_rated", "are {} given nothing is solved", solved_unless_both),
    *[Words(s, "m_dot_ref_rated", "With {} given, nothing is solved", solved_unless_both) for s in NOT_GSHP],
    Words("GSHP", "ground_hx_ua_per_capacity", "and {} roles use it", ground_ua_roles),
    *[Words(s, "variable_ground_hx_UA", "with {} flows through it", ground_ua_flows) for s in GROUND],
    *[Words(s, "B", "the same along {} sides", spacing_both_sides) for s in GROUND],
    Words("GSHPB", "T_tank_w_in", "use the schedule in {}.", schedule_in_both),
]

#: Figures in words that are part of a name, not a count of the code.
CATEGORY = "part of the name of a kind of equipment or system the curve or value is taken from, not a count of the code"
WORDS_EXEMPT: list[Exempt] = [
    *exempt(("ASHPB", "ASHP", "GSHPB", "WSHPB"), "PR_cycle_max", "the limit of a {}-stage scroll", CATEGORY),
    Exempt("GSHP", "PR_cycle_max", "the {}-stage scroll limit", CATEGORY),
    Exempt("ASHPB", "vsd_coeffs", "the PNNL-26917 {}-zone VAV curve", CATEGORY),
    Exempt("ASHP", "vsd_coeffs_ou", "the PNNL-26917 {}-zone VAV curve", CATEGORY),
    *exempt(("ASHP", "GSHP"), "vsd_coeffs_iu", "the {}-zone VAV curve of PNNL", CATEGORY),
    Exempt("ASHP", "dV_ou_fan_a_rated", "airflow {}-split outdoor units", CATEGORY),
]


def _row_id(row: Bound | Exempt | Words) -> str:
    return f"{row.scope}-{row.arg}-{row.template[:40]}"


# ---------------------------------------------------------------------------
# The tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("row", [pytest.param(row, id=_row_id(row)) for row in BOUND])
def test_a_figure_is_what_the_code_gives(row: Bound) -> None:
    cells = [cell for cell, _ in read(row.scope, row.arg, row.template)]
    what = f"{row.scope} {row.arg}: {row.template!r}"
    assert row.rule or row.value or row.result, what
    if row.rule is not None:
        row.rule(row.scope, *(value(cell) for cell in cells))
    for how in (row.value, row.result):
        if how is None:
            continue
        expected = how(row.scope)
        assert expected is not None, what
        numbers = expected if isinstance(expected, tuple) else (expected,)
        assert len(numbers) == len(cells), what
        for cell, number in zip(cells, numbers, strict=True):
            states(cell, float(number), what)


@pytest.mark.parametrize("row", [pytest.param(row, id=_row_id(row)) for row in EXEMPT])
def test_an_exempt_figure_is_on_the_page(row: Exempt) -> None:
    assert read(row.scope, row.arg, row.template)
    assert row.reason


def find_words(scope: str, arg: str, template: str) -> list[tuple[str, int]]:
    """The words at the ``{}`` of ``template`` in the entry, with their offsets; the phrase occurs exactly once."""
    pattern = r"(\w+)".join(re.escape(part) for part in flat(template).split("{}"))
    found = list(re.finditer(pattern, text(scope, arg)))
    assert len(found) == 1, f"{scope} {arg}: the phrase {template!r} occurs {len(found)} times"
    match = found[0]
    return [(match.group(i), match.start(i)) for i in range(1, (match.re.groups or 0) + 1)]


def read_words(scope: str, arg: str, template: str) -> tuple[str, ...]:
    """The words at the ``{}`` of ``template`` in the entry; the phrase occurs exactly once."""
    return tuple(word for word, _ in find_words(scope, arg, template))


@pytest.mark.parametrize("row", [pytest.param(row, id=_row_id(row)) for row in WORDS])
def test_a_figure_in_words_is_what_the_code_gives(row: Words) -> None:
    words = read_words(row.scope, row.arg, row.template)
    row.rule(row.scope, *(WORD_VALUES[word.lower()] for word in words))


@pytest.mark.parametrize("row", [pytest.param(row, id=_row_id(row)) for row in WORDS_EXEMPT])
def test_an_exempt_figure_in_words_is_on_the_page(row: Exempt) -> None:
    assert all(word.lower() in WORD_VALUES for word in read_words(row.scope, row.arg, row.template))
    assert row.reason


#: Words of :data:`WORD_VALUES` the entries mostly use for something else than a count: "one" as a pronoun ("a
#: larger one is delivered short"), "once" as a conjunction ("once the superheat is 0") and "second" as an ordinal
#: ("the second side"). Where one of them counts, its row binds it, but the coverage below does not ask for them.
UNCOUNTED = ("one", "once", "second")
COUNTED = re.compile(r"\b(" + "|".join(w for w in WORD_VALUES if w not in UNCOUNTED) + r")\b", re.IGNORECASE)


def test_every_figure_in_words_is_bound_or_exempt_once() -> None:
    """Every count word of :data:`WORD_VALUES` but the :data:`UNCOUNTED` in every entry and intro ("both", "pair",
    "two"…) is read by exactly one row of :data:`WORDS` or :data:`WORDS_EXEMPT`, so that a count in words cannot
    appear unchecked."""
    covered: dict[tuple[str, str], dict[int, list[str]]] = {}
    for kind, rows in (("bound", WORDS), ("exempt", WORDS_EXEMPT)):
        for row in rows:
            for _, offset in find_words(row.scope, row.arg, row.template):
                covered.setdefault((row.scope, row.arg), {}).setdefault(offset, []).append(kind)
    unread, twice = [], []
    for scope, arg in entries():
        rows = covered.get((scope, arg), {})
        for match in COUNTED.finditer(text(scope, arg)):
            kinds = rows.get(match.start(), [])
            where = f"{scope} {arg}: {match.group()!r} at {match.start()}"
            unread += [where] if not kinds else []
            twice += [f"{where} ({kinds})"] if len(kinds) > 1 else []
    assert not unread, "figures in words neither bound nor exempt:\n" + "\n".join(unread)
    assert not twice, "figures in words read by two rows:\n" + "\n".join(twice)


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
        found = dict(figures(scope, arg))
        rows = covered.get((scope, arg), {})
        unread += [f"{scope} {arg}: {fig!r} at {at}" for at, fig in found.items() if at not in rows]
        twice += [
            f"{scope} {arg}: {found[at]!r} ({kinds})" for at, kinds in rows.items() if len(kinds) > 1 and at in found
        ]
        not_figures += [f"{scope} {arg}: offset {at}" for at in rows if at not in found]
    assert not unread, "figures neither bound nor exempt:\n" + "\n".join(unread)
    assert not twice, "figures read by two rows:\n" + "\n".join(twice)
    assert not not_figures, (
        "rows that read a number the count does not take for a figure (part of a name):\n" + "\n".join(not_figures)
    )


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
