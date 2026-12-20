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
import decimal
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

import CoolProp.CoolProp as CoolProp
import numpy as np
import pytest
import scipy.optimize

import tmhp
import tmhp._source_boiler
import tmhp.borehole
import tmhp.compressor_envelope
import tmhp.g_function
import tmhp.heat_exchanger
import tmhp.hx_fan
import tmhp.reference_state
import tmhp.stratified_tank
from tmhp import (
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPump,
    GroundSourceHeatPumpBoiler,
    WaterSourceHeatPumpBoiler,
)
from tmhp._constructor_docs import parse_groups
from tmhp.default_inputs import _hx_stratum, hx_duty_per_nameplate
from tmhp.pump import calc_pipe_pressure_drop

from ._docs_figures import NUMBER, Shown, decimals, flat, shown, states, states_clear, value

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


#: The result columns of the suction state: its quality and superheat.
QUALITY, SUPERHEAT = "x_ref_cmp_in [-]", "dT_ref_superheat [K]"
#: Water as the tank, the circulating water and the loop pressure loss take it: 1000 kg/m³, 4186 J/(kg K), 1 mPa s
#: (written here, so that the expected values do not move with the code's constants).
WATER_RHO, WATER_CP, WATER_MU = 1000.0, 4186.0, 1.0e-3
#: Dry air as an ideal gas at one atmosphere: gas constant [J/(kg K)], pressure [Pa] and heat capacity [J/(kg K)].
AIR_R, AIR_P, AIR_CP = 287.055, 101_325.0, 1005.0


#: The tmhp names other than the five models that the rows use, and how. None of them gives an expected value of a
#: figure: a spy only records what the model passes and calls the original; the rest give inputs, column names or
#: values the figure is not part of. (Read by ``reviews/e2-row-classes-7.py``.)
USES: dict[str, str] = {
    "tmhp._constructor_docs.parse_groups": (
        "the page itself: splits a constructor docstring into its entries, so that a row can read the figure under "
        "test, or another figure of the page it takes as an input (the source-side share of hp_capacity)"
    ),
    "tmhp.default_inputs._hx_stratum": (
        "the archive's leaving approach dT_out of an exchanger stratum, which the page names through estimate_hx_UA; "
        "the figure checked is the air temperature or the 1 of the law, not dT_out"
    ),
    "tmhp.default_inputs.hx_duty_per_nameplate": (
        "the archive's duty per watt of nameplate of a stratum, an input of the same law (not the figure checked)"
    ),
    "tmhp.pump.calc_pipe_pressure_drop": (
        "the Darcy-Weisbach friction law the entry names but does not state; the figure checked enters only its "
        "arguments (the branch length, the bore)"
    ),
    "tmhp.hx_fan.ASHRAE_VSD_COEFFICIENTS": "an input: the curve given to the constructor to build a model with it",
    "tmhp._source_boiler.pipe_reynolds": "spy: records the viscosity and flow the boiler passes to its Reynolds check",
    "tmhp.borehole.calc_local_borehole_thermal_resistance": (
        "spy: records the local and internal resistances the constructor computes"
    ),
    "tmhp.heat_exchanger.calc_UA_from_dV_fan": "spy: records the airflow and conductance a run passes",
    "tmhp.g_function.calc_submerged_coil_thermal_resistance": "spy: counts the constructor's calls",
    "tmhp.ground_defaults.calc_borehole_reynolds": "spy: records the viscosity and flow GSHP passes to its Reynolds check",
    "tmhp._source_boiler.SOURCE_HX_STRATUM": "the key of the boiler source exchanger's stratum in the archive (a name)",
    "tmhp.dynamic_context.check_hp_schedule_active": (
        "spy: records the hour of the day each step of a run passes to the schedule check, and calls it"
    ),
    "tmhp.dynamic_context.resolve_step_operation": (
        "spy: records the cut-out (T_limit_C) each step of a run hands its thermostat solve, and calls it"
    ),
    "tmhp.heat_exchanger.calc_HX_perf_for_target_heat": (
        "spy: records the rated conductance a run passes for a coil, and calls it"
    ),
    "tmhp._tank_solve.solve_lumped_tank": (
        "spy: records the number of temperatures and the heat capacity each step of a run solves for, and calls it"
    ),
    "tmhp.ground_flow_control.select_ground_flow": (
        "spy: wraps the callback a run hands its flow choice, to record each flow it tries (and report no operating "
        "point there)"
    ),
    "tmhp.ground_loop.ground_hx_UA": "spy: records the arguments and the value of each call a run makes",
    "tmhp.reference_state.solve_reference_state": (
        "spy: records the speed bound (rps_max) the constructor hands its rating solve, and calls it"
    ),
    "tmhp.stratified_tank.StratifiedTank": (
        "the class of a multi-node tank: named only to put the spy below in place of its sub-step method for one run"
    ),
    "tmhp.stratified_tank.StratifiedTank.substeps": (
        "spy: records the sub-step count a multi-node tank's step takes for its flows, and the flow per step over a "
        "node's volume, and calls the original method"
    ),
    "tmhp.stratified_tank.StratifiedTank._advance": (
        "spy: records the flow per step over a node's volume and the sub-step count each step of a multi-node tank "
        "reports it integrated, and calls the original method"
    ),
    "tmhp.stratified_tank.StratifiedTank._bands": (
        "spy: records the flow per sub-step over a node's volume of each implicit sub-step a multi-node tank builds, "
        "and calls the original method"
    ),
    "tmhp.compressor_envelope._control": (
        "spy: records the lowest suction quality (x_min) a run hands its discharge-temperature control, and calls it"
    ),
}


class Computed(float):
    """A number a solve, an inversion, a bisection, a run or a property call gives, not an exact constant of the code:
    a row compares it with its figure through :func:`tests._docs_figures.states_clear`, which also asks it to lie
    clear of a rounding boundary of the figure's last shown digit."""


def air_capacity_rate(dV: float, T_C: float) -> float:
    """The heat-capacity rate [W/K] of ``dV`` [m³/s] of dry air at ``T_C`` [°C]: ``c_p P / (R T) dV``."""
    return AIR_CP * AIR_P / (AIR_R * (T_C + 273.15)) * dV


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


def page(scope: str, arg: str, template: str) -> float:
    """The one figure at the ``{}`` of ``template`` in the entry: an input a rule takes from the page, where the
    sentence it checks depends on another figure of the docstring (the rated source-side heat's fraction, a design
    load)."""
    (cell,) = [cell for cell, _ in read(scope, arg, template)]
    return value(cell)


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
    assert running(result) and result[QUALITY] < 1.0, result
    return Computed(result[SUPERHEAT])


def barely_wet_limit(scope: str, share: float) -> float:
    """A ``T_dis_max`` the control meets with a suction quality ``share`` below 1.

    The discharge falls about linearly with the suction quality between the dry point at no superheat and the
    wet point :func:`superheat_when_wet` holds; the limit is put ``share`` of that quality range below the dry one.
    """
    wet = controlled(scope, 0.5)
    dry = steady(scope, build(scope, dT_superheat=0.0, x_suction_min=None))
    T_dry = float(dry["T_ref_cmp_out [°C]"])
    return T_dry - (T_dry - discharge_limit(scope)) * share / (1.0 - float(wet[QUALITY]))


#: How far below the figure ``x_suction_min`` is put to show the control wetting the suction, finest first: the
#: finest a model's discharge-temperature solve resolves (1e-6 for the liquid-source units, 1e-4 for the boiler with
#: an outdoor coil) is the one the row takes.
WET_STEPS = (1e-6, 1e-5, 1e-4)


#: The models whose runs tell a lowest suction quality :func:`probe_gap` below 1 (1e-9) from 1: with a limit that
#: needs a quality half that gap below 1, they report the quality the bound allows. The others' discharge-temperature
#: solve does not resolve it (their runs report a dry suction there), so for them the bound is read where the model
#: hands it to its control (:func:`quality_bound_handed`).
QUALITY_PROBED = ("GSHPB", "WSHPB")


@functools.cache
def superheat_stage_limit(scope: str) -> float:
    """A ``T_dis_max`` halfway between the discharge of the uncontrolled point and that of the same point at no
    superheat: lowering the superheat alone meets it, with the suction dry."""
    T_dry = float(steady(scope, build(scope, dT_superheat=0.0, x_suction_min=None))["T_ref_cmp_out [°C]"])
    T_free = float(steady(scope, default(scope))["T_ref_cmp_out [°C]"])
    assert T_dry < T_free, (T_dry, T_free)
    return 0.5 * (T_dry + T_free)


#: The duty a run reports delivering, by model.
DELIVERED = {s: "Q_ref_tank [W]" if s in BOILERS else "Q_ref_iu [W]" for s in ALL}


def superheat_onset(scope: str, x_suction_min: Any, above: float) -> dict[str, Any]:
    """The onset of the discharge-temperature control: a run of the model built with ``x_suction_min`` and a limit
    ``above`` K below the discharge of its uncontrolled point delivers the call's full duty, with the suction dry and
    the discharge on the limit (within 0.01 K): the control has lowered the superheat. Returns the run."""
    T_free = float(steady(scope, default(scope))["T_ref_cmp_out [°C]"])
    limit = T_free - above
    result = steady(scope, build(scope, T_dis_max=limit, x_suction_min=x_suction_min))
    assert running(result) and result[QUALITY] == 1.0, (limit, result)
    assert abs(result["T_ref_cmp_out [°C]"] - limit) <= 0.01, (limit, result)
    request = abs(CALLS[scope][DUTY_ARG[scope]])
    assert abs(result[DELIVERED[scope]]) == pytest.approx(request, rel=1e-6), (request, result)
    return result


def quality_bound_handed(scope: str, x_suction_min: float, T_dis_max: float) -> tuple[dict[str, Any], set[Any]]:
    """A run of the model built with ``x_suction_min`` and ``T_dis_max``, and the lowest suction quality its
    discharge-temperature control (:func:`tmhp.compressor_envelope._control`) is handed in that run, at each call."""
    original = tmhp.compressor_envelope._control
    handed: set[Any] = set()

    def spy(at: Any, superheat0: float, T_max: float, x_min: Any, *args: Any, **kwargs: Any) -> Any:
        handed.add(x_min)
        return original(at, superheat0, T_max, x_min, *args, **kwargs)

    model = build(scope, T_dis_max=T_dis_max, x_suction_min=x_suction_min)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tmhp.compressor_envelope, "_control", spy)
        result = steady(scope, model)
    return result, handed


def superheat_only(scope: str, x_suction_min: float) -> None:
    """At ``x_suction_min`` = the figure the control lowers the superheat and keeps the suction dry, where a value
    just below it lets the control wet it.

    - The superheat stage: with a limit that lowering the superheat alone meets (:func:`superheat_stage_limit`), the
      run at the figure runs at it, with the suction dry and a superheat between 0 and ``dT_superheat``, and the
      control is handed the figure as its lowest quality; a value :func:`probe_gap` below the figure is handed as it
      is (not taken as the figure). Where the control sets in, with a limit 0.2 K below the discharge of the
      uncontrolled point, the run at the figure delivers the full duty on the limit with the superheat lowered
      (:func:`superheat_onset`).
    - The dry end: with a limit at the discharge of the point at no superheat, the run at the figure runs with the
      suction dry and the superheat lowered to 0 (below 0.05 K). With a limit 2 K below that discharge the control
      has no stage left that meets it, and the state is refused: the run does not deliver at a discharge above the
      limit (it is off or reduced onto the limit).
    - The wet stage: two runs take a limit that needs a suction quality half a gap below 1, at the finest gap of
      :data:`WET_STEPS` the run resolves and no wider than 0.1 of the figure's last shown digit: just below the
      figure the control wets the suction and the unit runs, and at the figure the suction stays dry. The models of
      :data:`QUALITY_PROBED` resolve the gap of :func:`probe_gap` too, and are probed there as well.
    """
    limit = superheat_stage_limit(scope)
    at, handed = quality_bound_handed(scope, x_suction_min, limit)
    assert handed == {float(x_suction_min)}, (scope, handed)
    superheat = default(scope).dT_superheat
    assert running(at) and at[QUALITY] == 1.0, at
    assert 0.1 < at[SUPERHEAT] < superheat - 0.1 and at["T_ref_cmp_out [°C]"] <= limit + 0.01, (superheat, at)
    nearest = step(x_suction_min, -1)
    assert quality_bound_handed(scope, nearest, limit)[1] == {nearest}, scope
    onset = superheat_onset(scope, x_suction_min, 0.2)
    assert onset[SUPERHEAT] < superheat - 0.05, (superheat, onset)
    dry_end = float(steady(scope, build(scope, dT_superheat=0.0, x_suction_min=None))["T_ref_cmp_out [°C]"])
    at = steady(scope, build(scope, T_dis_max=dry_end, x_suction_min=x_suction_min))
    assert running(at) and at[QUALITY] == 1.0, at
    assert at[SUPERHEAT] < 0.05 and at["T_ref_cmp_out [°C]"] <= dry_end + 0.01, (dry_end, at)
    beyond = steady(scope, build(scope, T_dis_max=dry_end - 2.0, x_suction_min=x_suction_min))
    assert not running(beyond) or beyond["T_ref_cmp_out [°C]"] <= dry_end - 2.0 + 0.01, (dry_end, beyond)

    finest = 0.1 * 10.0 ** -decimals(shown(x_suction_min))
    gaps = [g for g in WET_STEPS if g <= finest]
    if scope in QUALITY_PROBED:
        gaps.insert(0, probe_gap(x_suction_min))
    probed = False
    for wet_gap in gaps:
        limit = barely_wet_limit(scope, wet_gap / 2.0)
        below = steady(scope, build(scope, T_dis_max=limit, x_suction_min=x_suction_min - wet_gap))
        wet = running(below) and below[QUALITY] < 1.0
        assert wet or wet_gap != probe_gap(x_suction_min), (scope, wet_gap, below)
        if wet:
            at = steady(scope, build(scope, T_dis_max=limit, x_suction_min=x_suction_min))
            assert not running(at) or at[QUALITY] == 1.0, (wet_gap, at)
            probed = True
            if wet_gap != probe_gap(x_suction_min):
                break
    assert probed, f"{scope}: no run within 0.1 of the last digit below {x_suction_min} wets the suction"


@functools.cache
def capped(scope: str) -> tuple[float, float]:
    """The superheat and the subcooling when both approaches less ``dT_hx_min`` are negative.

    The subcooling is the condensing saturation temperature less the temperature entering the expansion valve.
    """
    result = steady(scope, build(scope, dT_hx_min=60.0))
    assert running(result), result
    return Computed(result[SUPERHEAT]), Computed(result["T_ref_cond_sat_l [°C]"] - result["T_ref_exp_in [°C]"])


def capped_floor(scope: str, floor: float) -> None:
    """Superheat and subcooling both stop at the floor when their approaches less ``dT_hx_min`` are negative: in a
    run, and in the rating solve, whose state is then the one of a model built with both at the floor (and not the
    default's)."""
    assert capped(scope) == (floor, floor), capped(scope)
    rated = build(scope, dT_hx_min=60.0).reference_state
    at_floor = build(scope, dT_superheat=floor, dT_subcool=floor).reference_state
    keys = ("T_cond_sat_C", "T_evap_sat_C", "E_cmp", "cop")
    assert all(getattr(rated, k) == pytest.approx(getattr(at_floor, k), rel=1e-9) for k in keys), (rated, at_floor)
    assert rated.E_cmp != pytest.approx(default(scope).reference_state.E_cmp, rel=1e-6), rated


def ua_with_air(arg: str, stratum: str, mode: str | None, flow: str) -> Callable[..., None]:
    """The default conductance ``arg`` is the leaving-approach law of ``stratum`` (``C ln(1 + Q / (C dT_out))``, as the
    archive states it) for air at the figure [°C] at the rated airflow."""

    def rule(scope: str, T_air: float) -> None:
        model = default(scope)
        ratio = 1.0 if mode is None else hx_duty_per_nameplate(stratum, mode)
        C = air_capacity_rate(getattr(model, flow), T_air)
        law = _hx_stratum(stratum)[1]["law"]
        assert law["kind"] == "leaving_approach", law
        Q = ratio * model.hp_capacity
        assert getattr(model, arg) == pytest.approx(C * math.log1p(Q / (C * law["dT_out_K"])), rel=1e-9), (arg, T_air)

    return rule


@functools.cache
def rated_model(scope: str, mode: str | None) -> Any:
    """The default model, or one rated in ``mode`` where the default is rated in the other mode."""
    model = default(scope)
    if mode is None or model.reference_state.condition.mode == mode:
        return model
    return build(scope, rated_condition={"mode": mode})


def charge_reference(scope: str, outdoor: float, _water: float) -> None:
    """The rating point's outdoor air is where the ``"reduce_duty"`` set-point cap is evaluated
    (``charge_limit_reference_C``): the figure for the standard point, and the outdoor air of another rating point
    given through ``rated_condition``.

    The cap is evaluated there: with set points 78 and 45 °C the upper one is lowered to the tank temperature at
    which the smallest continuous duty at ``outdoor`` condenses on the limit, ``T_reach - Q_min / K_tank_hx``
    (``T_reach`` the bubble point of the dew pressure at ``T_cond_max``, CoolProp; ``Q_min`` the ``Q_min [W]`` a
    steady run at ``outdoor`` and that tank temperature reports for a request below it), to the closure of the
    model's search (0.005 K)."""
    assert default(scope).charge_limit_reference_C == outdoor
    assert build(scope, rated_condition={"source_T_C": 2.0}).charge_limit_reference_C == 2.0
    model = build(scope, condensing_limit_control="reduce_duty", T_tank_w_upper_bound=78.0, T_tank_w_lower_bound=45.0)
    limit = model.T_tank_w_upper_bound
    assert limit < 78.0 and model.T_tank_w_setpoints_requested == (45.0, 78.0), model.T_tank_w_setpoints_requested
    pressure = CoolProp.PropsSI("P", "T", model.T_cond_max + 273.15, "Q", 1.0, model.ref)
    T_reach = float(CoolProp.PropsSI("T", "P", pressure, "Q", 0.0, model.ref)) - 273.15
    with quiet():
        floor = model.analyze_steady(T_tank_w=limit, T0=outdoor, Q_ref_tank=100.0)
    assert not running(floor) and floor["Q_min [W]"] > 100.0, floor
    assert abs(limit - (T_reach - floor["Q_min [W]"] / model.K_tank_hx)) < 0.005, (limit, T_reach, floor["Q_min [W]"])


