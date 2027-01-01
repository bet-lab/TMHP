"""The discharge-temperature and pressure-ratio limits end a run inside the time step (#401, #362).

These limits have no tank temperature of their own: whether the cycle runs is known only from a
cycle. A step solves its cycle at the mean tank temperature of the run, so judged there alone an
long step heated the tank past the limit (R290 at -25 degC outdoor, 900 s: 62.0 degC where no duty
runs above 51.7 degC) and a minute-long one stopped before it. :mod:`tmhp._operating_stop` finds
the hottest tank the cycle runs for, and every step length ends there.

A ground loop follows the run time of the step, and its freezing limit and the two stops with it;
:func:`match_run_time` finds the run that leaves the ground its cycle was solved for.
"""

from __future__ import annotations

import contextlib
import copy
import dataclasses
import io
import math
import pickle
import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import tmhp
from tests._docs_figures import flat, quotes, value
from tmhp import dynamic_context as dc
from tmhp import ground_source_heat_pump_boiler as gshpb
from tmhp._operating_stop import STOP_GRID_PER_K, OperatingStop, cools_short_of, limit_behind
from tmhp.compressor_envelope import (
    BINDING_DISCHARGE,
    CONDENSING_TEMP_ABOVE_MAX,
    DISCHARGE_TEMP_ABOVE_MAX,
    PR_ABOVE_MAX,
)
from tmhp.dynamic_context import STOP_DISCHARGE_LIMIT, STOP_PRESSURE_RATIO_LIMIT
from tmhp.source_fluid import FREEZE_TOL_K

STEPS = (3600, 900, 300, 60)
GRID_K = 1.0 / STOP_GRID_PER_K
#: A charge that ends on a limit: the tank may miss the steady-state stop by one grid step (the
#: stop is the grid temperature below it) and by what the step's implicit tank balance leaves.
STOP_TOL_K = 0.02
BAND = dict(T_tank_w_lower_bound=60.0, T_tank_w_upper_bound=62.0)
#: Cold ground and a discharge limit that ends a charge near 55.5 degC, below the condensing limit's cut-out (58 degC).
COLD_FIELD = dict(ref="R32", Ts=-3.0, T_dis_max=141.0)


def _quiet(fn, *args, **kwargs):
    with warnings.catch_warnings(), contextlib.redirect_stderr(io.StringIO()):
        warnings.simplefilter("ignore")
        return fn(*args, **kwargs)


def _charge(model, dt, T_start, T0, hours=1.0, draw=None):
    n = int(round(hours * 3600 / dt))
    flow = np.zeros(n) if draw is None else draw
    return _quiet(model.analyze_dynamic, n * dt, dt, T_start, flow, np.full(n, float(T0)))


def _heat_kWh(df, dt):
    return float(df["Q_ref_tank [W]"].sum() * dt / 3.6e6)


def _day_of_draws(dt):
    """200 L of mixed water a day, 06-09 and 17-22, the same flow at every step length."""
    hour = (np.arange(int(24 * 3600 / dt)) + 0.5) * dt / 3600.0
    return np.where(((hour >= 6) & (hour < 9)) | ((hour >= 17) & (hour < 22)), 0.2 / (8 * 3600), 0.0)


# ---------------------------------------------------------------------------
# the search
# ---------------------------------------------------------------------------


def _limit_at(T_stop, reason=DISCHARGE_TEMP_ABOVE_MAX):
    asked = []

    def why(T_C):
        asked.append(T_C)
        return None if T_stop >= T_C else reason

    return why, asked


@pytest.mark.parametrize("last", [None, 40.0, 51.0, 51.703125, 51.71875, 51.734375, 52.0, 58.0, 70.0])
@pytest.mark.parametrize(("T_runs", "T_refused"), [(40.0, 60.0), (51.5, 51.9), (51.72, 51.73), (30.3, 79.9)])
def test_the_stop_found_does_not_depend_on_where_the_search_starts(last, T_runs, T_refused):
    """The same grid temperature from every interval around it and every earlier stop."""
    stop = OperatingStop()
    if last is not None:
        why, _ = _limit_at(last)
        stop.find(why, last - 1.0, last + 1.0, DISCHARGE_TEMP_ABOVE_MAX)
        assert stop.last_C == last
        stop.at_source("another state")
    why, asked = _limit_at(51.7203)
    assert stop.find(why, T_runs, T_refused, DISCHARGE_TEMP_ABOVE_MAX) == (51.71875, DISCHARGE_TEMP_ABOVE_MAX)
    # No temperature is asked twice, and a far start costs the strides to the interval and its halving, no more.
    assert len(asked) == len(set(asked)) <= 2 * math.ceil(math.log2((T_refused - T_runs) * STOP_GRID_PER_K + 2)) + 2


def test_a_search_next_to_the_last_stop_takes_few_questions():
    stop = OperatingStop()
    why, _ = _limit_at(51.7203)
    stop.find(why, 40.0, 60.0, PR_ABOVE_MAX)
    for moved in (51.7203, 51.7359, 51.7047):  # the same stop, one grid step up, one down
        stop.at_source(moved)
        why, asked = _limit_at(moved)
        found = stop.find(why, 40.0, 60.0, PR_ABOVE_MAX)
        assert found is not None and found[0] == math.floor(moved * STOP_GRID_PER_K) / STOP_GRID_PER_K
        assert len(asked) <= 4, moved


def test_what_one_source_state_showed_is_not_used_for_another():
    stop = OperatingStop().at_source("a")
    why, asked = _limit_at(50.0, PR_ABOVE_MAX)
    assert stop.refusal(55.0, why) == PR_ABOVE_MAX and stop.refusal(45.0, why) is None
    assert stop.refusal(56.0, why) == PR_ABOVE_MAX and stop.refusal(44.0, why) is None  # known: a hotter, a colder tank
    assert asked == [55.0, 45.0]
    stop.at_source("a").within(None, None).refusal(56.0, why)
    assert len(asked) == 2
    stop.at_source("b").refusal(56.0, why)
    stop.within(135.0, 11.0).refusal(56.0, why)
    assert len(asked) == 4


def test_a_search_whose_upper_end_runs_finds_no_stop():
    why, _ = _limit_at(80.0)
    assert OperatingStop().find(why, 40.0, 60.0, None) is None


@pytest.mark.parametrize(
    ("next_to_it", "further", "named"),
    [
        ("hx_not_converged", PR_ABOVE_MAX, PR_ABOVE_MAX),
        ("source_fluid_freezing", DISCHARGE_TEMP_ABOVE_MAX, DISCHARGE_TEMP_ABOVE_MAX),
        (PR_ABOVE_MAX, DISCHARGE_TEMP_ABOVE_MAX, PR_ABOVE_MAX),
        ("source_fluid_freezing", "source_fluid_freezing", "source_fluid_freezing"),
        ("cycle_invalid", "cycle_invalid", "cycle_invalid"),
    ],
)
@pytest.mark.parametrize("last", [None, 40.0, 51.0, 58.0])
def test_the_stop_is_named_for_the_limit_the_search_has_met(next_to_it, further, named, last):
    """For 2 K above the stop a cycle fails otherwise than for the limit that refuses the tanks beyond."""
    stop = OperatingStop()
    if last is not None:
        stop.find(_limit_at(last)[0], last - 1.0, last + 1.0, PR_ABOVE_MAX)
        stop.at_source("another state")
    found = stop.find(lambda T: None if T <= 50.0 else next_to_it if T < 52.0 else further, 45.0, 60.0, further)
    assert found == (50.0, named)


def test_a_tank_no_cycle_exists_for_is_no_stop_to_start_the_next_search_from():
    stop = OperatingStop()
    assert stop.find(_limit_at(50.0, "cycle_invalid")[0], 45.0, 60.0, "cycle_invalid") == (50.0, "cycle_invalid")
    assert stop.last_C is None


def test_a_cycle_between_two_limits_is_named_for_the_nearer():
    stop = OperatingStop().within(135.0, 8.0)
    near_T = {"T_ref_cmp_out [°C]": 134.0, "pr_cmp [-]": 6.0}
    assert stop.limit_near(near_T) == DISCHARGE_TEMP_ABOVE_MAX
    assert stop.limit_near({**near_T, "pr_cmp [-]": 7.99}) == PR_ABOVE_MAX
    assert stop.within(None, 8.0).limit_near(near_T) == PR_ABOVE_MAX


def test_a_running_cycle_far_from_both_limits_needs_no_second_cycle():
    stop = OperatingStop().within(135.0, 11.0)
    cycle = {"T_ref_cmp_out [°C]": 90.0, "pr_cmp [-]": 5.0}
    assert stop.clear(cycle, 5.0) and not stop.clear(cycle, 6.0)  # 90 + 6 (5 + 2) < 135 <= 90 + 6 (6 + 2)
    assert not stop.clear({**cycle, "pr_cmp [-]": 8.0}, 5.0)
    assert not stop.clear({**cycle, "T_ref_cmp_out [°C]": math.nan}, 1.0)
    assert OperatingStop().within(None, None).clear({}, 50.0)


