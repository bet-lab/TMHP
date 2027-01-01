"""Reduced-duty charging as the default of the boilers (#227).

A boiler built without ``condensing_limit_control`` charges on past the nameplate cut-out at the
duty the condensing limit leaves (``"reduce_duty"``); the multi-node tanks of the ground-source
boiler, which that does not cover, stop there (``"stop"``). Three things came with the default:

- a step asks for its duty line only when the tank gets to where the limit can be
  (``resolve_step_operation(knee_min_C=...)``). On a frosting air-source unit the line costs
  cycles, and asked for in every step it took most of the time of a long run;
- the knee of a frosting unit's line and the frost of the cycle there are solved together, from
  the coldest the knee can be. After two passes from the frost-free knee it could be 0.01 K too
  hot, the cycle at it 0.1 % short of the line, and the outdoor state withheld for that;
- the stop is found where the discharge limit acts on the stretch. The search for it left the
  stretch withheld where the smallest duty rises with the tank as fast as the limit's duty falls,
  or where the discharge limit refuses the limit's own duty and still allows a smaller one.

The charge itself, and the rule that withholds it, are in ``tests/test_reduced_duty_charge.py``.
"""

from __future__ import annotations

import math
import random
from types import SimpleNamespace

import numpy as np
import pytest

import tmhp
import tmhp.air_source_heat_pump_boiler as ashpb
from tmhp.compressor_envelope import (
    BINDING_CONDENSING,
    BINDING_DISCHARGE,
    BINDING_PRESSURE_RATIO,
    DISCHARGE_TEMP_ABOVE_MAX,
    PR_ABOVE_MAX,
    WITHHELD_NO_SMALLER_DUTY,
    condensing_stretch,
    condensing_tank_cutout,
    condensing_tank_reach,
    smallest_continuous_duty,
    smallest_duty_on_condensing_limit,
)
from tmhp.defrost import DefrostModel, FrostCondition
from tmhp.dynamic_context import DUTY_MATCH_RTOL, DutyLimit, resolve_step_operation, simulate_thermostat_step
from tmhp.subsystems import PhotovoltaicSystem, SolarThermalCollector

from .test_reduced_duty_charge import LIMIT, Q_ON, REDUCE_ONLY, C, _quiet, _resolve, _same_cell, _same_step

# ---------------------------------------------------------------------------
# which control a boiler takes
# ---------------------------------------------------------------------------

#: A short ground response table: these tests run hours, not years.
GROUND = dict(dt_s=600.0, t_max_s=86400.0)
BOILERS = {
    "ASHPB": (tmhp.AirSourceHeatPumpBoiler, dict),
    "ASHPB_PV_ESS": (tmhp.ASHPB_PV_ESS, lambda: dict(pv=PhotovoltaicSystem())),
    "ASHPB_STC_preheat": (tmhp.ASHPB_STC_preheat, lambda: dict(stc=SolarThermalCollector())),
    "ASHPB_STC_tank": (tmhp.ASHPB_STC_tank, lambda: dict(stc=SolarThermalCollector())),
    "WSHPB": (tmhp.WaterSourceHeatPumpBoiler, dict),
    "GSHPB": (tmhp.GroundSourceHeatPumpBoiler, lambda: dict(GROUND)),
    "GSHPB_STC_ground": (tmhp.GSHPB_STC_ground, lambda: dict(GROUND, stc=SolarThermalCollector())),
    "GSHPB_STC_tank": (tmhp.GSHPB_STC_tank, lambda: dict(GROUND, stc=SolarThermalCollector())),
    "GSHPB_STC_routed": (tmhp.GSHPB_STC_routed, lambda: dict(GROUND, stc=SolarThermalCollector())),
}


@pytest.mark.parametrize("name", list(BOILERS))
def test_a_boiler_reduces_its_duty_unless_asked_to_stop(name):
    cls, arguments = BOILERS[name]
    assert _quiet(cls, **arguments()).condensing_limit_control == "reduce_duty"
    assert _quiet(cls, **arguments(), condensing_limit_control="stop").condensing_limit_control == "stop"


@pytest.mark.parametrize("tank_model", ["stratified", "hybrid"])
def test_the_multi_node_tanks_stop_by_default_and_refuse_the_reduced_duty(tank_model):
    """Reduced-duty charging follows a one-node tank: a coil in a layered one meets the limit at its own node."""
    model = _quiet(tmhp.GroundSourceHeatPumpBoiler, tank_model=tank_model, **GROUND)
    assert model.condensing_limit_control == "stop"
    with pytest.raises(ValueError, match="condensing_limit_control"):
        tmhp.GroundSourceHeatPumpBoiler(tank_model=tank_model, condensing_limit_control="reduce_duty", **GROUND)