def rated_state_point(scope: str, mode: str | None = None) -> tuple[float, float]:
    """The source and load temperatures of the state the model is rated at, as its rating solve took them (both
    :class:`Computed`: read off the solved state).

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
        T_load += state.Q_cond / (load.volume_flow * WATER_RHO * WATER_CP)
    return Computed(condition.source.T_in_C), Computed(T_load)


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


#: A steady call per model whose fans run at their rated airflow when held there (ASHP's indoor fan reaches its
#: largest airflow in CALLS).
RATED_FAN_CALLS = CALLS


def fan_power_ratio(scope: str, fan: str) -> float:
    """The fan power a run of the model with the default curve reports at the rated airflow, over the rated fan
    power: the fan's least and largest airflow are both set to the rated one, so the run's airflow is the rated
    airflow itself (checked), and the power is what the model draws there."""
    rated = getattr(default(scope), f"dV{fan}_fan_a_rated")
    model = build(scope, **{f"dV{fan}_fan_a_min": rated, f"dV{fan}_fan_a_max": rated})
    with quiet():
        result = model.analyze_steady(**RATED_FAN_CALLS[scope])
    assert running(result), result
    flow, power = FAN_KEYS[fan]
    assert result[flow] == rated, (result[flow], rated)
    return Computed(result[power] / getattr(model, f"E{fan}_fan_rated"))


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


def probe_gap(x: float) -> float:
    """How far a bound ``x`` is probed: 1e-9 of its size (at least 1e-9), and for a figure read off the page
    (:class:`~tests._docs_figures.Shown`) no more than 0.1 of its last shown digit."""
    size = 1e-9 * max(1.0, abs(x))
    if isinstance(x, Shown):
        size = min(size, 0.1 * 10.0 ** -decimals(shown(x)))
    return size


def step(x: float, direction: int) -> float:
    """``x`` moved by :func:`probe_gap`: far below any rounding of a stated bound, and below a change in the last of the
    figure's digits however many the page shows (60 % and 59.99999999 % are told apart).

    A bound is pinned by values this close on either side, so a figure off by any amount a page could show
    (one in its last digit) fails.
    """
    return x + direction * probe_gap(x)


def relative_gap(figure: float) -> float:
    """:func:`probe_gap` of a figure as a share of it: the probe of a quantity proportional to the figure."""
    return probe_gap(figure) / abs(figure)


def step_text(x: float, direction: int) -> str:
    """:func:`step` of a figure written in plain decimals, from the page's text (no rounding by a format)."""
    moved = decimal.Decimal(shown(x)) + direction * decimal.Decimal(repr(probe_gap(x)))
    return format(moved, "f")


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
    """A mixture name is refused just outside the concentration range and taken at its ends, written as the page
    shows them.

    The percentage just outside (:func:`step_text`) is written in plain decimals: the name pattern takes no
    exponent.
    """
    for outside in (step_text(low, -1), step_text(high, 1)):
        rejects(scope, "concentration", source_fluid=f"MEG-{outside}%")
    for end in (low, high):
        build(scope, source_fluid=f"MEG-{shown(end)}%")


#: The loop liquids whose design viscosity the rows check, as ``source_fluid`` names them, the default first: the
#: ground models' default ``"MEG-25%"`` (25 % ethylene glycol by mass) and ``"water"``, and for the water-source
#: boiler its default ``"water"`` and an antifreeze, ``"MEG-25%"``, since the entries state the temperature for any
#: loop liquid ("its viscosity at 10 °C enters the computed ``R_b`` and the laminar-flow check"). Each model has a
#: liquid whose viscosity at the stated temperature differs from the one :class:`~tmhp.source_fluid.SourceFluid`
#: holds (``mu``, at the mixture's own reference temperature or water's): water at 0 °C has 1.79 mPa s, not 1.0.
LIQUIDS: dict[str, tuple[str, ...]] = {
    "GSHP": ("MEG-25%", "water"),
    "GSHPB": ("MEG-25%", "water"),
    "WSHPB": ("water", "MEG-25%"),
}
#: Each mixture of :data:`LIQUIDS` as CoolProp names it, and the pressure [Pa] its properties are read at (two bar: a
#: liquid's viscosity hardly depends on it). The models take a mixture's viscosity at another temperature from that
#: CoolProp mixture (:meth:`tmhp.source_fluid.SourceFluid.viscosity`); water's is taken here from a published
#: correlation (:func:`water_viscosity_kestin`).
COOLPROP_LIQUID = {"MEG-25%": "INCOMP::MEG[0.25]"}
LIQUID_PRESSURE = 2.0e5


def water_viscosity_kestin(T_C: float) -> float:
    """The dynamic viscosity [Pa s] of liquid water at ``T_C`` [°C] and low pressure: Kestin, Sokolov and Wakeham
    (1978), *J. Phys. Chem. Ref. Data* 7(3), 941, the correlation in two branches about ``mu(20 °C) = 1.002 mPa s``.

    - ``T_C <= 20``: ``log10(mu / mu20) = d / (T_C + 96) (1.2378 - 1.303e-3 d + 3.06e-6 d^2 + 2.55e-8 d^3)``,
      ``d = 20 - T_C``;
    - ``T_C > 20``: ``log10(mu / mu20) = d / (T_C + 105) (-1.3272 - 1.053e-3 d)``, ``d = T_C - 20``.
    """
    if T_C <= 20.0:
        d = 20.0 - T_C
        log_ratio = d / (T_C + 96.0) * (1.2378 - 1.303e-3 * d + 3.06e-6 * d**2 + 2.55e-8 * d**3)
    else:
        d = T_C - 20.0
        log_ratio = d / (T_C + 105.0) * (-1.3272 - 1.053e-3 * d)
    return 1.002e-3 * 10.0**log_ratio


def liquid_viscosity(liquid: str, T_C: float) -> float:
    """The viscosity [Pa s] of the loop liquid ``liquid`` (:data:`LIQUIDS`) at ``T_C`` [°C]: the published
    correlation for water (:func:`water_viscosity_kestin`), CoolProp's for a mixture (:data:`COOLPROP_LIQUID`)."""
    if liquid == "water":
        return water_viscosity_kestin(T_C)
    return float(CoolProp.PropsSI("V", "T", T_C + 273.15, "P", LIQUID_PRESSURE, COOLPROP_LIQUID[liquid]))


def viscosity_temperature(liquid: str, mu: float, T_C: float) -> float:
    """The temperature [°C] near ``T_C`` at which the loop liquid ``liquid`` has the viscosity ``mu`` [Pa s]."""
    return float(scipy.optimize.brentq(lambda t: liquid_viscosity(liquid, t) - mu, T_C - 5.0, T_C + 5.0, xtol=1e-12))


def liquid_kwargs(scope: str, liquid: str) -> dict[str, Any]:
    """The constructor's arguments of the model with the loop liquid ``liquid``: none for the default
    (:data:`LIQUIDS`), ``source_fluid`` for another."""
    return {} if liquid == LIQUIDS[scope][0] else {"source_fluid": liquid}


@functools.cache
def liquid_model(scope: str, liquid: str) -> Any:
    """The model with the loop liquid ``liquid`` and every other argument left at its default."""
    return build(scope, **liquid_kwargs(scope, liquid))


#: Where each liquid-source model's docstring states the bore of its laminar-flow check, in ``r_in``.
BORE_PAGE = {
    "GSHP": ("r_in", "; ``{} * r_in`` is the pipe"),
    "GSHPB": ("r_in", "; ``{} r_in`` is the pipe"),
    "WSHPB": ("r_in", "pipe: ``{} r_in`` is the bore"),
}


def flow_per_pipe(model: Any) -> float:
    """The mass flow [kg/s] in one pipe at the model's loop flow: ``dV_b_f`` over ``N_1 N_2``, the density of
    ``source_fluid``."""
    return model.dV_b_f_m3s * model.source_fluid.rho / (model.N_1 * model.N_2)


def viscosity_at(scope: str, T_C: float) -> None:
    """The laminar-flow check of the default loop flow takes the liquid's viscosity at the figure [°C], for each loop
    liquid of :data:`LIQUIDS`: the viscosity of the Reynolds number the check computes (:func:`checked_reynolds`),
    ``mu = 4 m / (pi d Re)`` with ``m`` the flow per pipe (:func:`flow_per_pipe`) and ``d`` the bore the page states,
    is the liquid's at a temperature that is the figure at its digits and clear of its rounding boundaries
    (:func:`tests._docs_figures.states_clear`; from CoolProp for a mixture and from the published correlation for
    water; the viscosity falls by about 3 % per kelvin; the temperature is solved to 1e-12 K)."""
    d = page(scope, *BORE_PAGE[scope]) * signature_default(scope, "r_in")
    for liquid in LIQUIDS[scope]:
        mu = 4.0 * flow_per_pipe(liquid_model(scope, liquid)) / (math.pi * d * checked_reynolds(scope, liquid))
        T = viscosity_temperature(liquid, mu, T_C)
        what = f"{scope} with {liquid}: the temperature of the viscosity {mu:.6g} Pa s of the laminar-flow check"
        states_clear(shown(T_C), T, what)
        if scope == "GSHP":
            mu = constant_flow_viscosity(scope, liquid)
            T = viscosity_temperature(liquid, mu, T_C)
            what = f"{scope} with {liquid}: the temperature of the viscosity {mu:.6g} Pa s of the constant flow's check"
            states_clear(shown(T_C), T, what)


#: GSHP's ``ground_flow_constant_lpm`` in :func:`constant_flow_viscosity`, as a share of ``ground_flow_ref_lpm``.
CONSTANT_FLOW_SHARE = 0.3


@functools.cache
def constant_flow_viscosity(scope: str, liquid: str) -> float:
    """The viscosity [Pa s] GSHP's laminar-flow check of a ``ground_flow_constant_lpm`` other than the reference flow
    takes, with the loop liquid ``liquid``: the model is built with the constant flow :data:`CONSTANT_FLOW_SHARE` of
    the reference one, and the Reynolds number its constructor computes at that flow
    (:func:`tmhp.ground_defaults.calc_borehole_reynolds`, one call at it) is recorded with its viscosity. With water
    that flow, 4.30 L/min, is laminar at the viscosity at 0 °C (Reynolds number 1,957) and not at the one
    ``SourceFluid`` holds (3,510), so the warning the page states for a laminar ``ground_flow_constant_lpm`` depends
    on this viscosity."""
    original = tmhp.ground_defaults.calc_borehole_reynolds
    calls: list[tuple[float, float]] = []

    def spy(volume_flow_total: float, *args: Any, **kwargs: Any) -> float:
        reynolds = original(volume_flow_total, *args, **kwargs)
        bound = inspect.signature(original).bind(volume_flow_total, *args, **kwargs)
        bound.apply_defaults()
        calls.append((volume_flow_total, bound.arguments["mu"]))
        return reynolds

    reference = liquid_model(scope, liquid).ground_flow_ref_lpm
    constant = CONSTANT_FLOW_SHARE * reference
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tmhp.ground_defaults, "calc_borehole_reynolds", spy)
        model = build(scope, ground_flow_constant_lpm=constant, **liquid_kwargs(scope, liquid))
    assert model.ground_flow_constant_lpm == constant and model.ground_flow_ref_lpm == reference
    return one(mu for flow, mu in calls if flow == constant / 60_000.0)


def viscosity_in_resistance_and_check(scope: str, T_C: float) -> None:
    """The liquid's viscosity at the figure [°C] enters both the computed ``R_b`` (:func:`resistance_viscosity_at`)
    and the laminar-flow check (:func:`viscosity_at`)."""
    resistance_viscosity_at(scope, T_C)
    viscosity_at(scope, T_C)


#: The roughness [m] of the pipe the liquid-to-pipe convection of the computed ``R_b`` is taken for: a smooth plastic
#: pipe, 1 µm. A smooth pipe (1 nm) moves the temperature :func:`resistance_viscosity_at` finds by 0.03 K or less in
#: the ground models and 0.13 K in the coil, well within the figures' last digit.
PIPE_ROUGHNESS = 1e-6


@contextlib.contextmanager
def fresh_multipole() -> Iterator[None]:
    """Every cross-section pygfunction evaluates while this is open, the constructor's included, is solved for its
    own inputs.

    pygfunction keeps the multipole solution of its last call and returns it again for a liquid-to-pipe resistance
    within ``numpy.allclose`` of that call's (a relative 1e-5): a computed ``R_b`` then depends on the call before
    it by up to 5e-7 m K/W, 1e-5 of it, which is 0.002 K of the viscosity temperature :func:`resistance_viscosity_at`
    compares. With the reuse off the comparison is as fine as the solve itself.
    """
    import pygfunction

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pygfunction.pipes, "_compare_thermal_resistances_inputs", lambda *args, **kwargs: False)
        yield


def inside_and_wall(scope: str, model: Any, liquid: str, T_C: float) -> float:
    """The resistance [m K/W] between the loop liquid in one leg and the outside of its pipe, less any convection
    outside it, with the liquid's viscosity at ``T_C`` [°C] (:func:`liquid_viscosity`) and the other inputs the
    entries name: the convection inside the pipe at the flow per pipe (:func:`flow_per_pipe`; the density, heat
    capacity and conductivity of ``source_fluid``; pygfunction's coefficient for a circular pipe,
    ``1 / (2 pi r_in h)``) and the conduction through its wall (``ln(r_out / r_in) / (2 pi k_p)``)."""
    import pygfunction

    fluid = model.source_fluid
    r_in, r_out, k_p = (signature_default(scope, name) for name in ("r_in", "r_out", "k_p"))
    mu = liquid_viscosity(liquid, T_C)
    h = pygfunction.pipes.convective_heat_transfer_coefficient_circular_pipe(
        flow_per_pipe(model), r_in, mu, fluid.rho, fluid.k, fluid.cp, epsilon=PIPE_ROUGHNESS
    )
    return 1.0 / (2.0 * math.pi * r_in * h) + math.log(r_out / r_in) / (2.0 * math.pi * k_p)


#: A river speed [m/s] at which the coil's outside convection is negligible: its Churchill-Bernstein resistance
#: (:func:`outside_resistance`) is 8e-9 m K/W, 1e-7 of the liquid-to-pipe resistance, and the water properties it is
#: taken with change it by a few per cent of that.
FAST_RIVER = 1.0e6


def liquid_to_pipe(scope: str, legs: list[tuple[float, float]], R_b: float) -> float:
    """The liquid-to-pipe resistance [m K/W] with which the default model's cross-section with the legs at ``legs``
    (:func:`resistance_with_legs`) has the resistance ``R_b`` [m K/W]."""
    return float(
        scipy.optimize.brentq(lambda R: resistance_with_legs(scope, legs, R) - R_b, 1e-6, 1.0, xtol=1e-15, rtol=1e-15)
    )


#: Three river speeds [m/s] other than the default ``v_river`` whose models give the coil's outside convection as a
#: function of the speed (:func:`coil_outside`).
FIT_RIVER_SPEEDS = (0.2, 1.0, 5.0)


def churchill_bernstein_form(v: float, A: float, B: float, C: float) -> float:
    """The Churchill-Bernstein outside resistance (:func:`outside_resistance`) at the speed ``v`` [m/s] with its fixed
    water properties gathered into three constants: ``A / (0.3 + B v^0.5 (1 + (C v)^(5/8))^0.8)``, ``A = 1 / (pi k)``,
    ``B = 0.62 (D / nu)^0.5 Pr^(1/3) / (1 + (0.4 / Pr)^(2/3))^0.25``, ``C = D / (282000 nu)``."""
    return A / (0.3 + B * v**0.5 * (1.0 + (C * v) ** 0.625) ** 0.8)