def test_the_limit_behind_a_cycle_is_named():
    assert limit_behind({"failure_reason": PR_ABOVE_MAX}) == PR_ABOVE_MAX
    assert limit_behind({"failure_reason": "none", "capacity_binding": BINDING_DISCHARGE}) == DISCHARGE_TEMP_ABOVE_MAX
    assert (
        limit_behind({"failure_reason": "none", "capacity_binding": "source_fluid_freezing"}) == "source_fluid_freezing"
    )


def test_a_boiler_with_a_stop_can_still_be_copied_and_pickled():
    m = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R290", **BAND)
    _charge(m, 900, 50.0, -25.0)
    for twin in (copy.deepcopy(m), pickle.loads(pickle.dumps(m))):
        pd.testing.assert_frame_equal(_charge(twin, 900, 50.0, -25.0), _charge(m, 900, 50.0, -25.0), check_exact=True)


def test_a_step_repeated_from_the_same_state_gives_the_same_row():
    """A co-simulation master may take a step again. What an earlier one has found is in the state, not in the boiler.

    The second of these steps ended below the first: the boiler kept the heat of the last stop, and
    the run it was resolved from started there.
    """
    m = _quiet(tmhp.AirSourceHeatPumpBoiler, **BAND)
    state = m.make_initial_state(51.0)
    for draw, stops in ((7e-5, None), (2e-5, STOP_PRESSURE_RATIO_LIMIT), (0.0, STOP_PRESSURE_RATIO_LIMIT)):
        inputs = dict(n=0, current_time_s=0.0, T_sup_w=15.0, T_sur=20.0, T0=-25.0, dV_mix_w_out=draw)
        following, row = m.step(state, inputs, 3600.0)
        assert row["hp_stop_reason"] == stops and following.operating_stop_hint is not None
        m.step(following, {**inputs, "T0": -22.0}, 3600.0)  # another outdoor state in between
        for again in (state, copy.deepcopy(state), pickle.loads(pickle.dumps(state))):
            then, same = m.step(again, inputs, 3600.0)
            assert then == following
            pd.testing.assert_series_equal(pd.Series(same), pd.Series(row), check_exact=True)
        state = following


def test_a_second_run_of_a_boiler_is_the_first_again():
    m = _quiet(tmhp.AirSourceHeatPumpBoiler, **BAND)
    first = _charge(m, 3600, 51.0, -25.0, hours=3, draw=np.array([7e-5, 2e-5, 4e-5]))
    again = _charge(m, 3600, 51.0, -25.0, hours=3, draw=np.array([7e-5, 2e-5, 4e-5]))
    pd.testing.assert_frame_equal(again, first, check_exact=True)


# ---------------------------------------------------------------------------
# one charge, four step lengths
# ---------------------------------------------------------------------------

CHARGES = {
    # class, options, outdoor air [°C], source water [°C], start [°C], stop [°C], heat of the hour [kWh], reason
    "R290 air -25": ("AirSourceHeatPumpBoiler", dict(ref="R290"), -25.0, None, 40.0, 51.719, 2.090, "pr"),
    "R32 air -15": ("AirSourceHeatPumpBoiler", dict(ref="R32"), -15.0, None, 40.0, 48.234, 1.476, "dis"),
    "R32 air -10": ("AirSourceHeatPumpBoiler", dict(ref="R32"), -10.0, None, 45.0, 53.078, 1.454, "dis"),
    "R32 brine -6": (
        "WaterSourceHeatPumpBoiler",
        dict(ref="R32", source_fluid="MEG-25%", T_dis_max=145.0),
        5.0,
        -6.0,
        45.0,
        54.750,
        None,
        "dis",
    ),
}
REASONS = {"pr": (STOP_PRESSURE_RATIO_LIMIT, PR_ABOVE_MAX), "dis": (STOP_DISCHARGE_LIMIT, DISCHARGE_TEMP_ABOVE_MAX)}


def _machine(name):
    cls, options, T0, Ts, *_ = CHARGES[name]
    extra = {} if Ts is None else {"Ts": Ts}
    return _quiet(getattr(tmhp, cls), **options, **extra, **BAND)


#: The rows of the table "One hour of the 15 kW ASHPB ..." of the thermostat page.
PAGE = Path(__file__).resolve().parents[1] / "docs" / "source" / "concepts" / "shared" / "thermostat.rst"
PAGE_ROW = re.compile(
    r"\* - (?P<ref>\w+) at (?P<T0>−\d+) °C from (?P<start>\d+) °C, ended by the (?P<limit>[a-z ]+) "
    r"- (?P<stop>[\d.]+) °C - (?P<heat>[\d.]+) kWh - (?P<elec>[\d. /]+) kWh"
)
PAGE_LIMITS = {"pressure ratio": "pr", "discharge temperature": "dis"}


@pytest.fixture(scope="module")
def page_rows():
    text = flat(PAGE.read_text(encoding="utf-8"))
    assert "set points 60–62 °C, no draw" in text and dict(T_tank_w_lower_bound=60.0, T_tank_w_upper_bound=62.0) == BAND
    assert "Electricity, 3600 / 900 / 300 / 60 s" in text and STEPS == (3600, 900, 300, 60)
    rows = {f"{row['ref']} air {value(row['T0']):g}": row for row in PAGE_ROW.finditer(text)}
    assert set(rows) == {"R290 air -25", "R32 air -10"}
    return rows


@pytest.mark.parametrize("name", list(CHARGES))
def test_every_step_length_ends_the_charge_at_the_steady_state_stop(name, page_rows):
    """The hottest tank ``analyze_steady`` runs for is where 1 h, 15 min, 5 min and 1 min steps stop and hold."""
    _, _, T0, Ts, T_start, stop, heat, kind = CHARGES[name]
    stop_reason, refused_for = REASONS[kind]
    m = _machine(name)

    def runs_at(T_tank):
        """The row of a tank at ``T_tank`` [°C], called."""
        if Ts is None:
            return _quiet(m.analyze_steady, T_tank_w=T_tank, Q_ref_tank=m.hp_capacity, T0=T0)
        # analyze_steady takes the liquid that enters the heat exchanger, a dynamic step the source: one second of it.
        return _charge(m, 1, T_tank, T0, hours=1 / 3600).iloc[0]

    grid = round(stop * STOP_GRID_PER_K) / STOP_GRID_PER_K
    assert runs_at(grid)["hp_is_on"]
    above = runs_at(grid + 2 * GRID_K)
    assert not above["hp_is_on"] and above["failure_reason"] == refused_for

    heats, electricity = [], []
    for dt in STEPS:
        df = _charge(m, dt, T_start, T0)
        hottest = float(df["T_tank_w [°C]"].max())
        assert hottest == pytest.approx(grid, abs=STOP_TOL_K), dt
        assert hottest <= grid + 1e-3, dt
        assert (df["failure_reason"] == "none").all(), dt
        assert set(df["hp_stop_reason"].dropna()) == {stop_reason}, dt
        assert int(df["hp_starts [-]"].sum()) == 1, dt  # held at the stop, not cycling about it
        heats.append(_heat_kWh(df, dt))
        electricity.append(float(df["E_tot [W]"].sum() * dt / 3.6e6))
    assert heats == pytest.approx([heats[-1]] * len(STEPS), rel=2e-3)
    if heat is not None:
        assert heats[-1] == pytest.approx(heat, rel=3e-3)
    if name in page_rows:
        row = page_rows[name]
        assert value(row["start"]) == T_start and PAGE_LIMITS[row["limit"]] == kind
        quotes(row["stop"], grid, "the warmest tank")
        for quoted, dt, got, kWh in zip(row["elec"].split(" / "), STEPS, heats, electricity, strict=True):
            quotes(row["heat"], got, f"heat, {dt} s steps")
            quotes(quoted, kWh, f"electricity, {dt} s steps")


@pytest.mark.parametrize("tank", ["mixed", "stratified", "hybrid"])
def test_a_cold_borehole_field_ends_the_charge_near_one_temperature(tank):
    """The stop follows the ground the run has cooled, so it moves with the step by tenths of a kelvin, no more."""
    options = {} if tank == "mixed" else {"tank_model": tank}
    ends, heats = [], []
    for dt in (3600, 900, 300):
        m = _quiet(tmhp.GroundSourceHeatPumpBoiler, **COLD_FIELD, **options, **BAND)
        df = _charge(m, dt, 40.0, 5.0)
        assert STOP_DISCHARGE_LIMIT in set(df["hp_stop_reason"].dropna())
        ends.append(float(df["T_tank_w [°C]"].max()))
        heats.append(_heat_kWh(df, dt))
    assert max(ends) - min(ends) < 0.3 and ends[-1] == pytest.approx(55.47, abs=0.05)
    assert max(heats) / min(heats) < 1.02


