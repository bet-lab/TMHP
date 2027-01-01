"""The outdoor coil in heating is a wet coil (#279).

Below the outdoor air's dew (or frost) point the evaporator of the air-source
models takes water out of the air as well as heat: ``Q_ref_ou [W]`` is
``Q_ou_sensible [W] + Q_ou_latent [W]`` and the leaving air is at most
saturated. Before, the coil was dry and on most heating rows the air left it
supersaturated (more water vapour than air at its leaving temperature holds).
Below the triple point of water the vapour deposits as frost, with the latent
heat of sublimation (:func:`tmhp.heat_exchanger.surface_latent_heat`).
``outdoor_wet_coil=False`` is the dry coil of before, result for result: the
numbers pinned below are those of the commit before the wet coil
(7a02f57e), and the step goldens (``tests/test_step_kernel.py``) run the dry
coil too.
"""

from __future__ import annotations

import math
import warnings

import numpy as np
import pytest

from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler
from tmhp.air_properties import air_density
from tmhp.defrost import DefrostModel, humidity_ratio, saturation_humidity_ratio
from tmhp.heat_exchanger import (
    T_TRIPLE_WATER_K,
    WATER_FUSION_HEAT,
    outdoor_coil_moisture_keys,
    surface_latent_heat,
    water_latent_heat,
)

NEW_KEYS = (
    "Q_ou_sensible [W]",
    "Q_ou_latent [W]",
    "m_dot_ou_condensate [kg/s]",
    "w_ou_a_in [kg/kg]",
    "w_ou_a_out [kg/kg]",
)
#: Coil solver tolerance on the duty (relative): sensible plus latent heat against the refrigerant's.
DUTY_RTOL = 1e-5