def coil_outside(scope: str, legs: list[tuple[float, float]], kwargs: dict[str, Any]) -> float:
    """The outside convection [m K/W] of one coil pipe at the default ``v_river`` in the model built with ``kwargs``,
    from models that differ from it only in ``v_river`` and none of which is that model.

    A model at ``v_river`` = :data:`FAST_RIVER` has the same convection inside its pipes and the same walls, and an
    outside convection of 8e-9 m K/W (:func:`outside_resistance`, with water at the temperature the ``v_river`` entry
    states); a model at another speed has its outside convection more than that by the difference of the two
    models' liquid-to-pipe resistances (:func:`liquid_to_pipe`). The Churchill-Bernstein correlation the entry names,
    with the model's fixed water properties as its three constants (:func:`churchill_bernstein_form`), is fitted to
    the outside convection at the three speeds of :data:`FIT_RIVER_SPEEDS` (exactly: the residuals are 3e-16 of it)
    and taken at the default speed. The default model itself is not used, so that its ``R_b`` stays what the
    comparison observes: a viscosity it took at another temperature than the other models would show."""
    r_out = signature_default(scope, "r_out")
    fast = liquid_to_pipe(scope, legs, build(scope, v_river=FAST_RIVER, **kwargs).R_b)
    remainder = outside_resistance(FAST_RIVER, r_out, page(scope, "v_river", "at about {} °C"))
    outsides = [
        liquid_to_pipe(scope, legs, build(scope, v_river=v, **kwargs).R_b) - fast + remainder for v in FIT_RIVER_SPEEDS
    ]
    rho, mu, cp, k = water_at(page(scope, "v_river", "at about {} °C"))
    D, nu, Pr = 2.0 * r_out, mu / rho, cp * mu / k
    start = [1.0 / (math.pi * k), 0.62 * (D / nu) ** 0.5 * Pr ** (1 / 3) / (1 + (0.4 / Pr) ** (2 / 3)) ** 0.25]
    start.append(D / (282_000.0 * nu))
    fit = scipy.optimize.least_squares(
        lambda p: [churchill_bernstein_form(v, *p) / o - 1.0 for v, o in zip(FIT_RIVER_SPEEDS, outsides, strict=True)],
        start,
        x_scale=start,
        xtol=1e-15,
        ftol=1e-15,
        gtol=1e-15,
    )
    assert max(abs(r) for r in fit.fun) < 1e-12, fit.fun
    return churchill_bernstein_form(signature_default(scope, "v_river"), *fit.x)


def resistance_viscosity_at(scope: str, T_C: float) -> None:
    """The computed ``R_b`` takes the liquid's viscosity at the figure [°C], for each loop liquid of :data:`LIQUIDS`:
    the temperature at which the cross-section of the model, two legs at ``+D_s`` and ``-D_s``
    (:func:`resistance_with_legs`), with the liquid-to-pipe resistance of that viscosity (:func:`inside_and_wall`,
    and for the coil the outside convection at the default speed of models that differ only in ``v_river``,
    :func:`coil_outside`), has the model's ``R_b`` is the figure at its digits and clear of its rounding boundaries
    (:func:`tests._docs_figures.states_clear`). ``R_b`` falls by 0.05 to 0.4 % per kelvin of that temperature; it
    is solved to 1e-12 K, and every cross-section is solved afresh (:func:`fresh_multipole`)."""
    legs = legs_at(signature_default(scope, "D_s"), 2)
    for liquid in LIQUIDS[scope]:
        kwargs = liquid_kwargs(scope, liquid)
        with fresh_multipole():
            model = build(scope, **kwargs)
            outside = coil_outside(scope, legs, kwargs) if scope == "WSHPB" else 0.0

            def gap(t: float, model: Any = model, liquid: str = liquid, outside: float = outside) -> float:
                return resistance_with_legs(scope, legs, inside_and_wall(scope, model, liquid, t) + outside) - model.R_b

            T = float(scipy.optimize.brentq(gap, T_C - 5.0, T_C + 5.0, xtol=1e-12))
        what = f"{scope} with {liquid}: the temperature of the viscosity in the computed R_b {model.R_b:.6g} m K/W"
        states_clear(shown(T_C), T, what)


#: Where each model's docstring states the share of ``hp_capacity`` that is the rated source-side heat, the figure a
#: rule takes from the page when the sentence it checks is stated at that heat.
SOURCE_SHARE = {
    "GSHP": ("ground_flow_ref_lpm", "``{} * hp_capacity / (rho * c_p * 3 K)``"),
    "GSHPB": ("ground_flow_ref_lpm", "``{} hp_capacity / (rho c_p 3 K)``"),
    "WSHPB": ("dV_b_f_lpm", "``{} hp_capacity / (rho c_p 3 K)``"),
}


def source_share(scope: str) -> float:
    """The rated source-side heat over ``hp_capacity``, as the page states it (:data:`SOURCE_SHARE`)."""
    return page(scope, *SOURCE_SHARE[scope])


def design_dT(scope: str) -> float:
    """The loop temperature change at the default flow and the rated source-side heat [K], the heat the share the
    page states (:func:`source_share`) of ``hp_capacity``."""
    model = default(scope)
    fluid = model.source_fluid
    return Computed(source_share(scope) * model.hp_capacity / (fluid.rho * fluid.cp * model.dV_b_f_m3s))


def field_warning(kwargs_at: Callable[[str, float], dict[str, Any]]) -> Callable[..., None]:
    """A field the caller describes warns above the figure [W/m] of rated source-side heat, and not below it.

    ``kwargs_at(scope, load)`` gives the constructor's arguments for a field whose rated source-side heat, taken as
    the share the page states (:func:`field_share`), is ``load`` [W/m].
    """

    def rule(scope: str, limit: float) -> None:
        assert warns_above(scope, **kwargs_at(scope, step(limit, 1)))
        assert not warns_above(scope, **kwargs_at(scope, step(limit, -1)))

    return rule


#: Where each model's docstring states the share of ``hp_capacity`` its field rules (the default field, the warning
#: for a field the caller describes) take as the rated source-side heat.
FIELD_SHARE = {
    "GSHP": ("N_1", "source-side heat ``{} * hp_capacity`` within"),
    "GSHPB": ("N_1", "source-side heat ``{} hp_capacity`` within"),
    "WSHPB": ("H_b", "source-side heat ``{} hp_capacity`` is above"),
}


def field_share(scope: str) -> float:
    return page(scope, *FIELD_SHARE[scope])


def capacity_for(scope: str, load: float, length: float, share: float | None = None) -> float:
    """The capacity whose rated source-side heat, ``share`` of it (by default the share the page's field rules
    state, :data:`FIELD_SHARE`), is ``load`` [W/m] over ``length`` [m]."""
    return load * length / (field_share(scope) if share is None else share)


#: Where each ground model's docstring states the depth of the default field's boreholes and its design load.
FIELD_PAGE = {
    "GSHP": (("N_1", "one of {} m boreholes"), ("N_1", "within {} W/m;")),
    "GSHPB": (("N_1", "field of {} m boreholes"), ("N_1", "within {} W/m;")),
}


def boreholes_at(scope: str, load: float, n: int, share: float) -> int:
    """The number of boreholes of the default field the constructor builds for the capacity whose rated source-side
    heat (``share`` of it) is ``load`` [W/m] over ``n`` boreholes of the page's depth."""
    depth = page(scope, *FIELD_PAGE[scope][0])
    model = build(scope, hp_capacity=capacity_for(scope, load, n * depth, share))
    assert model.H_b == depth, model.H_b
    return int(model.N_1 * model.N_2)


def design_rule(scope: str, load: float, share: float, figure: float, n: int = 2) -> None:
    """The default field holds the rated source-side heat ``share hp_capacity`` within ``load`` [W/m]: a capacity
    whose heat is just within ``load`` over ``n`` boreholes of the page's depth gets ``n`` of them, one just above
    gets more. "Just" is the share of the figure under test (``load`` or ``share``) that :func:`step` moves it by
    (:func:`relative_gap`)."""
    rel = relative_gap(figure)
    assert boreholes_at(scope, load * (1.0 - rel), n, share) == n
    assert boreholes_at(scope, load * (1.0 + rel), n, share) > n


def design_load_rule(scope: str, load: float) -> None:
    """The constructor sizes the default field with the design load ``load`` [W/m] at the share of the page: the
    number of boreholes it chooses changes on both sides of it (:func:`design_rule`)."""
    design_rule(scope, load, field_share(scope), load)


def design_share_rule(scope: str, share: float) -> None:
    """The constructor sizes the default field for the rated source-side heat ``share hp_capacity`` at the page's
    design load: the number of boreholes it chooses changes on both sides of the capacity that heat fills
    (:func:`design_rule`)."""
    design_rule(scope, page(scope, *FIELD_PAGE[scope][1]), share, share)


def capacity_share_rule(scope: str, share: float) -> None:
    """``hp_capacity`` sizes the default loop flow and the default field through the rated source-side heat
    ``share hp_capacity``: the flow warms the loop liquid by the page's temperature change at that heat, and the
    field's borehole count changes on both sides of the capacity that heat fills at the page's design load."""
    reference_flow(scope, share, page(scope, "ground_flow_ref_lpm", "(rho c_p {} K)"))
    design_share_rule(scope, share)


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
    return Computed(np.flatnonzero(on[1:])[0] + 1), tuple(hours)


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


def boiler_run(
    scope: str,
    steps: int,
    dt: float,
    T_start: float,
    draw: float,
    *,
    outdoor: float = 5.0,
    source_water: float = 10.0,
    **kwargs: Any,
) -> Any:
    """A dynamic run of a boiler with a constant draw [m³/s], mains water at 10 °C, surroundings at 20 °C, outdoor or
    source at ``outdoor`` and the WSHPB's source water at ``source_water`` [°C]; ``kwargs`` go to the constructor."""
    extra = {"T_source_w_schedule": np.full(steps, source_water)} if scope == "WSHPB" else {}
    model = build(scope, **kwargs)
    with quiet(), contextlib.redirect_stderr(io.StringIO()):
        return model.analyze_dynamic(
            steps * dt,
            dt,
            T_start,
            np.full(steps, draw),
            np.full(steps, outdoor),
            T_sup_w_schedule=np.full(steps, 10.0),
            T_sur_schedule=np.full(steps, 20.0),
            **extra,
        )


TANK, STARTS, RUNTIME = "T_tank_w [°C]", "hp_starts [-]", "runtime_fraction [-]"


def stop_step(run: Any) -> int:
    """The step in which a compressor that started at the beginning of the run stops: the first it runs only part
    of, after which it does not run again."""
    runtime = run[RUNTIME].to_numpy()
    stop = int(np.flatnonzero(runtime < 1.0)[0])
    assert 0.0 < runtime[stop] < 1.0 and not runtime[stop + 1 :].any(), runtime
    assert run[STARTS].sum() == 1, run[STARTS].tolist()
    return stop


@functools.cache
def boiling_run(scope: str) -> tuple[float, float]:
    """The tank temperature a minimum run time cannot carry a charge past [°C], in the model's own run, and the
    cut-out every step of that run hands its thermostat solve (``T_limit_C`` of
    :func:`tmhp.dynamic_context.resolve_step_operation`) [°C].

    R600a condenses above boiling (critical point 134.7 °C), and with no condensing limit (``T_cond_max=None``) only
    the boiling limit can end a charge. With a minimum run time of an hour, a band of 95 to 96 °C entered at 94.5 °C
    and no draw, the compressor runs past the upper set point and stops part-way through a step long before the
    hour; the tank is taken at the end of that step (the stop, less a few thousandths of a kelvin lost after it).
    Every step hands its solve the same cut-out, and the tank at the end of the stop's step is below it.
    """
    dt = 30.0
    module = model_module(scope)
    original = module.resolve_step_operation
    limits: list[float] = []

    def spy(*args: Any, **kwargs: Any) -> Any:
        limits.append(kwargs["T_limit_C"])
        return original(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(module, "resolve_step_operation", spy)
        run = boiler_run(
            scope,
            20,
            dt,
            94.5,
            0.0,
            outdoor=15.0,
            source_water=15.0,
            ref="R600a",
            T_cond_max=None,
            T_tank_w_upper_bound=96.0,
            T_tank_w_lower_bound=95.0,
            min_on_time_s=3600.0,
        )
    stop = stop_step(run)
    assert (stop + 1) * dt < 3600.0
    tank = float(run[TANK].iloc[stop])
    assert len(limits) >= len(run), (len(limits), len(run))
    limit = one(limits)
    assert 96.0 < tank <= limit, (tank, limit)
    return Computed(tank), Computed(limit)


def boiling_cutout(scope: str) -> float:
    """The tank at the end of the step in which the boiling cut-out stops the charge (:func:`boiling_run`)."""
    return boiling_run(scope)[0]


def boiling_limit(scope: str) -> float:
    """The cut-out the run's steps hand their thermostat solve (:func:`boiling_run`)."""
    return boiling_run(scope)[1]


def cutout_holds(scope: str, boiling: float) -> None:
    """The cut-out holds where a condensing limit is set too.

    - With ``condensing_limit_control="reduce_duty"`` and a condensing limit of 102 °C, the run of
      :func:`boiling_run` (steps of a minute, a minimum run time of two hours) charges along the reduced duty past
      the knee and stops at the cut-out: the hottest tank lies within 0.05 K below the figure.
    - GSHPB's run of :func:`boiling_run` with a condensing limit, in the mixed tank one of 125 °C (its tank cut-out
      lies above boiling), and in a multi-node tank (``tank_model="stratified"``) one of 104 °C, where the water
      around the coil reaches its stop from the start of a step, part-way through one, or not within one: every
      step hands its thermostat solve the figure as the cut-out. (The other boilers resolve the cut-out at one
      place, which :func:`boiling_run` observes.)
    """
    reduced = boiler_run(
        scope,
        60,
        60.0,
        94.5,
        0.0,
        outdoor=15.0,
        source_water=15.0,
        ref="R600a",
        T_cond_max=102.0,
        condensing_limit_control="reduce_duty",
        T_tank_w_upper_bound=96.0,
        T_tank_w_lower_bound=95.0,
        min_on_time_s=7200.0,
    )
    hottest = float(reduced[TANK].max())
    assert float(boiling) - 0.05 < hottest <= float(boiling), hottest
    assert (reduced[RUNTIME].to_numpy() < 1.0).any(), reduced[RUNTIME].tolist()
    if scope != "GSHPB":
        return
    module = model_module(scope)
    original = module.resolve_step_operation
    limits: list[float] = []

    def spy(*args: Any, **kwargs: Any) -> Any:
        limits.append(kwargs["T_limit_C"])
        return original(*args, **kwargs)

    for tank in (dict(T_cond_max=125.0), dict(T_cond_max=104.0, tank_model="stratified")):
        limits.clear()
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(module, "resolve_step_operation", spy)
            run = boiler_run(
                scope,
                20,
                30.0,
                94.5,
                0.0,
                outdoor=15.0,
                source_water=15.0,
                ref="R600a",
                T_tank_w_upper_bound=96.0,
                T_tank_w_lower_bound=95.0,
                min_on_time_s=3600.0,
                **tank,
            )
        assert len(limits) >= len(run), (tank, len(limits), len(run))
        assert set(limits) == {float(boiling)}, (tank, sorted(set(limits)))


def taken(scope: str, **kwargs: Any) -> Any:
    """The model the constructor builds with these arguments, given as the page states them."""
    model = build(scope, **kwargs)
    for name, given in kwargs.items():
        assert getattr(model, name) == given, name
    return model


#: A thermostat band 10 nK wide at the default upper set point, entered 20 nK below it, with steps of 0.05 s, in
#: which a minimum time of :data:`BAND_RESOLUTION` shows. The boilers charge the tank at 0.004 to 0.024 K/s, so the
#: compressor reaches the upper set point within about 5 µs of a start, and the draw below empties the band within
#: about 1 µs of a stop. With no minimum the tank stays within :data:`BAND_SLACK` of the band (its highest is 2 to
#: 8 nK below the upper set point, its lowest within 1e-14 K of the lower one); with a minimum run time of 10 µs it
#: goes 0.18 to 0.20 µK past the upper set point, and with a minimum rest time of 10 µs it falls 31 to 51 nK below
#: the lower one.
#: The compressor starts some thousands of times in the run either way, fewer with the minimum (3256 to 3518 against
#: 138 to 186 for the run time, 4001 against 2667 for the rest time).
BAND = dict(T_tank_w_upper_bound=65.0, T_tank_w_lower_bound=65.0 - 1e-8)
BAND_START, BAND_DT, BAND_STEPS = 65.0 - 2e-8, 0.05, 8
#: The resolution of these runs [s]: the smallest minimum time they tell apart from none, in all three boilers. Ten
#: times the step solve's own floor (it treats times below a microsecond as instants). A minimum run time of 3 µs
#: still shows (45 to 47 nK past the upper set point) but a minimum rest time of 3 µs does not, and below a few
#: microseconds a finite run cannot tell a minimum from none.
BAND_RESOLUTION = 1e-5
#: A draw [m³/s] that the compressor outweighs: 2e-5 m³/s of mains water at 10 °C heated to 65 °C is
#: 2e-5 * 1000 * 4186 * 55 = 4.6 kW, against the boilers' 6.7 to 15 kW, and it cools a 101 to 151 L tank at 0.007
#: to 0.011 K/s while the compressor rests.
BAND_DRAW = 2e-5
#: How far past a set point [K] a run with no minimum time may go: a third of the least a minimum of
#: :data:`BAND_RESOLUTION` gives (above), and some hundred thousand times the spacing of floats at 65 °C.
BAND_SLACK = 1e-8


def band_run(scope: str, draw: float, **minimum: float) -> Any:
    """The boiler's dynamic run in :data:`BAND` with the draw [m³/s] and the minimum time given."""
    return boiler_run(scope, BAND_STEPS, BAND_DT, BAND_START, draw, **minimum, **BAND)


def no_minimum_run(scope: str, seconds: float) -> None:
    """The constructor takes it, and with it a compressor that has just started stops when the tank reaches the
    upper set point, as one with no minimum run time does: in the run of :data:`BAND` the tank never goes more than
    :data:`BAND_SLACK` past the upper set point. The same run with a minimum run time of :data:`BAND_RESOLUTION`
    carries it farther past and starts the compressor fewer times, so the run tells the figure from any minimum of
    that length or more."""
    taken(scope, min_on_time_s=seconds)
    run = band_run(scope, 0.0, min_on_time_s=seconds)
    assert run[TANK].max() <= BAND["T_tank_w_upper_bound"] + BAND_SLACK, run[TANK].max()
    resolved = band_run(scope, 0.0, min_on_time_s=BAND_RESOLUTION)
    assert resolved[TANK].max() > BAND["T_tank_w_upper_bound"] + BAND_SLACK, resolved[TANK].max()
    assert run[STARTS].sum() > resolved[STARTS].sum(), (run[STARTS].sum(), resolved[STARTS].sum())


def no_minimum_rest(scope: str, seconds: float) -> None:
    """The constructor takes it, and with it a compressor that has just stopped starts as soon as a call does, as
    one with no minimum rest time does: with a draw the compressor outweighs, in the run of :data:`BAND` the tank
    never falls more than :data:`BAND_SLACK` below the lower set point. The same run with a minimum rest time of
    :data:`BAND_RESOLUTION` lets it fall farther and starts the compressor fewer times, so the run tells the figure
    from any minimum of that length or more."""
    taken(scope, min_off_time_s=seconds)
    run = band_run(scope, BAND_DRAW, min_off_time_s=seconds)
    assert run[TANK].min() >= BAND["T_tank_w_lower_bound"] - BAND_SLACK, run[TANK].min()
    resolved = band_run(scope, BAND_DRAW, min_off_time_s=BAND_RESOLUTION)
    assert resolved[TANK].min() < BAND["T_tank_w_lower_bound"] - BAND_SLACK, resolved[TANK].min()
    assert run[STARTS].sum() > resolved[STARTS].sum(), (run[STARTS].sum(), resolved[STARTS].sum())


#: A run in which a call brings the tank to the ``"reduce_duty"`` condensing cut-out and lasts there. A
#: ``T_cond_max`` of 64 °C caps the upper set point at the tank temperature where the smallest continuous duty meets
#: the limit with the rating point's source. A warmer source in the run (outdoor air or source water at 25 °C; for
#: the GSHPB, the loop liquid warmed past ``Ts`` by a 3 kW pump) raises the smallest duty, so the run's cut-out lies
#: below that set point and the call lasts. The draw (2e-6 m³/s, 0.46 kW) and the standby loss make the tank lose
#: some heat at the cut-out, less than the compressor delivers there.
CUTOUT = dict(
    condensing_limit_control="reduce_duty",
    T_cond_max=64.0,
    T_tank_w_upper_bound=65.0,
    T_tank_w_lower_bound=60.0,
)
CUTOUT_SOURCE: dict[str, dict[str, float]] = {
    "ASHPB": dict(outdoor=25.0),
    "GSHPB": dict(E_pmp=3000.0),
    "WSHPB": dict(source_water=25.0),
}


def held(scope: str, rest: float) -> bool:
    """Whether, with this minimum rest time, the compressor holds the tank at the cut-out (at most one start in each
    step there: it runs on) rather than stopping there and starting again once the rest has passed (more than one
    start in each step).

    The steps are those of a 2 h run with the condensing limit as the stop reason, after the one that charged the
    tank to the cut-out. In them the tank stays at one temperature and the compressor runs part of each step: the
    tank loses some heat there, less than the compressor delivers.
    """
    taken(scope, min_off_time_s=rest)
    run = boiler_run(scope, 8, 900.0, 62.0, 2e-6, min_off_time_s=rest, **CUTOUT, **CUTOUT_SOURCE[scope])
    at = run[run["hp_stop_reason"] == "condensing_limit"].iloc[1:]
    assert len(at) >= 3, run["hp_stop_reason"].tolist()
    assert np.ptp(at[TANK].to_numpy()) < 0.01, at[TANK].tolist()
    assert ((at[RUNTIME] > 0.0) & (at[RUNTIME] < 1.0)).all(), at[RUNTIME].tolist()
    starts = at[STARTS].tolist()
    assert all(s <= 1 for s in starts) or all(s > 1 for s in starts), starts
    return all(s <= 1 for s in starts)


def holds_at_cutout(scope: str, seconds: float) -> None:
    """With the minimum rest time at this value the compressor holds the tank at the cut-out."""
    assert held(scope, seconds)


def instant(scope: str, seconds: float) -> None:
    """A rest time 0.1 % below ``seconds`` is an instant and holds the tank at the cut-out; one 0.1 % above it stops
    the compressor there."""
    assert held(scope, seconds * (1.0 - 1e-3))
    assert not held(scope, seconds * (1.0 + 1e-3))


def courant_held(scope: str, courant: float) -> None:
    """A multi-node tank's step is sub-stepped to a Courant number of at most the figure, with no more sub-steps
    than that needs: in a run with a draw that crosses many nodes per step, each sub-step count the tank takes
    (:meth:`tmhp.stratified_tank.StratifiedTank.substeps`) brings the flow per sub-step to the figure's share of a
    node's volume or less, and one sub-step fewer would not. The integration takes them: each step the tank
    advances (:meth:`tmhp.stratified_tank.StratifiedTank._advance`) reports the sub-steps it integrated, and they
    bring the flow per sub-step to the figure's share of a node's volume or less too, as does the length of each
    sub-step its implicit solve is built for (:meth:`tmhp.stratified_tank.StratifiedTank._bands`)."""
    original = tmhp.stratified_tank.StratifiedTank.substeps
    original_advance = tmhp.stratified_tank.StratifiedTank._advance
    original_bands = tmhp.stratified_tank.StratifiedTank._bands
    taken_counts: list[tuple[float, int]] = []
    integrated: list[tuple[float, int]] = []
    lengths: list[float] = []

    def bands_spy(self: Any, dt: float, charge_flow: float, draw_flow: float) -> Any:
        lengths.append(max(charge_flow, draw_flow) * dt / self.v_node)
        return original_bands(self, dt, charge_flow, draw_flow)

    def spy(self: Any, dt: float, charge_flow: float = 0.0, draw_flow: float = 0.0) -> int:
        count = original(self, dt, charge_flow, draw_flow)
        taken_counts.append((max(charge_flow, draw_flow) * dt / self.v_node, count))
        return count

    def advance_spy(self: Any, args: dict[str, Any], *, commit: bool) -> dict[str, Any]:
        out = original_advance(self, args, commit=commit)
        integrated.append((max(args["charge_flow"], args["draw_flow"]) * args["dt"] / self.v_node, out["substeps"]))
        return out

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tmhp.stratified_tank.StratifiedTank, "substeps", spy)
        patch.setattr(tmhp.stratified_tank.StratifiedTank, "_advance", advance_spy)
        patch.setattr(tmhp.stratified_tank.StratifiedTank, "_bands", bands_spy)
        boiler_run(scope, 2, 600.0, 50.0, 1e-3, tank_model="stratified")
    assert max(co for co, _ in taken_counts) > 5.0 * courant, taken_counts
    for co, count in taken_counts:
        assert co / count <= courant * (1.0 + 1e-9), (co, count)
        assert count == 1 or co / (count - 1) > courant, (co, count)
    assert max(co for co, _ in integrated) > 5.0 * courant, integrated
    for co, count in integrated:
        assert co / count <= courant * (1.0 + 1e-9), (co, count)
    assert lengths and max(lengths) <= courant * (1.0 + 1e-9), max(lengths)


