"""A request without an operating point: the unit does not run (``tmhp.min_capacity``, #278).

The on/off cycling model (``tmhp.cycling``: the EN 14825 ``Cd``/``Cc``
degradation, the capacity ratio, part-load factor and run time of a mean row)
is gone from every family. No minimum output is set beforehand: each request
is searched for an operating point that delivers it, and where the compressor
at its minimum speed delivers more at every point tried the row is the
family's off row, the whole request unmet, with ``failure_reason ==
"compressor_min_speed"``, ``capacity_clamped == "min"`` and the least of
those deliveries in ``Q_min [W]`` (a diagnostic).

These tests pin the two sides of that diagnostic in every family, the flags
of the off row, its ratio columns (NaN) and exergy flows (zero), that a
request with an operating point runs even where the most efficient floor
delivers more, that the speed floor is named before the source-freezing
limit, and that a dynamic run carries its state through such a step as
through any off step.
"""

from __future__ import annotations

import importlib
import math
import warnings

import numpy as np
import pytest

import tmhp
from tmhp import (
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPump,
    GroundSourceHeatPumpBoiler,
    WaterSourceHeatPumpBoiler,
)
from tmhp.min_capacity import (
    BELOW_MIN_CAPACITY,
    MIN_CAPACITY_KEY,
    MIN_CAPACITY_RTOL,
    below_min_capacity,
    is_below_min_capacity,
    mark_below_min_capacity,
    zero_rates,
)

FAMILIES = (
    AirSourceHeatPump,
    GroundSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPumpBoiler,
    WaterSourceHeatPumpBoiler,
)