def _quiet(function, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return function(*args, **kwargs)


@pytest.fixture(scope="module")
def boilers() -> dict[bool, AirSourceHeatPumpBoiler]:
    return {wet: _quiet(AirSourceHeatPumpBoiler, outdoor_wet_coil=wet) for wet in (True, False)}


@pytest.fixture(scope="module")
def splits() -> dict[bool, AirSourceHeatPump]:
    return {wet: _quiet(AirSourceHeatPump, outdoor_wet_coil=wet) for wet in (True, False)}


# ---------------------------------------------------------------------------
# Latent heat of the coil surface
# ---------------------------------------------------------------------------


def test_surface_latent_heat_is_sublimation_below_the_triple_point():
    sublimation = water_latent_heat(T_TRIPLE_WATER_K) + WATER_FUSION_HEAT
    assert sublimation == pytest.approx(2834.4e3, rel=1e-3)
    for T_K in (233.15, 263.15, 273.15, math.nextafter(T_TRIPLE_WATER_K, 0.0)):
        assert surface_latent_heat(T_K) == sublimation
    for T_K in (T_TRIPLE_WATER_K, 274.15, 283.15, 300.0):
        assert surface_latent_heat(T_K) == water_latent_heat(T_K)


@pytest.mark.parametrize("T0", [2.0, 7.0])
def test_the_coil_takes_water_out_with_the_latent_heat_of_its_surface(splits, T0):
    """Latent heat over the water taken out is the latent heat at the evaporating temperature.

    2 degC outdoor: the coil at about -4 degC takes frost out (sublimation); 7 degC: at about
    +1 degC, condensate (vaporisation).
    """
    row = _quiet(splits[True].analyze_steady, Q_r_iu=-4000.0, T0=T0, T_a_room=20.0, verbose=False)
    T_e = row["T_ref_evap_sat [°C]"]
    assert (T_e < 0.0) == (T0 == 2.0)
    assert row["m_dot_ou_condensate [kg/s]"] > 0.0
    h_fg = row["Q_ou_latent [W]"] / row["m_dot_ou_condensate [kg/s]"]
    assert h_fg == pytest.approx(surface_latent_heat(T_e + 273.15), rel=1e-9)


# ---------------------------------------------------------------------------
# Balances and no supersaturated leaving air
# ---------------------------------------------------------------------------


def _check_coil(row, T0: float) -> bool:
    """Energy and water balances of a running row; True where the coil took water out."""
    duty = row["Q_ref_ou [W]"]
    assert row["Q_ou_sensible [W]"] + row["Q_ou_latent [W]"] == pytest.approx(duty, rel=DUTY_RTOL)
    m_dry_air = air_density(T0) * row["dV_ou_a [m3/s]"]
    removed = m_dry_air * (row["w_ou_a_in [kg/kg]"] - row["w_ou_a_out [kg/kg]"])
    assert row["m_dot_ou_condensate [kg/s]"] == pytest.approx(removed, rel=1e-9, abs=1e-15)
    # The leaving air holds no more water than saturated air at its temperature (over ice below 0 degC).
    assert row["w_ou_a_out [kg/kg]"] <= saturation_humidity_ratio(row["T_ou_a_mid [°C]"]) * (1.0 + 1e-9)
    return row["Q_ou_latent [W]"] > 0.0


# 4.5 kW: above the least the speed floor delivers at every point (4.2 kW at 7 °C, 95 %; #278).
GRID = [(T0, RH, Q) for T0 in (-7.0, 2.0, 7.0) for RH in (0.6, 0.95) for Q in (4500.0, 9000.0)]


def test_boiler_rows_close_both_balances_and_leave_no_supersaturated_air(boilers):
    wet_rows = 0
    for T0, RH, Q in GRID:
        row = _quiet(boilers[True].analyze_steady, T_tank_w=45.0, T0=T0, Q_ref_tank=Q, RH_out=RH)
        assert row["failure_reason"] == "none" and row["hp_is_on"], (T0, RH, Q)
        assert row["w_ou_a_in [kg/kg]"] == pytest.approx(humidity_ratio(T0, RH), rel=1e-12)
        wet_rows += _check_coil(row, T0)
    # Every point at 95 %; at 60 % the coil stays above the air's dew or frost point (dry, no latent heat).
    assert wet_rows == 6


def test_the_dry_coil_leaves_supersaturated_air_where_the_wet_one_does_not(boilers):
    """The defect of the dry coil: humid air cooled below its dew point keeps all its water."""
    row = _quiet(boilers[False].analyze_steady, T_tank_w=45.0, T0=2.0, Q_ref_tank=6000.0, RH_out=0.84)
    assert row["w_ou_a_out [kg/kg]"] == row["w_ou_a_in [kg/kg]"]
    assert row["w_ou_a_out [kg/kg]"] > 1.04 * saturation_humidity_ratio(row["T_ou_a_mid [°C]"])
    wet = _quiet(boilers[True].analyze_steady, T_tank_w=45.0, T0=2.0, Q_ref_tank=6000.0, RH_out=0.84)
    _check_coil(wet, 2.0)


@pytest.mark.parametrize(("T0", "RH"), [(-7.0, 0.95), (2.0, 0.6), (2.0, 0.95), (7.0, 0.84)])
def test_split_heating_rows_close_both_balances(splits, T0, RH):
    for Q in (-2000.0, -6000.0):
        row = _quiet(splits[True].analyze_steady, Q_r_iu=Q, T0=T0, T_a_room=20.0, RH_out=RH, verbose=False)
        assert row["failure_reason"] == "none" and row["hp_is_on"], (T0, RH, Q)
        _check_coil(row, T0)


def test_wet_coil_carries_its_latent_heat_into_the_search_and_the_ceiling(boilers, splits):
    """A warmer evaporator and a smaller airflow; the heating ceiling is the wet coil's.

    9 kW: at the 6 kW of #279 both coils evaporate at the 5.5 K approach their superheat needs (#373).
    """
    dry, wet = (
        _quiet(boilers[w].analyze_steady, T_tank_w=45.0, T0=2.0, Q_ref_tank=9000.0, RH_out=0.84) for w in (False, True)
    )
    assert wet["Q_ref_tank [W]"] == pytest.approx(dry["Q_ref_tank [W]"], rel=1e-9)
    assert wet["Q_ou_latent [W]"] > 0.2 * wet["Q_ref_ou [W]"]
    assert wet["T_ref_evap_sat [°C]"] > dry["T_ref_evap_sat [°C]"] + 0.4
    assert wet["dV_ou_a [m3/s]"] < dry["dV_ou_a [m3/s]"]
    assert wet["cop_sys [-]"] > dry["cop_sys [-]"]
    # The frost correction sees the same air with either coil, each at its own evaporating temperature
    # (#280): the warmer wet evaporator frosts less.
    for row in (dry, wet):
        assert row["T_frost_coil [°C]"] == row["T_ref_evap_sat [°C]"]
    assert dry["frost_capacity_factor [-]"] < wet["frost_capacity_factor [-]"] < 1.0
    ceilings = {w: splits[w].max_capacity(T0=2.0, T_a_room=20.0, mode="heating") for w in (False, True)}
    assert ceilings[True]["Q_max [W]"] > ceilings[False]["Q_max [W]"]


# ---------------------------------------------------------------------------
# The humidity the coil sees
# ---------------------------------------------------------------------------


def test_the_coil_reads_the_humidity_of_the_frost_model(splits):
    point = dict(T_tank_w=45.0, T0=2.0, Q_ref_tank=6000.0)
    given = _quiet(AirSourceHeatPumpBoiler().analyze_steady, **point, RH_out=0.7)
    model_default = _quiet(AirSourceHeatPumpBoiler(defrost=DefrostModel(RH_out=0.7)).analyze_steady, **point)
    frost_free = _quiet(AirSourceHeatPumpBoiler(defrost=False).analyze_steady, **point)
    assert given["w_ou_a_in [kg/kg]"] == model_default["w_ou_a_in [kg/kg]"] == humidity_ratio(2.0, 0.7)
    assert given["Q_ou_latent [W]"] == pytest.approx(model_default["Q_ou_latent [W]"], rel=1e-12)
    assert frost_free["w_ou_a_in [kg/kg]"] == humidity_ratio(2.0, 0.84)  # no frost model: 84 %
    heating = _quiet(splits[True].analyze_steady, Q_r_iu=-3000.0, T0=2.0, T_a_room=20.0, RH_out=0.7, verbose=False)
    assert heating["w_ou_a_in [kg/kg]"] == humidity_ratio(2.0, 0.7)


def test_a_dynamic_step_reads_its_own_humidity(boilers):
    n = 4
    frame = _quiet(
        boilers[True].analyze_dynamic,
        simulation_period_sec=n * 600,
        dt_s=600,
        T_tank_w_init_C=45.0,
        dhw_usage_schedule=np.full(n, 1e-4),
        T0_schedule=np.full(n, 2.0),
        RH_out_schedule=np.array([0.6, 0.7, 0.8, 0.9]),
    )
    assert frame["w_ou_a_in [kg/kg]"].to_numpy() == pytest.approx(
        [humidity_ratio(2.0, rh) for rh in (0.6, 0.7, 0.8, 0.9)], rel=1e-12
    )
    running = frame[frame["hp_is_on"].astype(bool)]
    assert len(running) and (running["Q_ou_latent [W]"] > 0.0).all()


# ---------------------------------------------------------------------------
# Rows that do not run, cooling, and the switch
# ---------------------------------------------------------------------------


def test_rows_without_a_running_evaporator(boilers, splits):
    off = _quiet(boilers[True].analyze_steady, T_tank_w=45.0, T0=2.0, Q_ref_tank=0.0)
    assert off["Q_ou_sensible [W]"] == off["Q_ou_latent [W]"] == off["m_dot_ou_condensate [kg/s]"] == 0.0
    assert off["w_ou_a_out [kg/kg]"] == off["w_ou_a_in [kg/kg]"] == humidity_ratio(2.0, 0.84)
    # Air-to-air: the outdoor humidity applies to a heating row only.
    idle = _quiet(splits[True].analyze_steady, Q_r_iu=0.0, T0=2.0, T_a_room=20.0, verbose=False)
    cooling = _quiet(splits[True].analyze_steady, Q_r_iu=2500.0, T0=35.0, T_a_room=27.0, verbose=False)
    for row in (idle, cooling):
        assert math.isnan(row["w_ou_a_in [kg/kg]"]) and math.isnan(row["w_ou_a_out [kg/kg]"])
        assert row["Q_ou_latent [W]"] == row["m_dot_ou_condensate [kg/s]"] == 0.0
    # The condenser of a cooling row: all of its heat is sensible.
    assert cooling["Q_ou_sensible [W]"] == pytest.approx(cooling["Q_ref_ou [W]"], rel=DUTY_RTOL)
    assert outdoor_coil_moisture_keys(None) == {
        "Q_ou_sensible [W]": 0.0,
        "Q_ou_latent [W]": 0.0,
        "m_dot_ou_condensate [kg/s]": 0.0,
        "w_ou_a_in [kg/kg]": pytest.approx(math.nan, nan_ok=True),
        "w_ou_a_out [kg/kg]": pytest.approx(math.nan, nan_ok=True),
    }


def test_the_dry_coil_takes_no_water_out(boilers, splits):
    rows = [
        _quiet(boilers[False].analyze_steady, T_tank_w=45.0, T0=2.0, Q_ref_tank=6000.0, RH_out=0.95),
        _quiet(splits[False].analyze_steady, Q_r_iu=-4000.0, T0=2.0, T_a_room=20.0, RH_out=0.95, verbose=False),
    ]
    for row in rows:
        assert set(NEW_KEYS) <= set(row)
        assert row["Q_ou_latent [W]"] == row["m_dot_ou_condensate [kg/s]"] == 0.0
        assert row["w_ou_a_out [kg/kg]"] == row["w_ou_a_in [kg/kg]"] == humidity_ratio(2.0, 0.95)
        assert row["Q_ou_sensible [W]"] == pytest.approx(row["Q_ref_ou [W]"], rel=DUTY_RTOL)


def test_the_dry_coil_is_the_result_of_before():
    """Frost-free rows of the commit before the wet coil (7a02f57e), to the last bit on the platform they were taken on.

    Frost-free: the frost correction itself changed after it (#280, at the evaporating temperature), and the
    default coils with the rating-point LMTD defaults (#311). Before #311: 1886.6686502827736 W at
    -2.502218846630001 °C (boiler); 693.054235760677 W at 0.47287806772076035 m3/s, 2344.268734546228 W and a
    ceiling of 7387.364970094294 W (split); 93252.52207748569 W and 8355.476679939455 W summed over the runs.
    The split's 3 K suction superheat before the 5 K of every model (#357): 705.241658244672 W at
    0.4826268113498926 m3/s, 2406.1979436240417 W, a ceiling of 7232.909176342742 W and 8542.888978627714 W
    summed over the run. The superheat not reduced at a small approach (#373): the boiler's steady rows took
    1881.1701638631334 W at -2.393727802426156 °C before, and the split's run 8563.77651606467 W. Before the
    ten-constant maps (#442): 1900.8687917338689 W (boiler); 707.1696924024179 W at 0.4825164325237111 m3/s,
    2411.059627367457 W for 6 kW at -7 °C, now above the ceiling there, and a ceiling of 7225.078190021293 W
    (split); 92892.99538612973 W and 8564.751180516612 W summed over the runs.
    """
    boiler = _quiet(AirSourceHeatPumpBoiler, outdoor_wet_coil=False, defrost=False)
    split = _quiet(AirSourceHeatPump, outdoor_wet_coil=False, defrost=False)
    row = _quiet(boiler.analyze_steady, T_tank_w=45.0, T0=2.0, Q_ref_tank=6000.0)
    assert row["E_tot [W]"] == pytest.approx(2035.7063159860334, rel=1e-9)
    assert row["T_ref_evap_sat [°C]"] == pytest.approx(-3.5, rel=1e-9)
    row = _quiet(boiler.analyze_steady, T_tank_w=45.0, T0=2.0, Q_ref_tank=6000.0, RH_out=0.6)
    assert row["E_tot [W]"] == pytest.approx(2035.7063159860334, rel=1e-9)
    row = _quiet(split.analyze_steady, Q_r_iu=-3000.0, T0=2.0, T_a_room=20.0, verbose=False)
    assert row["E_tot [W]"] == pytest.approx(652.8723860790377, rel=1e-9)
    assert row["dV_ou_a [m3/s]"] == pytest.approx(0.46309520315762076, rel=1e-9)
    row = _quiet(split.analyze_steady, Q_r_iu=-5500.0, T0=-7.0, T_a_room=20.0, RH_out=0.95, verbose=False)
    assert row["capacity_clamped"] is None
    assert row["E_tot [W]"] == pytest.approx(1907.5900065829112, rel=1e-9)
    ceiling = split.max_capacity(T0=2.0, T_a_room=20.0, mode="heating")
    assert ceiling["Q_max [W]"] == pytest.approx(6989.5004331347245, rel=1e-9)
    n = 18
    frame = _quiet(
        boiler.analyze_dynamic,
        simulation_period_sec=n * 600,
        dt_s=600,
        T_tank_w_init_C=50.0,
        dhw_usage_schedule=np.full(n, 1e-4),
        T0_schedule=np.linspace(-6, 8, n),
        RH_out_schedule=np.linspace(0.6, 0.95, n),
    )
    assert frame["E_tot [W]"].sum() == pytest.approx(93355.43942216899, rel=1e-9)
    assert frame["Q_ref_tank [W]"].sum() == pytest.approx(202443.8427679945, rel=1e-9)
    n = 8
    frame = _quiet(
        split.analyze_dynamic,
        simulation_period_sec=n * 3600,
        dt_s=3600,
        Q_r_iu_schedule=np.linspace(-2000, -6000, n),
        T0_schedule=np.linspace(-5, 8, n),
        T_a_room_schedule=np.full(n, 20.0),
        RH_out_schedule=np.linspace(0.6, 0.95, n),
    )
    assert frame["E_tot [W]"].sum() == pytest.approx(7891.788624664324, rel=1e-9)


@pytest.mark.parametrize("cls", [AirSourceHeatPump, AirSourceHeatPumpBoiler])
def test_the_switch_is_a_bool(cls):
    with pytest.raises(ValueError, match="outdoor_wet_coil"):
        _quiet(cls, outdoor_wet_coil="yes")