def node_index(node: float) -> int:
    """The node a figure names, which has to be a whole number (no truncation)."""
    assert float(node).is_integer(), node
    return int(node)


@functools.cache
def coil_node_run(scope: str, node: int) -> tuple[float, float, float]:
    """The top, bottom and draw-out temperatures [°C] a run of a multi-node tank with the coil at ``node`` reports
    after one minute of charging: the tank starts mixed at 40 °C and a small draw (1e-5 m³/s of mains water at 10 °C)
    leaves it."""
    run = boiler_run(scope, 1, 60.0, 40.0, 1e-5, tank_model="stratified", condenser_node=node)
    assert run[RUNTIME].iloc[0] == 1.0, run[RUNTIME].tolist()
    row = run.iloc[0]
    return float(row["T_tank_w_top [°C]"]), float(row["T_tank_w_bottom [°C]"]), float(row["T_tank_w_out [°C]"])


def coil_on_top(scope: str, node: float) -> None:
    """The node ``condenser_node`` names is the one above all others, the top: in a run with the coil there the top
    is warmer, by more than a kelvin, than with the coil at any other node (the coil heats the top node directly;
    from elsewhere its heat reaches the top only by rising)."""
    index = node_index(node)
    taken(scope, tank_model="stratified", condenser_node=index)
    n = signature_default(scope, "n_tank_nodes")
    top = coil_node_run(scope, index)[0]
    assert top > 40.0, top
    others = [coil_node_run(scope, k)[0] for k in range(n) if k != index]
    assert top > max(others) + 1.0, (top, others)


def coil_at_bottom(scope: str, less: float) -> None:
    """``n_tank_nodes`` less the figure is the last node, the one below all others, the bottom: in a run with the
    coil there the water it warms rises through the whole tank, so the top and the bottom end at one temperature,
    while with the coil at any other node the water below it stays colder than the top. One node further is
    refused."""
    n = signature_default(scope, "n_tank_nodes")
    index = n - node_index(less)
    taken(scope, tank_model="stratified", condenser_node=index)
    rejects(scope, "condenser_node", tank_model="stratified", condenser_node=index + 1)
    top, bottom, _ = coil_node_run(scope, index)
    assert top == pytest.approx(bottom, abs=1e-9) and top > 40.0, (top, bottom)
    for k in range(n):
        if k != index:
            top_k, bottom_k, _ = coil_node_run(scope, k)
            assert bottom_k < top_k - 0.1, (k, top_k, bottom_k)


# --- formulas in inline code ---


#: The duty each model's call of :data:`CALLS` requests, which :func:`rps_max_default` raises fivefold.
DUTY_ARG = {"ASHPB": "Q_ref_tank", "ASHP": "Q_r_iu", "GSHP": "Q_r_iu", "GSHPB": "Q_ref_tank", "WSHPB": "Q_ref_tank"}


def speed_bound_model(scope: str) -> Any:
    """The model whose run at five times the call's duty stops at the compressor's speed: the default model, except
    GSHP, whose default indoor coil stops it first (``capacity_binding`` "cycle" at 105.6 rev/s, below ``rps_max``
    120); with twice the coil's ``UA_iu_rated`` the compressor's speed stops it."""
    return build(scope, UA_iu_rated=2.0 * default(scope).UA_iu_rated) if scope == "GSHP" else default(scope)


def rps_max_default(scope: str, absolute: float, per_rated: float) -> None:
    """``rps_max`` None is ``max(absolute, per_rated rps_rated)``: each term wins at one rated speed. It is the
    highest speed a run takes: the model asked for five times the call's duty runs at it, stopped by the compressor
    (:func:`speed_bound_model`)."""
    for rated in (40.0, 100.0):
        model = build(scope, rps_rated=rated)
        assert model.rps_max == max(absolute, per_rated * rated), (rated, model.rps_max)
    model = speed_bound_model(scope)
    call = dict(CALLS[scope])
    call[DUTY_ARG[scope]] *= 5.0
    with quiet():
        result = model.analyze_steady(**call)
    expected = max(absolute, per_rated * model.rps_rated)
    assert running(result) and result["capacity_binding"] == "compressor", result
    assert result["cmp_rpm [rpm]"] / 60.0 == pytest.approx(expected, rel=1e-9), (expected, result["cmp_rpm [rpm]"])


def face_velocity(area: str, coil: str) -> Callable[..., None]:
    """The face area ``area`` (at its default, the rated airflow over the figure) gives the face velocity a run
    reports for the ``coil`` ("ou" or "iu"): ``v_{coil}_a [m/s]`` is the airflow the run reports over it."""

    def rule(scope: str, _speed: float) -> None:
        model = default(scope)
        result = steady(scope, model)
        assert running(result), result
        airflow = result[f"dV_{coil}_a [m3/s]"]
        assert result[f"v_{coil}_a [m/s]"] == pytest.approx(airflow / getattr(model, area), rel=1e-9), result

    return rule


#: A heating call of GSHP (its :data:`CALLS` point cools): 3 kW to a room at 20 °C.
GSHP_HEATING = dict(Q_r_iu=-3_000.0, T0=20.0)


def pump_in_total(scope: str, per_ton: float) -> None:
    """The pump power (``per_ton`` W per ton of ``hp_capacity`` by default) is counted in ``E_tot``: a run reports
    ``E_tot`` as the compressor's power, that pump power and (GSHP) the indoor fan's. Its heat warms the loop
    liquid before the heat pump: in a heating run the liquid leaves the field at ``T_bhe_f_out`` and comes back at
    ``T_bhe_f_in`` having given the evaporator its heat (``Q_ref_ground``, WSHPB's ``Q_ref_water``) less the pump's,
    so ``Q_ref - m_dot c_p (T_bhe_f_out - T_bhe_f_in)`` is the default pump power, and the field (WSHPB: the source
    water) gives ``Q_bhe``, the evaporator's heat less it. In GSHP's cooling run (its :data:`CALLS` point) the
    liquid warmed by the pump takes the condenser's heat too: ``m_dot c_p (T_bhe_f_in - T_bhe_f_out) - Q_ref`` is
    the pump power, and the field takes both (``Q_bhe`` is minus their sum)."""
    model = default(scope)
    assert model.E_pmp == pytest.approx(per_ton * model.hp_capacity / TON_W, rel=1e-2), model.E_pmp
    result = steady(scope, model)
    assert running(result) and result["E_pmp [W]"] == pytest.approx(model.E_pmp, rel=1e-12), result
    fan = result["E_iu_fan [W]"] if scope == "GSHP" else 0.0
    assert result["E_tot [W]"] == pytest.approx(result["E_cmp [W]"] + model.E_pmp + fan, rel=1e-12), result
    fluid = model.source_fluid
    if scope == "GSHP":
        C = result["dV_bhe_f [m3/s]"] * fluid.rho * fluid.cp
        condenser = result["Q_ref_ground [W]"]
        heat = C * (result["T_bhe_f_in [°C]"] - result["T_bhe_f_out [°C]"]) - condenser
        assert heat == pytest.approx(model.E_pmp, rel=1e-6), (heat, model.E_pmp, result)
        assert result["Q_bhe [W]"] == pytest.approx(-(condenser + model.E_pmp), rel=1e-9), result
        with quiet():
            result = model.analyze_steady(**GSHP_HEATING)
        assert running(result) and result["Q_ref_iu [W]"] > 0.0, result
        # The evaporator works on the warmed liquid: its effectiveness at UA_ground, 1 - exp(-UA / C), is the
        # liquid's cooling over the approach from the pump-warmed inlet to the evaporating temperature.
        C = result["dV_bhe_f [m3/s]"] * fluid.rho * fluid.cp
        inlet = result["T_bhe_f_out [°C]"] + model.E_pmp / C
        share = (inlet - result["T_bhe_f_in [°C]"]) / (inlet - result["T_ref_evap_sat [°C]"])
        assert share == pytest.approx(-math.expm1(-result["UA_ground [W/K]"] / C), rel=1e-6), (share, result)
    C = result["dV_bhe_f [m3/s]"] * fluid.rho * fluid.cp
    evaporator = result["Q_ref_water [W]" if scope == "WSHPB" else "Q_ref_ground [W]"]
    heat = evaporator - C * (result["T_bhe_f_out [°C]"] - result["T_bhe_f_in [°C]"])
    assert heat == pytest.approx(model.E_pmp, rel=1e-6), (heat, model.E_pmp, result)
    assert result["Q_bhe [W]"] == pytest.approx(evaporator - model.E_pmp, rel=1e-9), result


def tank_hx_conductance(scope: str, one: float) -> None:
    """``K_tank_hx = C_w (one - exp(-UA_tank_hx / C_w))`` with ``C_w = m_dot_w_rated c_w``, the heat per kelvin the
    tank heat exchanger carries in a run: the tank heat a run reports over the condenser's approach to the tank
    (``Q_ref_tank [W]`` over ``dT_ref_tank [K]``, with no residual left)."""
    model = default(scope)
    C_w = model.m_dot_w_rated * WATER_CP
    stated = C_w * (one - math.exp(-model.UA_tank_hx / C_w))
    result = steady(scope, model)
    assert running(result) and abs(result["tank_hx_residual [W]"]) < 1e-6, result
    assert result["Q_ref_tank [W]"] / result["dT_ref_tank [K]"] == pytest.approx(stated, rel=1e-9)


def fan_curve_form(fan: str) -> Callable[..., None]:
    """The fan power is ``E_rated max(floor, c1 + c2 x + c3 x^a + c4 x^b + c5 x^c, power_min_ratio)``.

    ``fan`` is the suffix of the fan's attributes ("", "_ou", "_iu"). Checked against the fan power a run of a
    model built with the curve reports, at the airflow the run reports (off the rated airflow, so that every term
    counts), for a curve whose five terms all count and for one whose polynomial is negative, with
    ``power_min_ratio`` 0: there the run draws the floor. ``power_min_ratio`` must lie in [0, 1], so a floor of the
    code below 0 gives the same power as one at 0; a floor above 0 is a power the run shows.
    """

    def rule(scope: str, floor: float, a: float, b: float, c: float) -> None:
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


def default_window(scope: str) -> tuple[float, ...]:
    """The one window of the default schedule (the page lists one: a second would go unchecked)."""
    windows = default(scope).hp_on_schedule
    assert len(windows) == 1, windows
    return tuple(windows[0])