def _day(model, dt=600.0, hours=24, T0=-1.0, T_init=60.0):
    """A day from midnight with a morning and an evening draw, the outdoor air within 5 K of ``T0`` (coldest at 3 h)."""
    n = int(hours * 3600 / dt)
    t_h = (np.arange(n) + 0.5) * dt / 3600.0
    draw = 8.0 / 60000.0 * (np.exp(-0.5 * ((t_h - 7.0) / 0.5) ** 2) + np.exp(-0.5 * ((t_h - 20.0) / 0.7) ** 2))
    outdoor = T0 - 5.0 * np.cos(2.0 * np.pi * (t_h - 3.0) / 24.0)
    return _quiet(model.analyze_dynamic, n * dt, dt, T_init, draw, outdoor)


def _assert_same_columns(df, reference):
    """Every column of ``reference`` in ``df`` with the same values, to the last digit."""
    assert len(df) == len(reference)
    for column in reference.columns:
        differing = [
            i for i, (a, b) in enumerate(zip(df[column], reference[column], strict=True)) if not _same_cell(a, b)
        ]
        assert not differing, (column, differing[:3])


@pytest.mark.parametrize("name", ["ASHPB", "WSHPB", "GSHPB"])
def test_the_default_machines_run_as_with_the_stop(name):
    """R290, set points up to 65 degC: below the nameplate cut-out (67.99 degC), so nothing is charged on the limit.

    The default changes no number of a default machine, only the two columns that say how much was.
    No duty line is asked for either (a frosting outdoor coil's costs cycles): the knee is never
    below ``_coldest_knee``, and the tank does not get there.
    """
    cls, arguments = BOILERS[name]
    model = _quiet(cls, **arguments())
    stop = _quiet(cls, **arguments(), condensing_limit_control="stop")
    assert (model.T_tank_w_lower_bound, model.T_tank_w_upper_bound) == (
        stop.T_tank_w_lower_bound,
        stop.T_tank_w_upper_bound,
    )
    assert model.T_tank_w_upper_bound < condensing_tank_cutout(model)
    asked = []
    if name == "ASHPB":
        inner = model._duty_line
        model._duty_line = lambda ctx: (asked.append(ctx.n), inner(ctx))[1]
    df, reference = _day(model), _day(stop)
    assert set(df.columns) - set(reference.columns) == REDUCE_ONLY
    assert (df["reduced_duty_fraction [-]"] == 0.0).all() and df["reduced_duty_withheld"].isna().all()
    _assert_same_columns(df, reference)
    assert df["hp_is_on"].any() and not df["hp_is_on"].all()
    assert not asked


# ---------------------------------------------------------------------------
# the duty line is asked for where a step gets to it
# ---------------------------------------------------------------------------


def _random_step(rng):
    """Arguments of one thermostat step around a cut-out: every kind of start, timer and free heat."""
    T_limit = rng.uniform(56.0, 62.0)
    lower = T_limit - rng.choice([0.5, 2.0, 5.0, 8.0])
    upper = lower + rng.choice([0.3, 2.0, 5.0, 10.0])
    loss, drift = rng.choice([0.0, -300.0, -1_500.0, -6_000.0, -14_000.0, 3_000.0]), rng.choice([0.0, -40.0])
    running = rng.random() < 0.4
    return dict(
        T_start_C=rng.uniform(lower - 1.0, max(upper, T_limit) + 1.0),
        call_start=running or rng.random() < 0.7,
        running_prev=running,
        phase_age_s=rng.choice([30.0, 400.0, 5_000.0]),
        scheduled=rng.random() < 0.9,
        T_lower=lower,
        T_upper=upper,
        dt=rng.choice([60.0, 600.0, 3600.0]),
        C=C,
        free_heat=((50.0, loss - 50.0 * drift), (70.0, loss - 70.0 * drift)),
        Q_on=Q_ON,
        min_on_time_s=rng.choice([0.0, 0.0, 900.0]),
        min_off_time_s=rng.choice([0.0, 0.0, 600.0]),
        T_limit_C=T_limit,
    )


def test_a_run_that_has_not_met_the_cut_out_is_the_run_of_any_higher_one():
    """``InStepRun.limit_met``: ``False`` says the cut-out had no part in the step, exactly."""
    rng = random.Random(227)
    counts = {True: 0, False: 0}
    moved = 0
    for _ in range(4000):
        step = _random_step(rng)
        run = simulate_thermostat_step(**step)
        counts[run.limit_met] += 1
        higher = [simulate_thermostat_step(**{**step, "T_limit_C": step["T_limit_C"] + d}) for d in (1e-3, 0.7, 30.0)]
        if run.limit_met:
            moved += any(other != run for other in higher)
            continue
        assert not run.limit_stop
        for other in higher:
            assert other == run and not other.limit_met, step
    # Both happen often, and most of the runs that did meet the cut-out depend on where it is.
    assert min(counts.values()) > 500 and moved > 0.6 * counts[True]