@pytest.mark.parametrize(("tank", "starts", "hours"), [("mixed", 2, 24), ("stratified", 4, 9)])
def test_a_day_of_draws_on_a_cold_borehole_field_does_not_depend_on_the_step(tank, starts, hours):
    """Held at a stop that slides with the ground, the compressor is not counted as starting in every step."""
    options = {} if tank == "mixed" else {"tank_model": tank}
    heats = []
    for dt in (3600, 900):
        m = _quiet(tmhp.GroundSourceHeatPumpBoiler, **COLD_FIELD, **options)
        draw = _day_of_draws(dt)[: int(hours * 3600 / dt)]
        df = _charge(m, dt, 45.0, 5.0, hours=hours, draw=draw)
        assert int(df["hp_starts [-]"].sum()) <= starts, dt
        drawing = df[draw > 0.0]
        assert (drawing["runtime_fraction [-]"] > 0.0).mean() > 0.9, dt  # it runs while the draw cools the tank
        heats.append(_heat_kWh(df, dt))
    assert heats[0] == pytest.approx(heats[1], rel=1e-2)


def test_a_day_of_draws_in_the_cold_does_not_depend_on_the_step():
    """R290 at -25 degC: before, 9.29 kWh at 1 h and 7.73 kWh at 1 min, with 3 and 259 starts."""
    m = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R290")
    heats = []
    for dt in (3600, 900, 300):
        df = _charge(m, dt, 45.0, -25.0, hours=24, draw=_day_of_draws(dt))
        assert int(df["hp_starts [-]"].sum()) == 1, dt
        assert float(df["T_tank_w [°C]"].max()) == pytest.approx(51.719, abs=STOP_TOL_K), dt
        heats.append(_heat_kWh(df, dt))
    assert heats == pytest.approx([7.8636] * 3, rel=1e-3)