def _quiet(function, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return function(*args, **kwargs)


# ---------------------------------------------------------------------------
# 1. The cycling model is gone
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cls", FAMILIES, ids=lambda c: c.__name__)
def test_no_family_takes_a_cycling_coefficient(cls):
    with pytest.raises(TypeError, match="Cd_cycling"):
        cls(Cd_cycling=0.25)


def test_the_cycling_module_and_its_class_are_gone():
    assert not hasattr(tmhp, "CyclingDegradation")
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("tmhp.cycling")


# ---------------------------------------------------------------------------
# 2. The least floor delivery in every family
# ---------------------------------------------------------------------------

#: (family, constructor arguments, the call without its duty, duty keyword, sign, delivered key).
#: ``Q_min`` is the least of the deliveries tried, a diagnostic and no threshold. At these conditions it is
#: the least duty that runs as well, within 1 %; air-to-air heating at 7/20 degC, for one, reports 1195 W and
#: still runs 1160 W.
CASES = {
    "ASHP heating": (AirSourceHeatPump, {}, dict(T0=8.0, T_a_room=20.0), "Q_r_iu", -1.0, "Q_ref_iu [W]"),
    "ASHP cooling": (AirSourceHeatPump, {}, dict(T0=30.0, T_a_room=26.0), "Q_r_iu", 1.0, "Q_ref_iu [W]"),
    "GSHP heating": (
        GroundSourceHeatPump,
        {},
        dict(T0=0.0, T_a_room=20.0, T_bhe_wall=5.0),
        "Q_r_iu",
        -1.0,
        "Q_ref_iu [W]",
    ),
    "ASHPB": (AirSourceHeatPumpBoiler, {}, dict(T_tank_w=45.0, T0=7.0), "Q_ref_tank", 1.0, "Q_ref_tank [W]"),
    "GSHPB": (
        GroundSourceHeatPumpBoiler,
        {},
        dict(T_tank_w=45.0, T_source=5.0, T0=10.0),
        "Q_ref_tank",
        1.0,
        "Q_ref_tank [W]",
    ),
    "WSHPB": (
        WaterSourceHeatPumpBoiler,
        {},
        dict(T_tank_w=45.0, T_source=10.0, T0=10.0),
        "Q_ref_tank",
        1.0,
        "Q_ref_tank [W]",
    ),
}


@pytest.fixture(scope="module")
def models():
    return {name: _quiet(case[0], **case[1]) for name, case in CASES.items()}


def _solve(model, case, magnitude):
    _, _, call, duty, sign, _ = case
    return _quiet(model.analyze_steady, **call, **{duty: sign * magnitude})


@pytest.mark.parametrize("name", list(CASES))
def test_a_request_just_below_the_least_floor_delivery_is_the_off_row(models, name):
    case = CASES[name]
    model, delivered_key = models[name], case[5]
    q_min = _solve(model, case, 0.02 * model.hp_capacity)[MIN_CAPACITY_KEY]
    assert math.isfinite(q_min) and q_min > 0.02 * model.hp_capacity
    request = 0.99 * q_min
    row = _solve(model, case, request)
    assert not row["hp_is_on"] and row["failure_reason"] == BELOW_MIN_CAPACITY
    assert row["capacity_clamped"] == "min" and row["capacity_binding"] == "compressor"
    assert row["converged"] is False
    assert row[MIN_CAPACITY_KEY] == pytest.approx(q_min, rel=1e-3)
    # No heat, no power: the whole request unmet.
    assert row[delivered_key] == 0.0 and row["E_tot [W]"] == 0.0 and row["E_cmp [W]"] == 0.0
    assert abs(row["Q_request [W]"]) == pytest.approx(request, rel=1e-12)
    if "Q_unmet [W]" in row:
        assert row["Q_unmet [W]"] == pytest.approx(request, rel=1e-12)
    # 0/0: the ratio columns have no value, as on every off row.
    assert math.isnan(row["cop_sys [-]"]) and math.isnan(row["cop_ref [-]"])
    # None of the removed keys is on the row.
    for key in ("capacity_ratio [-]", "part_load_factor [-]", "E_cycling_loss [W]", "runtime_fraction [-]"):
        assert key not in row, key


@pytest.mark.parametrize("name", list(CASES))
def test_a_request_just_above_it_has_an_operating_point(models, name):
    case = CASES[name]
    model, delivered_key = models[name], case[5]
    q_min = _solve(model, case, 0.02 * model.hp_capacity)[MIN_CAPACITY_KEY]
    request = 1.01 * q_min
    row = _solve(model, case, request)
    assert row["hp_is_on"] and row["failure_reason"] == "none" and row["converged"]
    assert row["capacity_clamped"] is None and math.isnan(row[MIN_CAPACITY_KEY])
    # Met to the floor's search tolerance (tmhp._opt_utils.FLOOR_MATCH_RTOL).
    assert abs(row[delivered_key]) == pytest.approx(request, rel=2 * MIN_CAPACITY_RTOL)
    if "Q_unmet [W]" in row:
        assert row["Q_unmet [W]"] == 0.0
    assert row["cop_sys [-]"] > 1.0


@pytest.mark.parametrize("name", list(CASES))
def test_every_request_below_the_floor_finds_the_same_least_delivery(models, name):
    case = CASES[name]
    model = models[name]
    floors = [_solve(model, case, f * model.hp_capacity)[MIN_CAPACITY_KEY] for f in (0.01, 0.05)]
    assert floors[0] == pytest.approx(floors[1], rel=1e-3)


# ---------------------------------------------------------------------------
# 3. No minimum output set beforehand: the search decides, request by request
# ---------------------------------------------------------------------------


def test_a_floor_candidate_above_the_request_ranks_after_every_operating_point():
    from tmhp._opt_utils import OBJ_ABOVE_REQUEST, OBJ_CAPACITY_LIMITED, operating_point_objective

    floor = operating_point_objective(100.0, 1200.0, 1000.0, "min")
    # An operating point of the request, however dear, ranks first.
    assert operating_point_objective(5000.0, 1000.0, 1000.0, None) < floor
    assert OBJ_ABOVE_REQUEST < floor < OBJ_CAPACITY_LIMITED
    # Among floor candidates the one that delivers least, whatever it draws.
    assert operating_point_objective(300.0, 1100.0, 1000.0, "min") < floor
    # Within the search tolerance a floor candidate meets its request.
    assert operating_point_objective(100.0, 1000.05, 1000.0, "min") < OBJ_ABOVE_REQUEST


def test_a_request_with_an_operating_point_runs_where_the_most_efficient_floor_delivers_more():
    """Default 4 kW air-to-air unit, cooling 10/27 degC, 1.1 kW.

    The compressor on its speed floor delivers about 1.18 kW at its most
    efficient approaches, at a COP of 6.5; at others it delivers 1.1 kW. That
    operating point is the answer. Before the ten-constant maps (#442) the
    most efficient floor delivered 1.47 kW and the request was 1.2 kW:
    163.480 W, COP 7.326 (162.701 W, COP 7.361 from bb4ebe30, before the
    cycling model was removed, to the rating-point LMTD defaults of #311, and
    162.730 W, COP 7.360 until the 5 K suction superheat of #357).
    """
    model = _quiet(AirSourceHeatPump)
    row = _quiet(model.analyze_steady, 1100.0, T0=10.0, T_a_room=27.0)
    assert row["hp_is_on"] and row["failure_reason"] == "none" and row["capacity_clamped"] is None
    # On the speed floor, so met to the tolerance of that search.
    assert row["cmp_rpm [rpm]"] == pytest.approx(model.rps_min * 60.0, rel=1e-9)
    assert row["Q_ref_iu [W]"] == pytest.approx(1100.0, rel=MIN_CAPACITY_RTOL)
    assert row["E_tot [W]"] == pytest.approx(185.523, rel=1e-4)
    assert row["cop_sys [-]"] == pytest.approx(5.917, rel=1e-4)
    # The unit is more efficient at the larger delivery, and draws less for it.
    larger = _quiet(model.analyze_steady, 1180.0, T0=10.0, T_a_room=27.0)
    assert larger["E_tot [W]"] < row["E_tot [W]"] and larger["cop_sys [-]"] == pytest.approx(6.5, abs=0.05)
    # Smaller requests of the same condition still find no operating point.
    off = _quiet(model.analyze_steady, 1000.0, T0=10.0, T_a_room=27.0)
    assert off["failure_reason"] == BELOW_MIN_CAPACITY and 1000.0 < off[MIN_CAPACITY_KEY] < 1100.0


#: (family, the call without its duty, duty keyword, sign) with the source 0.3 K above its liquid's limit.
NEAR_FREEZING = {
    "GSHP": (GroundSourceHeatPump, dict(T0=0.0, T_a_room=20.0), "T_bhe_wall", "Q_r_iu", -1.0),
    "GSHPB": (GroundSourceHeatPumpBoiler, dict(T_tank_w=45.0, T0=10.0), "T_source", "Q_ref_tank", 1.0),
    "WSHPB": (WaterSourceHeatPumpBoiler, dict(T_tank_w=45.0, T0=10.0), "T_source", "Q_ref_tank", 1.0),
}


@pytest.mark.parametrize("name", list(NEAR_FREEZING))
def test_the_speed_floor_is_named_before_the_source_freezing_limit(name):
    """One rule in every family: a request is checked against the freezing limit only where it has an operating point.

    With the source just above its liquid's limit, the compressor's floor
    would take the liquid below it. A request below what that floor delivers
    has no operating point at all, and is off for that
    (``"compressor_min_speed"``); a request with one is refused for freezing
    when no smaller duty keeps the liquid on the limit.
    """
    cls, call, source_key, duty, sign = NEAR_FREEZING[name]
    model = _quiet(cls)
    call = {**call, source_key: model.source_fluid.limit_C + 0.3}
    small = _quiet(model.analyze_steady, **call, **{duty: sign * 0.05 * model.hp_capacity})
    assert not small["hp_is_on"] and small["failure_reason"] == BELOW_MIN_CAPACITY
    assert small["capacity_clamped"] == "min" and math.isfinite(small[MIN_CAPACITY_KEY])
    large = _quiet(model.analyze_steady, **call, **{duty: sign * 0.6 * model.hp_capacity})
    assert not large["hp_is_on"] and large["failure_reason"] == "source_fluid_freezing"


def test_a_zero_request_is_off_without_a_reason(models):
    for name, case in CASES.items():
        row = _solve(models[name], case, 0.0)
        assert not row["hp_is_on"] and row["failure_reason"] == "none", name
        assert math.isnan(row[MIN_CAPACITY_KEY]), name


def test_the_exergy_of_an_off_row_below_the_range_is_that_of_an_off_row():
    hp = _quiet(AirSourceHeatPump)
    below = _quiet(hp.analyze_steady, Q_r_iu=-300.0, T0=7.0, T_a_room=20.0)
    zero = _quiet(hp.analyze_steady, Q_r_iu=0.0, T0=7.0, T_a_room=20.0)
    assert below["failure_reason"] == BELOW_MIN_CAPACITY
    for key in ("X_cmp [W]", "X_tot [W]", "X_iu_fan [W]", "X_ou_fan [W]", "Xc_iu_hx [W]"):
        assert below[key] == zero[key] == 0.0, key
    for key in ("X_serv_net [W]", "X_grid_fuel [W]", "X_natural_in [W]"):
        assert below[key] == zero[key] == 0.0, key
    assert math.isnan(below["X_eff_cmp [-]"]) and math.isnan(zero["X_eff_cmp [-]"])


def test_the_operating_range_table_reports_the_off_row():
    model = _quiet(WaterSourceHeatPumpBoiler)
    condition = tmhp.standard_conditions.WATER_TO_WATER[0].at_part_load(0.05)
    table = model.operating_range([condition])
    row = table.iloc[0]
    assert not row["runs"] and row["failure_reason"] == BELOW_MIN_CAPACITY
    assert row["capacity_clamped"] == "min" and row["Q_min [W]"] > row["Q_request [W]"]
    assert "runtime_fraction [-]" not in table.columns


# ---------------------------------------------------------------------------
# 4. Dynamic runs: an off step carries the state on
# ---------------------------------------------------------------------------


def test_air_to_air_dynamic_off_steps_are_the_steady_rows():
    hp = _quiet(AirSourceHeatPump)
    load = np.array([-3000.0, -300.0, -2000.0])
    df = _quiet(hp.analyze_dynamic, 3 * 3600, 3600, load, np.full(3, 7.0), np.full(3, 20.0))
    assert list(df["failure_reason"]) == ["none", BELOW_MIN_CAPACITY, "none"]
    assert df["E_tot [W]"].iloc[1] == 0.0 and df["Q_unmet [W]"].iloc[1] == pytest.approx(300.0)
    summary = df.attrs["operating_limits"]
    assert summary["off_reasons"] == {BELOW_MIN_CAPACITY: {"steps [-]": 1, "first_time [s]": 3600.0}}
    assert summary["Q_unmet [kWh]"] == pytest.approx(0.3, rel=1e-9)


@pytest.mark.parametrize("borehole_dynamics", [False, None], ids=["steady borehole", "dynamic borehole"])
def test_ground_source_off_steps_load_the_ground_as_any_off_step(borehole_dynamics):
    """A step below the floor adds no heat to the ground: the run is the one with a zero request there."""
    gshp = _quiet(GroundSourceHeatPump, borehole_dynamics=borehole_dynamics)
    steps, dt = 6, 3600

    def run(load):
        return _quiet(gshp.analyze_dynamic, steps * dt, dt, np.array(load), np.full(steps, 0.0), np.full(steps, 20.0))

    with_small = run([-3000.0, -200.0, -200.0, -3000.0, -150.0, -3000.0])
    with_zero = run([-3000.0, 0.0, 0.0, -3000.0, 0.0, -3000.0])
    small = [1, 2, 4]
    assert (with_small["failure_reason"].iloc[small] == BELOW_MIN_CAPACITY).all()
    assert (with_small["Q_bhe [W]"].iloc[small] == 0.0).all()
    # The ground history, the wall and the fluid of every step are those of the run with zeros.
    for key in ("T_bhe [°C]", "T_bhe_f [°C]", "Q_bhe [W]", "E_tot [W]", "Q_ref_iu [W]"):
        np.testing.assert_allclose(with_small[key].to_numpy(), with_zero[key].to_numpy(), rtol=1e-12, err_msg=key)
    np.testing.assert_allclose(with_small["Q_unmet [W]"].iloc[small].to_numpy(), [200.0, 200.0, 150.0])


def test_a_boiler_dynamic_run_keeps_its_tank_thermostat():
    """The tank thermostat still switches the compressor inside a step; while on it runs at or above Q_min."""
    boiler = _quiet(AirSourceHeatPumpBoiler, T_tank_w_lower_bound=50.0, T_tank_w_upper_bound=55.0)
    n, dt = 12, 600
    df = _quiet(
        boiler.analyze_dynamic,
        simulation_period_sec=n * dt,
        dt_s=dt,
        T_tank_w_init_C=49.0,
        dhw_usage_schedule=np.zeros(n),
        T0_schedule=np.full(n, 7.0),
    )
    assert "runtime_fraction [-]" in df.columns
    assert (df["failure_reason"] == "none").all()
    ran = df[df["hp_is_on"].astype(bool)]
    assert len(ran) > 0 and (ran["runtime_fraction [-]"] > 0.0).all()
    # A step the thermostat ends early is a step-mean of the running machine, never below its floor.
    floor = _quiet(boiler.analyze_steady, T_tank_w=52.0, T0=7.0, Q_ref_tank=100.0)[MIN_CAPACITY_KEY]
    running = ran["Q_ref_tank [W]"] / ran["runtime_fraction [-]"]
    assert (running >= floor * (1.0 - 1e-3)).all()


# ---------------------------------------------------------------------------
# 5. The helpers
# ---------------------------------------------------------------------------


def _floor_row(delivered: float) -> dict:
    return {"hp_is_on": True, "failure_reason": "none", "capacity_clamped": "min", "Q_ref_iu [W]": delivered}


def test_below_min_capacity_reads_a_running_floor_row_only():
    assert below_min_capacity(_floor_row(1000.0), 500.0, "Q_ref_iu [W]") == 1000.0
    assert below_min_capacity(_floor_row(-1000.0), -500.0, "Q_ref_iu [W]") == 1000.0  # magnitudes
    assert below_min_capacity({**_floor_row(1000.0), "capacity_clamped": None}, 500.0, "Q_ref_iu [W]") is None
    assert below_min_capacity({**_floor_row(1000.0), "hp_is_on": False}, 500.0, "Q_ref_iu [W]") is None
    assert below_min_capacity({**_floor_row(1000.0), "failure_reason": "x"}, 500.0, "Q_ref_iu [W]") is None
    assert below_min_capacity(_floor_row(1000.0), 0.0, "Q_ref_iu [W]") is None


def test_a_floor_row_within_the_tolerance_of_its_request_meets_it():
    """A floor candidate that delivers its request plus the search's scatter is continuous operation."""
    inside = _floor_row(1000.0)
    assert below_min_capacity(inside, 1000.0 * (1.0 - 0.5 * MIN_CAPACITY_RTOL), "Q_ref_iu [W]") is None
    assert inside["capacity_clamped"] is None
    outside = _floor_row(1000.0)
    assert below_min_capacity(outside, 1000.0 * (1.0 - 2.0 * MIN_CAPACITY_RTOL), "Q_ref_iu [W]") == 1000.0
    assert outside["capacity_clamped"] == "min"


def test_mark_and_recognise_the_off_row():
    row = mark_below_min_capacity({"hp_is_on": False, "failure_reason": "none"}, -1234.0, "discharge_temperature")
    assert is_below_min_capacity(row)
    assert row[MIN_CAPACITY_KEY] == 1234.0 and row["capacity_binding"] == "discharge_temperature"
    assert row["capacity_clamped"] == "min" and row["converged"] is False
    assert mark_below_min_capacity({}, 10.0)["capacity_binding"] == "compressor"
    assert not is_below_min_capacity({"hp_is_on": True, "failure_reason": BELOW_MIN_CAPACITY})


def test_zero_rates_is_an_off_row_fallback():
    row = zero_rates(
        {"hp_is_on": True, "E_tot [W]": 500.0, "m_dot_ref [kg/s]": 0.01, "cop_sys [-]": 3.0, "T0 [°C]": 7.0}
    )
    assert row == {
        "hp_is_on": False,
        "E_tot [W]": 0.0,
        "m_dot_ref [kg/s]": 0.0,
        "cop_sys [-]": row["cop_sys [-]"],
        "T0 [°C]": 7.0,
    }
    assert math.isnan(row["cop_sys [-]"])
