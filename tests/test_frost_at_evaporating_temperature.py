"""The frost correction at the evaporating temperature of the operating point (#280).

The EnergyPlus frost adjustment is evaluated at the coil temperature of each
candidate operating point the models' searches evaluate -- its evaporating
temperature -- and the candidate's frost-free cycle is solved at the duty whose
mean over frosting and defrost is the request. The search ranks the mean, so
the operating point and its frost are solved together; nothing about the
frost is fixed before the cycle is solved. These tests pin:

* every row reports the coil temperature it was corrected at, and by default
  that is the row's own ``T_ref_evap_sat [°C]`` (steady and dynamic boiler
  rows, air-to-air heating rows and ``max_capacity``);
* the correction is continuous in that temperature -- through the frost point
  of the air and through 0 degC -- so the objective of the search has no step;
* the search does not miss what a dense scan of the outdoor approach finds;
* the EnergyPlus coil-temperature correlation stays available
  (``coil_temperature="correlation"``), and the removed ``load_weighted``
  argument says what replaces it.
"""

from __future__ import annotations

import math
import os
import warnings

import numpy as np
import pytest

from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler
from tmhp.air_source_heat_pump_boiler import _OBJ_OUTSIDE_ENVELOPE, _OutdoorSearch
from tmhp.defrost import (
    FROST_COIL_TEMPERATURE_KEY,
    DefrostModel,
    FrostCondition,
    frost_point,
    humidity_ratio,
)

os.environ.setdefault("TQDM_DISABLE", "1")

DEFAULT = DefrostModel()
STEADY_FLOW = {
    "dV_mix_w_out [m3/s]": 0.0,
    "dV_tank_w_out [m3/s]": 0.0,
    "dV_tank_w_in [m3/s]": 0.0,
    "dV_mix_sup_w_in [m3/s]": 0.0,
    "alp": 0.0,
}


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


@pytest.fixture(scope="module")
def boiler() -> AirSourceHeatPumpBoiler:
    return AirSourceHeatPumpBoiler()


@pytest.fixture(scope="module")
def hp() -> AirSourceHeatPump:
    return AirSourceHeatPump()


# ---------------------------------------------------------------------------
# the model
# ---------------------------------------------------------------------------


def test_the_default_is_energyplus_at_the_evaporating_temperature():
    assert DEFAULT.coil_temperature == "evaporating"
    assert DEFAULT.transition_K == 0.0 and DEFAULT.frost_point_band_K is None and DEFAULT.T_out_max == 5.0
    with pytest.raises(ValueError, match="T_coil_C"):
        DEFAULT.frost_state(2.0, 0.84)
    frost = DEFAULT.frost_state(2.0, 0.84, T_coil_C=-3.0)
    assert frost.active and frost.T_coil_C == -3.0
    with pytest.raises(ValueError, match="coil_temperature"):
        DefrostModel(coil_temperature="fin")  # type: ignore[arg-type]


def test_the_removed_load_weighting_says_what_replaces_it():
    for value in (True, False):
        with pytest.raises(TypeError, match="coil_temperature='correlation', transition_K=3.0, frost_point_band_K=3.0"):
            DefrostModel(load_weighted=value)  # type: ignore[call-arg]


@pytest.mark.parametrize("T_out", [4.0, 2.0, -2.0, -7.0, -15.0])
@pytest.mark.parametrize("RH", [0.6, 0.84, 0.95])
def test_the_correction_is_continuous_in_the_coil_temperature(T_out, RH):
    """No step at the frost point of the air or at 0 degC: the objective of the search is continuous."""
    condition = FrostCondition(DEFAULT, T_out, RH, 10000.0)
    coils = np.arange(T_out - 25.0, T_out, 1e-3)
    states = [condition.state(float(T)) for T in coils]
    assert all(state.active for state in states)
    for name in ("capacity_multiplier", "power_multiplier", "defrost_fraction"):
        values = np.array([getattr(state, name) for state in states])
        assert np.max(np.abs(np.diff(values))) < 1e-4, name  # 1 mK steps
    # Colder coil, more frost: monotone, but for the step of CoolProp's ice/water switch at 0.01 degC.
    capacities = np.array([state.capacity_multiplier for state in states])
    falls = np.flatnonzero(np.diff(capacities) < -1e-15)
    assert all(coils[i] < 0.01 <= coils[i + 1] for i in falls)
    assert np.all(np.diff(capacities) > -1e-5)
    # Above the frost point only the fixed losses are left (the EnergyPlus floor of the humidity difference).
    T_frost = frost_point(T_out, humidity_ratio(T_out, RH))
    warm = condition.state(min(T_frost + 0.5, T_out - 0.01))
    if warm.T_coil_C > T_frost:
        assert warm.humidity_ratio_difference == 1e-6
        assert warm.capacity_multiplier == pytest.approx(0.875, abs=1e-4)
    # The kinks a search samples: the triple point and the frost point.
    assert condition.kinks()[0] == 0.01 and condition.kinks()[1] == pytest.approx(T_frost, abs=1e-9)