@pytest.mark.parametrize("dt", [3600, 900])
def test_a_tank_that_cools_to_its_stop_in_a_long_step_is_held_there(dt):
    """R32 on a cold field from 57 degC with a draw: the stop depends on the run, and the run on the stop.

    Found in turns the two did not settle: the hour ended without any heat and without a reason.
    """
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, **COLD_FIELD, **BAND)
    df = _charge(m, dt, 57.0, 5.0, draw=np.full(3600 // dt, 1e-5))
    assert (df["hp_stop_reason"] == STOP_DISCHARGE_LIMIT).all() and int(df["hp_starts [-]"].sum()) == 1
    assert df["T_tank_w [°C]"].iloc[-1] == pytest.approx(55.62, abs=0.1)
    assert _heat_kWh(df, dt) == pytest.approx(0.914, rel=0.015)


@pytest.mark.parametrize(("tank", "draw", "ends_C"), [("stratified", 4e-5, 55.05), ("mixed", 6e-5, 53.95)])
def test_a_tank_drawn_from_near_its_stop_ends_the_hour_near_one_temperature(tank, draw, ends_C):
    """An hour from 55.8 degC on a cold field with a large draw: run, stop and ground depend on each other.

    Settled one after the other, they ended the hour past the stop in the stratified tank, and below the
    run of short steps in the mixed one, which ran with the cycle of a colder tank.
    """
    options = {} if tank == "mixed" else {"tank_model": tank}
    for dt in (3600, 900, 300):
        m = _quiet(tmhp.GroundSourceHeatPumpBoiler, **COLD_FIELD, **options, **BAND)
        df = _charge(m, dt, 55.8, 5.0, draw=np.full(3600 // dt, draw))
        assert df["T_tank_w [°C]"].iloc[-1] == pytest.approx(ends_C, abs=0.35), dt


@pytest.mark.parametrize("draw", [1e-5, 2e-5, 3e-5])
def test_the_liquid_of_a_short_borehole_stays_at_its_freezing_limit(draw):
    """An hour on 20 m of borehole. The implicit tank balance ends this step, and lengthens its run.

    The duty was found for the run before that, and the run cooled the liquid to -8.61 degC (2e-5 m3/s).
    """
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, N_1=1, N_2=1, H_b=20.0)
    row = _charge(m, 3600, 20.0, 5.0, draw=np.array([draw])).iloc[0]
    assert row["capacity_binding"] == "source_fluid_freezing" and row["T_tank_w [°C]"] > 50.0
    assert row["T_bhe_f_in_running [°C]"] >= m.source_fluid.limit_C - 0.0125


def test_a_run_that_would_pass_the_freezing_limit_is_not_taken_for_a_shorter_one():
    """A minute on a field at its freezing limit, 0.1 K below the tank the discharge limit refuses.

    For a longer part of it the discharge limit leaves no run, for a shorter one a duty that runs on: the minute is
    the 22 s between them, which reach the stop. Solved once more from another mean, that run time gave another
    duty, and the liquid was below the limit.
    """
    options = dict(ref="R32", N_1=1, N_2=1, H_b=20.0, Ts=-2.5, T_dis_max=145.0, PR_cycle_max=8.0, min_off_time_s=600.0)
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, condensing_limit_control="stop", **options, **BAND)
    df = _charge(m, 60, 49.0, 5.0, hours=0.05, draw=np.array([4.4e-5, 0.0, 0.0]))
    assert df["runtime_fraction [-]"].tolist() == pytest.approx([1.0, 1.0, 0.362], abs=0.03)
    assert df["T_tank_w [°C]"].iloc[2] == pytest.approx(50.670, abs=STOP_TOL_K)
    assert df["T_bhe_f_in_running [°C]"].min() >= m.source_fluid.limit_C - 0.0125


@pytest.mark.parametrize("tank", ["mixed", "stratified", "hybrid"])
def test_a_minimum_run_time_does_not_cost_the_charge_to_the_stop(tank):
    """From 0.2 K below the stop: the run ends there whatever its minimum, as at every limit of the tank."""
    options = {} if tank == "mixed" else {"tank_model": tank}
    rows = []
    for run_s in (0.0, 3600.0):
        m = _quiet(tmhp.GroundSourceHeatPumpBoiler, **COLD_FIELD, min_on_time_s=run_s, **options, **BAND)
        rows.append(_charge(m, 3600, 55.4, 5.0))
    assert rows[0]["hp_stop_reason"].iloc[0] == STOP_DISCHARGE_LIMIT and rows[0]["Q_ref_tank [W]"].iloc[0] > 40.0
    pd.testing.assert_frame_equal(*rows)


def test_the_stop_of_a_run_at_full_duty_is_that_of_its_own_ground(monkeypatch):
    """The second hour reaches its stop with the nameplate duty: asked for the ground of the 16 min it runs.

    The run that would end at the upper bound cools the ground for longer, and its stop lies 0.1 K apart.
    """
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, **{**COLD_FIELD, "Ts": -2.0}, min_on_time_s=600.0, **BAND)
    asked, inner = [], m._refusal_at

    def refusal(ctx, T_C, fraction):
        reason = inner(ctx, T_C, fraction)
        asked.append((ctx.n, T_C, fraction, reason))
        return reason

    monkeypatch.setattr(m, "_refusal_at", refusal)
    row = _charge(m, 3600, 34.9, 5.0, hours=2, draw=np.array([8.9e-5, 0.0])).iloc[1]
    assert row["hp_stop_reason"] == STOP_DISCHARGE_LIMIT and row["Q_ref_tank [W]"] == pytest.approx(
        m.hp_capacity * row["runtime_fraction [-]"], rel=1e-6
    )
    its_own = [(T, why) for n, T, f, why in asked if n == 1 and abs(f - row["runtime_fraction [-]"]) < 2e-3]
    assert row["T_tank_w [°C]"] == pytest.approx(max(T for T, why in its_own if why is None), abs=1e-3)
    assert min(T for T, why in its_own if why is not None) == pytest.approx(row["T_tank_w [°C]"] + GRID_K, abs=1e-3)


@pytest.mark.parametrize("dt", STEPS)
def test_a_hold_ends_the_step_at_its_stop_whatever_the_draw(dt):
    """An hour from 20 degC with 36 L of draw: the mixing valve takes less from a hotter tank, so its loss is no line.

    Held by the heat of the straight line the hour-long step ended below the stop it reported.
    """
    m = _quiet(tmhp.AirSourceHeatPumpBoiler, **BAND)
    df = _charge(m, dt, 20.0, -25.0, draw=np.full(3600 // dt, 1e-5))
    assert df["hp_stop_reason"].iloc[-1] == STOP_PRESSURE_RATIO_LIMIT
    assert df["T_tank_w [°C]"].iloc[-1] == pytest.approx(51.71875, abs=1e-6)
    assert _heat_kWh(df, dt) == pytest.approx(6.52, rel=0.02)


def test_a_hold_the_compressor_cannot_keep_is_a_run_below_its_stop():
    """A little more draw than the compressor can heat to the stop: it runs through the hour and ends it at 46.8 degC.

    Taken as a hold at the stop, the rest and the start of the next hour, whose stop is 1 K lower, were not counted.
    """
    m = _quiet(tmhp.AirSourceHeatPumpBoiler, **BAND)
    df = _quiet(m.analyze_dynamic, 7200, 3600, 20.0, np.array([8e-5, 1e-5]), np.array([-25.0, -30.0]))
    assert df["T_tank_w [°C]"].iloc[0] == pytest.approx(46.83, abs=0.05) and df["hp_stop_reason"].isna().iloc[0]
    assert df["hp_stop_reason"].iloc[1] == STOP_PRESSURE_RATIO_LIMIT and df["hp_starts [-]"].tolist() == [1, 1]


def test_a_compressor_that_ran_below_its_stop_and_waits_for_it_has_started_again():
    """The air turns from 7 to -25 degC: the stop falls below the tank, which cools to it for four minutes.

    The step before ran through without a stop, so that is a rest and a start; only a hold slides with its stop.
    """
    m = _quiet(tmhp.AirSourceHeatPumpBoiler, **BAND)
    df = _quiet(m.analyze_dynamic, 1800, 900, 45.0, np.array([7e-5, 1e-4]), np.array([7.0, -25.0]))
    assert df["hp_starts [-]"].tolist() == [1, 1] and df["runtime_fraction [-]"].iloc[1] < 1.0
    held = _quiet(m.analyze_dynamic, 7200, 3600, 50.0, np.full(2, 1e-5), np.array([-24.0, -25.0]))
    assert (held["hp_stop_reason"] == STOP_PRESSURE_RATIO_LIMIT).all() and held["hp_starts [-]"].tolist() == [1, 0]


@pytest.mark.parametrize("tank", ["stratified", "hybrid"])
def test_a_multi_node_tank_holds_its_coil_at_the_stop_also_with_a_minimum_rest(tank):
    """The rule of the condensing limit in these tanks (test_step_envelope_stop): a hold is one run."""
    runs = []
    for rest in (0.0, 7200.0):
        options = dict(**COLD_FIELD, tank_model=tank, min_off_time_s=rest, **BAND)
        m = _quiet(tmhp.GroundSourceHeatPumpBoiler, **options)
        runs.append(_charge(m, 3600, 40.0, 5.0, hours=2, draw=np.array([0.0, 1e-5])))
    for df in runs:
        assert (df["hp_stop_reason"] == STOP_DISCHARGE_LIMIT).all() and df["hp_starts [-]"].tolist() == [1, 0]
        assert df["runtime_fraction [-]"].iloc[1] > 0.1
    assert _heat_kWh(runs[1], 3600) == pytest.approx(_heat_kWh(runs[0], 3600), rel=1e-3)


def test_a_coil_held_at_the_stop_condenses_at_one_temperature():
    """A step that holds the coil's water from its start: its highest condensing temperature is the cycle's own.

    Judged at the nameplate duty the highest was up to 1 K above the temperature the coil was held at.
    """
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, **COLD_FIELD, tank_model="stratified", **BAND)
    df = _charge(m, 600, 57.0, 5.0, draw=np.full(6, 1e-5))
    held = df.iloc[2:]
    assert (held["hp_stop_reason"] == STOP_DISCHARGE_LIMIT).all()
    assert held["T_ref_cond_sat_l_peak [°C]"].to_numpy() == pytest.approx(held["T_ref_cond_sat_l [°C]"].to_numpy())


def test_the_coil_is_that_of_the_run_taken_and_not_of_the_last_one_tried(monkeypatch):
    """The stop, and the duty at it, belong to one run time: another one tried after it must not change the row."""
    from tmhp import ground_source_heat_pump_boiler as module

    options = dict(**COLD_FIELD, tank_model="stratified", **BAND)
    rows, inner = [], module.match_run_time

    def and_another(solved_for, *args):
        trial = inner(solved_for, *args)
        solved_for(0.9)
        return trial

    for match in (inner, and_another):
        monkeypatch.setattr(module, "match_run_time", match)
        rows.append(_charge(_quiet(tmhp.GroundSourceHeatPumpBoiler, **options), 3600, 50.0, 5.0))
    assert rows[0]["hp_stop_reason"].iloc[0] == STOP_DISCHARGE_LIMIT
    pd.testing.assert_frame_equal(*rows, check_exact=True)


def test_a_coil_the_compressor_cannot_hold_at_the_stop_runs_below_it():
    """A cold front reaches the coil: all the compressor has does not keep its water at the stop.

    The duty is then that of the colder water the run passes through. Taken as a hold at the stop,
    the second hour delivered much less than with 1 min steps.
    """
    heats = []
    for dt in (3600, 900):
        options = dict(**COLD_FIELD, tank_model="stratified", condenser_node=3, **BAND)
        m = _quiet(tmhp.GroundSourceHeatPumpBoiler, **options)
        df = _charge(m, dt, 40.0, 5.0, hours=2, draw=np.full(7200 // dt, 5e-5))
        assert int(df["hp_starts [-]"].sum()) == 1 and df["runtime_fraction [-]"].iloc[-1] > 0.9
        heats.append(_heat_kWh(df, dt))
    assert heats == pytest.approx([9.42] * 2, rel=1e-2)


def test_another_limit_takes_over_on_the_condensing_limit_and_the_charge_ends_there():
    """A ground-source charge on the condensing limit that the discharge limit ends is not withheld (#401, 3).

    Before, a 1 min charge on this field had two steps withheld and counted four starts.
    """
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, ref="R32", Ts=2.0, **BAND)
    df = _charge(m, 60, 40.0, 5.0)
    assert df["reduced_duty_withheld"].isna().all() and (df["reduced_duty_fraction [-]"] > 0.0).any()
    assert set(df["hp_stop_reason"].dropna()) <= {dc.STOP_CONDENSING_LIMIT, STOP_DISCHARGE_LIMIT}
    assert STOP_DISCHARGE_LIMIT in set(df["hp_stop_reason"].dropna())
    assert int(df["hp_starts [-]"].sum()) <= 3


# ---------------------------------------------------------------------------
# what stays as it was
# ---------------------------------------------------------------------------


def test_a_charge_that_ends_at_the_condensing_limits_own_stop_is_resolved_by_that_limit_alone(monkeypatch):
    """A short run on warm ground: at its lowest speed the compressor has more than the stop's duty there.

    The stop is that of a run through the whole step, which cools the ground. Found again for the ground of these
    few minutes it lay 0.05 K lower, in a run that neither the discharge nor the pressure ratio ends.
    """
    options = dict(ref="R32", Ts=9.6, N_1=1, N_2=1, H_b=100.0, min_on_time_s=600.0)
    rows = []
    for limits in (dc._TAKES_OVER, frozenset()):
        monkeypatch.setattr(dc, "_TAKES_OVER", limits)
        rows.append(_charge(_quiet(tmhp.GroundSourceHeatPumpBoiler, **options, **BAND), 3600, 59.9, 15.0))
    assert rows[0]["hp_stop_reason"].iloc[0] == dc.STOP_CONDENSING_LIMIT
    assert rows[0]["T_tank_w [°C]"].iloc[0] == pytest.approx(62.771, abs=2e-3)
    pd.testing.assert_frame_equal(*rows, check_exact=True)


@pytest.mark.parametrize(
    ("cls", "options", "T0"),
    [
        ("AirSourceHeatPumpBoiler", dict(ref="R290"), -15.0),
        ("AirSourceHeatPumpBoiler", dict(ref="R32"), 7.0),
        ("WaterSourceHeatPumpBoiler", dict(ref="R32"), 5.0),
        ("GroundSourceHeatPumpBoiler", dict(ref="R290"), 5.0),
    ],
)
def test_a_charge_away_from_both_limits_is_the_one_without_the_search(cls, options, T0, monkeypatch):
    """Every column to the last bit, for each step length; the search is handed in or left out."""
    module = __import__(
        f"tmhp.{ {'A': 'air', 'W': 'water', 'G': 'ground'}[cls[0]] }_source_heat_pump_boiler", fromlist=["x"]
    )
    inner = module.resolve_step_operation

    def without(**kwargs):
        return inner(**{**kwargs, "operating_stop": None, "refusal_at": None, "source_drop_K": None})

    for dt in (3600, 300):
        frames = []
        for resolve in (inner, without):
            monkeypatch.setattr(module, "resolve_step_operation", resolve)
            frames.append(_charge(_quiet(getattr(tmhp, cls), **options), dt, 50.0, T0, hours=3))
        assert frames[0]["hp_is_on"].any()
        pd.testing.assert_frame_equal(*frames, check_exact=True)


def test_a_charge_far_from_both_limits_solves_one_cycle_a_step(monkeypatch):
    """R134a at 7 degC outdoor: the running cycle itself says that the end of its run is inside both limits."""
    asked = []
    monkeypatch.setattr(tmhp.AirSourceHeatPumpBoiler, "_refusal_at", lambda *a: asked.append(a))
    m = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R134a")
    df = _charge(m, 300, 50.0, 7.0)
    assert df["hp_is_on"].any() and not asked


def test_a_call_with_no_operating_point_at_any_tank_of_the_step_stays_off_with_its_reason():
    m = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", **BAND)
    for dt in (3600, 60):
        df = _charge(m, dt, 50.0, -15.0)  # above the 48.23 degC stop all along
        assert not df["hp_is_on"].any() and (df["Q_ref_tank [W]"] == 0.0).all()
        assert (df["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX).all()
        assert df["hp_stop_reason"].isna().all()


def test_a_minimum_rest_applies_at_the_stop():
    """With ``min_off_time_s`` the compressor rests below the stop and restarts, and never passes it."""
    m = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R290", min_off_time_s=600.0, **BAND)
    for dt in (900, 60):
        df = _charge(m, dt, 48.0, -25.0, hours=2)
        T = df["T_tank_w [°C]"]
        assert T.max() <= 51.719 + STOP_TOL_K and T.iloc[-len(T) // 2 :].min() > 51.5, dt
        assert int(df["hp_starts [-]"].sum()) > 3, dt


def test_the_cut_out_between_two_steps_is_found_in_the_step_that_passes_it():
    """A step that starts below the stop, one that starts on it and one a draw takes below it again."""
    m = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R290", **BAND)
    draw = np.zeros(8)
    draw[4] = 2e-4
    df = _quiet(m.analyze_dynamic, 8 * 900, 900, 49.0, draw, np.full(8, -25.0))
    assert (df["hp_stop_reason"] == STOP_PRESSURE_RATIO_LIMIT).sum() >= 6
    assert df["T_tank_w [°C]"].iloc[4] < 50.0 and df["T_tank_w [°C]"].iloc[-1] == pytest.approx(51.719, abs=STOP_TOL_K)


# ---------------------------------------------------------------------------
# a source that follows the run (#362)
# ---------------------------------------------------------------------------


#: How much colder the source of these tests is at the end of a full step than without a run [K].
DROP_K = 10.0


def _follow(duty_of, **step):
    """One step of a 100 L tank whose cycle delivers ``duty_of(T_C, run time)`` [W]; the run, cycle and what was asked."""
    C, dt = 4.18e5, 3600.0
    step = {"T_start_K": 273.15 + 40.0, "T_lower": 45.0, "T_upper": 50.0, "loss": 0.0, "binding": None, **step}
    step.setdefault("source_drop_K", lambda cycle, solved_for, runs_for, first: DROP_K * (runs_for - solved_for))
    loss, binding = step.pop("loss"), step.pop("binding")
    asked = []

    def solve(T_C, fraction):
        asked.append((T_C, fraction))
        q = duty_of(T_C, fraction)
        reason = "none" if q > 0.0 else "source_fluid_freezing"
        row = {"Q_ref_tank [W]": q, "E_tot [W]": 1000.0, "hp_is_on": q > 0.0, "failure_reason": reason}
        return {**row, "capacity_binding": binding}

    T_start = step["T_start_K"]
    run, cycle = dc.resolve_step_operation(
        call_start=True,
        running_prev=True,
        phase_age_s=0.0,
        scheduled=True,
        dt=dt,
        C_curr=C,
        C_next=C,
        C_tank=C,
        residual_free=lambda T_K: T_K - T_start + dt * loss / C,
        solve_cycle=solve,
        Q_request=8000.0,
        **step,
    )
    return run, cycle, asked


@pytest.mark.parametrize(
    ("binding", "tolerance_K"), [(None, dc.SOURCE_MATCH_TOL_K), ("source_fluid_freezing", dc.FREEZE_MATCH_TOL_K)]
)
def test_a_cycle_is_solved_for_the_run_time_it_gives(binding, tolerance_K):
    """A duty that falls as the run cools its source: the run time asked for is the run time delivered.

    Closer where the cycle is on the source's freezing limit, which the longer run would pass.
    """
    run, cycle, asked = _follow(lambda T, f: 6000.0 - 3000.0 * f, binding=binding)
    assert 1 < len(asked) <= 6
    assert DROP_K * (run.runtime_fraction - asked[-1][1]) <= tolerance_K
    # 10 K of 4.18e5 J/K in the run: f (6000 - 3000 f) 3600 = 4.18e6
    f = 1.0 - math.sqrt(1.0 - 2.0 * 4.18e6 / (3600.0 * 6000.0))
    assert run.runtime_fraction == pytest.approx(f, abs=2.0 * tolerance_K / DROP_K)


@pytest.mark.parametrize("T_first", [54.0, 55.0, 56.0])
def test_a_run_that_jumps_over_its_cycles_temperature_takes_the_hotter_tank(T_first):
    """A reduced duty changes in steps, and an hour of run turns one of 50 W into 0.2 K of its mean.

    No cycle is at the mean of its own run there. The one kept is that of the tank just above the step,
    whose run is the colder one: the cycle then credits no heat of a colder tank.
    """
    step_at_C = 55.1525

    def solve(tank_C):
        q = 4200.0 if tank_C < step_at_C else 4150.0
        return {"Q_ref_tank [W]": q, "hp_is_on": True, "failure_reason": "none"}

    def events(q):
        run = _follow(lambda T, f: 8000.0)[0]
        return dataclasses.replace(run, T_on_mean_C=55.264 if q > 4175.0 else 55.053)

    run, cycle, T_C = dc._cycle_at_its_mean(events, solve, T_first)
    assert cycle["Q_ref_tank [W]"] == 4150.0 and run.T_on_mean_C == 55.053
    assert step_at_C <= T_C <= step_at_C + dc.RUN_MEAN_TOL_K


def test_a_cycle_that_delivers_its_request_is_solved_once():
    _, _, asked = _follow(lambda T, f: 8000.0)
    assert len(asked) == 1


def test_a_step_that_runs_past_the_last_stop_is_resolved_from_its_first_events():
    """The stop of an earlier step says where to look first. Where none ends this one, it leaves no trace."""

    def drop_K(cycle, solved_for, runs_for, first):
        return 0.0 if first else 0.1 * (runs_for - solved_for)

    stop = OperatingStop()
    stop.find(_limit_at(43.0)[0], 40.0, 50.0, DISCHARGE_TEMP_ABOVE_MAX)
    assert stop.last_C == 43.0
    step = dict(T_upper=70.0, source_drop_K=drop_K)
    run, cycle, asked = _follow(lambda T, f: 3000.0 - T - f, operating_stop=stop, **step)
    alone, same, asked_alone = _follow(lambda T, f: 3000.0 - T - f, **step)
    assert len(asked) > len(asked_alone) and asked[-len(asked_alone) :] == asked_alone
    assert (run, cycle) == (alone, same)


def test_a_step_between_two_runs_takes_the_cycle_of_the_longer():
    """Just below the upper bound: with a little more duty the tank gets there and rests, with less it runs on.

    No run agrees with its cycle. The cycle kept was solved for a run at least as long as the one it
    gives, so its source is not warmer than the run leaves it. Each run time costs one cycle, or two where
    the run it gives has another mean than the run before.
    """
    step = dict(T_start_K=273.15 + 49.95, loss=7000.0)
    run, cycle, asked = _follow(lambda T, f: 7300.0 if f > 0.99 else 6500.0, **step)
    assert len({f for _, f in asked}) <= dc._RUN_TIME_PASSES and len(asked) <= 1.5 * dc._RUN_TIME_PASSES
    assert asked[-1][1] >= run.runtime_fraction
    assert cycle is not None and cycle["Q_ref_tank [W]"] == 7300.0


def _matched(run_time_given, fraction, drop_K=DROP_K, off=None, binding=None, above_freezing_K=math.inf):
    """:func:`match_run_time` for a step that runs ``run_time_given(f)`` on the source of ``f``; its trial and the asked.

    The trial is one of those judged, not another for the same run time: that one need not be the same step.
    ``drop_K`` and ``above_freezing_K`` may depend on the run time the cycle is solved for.
    """
    trials = []
    of = lambda value, f: value(f) if callable(value) else value  # noqa: E731

    def solved_for(f):
        given = run_time_given(f)
        row = {"Q_ref_tank [W]": 1000.0, "hp_is_on": True, "failure_reason": "none", "capacity_binding": binding}
        if given <= 0.0:
            row = {"Q_ref_tank [W]": 0.0, "hp_is_on": False, "failure_reason": off}
        trials.append(dc.SourceTrial(given, row | {"solved for": f}, f))
        return trials[-1]

    def drop(cycle, a, b, first):
        return of(drop_K, cycle["solved for"]) * (b - a)

    trial = dc.match_run_time(solved_for, fraction, drop, None, lambda c: of(above_freezing_K, c["solved for"]))
    asked = [one.step for one in trials]
    assert any(trial is one for one in trials) and len(asked) == len(set(asked))
    return trial, asked


@pytest.mark.parametrize("fraction", [0.02, 0.4, 0.95])
def test_the_run_time_is_found_from_either_side(fraction):
    """A longer run gives a longer one (less duty) or a shorter one (a lower stop): both close on the one it gives."""
    for given, expected in (
        (lambda f: 0.3 + 0.55 * f, 2.0 / 3.0),
        (lambda f: 0.9 - 1.4 * f if f < 0.6 else 0.06, 0.375),
    ):
        trial, asked = _matched(given, fraction)
        assert trial.step == pytest.approx(expected, abs=3e-3) and len(asked) <= 9


@pytest.mark.parametrize(("drop_K", "solved_below"), [(DROP_K, False), (-DROP_K, True)])
def test_a_step_between_two_runs_never_leaves_a_colder_source_than_its_cycle_had(drop_K, solved_below):
    """Solved for less than 0.45 of the step it runs for 0.5, for more only for 0.41: no run gives itself.

    After a step of more heat a borehole recovers, and the longer run leaves it warmer (``-DROP_K``). The trial
    taken for that of the longer run then ran for less, and left the loop 0.11 K below its freezing limit.
    """
    trial, asked = _matched(lambda f: 0.5 if f < 0.45 else 0.41, 0.3, drop_K, binding="source_fluid_freezing")
    assert (trial.step < 0.45) is solved_below and trial.runs_for == (0.5 if solved_below else 0.41)
    assert drop_K * (trial.runs_for - trial.step) < 0.0


def test_the_liquid_of_a_recovering_borehole_stays_at_its_freezing_limit():
    """A half-hour with a fifth of the heat of the one before, to a stop: the loop was left below its limit."""
    options = dict(ref="R32", N_1=1, N_2=1, H_b=40.0, Ts=2.6, T_dis_max=108.0, min_off_time_s=600.0)
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, tank_model="hybrid", **options, **BAND)
    df = _charge(m, 1800, 33.5, 5.0, hours=1, draw=np.array([8.2e-5, 0.0]))
    assert df["capacity_binding"].tolist() == ["source_fluid_freezing"] * 2 and df["runtime_fraction [-]"].iloc[1] < 0.6
    assert df["T_bhe_f_in_running [°C]"].min() >= m.source_fluid.limit_C - 0.0125


def test_a_run_no_source_carries_is_off_at_its_freezing_limit_and_shortened_at_another():
    """Beyond 0.5 of the step no cycle runs, below it the run would be longer than that."""

    def given(f):
        return 0.7 if f < 0.5 else 0.0

    trial, _ = _matched(given, 0.2, off="source_fluid_freezing")
    assert not trial.runs
    trial, _ = _matched(given, 0.2, off="discharge_temp_above_max")
    assert trial.runs and 0.49 < trial.step < 0.5
    # Nor one that the freezing limit holds to its duty: run for longer than that, it would pass the limit.
    trial, _ = _matched(given, 0.2, off="discharge_temp_above_max", binding="source_fluid_freezing")
    assert not trial.runs
    # Nor one of another limit that takes the source there: an hour of it left the loop 0.70 K below.
    for spare_K, runs in ((0.19 * DROP_K, False), (0.21 * DROP_K, True)):
        trial, _ = _matched(given, 0.2, off="pr_above_max", above_freezing_K=spare_K)
        assert trial.runs is runs


def test_a_source_near_its_freezing_limit_is_matched_as_closely_as_one_on_it():
    """To the rest of the way down, and no closer than a cycle on the limit: the loop was left 0.016 K below it."""
    for spare_K, tolerance_K in ((math.inf, dc.SOURCE_MATCH_TOL_K), (0.005, 0.005), (-0.004, dc.FREEZE_MATCH_TOL_K)):
        for fraction in (0.3, 0.5, 0.62, 0.664):
            trial, _ = _matched(lambda f: 0.3 + 0.55 * f, fraction, above_freezing_K=spare_K)
            assert DROP_K * (trial.runs_for - trial.step) <= tolerance_K


def test_of_two_runs_with_none_between_the_one_above_the_freezing_limit_is_taken():
    """Both cool the source they were solved for. The one that cools it less ended 0.022 K below the limit."""
    shorter_K, longer_K = (lambda f: 0.003 + 0.5 * (0.45 - f)), (lambda f: 2.0 + f - 0.45)
    trial, _ = _matched(
        lambda f: 0.5 if f < 0.45 else 0.41,
        0.3,
        lambda f: 0.5 if f < 0.45 else -1.0,
        above_freezing_K=lambda f: shorter_K(f) if f < 0.45 else longer_K(f),
    )
    assert trial.step >= 0.45


def test_a_run_that_just_stays_above_the_freezing_limit_is_found():
    """Half the step gives itself, 0.0002 K above the limit, and no cycle runs for a little more."""
    given = lambda f: min(1.0, 1.5 - 2.0 * f) if f <= 0.5001 else 0.0  # noqa: E731
    trial, _ = _matched(given, 0.3, 1.0, off="pr_above_max", above_freezing_K=lambda f: 0.5002 - f)
    assert trial.runs_for == pytest.approx(0.5, abs=0.003) and trial.runs_for - trial.step <= 0.004


def test_a_run_time_that_creeps_up_is_reached():
    """Each trial runs for 0.01 of the step more than the one before, up to 0.705 of it.

    Left where the trials ended, a run took the liquid of a loop 0.34 K below its freezing limit.
    """
    trial, _ = _matched(lambda f: f + 0.01 if f < 0.7 else 1.41 - f, 0.1)
    assert trial.step == pytest.approx(0.705, abs=0.003)


def test_the_run_time_that_creeps_to_its_own_is_not_passed_by():
    """The seventh trial is the run that gives itself, from below and, on a source that recovers, from above."""
    trial, _ = _matched(
        lambda f: min(f + 0.0625, 0.5 + 5.0 * (0.5 - f)) if f <= 0.5 else 0.1,
        0.125,
        lambda f: 10.0 if f <= 0.5 else -10.0,
        above_freezing_K=lambda f: 0.001 + 10.0 * abs(0.5 - f),
    )
    assert trial.step == trial.runs_for == 0.5
    trial, _ = _matched(
        lambda f: max(0.5, f - 0.0625) if f >= 0.4 else 0.0,
        0.875,
        -1.0,
        off="source_fluid_freezing",
        above_freezing_K=lambda f: f - 0.4,
    )
    assert trial.step == trial.runs_for == 0.5


@pytest.mark.parametrize(("just_above", "expected"), [(0.45, 0.45), (0.0, None)])
def test_a_run_between_a_refused_one_and_one_that_is_too_short_is_found(just_above, expected):
    """A source that recovers is colder after a short run: refused there, a longer one may still give itself.

    From 0.9 of the step each run is 0.06 shorter than its own, and the search steps past the runs of 0.40 to 0.46
    that are not, to where the liquid is too cold. Where there are none, no run is one the source carries.
    """

    def given(f):
        return 0.0 if f <= 0.4 else max(just_above, f - 0.06) if f <= 0.46 else f - 0.06

    trial, asked = _matched(given, 0.9, -1.0, off="source_fluid_freezing", above_freezing_K=lambda f: max(0.0, f - 0.4))
    assert trial.runs is (expected is not None) and len(asked) <= 25
    if expected is not None:
        assert trial.step == pytest.approx(expected, abs=dc.SOURCE_MATCH_TOL_K) and min(asked) < 0.4


def test_no_run_below_the_freezing_limit_is_returned_while_a_safe_one_is_known():
    """Of random steps with jumps, creeps and gaps: the limit holds, or nothing that was tried holds it."""
    for seed in range(300):
        rng = np.random.default_rng(seed)
        edges = np.sort(rng.uniform(0.0, 1.0, 3))
        level, slope = rng.uniform(0.0, 1.0, 4), rng.uniform(-3.0, 1.2, 4)
        response = rng.choice([-10.0, 1.0, 10.0], 4)
        response = np.abs(response) if seed % 2 else response
        of = lambda f: int(np.searchsorted(edges, f))  # noqa: B023, E731
        given = lambda f: float(np.clip(level[of(f)] + slope[of(f)] * (f - 0.5), 0.0, 1.0))  # noqa: B023, E731
        drop = lambda f: float(response[of(f)])  # noqa: B023, E731
        spare = lambda f: max(0.0, 0.3 + drop(f) * 0.1 * (0.5 - f))  # noqa: B023, E731
        start = float(rng.uniform(0.02, 1.0))
        trial, asked = _matched(given, start, drop, off="pr_above_max", above_freezing_K=spare)
        below = [drop(f) * (given(f) - f) - spare(f) for f in asked]  # noqa: B023
        if trial.runs and below[asked.index(trial.step)] > dc.FREEZE_MATCH_TOL_K:
            assert all(given(f) > 0.0 for f in asked) and min(below) > dc.FREEZE_MATCH_TOL_K, seed
        assert len(asked) < dc._RUN_TIME_PASSES, seed


def test_a_step_its_source_carries_is_not_left_off():
    """Random sources that a longer run leaves colder, or warmer, and that are too cold for a cycle below a level.

    The run time varies with the source alone, and by less than the run that makes the difference, so that one at most
    gives itself. Where a scan finds it the search does, from wherever it starts: also where the first trials are
    refused.
    """
    carried = 0
    for seed in (*range(600), 27754, 42095):  # the last two close on a refused trial with one short of its own
        rng = np.random.default_rng(seed)
        drop_K, warmest = float(rng.uniform(-4.0, 4.0)), float(rng.uniform(-3.0, 3.0))
        level, slope = float(rng.uniform(0.05, 1.0)), float(rng.uniform(-3.0, 0.9)) / -drop_K

        def above_freezing(f, drop_K=drop_K, warmest=warmest):
            return warmest - drop_K * f

        def given(f, level=level, slope=slope, above_freezing=above_freezing):
            spare = above_freezing(f)
            return 0.0 if spare < 0.0 else min(1.0, max(0.01, level + slope * spare))

        start = float(rng.choice([dc._RUN_TIME_MIN, rng.uniform(0.01, 1.0)]))
        off = "source_fluid_freezing" if seed % 2 else "discharge_temp_above_max"
        trial, asked = _matched(
            given, start, drop_K, off=off, above_freezing_K=lambda f, spare=above_freezing: max(0.0, spare(f))
        )
        scan = np.linspace(dc._RUN_TIME_MIN, 1.0, 400)
        longer = np.array([given(f) - f if given(f) > 0.0 else np.nan for f in scan])
        one_gives_itself = (longer[:-1] >= 0.0) & (longer[1:] <= 0.0)
        if one_gives_itself.any() or longer[-1] == 0.0:
            carried += 1
            assert trial.runs, seed
        assert len(asked) <= 25, seed
    assert carried > 250


class _LinearGround:
    """A ground whose liquid cools in proportion to the length of the run, from above where it was before the step."""

    fluid_referenced = True

    def __init__(self, slope, offset):
        self.slope, self.offset = slope, offset

    def reset(self, n_steps, time_arr, dt_s=None):
        self.dt_s = dt_s

    def preview_wall_temperature_rise(self, n, time_arr, q_unit, window_s=None):
        share = 1.0 if window_s is None else window_s / self.dt_s
        return q_unit * (self.slope * share - self.offset)

    def wall_temperature_rise(self, n, time_arr, q_unit):
        return self.preview_wall_temperature_rise(n, time_arr, q_unit)


@pytest.mark.parametrize(("slope", "rps_min"), [(2.599, 30.0), (2.6016, 30.0)])
def test_a_ground_source_step_whose_run_time_creeps_up_runs_above_its_freezing_limit(slope, rps_min):
    """Each trial runs a little longer than the one before, and a little further on no cycle runs: it stayed off."""
    tank = dict(T_tank_w_lower_bound=46.0, T_tank_w_upper_bound=50.0, condensing_limit_control="stop")
    field = dict(N_1=1, N_2=1, H_b=100.0, Ts=12.0, ground_flow_ref_lpm=250.0, E_pmp=60.0)
    options = dict(T_dis_max=None, PR_cycle_max=15.0, rps_min=rps_min, **tank, **field)
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, **options)
    offset = m.R_b - 50.0 / (m.dV_b_f_m3s * m.source_fluid.rho * m.source_fluid.cp)
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, ground_coupler=_LinearGround(slope, offset), **options)
    row = _charge(m, 3600, 40.0, 5.0).iloc[0]
    assert row["runtime_fraction [-]"] == pytest.approx(0.397, abs=3e-3)
    assert row["Q_ref_tank [W]"] == pytest.approx(1177.0, rel=2e-3)
    assert -0.0125 <= row["T_bhe_f_in_running [°C]"] - m.source_fluid.limit_C < 0.02


def test_a_run_shorter_than_any_source_is_told_by_is_solved_once():
    trial, asked = _matched(lambda f: 2.5e-5, 0.3, 4.0, binding="source_fluid_freezing", above_freezing_K=0.0)
    assert trial.runs and len(asked) <= 2
    # A source that answers the sharpest to the first moments of a run is told by it.
    trial, asked = _matched(lambda f: 2.5e-5, 0.3, lambda f: 400.0, "source_fluid_freezing", above_freezing_K=0.0)
    assert trial.step == trial.runs_for and len(asked) <= 3


def test_a_run_a_little_shorter_than_one_too_long_for_its_source_is_found():
    """Two trials 0.0015 K apart, one that would take the liquid below its limit and one refused: a run is between."""

    def given(f):
        return f + 20.0 * (0.5 - f) if f < 0.5 else 0.0

    trial, _ = _matched(given, 0.4985, 1.0, off="pr_above_max", above_freezing_K=0.0005)
    assert trial.runs and trial.runs_for - trial.step <= dc.FREEZE_MATCH_TOL_K


def test_the_run_time_is_found_above_a_refused_stretch():
    """Short runs are too long for their source, those of 0.2 to 0.5 of the step refused, and 0.7 gives itself."""

    def given(f):
        return 0.9 if f < 0.2 else 0.0 if f < 0.5 else 0.7 if f < 0.72 else 0.3

    trial, _ = _matched(given, 0.9, off="source_fluid_freezing")
    assert trial.step == pytest.approx(0.7, abs=1e-3)


def test_no_run_is_looked_for_beyond_the_step():
    trial, asked = _matched(lambda f: 1.2, 0.3)
    assert trial.step == 1.0 and asked == [0.3, 1.0]


@pytest.mark.parametrize("tank_model", ["lumped", "stratified"])
def test_the_search_is_told_how_far_the_liquid_is_above_its_freezing_limit(tank_model, monkeypatch):
    spares = []
    search = dc.match_run_time

    def told(solved_for, fraction, source_drop_K, first=None, above_freezing_K=None):
        trial = search(solved_for, fraction, source_drop_K, first, above_freezing_K)
        if trial.runs:
            spares.append((above_freezing_K(trial.cycle), trial.cycle["T_bhe_f_in [°C]"]))
        return trial

    monkeypatch.setattr(dc, "match_run_time", told)
    monkeypatch.setattr(gshpb, "match_run_time", told)
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, tank_model=tank_model, **COLD_FIELD)
    _charge(m, 900, 40.0, 5.0)
    assert spares and all(spare == liquid - m.source_fluid.limit_C for spare, liquid in spares)


def test_a_tank_that_cools_towards_its_stop_and_does_not_reach_it_is_refused_and_not_stopped():
    """An hour of 140 L on 20 m of borehole: the tank ends 0.003 K above its stop, off, and read as charged to it."""
    limits = dict(T_dis_max=97.0, min_on_time_s=600.0, condensing_limit_control="stop")
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, ref="R32", Ts=-1.7, N_1=1, N_2=1, H_b=20.0, **limits, **BAND)
    row = _charge(m, 3600, 51.1, 5.0, draw=np.array([3.9e-5])).iloc[0]
    assert not row["hp_is_on"] and row["T_tank_w [°C]"] < 31.0
    assert row["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX and not isinstance(row["hp_stop_reason"], str)


def test_a_layered_tank_that_cools_towards_its_stop_is_refused_too():
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, ref="R32", Ts=-0.2, tank_model="hybrid", condenser_node=3)
    row = _charge(m, 1800, 62.0, 5.0, draw=np.array([4.6e-5, 7.4e-5])).iloc[0]
    assert not row["hp_is_on"] and row["T_tank_w [°C]"] < 42.0
    assert row["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX and not isinstance(row["hp_stop_reason"], str)


def test_a_tank_at_its_stop_is_told_from_one_that_cools_towards_it():
    step = 1.0 / STOP_GRID_PER_K
    assert cools_short_of(30.0, 50.0, 30.0 + 0.5 * step)
    assert not cools_short_of(30.0, 50.0, 29.9)  # it gets there, and the compressor starts
    assert not cools_short_of(30.0, 30.0 + step, 30.0 + 0.5 * step)  # a charge held or resting at its stop


def test_a_run_near_the_freezing_limit_is_matched_closely_on_a_short_borehole():
    """20 m, 900 s steps: matched to 1/64 K like a run far from the limit, the liquid ended 0.016 K below it."""
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, ref="R32", Ts=13.5, N_1=1, N_2=1, H_b=20.0)
    df = _charge(m, 900, 54.7, 5.0, hours=0.75, draw=np.array([6.8e-5, 0.0, 0.0]))
    assert df["T_bhe_f_in_running [°C]"].min() >= m.source_fluid.limit_C - 0.0125


@pytest.mark.parametrize(("drop_K", "trials"), [(DROP_K, 2), (-DROP_K, 3), (-0.01, 3), (-0.001, 2)])
def test_the_whole_step_is_tried_only_if_its_source_could_be_warmer(drop_K, trials):
    """A refused cycle costs the most to solve, and a step without one is often followed by more of them."""
    trial, asked = _matched(lambda f: 0.0, 0.3, drop_K, off="source_fluid_freezing")
    assert not trial.runs and len(asked) == trials


def test_two_refusals_below_a_run_do_not_end_the_search():
    """A source coldest after 0.65 of the step: the refused trial at 0.5 took the place of the run at 0.9."""

    def solve(f):
        cycle = {"Q_ref_tank [W]": 3000.0, "hp_is_on": True}
        return dc.SourceTrial(0.0, None, f) if f < 0.6 else dc.SourceTrial(0.8 if f <= 0.8 else 0.1, cycle, f)

    trial = dc.match_run_time(solve, 0.9, lambda cycle, a, b, first: (b - 0.65) ** 2 - (a - 0.65) ** 2)
    assert trial.runs_for == 0.8 and trial.step == pytest.approx(0.8, abs=0.05)


@pytest.mark.parametrize(
    ("tank_model", "Ts", "band", "heat_W"),
    [("lumped", 4.53, (53.0, 55.35), 1661.4), ("stratified", 4.636, (45.0, 47.0), 1665.8)],
)
def test_a_half_hour_a_recovering_borehole_just_carries_is_run(tank_model, Ts, band, heat_W):
    """The liquid is 0.010 K warmer for the whole step; of a layered tank the first trial had moved on to it, refused."""
    bounds = dict(zip(("T_tank_w_lower_bound", "T_tank_w_upper_bound"), band, strict=True))
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, N_1=1, N_2=1, H_b=20.0, Ts=Ts, tank_model=tank_model, **bounds)
    row = _charge(m, 1800, 15.0, 5.0, hours=1, draw=np.array([1e-4, 0.0])).iloc[1]
    assert row["runtime_fraction [-]"] == 1.0 and row["Q_ref_tank [W]"] == pytest.approx(heat_W, rel=0.005)
    assert row["T_bhe_f_in_running [°C]"] >= m.source_fluid.limit_C - 0.0125