def always_scheduled(scope: str, start: float, end: float) -> None:
    """The default window ``(start, end)`` lets every step run, up to the last half hour of the day: in a run of
    half-hour steps over a day, the schedule check (``start_hour <= hour < end_hour``) the model makes at each step
    answers yes, at every hour from 0 to 23.5."""
    n = 48
    extra = {"T_source_w_schedule": np.full(n, 10.0)} if scope == "WSHPB" else {}
    model = build(scope, t_max_s=2 * 86_400.0) if scope == "GSHPB" else default(scope)
    assert model.hp_on_schedule == [(start, end)], model.hp_on_schedule
    module = sys.modules[MODELS[scope].__module__]
    original = module.check_hp_schedule_active
    answers: dict[float, bool] = {}

    def spy(hour: float, schedule: list[tuple[float, float]]) -> bool:
        answers[round(hour, 6)] = answer = original(hour, schedule)
        return answer

    with quiet(), contextlib.redirect_stderr(io.StringIO()), pytest.MonkeyPatch.context() as patch:
        patch.setattr(module, "check_hp_schedule_active", spy)
        model.analyze_dynamic(
            n * 1800,
            1800,
            30.0,
            np.full(n, 0.2 / 60.0),
            np.full(n, 5.0),
            T_sup_w_schedule=np.full(n, 15.0),
            T_sur_schedule=np.full(n, 20.0),
            **extra,
        )
    assert set(answers) == {k / 2.0 for k in range(n)}, sorted(answers)
    assert all(answers.values()), answers


def liquid_rate(model: Any) -> float:
    """The heat-capacity rate [W/K] of the model's ``source_fluid`` at ``ground_flow_ref_lpm``."""
    fluid = model.source_fluid
    return model.ground_flow_ref_lpm / 60_000.0 * fluid.rho * fluid.cp


def air_rate(flow: str, where: tuple[str, str]) -> Callable[[str, Any], float]:
    """The heat-capacity rate [W/K] of air at the model's ``flow`` and the temperature the entry ``where`` states."""
    return lambda scope, model: air_capacity_rate(getattr(model, flow), page(scope, *where))


def nameplate_duty(stratum: str) -> Callable[[str, Any], float]:
    """The duty the archive's exchangers of ``stratum`` carry per watt of nameplate in the mode of the model's
    ``rated_condition``, times ``hp_capacity``."""
    return lambda scope, model: hx_duty_per_nameplate(stratum, model.reference_state.condition.mode) * model.hp_capacity


def leaving_approach(
    stratum: str, arg: str, rate: Callable[[str, Any], float], duty: Callable[[str, Any], float]
) -> Callable[..., None]:
    """The default ``arg`` of the model is ``C ln(one + Q / (C dT_out))``, the leaving-approach law of ``stratum``
    (``dT_out`` the archive's approach), with the heat-capacity rate ``C`` and the duty ``Q`` computed from what the
    entry names: ``rate(scope, model)`` and ``duty(scope, model)``."""

    def rule(scope: str, one: float) -> None:
        law = _hx_stratum(stratum)[1]["law"]
        assert law["kind"] == "leaving_approach", law
        model = default(scope)
        C, Q = rate(scope, model), duty(scope, model)
        assert getattr(model, arg) == pytest.approx(C * math.log(one + Q / (C * law["dT_out_K"])), rel=1e-12)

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
    """The default loop liquid is the mixture the name ``"MEG-<percent>%"`` gives, with the figure as the page shows
    it, and its concentration (the mass fraction of the CoolProp mixture whose properties it takes) is the figure at
    its digits: the mixture's name and fraction are formatted by the model (``"MEG-25%"``, ``[0.250000]``), so the
    name alone would take a figure that differs in a digit those drop."""
    fluid = default(scope).source_fluid
    assert fluid == build(scope, source_fluid=f"MEG-{shown(percent)}%").source_fluid
    match = re.fullmatch(r"INCOMP::MEG\[([0-9.]+)\]", fluid.coolprop)
    assert match, fluid.coolprop
    states(shown(percent), 100.0 * float(match.group(1)), f"{scope}: the concentration of the default loop liquid")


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
    stated = 4.0 * (model.dV_b_f_m3s * rho / n) / (math.pi * times * r_in * mu)  # Re = 4 m / (pi d mu) in one pipe
    assert checked_reynolds(scope) == pytest.approx(stated, rel=1e-12)


@functools.cache
def checked_reynolds(scope: str, liquid: str | None = None) -> float:
    """The Reynolds number the constructor's laminar-flow check of the default loop flow computes, with the loop
    liquid ``liquid`` (:func:`liquid_model`; None: the default): GSHP's ``Re_bhe_ref``, and for the boilers the one
    :func:`tmhp._source_boiler.warn_if_laminar` takes (one call)."""
    kwargs = {} if liquid is None else liquid_kwargs(scope, liquid)
    if scope == "GSHP":
        return float(build(scope, **kwargs).Re_bhe_ref if kwargs else default(scope).Re_bhe_ref)
    original = tmhp._source_boiler.pipe_reynolds
    checked: list[float] = []

    def spy(*args: Any, **kwargs: Any) -> float:
        checked.append(original(*args, **kwargs))
        return checked[-1]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tmhp._source_boiler, "pipe_reynolds", spy)
        build(scope, **kwargs)
    return one(checked)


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
    """None is ``default_times r_in`` (the bore of the laminar check); a value given must be ``given_times r_in``:
    the figure is taken and one just off it on either side (:func:`step`) is refused."""
    bore(scope, default_times)
    r_in = signature_default(scope, "r_in")
    build(scope, pipe_inner_diameter=given_times * r_in)
    for off in (step(given_times, -1), step(given_times, 1)):
        rejects(scope, "pipe_inner_diameter", pipe_inner_diameter=off * r_in)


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
    m_branch = result["ground_flow [m3/s]"] * WATER_RHO / (model.N_1 * model.N_2)
    d = 2.0 * signature_default(scope, "r_in")
    return calc_pipe_pressure_drop(m_branch, length, d, WATER_RHO, WATER_MU, signature_default(scope, "pipe_roughness"))


def branch_length(scope: str, times: float) -> None:
    """The U-tube loss a run reports is that of one branch of length ``times H_b``."""
    model, result = hydraulic_run(scope)
    assert result["ground_pressure_drop_bhe [Pa]"] == pytest.approx(u_tube_loss(scope, times * model.H_b), rel=1e-9)


def aux_switch(scope: str, zero: float) -> None:
    """A ``dp_aux_ref`` above the figure switches the pressure-loss model on: the run reports a loop pressure loss
    and a pump power other than ``E_pmp``, and, as with ``hydraulic_pump`` True, goes through the coupled
    ground-flow solver (it reports the columns a run with ``hydraulic_pump`` True reports, which the default run
    does not all report); the figure itself does not: the run takes ``E_pmp``."""
    coupled = set(steady(scope, build(scope, hydraulic_pump=True)))
    assert coupled != set(steady(scope, default(scope))), scope
    for dp_aux_ref, on in ((step(zero, 1), True), (zero, False)):
        model = build(scope, dp_aux_ref=dp_aux_ref)
        result = steady(scope, model)
        assert running(result), result
        loss = result["ground_pressure_drop [Pa]"]
        if on:
            assert loss > 0.0 and result["E_pmp [W]"] != pytest.approx(model.E_pmp, rel=1e-3), (dp_aux_ref, result)
            assert set(result) == coupled, sorted(set(result) ^ coupled)
        else:
            assert not loss > 0.0 and result["E_pmp [W]"] == model.E_pmp, (dp_aux_ref, result)


#: Standard gravity [m/s²], which turns the map's head [m] into the loop pressure loss it delivers.
GRAVITY = 9.80665
#: The coefficients of the pump maps of :func:`pump_map_run`: unlike each other, so that a term other than the listed
#: one changes the sum. The head's are scaled per model to the loop's pressure loss (:func:`pump_map_run`).
HEAD_COEFFICIENTS = (0.11, 0.013, -0.017, 0.0019, 0.23, -0.029)
POWER_COEFFICIENTS = (1.1, 1.3, 1.7, 1.9, 2.3, 2.9, 3.1)


def pump_parameters(head: Any, power: Any) -> dict[str, Any]:
    """A pump map with these head and input-power coefficients (or, given a count, that many zeros)."""
    return dict(
        head_coefficients=[0.0] * int(head) if isinstance(head, (int, float)) else list(head),
        power_coefficients=[0.0] * int(power) if isinstance(power, (int, float)) else list(power),
        speed_min=0.1,
        speed_max=1.0,
        flow_per_speed_min_m3_h=0.1,
        flow_per_speed_max_m3_h=10.0,
    )


@functools.cache
def pump_map_run(scope: str) -> tuple[tuple[float, ...], dict[str, Any]]:
    """A run of the model of :func:`hydraulic_run` given a pump map, and the head coefficients of that map.

    The head coefficients are :data:`HEAD_COEFFICIENTS` scaled so that the map delivers the loop pressure loss of
    :func:`hydraulic_run` at its flow at about 0.6 of full speed: inside the map's domain.
    """
    _, reference = hydraulic_run(scope)
    q = reference["ground_flow [m3/s]"] * 3600.0
    required = reference["ground_pressure_drop [Pa]"] / (WATER_RHO * GRAVITY)
    basis = head_terms(q, 0.6, 2.0, 2.0, 3.0, 1.0)
    scale = required / sum(c * t for c, t in zip(HEAD_COEFFICIENTS, basis, strict=True))
    head = tuple(scale * c for c in HEAD_COEFFICIENTS)
    model = build(scope, N_1=2, N_2=2, dp_aux_ref=DP_AUX, pump_map=pump_parameters(head, POWER_COEFFICIENTS))
    result = steady(scope, model)
    assert running(result), result
    return head, result


def pump_basis(kind: str, stated: Callable[..., list[float]]) -> Callable[..., None]:
    """A run of the model given a pump map (:func:`pump_map_run`) reports the flow ``q`` [m³/h] and the speed
    fraction ``s`` the pump runs at; at them the sum of the terms the page lists, each times its coefficient, is
    the head [m] that delivers the loop pressure loss the run reports (``kind`` "head") or the pump power it reports
    (``kind`` "input_power")."""

    def rule(scope: str, *figures: float) -> None:
        head, result = pump_map_run(scope)
        q, s = result["ground_flow [m3/s]"] * 3600.0, result["pump_speed_ratio"]
        coefficients = head if kind == "head" else POWER_COEFFICIENTS
        terms = stated(q, s, *figures)
        assert len(terms) == len(coefficients), (terms, coefficients)
        expected = sum(c * term for c, term in zip(coefficients, terms, strict=True))
        if kind == "head":
            assert result["ground_pressure_drop [Pa]"] / (WATER_RHO * GRAVITY) == pytest.approx(expected, rel=1e-9)
        else:
            assert result["E_pmp [W]"] == pytest.approx(expected, rel=1e-9)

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


def coil_heat(model: Any, coils: float, one: float) -> None:
    """In a steady run of ``model`` the coil carries the heat the run reports (``Q_bhe [W]``) from the source water
    it reports (``T_bhe [°C]``) to the loop liquid entering it (``T_bhe_f_in [°C]``) as ``coils`` coil(s) of length
    ``H_b`` with ``R_b`` at the whole loop flow ``m``: ``Q = coils eps m c_p (T_water - T_in)``,
    ``eps = one - exp(-H_b / (R_b m c_p))``."""
    with quiet():
        result = model.analyze_steady(**CALLS["WSHPB"])
    assert running(result) and result["Q_bhe [W]"] > 0.0, result
    fluid = model.source_fluid
    m_cp = model.dV_b_f_m3s * fluid.rho * fluid.cp
    eps = one - math.exp(-model.H_b / (model.R_b * m_cp))
    stated = coils * eps * m_cp * (result["T_bhe [°C]"] - result["T_bhe_f_in [°C]"])
    assert result["Q_bhe [W]"] == pytest.approx(stated, rel=1e-9), (result["Q_bhe [W]"], stated)


def coil_effectiveness(scope: str, one: float) -> None:
    """The coil returns the liquid with ``eps = one - exp(-H_b / (R_b m c_p))``: in a steady run of the default
    model, the heat it reports is that of one coil with this effectiveness (:func:`coil_heat`)."""
    coil_heat(default(scope), 1.0, one)


def coil_length(scope: str, shortest: float, fraction: float, load: float) -> None:
    """``H_b`` None (a single coil) is ``max(shortest m, fraction hp_capacity / (load W/m))``: each term wins once."""
    for capacity in (4_000.0, 40_000.0):
        model = build(scope, hp_capacity=capacity)
        assert model.H_b == pytest.approx(max(shortest, fraction * capacity / load), rel=1e-12), capacity


def water_at(T_C: float) -> tuple[float, float, float, float]:
    """Density, viscosity, heat capacity and conductivity of liquid water at ``T_C`` [°C] (CoolProp)."""
    T_K = T_C + 273.15
    return tuple(  # type: ignore[return-value]
        float(CoolProp.PropsSI(prop, "T", T_K, "P", 101_325.0, "Water")) for prop in ("D", "V", "C", "L")
    )


def outside_resistance(v: float, r_out: float, T_C: float) -> float:
    """The outside convective resistance [mK/W] of one pipe of outer radius ``r_out`` in water at ``T_C`` crossing it
    at ``v``: Churchill-Bernstein, ``Nu = 0.3 + 0.62 Re^0.5 Pr^(1/3) / (1 + (0.4 / Pr)^(2/3))^0.25
    (1 + (Re / 282000)^(5/8))^0.8``, ``R = 1 / (pi D Nu k / D)``."""
    rho, mu, cp, k = water_at(T_C)
    D = 2.0 * r_out
    Re, Pr = rho * v * D / mu, cp * mu / k
    Nu = (
        0.3
        + 0.62 * Re**0.5 * Pr ** (1 / 3) / (1 + (0.4 / Pr) ** (2 / 3)) ** 0.25 * (1 + (Re / 282_000.0) ** 0.625) ** 0.8
    )
    return 1.0 / (math.pi * D * Nu * k / D)


#: Two river speeds [m/s] whose computed ``R_b`` differ only by the outside convection.
RIVER_SPEEDS = (0.2, 1.0)


def river_temperature(scope: str) -> float:
    """The temperature [°C] of the water properties the computed ``R_b`` takes for the outside convection.

    Two models that differ only in ``v_river`` differ in ``R_b`` by the outside resistance of the coil's two legs in
    parallel, half that of one pipe (:func:`outside_resistance`); the temperature is the one at which the
    Churchill-Bernstein resistance with water properties gives the difference of the models' ``R_b``.
    """
    slow, fast = (build(scope, v_river=v).R_b for v in RIVER_SPEEDS)
    r_out = signature_default(scope, "r_out")

    def gap(T_C: float) -> float:
        return (outside_resistance(RIVER_SPEEDS[0], r_out, T_C) - outside_resistance(RIVER_SPEEDS[1], r_out, T_C)) / 2

    return Computed(scipy.optimize.brentq(lambda T: gap(T) - (slow - fast), 1.0, 60.0, xtol=1e-12))


def one(values: Any) -> float:
    """The value all of ``values`` share."""
    return float(one_value(values))


def one_value(values: Any) -> Any:
    """The value all of ``values`` share, whatever its type."""
    distinct = set(values)
    assert len(distinct) == 1, distinct
    return distinct.pop()


#: The refrigerants the ``T_cond_max`` entries list, and two they do not (for which the limit is the dew point at
#: the stated share of the critical pressure).
LISTED = ("R290", "R32", "R410A", "R407C", "R134a", "R1234yf", "R1234ze(E)", "R600a", "R717")
UNLISTED = ("R1270", "R152a")


@functools.cache
def refrigerant_model(scope: str, ref: str) -> Any:
    """The model built for ``ref`` with every compressor-protection argument left at ``"auto"``; ``rps_rated`` and
    ``m_dot_ref_rated`` are given so that nothing is solved (the limits do not depend on the rating)."""
    model = build(scope, ref=ref, rps_rated=60.0, m_dot_ref_rated=0.02)
    assert model.ref == ref and model.reference_state is None
    return model


def resolved(scope: str, name: str, refs: tuple[str, ...]) -> float:
    """The value of ``name`` every model built for one of ``refs`` resolves "auto" to."""
    return one(getattr(refrigerant_model(scope, ref), name) for ref in refs)


def discharge_defaults(scope: str) -> tuple[float, float]:
    """The ``T_dis_max`` the model resolves for R32, and the one it resolves for every other refrigerant (those the
    entries list and two they do not)."""
    others = tuple(ref for ref in (*LISTED, *UNLISTED) if ref != "R32")
    return resolved(scope, "T_dis_max", ("R32",)), resolved(scope, "T_dis_max", others)


#: A refrigerant the entries list among "every other refrigerant" whose discharge reaches that limit at the tank
#: temperatures of a boiler's call: ammonia discharges hottest.
HOT_REFRIGERANT = "R717"


@functools.cache
def hot_tank(scope: str, limit: float) -> float:
    """The tank temperature at which the boiler built for :data:`HOT_REFRIGERANT` with no superheat, no suction
    control and no discharge limit discharges 3 K above ``limit`` at its call's source and duty (bisection to
    0.05 K of the tank temperature between 30 and 55 °C)."""
    model = build(scope, ref=HOT_REFRIGERANT, x_suction_min=None, dT_superheat=0.0, T_dis_max=None)

    def discharge(T_tank: float) -> float:
        with quiet():
            result = model.analyze_steady(**dict(CALLS[scope], T_tank_w=T_tank))
        assert running(result), (T_tank, result)
        return float(result["T_ref_cmp_out [°C]"])

    low, high = 30.0, 55.0
    assert discharge(low) < limit + 3.0 < discharge(high), scope
    while high - low > 0.05:
        middle = 0.5 * (low + high)
        low, high = (middle, high) if discharge(middle) < limit + 3.0 else (low, middle)
    return low