def test_the_correlation_is_one_state_for_every_candidate():
    model = DefrostModel(coil_temperature="correlation")
    condition = FrostCondition(model, -5.0, 0.84, 10000.0)
    assert condition.kinks() == ()
    assert condition.state(-8.0) == condition.state(-15.0) == model.frost_state(-5.0, 0.84)
    assert condition.state(-8.0).T_coil_C == pytest.approx(0.82 * -5.0 - 8.589, rel=1e-12)


# ---------------------------------------------------------------------------
# every row reports the coil temperature it was corrected at
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "point",
    [
        {"T_tank_w": 45.0, "T0": 2.0, "Q_ref_tank": 6000.0},  # the 6 kW point of #280
        {"T_tank_w": 35.0, "T0": 2.0, "Q_ref_tank": 3000.0},  # on the speed floor, the outdoor fan turned down
        {"T_tank_w": 35.0, "T0": 0.0, "Q_ref_tank": 24000.0},  # held at the speed ceiling
        {"T_tank_w": 55.0, "T0": -20.0, "Q_ref_tank": 15000.0},  # reduced onto the envelope
        {"T_tank_w": 45.0, "T0": 4.9, "Q_ref_tank": 8000.0, "RH_out": 0.6},  # coil above the frost point of the air
        {"T_tank_w": 45.0, "T0": 7.0, "Q_ref_tank": 8000.0},  # too warm to frost
    ],
)
def test_boiler_steady_rows_are_corrected_at_their_evaporating_temperature(boiler, point):
    row = boiler.analyze_steady(**point)
    assert row["failure_reason"] == "none"
    assert row[FROST_COIL_TEMPERATURE_KEY] == row["T_ref_evap_sat [°C]"]
    if point["T0"] <= 5.0:
        frost = DEFAULT.frost_state(point["T0"], point.get("RH_out", 0.84), T_coil_C=row["T_ref_evap_sat [°C]"])
        assert row["defrost_fraction [-]"] == pytest.approx(frost.defrost_fraction, rel=1e-12)
        assert row["frost_power_factor [-]"] == pytest.approx(frost.power_multiplier, rel=1e-12)
    else:
        assert row["defrost_fraction [-]"] == 0.0


def test_a_row_that_does_not_run_has_no_coil_temperature(boiler, hp):
    assert math.isnan(boiler.analyze_steady(T_tank_w=45.0, T0=0.0, Q_ref_tank=0.0)[FROST_COIL_TEMPERATURE_KEY])
    # A request without an operating point is off (#278): no coil was corrected.
    below = boiler.analyze_steady(T_tank_w=35.0, T0=2.0, Q_ref_tank=1500.0)
    assert below["failure_reason"] == "compressor_min_speed" and math.isnan(below[FROST_COIL_TEMPERATURE_KEY])
    below = hp.analyze_steady(Q_r_iu=-300.0, T0=2.0, T_a_room=20.0)
    assert below["failure_reason"] == "compressor_min_speed" and math.isnan(below[FROST_COIL_TEMPERATURE_KEY])
    assert math.isnan(
        AirSourceHeatPumpBoiler(defrost=False).analyze_steady(45.0, 0.0, 6000.0)[FROST_COIL_TEMPERATURE_KEY]
    )
    assert math.isnan(hp.analyze_steady(Q_r_iu=0.0, T0=0.0, T_a_room=20.0)[FROST_COIL_TEMPERATURE_KEY])


@pytest.mark.parametrize("control", ["stop", "reduce_duty"])
def test_boiler_dynamic_rows_are_corrected_at_their_evaporating_temperature(control):
    model = AirSourceHeatPumpBoiler(condensing_limit_control=control)
    n = 24
    frame = model.analyze_dynamic(
        simulation_period_sec=n * 1800,
        dt_s=1800,
        T_tank_w_init_C=40.0,
        dhw_usage_schedule=np.where(np.arange(n) % 8 == 2, 8.0 / 60000.0, 0.0),
        T0_schedule=-4.0 + 4.0 * np.sin(np.arange(n) / 4.0),
    )
    running = frame[frame["hp_is_on"]]
    assert len(running) >= 4
    np.testing.assert_array_equal(running[FROST_COIL_TEMPERATURE_KEY], running["T_ref_evap_sat [°C]"])
    for _, row in running.iterrows():
        frost = DEFAULT.frost_state(row["T0 [°C]"], 0.84, T_coil_C=row["T_ref_evap_sat [°C]"])
        assert row["defrost_fraction [-]"] == pytest.approx(frost.defrost_fraction, rel=1e-12)
    assert frame.loc[~frame["hp_is_on"], FROST_COIL_TEMPERATURE_KEY].isna().all()