@pytest.mark.parametrize(("H_b", "fraction", "heat_W"), [(20.0, 1.0, 1759.4), (40.0, 0.274, 645.9)])
def test_a_recovering_borehole_that_refuses_a_short_run_carries_a_longer_one(H_b, fraction, heat_W):
    """The half-hour after one at the nameplate duty: the liquid is too cold for a short run and recovers in a long one."""
    tank = dict(T_tank_w_lower_bound=48.0, T_tank_w_upper_bound=50.0)
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, N_1=1, N_2=1, H_b=H_b, Ts=4.0, **tank)
    row = _charge(m, 1800, 40.0, 5.0, hours=1, draw=np.array([6e-5, 0.0])).iloc[1]
    assert row["runtime_fraction [-]"] == pytest.approx(fraction, abs=0.01)
    assert row["Q_ref_tank [W]"] == pytest.approx(heat_W, rel=0.03)
    assert row["T_bhe_f_in_running [°C]"] >= m.source_fluid.limit_C - 0.0125


def test_liquid_at_zero_degrees_has_its_distance_from_the_freezing_limit():
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler)
    running = {"Q_ref_tank [W]": 4000.0, "hp_is_on": True}
    assert m._above_freezing_K(running | {"T_bhe_f_in [°C]": 0.0}) == -m.source_fluid.limit_C
    assert m._above_freezing_K(running) == math.inf