def discharge_refused(scope: str, r32: float, other: float) -> None:
    """A boiler refuses a solved operating point that discharges above its limit and reduces the duty: built for
    :data:`HOT_REFRIGERANT` (limit ``other``) with no superheat and no suction control to lower the discharge, at a
    tank temperature where the full duty discharges 3 K above the limit (:func:`hot_tank`), the run delivers less
    than the request, names the discharge temperature as what binds, and discharges at no more than the limit. (ASHP
    and GSHP judge a candidate before their control; their runs are not checked here.)

    Just above the limit the control sets in: built for :data:`HOT_REFRIGERANT` with the default superheat and
    suction control, at the tank temperature where the uncontrolled point discharges 0.3 K above the limit
    (:func:`onset_tank`), the run delivers the full duty on the limit with the suction dry and the superheat
    lowered."""
    if scope not in BOILERS:
        return
    model = build(scope, ref=HOT_REFRIGERANT, x_suction_min=None, dT_superheat=0.0)
    assert model.T_dis_max == other, model.T_dis_max
    call = dict(CALLS[scope], T_tank_w=hot_tank(scope, other))
    with quiet():
        result = model.analyze_steady(**call)
    assert running(result) and result["capacity_binding"] == "discharge_temperature", result
    assert result["Q_ref_tank [W]"] < call["Q_ref_tank"] - 1.0, result
    assert result["T_ref_cmp_out [°C]"] <= other + 0.01, result
    model = build(scope, ref=HOT_REFRIGERANT)
    assert model.T_dis_max == other, model.T_dis_max
    call = dict(CALLS[scope], T_tank_w=onset_tank(scope, other))
    with quiet():
        result = model.analyze_steady(**call)
    assert running(result) and result[QUALITY] == 1.0, result
    assert result["Q_ref_tank [W]"] == pytest.approx(call["Q_ref_tank"], rel=1e-6), result
    assert abs(result["T_ref_cmp_out [°C]"] - other) <= 0.01, result
    assert result[SUPERHEAT] < model.dT_superheat - 0.05, result


@functools.cache
def onset_tank(scope: str, limit: float) -> float:
    """The tank temperature at which the boiler built for :data:`HOT_REFRIGERANT` with the default superheat and no
    discharge limit discharges 0.3 K above ``limit`` at its call's source and duty (bisection to 0.01 K of the
    discharge, tank temperatures between 30 and 55 °C; fails if 40 halvings do not reach it)."""
    model = build(scope, ref=HOT_REFRIGERANT, T_dis_max=None)

    def discharge(T_tank: float) -> float:
        with quiet():
            result = model.analyze_steady(**dict(CALLS[scope], T_tank_w=T_tank))
        assert running(result), (T_tank, result)
        return float(result["T_ref_cmp_out [°C]"])

    low, high = 30.0, 55.0
    target = limit + 0.3
    assert discharge(low) < target < discharge(high), scope
    for _ in range(40):
        middle = 0.5 * (low + high)
        found = discharge(middle)
        if abs(found - target) < 0.01:
            return middle
        low, high = (middle, high) if found < target else (low, middle)
    raise AssertionError(f"{scope}: no tank temperature in [{low}, {high}] °C discharges within 0.01 K of {target} °C")


def quality_default(scope: str) -> float:
    """The ``x_suction_min`` the model resolves for every refrigerant (those the entries list and two they do not)."""
    return resolved(scope, "x_suction_min", (*LISTED, *UNLISTED))


def condensing_defaults(*groups: tuple[str, ...]) -> Callable[[str], tuple[float, ...]]:
    """The ``T_cond_max`` the model resolves for the refrigerants of each group."""

    def value(scope: str) -> tuple[float, ...]:
        return tuple(resolved(scope, "T_cond_max", group) for group in groups)

    return value


def dew_point_C(ref: str, share: float) -> float:
    """The dew point [°C] of ``ref`` at ``share`` of its critical pressure (CoolProp)."""
    p_crit = float(CoolProp.PropsSI("pcrit", ref))
    return float(CoolProp.PropsSI("T", "P", share * p_crit, "Q", 1.0, ref)) - 273.15


def blend_rating_above(scope: str, dew: float, limit_pressure: float) -> float:
    """The water temperature of a boiler's rating point for R407C whose condensing pressure has its dew point 0.5 K
    above ``dew`` (the limit, whose dew pressure is ``limit_pressure``): the rating with no limit condenses at a
    bubble point that follows the water one to one, so the water is moved by the bubble point of that pressure less
    the one the rating at 55 °C solves (CoolProp; checked on the solved rating)."""
    free = build(scope, ref="R407C", T_cond_max=None, rated_condition={"load_T_C": 55.0}).reference_state
    over = CoolProp.PropsSI("P", "T", dew + 0.5 + 273.15, "Q", 1.0, "R407C")
    assert over > limit_pressure, (over, limit_pressure)
    bubble = float(CoolProp.PropsSI("T", "P", over, "Q", 0.0, "R407C")) - 273.15
    above = 55.0 + bubble - free.T_cond_sat_C
    solved = build(scope, ref="R407C", T_cond_max=None, rated_condition={"load_T_C": above}).reference_state
    pressure = CoolProp.PropsSI("P", "T", solved.T_cond_sat_C + 273.15, "Q", 0.0, "R407C")
    T_dew = float(CoolProp.PropsSI("T", "P", pressure, "Q", 1.0, "R407C")) - 273.15
    assert dew + 0.4 < T_dew < dew + 0.6, (T_dew, dew)
    return above


def condensing_enforced(groups: tuple[tuple[str, ...], ...]) -> Callable[..., None]:
    """The R32 limit of a ``T_cond_max`` list (``groups`` are the list's refrigerants, figure by figure) is the one
    a run and a rating hold.

    - A run: a boiler built for R32 at a tank temperature 4 K below the limit, and ASHP (R32 by default) asked for
      twice its call's duty in 50 °C outdoor air, need a condensing temperature above the limit for the full duty;
      the run delivers less than the request, names the condensing temperature as what binds, and condenses at the
      limit (within 0.05 K below it, 0.01 K, the condensing check's tolerance, above it). (GSHP's runs do
      not condense that hot at its call's ground temperatures; its row is not given this rule.)
    - A rating (the boilers): the rating point with the water leaving 0.5 K above the condensing temperature the
      limit allows (found from the rating with no limit, where the condensing temperature follows the water one to
      one) is refused, and the one 1 K cooler builds.
    - A blend on the tank (the boilers): built for R407C (a blend with a glide, at its listed limit) with the
      default set points, the upper set point is lowered to the tank temperature where ``hp_capacity`` condenses on
      the limit, the bubble point of the limit's dew pressure (CoolProp) less ``hp_capacity / K_tank_hx``, and the
      lower one keeps the band's width; an upper set point 0.3 K above that temperature is lowered to it too (a
      lower one below it stays). The limit is a dew point for the rating as well: a rating point whose condensing
      pressure has its dew point 0.5 K above the limit is refused, and the one 1 K cooler builds
      (:func:`blend_rating_above`).
    """
    position = next(i for i, group in enumerate(groups) if "R32" in group)
    blend = next(i for i, group in enumerate(groups) if "R407C" in group)

    def rule(scope: str, *figures: float) -> None:
        if scope in BOILERS:
            dew = float(figures[blend])
            model = build(scope, ref="R407C")
            assert model.T_cond_max == dew, model.T_cond_max
            pressure = CoolProp.PropsSI("P", "T", dew + 273.15, "Q", 1.0, "R407C")
            bubble = float(CoolProp.PropsSI("T", "P", pressure, "Q", 0.0, "R407C")) - 273.15
            assert bubble < dew - 1.0, (bubble, dew)
            lower, upper = model.T_tank_w_setpoints_requested
            cap = bubble - model.hp_capacity / model.K_tank_hx
            assert cap < upper and model.T_tank_w_upper_bound == pytest.approx(cap, rel=1e-9), (model, cap)
            assert model.T_tank_w_lower_bound == pytest.approx(cap - (upper - lower), rel=1e-9), model
            near = build(scope, ref="R407C", T_tank_w_upper_bound=cap + 0.3, T_tank_w_lower_bound=cap - 10.0)
            assert near.T_tank_w_upper_bound == pytest.approx(cap, rel=1e-9), near.T_tank_w_upper_bound
            assert near.T_tank_w_lower_bound == cap - 10.0, near.T_tank_w_lower_bound
            above = blend_rating_above(scope, dew, pressure)
            with pytest.raises(ValueError, match="T_cond_max"):
                build(scope, ref="R407C", rated_condition={"load_T_C": above})
            assert build(scope, ref="R407C", rated_condition={"load_T_C": above - 1.0}).reference_state is not None
        limit = float(figures[position])
        if scope == "ASHP":
            model, request = default(scope), 2.0 * CALLS[scope]["Q_r_iu"]
            call = dict(CALLS[scope], Q_r_iu=request, T0=50.0)
            delivered = "Q_ref_iu [W]"
        else:
            model, request = build(scope, ref="R32"), CALLS[scope]["Q_ref_tank"]
            call = dict(CALLS[scope], T_tank_w=limit - 4.0)
            delivered = "Q_ref_tank [W]"
        assert model.ref == "R32" and model.T_cond_max == limit, (model.ref, model.T_cond_max)
        with quiet():
            result = model.analyze_steady(**call)
        assert running(result) and result["capacity_binding"] == "condensing_temperature", result
        assert abs(result[delivered]) < request - 1.0, result
        assert limit - 0.05 <= result["T_ref_cond_sat_v [°C]"] <= limit + 0.01, result
        if scope not in BOILERS:
            return
        free = build(scope, ref="R32", T_cond_max=None, rated_condition={"load_T_C": 55.0}).reference_state
        above = 55.0 + limit + 0.5 - free.T_cond_sat_C
        solved = build(scope, ref="R32", T_cond_max=None, rated_condition={"load_T_C": above}).reference_state
        assert limit + 0.4 < solved.T_cond_sat_C < limit + 0.6, solved.T_cond_sat_C
        with pytest.raises(ValueError, match="T_cond_max"):
            build(scope, ref="R32", rated_condition={"load_T_C": above})
        assert build(scope, ref="R32", rated_condition={"load_T_C": above - 1.0}).reference_state is not None

    return rule


def condensing_cap(scope: str, share: float) -> None:
    """The model resolves ``T_cond_max`` to the dew point at ``share`` of the critical pressure for a refrigerant
    the entry does not list, and to no more than that for those it lists."""
    for ref in UNLISTED:
        assert refrigerant_model(scope, ref).T_cond_max == pytest.approx(dew_point_C(ref, share), rel=1e-9), ref
    for ref in LISTED:
        assert refrigerant_model(scope, ref).T_cond_max <= dew_point_C(ref, share), ref


def rated_speed(scope: str, factor: float) -> float:
    """The rated speed the constructor solves for ``factor`` times the default capacity with the default
    displacement (no other change), or raises."""
    base = default(scope)
    return float(build(scope, V_cmp_ref=base.V_cmp_ref, hp_capacity=factor * base.hp_capacity).rps_rated)


@functools.cache
def highest_rated_speed(scope: str) -> tuple[float, float]:
    """The highest rated speed the constructor solves with ``rps_max`` None, and the factor of the default capacity
    it is reached at: the rating needs more speed as the capacity rises at a fixed displacement, and above the
    search bound no speed delivers it, so the constructor refuses. Found by bisection on the factor between a
    capacity it builds and one it refuses, to 1e-5 of the factor."""
    low = high = 1.0
    rated_speed(scope, low)
    while True:  # the first refused factor, in steps of 30 %
        high *= 1.3
        try:
            rated_speed(scope, high)
        except ValueError:
            break
        low = high
    while high / low - 1.0 > 1e-5:
        middle = math.sqrt(low * high)
        try:
            rated_speed(scope, middle)
        except ValueError:
            high = middle
        else:
            low = middle
    return rated_speed(scope, low), low


@functools.cache
def rating_search_bound(scope: str) -> float:
    """The speed bound [rev/s] the constructor of the default model (``rps_max`` None) hands its rating solve
    (``rps_max`` of :func:`tmhp.reference_state.solve_reference_state`, one call), as recorded there."""
    original = tmhp.reference_state.solve_reference_state
    bounds: list[float] = []

    def spy(*args: Any, **kwargs: Any) -> Any:
        bounds.append(kwargs["rps_max"])
        return original(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tmhp.reference_state, "solve_reference_state", spy)
        model = build(scope)
    assert model.reference_state is not None
    return one(bounds)


def search_bound(scope: str, ceiling: float) -> None:
    """The rated speed is searched up to ``ceiling`` when ``rps_max`` is None: the bound the constructor hands its
    rating solve (:func:`rating_search_bound`) is ``ceiling`` at the figure's digits (an exact constant of the code:
    :func:`tests._docs_figures.states`), and it is the bound the solve stops at: the highest rated speed the
    constructor solves (:func:`highest_rated_speed`, found to 1e-5 of the capacity) lies within 1e-4 of it and not
    above it, and a capacity 0.1 % above the one it is reached at is refused."""
    bound = rating_search_bound(scope)
    states(shown(ceiling), bound, f"{scope}: the speed bound of the rating solve")
    speed, factor = highest_rated_speed(scope)
    assert bound * (1.0 - 1e-4) < speed <= bound, (speed, bound)
    with pytest.raises(ValueError):
        rated_speed(scope, factor * 1.001)


def search_ceiling(scope: str, ceiling: float) -> None:
    """With ``rps_max`` None the constructor takes ``rps_min`` just below ``ceiling`` and refuses it at ``ceiling``
    (``rps_rated`` and ``m_dot_ref_rated`` are given, so that the bound is not hidden by a rating it cannot solve)."""
    given = dict(rps_rated=ceiling, m_dot_ref_rated=0.02)
    build(scope, rps_min=step(ceiling, -1), **given)
    rejects(scope, "rps_min", rps_min=ceiling, **given)


#: A heating call of each air-source model (its outdoor coil the evaporator).
FROST_CALLS: dict[str, dict[str, float]] = {
    "ASHPB": dict(T_tank_w=55.0, Q_ref_tank=10_000.0),
    "ASHP": dict(Q_r_iu=-3_000.0),
}


def frost_run(model: Any, scope: str, T0: float, **kwargs: Any) -> dict[str, Any]:
    with quiet():
        result = model.analyze_steady(**FROST_CALLS[scope], T0=T0, **kwargs)
    assert running(result) and result["mode"] == "heating", result
    return result


def latent_heat(result: dict[str, Any]) -> float:
    """The latent heat [J/kg] of the water the outdoor coil took out of the air in a run."""
    assert result["m_dot_ou_condensate [kg/s]"] > 0.0, result
    return float(result["Q_ou_latent [W]"] / result["m_dot_ou_condensate [kg/s]"])


@functools.cache
def highest_frozen(scope: str) -> float:
    """The highest evaporating temperature [°C] at which a run of the wet coil freezes the water it takes out of the
    air (relative humidity 0.9): the runs over the outdoor temperature are split by bisection where the latent heat
    turns from that of a cold run (frost) to that of a warm one (condensate), 40 times (17 K / 2^40 = 1.5e-11 K of
    the outdoor temperature, far finer than 1e-6 of the 0.01 °C the page shows), and the frozen side's evaporating
    temperature is returned."""
    model = build(scope, outdoor_wet_coil=True)
    cold, warm = -5.0, 12.0
    frost, water = (latent_heat(frost_run(model, scope, T0, RH_out=0.9)) for T0 in (cold, warm))
    assert frost > water * 1.1, (frost, water)  # the heat of fusion

    def frozen(result: dict[str, Any]) -> bool:
        return abs(latent_heat(result) - frost) < abs(latent_heat(result) - water)

    last = frost_run(model, scope, cold, RH_out=0.9)
    for _ in range(40):
        middle = (cold + warm) / 2
        result = frost_run(model, scope, middle, RH_out=0.9)
        if frozen(result):
            cold, last = middle, result
        else:
            warm = middle
    above = frost_run(model, scope, warm, RH_out=0.9)
    assert not frozen(above) and above["T_ref_evap_sat [°C]"] > last["T_ref_evap_sat [°C]"], (above, last)
    return Computed(last["T_ref_evap_sat [°C]"])


def default_humidity(scope: str, rh: float) -> None:
    """With ``defrost`` off a heating run of the wet coil that gives no ``RH_out`` is the run at ``rh``: it equals the
    run given ``rh`` and differs from the runs given ``rh`` -/+ 0.005 (the default model has ``defrost`` on, so it is
    built with ``defrost=False``)."""
    model = build(scope, outdoor_wet_coil=True, defrost=False)
    assert model.defrost is None
    T0 = 2.0
    keys = ("Q_ou_latent [W]", "m_dot_ou_condensate [kg/s]", "E_tot [W]")
    free = frost_run(model, scope, T0)
    assert free["m_dot_ou_condensate [kg/s]"] > 0.0, free
    given = {d: frost_run(model, scope, T0, RH_out=rh + d) for d in (-0.005, 0.0, 0.005)}
    assert [free[k] for k in keys] == [given[0.0][k] for k in keys], (free, given[0.0])
    for d in (-0.005, 0.005):
        assert given[d]["m_dot_ou_condensate [kg/s]"] != pytest.approx(free["m_dot_ou_condensate [kg/s]"], rel=1e-6), d


def defrost_limit(scope: str, T_max: float) -> None:
    """With ``defrost=True`` a heating run frosts (``defrost_fraction [-]`` above 0) at ``T_max`` and not just above
    it."""
    model = build(scope, defrost=True)
    assert frost_run(model, scope, T_max)["defrost_fraction [-]"] > 0.0
    assert frost_run(model, scope, step(T_max, 1))["defrost_fraction [-]"] == 0.0


#: The pressure [Pa] the source-fluid properties are compared at: the incompressible mixtures' properties depend on
#: the temperature and concentration only.
FLUID_PRESSURE = 101_325.0