@pytest.mark.parametrize("knee_min_C", [-math.inf, 54.0, 56.5, 59.0, 59.95, LIMIT.knee_C(Q_ON)])
@pytest.mark.parametrize(
    "kw",
    [
        dict(),
        dict(T_upper=59.0),
        dict(T_upper=59.5, dt=600.0),
        dict(T_upper=66.0),
        dict(T_start=60.5, T_upper=63.0, dt=600.0),
        dict(T_start=55.2, T_upper=63.0, dt=60.0),
        dict(T_start=58.99, T_upper=63.0, dt=60.0),
        dict(T_start=58.0, T_upper=63.0, dt=600.0, q_cycle=4_000.0),
        dict(T_start=56.0, T_upper=58.0, min_on_time_s=1800.0),
        dict(floor=None),
        dict(on_limit_runs=False),
        dict(T_start=57.0, call_start=False, T_upper=63.0),
        dict(T_start=62.0, call_start=False, T_upper=61.0),
    ],
    ids=str,
)
def test_a_line_asked_for_later_gives_the_same_step(kw, knee_min_C):
    """The duty line as a function and the coldest its knee can be, against the line given at once."""
    given, given_row, given_calls = _resolve(**kw)
    asked = []

    def line():
        asked.append(1)
        return (LIMIT.T_zero_C, LIMIT.K)

    run, row, calls = _resolve(**kw, duty_line=line, knee_min_C=knee_min_C)
    _same_step((run, row), (given, given_row))
    assert run.limit_stop_C == given.limit_stop_C and run.reduced_withheld == given.reduced_withheld
    assert len(asked) <= 1
    # The cycles are those of the step, no more.
    assert {k: calls.get(k) for k in ("full", "limit", "floor")} == {
        k: given_calls.get(k) for k in ("full", "limit", "floor")
    }
    if given.reduced_fraction > 0.0 or given.reduced_withheld:
        assert asked  # a step on the limit cannot do without the line


def test_the_line_is_asked_for_only_when_the_tank_can_be_at_the_limit():
    asked = []

    def line():
        asked.append(1)
        return (LIMIT.T_zero_C, LIMIT.K)

    # 56 to 58 degC under a knee at 60 degC: not at 59 degC and above, the coldest the knee can be.
    _resolve(T_upper=58.0, duty_line=line, knee_min_C=59.0)
    assert not asked
    # Without that bound the line is asked for in every step, and once when the run gets past it.
    _resolve(T_upper=58.0, duty_line=line)
    _resolve(T_upper=59.5, duty_line=line, knee_min_C=59.0)
    assert len(asked) == 2
    # A knee that can be at the thermostat's lower bound: a called tank is at it, nothing is put off.
    _resolve(T_upper=58.0, duty_line=line, knee_min_C=55.0)
    assert len(asked) == 3


# ---------------------------------------------------------------------------
# the knee of a frosting unit's duty line
# ---------------------------------------------------------------------------

#: 15 kW air-to-water units with set points past their nameplate cut-out: refrigerant -> set points, a tank at which
#: every outdoor state below is on the limit's side of the knee.
UNITS = {"R32": ((60.0, 62.0), 57.99), "R290": ((70.0, 72.0), 67.99), "R410A": ((60.0, 62.0), 57.99)}


@pytest.fixture(scope="module")
def units():
    built = {}

    def unit(ref):
        if ref not in built:
            (low, high), _ = UNITS[ref]
            built[ref] = _quiet(
                tmhp.AirSourceHeatPumpBoiler,
                ref=ref,
                hp_capacity=15000.0,
                T_tank_w_lower_bound=low,
                T_tank_w_upper_bound=high,
            )
        return built[ref]

    return unit


def _step_at(unit, ref, T0, RH, dt=600.0):
    """One step of the unit from a tank on the limit: its row, and the context its stretch was asked about with."""
    model, held = unit(ref), []
    inner = type(model)._charge_stretch
    model._charge_stretch = lambda ctx: (held.append(ctx), inner(model, ctx))[1]
    try:
        df = _quiet(
            model.analyze_dynamic,
            dt,
            dt,
            UNITS[ref][1],
            np.zeros(1),
            np.array([T0]),
            RH_out_schedule=np.array([RH]),
        )
    finally:
        del model._charge_stretch
    assert held, "the step did not get to the limit"
    return model, df.iloc[0], held[0]