@pytest.mark.parametrize(
    "Q_r_iu,T0",
    [(-3000.0, 2.0), (-850.0, 2.0), (-9000.0, -7.0), (-3000.0, -15.0), (-3000.0, 7.0)],
    ids=["continuous", "speed_floor", "ceiling", "cold", "warm"],
)
def test_air_to_air_heating_rows_are_corrected_at_their_evaporating_temperature(hp, Q_r_iu, T0):
    row = hp.analyze_steady(Q_r_iu=Q_r_iu, T0=T0, T_a_room=20.0)
    assert row["failure_reason"] == "none"
    assert row[FROST_COIL_TEMPERATURE_KEY] == row["T_ref_evap_sat [°C]"]
    if T0 <= 5.0:
        frost = DEFAULT.frost_state(T0, 0.84, T_coil_C=row["T_ref_evap_sat [°C]"])
        assert row["frost_capacity_factor [-]"] == pytest.approx(frost.capacity_multiplier, rel=1e-12)


@pytest.mark.parametrize("T0", [2.0, -7.0, -15.0])
def test_max_capacity_is_corrected_at_its_evaporating_temperature(hp, T0):
    ceiling = hp.max_capacity(T0=T0, T_a_room=20.0, mode="heating")
    assert ceiling[FROST_COIL_TEMPERATURE_KEY] == ceiling["T_ref_evap_sat [°C]"]
    frost = DEFAULT.frost_state(T0, 0.84, T_coil_C=ceiling["T_ref_evap_sat [°C]"])
    assert ceiling["defrost_fraction [-]"] == pytest.approx(frost.defrost_fraction, rel=1e-12)
    q_defrost = DEFAULT.defrost_load(frost, T0, hp.hp_capacity)
    assert ceiling["Q_max [W]"] == pytest.approx(
        frost.capacity_multiplier * ceiling["Q_max_frost_free [W]"] - q_defrost, rel=1e-9
    )
    # The row a request above the ceiling gets is that state.
    row = hp.analyze_steady(Q_r_iu=-1.5 * ceiling["Q_max [W]"], T0=T0, T_a_room=20.0)
    assert row["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=2e-3)


# ---------------------------------------------------------------------------
# the search: frost and operating point solved together
# ---------------------------------------------------------------------------


def test_the_search_trades_lift_for_frost(boiler):
    """At 12 kW the mean is cheapest at a warmer coil than the frost-free optimum of the same duty.

    A warmer coil collects less frost; the search pays for it with outdoor-fan
    power, which the frost-free ranking of a fixed frost state does not see.
    At 6 kW there is nothing to trade: with and without frost the coil runs at
    the smallest approach that superheats the vapour.
    """
    dry = AirSourceHeatPumpBoiler(defrost=False)

    def pair(request):
        row = boiler.analyze_steady(T_tank_w=45.0, T0=2.0, Q_ref_tank=request, RH_out=0.84)
        gross = row["Q_ref_tank_frost_free [W]"]
        return row, dry.analyze_steady(T_tank_w=45.0, T0=2.0, Q_ref_tank=gross, RH_out=0.84)

    row, free = pair(12000.0)
    assert row["T_ref_evap_sat [°C]"] > free["T_ref_evap_sat [°C]"] + 0.1
    assert row["E_ou_fan [W]"] / row["frost_power_factor [-]"] > free["E_ou_fan [W]"]
    coldest = 2.0 - (boiler.dT_superheat + boiler.dT_hx_min)
    for part_load in pair(6000.0):
        assert part_load["T_ref_evap_sat [°C]"] == pytest.approx(coldest, abs=1e-9)


@pytest.mark.parametrize(
    "T0,RH,T_tank_w,Q_request",
    [
        (2.0, 0.84, 45.0, 6000.0),
        (2.0, 0.84, 45.0, 12500.0),  # the optimum lies above the smallest approach
        (4.5, 0.84, 60.0, 9000.0),
        (-7.0, 0.95, 35.0, 1500.0),
        (0.0, 0.6, 55.0, 11000.0),
    ],
)
def test_the_search_finds_what_a_dense_scan_of_the_approach_finds(boiler, T0, RH, T_tank_w, Q_request):
    w = boiler._outdoor_humidity_ratio(T0, RH)
    condition = boiler._searched_frost(boiler._frost_condition(T0, RH, w))
    assert condition is not None
    opt = boiler._optimize_operation(T_tank_w, Q_request, T0, flow_state=STEADY_FLOW, w_ou_a_in=w, frost=condition)
    scan = _OutdoorSearch(boiler, T_tank_w, Q_request, T0, STEADY_FLOW, None, w, condition)
    hi = boiler._OUTDOOR_APPROACH_BOUNDS[1]
    lo = boiler.dT_superheat + boiler.dT_hx_min
    for x in np.linspace(lo, hi, 300):
        scan(float(x))
    best, _ = scan.best()
    assert best < _OBJ_OUTSIDE_ENVELOPE
    assert opt.fun <= best * (1.0 + 1e-9)


def test_boiler_rows_have_no_step_below_the_outdoor_limit(boiler):
    """Through the frost point and 0 degC of the evaporating temperature as the outdoor air warms."""
    temps = np.arange(-3.0, 5.0 + 1e-9, 0.25)
    cops = np.array(
        [boiler.analyze_steady(T_tank_w=45.0, T0=float(T), Q_ref_tank=6000.0)["cop_sys [-]"] for T in temps]
    )
    steps = np.diff(cops)
    assert np.all(steps > 0.0)
    assert steps.max() < 1.5 * np.median(steps)
