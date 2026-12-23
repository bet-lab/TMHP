"""A request the discharge-temperature limit refuses only because it is small.

At a large lift the isentropic efficiency falls towards low speed. Before the
compressor reaches its minimum speed the discharge then runs above
``T_dis_max``, while larger duties run.

Such a request has no operating point, and is answered with the unit off for
that limit: ``failure_reason == "discharge_temp_above_max"``, the whole request
unmet, ``Q_min [W]`` NaN. No larger duty is run in its place, and no smallest
duty is searched for it (#278: no minimum output is set beforehand,
``tmhp.min_capacity``). A request at a duty that runs runs. The search for
the smallest duty that runs there (:func:`raise_duty_within_envelope`) is kept
for a boiler's tank control, and is tested on a stand-in machine at the end.

The scenarios are pinned on the machines a bare constructor built before the
catalogue default inputs, with the compressor efficiency maps of 2026-11-21
(``tests/conftest.py``, marker ``earlier_defaults``): where the discharge
limit is met depends on the efficiency map. The mechanism is the library's
and does not.

On those maps the isentropic efficiency falls towards low speed by only a
few per cent (#222), so with the protection limits (135 degC, R32 150 degC)
the band is narrow: R134a discharges at 115 degC at most before the
pressure-ratio limit, and the source boilers' discharge rises with the duty.
The boiler scenarios therefore take the envelope of a unit controller that
stops the compressor at a discharge temperature of 99-102 degC
(:data:`CONTROLLER_ENVELOPE`). The air-to-air unit has no such band on these
maps with a dry suction at its 5 K superheat (#357): where the discharge
limit refuses its small duties it refuses its larger ones too (with R717 at
-30 degC every duty). Its test is the off row a refused request gives, in a
steady and a dynamic run; with the optional discharge-temperature control
(``x_suction_min=0.9``) the same unit has the band, and runs its larger duties.
"""

import contextlib
import io
import math
import warnings

import numpy as np
import pytest

from tmhp import (
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPumpBoiler,
    WaterSourceHeatPumpBoiler,
)
from tmhp.compressor_envelope import (
    DISCHARGE_TEMP_ABOVE_MAX,
    DISCHARGE_TOL_K,
    raise_duty_within_envelope,
    reduce_duty_within_envelope,
)
from tmhp.min_capacity import BELOW_MIN_CAPACITY, MIN_CAPACITY_KEY

from ._expected_warnings import DYNAMIC_COMPRESSOR_OFF, ENVELOPE_BELOW_SET_POINT

pytestmark = [
    pytest.mark.earlier_defaults,
    pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT, DYNAMIC_COMPRESSOR_OFF),
]  # scenarios pinned on the earlier default machine: tests/conftest.py

#: A unit controller's discharge limit: the compressor stops at 99 degC.
#: (100 degC until #274: on the default maps the cold floor then sat 0.8 rev/s above the speed floor,
#: which this scenario needs well above it.)
CONTROLLER_ENVELOPE = dict(T_dis_max=99.0)
#: R134a air-source boiler with that envelope: the discharge limit refuses the
#: small duties, and continuous operation begins at 1.7 kW (18 rev/s, the speed floor 15 rev/s).
COLD = dict(T_tank_w=60.0, T0=-12.0)
#: The same unit where its floor frosts the coil: 3.5 kW (35 rev/s). The frost model loads the coil by the
#: duty that runs, and the 1.7 kW floor of ``COLD`` (an eighth of the nameplate) leaves it above the frost
#: point of the air.
FROSTY = dict(T_tank_w=65.0, T0=-10.0)


def solve(model, Q_ref_tank, **point):
    with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("ignore")
        return model.analyze_steady(Q_ref_tank=Q_ref_tank, **point)


def solve_request_only(model, Q_ref_tank, **point):
    """The request's own solve: no duty reduction, no bottom of the range, no frost average."""
    with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("ignore")
        return model.analyze_steady.__wrapped__(model, Q_ref_tank=Q_ref_tank, **point)


@pytest.fixture(scope="module")
def unit():
    """Frost-free, so that a row's heat is the cycle's."""
    return AirSourceHeatPumpBoiler(ref="R134a", defrost=False, **CONTROLLER_ENVELOPE)


@pytest.fixture(scope="module")
def row(unit):
    return solve(unit, 750.0, **COLD)