@pytest.mark.parametrize(
    ("limits", "T_source", "T_tank", "runs"),
    [
        (dict(ref="R32", T_dis_max=120.0, PR_cycle_max=5.0), -7.4, 36.5, False),
        (dict(ref="R290", T_dis_max=90.0), -7.0, 54.5, True),
    ],
)
def test_the_question_of_the_search_is_answered_as_the_cycle_is_solved(limits, T_source, T_tank, runs):
    """Between two limits a narrow band of duties is left, and the search for the largest may miss it, or the quick one.

    A stop found by a question the cycle does not bear out left the compressor off through the step.
    """
    m = _quiet(tmhp.WaterSourceHeatPumpBoiler, source_fluid="MEG-25%", Ts=-6.5, **limits)
    m._T_source_w_step_K = T_source + 273.15
    clock = dict(n=0, current_time_s=0.0, current_hour=0.0, hour_of_day=0.0, activation_flags={}, tank_level=1.0)
    still = dict(T0=5.0, T0_K=278.15, dV_mix_w_out=0.0, I_DN=0.0, I_dH=0.0, T_sup_w_K=288.15)
    ctx = dc.StepContext(**clock, **still, T_tank_w_K=T_tank + 273.15)
    assert (dc.delivered_tank_heat(_quiet(m._solve_cycle_at, ctx, T_tank)) > 0.0) is runs
    assert (_quiet(m._refusal_at, ctx, T_tank) is None) is runs