@pytest.mark.parametrize(
    "ref, T0, RH",
    [("R32", 5.0, 0.84), ("R32", 4.0, 0.5), ("R290", 2.0, 0.84), ("R290", -10.0, 1.0), ("R410A", 0.0, 0.84)],
)
def test_the_cycle_at_the_knee_of_a_frosting_unit_delivers_the_nameplate_duty(units, ref, T0, RH):
    """The knee is where the nameplate duty condenses on the limit, with the frost of the cycle there.

    Two passes from the frost-free knee left it 0.009 K too hot for the first case: the condensing
    limit held that cycle at 99.87 % of the duty, and the unit stopped at an outdoor state it can
    charge in.
    """
    model, row, ctx = _step_at(units, ref, T0, RH)
    assert row["reduced_duty_withheld"] is None and row["reduced_duty_fraction [-]"] > 0.0
    T_zero, K = model._duty_line(ctx)
    knee = DutyLimit(T_zero, K).knee_C(model.hp_capacity)
    assert knee < condensing_tank_cutout(model) - 0.5  # with frost: colder than the frost-free one
    cycle = _quiet(model._solve_cycle_at, ctx, knee)
    assert cycle["Q_ref_tank [W]"] == pytest.approx(model.hp_capacity, rel=DUTY_MATCH_RTOL)
    # ... on the limit (the bubble point of its pressure for the blend).
    assert cycle["T_ref_cond_sat_l [°C]"] == pytest.approx(condensing_tank_reach(model), abs=0.01)
    # A bound known without a cycle, and below the knee.
    assert knee - 1.5 < model._coldest_knee(ctx) < knee


#: The options of the frost model that change how the correction moves with the coil.
FROST = {
    "the default": DefrostModel(),
    "a 3 K band of frost points": DefrostModel(frost_point_band_K=3.0),
    "no band": DefrostModel(frost_point_band_K=0.0),
    "a 3 K ramp below 5 degC": DefrostModel(transition_K=3.0),
    "frost up to 25 degC": DefrostModel(T_out_max=25.0, frost_point_band_K=3.0),
    "the outdoor-air correlation": DefrostModel(
        coil_temperature="correlation", transition_K=3.0, frost_point_band_K=3.0
    ),
}


@pytest.mark.parametrize("option", list(FROST))
def test_the_coldest_coil_gives_the_coldest_knee(option):
    """What the bound of the knee rests on: a colder coil never frosts less.

    The knee of the duty line for each coil the approach search can choose, from its largest
    approach (20 K) to its smallest, at outdoor states from -25 to 25 degC and dry to saturated.
    """
    K, reach, capacity = 3_000.0, 73.0, 15_000.0
    low, high = tmhp.AirSourceHeatPumpBoiler._OUTDOOR_APPROACH_BOUNDS
    states = 0
    for T0 in np.arange(-25.0, 25.01, 1.0):
        for RH in (0.0, 0.05, 0.3, 0.6, 0.84, 1.0):
            air = FrostCondition(FROST[option], float(T0), RH, capacity)
            if not air.frosts:
                continue
            states += 1
            knees = []
            for approach in np.linspace(high, low, 77):
                coil = air.state(float(T0) - float(approach))
                knees.append(reach - (capacity + air.defrost_load(coil)) / (coil.capacity_multiplier * K))
            assert knees[0] - ashpb._KNEE_MARGIN_K < min(knees), (T0, RH)
    assert states > 100


@pytest.mark.parametrize("option", [None, *FROST])
def test_the_knee_is_never_colder_than_its_bound(option):
    """``_coldest_knee`` on the unit: below the knee of the line it finds, at every outdoor state."""
    defrost = None if option is None else FROST[option]
    model = _quiet(
        tmhp.AirSourceHeatPumpBoiler,
        hp_capacity=15000.0,
        T_tank_w_lower_bound=70.0,
        T_tank_w_upper_bound=72.0,
        defrost=defrost,
    )
    found = 0
    for T0, RH in [(-9.0, 0.5), (-3.0, 0.84), (0.5, 1.0), (4.9, 0.84), (5.1, 1.0), (12.0, 0.6)]:
        model, _, ctx = _step_at(lambda _ref, m=model: m, "R290", T0, RH)
        knee = DutyLimit(*model._duty_line(ctx)).knee_C(model.hp_capacity)
        assert model._coldest_knee(ctx) < knee, (T0, RH)
        found += 1
    assert found == 6


