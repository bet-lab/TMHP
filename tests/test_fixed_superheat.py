"""The suction superheat is the input value; only the subcooling depends on the approach (#373).

A vapour superheated by ``dT_superheat`` leaves the evaporator no hotter than
the entering source fluid less ``dT_hx_min``, so the evaporator runs at an
approach of at least the sum of the two (:mod:`tmhp._superheat`). An
evaporator that could carry the duty at a smaller approach runs there with
area to spare, at a lower evaporating temperature. Pinned here for the five
models and the rated state:

* where the smallest approach binds, the row runs there with the whole
  superheat, and its energy balance closes on what the cycle takes;
* where it does not, the row is the one of the rule before (an evaporator at
  any approach);
* the subcooling still follows the condenser: at most the approach less
  ``dT_hx_min``;
* a superheat no approach of the search admits is refused at construction;
* where the discharge-temperature control lowers the superheat, an evaporator
  with area to spare still superheats the vapour by all its approach admits.
"""

from __future__ import annotations

import math
import warnings
from types import SimpleNamespace
from typing import Any

import pytest
from scipy.optimize import minimize

import tmhp
from tmhp import air_source_heat_pump, compressor_envelope, reference_state
from tmhp._superheat import (
    ANY_APPROACH,
    EVAPORATOR_APPROACH_MAX_K,
    approach_samples,
    available_superheat,
    evaporator_approach_min,
    liquid_subcooling,
    spare_evaporator_area,
    superheat_approach,
)
from tmhp.air_properties import air_density, air_heat_capacity_rate
from tmhp.constants import c_w, rho_w
from tmhp.heat_exchanger import calc_HX_perf_for_target_heat

from ._compressor_double import CompressorDouble, build

MODELS: dict[str, Any] = {
    "ASHPB": tmhp.AirSourceHeatPumpBoiler,
    "GSHPB": tmhp.GroundSourceHeatPumpBoiler,
    "WSHPB": tmhp.WaterSourceHeatPumpBoiler,
    "ASHP": tmhp.AirSourceHeatPump,
    "GSHP": tmhp.GroundSourceHeatPump,
}
#: name -> (family, steady call of a duty, temperature of the evaporator's source before a pump [°C]). ASHP cools with
#: the dry indoor coil here and below, the one these duties and values were taken with.
CALLS: dict[str, tuple[str, Any, float]] = {
    "ASHPB": ("ASHPB", lambda q: dict(T_tank_w=45.0, T0=7.0, Q_ref_tank=q), 7.0),
    "GSHPB": ("GSHPB", lambda q: dict(T_tank_w=50.0, T_source=5.0, T0=7.0, Q_ref_tank=q), 5.0),
    "WSHPB": ("WSHPB", lambda q: dict(T_tank_w=50.0, T_source=10.0, T0=7.0, Q_ref_tank=q), 10.0),
    "ASHP heating": ("ASHP", lambda q: dict(Q_r_iu=-q, T0=7.0, T_a_room=20.0), 7.0),
    "ASHP cooling": ("ASHP", lambda q: dict(Q_r_iu=q, T0=35.0, T_a_room=27.0, RH_room=0.0), 27.0),
    "GSHP heating": ("GSHP", lambda q: dict(Q_r_iu=-q, T0=0.0, T_a_room=20.0), 16.0),
    "GSHP cooling": ("GSHP", lambda q: dict(Q_r_iu=q, T0=30.0, T_a_room=27.0), 27.0),
}