def test_the_request_itself_is_refused_for_the_discharge_temperature(unit):
    refused = solve_request_only(unit, 750.0, **COLD)
    assert not refused["hp_is_on"] and refused["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX


def _smallest_running_duty(model, request, **point):
    """The smallest duty above ``request`` that runs at ``point`` (the tank control's search)."""
    refused = solve(model, request, **point)
    found = raise_duty_within_envelope(model, refused, lambda q: solve(model, q, **point), request)
    assert found["failure_reason"] == "none", found["failure_reason"]
    return float(found["Q_ref_tank [W]"])


def test_small_request_is_off_for_the_discharge_temperature(unit, row):
    assert not row["hp_is_on"] and row["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX
    assert row["capacity_clamped"] is None and math.isnan(row[MIN_CAPACITY_KEY])
    assert row["Q_ref_tank [W]"] == 0.0 and row["E_tot [W]"] == 0.0
    assert row["Q_request [W]"] == 750.0
    assert row["PLR_request [-]"] == pytest.approx(750.0 / unit.hp_capacity, rel=1e-12)


def test_a_larger_duty_runs_inside_the_envelope_above_the_speed_floor(unit):
    smallest = _smallest_running_duty(unit, 750.0, **COLD)
    assert 750.0 < smallest < unit.hp_capacity
    running = solve(unit, 1.02 * smallest, **COLD)
    assert running["failure_reason"] == "none" and running["capacity_clamped"] is None
    assert running["T_ref_cmp_out [°C]"] <= unit.T_dis_max + DISCHARGE_TOL_K
    assert running["cmp_rpm [rpm]"] / 60.0 > unit.rps_min + 1.0
    below = solve(unit, 0.97 * smallest, **COLD)
    assert below["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX and below["Q_ref_tank [W]"] == 0.0


def test_default_unit_with_frost_is_off_for_the_discharge_temperature_too():
    boiler = AirSourceHeatPumpBoiler(ref="R134a", **CONTROLLER_ENVELOPE)
    frosted = solve(boiler, 750.0, **FROSTY)
    assert frosted["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX and frosted["capacity_clamped"] is None
    assert frosted["Q_ref_tank [W]"] == 0.0 and math.isnan(frosted[MIN_CAPACITY_KEY])


def test_speed_floor_is_unchanged():
    """Where the minimum speed is inside the envelope it is still the lower end."""
    mild = AirSourceHeatPumpBoiler(ref="R32", defrost=False)
    row = solve(mild, 750.0, T_tank_w=40.0, T0=-15.0)
    assert row["capacity_clamped"] == "min" and row["capacity_binding"] == "compressor"
    floor = solve_request_only(mild, 750.0, T_tank_w=40.0, T0=-15.0)
    assert floor["cmp_rpm [rpm]"] / 60.0 == pytest.approx(mild.rps_min)


@pytest.mark.parametrize(
    ("cls", "ctor", "point"),
    [
        (GroundSourceHeatPumpBoiler, dict(ref="R134a"), dict(T_tank_w=70.0, T_source=-5.0, T0=10.0)),
        # Source water at -5 degC needs an antifreeze mixture: that of the ground loop.
        (
            WaterSourceHeatPumpBoiler,
            dict(ref="R134a", source_fluid="MEG-25%"),
            dict(T_tank_w=70.0, T_source=-5.0, T0=10.0),
        ),
    ],
    ids=["GSHPB", "WSHPB"],
)
def test_source_boilers_share_the_rule(cls, ctor, point):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        # The source boilers' scenario takes a 102 degC limit: at 100 degC no duty runs with the 5 K superheat
        # and the dry suction (#357), and at 104 degC the request itself runs.
        model = cls(**ctor, **{**CONTROLLER_ENVELOPE, "T_dis_max": 102.0})
    assert solve_request_only(model, 400.0, **point)["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX
    row = solve(model, 400.0, **point)
    assert row["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX and row["capacity_clamped"] is None
    assert row["Q_ref_tank [W]"] == 0.0 and math.isnan(row[MIN_CAPACITY_KEY])
    # A larger duty runs continuously, inside the envelope.
    smallest = _smallest_running_duty(model, 400.0, **point)
    above = solve(model, 1.02 * smallest, **point)
    assert above["failure_reason"] == "none" and above["capacity_clamped"] is None
    assert above["T_ref_cmp_out [°C]"] <= model.T_dis_max + DISCHARGE_TOL_K


def test_a_condition_at_which_no_duty_runs_stays_off_with_its_reason():
    """The discharge limit refuses every duty: there is no bottom of the range."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        hot = AirSourceHeatPumpBoiler(ref="R134a", defrost=False, **{**CONTROLLER_ENVELOPE, "T_dis_max": 60.0})
    # Up to the 8.4 kW the unit delivers at this condition with its 100 degC limit: above it the outdoor
    # coil refuses the request first.
    for request in (750.0, 4000.0, 8000.0):
        refused = solve(hot, request, **COLD)
        assert not refused["hp_is_on"] and refused["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX
        assert refused["Q_ref_tank [W]"] == 0.0 and math.isnan(refused[MIN_CAPACITY_KEY])
        assert refused["capacity_clamped"] is None


# ---------------------------------------------------------------------------
# AirSourceHeatPump (its own search)
# ---------------------------------------------------------------------------

#: R717 room unit: the discharge limit refuses every duty. With the optional control (suction down to quality 0.9)
#: 600 W runs at 28 rev/s and the unit delivers 1.28 kW at most (the discharge limit again).
ARCTIC = dict(T0=-30.0, T_a_room=22.0, verbose=False)


@pytest.fixture(scope="module")
def room_unit():
    return AirSourceHeatPump(ref="R717", defrost=None)


def test_air_to_air_unit_is_off_for_the_discharge_temperature(room_unit):
    refused = room_unit._optimize_operation(Q_r_iu=-200.0, T0=-30.0, T_a_room=22.0)
    assert refused.least_lift_reason == DISCHARGE_TEMP_ABOVE_MAX
    row = room_unit.analyze_steady(Q_r_iu=-200.0, **ARCTIC)
    assert not row["hp_is_on"] and row["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX
    assert row["capacity_clamped"] is None and math.isnan(row[MIN_CAPACITY_KEY])
    assert row["Q_ref_iu [W]"] == 0.0
    assert row["Q_request [W]"] == -200.0 and row["Q_unmet [W]"] == pytest.approx(200.0, rel=1e-12)
    # A larger duty is refused for the same limit: no duty is run in place of the request.
    larger = room_unit.analyze_steady(Q_r_iu=-1000.0, **ARCTIC)
    assert larger["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX and larger["capacity_clamped"] is None


def test_air_to_air_unit_with_the_control_runs_above_the_band_the_discharge_limit_refuses():
    """The optional control leaves the small duties refused and lets larger ones run, alone and in a run."""
    unit = AirSourceHeatPump(ref="R717", defrost=None, x_suction_min=0.9)
    row = unit.analyze_steady(Q_r_iu=-200.0, **ARCTIC)
    assert not row["hp_is_on"] and row["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX
    assert row["Q_ref_iu [W]"] == 0.0 and row["capacity_clamped"] is None
    running = unit.analyze_steady(Q_r_iu=-1000.0, **ARCTIC)
    assert running["failure_reason"] == "none" and running["capacity_clamped"] is None
    assert running["discharge_control"] is True and 0.9 <= running["quality_ref_cmp_in [-]"] < 1.0
    assert running["T_ref_cmp_out [°C]"] <= unit.T_dis_max + DISCHARGE_TOL_K
    assert running["cmp_rpm [rpm]"] / 60.0 > unit.rps_min + 1.0
    load = np.array([-200.0, -1000.0])
    df = unit.analyze_dynamic(2 * 3600, 3600, load, np.full(2, -30.0), np.full(2, 22.0))
    assert list(df["failure_reason"]) == [DISCHARGE_TEMP_ABOVE_MAX, "none"]
    assert list(df["discharge_control"]) == [False, True]
    assert df["E_tot [W]"].iloc[1] == pytest.approx(running["E_tot [W]"], rel=1e-9)


def test_air_to_air_default_unit_with_frost_is_off_for_the_discharge_temperature_too():
    unit = AirSourceHeatPump(ref="R717")
    frosted = unit.analyze_steady(Q_r_iu=-200.0, **ARCTIC)
    assert frosted["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX and frosted["capacity_clamped"] is None
    assert frosted["Q_ref_iu [W]"] == 0.0 and frosted["Q_unmet [W]"] == pytest.approx(200.0)


def test_air_to_air_speed_floor_is_unchanged():
    """Where the minimum speed is inside the envelope it is still the lower end."""
    mild = AirSourceHeatPump(defrost=None)
    row = mild.analyze_steady(Q_r_iu=-200.0, T0=7.0, T_a_room=20.0, verbose=False)
    assert row["capacity_clamped"] == "min" and row["capacity_binding"] == "compressor"
    floor = mild.analyze_steady(Q_r_iu=-1.001 * row[MIN_CAPACITY_KEY], T0=7.0, T_a_room=20.0, verbose=False)
    assert floor["cmp_rpm [rpm]"] / 60.0 == pytest.approx(mild.rps_min, rel=1e-2)


def test_air_to_air_dynamic_run_gives_the_steady_rows(room_unit):
    """A dynamic run solves each step like ``analyze_steady``: the same rows."""
    load = np.array([-200.0, -400.0, -1000.0])
    df = room_unit.analyze_dynamic(3 * 3600, 3600, load, np.full(3, -30.0), np.full(3, 22.0))
    assert list(df["failure_reason"]) == [DISCHARGE_TEMP_ABOVE_MAX] * 3
    assert df["Q_unmet [W]"].to_numpy() == pytest.approx(-load, rel=1e-12)
    for step, request in enumerate(load):
        steady = room_unit.analyze_steady(Q_r_iu=float(request), **ARCTIC)
        assert df["E_tot [W]"].iloc[step] == pytest.approx(steady["E_tot [W]"], rel=1e-9)


def test_boiler_dynamic_step_runs_at_the_nameplate_duty_and_is_not_refused():
    """The thermostat runs the compressor at its nameplate duty: above the smallest duty, nothing below the floor."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        boiler = AirSourceHeatPumpBoiler(ref="R134a", T_tank_w_lower_bound=50.0, T_tank_w_upper_bound=55.0)
        with contextlib.redirect_stdout(io.StringIO()):
            df = boiler.analyze_dynamic(
                simulation_period_sec=6 * 600,
                dt_s=600,
                T_tank_w_init_C=49.0,
                dhw_usage_schedule=np.zeros(6),
                T0_schedule=np.full(6, -7.0),
            )
    assert (df["failure_reason"] == "none").all() and df["hp_is_on"].iloc[0]
    # The same condition, a small request: the steady row is off, below a floor under the step's duty.
    small = solve(boiler, 750.0, T_tank_w=54.0, T0=-7.0)
    assert small["capacity_clamped"] == "min" and small["failure_reason"] == BELOW_MIN_CAPACITY
    assert small[MIN_CAPACITY_KEY] < df["Q_ref_tank_frost_free [W]"].iloc[0] / df["runtime_fraction [-]"].iloc[0]


# ---------------------------------------------------------------------------
# The search for the smallest duty that runs (the tank control's), on a stand-in machine
# ---------------------------------------------------------------------------


class _Machine:
    """Runs between ``floor`` and ``top`` [W]: the discharge limit refuses below, ``top_reason`` above.

    ``ceiling`` is what the compressor delivers at its speed bound: a duty above it runs, delivers the ceiling
    and is tagged ``capacity_clamped='max'``.
    """

    hp_capacity = 10000.0

    def __init__(self, floor, top=math.inf, top_reason="pr_above_max", ceiling=math.inf):
        self.floor, self.top, self.top_reason, self.ceiling = floor, top, top_reason, ceiling
        self.solved = []

    def solve(self, q):
        self.solved.append(q)
        # The row's request keys hold the duty tried; the search restores the caller's request in them.
        row = {"Q_request [W]": q, "PLR_request [-]": q / self.hp_capacity, "Q_ref_tank [W]": 0.0, "hp_is_on": False}
        if q < self.floor:
            return {**row, "failure_reason": DISCHARGE_TEMP_ABOVE_MAX}
        if q > self.top:
            return {**row, "failure_reason": self.top_reason}
        return {
            **row,
            "hp_is_on": True,
            "failure_reason": "none",
            "Q_ref_tank [W]": min(q, self.ceiling),
            "capacity_clamped": "max" if q > self.ceiling else None,
        }


def _found(machine, request):
    return raise_duty_within_envelope(machine, machine.solve(request), machine.solve, request)


def test_search_climbs_over_a_discharge_refusal():
    machine = _Machine(floor=2345.0)
    found = _found(machine, 300.0)
    assert found["failure_reason"] == "none" and found["capacity_clamped"] == "min"
    assert 2345.0 <= found["Q_ref_tank [W]"] <= 2345.0 * 1.005 + 1e-9
    assert found["Q_request [W]"] == 300.0 and found["PLR_request [-]"] == pytest.approx(0.03)
    # No trial at or below the request, and every request below the floor finds the same row.
    assert min(machine.solved[1:]) > 300.0
    assert _found(machine, 2000.0)["Q_ref_tank [W]"] == found["Q_ref_tank [W]"]


@pytest.mark.parametrize("top_reason", ["pr_above_max", "hx_not_converged", "condensing_temp_above_max"])
def test_search_finds_duties_that_run_between_two_rungs(top_reason):
    """Refused from below at the 0.4 rung and from above at the 0.6 rung: the duties that run lie between."""
    machine = _Machine(floor=4300.0, top=4700.0, top_reason=top_reason)
    found = _found(machine, 300.0)
    assert found["failure_reason"] == "none" and found["capacity_clamped"] == "min"
    assert 4300.0 <= found["Q_ref_tank [W]"] <= 4300.0 * 1.005 + 1e-9
    assert _found(machine, 3000.0)["Q_ref_tank [W]"] == found["Q_ref_tank [W]"]


def test_search_returns_the_refusal_when_the_two_sides_meet():
    machine = _Machine(floor=4500.0, top=4400.0)
    refused = machine.solve(300.0)
    assert raise_duty_within_envelope(machine, refused, machine.solve, 300.0) is refused
    # Another limit refuses every duty above the request: the request keeps its reason.
    blocked = _Machine(floor=2345.0, top=900.0)
    refused = blocked.solve(300.0)
    assert raise_duty_within_envelope(blocked, refused, blocked.solve, 300.0) is refused
    # Nothing runs up to twice the nameplate.
    never = _Machine(floor=1e9)
    refused = never.solve(300.0)
    assert raise_duty_within_envelope(never, refused, never.solve, 300.0) is refused


def test_search_leaves_a_refusal_from_above_alone():
    machine = _Machine(floor=0.0, top=100.0)
    refused = machine.solve(300.0)
    assert refused["failure_reason"] == "pr_above_max"
    assert raise_duty_within_envelope(machine, refused, machine.solve, 300.0) is refused
    assert machine.solved == [300.0]
    # A refusal a larger duty does not cure, and a row that runs, are returned without a trial.
    untouched = _Machine(floor=2345.0)
    for reason in ("pr_above_max", "condensing_temp_above_max", "none"):
        row = {"hp_is_on": False, "failure_reason": reason}
        assert raise_duty_within_envelope(untouched, row, untouched.solve, 300.0) is row
    assert untouched.solved == []


def test_search_stops_below_the_compressor_ceiling():
    """A rung above the speed ceiling delivers less than its duty: it bounds the search, it is not the floor."""
    machine = _Machine(floor=2345.0, ceiling=2600.0)
    found = _found(machine, 300.0)
    assert found["capacity_clamped"] == "min" and 2345.0 <= found["Q_ref_tank [W]"] <= 2345.0 * 1.005 + 1e-9
    # A machine whose ceiling is below its floor has no continuous duty at all.
    none = _Machine(floor=2345.0, ceiling=2000.0)
    refused = none.solve(300.0)
    assert raise_duty_within_envelope(none, refused, none.solve, 300.0) is refused


def test_reduction_from_above_finds_the_duties_between_the_two_limits():
    """A request refused from above, with the discharge limit under the duties that run: no ladder rung runs."""
    machine = _Machine(floor=2700.0, top=2800.0)
    refused = machine.solve(10000.0)
    assert refused["failure_reason"] == "pr_above_max"
    # The ladder's rungs are refused for the pressure ratio (4000 W) and the discharge (2500 W); the
    # bisection between them goes by which limit refuses the trial until one runs.
    reduced = reduce_duty_within_envelope(machine, refused, machine.solve, 10000.0)
    assert reduced["failure_reason"] == "none" and reduced["capacity_clamped"] == "max"
    assert reduced["capacity_binding"] == "pressure_ratio"
    assert 2700.0 <= reduced["Q_ref_tank [W]"] <= 2800.0 and reduced["Q_max [W]"] == reduced["Q_ref_tank [W]"]
    assert reduced["Q_request [W]"] == 10000.0
    # Both limits refused a trial on the way.
    trials = list(machine.solved)
    reasons = {machine.solve(q)["failure_reason"] for q in trials}
    assert {"pr_above_max", DISCHARGE_TEMP_ABOVE_MAX} <= reasons