@pytest.mark.parametrize(
    "ref, band, T0", [("R32", (50.0, 62.0), 4.0), ("R290", (60.0, 72.0), -1.0)], ids=["R32", "R290"]
)
def test_the_line_is_put_off_to_the_steps_that_need_it_and_the_rows_are_the_same(ref, band, T0, monkeypatch):
    """Half a day of a unit whose band spans its knee: the line put off, against the line asked for in every step."""
    model = _quiet(
        tmhp.AirSourceHeatPumpBoiler,
        ref=ref,
        hp_capacity=15000.0,
        T_tank_w_lower_bound=band[0],
        T_tank_w_upper_bound=band[1],
    )
    asked = []
    inner = type(model)._duty_line
    monkeypatch.setattr(model, "_duty_line", lambda ctx: (asked.append(ctx.n), inner(model, ctx))[1])
    kw = dict(hours=12, T0=T0, T_init=band[0] + 1.0)
    put_off = _day(model, **kw)
    steps_put_off = len(set(asked))
    asked.clear()
    # The kernel without the bound it puts the line off by.
    monkeypatch.setattr(
        ashpb, "resolve_step_operation", lambda **k: resolve_step_operation(**{**k, "knee_min_C": -math.inf})
    )
    every_step = _day(model, **kw)
    _assert_same_columns(put_off, every_step)
    on_limit = (put_off["reduced_duty_fraction [-]"] > 0.0) | put_off["reduced_duty_withheld"].notna()
    assert on_limit.any()
    # The steps that need it, and hardly any others; without the bound, all of them.
    assert on_limit.sum() <= steps_put_off < 0.6 * len(put_off) and len(set(asked)) == len(put_off)


@pytest.mark.parametrize(
    "ref, T0, limit",
    [
        ("R32", -4.0, BINDING_DISCHARGE),
        ("R32", -7.0, DISCHARGE_TEMP_ABOVE_MAX),
        ("R290", -15.0, BINDING_PRESSURE_RATIO),
        ("R290", -20.0, PR_ABOVE_MAX),
    ],
)
def test_a_limit_that_a_hotter_tank_tightens_withholds_the_stretch_before_the_knee_is_known(
    units, ref, T0, limit, monkeypatch
):
    """The discharge and the pressure-ratio limit: held at the coldest the knee can be, held at the knee.

    Neither the frost at the knee nor the three cycles of the stretch are solved for, and the row
    and the limit it names are those of the full search.
    """
    solved = []
    inner = tmhp.AirSourceHeatPumpBoiler._solve_cycle_at

    def counted(self, ctx, T_C, *duty):
        solved.append(T_C)
        return inner(self, ctx, T_C, *duty)

    monkeypatch.setattr(tmhp.AirSourceHeatPumpBoiler, "_solve_cycle_at", counted)

    def stretch(model, ctx):
        model._frost_terms_cache = model._charge_stretch_cache = None
        solved.clear()
        return _quiet(model._charge_stretch, ctx), list(solved)

    model, row, ctx = _step_at(units, ref, T0, 0.84)
    verdict, cycles = stretch(model, ctx)
    assert verdict == (None, limit)
    assert cycles == [model._coldest_knee(ctx)]
    # Named on the row where the cut-out then acted: not where no cycle runs there at all.
    assert row["reduced_duty_withheld"] == (limit if row["hp_is_on"] else None)
    assert row["hp_is_on"] == (limit in (BINDING_DISCHARGE, BINDING_PRESSURE_RATIO))
    monkeypatch.setattr(ashpb, "_TIGHTER_AT_A_HOTTER_TANK", frozenset())
    assert stretch(model, ctx)[0] == verdict and len(solved) >= 2
    model._frost_terms_cache = model._charge_stretch_cache = None
    _, searched, _ = _step_at(units, ref, T0, 0.84)
    assert [column for column in row.index if not _same_cell(row[column], searched[column])] == []


# ---------------------------------------------------------------------------
# the stop: the hottest tank at which the compressor runs on the condensing limit
# ---------------------------------------------------------------------------

#: The tank side of the stub units: ``K (T_reach - T)`` leaves 10 kW at 60 degC and 2 kW at 64 degC.
STUB = SimpleNamespace(ref="R32", T_cond_max=65.0, K_tank_hx=2_000.0, hp_capacity=10_000.0)


def _line(T_C):
    return STUB.K_tank_hx * (STUB.T_cond_max - T_C)


def _search(smallest, largest=lambda T_C: math.inf, with_solve=True):
    """The stop found for a compressor that runs from ``smallest(T)`` to ``largest(T)`` [W] at tank ``T``.

    Returns the tank temperature of the stop, the calls of the floor and those of the cycle. A
    ``smallest`` above ``largest`` is a tank at which nothing runs.
    """
    floors, cycles = [], []

    def floor_at(T_C):
        floors.append(T_C)
        return smallest(T_C) if smallest(T_C) <= largest(T_C) else None

    def solve(T_C, q):
        cycles.append((T_C, q))
        if smallest(T_C) <= q <= largest(T_C):
            return {"hp_is_on": True, "Q_ref_tank [W]": q, "capacity_binding": None}
        return {"hp_is_on": False, "failure_reason": DISCHARGE_TEMP_ABOVE_MAX}

    duty = smallest_duty_on_condensing_limit(STUB, floor_at, solve=solve if with_solve else None)
    return None if duty is None else STUB.T_cond_max - duty / STUB.K_tank_hx, floors, cycles