def _quiet(fn, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return fn(*args, **kwargs)


@pytest.fixture(scope="module")
def machines() -> dict[str, Any]:
    return {name: _quiet(cls) for name, cls in MODELS.items()}


def _run(model: Any, name: str, duty: float) -> dict[str, Any]:
    row = _quiet(model.analyze_steady, **CALLS[name][1](duty))
    assert row["failure_reason"] == "none" and row["capacity_clamped"] is None, row["failure_reason"]
    return row


def _approach(row: dict[str, Any], name: str) -> float:
    """Entering fluid less saturation temperature; a pumped source reaches the evaporator with the pump's heat."""
    entering = CALLS[name][2]
    if name in ("GSHPB", "WSHPB", "GSHP heating"):
        entering += row["E_pmp [W]"] / (row["dV_bhe_f [m3/s]"] * rho_w * c_w)
    return entering - row["T_ref_evap_sat [°C]"]


@pytest.mark.parametrize(
    ("name", "duty"),
    [("ASHPB", 6000.0), ("GSHPB", 4000.0), ("WSHPB", 4000.0), ("ASHP heating", 1600.0), ("GSHP heating", 2000.0)],
)
def test_part_load_runs_at_the_smallest_approach_with_the_whole_superheat(machines, name, duty):
    model = machines[CALLS[name][0]]
    row = _run(model, name, duty)
    smallest = model.dT_superheat + model.dT_hx_min
    # The source fluid of GSHPB and GSHP is an antifreeze mixture: the pump's heat is a few mK off water's.
    assert _approach(row, name) == pytest.approx(smallest, abs=0.01)
    assert row["dT_ref_superheat [K]"] == model.dT_superheat
    assert row["T_ref_cmp_in [°C]"] == pytest.approx(row["T_ref_evap_sat [°C]"] + model.dT_superheat, abs=1e-6)
    # The heat taken from the source is what the cycle needs, not what the exchanger could carry.
    taken = next(row[key] for key in ("Q_ref_ou [W]", "Q_ref_ground [W]", "Q_ref_water [W]") if key in row)
    assert taken == pytest.approx(duty + row["Q_cmp_loss [W]"] - row["E_cmp [W]"], rel=1e-6)


#: (call, duty, system COP and evaporating temperature [°C] of the rule before #373, which let an evaporator run at
#: any approach): the approach is above the smallest one. Taken at e5e08b20, and again with that rule
#: (``_evaporator_floor = ANY_APPROACH``) on the ten-constant maps (#442).
UNBOUND = [
    ("ASHPB", 15000.0, 3.4961079060447218, 0.9962869330976218),
    ("GSHPB", 8000.0, 2.847941206939298, -1.09488593733397),
    ("WSHPB", 8000.0, 3.1759010118964146, 3.6231239588793756),
    ("ASHP heating", 4000.0, 5.034955168351493, 0.534642494699483),
    ("ASHP cooling", 1200.0, 3.3274717658173487, 8.660607246963309),
    ("ASHP cooling", 4000.0, 4.185899262565079, 10.665338807610794),
    ("GSHP heating", 4000.0, 5.913472991923777, 8.46682107434276),
    ("GSHP cooling", 1500.0, 5.023527428246546, 5.285609501726526),
    ("GSHP cooling", 4000.0, 7.672400305043662, 9.70832556880248),
]


@pytest.mark.parametrize(("name", "duty", "cop", "T_evap"), UNBOUND, ids=[f"{n} {q:g} W" for n, q, _, _ in UNBOUND])
def test_a_point_above_the_smallest_approach_is_the_one_of_before(machines, name, duty, cop, T_evap):
    model = machines[CALLS[name][0]]
    row = _run(model, name, duty)
    assert _approach(row, name) > model.dT_superheat + model.dT_hx_min + 0.1
    assert row["cop_sys [-]"] == pytest.approx(cop, rel=1e-6)
    # The search of ASHP stops within its tolerance on the approach.
    assert row["T_ref_evap_sat [°C]"] == pytest.approx(T_evap, abs=2e-3)


@pytest.mark.parametrize(
    ("name", "duty"),
    [("ASHPB", 4500.0), ("GSHPB", 4000.0), ("WSHPB", 4000.0), ("ASHP heating", 1300.0), ("GSHP heating", 2000.0)],
)
def test_the_subcooling_is_at_most_what_the_condenser_approach_admits(name, duty):
    family = CALLS[name][0]
    model = _quiet(MODELS[family], dT_subcool=12.0)
    row = _run(model, name, duty)
    sink = 20.0 if family in ("ASHP", "GSHP") else CALLS[name][1](duty)["T_tank_w"]
    approach = row["T_ref_cond_sat_l [°C]"] - sink
    assert approach < 12.0
    subcooling = row["T_ref_cond_sat_l [°C]"] - row["T_ref_exp_in [°C]"]
    assert subcooling == pytest.approx(approach - model.dT_hx_min, abs=1e-6)


@pytest.mark.parametrize(
    ("cls", "evaporator", "T_source"),
    [
        (tmhp.AirSourceHeatPumpBoiler, dict(LMTD_ou_rated=0.2, dV_fan_a_rated=5.0), 7.0),
        (tmhp.GroundSourceHeatPumpBoiler, dict(LMTD_ground_rated=0.2), 0.0),
        (tmhp.WaterSourceHeatPumpBoiler, dict(LMTD_water_rated=0.2), 10.0),
        (tmhp.AirSourceHeatPump, dict(LMTD_iu_rated=0.2, dV_iu_fan_a_rated=1.5), 27.0),
        (tmhp.GroundSourceHeatPump, dict(LMTD_iu_rated=0.2, dV_iu_fan_a_rated=1.5), 27.0),
    ],
    ids=["ASHPB", "GSHPB", "WSHPB", "ASHP", "GSHP"],
)
def test_the_rated_state_follows_the_same_rule(monkeypatch, cls, evaporator, T_source):
    """An evaporator several times the rated size: the rated evaporating temperature stops 5.5 K below the source."""
    seen = []
    solve = reference_state.calc_ref_state

    def spy(*args, **kwargs):
        seen.append((kwargs["dT_superheat"], kwargs["dT_subcool"]))
        return solve(*args, **kwargs)

    monkeypatch.setattr(reference_state, "calc_ref_state", spy)
    model = _quiet(cls, **evaporator, dT_subcool=12.0)
    state = model.reference_state
    smallest = model.dT_superheat + model.dT_hx_min
    side = state.condition.source if state.condition.mode == "heating" else state.condition.load
    sink = state.condition.load if state.condition.mode == "heating" else state.condition.source
    assert side.T_in_C == T_source
    assert state.Q_evap < side.conductance * smallest
    assert state.T_evap_sat_C == pytest.approx(T_source - smallest, abs=1e-9)
    assert {superheat for superheat, _ in seen} == {model.dT_superheat}
    condenser_approach = state.T_cond_sat_C - sink.T_in_C
    assert condenser_approach < 12.0
    assert seen[-1][1] == pytest.approx(condenser_approach - model.dT_hx_min, abs=1e-6)


@pytest.mark.parametrize(
    ("cls", "limit"),
    [
        (tmhp.AirSourceHeatPumpBoiler, "the largest evaporator approach the model searches (20.0 K)"),
        (tmhp.GroundSourceHeatPumpBoiler, "the largest evaporator approach the model searches (20.0 K)"),
        (tmhp.WaterSourceHeatPumpBoiler, "the largest evaporator approach the model searches (20.0 K)"),
        (tmhp.GroundSourceHeatPump, "the largest evaporator approach the model searches (20.0 K)"),
        (tmhp.AirSourceHeatPump, "dT_approach_bounds[1] (30.0 K)"),
    ],
)
def test_a_superheat_no_approach_admits_is_refused(cls, limit):
    with pytest.raises(ValueError) as caught:
        _quiet(cls, dT_superheat=30.0)
    text = str(caught.value)
    assert limit in text and "dT_superheat + dT_hx_min" in text and text.endswith("got 30.5")


def test_a_narrow_approach_range_is_refused_too():
    with pytest.raises(ValueError, match=r"dT_approach_bounds\[1\] \(5\.0 K\).*got 5\.5"):
        _quiet(tmhp.AirSourceHeatPump, dT_approach_bounds=(1.0, 5.0))
    with pytest.raises(ValueError, match=r"indoor_approach_max_K \(5\.0 K\).*got 5\.5"):
        _quiet(tmhp.GroundSourceHeatPump, indoor_approach_max_K=5.0)


#: A compressor whose overall efficiency falls towards small pressure ratios, and not towards low speed as that of the
#: default maps does. On it the lowest speed delivers one request in two ranges of the approaches, or at two condensing
#: temperatures. Most of these requests lie within a few watts of the least heat of a unit, so they would also move with
#: the default maps.
LOW_LIFT_COMPRESSOR = CompressorDouble(eta_v=0.88, eta_ov=lambda PR, rps: 0.6 - 0.45 / PR**2, f_loss=0.15)


@pytest.mark.parametrize(("ref", "duty", "T0"), [("R32", 3700.0, 6.0), ("R290", 3700.0, 12.0)])
def test_the_air_source_search_does_not_stall_beside_the_smallest_approach(monkeypatch, ref, duty, T0):
    """Without a second look, the simplex stopped 0.1 and 0.2 K of evaporator approach above the least input here."""
    searched: dict[str, Any] = {}

    def recorded(objective, x0, **kwargs):
        searched.update(objective=objective)
        return minimize(objective, x0=x0, **kwargs)

    monkeypatch.setattr(air_source_heat_pump, "minimize", recorded)
    row = _quiet(tmhp.AirSourceHeatPump(ref=ref, hp_capacity=4000.0).analyze_steady, Q_r_iu=-duty, T0=T0, T_a_room=24.0)
    x_evap, x_cond = T0 - row["T_ref_evap_sat [°C]"], row["T_ref_cond_sat_v [°C]"] - 24.0
    assert x_evap > 5.5
    for step in (-0.1, 0.1):
        assert searched["objective"]((max(x_evap + step, 5.5), x_cond)) > row["E_tot [W]"] - 0.1


@pytest.mark.parametrize(
    ("unit", "compressor", "duty", "T0", "T_room"),
    [
        (dict(ref="R32", hp_capacity=7000.0), None, -1265.0, -4.0, 24.0),
        (dict(ref="R32", hp_capacity=4000.0), None, -776.0, -2.0, 22.0),
        (dict(ref="R32", hp_capacity=4000.0), None, -824.0, 1.0, 25.0),
        (dict(ref="R410A", hp_capacity=2500.0), None, -510.0, -2.0, 22.0),
        (dict(ref="R410A", hp_capacity=2500.0), LOW_LIFT_COMPRESSOR, -240.0, -25.0, 21.0),
        (dict(ref="R290", hp_capacity=7000.0, dT_superheat=8.0, rps_min=25.0), None, -1968.0, -2.0, 25.0),
        (dict(ref="R32", hp_capacity=2500.0), None, 700.0, 20.0, 25.0),
        (dict(ref="R290", hp_capacity=7000.0), None, 1603.0, 23.0, 26.0),
        (dict(ref="R410A", hp_capacity=7000.0), None, 1596.0, 23.0, 26.0),
    ],
)
def test_the_air_source_search_does_not_stall_at_the_lowest_speed(monkeypatch, unit, compressor, duty, T0, T_room):
    """No pair of approaches on a grid delivers the request with less input than the search finds.

    The approaches at which the lowest speed delivers a request form a line. The simplex contracted against the side
    where the compressor delivers more, 2 to 16 % above the least input along the line, and at 1 °C it found no pair
    that runs. In the case at -25 °C the least input is where the line leaves the smallest evaporator approach.
    """
    least: list[float] = []

    def after_a_grid(objective, x0, **kwargs):
        # Evaluated within the solve, whose heating duty is that of the frosting cycle.
        if not least:
            smallest, largest = kwargs["bounds"][0]
            edge = [(smallest, 1.0 + 0.1 * i) for i in range(291)]
            inside = [(smallest + 0.1 * i, dT) for i in range(1, int(10 * (largest - smallest))) for dT in range(3, 14)]
            least.append(min(objective(x) for x in edge + inside))
        return minimize(objective, x0=x0, **kwargs)

    monkeypatch.setattr(air_source_heat_pump, "minimize", after_a_grid)
    if compressor is None:
        model = _quiet(tmhp.AirSourceHeatPump, **unit)
    else:
        model = _quiet(build, tmhp.AirSourceHeatPump, compressor, **unit)
    row = _quiet(model.analyze_steady, duty, T0, T_room, RH_room=0.0)
    assert row["hp_is_on"] and row["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_min, rel=1e-3)
    assert row["E_tot [W]"] < least[0] + 0.1


@pytest.mark.parametrize(
    ("unit", "duty", "T0", "T_room", "pair"),
    [
        (dict(ref="R32", hp_capacity=4000.0, dT_superheat=3.0, rps_min=10.0), -419.5, -11.0, 20.0, (3.61, 2.6)),
        (dict(ref="R32", hp_capacity=2500.0, rps_min=20.0), -471.0, -12.0, 21.0, (5.71, 4.3)),
    ],
)
def test_the_air_source_search_finds_both_parts_of_the_line(monkeypatch, unit, duty, T0, T_room, pair):
    """Near the least heat of a unit, two ranges of the condenser approach can deliver the request at the lowest speed.

    The one that begins at the largest airflow of the condenser is 0.8 and 1.6 K wide here, and ``pair`` lies in it.
    The first unit has only this one, and the search found no pair that runs. At the second unit it ended in the other
    range, with 16 % more input.
    """
    inside: list[float] = []

    def after_the_pair(objective, x0, **kwargs):
        inside.append(objective(pair))
        return minimize(objective, x0=x0, **kwargs)

    monkeypatch.setattr(air_source_heat_pump, "minimize", after_the_pair)
    model = _quiet(build, tmhp.AirSourceHeatPump, LOW_LIFT_COMPRESSOR, **unit)
    row = _quiet(model.analyze_steady, duty, T0, T_room)
    assert inside[-1] < 1000.0  # the pair runs
    assert row["hp_is_on"] and row["E_tot [W]"] < inside[-1] + 0.1


@pytest.mark.parametrize(
    ("T0", "T_room", "duties", "too_small"),
    [(-30.0, 28.0, (314.0, 317.0, 320.0, 330.0, 340.0), 311.5), (-32.0, 24.0, (277.0, 280.0, 290.0, 300.0), 273.0)],
)
def test_the_control_on_a_small_request_leaves_the_superheat_the_approach_admits(T0, T_room, duties, too_small):
    """The control opens approaches below 5.5 K, down to the one whose full superheat discharges at ``T_dis_max``.

    These requests are so small that the evaporator has area to spare at all of them, so they run at that one. At
    its lowest speed the compressor also delivers 317 W at a higher condensing temperature, where the control holds the
    limit with a wet suction and 8 % more input.
    """
    model = _quiet(tmhp.AirSourceHeatPump, ref="R32", x_suction_min=0.9)
    for duty in duties:
        row = _quiet(model.analyze_steady, -duty, T0, T_room)
        assert row["failure_reason"] == "none" and row["discharge_control"] is True, duty
        assert row["T_ref_cmp_out [°C]"] == pytest.approx(model.T_dis_max, abs=0.01)
        admitted = T0 - row["T_ref_evap_sat [°C]"] - model.dT_hx_min
        assert admitted < model.dT_superheat - 0.5
        # Within what the search gains by letting the control act a little early, at a higher condensing temperature.
        assert row["dT_ref_superheat [K]"] == pytest.approx(admitted, abs=0.2), duty
    # Below them the compressor delivers more at its lowest speed there, and the unit is off.
    row = _quiet(model.analyze_steady, -too_small, T0, T_room)
    assert row["hp_is_on"] is False and row["failure_reason"] == "compressor_min_speed"


def test_the_control_takes_the_dry_state_of_the_lowest_speed_where_there_is_one():
    """1.05 kW from a 4 kW unit, R32 held at 77 °C: the ground heat exchanger carries it at an approach of 1.8 K.

    The compressor turns at its lowest speed there, and the suction is wet. In a room of 20 °C the control does not act
    at 3.2 K, so the unit runs just above, where the full superheat discharges at 77 °C, for 14 % less input. In one of
    28 °C the discharge is above 77 °C even with saturated vapour, at every approach, and the state at 1.8 K is the only
    one: at a larger approach the wet refrigerant would leave part of the evaporator unused.
    """
    model = _quiet(
        tmhp.GroundSourceHeatPump,
        hp_capacity=4000.0,
        ref="R32",
        N_1=2,
        N_2=1,
        H_b=100.0,
        x_suction_min=0.9,
        T_dis_max=77.0,
    )
    dry, wet = (_quiet(model.analyze_steady, -1050.0, -10.0, T_room, T_bhe_wall=-2.0) for T_room in (20.0, 28.0))
    for row in (dry, wet):
        assert row["failure_reason"] == "none" and row["discharge_control"] is True
        assert row["T_ref_cmp_out [°C]"] == pytest.approx(77.0, abs=0.01)
    assert dry["dT_ref_superheat [K]"] == pytest.approx(dry["ground_approach [K]"] - model.dT_hx_min, abs=0.15)
    assert dry["dT_ref_superheat [K]"] > 2.5 and dry["E_tot [W]"] == pytest.approx(333.0, abs=1.0)
    assert wet["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_min, rel=1e-3)
    assert wet["quality_ref_cmp_in [-]"] < 0.96 and wet["E_tot [W]"] == pytest.approx(387.5, abs=1.0)
    # No area to spare: the exchanger carries exactly what the cycle takes.
    assert abs(wet["source_hx_residual [W]"]) < 1.0


@pytest.mark.parametrize(
    ("options", "duty", "T0", "T_room", "step"),
    [
        (
            dict(ref="R290", hp_capacity=4000.0, dT_superheat=8.0, rps_min=10.0, x_suction_min=0.93, T_dis_max=53.0),
            -517.0,
            2.3,
            25.1,
            2.0,
        ),
        (
            dict(ref="R410A", hp_capacity=2500.0, rps_min=20.0, x_suction_min=0.9, T_dis_max=99.0),
            607.0,
            51.0,
            20.0,
            4.0,
        ),
    ],
)
def test_the_control_takes_the_lower_condensing_temperature_of_the_lowest_speed(options, duty, T0, T_room, step):
    """The input follows the request where the compressor delivers it at its lowest speed.

    At one approach the lowest speed delivers these requests at two condensing temperatures. The control acts on the
    higher one, which takes more input. Taken for the lower one, it left the heating unit off, and the cooling unit
    with 21 % more input than for 4 W less or more.
    """
    model = _quiet(build, tmhp.AirSourceHeatPump, LOW_LIFT_COMPRESSOR, **options)
    rows = [_quiet(model.analyze_steady, duty + change, T0, T_room, RH_room=0.0) for change in (-step, 0.0, step)]
    assert [row["failure_reason"] for row in rows] == ["none"] * 3
    before, here, after = (row["E_tot [W]"] for row in rows)
    assert here == pytest.approx(0.5 * (before + after), rel=5e-3)


@pytest.mark.parametrize(
    ("options", "duty"),
    [(dict(x_suction_min=0.9, T_dis_max=60.0), -222.0), (dict(x_suction_min=0.92, T_dis_max=60.0), -224.0)],
)
def test_the_control_finds_the_drier_state_where_the_wetter_one_takes_less_input(options, duty):
    """With area to spare the wetter state of the lowest speed is no operating point, though its input is up to 7 % less.

    Taken for the answer of an approach, it hid the lower end, and the unit was off at both requests.
    """
    model = _quiet(build, tmhp.AirSourceHeatPump, LOW_LIFT_COMPRESSOR, ref="R290", hp_capacity=2500.0, **options)
    row = _quiet(model.analyze_steady, duty, -29.0, 24.0)
    assert row["failure_reason"] == "none" and row["discharge_control"] is True
    assert row["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_min, rel=1e-3)
    admitted = -29.0 - row["T_ref_evap_sat [°C]"] - model.dT_hx_min
    assert row["dT_ref_superheat [K]"] == pytest.approx(admitted, abs=0.1) and admitted > 2.0


@pytest.mark.parametrize(
    ("family", "options", "where", "duty", "power"),
    [
        (
            "ASHP",
            dict(ref="R290", hp_capacity=4000.0, dT_superheat=8.0, rps_min=10.0, x_suction_min=0.93, T_dis_max=53.0),
            dict(T0=2.3, T_a_room=25.1),
            523.0,
            152.7,
        ),
        (
            "ASHP",
            dict(ref="R410A", hp_capacity=7000.0, rps_min=10.0, x_suction_min=0.917, T_dis_max=59.0),
            dict(T0=-1.8, T_a_room=21.4),
            929.0,
            256.6,
        ),
        (
            "GSHP",
            dict(ref="R410A", hp_capacity=7000.0, dT_superheat=8.0, x_suction_min=0.9, T_dis_max=58.6),
            dict(T0=0.0, T_a_room=20.0, T_bhe_wall=5.0),
            1956.0,
            551.2,
        ),
    ],
)
def test_the_control_looks_again_where_it_finds_no_lower_end(family, options, where, duty, power):
    """Requests beside which 2 W less or more take the same input, within 0.3 %.

    The wetter state passed for one of the interval, and the bisection went on below the lower end. The first and the
    last unit were off, and the other one took 7 % more input.
    """
    field = dict(N_1=2, N_2=1, H_b=100.0) if family == "GSHP" else {}
    model = _quiet(build, MODELS[family], LOW_LIFT_COMPRESSOR, **options, **field)
    row = _quiet(model.analyze_steady, -duty, **where)
    assert row["failure_reason"] == "none" and row["E_tot [W]"] == pytest.approx(power, rel=3e-3)


#: ``(approach the wetter state begins below, its suction)``: superheat [K], or 200 K times the quality minus one.
_WETTER_STATES = {
    "wetter": (1.5, lambda approach: -8.0),
    "as dry": (1.5, lambda approach: -3.0),
    "drier": (1.5, lambda approach: -2.0),
    "beside the end": (2.28, lambda approach: 1.78 - 6.0 * (2.28 - approach)),
    "like the interval": (2.28, lambda approach: 1.80),
}


def _rule_in_closed_form(
    kind: str, wetter_input: float = 310.0, largest_floor_ends_at: float = 5.5, **search: Any
) -> dict[str, Any]:
    """Answer of the rule for a compressor at its lowest speed, the suction 1.5 K drier per kelvin of approach.

    At the approach of the full superheat, 5.5 K, the suction has the quality 0.985. The control acts down to 2.31 K,
    where the suction has the 1.81 K of superheat that approach admits. Below, the lowest speed delivers the request at
    a higher condensing temperature. The drier states take 300 W, the wetter ones ``wetter_input`` [W]. The search from
    5.5 K up ends at ``largest_floor_ends_at`` [K]: above 5.5 K, its evaporator has no area to spare. ``search`` holds
    what a search leaves on its model.
    """
    begins, suction = _WETTER_STATES[kind]
    model = SimpleNamespace(dT_superheat=5.0, dT_hx_min=0.5, rps_min=15.0, _evaporator_floor=None, **search)

    def solve() -> dict[str, Any]:
        approach = largest_floor_ends_at if model._evaporator_floor == 5.5 else max(model._evaporator_floor, 0.6)
        wetter = approach < begins
        superheat = suction(approach) if wetter else min(1.5 * (5.5 - approach) - 2.975, approach - 0.5)
        return {
            "approach": approach,
            "cmp_rpm [rpm]": 900.0 if wetter else 904.0,
            "E_tot [W]": wetter_input if wetter else 300.0,
            "T_ref_cond_sat_v [°C]": 40.0 + (6.0 * (begins - approach) if wetter else 0.0),
            compressor_envelope.CONTROL_KEY: superheat != approach - 0.5,
            compressor_envelope.SUPERHEAT_KEY: max(superheat, 0.0),
            compressor_envelope.QUALITY_KEY: 1.0 + min(superheat, 0.0) / 200.0,
        }

    return compressor_envelope._solve_with_control(model, solve, lambda _, result: (result, result["approach"]))


@pytest.mark.parametrize("kind", _WETTER_STATES)
def test_the_lower_end_is_told_from_the_wetter_state_below_it(kind):
    """The suction of the wetter state can be as dry as the one at 5.5 K, or drier: its condensing temperature tells it.

    Just below the end neither differs yet: the superheat its approach admits does. Where nothing does, no lower end is
    found below that state, and the second look above it finds it.
    """
    state = _rule_in_closed_form(kind)
    assert state["approach"] == pytest.approx(2.31, abs=0.01)
    assert state[compressor_envelope.SUPERHEAT_KEY] == pytest.approx(1.81, abs=0.02)


@pytest.mark.parametrize("kind", ["wetter", "like the interval"])
def test_a_search_that_finds_no_drier_state_does_not_settle_the_lower_end(kind):
    """The air-to-air search can find none inside the interval either.

    The first look leaves such states in. Where it finds no lower end, a look without them finds none, and one without
    those whose heat the lowest speed sets finds it.
    """
    assert _rule_in_closed_form(kind, _no_drier_state=True)["approach"] == pytest.approx(2.31, abs=0.01)


@pytest.mark.parametrize(("largest_floor_ends_at", "drier"), [(5.5, 2.31), (6.0, 6.0)])
def test_the_operating_point_of_less_input_is_the_answer(largest_floor_ends_at, drier):
    """The wetter state at 0.6 K, without area to spare, against the drier operating point.

    That one is the lower end, or the state of the search from 5.5 K up where its evaporator has no area to spare.
    """
    for wetter_input, approach in ((301.0, drier), (299.0, 0.6)):
        state = _rule_in_closed_form("wetter", wetter_input, largest_floor_ends_at)
        assert state["approach"] == pytest.approx(approach, abs=0.01)


class _Limits:
    dT_superheat, dT_hx_min = 5.0, 0.5
    _evaporator_floor: float | None = None


def test_the_rule_itself():
    assert superheat_approach(5.0, 0.5) == 5.5
    assert [available_superheat(5.0, x, 0.5) for x in (20.0, 5.5, 3.0, 0.5, 0.1)] == [5.0, 5.0, 2.5, 0.0, 0.0]
    assert [liquid_subcooling(5.0, x, 0.5) for x in (20.0, 5.5, 3.0, 0.5, 0.1)] == [5.0, 5.0, 2.5, 0.0, 0.0]
    model = _Limits()
    assert evaporator_approach_min(model, 0.05) == 5.5 and evaporator_approach_min(model, 8.0) == 8.0
    assert spare_evaporator_area(model, 5.5, 0.05) and not spare_evaporator_area(model, 5.6, 0.05)
    # The discharge-temperature control searches every approach: there an exchanger balances.
    model._evaporator_floor = ANY_APPROACH
    assert evaporator_approach_min(model, 0.05) == 0.05 and not spare_evaporator_area(model, 0.05, 0.05)
    # The samples above the smallest approach are those of the whole range.
    assert approach_samples((1.0, 21.0), 5.5, 5) == (5.5, 6.0, 11.0, 16.0, 21.0)
    assert EVAPORATOR_APPROACH_MAX_K == 20.0


def test_a_coil_with_area_to_spare_transfers_what_is_asked_at_its_smallest_airflow():
    """The outdoor-coil solve: the smallest airflow carries more than the target at this evaporating temperature."""
    coil = dict(T_a_in_C=20.0, T_ref_sat_K=273.15, A_cross=1.0, UA_rated=2000.0, rho_air=air_density(20.0))
    coil |= dict(dV_fan_rated=1.0, dV_fan_min=0.5, dV_fan_max=1.0)
    without = calc_HX_perf_for_target_heat(Q_ref_target=1000.0, **coil)
    assert not without["converged"]
    spare = calc_HX_perf_for_target_heat(Q_ref_target=1000.0, **coil, spare_area=True)
    assert spare["converged"] and spare["dV_fan"] == 0.5
    # The leaving air and the effectiveness are those of the duty transferred ...
    capacity_rate = air_heat_capacity_rate(0.5, 20.0)
    assert spare["Q_air"] == pytest.approx(1000.0, rel=1e-9)
    assert (20.0 - spare["T_a_mid_C"]) * capacity_rate == pytest.approx(1000.0, rel=1e-9)
    assert spare["epsilon"] == pytest.approx(1000.0 / (capacity_rate * 20.0), rel=1e-9)
    # ... with the part of the area that carries it.
    assert spare["UA"] == pytest.approx(-capacity_rate * math.log1p(-spare["epsilon"]), rel=1e-9)
    assert spare["UA"] < without["UA"]
    # Where the coil has none to spare, the argument changes nothing.
    target = 15000.0
    plain = calc_HX_perf_for_target_heat(Q_ref_target=target, **coil)
    assert plain["converged"] and plain == calc_HX_perf_for_target_heat(Q_ref_target=target, **coil, spare_area=True)