def test_a_step_refused_for_freezing_below_its_stop_says_so():
    """The tank cools to the stop, and a draw takes it below, where the loop's liquid would freeze: no stop held it.

    The row was that of a charge that ended at the pressure ratio's stop, of a tank that fell by 26 K in the hour.
    """
    run, cycle, _ = _follow(
        lambda T, f: 4000.0 if T > 42.9 else 0.0,
        T_start_K=273.15 + 44.0,
        loss=9000.0,
        operating_stop=OperatingStop(),
        refusal_at=lambda T, f: PR_ABOVE_MAX if T > 43.0 else None,
    )
    row = dc.step_hp_result(run, cycle, lambda: {"failure_reason": "none", "hp_is_on": False}, ())
    assert row["failure_reason"] == "source_fluid_freezing" and row["runtime_fraction [-]"] == 0.0
    assert dc.in_step_stop_reason(run, 90.0) is None and run.call_end


def test_a_run_time_refused_for_freezing_is_followed_by_a_shorter_one():
    """The first run time asked about is not the only one: a shorter run leaves a warmer source, which carries it."""

    def given(f):
        return 0.058 if f < 0.1 else 0.0

    trial, asked = _matched(given, 0.145, off="source_fluid_freezing")
    assert trial.runs_for == 0.058 and trial.step == pytest.approx(0.058, abs=2e-3) and len(asked) <= 4
    # Where the shortest is refused too, that one is the last asked about.
    trial, asked = _matched(lambda f: 0.0, 0.145, off="source_fluid_freezing")
    assert not trial.runs and asked == [0.145, dc._RUN_TIME_MIN]