def test_a_speed_floor_is_met_by_the_fixed_point_alone():
    """The smallest duty of the compressor's lowest speed hardly moves with the tank: no cycle is halved for."""
    stop, floors, cycles = _search(lambda T_C: 3_000.0 + 20.0 * (T_C - 60.0))
    assert stop == pytest.approx(60.0 + 7_000.0 / 2_020.0, abs=0.005)
    assert len(floors) <= 3 and not cycles


@pytest.mark.parametrize("per_kelvin", [1_000.0, 1_900.0, 2_000.0, 2_600.0, 12_000.0])
@pytest.mark.parametrize("with_solve", [True, False], ids=["with the cycle", "with the floor"])
def test_a_smallest_duty_that_rises_with_the_tank_is_met(per_kelvin, with_solve):
    """The discharge limit: the smallest duty rises with the tank, the limit's duty falls by 2 kW/K.

    Rising by about as much or more, the fixed point from the knee does not close (it steps from
    one side of the stop to the other); the bracket it leaves is halved. The stop is where the
    two meet, from below: the compressor was seen to run there.
    """
    meet = 60.0 + 7_000.0 / (2_000.0 + per_kelvin)
    stop, floors, cycles = _search(lambda T_C: 3_000.0 + per_kelvin * (T_C - 60.0), with_solve=with_solve)
    assert meet - 0.005 <= stop <= meet + 0.005
    if with_solve and per_kelvin >= 1_900.0:
        assert stop <= meet + 1e-9  # a duty the compressor was seen to run at
    assert len(floors) + len(cycles) <= 15


def test_a_limit_that_refuses_its_own_duty_but_not_a_smaller_one_ends_the_charge():
    """Above 61 degC the discharge limit refuses the condensing limit's duty; 90 % of it still runs up to 62.5 degC.

    The unit runs its limit's own duty past the knee, so the charge ends at 61 degC. Without the
    cycle at that duty (``solve``) the search sees only that a smaller duty runs, and gives a stop
    the check of the stretch then refuses.
    """

    def largest(T_C):
        return math.inf if T_C <= 61.0 else 0.9 * _line(T_C) if T_C <= 62.5 else 0.0

    stop, _, cycles = _search(lambda T_C: 2_000.0, largest)
    assert 61.0 - 0.005 <= stop <= 61.0 and cycles
    blind, _, _ = _search(lambda T_C: 2_000.0, largest, with_solve=False)
    assert blind == pytest.approx(62.5, abs=0.005)

    def solve(T_C, q):
        runs = 2_000.0 <= q <= largest(T_C)
        return {"hp_is_on": runs, "Q_ref_tank [W]": q, "failure_reason": "none" if runs else DISCHARGE_TEMP_ABOVE_MAX}

    line = (STUB.T_cond_max, STUB.K_tank_hx, STUB.hp_capacity)
    assert condensing_stretch(solve, *line, lambda: _line(stop)) == (pytest.approx(_line(stop)), None)
    assert condensing_stretch(solve, *line, lambda: _line(blind)) == (None, DISCHARGE_TEMP_ABOVE_MAX)


def test_a_limit_met_just_past_the_knee_leaves_a_short_stretch_or_none():
    # The compressor runs to 0.3 K past the knee, and nowhere above.
    stop, _, _ = _search(lambda T_C: 4_000.0 if T_C <= 60.3 else math.inf)
    assert 60.295 <= stop <= 60.3
    # Only at the knee itself: the stop is the knee, and the stretch has no smaller duty.
    stop, _, _ = _search(lambda T_C: 4_000.0 if T_C <= 60.0 else math.inf)
    assert stop == pytest.approx(60.0, abs=1e-12)
    ran = lambda T_C, q: {"hp_is_on": True, "Q_ref_tank [W]": q}  # noqa: E731
    withheld = condensing_stretch(ran, STUB.T_cond_max, STUB.K_tank_hx, STUB.hp_capacity, lambda: _line(stop))
    assert withheld == (None, WITHHELD_NO_SMALLER_DUTY)
    # No duty below the nameplate at the knee: there is nothing to search for.
    assert _search(lambda T_C: 10_000.0)[0] is None and _search(lambda T_C: math.inf)[0] is None