def coolprop_properties(scope: str, T_C: float) -> None:
    """A mixture given as ``"MEG-25%"`` holds the density, heat capacity, viscosity and conductivity CoolProp gives
    for 25 % ethylene glycol by mass at ``T_C`` (and they differ 1 K away), and its freezing point."""
    fluid = build(scope, source_fluid="MEG-25%").source_fluid
    name = "INCOMP::MEG[0.25]"

    def props(T: float) -> list[float]:
        return [float(CoolProp.PropsSI(p, "T", T + 273.15, "P", FLUID_PRESSURE, name)) for p in ("D", "C", "V", "L")]

    held = [fluid.rho, fluid.cp, fluid.mu, fluid.k]
    assert held == pytest.approx(props(T_C), rel=1e-9), (held, props(T_C))
    assert held != pytest.approx(props(T_C + 1.0), rel=1e-6)
    T_freeze = float(CoolProp.PropsSI("T_freeze", "T", T_C + 273.15, "P", FLUID_PRESSURE, name)) - 273.15
    assert fluid.T_freeze_C == pytest.approx(T_freeze, rel=1e-9)


#: A steady call of each liquid-source model with its default loop liquid that the freezing limit reduces: asked for
#: this duty the loop liquid would leave the heat pump less than a kelvin below the limit (GSHP: 0.77 K, GSHPB:
#: 0.72 K, WSHPB: 0.97 K), so a limit 1 K lower would not reduce it. GSHP's borehole wall is given, so that the loop
#: liquid returns cold.
FREEZING_CALLS: dict[str, dict[str, float]] = {
    "GSHP": dict(Q_r_iu=-3_000.0, T0=0.0, T_bhe_wall=-4.0),
    "GSHPB": dict(T_tank_w=40.0, T_source=-6.0, Q_ref_tank=8_000.0),
    "WSHPB": dict(T_tank_w=40.0, T_source=5.0, Q_ref_tank=8_000.0),
}


@functools.cache
def freezing_run(scope: str) -> float:
    """The coldest loop liquid [°C] of a run of the default model that the freezing limit reduces
    (:data:`FREEZING_CALLS`): the run reports ``capacity_binding == "source_fluid_freezing"`` and delivers less than
    it was asked, and the coldest liquid (the lower of ``T_bhe_f_in`` and ``T_bhe_f_out``) is the one the reduced
    duty holds at the limit."""
    with quiet():
        result = default(scope).analyze_steady(**FREEZING_CALLS[scope])
    assert running(result) and result["capacity_binding"] == "source_fluid_freezing", result
    assert result["Q_max [W]"] < abs(result["Q_request [W]"]), result
    return Computed(min(result["T_bhe_f_in [°C]"], result["T_bhe_f_out [°C]"]))


def freezing_margin(scope: str) -> float:
    """The coldest loop liquid of the run the freezing limit reduces (:func:`freezing_run`) less the freezing point of
    the default loop liquid [K]."""
    return Computed(freezing_run(scope) - default(scope).source_fluid.T_freeze_C)


#: One ton of refrigeration [W]: 12 000 Btu/h with the International Table Btu (1055.05585262 J).
TON_W = 12_000.0 * 1055.05585262 / 3600.0


def field_depth(scope: str, depth: float) -> None:
    """The default field's boreholes are ``depth`` deep for a small and a large capacity."""
    for capacity in (5_000.0, 60_000.0):
        model = build(scope, hp_capacity=capacity)
        assert model.H_b == depth, (capacity, model.H_b)


def warns_above(scope: str, **kwargs: Any) -> bool:
    """Whether the constructor warns that the rated source-side heat is above the field's load."""
    with warnings.catch_warnings(record=True) as caught, contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("always")
        MODELS[scope](**kwargs)
    return any("W/m" in str(w.message) and "above" in str(w.message) for w in caught)


def warning_share(given: dict[str, Any], length: float, load_at: tuple[str, str]) -> Callable[..., None]:
    """The warning for a field the caller describes (``given``, ``length`` [m] of borehole or coil) takes the rated
    source-side heat as ``share hp_capacity``: it is issued for a capacity whose heat at ``share`` is just above the
    page's load (``load_at``), and not for one just within it, by the share :func:`relative_gap` of the figure."""

    def rule(scope: str, share: float) -> None:
        load = page(scope, *load_at)
        capacity, rel = load * length / share, relative_gap(share)
        assert warns_above(scope, **given, hp_capacity=capacity * (1.0 + rel))
        assert not warns_above(scope, **given, hp_capacity=capacity * (1.0 - rel))

    return rule


def coil_design_load(scope: str, load: float) -> None:
    """The default coil keeps the rated source-side heat (the share of ``hp_capacity`` the page states) at most
    ``load`` [W/m]: at 60 kW, above the shortest coil, it is ``load``; at the default ``hp_capacity`` the shortest
    coil holds it below."""
    big = build(scope, hp_capacity=60_000.0)
    assert field_share(scope) * big.hp_capacity / big.H_b == pytest.approx(load, rel=1e-12), big.H_b
    small = default(scope)
    assert field_share(scope) * small.hp_capacity / small.H_b < load, small.H_b


def attr(name: str) -> Callable[[str], float]:
    return lambda scope: float(getattr(default(scope), name))