def test_a_stop_the_source_carries_for_a_short_run_only_is_reached():
    """Refused for freezing from a tenth of the step on; for less, 2000 W up to 41 degC: 418 kJ, in 209 s."""
    row = {"E_tot [W]": 1000.0, "hp_is_on": True, "failure_reason": "none", "capacity_binding": None}

    def refusal(T_C, f):
        return "source_fluid_freezing" if f >= 0.1 else PR_ABOVE_MAX if T_C > 41.0 else None

    def solve(T_C, f):
        why = refusal(T_C, f)
        if why is None:
            return {**row, "Q_ref_tank [W]": 2000.0, "pr_cmp [-]": 10.9, "T_ref_cmp_out [°C]": 90.0}
        return {**row, "Q_ref_tank [W]": 0.0, "hp_is_on": False, "failure_reason": why}

    C, T_start = 4.18e5, 273.15 + 40.0
    run, cycle = dc.resolve_step_operation(
        T_start_K=T_start,
        call_start=True,
        running_prev=True,
        phase_age_s=0.0,
        scheduled=True,
        T_lower=45.0,
        T_upper=50.0,
        dt=3600.0,
        C_curr=C,
        C_next=C,
        C_tank=C,
        residual_free=lambda T_K: T_K - T_start,
        solve_cycle=solve,
        Q_request=8000.0,
        operating_stop=OperatingStop().within(135.0, 11.0),
        refusal_at=refusal,
        source_drop_K=lambda cycle, solved_for, runs_for, first: DROP_K * (runs_for - solved_for),
    )
    assert cycle is not None and cycle["Q_ref_tank [W]"] == 2000.0
    assert run.runtime_fraction * 3600.0 == pytest.approx(C / 2000.0, rel=1e-6)
    assert run.limit_stop and run.limit_stop_reason == STOP_PRESSURE_RATIO_LIMIT


def test_the_ground_loop_stays_at_its_freezing_limit_in_the_step_that_runs():
    """#362: 1 x 40 m, 12 h of draws a day. The loop was 0.2 K below the limit the duty had been cut to keep.

    A cycle that met the limit at 50 minutes of run delivered less, ran the full hour and cooled
    the loop to -8.14 degC; the limit is -7.97 degC.
    """
    n = 11 * 24
    hour = np.arange(n) % 24
    draw = np.where(((hour >= 6) & (hour < 9)) | ((hour >= 17) & (hour < 22)), 4e-3 / 60.0, 0.0)
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, N_1=1, N_2=1, H_b=40.0)
    df = _charge(m, 3600, 55.0, 5.0, hours=n, draw=draw)
    coldest = df["T_bhe_f_in_running [°C]"]
    assert (df["capacity_binding"] == "source_fluid_freezing").sum() > 20
    assert coldest.min() >= m.source_fluid.limit_C - FREEZE_TOL_K - dc.FREEZE_MATCH_TOL_K
    assert coldest.min() == pytest.approx(m.source_fluid.limit_C, abs=0.012)  # it runs at the limit, not short of it


def test_a_shorter_borehole_keeps_the_same_limit():
    """On 20 m an hour of run cools the loop by 18 K, so half a percent of the step is 0.09 K of it.

    Judged by the run time alone (0.005 of the step) the loop was 0.06 K below its limit; before, 0.53 K.
    """
    m = _quiet(tmhp.GroundSourceHeatPumpBoiler, N_1=1, N_2=1, H_b=20.0)
    df = _charge(m, 3600, 55.0, 5.0, hours=7, draw=np.array([1, 2, 3, 4, 5, 1, 2]) * 1e-5)
    assert df["capacity_binding"].iloc[-1] == "source_fluid_freezing" and df["runtime_fraction [-]"].iloc[-1] < 0.5
    assert df["T_bhe_f_in_running [°C]"].min() >= m.source_fluid.limit_C - FREEZE_TOL_K - dc.FREEZE_MATCH_TOL_K


def test_the_reasons_a_stop_can_have():
    assert dc.STOP_REASON_OF_LIMIT[CONDENSING_TEMP_ABOVE_MAX] == dc.STOP_CONDENSING_LIMIT
    assert {STOP_DISCHARGE_LIMIT, STOP_PRESSURE_RATIO_LIMIT} == {"discharge_limit", "pressure_ratio_limit"}