def test_the_smallest_duty_is_not_searched_for_where_the_limits_own_duty_is_refused():
    """``at_most``: the discharge limit refuses duties from below, so two refusals settle it."""
    model = SimpleNamespace(hp_capacity=10_000.0)
    solved = []

    def refused(q):
        solved.append(q)
        return {"hp_is_on": False, "failure_reason": DISCHARGE_TEMP_ABOVE_MAX}

    assert smallest_continuous_duty(model, refused, at_most=6_000.0) is None
    assert len(solved) == 2 and solved[-1] == 6_000.0
    solved.clear()
    assert smallest_continuous_duty(model, refused) is None
    assert len(solved) > 2


@pytest.mark.parametrize(
    "ref, T0, RH",
    [("R32", 2.0, 0.84), ("R32", 3.0, 0.84), ("R32", 1.0, 1.0), ("R410A", -9.0, 0.84), ("R410A", -7.0, 0.84)],
)
def test_the_stop_under_a_discharge_limit_is_where_the_limits_own_duty_stops_running(units, ref, T0, RH):
    """States the search for the stop used to give up on: they qualify, and the stop is the last duty that runs."""
    model, row, ctx = _step_at(units, ref, T0, RH)
    assert row["reduced_duty_withheld"] is None and row["reduced_duty_fraction [-]"] > 0.0
    Q_min, reason = model._charge_stretch(ctx)
    assert reason is None
    limit = DutyLimit(*model._duty_line(ctx), Q_min=Q_min)

    def delivered(T_C):
        """Share of the limit's duty the cycle delivers there, held by no other limit."""
        duty = limit.duty(T_C)
        cycle = _quiet(model._solve_cycle_at_duty, ctx, T_C, duty)
        if not cycle.get("hp_is_on") or cycle.get("capacity_binding") not in (None, BINDING_CONDENSING):
            return 0.0
        return cycle["Q_ref_tank [W]"] / duty

    assert delivered(limit.stop_C) == pytest.approx(1.0, rel=DUTY_MATCH_RTOL)
    # 0.02 K hotter the discharge limit has the cycle: the compressor does not run at the limit's duty.
    assert delivered(limit.stop_C + 0.02) < 1.0 - DUTY_MATCH_RTOL
    assert row["T_tank_w [°C]"] <= limit.stop_C + 1e-6


# ---------------------------------------------------------------------------
# the set-point cap the constructor takes from the same search
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "cls, kwargs, source",
    [
        (tmhp.WaterSourceHeatPumpBoiler, dict(ref="R32", Ts=1.0, source_fluid="MEG-30%"), "T_source"),
        (
            tmhp.WaterSourceHeatPumpBoiler,
            dict(ref="R290", T_dis_max=98.0, Ts=12.0, T_tank_w_upper_bound=75.0),
            "T_source",
        ),
        (tmhp.AirSourceHeatPumpBoiler, dict(ref="R32"), "T0"),
        (tmhp.AirSourceHeatPumpBoiler, dict(ref="R290", T_tank_w_upper_bound=80.0), "T0"),
    ],
    ids=[
        "R32, source at 1 degC",
        "R290, 98 degC discharge limit",
        "R32, the default discharge limit",
        "R290, the speed floor",
    ],
)
def test_the_set_points_are_capped_where_the_limits_own_duty_stops_running(cls, kwargs, source):
    """The upper set point is one the unit runs up to: its cap asks what a step asks.

    The cap used to ask whether *a* duty below the limit's still runs, and kept a set point up to
    1 K above the stop of the run at the same source.
    """
    model = _quiet(cls, **kwargs)
    T_cap, T_reach = model.T_tank_w_upper_bound, condensing_tank_reach(model)
    assert condensing_tank_cutout(model) + 0.1 < T_cap < model.T_tank_w_setpoints_requested[1]
    model.defrost = None  # the limit binds the frost-free cycle

    def share(T_C):
        duty = model.K_tank_hx * (T_reach - T_C)
        row = _quiet(model.analyze_steady, T_tank_w=T_C, Q_ref_tank=duty, **{source: model.charge_limit_reference_C})
        return row["Q_ref_tank [W]"] / duty

    assert share(T_cap - 0.01) == pytest.approx(1.0, rel=DUTY_MATCH_RTOL)
    assert share(T_cap + 0.02) < 1.0 - DUTY_MATCH_RTOL