# ---------------------------------------------------------------------------
# The rows
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Bound:
    """Figures at the ``{}`` of ``template`` in ``arg`` of ``scope``, checked against the code.

    ``value(scope)`` gives the figures (one number or a tuple), and ``rule(scope, *figures)`` checks what the
    code does with them; a row has one or both. A rule receives each figure as a
    :class:`~tests._docs_figures.Shown`, the number with the text the page shows, and a rule that compares a
    figure at its digits takes them from that text (:func:`tests._docs_figures.shown`). ``result(scope)``, where
    a figure is a constant of the code and also what the model gives (a run, its rating state), is that outcome.
    Every value and result is rounded to
    the digits the page shows and compared exactly (:func:`tests._docs_figures.states`), those a solve, a run or
    a property call gives included: a figure stands for the values that round to it, so 54.45 is not "55". A
    computed one (a :class:`Computed` value or result, and the inversions of :func:`viscosity_at` and
    :func:`resistance_viscosity_at`) must also lie at least 0.1 of the figure's last digit away from a rounding
    boundary (:func:`tests._docs_figures.states_clear`), and is solved far finer than that (1e-6 of the last digit
    or finer); on the code as it is they lie at least 0.16 of it away, far beyond what differs between platforms.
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
    *each(
        NOT_GSHP,
        "T_dis_max",
        "{} for R32 and {} for every other refrigerant",
        value=discharge_defaults,
        rule=discharge_refused,
    ),
    Bound("GSHP", "T_dis_max", "{} for R32 and {} for every other refrigerant", discharge_defaults),
    *each(tuple(MODELS), "T_dis_max", "within [{}, {}]", rule=interval("T_dis_max")),
    *each(NOT_GSHP, "x_suction_min", "once the superheat is {} (wet", value=superheat_when_wet),
    *each(NOT_GSHP, "x_suction_min", "value, {} for every refrigerant", value=quality_default),
    Bound("GSHP", "x_suction_min", "{} for every refrigerant", quality_default),
    *each(NOT_GSHP, "x_suction_min", "{} limits the control to the superheat", rule=superheat_only),
    Bound("GSHP", "x_suction_min", "{} allows the superheat stage only", rule=superheat_only),
    *each(NOT_GSHP, "x_suction_min", "must lie in ({}, {}]", rule=interval("x_suction_min", open_low=True)),
    Bound("GSHP", "x_suction_min", "may use, in ({}, {}]", rule=interval("x_suction_min", open_low=True)),
    # --- compressor ---
    *each(
        ("ASHPB", "ASHP", "GSHPB", "WSHPB"),
        "rps_min",
        "(below {} when ``rps_max`` is None)",
        rule=search_ceiling,
    ),
    *each(NOT_GSHP, "rps_max", "then searched up to {}.", rule=search_bound),
    Bound("GSHP", "rps_max", "searched up to {}, after", rule=search_bound),
    *each(NOT_GSHP, "rps_max", "None: ``max({}, {} rps_rated)``", rule=rps_max_default),
    Bound("GSHP", "rps_max", "becomes ``max({}, {} * rps_rated)``", rule=rps_max_default),
    Bound("GSHP", "rps_rated", "(``[rps_min, {}]`` when", rule=search_bound),
    Bound("GSHP", "rps_min", "Require finite ``{} < rps_min < rps_max``", rule=above("rps_min")),
    Bound("GSHP", "PR_cycle_min", "Require ``{} <= PR_cycle_min < PR_cycle_max``", rule=at_least("PR_cycle_min")),
    *each(
        ("ASHPB", "ASHP", "GSHPB", "WSHPB"), "PR_cycle_min", "Must be at least {} and", rule=at_least("PR_cycle_min")
    ),
    *each(
        NOT_GSHP,
        "T_cond_max",
        CONDENSING_LIST,
        value=condensing_defaults(*CONDENSING_GROUPS),
        rule=condensing_enforced(CONDENSING_GROUPS),
    ),
    Bound(
        "GSHP",
        "T_cond_max",
        GSHP_CONDENSING_LIST,
        condensing_defaults(*GSHP_CONDENSING_GROUPS),
    ),
    *each(NOT_GSHP, "T_cond_max", "dew point at {} of the critical", rule=condensing_cap),
    Bound("GSHP", "T_cond_max", "dew point at {} times the critical", rule=condensing_cap),
    # --- rating conditions ---
    Bound(
        "ASHPB",
        "rated_condition",
        "(outdoor air at {} °C, water leaving the tank heat exchanger at {} °C)",
        result=rated_state_point,
        rule=charge_reference,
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
        result=rated_state_point,
    ),
    Bound(
        "ASHP",
        "rated_condition",
        "H1 (outdoor air at {} °C, indoor air at {} °C)",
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
        result=rated_state_point,
    ),
    Bound(
        "GSHP",
        "rated_condition",
        "point is liquid entering at {} °C and indoor air at {} °C)",
        result=lambda s: rated_state_point(s, "heating"),
    ),
    Bound(
        "GSHPB",
        "rated_condition",
        "(loop liquid entering the ground-loop evaporator at {} °C at ``ground_flow_ref_lpm``, water leaving the tank "
        "heat exchanger at {} °C)",
        result=rated_state_point,
    ),
    Bound(
        "WSHPB",
        "rated_condition",
        "(loop liquid entering the evaporator at {} °C, water leaving the tank heat exchanger at {} °C)",
        result=rated_state_point,
    ),
    # --- rating labels (EN 14511: the source's letter and temperature, then the leaving water's): the standard's
    # temperatures, and those of the state the model is rated at ---
    *[
        Bound(scope, arg, template, result=lambda s: rated_state_point(s, "heating"))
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
    *each(("ASHPB", "ASHP"), "outdoor_wet_coil", "frozen below {} °C", value=highest_frozen),
    Bound("ASHP", "outdoor_wet_coil", "and {} with ``defrost`` off", rule=default_humidity),
    *each(("ASHPB", "ASHP"), "defrost", "(frost at and below {} °C outdoor air)", rule=defrost_limit),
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
        value=boiling_limit,
        result=boiling_cutout,
        rule=cutout_holds,
    ),
    *each(BOILERS, "min_on_time_s", "{}: no minimum.", rule=no_minimum_run),
    *each(BOILERS, "min_off_time_s", "{}: no minimum.", rule=no_minimum_rest),
    *each(BOILERS, "min_off_time_s", "a value of {}, or one too small to count", rule=holds_at_cutout),
    Bound(
        "GSHPB",
        "tank_model",
        "Courant number of at most {})",
        lambda s: build(s, tank_model="stratified")._tank.max_courant,
        rule=courant_held,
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
    *each((*GROUND, "WSHPB"), "source_fluid", "CoolProp gives at {} °C;", rule=coolprop_properties),
    *each(
        GROUND,
        "source_fluid",
        "which freezes at {} °C.",
        value=lambda s: Computed(default(s).source_fluid.T_freeze_C),
    ),
    *each(
        (*GROUND, "WSHPB"),
        "source_fluid",
        "freezing point plus {} K",
        value=lambda s: Computed(default(s).source_fluid.limit_C - default(s).source_fluid.T_freeze_C),
        result=freezing_margin,
    ),
    Bound(
        "WSHPB",
        "source_fluid",
        "{} °C for water,",
        lambda s: build(s, source_fluid="water").source_fluid.limit_C,
        result=lambda s: freezing_run(s) if default(s).source_fluid.name == "water" else None,
    ),
    Bound("WSHPB", "source_fluid", "its viscosity at {} °C enters", rule=viscosity_in_resistance_and_check),
    *each(GROUND, "ground_flow_ref_lpm", "temperature by {} K.", value=design_dT),
    Bound("WSHPB", "dV_b_f_lpm", "temperature by {} K (", design_dT),
    Bound(
        "WSHPB",
        "dV_b_f_lpm",
        "({} L/min per kW of water)",
        lambda s: Computed(default(s).dV_b_f_m3s * 60_000.0 / (default(s).hp_capacity / 1000.0)),
    ),
    *each(GROUND, "ground_flow_ref_lpm", "(Reynolds number below {},", rule=laminar_warning),
    Bound("WSHPB", "dV_b_f_lpm", "(Reynolds number below {},", rule=laminar_warning),
    *each(GROUND, "ground_flow_ref_lpm", "``source_fluid`` at {} °C", rule=viscosity_at),
    Bound("WSHPB", "dV_b_f_lpm", "``source_fluid`` at {} °C", rule=viscosity_at),
    *each((*GROUND, "WSHPB"), "R_b", "its viscosity at {} °C", rule=resistance_viscosity_at),
    *each(
        (*GROUND, "WSHPB"),
        "E_pmp",
        "{} W per ton",
        value=lambda s: default(s).E_pmp * TON_W / default(s).hp_capacity,
        rule=pump_in_total,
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
    Bound("GSHP", "N_1", "one of {} m boreholes", rule=field_depth),
    Bound("GSHP", "N_1", "within {} W/m;", rule=design_load_rule),
    Bound(
        "GSHP",
        "N_1",
        "caller above {} W/m",
        rule=field_warning(lambda s, load: dict(N_1=1, N_2=1, hp_capacity=capacity_for(s, load, 100.0))),
    ),
    Bound("GSHP", "N_2", "None: {} when", lambda s: build(s, N_1=2).N_2),
    Bound("GSHP", "H_b", "None is {} m.", lambda s: one([default(s).H_b, build(s, N_1=2).H_b])),
    Bound("GSHPB", "N_1", "field of {} m boreholes", rule=field_depth),
    Bound("GSHPB", "N_1", "within {} W/m;", rule=design_load_rule),
    Bound("GSHPB", "N_1", "otherwise {}.", lambda s: one([build(s, N_2=2).N_1, build(s, H_b=150.0).N_1])),
    Bound(
        "GSHPB",
        "N_1",
        "more than {} W/m",
        rule=field_warning(lambda s, load: dict(N_1=1, hp_capacity=capacity_for(s, load, 200.0))),
    ),
    Bound("GSHPB", "H_b", "None: {} m,", lambda s: one([default(s).H_b, build(s, N_2=2).H_b])),
    *each(("WSHPB",), "N_1", "None: {}.", value=attr("N_1")),
    *each(("WSHPB",), "N_2", "None: {}.", value=attr("N_2")),
    Bound(
        "WSHPB",
        "H_b",
        "heat is at most {} W/m,",
        rule=coil_design_load,
    ),
    Bound(
        "WSHPB", "H_b", "and {} otherwise", lambda s: one([default(s).H_b, build(s, hp_capacity=20_000.0, N_1=2).H_b])
    ),
    Bound(
        "WSHPB",
        "H_b",
        "above {} W per metre",
        rule=field_warning(lambda s, load: dict(H_b=100.0, hp_capacity=capacity_for(s, load, 100.0))),
    ),
    Bound("WSHPB", "v_river", "at about {} °C", river_temperature),
    *each(GROUND, "t_max_s", "Above {} s the", rule=grid_depends_above),
    Bound("WSHPB", "T0", "within [{}, {}].", rule=interval("T0")),
    # --- what a model stores for an argument without effect left at None ---
    *each(BOILERS, "dV_mix_w_out_max", "None: the model stores {}.", value=attr("dV_mix_w_out_max")),
    *each(("GSHPB", "WSHPB"), "T0", "None: the model stores {} °C.", value=lambda s: default(s).T0_K - 273.15),
    Bound("GSHP", "dt_s", "None: the model stores {} s.", attr("dt_s")),
    *(
        Bound("WSHPB", name, "None: the model stores {}.", attr(name))
        for name in ("B", "D_b", "r_b", "k_s", "c_s", "rho_s")
    ),
    # --- formulas in inline code ---
    *each(BOILERS, "UA_tank_hx", "``K_tank_hx = C_w ({} - exp(-UA_tank_hx / C_w))``", rule=tank_hx_conductance),
    *each(BOILERS, "r0", "``pi r0^{} H``", rule=tank_volume),
    *each(BOILERS, "hp_on_schedule", "``{} <= start_hour <= end_hour <= {}``", rule=schedule_hours),
    *each(BOILERS, "hp_on_schedule", "None: ``[({}, {})]``", value=default_window, rule=always_scheduled),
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
        rule=face_velocity("A_cross", "ou"),
    ),
    Bound(
        "ASHP",
        "A_cross_ou",
        "None: ``dV_ou_fan_a_rated / ({} m/s)``.",
        lambda s: attr("dV_ou_fan_a_rated")(s) / attr("A_cross_ou")(s),
        rule=face_velocity("A_cross_ou", "ou"),
    ),
    *each(
        ("ASHP", "GSHP"),
        "A_cross_iu",
        "None: ``dV_iu_fan_a_rated / {}``.",
        value=lambda s: attr("dV_iu_fan_a_rated")(s) / attr("A_cross_iu")(s),
        rule=face_velocity("A_cross_iu", "iu"),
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
        rule=leaving_approach(
            "outdoor_coil|fin_tube|condensing",
            "UA_ou_rated",
            air_rate("dV_ou_fan_a_rated", ("UA_ou_rated", "rate of air at {} °C (the outdoor")),
            nameplate_duty("outdoor_coil|fin_tube|condensing"),
        ),
    ),
    Bound(
        "GSHP",
        "UA_ground_rated",
        "``C * ln({} + Q / (C * dT_out))``",
        rule=leaving_approach(
            "liquid_source_hx|water_to_air|coaxial|condensing",
            "UA_ground_rated",
            lambda s, model: liquid_rate(model),
            nameplate_duty("liquid_source_hx|water_to_air|coaxial|condensing"),
        ),
    ),
    Bound(
        "GSHP",
        "UA_iu_rated",
        "``C * ln({} + Q / (C * dT_out))``",
        rule=leaving_approach(
            "indoor_coil|water_to_air|fin_tube|condensing",
            "UA_iu_rated",
            air_rate("dV_iu_fan_a_rated", ("UA_iu_rated", "rate of air at {} °C at")),
            lambda s, model: model.hp_capacity,
        ),
    ),
    Bound(
        "GSHPB",
        "UA_ground",
        "``C ln({} + Q / (C dT_out))``",
        rule=leaving_approach(
            tmhp._source_boiler.SOURCE_HX_STRATUM,
            "UA_ground",
            lambda s, model: liquid_rate(model),
            nameplate_duty(tmhp._source_boiler.SOURCE_HX_STRATUM),
        ),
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
    Bound("GSHP", "N_1", "source-side heat ``{} * hp_capacity`` within", rule=design_share_rule),
    Bound("GSHPB", "N_1", "source-side heat ``{} hp_capacity`` within", rule=design_share_rule),
    Bound("GSHPB", "hp_capacity", "source-side heat ``{} hp_capacity`` those", rule=capacity_share_rule),
    Bound(
        "WSHPB",
        "H_b",
        "source-side heat ``{} hp_capacity`` is above",
        rule=warning_share(dict(H_b=100.0), 100.0, ("H_b", "above {} W per metre")),
    ),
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
    """Without circulating water the tank heat exchanger carries ``UA_tank_hx`` itself per kelvin, against the tank
    temperature: in a run (the tank heat over the condenser's approach to the tank), and in the rating, where the
    coil works against a tank at the rated leaving-water temperature of the default model
    (:func:`rated_state_point`): the rating condenses ``hp_capacity / UA_tank_hx`` above it."""
    model = taken(scope, m_dot_w_rated=flow, UA_tank_hx=1000.0)
    assert model.K_tank_hx == 1000.0
    assert default(scope).K_tank_hx < default(scope).UA_tank_hx  # with circulating water it carries less
    result = steady(scope, model)
    assert running(result) and abs(result["tank_hx_residual [W]"]) < 1e-6, result
    assert result["Q_ref_tank [W]"] / result["dT_ref_tank [K]"] == pytest.approx(1000.0, rel=1e-9), result
    tank = model.reference_state.T_cond_sat_C - model.hp_capacity / 1000.0
    assert tank == pytest.approx(rated_state_point(scope)[1], abs=1e-6), tank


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
MEASURED = (
    "the displacement of the compressor whose measured points the default maps were fitted to, a provenance the code "
    "does not hold: no constructor argument, attribute or run depends on it"
)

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
    *exempt(("ASHPB", "ASHP", "GSHPB", "WSHPB"), "compressor_scale", "one measured {} cm³ R290", MEASURED),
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


def pump_coefficients(which: int) -> Callable[..., None]:
    """The constructor takes a ``pump_map`` with the stated number of coefficients of one kind (``which`` 0: head,
    1: input power) and refuses one with one fewer or one more, the other kind having as many as the maps of
    :func:`pump_map_run` (:data:`HEAD_COEFFICIENTS`, :data:`POWER_COEFFICIENTS`). The count is a whole number
    (:func:`whole`: "half" is not truncated to none)."""

    def counts(n: int) -> tuple[int, int]:
        return (n, len(POWER_COEFFICIENTS)) if which == 0 else (len(HEAD_COEFFICIENTS), n)

    def rule(scope: str, n: float) -> None:
        count = whole(n)
        build(scope, pump_map=pump_parameters(*counts(count)))
        for wrong in (count - 1, count + 1):
            rejects(scope, "coefficients", pump_map=pump_parameters(*counts(wrong)))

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
    """There are ``n`` field arguments, and a field any one of them describes warns above the load the page states
    for a field the caller describes."""
    assert len(FIELD_ARGS) == n
    given = dict(N_1=1, N_2=1, H_b=200.0)
    limit = page(scope, "N_1", "more than {} W/m")
    for name in FIELD_ARGS:
        field_warning(lambda s, load, name=name: {name: given[name], "hp_capacity": capacity_for(s, load, 200.0)})(
            scope, limit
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


@functools.cache
def utube_inputs(scope: str) -> tuple[Any, tuple[Any, ...]]:
    """The default model and the inputs of its cross-section other than the legs: the pipe radii, the borehole,
    the conductivities and the liquid-to-pipe resistance its constructor hands pygfunction's ``SingleUTube`` (one
    call), as recorded there."""
    import pygfunction

    original = pygfunction.pipes.SingleUTube
    found: list[tuple[Any, ...]] = []

    def spy(pos: list[tuple[float, float]], *args: Any, **kwargs: Any) -> Any:
        assert not kwargs, kwargs
        found.append(args)
        return original(pos, *args)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pygfunction.pipes, "SingleUTube", spy)
        model = build(scope)
    return model, one_value(found)


def legs_at(radius: float, n: float) -> list[tuple[float, float]]:
    """The centres of ``n`` legs evenly round the axis at ``radius`` [m], the first on the negative x side (two legs:
    at ``-radius`` and ``+radius`` on the x axis)."""
    count = whole(n)
    if count == 2:
        return [(-radius, 0.0), (radius, 0.0)]
    angles = [math.pi + 2.0 * math.pi * k / count for k in range(count)]
    return [(radius * math.cos(a), radius * math.sin(a)) for a in angles]


def resistance_with_legs(scope: str, legs: list[tuple[float, float]], R_fp: float | None = None) -> float:
    """The ``R_b`` [m K/W] of the default model's cross-section (:func:`utube_inputs`) with the legs at ``legs``, and
    with the liquid-to-pipe resistance ``R_fp`` [m K/W] if one is given (None: the one the constructor hands
    pygfunction).

    The ground models' ``R_b`` is the effective resistance of the borehole's whole depth ``H_b`` at the flow per
    borehole at ``ground_flow_ref_lpm``, for a uniform wall temperature (the default ``boundary_condition``,
    ``R_b eta coth(eta)``: pygfunction's ``effective_borehole_thermal_resistance``); the coil's is the local
    resistance of the cross-section. Two legs are one U-tube (``SingleUTube``), more are U-tubes in parallel
    (``MultipleUTube``).
    """
    import pygfunction

    model, (r_in, r_out, borehole, k_s, k_g, R_fp_given) = utube_inputs(scope)
    R_fp = R_fp_given if R_fp is None else R_fp
    if scope != "WSHPB":
        assert signature_default(scope, "boundary_condition") == "uniform_temperature"
        borehole = pygfunction.boreholes.Borehole(H=model.H_b, D=0.0, r_b=borehole.r_b, x=0.0, y=0.0)
    args = (r_in, r_out, borehole, k_s, k_g, R_fp)
    if len(legs) == 2:
        pipe = pygfunction.pipes.SingleUTube(legs, *args)
    else:
        assert len(legs) % 2 == 0, legs
        pipe = pygfunction.pipes.MultipleUTube(legs, *args, nPipes=len(legs) // 2, config="parallel")
    if scope == "WSHPB":
        return float(pipe.local_borehole_thermal_resistance())
    fluid = model.source_fluid
    flow = model.dV_b_f_m3s * fluid.rho / (model.N_1 * model.N_2)
    return float(pipe.effective_borehole_thermal_resistance(flow, fluid.cp))


def resistance_of_legs(scope: str, legs: list[tuple[float, float]]) -> None:
    """The default model's computed ``R_b`` is that of its cross-section with the legs at ``legs``
    (:func:`resistance_with_legs`). Legs 10 % farther out give another one (3 % lower for a borehole, 2e-7 lower for
    the coil, whose surroundings conduct almost perfectly), so the comparison is far finer than that."""
    model = utube_inputs(scope)[0]
    stated = resistance_with_legs(scope, legs)
    assert model.R_b == pytest.approx(stated, rel=1e-10), (model.R_b, stated)
    farther = resistance_with_legs(scope, [(1.1 * x, 1.1 * y) for x, y in legs])
    assert model.R_b != pytest.approx(farther, rel=1e-8), (model.R_b, farther)


def leg_count(scope: str, n: float) -> None:
    """The computed ``R_b`` is that of a U-tube with ``n`` legs, at ``+D_s`` and ``-D_s``."""
    resistance_of_legs(scope, legs_at(signature_default(scope, "D_s"), n))


def shank_spacing(scope: str, share: float, n: float) -> None:
    """``D_s`` is ``share`` of the distance between the centres of the ``n`` legs, on either side of the axis: the
    computed ``R_b`` is that of legs ``D_s / share`` apart, centred on the axis."""
    assert whole(n) == 2, n
    resistance_of_legs(scope, legs_at(signature_default(scope, "D_s") / share / 2.0, n))


def u_tubes(scope: str, n: float) -> None:
    """The computed ``R_b`` is that of ``n`` U-tube(s) in the borehole: ``2 n`` legs at ``D_s`` from the axis."""
    resistance_of_legs(scope, legs_at(signature_default(scope, "D_s"), 2 * n))


def model_module(scope: str) -> Any:
    return sys.modules[MODELS[scope].__module__]


def lumped_tank_nodes(scope: str, n: float) -> None:
    """The lumped tank is ``n`` fully mixed node(s): no multi-node tank is built, each step of a dynamic run solves
    the energy balance for ``n`` tank temperature(s) holding the heat capacity of the whole tank, and the run reports
    ``n`` temperature(s) of the tank water (``T_tank_w [°C]``, where a multi-node tank also reports its top and
    bottom)."""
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
        frame = model.analyze_dynamic(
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
        assert capacity == pytest.approx(WATER_RHO * WATER_CP * model.V_tank_full, rel=1e-12)
    water = ("T_tank_w [°C]", "T_tank_w_top [°C]", "T_tank_w_bottom [°C]")
    reported = [column for column in water if column in frame.columns]
    assert len(reported) == n and frame[reported].notna().all().all(), reported


def coils_at_whole_flow(scope: str, n: float) -> None:
    """The source heat of a coil of six parallel pipes is that of ``n`` coil(s) of length ``H_b`` with ``R_b`` at the
    whole loop flow ``m``: in a steady run of a model with ``N_1=2, N_2=3``, ``Q = n eps m c_p (T_water - T_in)``,
    ``eps = 1 - exp(-H_b / (R_b m c_p))`` (:func:`coil_heat`)."""
    model = build(scope, N_1=2, N_2=3)
    assert model.N_1 * model.N_2 == 6
    coil_heat(model, n, 1.0)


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
    assert set(seen) == {"cooling", "heating"} and len(seen) == n_modes, seen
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


#: The borehole wall temperature [°C] the runs of :func:`rb_at_every_flow` are given.
WALL_C = 15.0


def field_outlet(model: Any, result: dict[str, Any], R_b: float) -> float:
    """The temperature [°C] at which the loop liquid of a run given the wall :data:`WALL_C` leaves the field with the
    resistance ``R_b``: the mean liquid temperature ``T_wall - q R_b`` (``q`` the field's heat per metre of borehole)
    plus half the liquid's warming ``Q / (m c_p)``, ``m`` the run's flow. The closure takes the properties of water
    whatever ``source_fluid`` is, as that entry states ("the loop-temperature closure of the coupled ground-flow
    solver ... use the properties of water")."""
    Q = result["Q_bhe [W]"]
    q = Q / (model.n_boreholes * model.H_b)
    m = result["ground_flow [m3/s]"] * WATER_RHO
    return WALL_C - q * R_b + Q / (2.0 * m * WATER_CP)


def rb_at_every_flow(scope: str, n: float) -> None:
    """With ``variable_Rb`` False runs at the least, the reference and the most loop flow (``ground_flow_min_lpm``,
    ``ground_flow_ref_lpm``, ``ground_flow_max_lpm``) report ``n`` value(s) of ``R_b*`` (``R_b_eff [mK/W]``), the
    model's ``R_b``; with True each of these flows reports its own. Each run's loop liquid leaves the field at the
    temperature that resistance gives (:func:`field_outlet`)."""
    for variable in (False, True):
        model = build(scope, variable_Rb=variable)
        flows = [getattr(model, f"ground_flow_{end}_lpm") for end in ("min", "ref", "max")]
        assert len(set(flows)) == len(flows) == 3, flows
        values = set()
        for flow in flows:
            with quiet():
                result = model.analyze_steady(**CALLS[scope], ground_flow_lpm=flow, T_bhe_wall=WALL_C)
            assert running(result) and result["ground_flow [m3/s]"] == pytest.approx(flow / 60_000.0), result
            R_b = model.R_b if not variable else result["R_b_eff [mK/W]"]
            outlet = field_outlet(model, result, R_b)
            assert result["T_bhe_f_out [°C]"] == pytest.approx(outlet, abs=1e-5), (flow, outlet)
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
    """The field the g-function is computed for has the spacing ``B`` along ``n`` sides: the field g-function a model
    with 2 by 3 boreholes and ``B`` = 7 m holds (on the times of its grid, in m K/W) is pygfunction's for a rectangle
    of those boreholes 7 m apart along each side (``B_1 = B_2 = 7``), at a uniform borehole-wall temperature, with
    the model's depth, buried depth, radius and ground properties. With one side 10 % wider it differs by 2 %."""
    import pygfunction

    model = build(scope, N_1=2, N_2=3, B=7.0)
    grid = model._gfunc_interp.field
    times, held = grid.x[1:], grid.y[1:]
    sides = (7.0,) * whole(n)
    assert len(sides) == 2, sides

    def gfunction(B_1: float, B_2: float) -> np.ndarray:
        field = pygfunction.borefield.Borefield.rectangle_field(
            N_1=2, N_2=3, B_1=B_1, B_2=B_2, H=model.H_b, D=model.D_b, r_b=model.r_b
        )
        g = pygfunction.gfunction.gFunction(field, model.alp_s, time=times, boundary_condition="UBWT").gFunc
        return np.asarray(g) / (2.0 * math.pi * model.k_s)

    assert held == pytest.approx(gfunction(*sides), rel=1e-10)
    assert held != pytest.approx(gfunction(sides[0], 1.1 * sides[1]), rel=1e-3)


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
        row.rule(row.scope, *(Shown(cell) for cell in cells))
    for how in (row.value, row.result):
        if how is None:
            continue
        expected = how(row.scope)
        assert expected is not None, what
        numbers = expected if isinstance(expected, tuple) else (expected,)
        assert len(numbers) == len(cells), what
        for cell, number in zip(cells, numbers, strict=True):
            (states_clear if isinstance(number, Computed) else states)(cell, float(number), what)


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


@pytest.mark.parametrize("scope", ["ASHPB", "GSHPB", "WSHPB"])
def test_reduce_duty_lowers_to_the_stop_temperature_where_no_smaller_duty_is_found(scope: str) -> None:
    """``condensing_limit_control``: with ``"reduce_duty"`` the upper set point goes to the tank temperature of
    ``"stop"`` where the search finds no continuous duty below ``hp_capacity`` there (a pressure-ratio cap of 2.5
    refuses them), and above it where it finds one (the default cap)."""
    assert "where the search finds no continuous duty below ``hp_capacity``" in text(scope, "condensing_limit_control")
    assert 'at the tank temperature of ``"stop"``, to that temperature' in text(scope, "condensing_limit_control")
    asked = dict(T_tank_w_upper_bound=78.0, T_tank_w_lower_bound=45.0)
    with quiet():
        capped = {
            c: build(scope, condensing_limit_control=c, PR_cycle_max=2.5, **asked) for c in ("reduce_duty", "stop")
        }
        free = {c: build(scope, condensing_limit_control=c, **asked) for c in ("reduce_duty", "stop")}
    assert capped["stop"].T_tank_w_upper_bound < 78.0
    assert capped["reduce_duty"].T_tank_w_upper_bound == capped["stop"].T_tank_w_upper_bound
    assert free["reduce_duty"].T_tank_w_upper_bound > free["stop"].T_tank_w_upper_bound + 1.0


def test_wshpb_steady_reports_its_own_source_and_the_constructor_ts() -> None:
    """``Ts``: ``analyze_steady`` takes the loop temperature from its own ``T_source``, reported as
    ``T_bhe_f_out [°C]``, and its ``Ts [°C]`` is the constructor's ``Ts``."""
    assert "(reported as ``T_bhe_f_out [°C]``); its ``Ts [°C]`` is this argument" in text("WSHPB", "Ts")
    with quiet():
        result = build("WSHPB", Ts=16.0).analyze_steady(45.0, 10.0, 6000.0)
    assert running(result), result
    assert result["Ts [°C]"] == 16.0
    assert result["T_bhe_f_out [°C]"] == pytest.approx(10.0, abs=1e-9)