@pytest.mark.parametrize(
    ("cls", "kwargs", "withheld"),
    [
        (tmhp.WaterSourceHeatPumpBoiler, dict(ref="R32", Ts=4.0), "source_fluid_freezing"),
        (tmhp.WaterSourceHeatPumpBoiler, dict(ref="R410A", Ts=5.0), "source_fluid_freezing"),
        (
            tmhp.GroundSourceHeatPumpBoiler,
            dict(GROUND, ref="R32", Ts=4.0, source_fluid="water"),
            "source_fluid_freezing",
        ),
        (
            tmhp.AirSourceHeatPumpBoiler,
            dict(hp_capacity=15_000.0, rps_max=60.0, T_tank_w_upper_bound=72.0),
            "compressor",
        ),
    ],
    ids=["WSHPB R32", "WSHPB R410A", "GSHPB on water", "ASHPB with a low speed ceiling"],
)
def test_the_set_points_are_capped_at_the_cut_out_where_the_reference_withholds_the_charge(cls, kwargs, withheld):
    """At a reference source at which another limit withholds the reduced duty the charge ends at the nameplate cut-out.

    The cap asked for the smallest duty alone, which runs there, and left a set point the unit cannot
    reach at its own reference source: the call never ended, and the compressor held the tank at the
    cut-out all day instead of letting it cool to the lower set point.
    """
    with pytest.warns(tmhp.OperatingLimitWarning, match=rf"allows at the nameplate duty, .*\({withheld}\)"):
        model = cls(**kwargs)
    with pytest.warns(tmhp.OperatingLimitWarning):
        stop = cls(**kwargs, condensing_limit_control="stop")
    assert model.condensing_limit_control == "reduce_duty"
    assert model.T_tank_w_upper_bound == stop.T_tank_w_upper_bound == condensing_tank_cutout(model)
    assert (model.T_tank_w_lower_bound, model.T_tank_w_setpoints_requested) == (
        stop.T_tank_w_lower_bound,
        stop.T_tank_w_setpoints_requested,
    )


@pytest.mark.parametrize(("ref", "water"), [("R32", None), ("R410A", None), ("R32", 12.0)])
def test_a_water_source_boiler_with_cold_water_at_Ts_runs_as_with_the_stop(ref, water):
    """``Ts`` at 4 degC, twelve hours without a draw: the call ends at the cut-out, and the tank cools from there to the
    lower set point before the next one. The cap is one for the run, so the unit does so on warmer water as well."""
    out = {}
    for control in ("reduce_duty", "stop"):
        model = _quiet(tmhp.WaterSourceHeatPumpBoiler, ref=ref, Ts=4.0, condensing_limit_control=control)
        n = 72
        source = {} if water is None else dict(T_source_w_schedule=np.full(n, water))
        out[control] = _quiet(model.analyze_dynamic, n * 600.0, 600.0, 54.0, np.zeros(n), np.full(n, 10.0), **source)
    df = out["reduce_duty"]
    _assert_same_columns(df, out["stop"])
    assert df["hp_stop_reason"].isna().all() and df["reduced_duty_withheld"].isna().all()
    tank = df["T_tank_w [°C]"].to_numpy()
    first = int(np.argmax(tank))
    # The call may end inside a step, whose rest the tank then cools.
    assert -0.1 < tank[first] - condensing_tank_cutout(model) < 0.01
    assert tank[first:].min() < model.T_tank_w_lower_bound + 0.05 and df["hp_starts [-]"].sum() == 2


# ---------------------------------------------------------------------------
# the run past the cut-out does not depend on the step
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["ASHPB", "WSHPB", "GSHPB"])
def test_a_minimum_run_time_past_the_cut_out_does_not_depend_on_the_step(name):
    """Default R290 units, two hours from 55 degC: a minimum run time takes them past 65 degC and past the cut-out.

    With ``"stop"`` the run ends at the cut-out (67.99 degC;
    ``tests/invariants/test_known_defects.py``). The default charges on along the condensing
    limit until its smallest duty meets the limit or the run time is up, whatever the step.
    """
    cls, arguments = BOILERS[name]
    out = {}
    for dt in (60.0, 600.0):
        extra = dict(arguments(), min_on_time_s=3600.0 if name == "ASHPB" else 1800.0)
        if name == "GSHPB":
            extra["dt_s"] = dt
        model = _quiet(cls, **extra)
        n = int(7200 / dt)
        df = _quiet(model.analyze_dynamic, n * dt, dt, 55.0, np.zeros(n), np.full(n, 10.0))
        assert (df["failure_reason"] == "none").all() and df["reduced_duty_withheld"].isna().all()
        assert df["hp_starts [-]"].sum() == 1
        out[dt] = {
            "heat": df["Q_ref_tank [W]"].sum() * dt,
            "electricity": df["E_tot [W]"].sum() * dt,
            "reduced": df["reduced_duty_fraction [-]"].sum() * dt,
            "peak": df["T_tank_w [°C]"].max(),
        }
    fine, coarse = out[60.0], out[600.0]
    assert fine["peak"] > condensing_tank_cutout(model) + 3.0 and fine["reduced"] > 300.0
    assert coarse["peak"] == pytest.approx(fine["peak"], abs=0.05)
    assert coarse["heat"] == pytest.approx(fine["heat"], rel=2e-3)
    assert coarse["electricity"] == pytest.approx(fine["electricity"], rel=5e-3)
