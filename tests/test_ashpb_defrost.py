"""Frost and defrost on the air-source heat pump boiler (#96).

Below 5 degC outdoor the coil frosts and the unit defrosts; a rating at A2 or
A-7 is the mean over both. The boiler had no such correction and reported the
frost-free cycle (default 15 kW unit, 8 kW to a 45 degC tank: system COP 3.32
at A2, 3.17 at A0). It now applies the correction of
:class:`~tmhp.AirSourceHeatPump` (:mod:`tmhp.defrost`), on by default, in
``analyze_steady`` and in the cycle of a dynamic step. ``defrost=False``
returns what the boiler returned before, which the pinned numbers below hold.
"""

from __future__ import annotations

import math
import os
import warnings

import numpy as np
import pandas as pd
import pytest

from tmhp import ASHPB_PV_ESS, AirSourceHeatPumpBoiler, ASHPB_STC_tank
from tmhp.defrost import DefrostModel, FrostState, humidity_ratio
from tmhp.subsystems import PhotovoltaicSystem, SolarThermalCollector

pytestmark = pytest.mark.earlier_defaults  # scenarios pinned on the earlier default machine: tests/conftest.py

os.environ.setdefault("TQDM_DISABLE", "1")

FROST_KEYS = (
    "defrost_fraction [-]",
    "frost_capacity_factor [-]",
    "frost_power_factor [-]",
    "E_defrost [W]",
    "Q_defrost [W]",
    "RH_out [-]",
    "Q_ref_tank_frost_free [W]",
    "E_tot_frost_free [W]",
)

#: ``analyze_steady`` of the frost-free default boiler (``defrost=False``), the solve the boiler made before
#: the correction existed: (T0, T_tank_w, request) -> (Q_ref_tank, E_cmp, E_ou_fan, E_tot, cop_sys, m_dot_ref,
#: T_ref_evap_sat). First recorded on branch ``fix/ashpb-min-speed-search`` (5210553); recorded again on the
#: compressor maps of 2026-11-21 (#222), on the default maps when the marker stopped holding those (#274:
#: E_cmp moved by -0.07 to +0.19 %), and with the superheat fixed (#373): the first three points ran at an
#: approach of 4.7 to 5.2 K with less than 5 K of superheat and run at 5.5 K, 0.1 to 0.6 % below the COP
#: recorded before; the last, at -15 degC until then, has no operating point within PR 11 there any more.
#: Recorded again on the ten-constant maps (#442): E_cmp is 2 to 11 % higher.
FROST_FREE_STEADY = {
    (2.0, 45.0, 8000.0): (7999.999999999999, 2384.313146036238, 66.31565769735539, 2450.6288037335935, 3.264468281696437, 0.043448985441661536, -3.5),
    (0.0, 45.0, 8000.0): (7999.999999999998, 2512.883640135234, 61.40540191002452, 2574.2890420452586, 3.1076541403618148, 0.04300189248066693, -5.5),
    (-7.0, 45.0, 8000.0): (7999.999999999999, 3048.302010131054, 44.545390673196295, 3092.8474008042504, 2.586613228289153, 0.04080142368802838, -12.5),
    (2.0, 35.0, 15000.0): (14999.99999999999, 4234.179409085962, 224.60894936322188, 4458.788358449184, 3.3641426311647495, 0.074775723740313, -5.504711977247837),
    (-12.0, 55.0, 15000.0): (10593.749999999998, 5811.320927284927, 46.99678296129345, 5858.3177102462205, 1.808326301844553, 0.04870766065793163, -17.5),
}  # fmt: skip
STEADY_KEYS = (
    "Q_ref_tank [W]",
    "E_cmp [W]",
    "E_ou_fan [W]",
    "E_tot [W]",
    "cop_sys [-]",
    "m_dot_ref [kg/s]",
    "T_ref_evap_sat [°C]",
)
#: The 6 h run of :func:`_cold_run` without the correction (recorded on the
#: compressor maps of 2026-11-21, #222; again on the default maps, #274, where
#: E_tot was 8.199686135037155 kWh; again on the ten-constant maps, #442, where
#: it was 8.195046558688585 kWh before): E_tot [kWh], Q_ref_tank [kWh], final
#: and lowest tank temperature [degC], summed runtime fraction, steps with the
#: compressor on.
FROST_FREE_DYNAMIC = (
    8.818470555133974,
    18.74216317962308,
    63.75835951394356,
    46.557184756577044,
    7.496865271849234,
    9,
)


#: The no-flow state ``analyze_steady`` solves with.
STEADY_FLOW = {
    "dV_mix_w_out [m3/s]": 0.0,
    "dV_tank_w_out [m3/s]": 0.0,
    "dV_tank_w_in [m3/s]": 0.0,
    "dV_mix_sup_w_in [m3/s]": 0.0,
    "alp": 0.0,
}


def _frost_of(row: dict, T0: float, RH: float = 0.84, model: DefrostModel | None = None) -> FrostState:
    """Frost state of a row's own operating point: the frost model at its evaporating temperature (#280)."""
    model = DefrostModel() if model is None else model
    assert row["T_frost_coil [°C]"] == row["T_ref_evap_sat [°C]"]
    return model.frost_state(T0, RH, T_coil_C=row["T_ref_evap_sat [°C]"])


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _build(cls=AirSourceHeatPumpBoiler, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return cls(**kwargs)


@pytest.fixture(scope="module")
def frosting() -> AirSourceHeatPumpBoiler:
    return _build()


@pytest.fixture(scope="module")
def frost_free() -> AirSourceHeatPumpBoiler:
    return _build(defrost=False)


def _cold_run(model: AirSourceHeatPumpBoiler, **kwargs) -> pd.DataFrame:
    """Six hours at -4 to +4 degC outdoor with a morning draw, 10-minute steps."""
    n = 36
    dhw = np.zeros(n)
    dhw[3:9] = 10.0 / 60000.0
    return model.analyze_dynamic(
        simulation_period_sec=n * 600,
        dt_s=600,
        T_tank_w_init_C=58.0,
        dhw_usage_schedule=dhw,
        T0_schedule=np.linspace(-4.0, 4.0, n),
        **kwargs,
    )


@pytest.fixture(scope="module")
def cold_runs(frosting, frost_free) -> tuple[pd.DataFrame, pd.DataFrame]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return _cold_run(frosting), _cold_run(frost_free)


def _summary(df: pd.DataFrame) -> tuple[float, float, float, float, float, int]:
    to_kwh = 600.0 / 3.6e6
    return (
        float(df["E_tot [W]"].sum() * to_kwh),
        float(df["Q_ref_tank [W]"].sum() * to_kwh),
        float(df["T_tank_w [°C]"].iloc[-1]),
        float(df["T_tank_w [°C]"].min()),
        float(df["runtime_fraction [-]"].sum()),
        int(df["hp_is_on"].sum()),
    )


# ---------------------------------------------------------------------------
# the switch
# ---------------------------------------------------------------------------


def test_defrost_is_on_by_default_and_takes_the_arguments_of_the_air_to_air_model():
    assert _build().defrost == DefrostModel()
    assert _build(defrost=True).defrost == DefrostModel()
    assert _build(defrost=False).defrost is None
    assert _build(defrost=None).defrost is None
    custom = DefrostModel(RH_out=0.6, transition_K=0.0)
    assert _build(defrost=custom).defrost is custom
    with pytest.raises(ValueError, match="defrost must be"):
        _build(defrost="on")


def test_derived_boilers_pass_the_argument_on():
    assert _build(ASHPB_PV_ESS, pv=PhotovoltaicSystem()).defrost == DefrostModel()
    assert _build(ASHPB_PV_ESS, pv=PhotovoltaicSystem(), defrost=False).defrost is None
    model = DefrostModel(RH_out=0.5)
    assert _build(ASHPB_STC_tank, stc=SolarThermalCollector(), defrost=model).defrost is model


@pytest.mark.parametrize("point", list(FROST_FREE_STEADY))
def test_defrost_off_is_the_steady_result_from_before(frost_free, point):
    T0, T_tank_w, request = point
    result = frost_free.analyze_steady(T_tank_w=T_tank_w, T0=T0, Q_ref_tank=request)
    for key, expected in zip(STEADY_KEYS, FROST_FREE_STEADY[point], strict=True):
        assert result[key] == pytest.approx(expected, rel=1e-6), key
    assert result["defrost_fraction [-]"] == 0.0
    assert result["frost_capacity_factor [-]"] == result["frost_power_factor [-]"] == 1.0
    assert result["E_defrost [W]"] == result["Q_defrost [W]"] == 0.0
    assert result["Q_ref_tank_frost_free [W]"] == result["Q_ref_tank [W]"]
    assert result["E_tot_frost_free [W]"] == result["E_tot [W]"]


def test_defrost_off_is_the_dynamic_result_from_before(cold_runs):
    _, off = cold_runs
    for value, expected in zip(_summary(off), FROST_FREE_DYNAMIC, strict=True):
        assert value == pytest.approx(expected, rel=1e-6)
    assert (off["defrost_fraction [-]"] == 0.0).all()
    assert (off["E_defrost [W]"] == 0.0).all() and (off["Q_defrost [W]"] == 0.0).all()


def test_nothing_changes_where_the_coil_does_not_frost(frosting, frost_free):
    """Above 5 degC the default boiler is the frost-free one, key for key."""
    point = {"T_tank_w": 45.0, "T0": 7.0, "Q_ref_tank": 8000.0}
    on, off = frosting.analyze_steady(**point), frost_free.analyze_steady(**point)
    assert on.keys() == off.keys()
    # The coil temperature the correction would take is reported; without a frost model there is none.
    assert on["T_frost_coil [°C]"] == on["T_ref_evap_sat [°C]"] and math.isnan(off["T_frost_coil [°C]"])
    for key, value in off.items():
        if key in ("RH_out [-]", "T_frost_coil [°C]"):
            continue
        same = on[key] == value or (isinstance(value, float) and math.isnan(value) and math.isnan(on[key]))
        assert same, key
    assert on["RH_out [-]"] == 0.84 and math.isnan(off["RH_out [-]"])
    assert on["defrost_fraction [-]"] == 0.0


# ---------------------------------------------------------------------------
# steady state under frost
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("T0", [2.0, 0.0, -7.0])
def test_frosted_row_is_the_mean_of_the_frost_free_cycle_at_the_gross_duty(frosting, frost_free, T0):
    request = 8000.0
    result = frosting.analyze_steady(T_tank_w=45.0, T0=T0, Q_ref_tank=request)
    # The frost state of the operating point: the correction at its own evaporating temperature.
    frost = _frost_of(result, T0)
    assert frost.active and result["failure_reason"] == "none" and result["capacity_clamped"] is None
    # The keys and their values are those of the air-to-air model at this outdoor state.
    assert result["defrost_fraction [-]"] == pytest.approx(frost.defrost_fraction, rel=1e-12)
    assert result["frost_capacity_factor [-]"] == pytest.approx(frost.capacity_multiplier, rel=1e-12)
    assert result["frost_power_factor [-]"] == pytest.approx(frost.power_multiplier, rel=1e-12)
    assert result["RH_out [-]"] == 0.84
    # The request is met by the mean ...
    assert result["Q_ref_tank [W]"] == pytest.approx(request, rel=1e-9)
    assert result["Q_request [W]"] == request
    assert result["PLR_request [-]"] == pytest.approx(request / frosting.hp_capacity, rel=1e-12)
    q_defrost = DefrostModel.defrost_load(frost, T0, frosting.hp_capacity)
    gross = (request + q_defrost) / frost.capacity_multiplier
    assert result["Q_defrost [W]"] == pytest.approx(q_defrost, rel=1e-12)
    assert result["Q_ref_tank_frost_free [W]"] == pytest.approx(gross, rel=1e-9)
    # ... of the frost-free cycle at the gross duty and the row's outdoor approach.
    w_out = humidity_ratio(T0, 0.84)
    cycle = frost_free._calc_state(
        T0 - result["T_ref_evap_sat [°C]"], 45.0, gross, T0, flow_state=STEADY_FLOW, w_ou_a_in=w_out
    )
    assert cycle["converged"] and cycle["Q_ref_tank [W]"] == pytest.approx(gross, rel=1e-9)
    t_frac, power = frost.defrost_fraction, frost.power_multiplier
    assert result["E_tot_frost_free [W]"] == pytest.approx(cycle["E_tot [W]"], rel=1e-9)
    assert result["E_cmp [W]"] == pytest.approx(cycle["E_cmp [W]"] * (power + t_frac), rel=1e-9)
    assert result["E_defrost [W]"] == pytest.approx(cycle["E_cmp [W]"] * t_frac, rel=1e-9)
    assert result["E_ou_fan [W]"] == pytest.approx(cycle["E_ou_fan [W]"] * power, rel=1e-9)
    assert result["E_tot [W]"] == pytest.approx(result["E_cmp [W]"] + result["E_ou_fan [W]"], rel=1e-12)
    assert result["cop_sys [-]"] == pytest.approx(request / result["E_tot [W]"], rel=1e-12)
    assert result["cop_ref [-]"] == pytest.approx(request / result["E_cmp [W]"], rel=1e-12)
    assert result["PLR_delivered [-]"] == pytest.approx(request / frosting.hp_capacity, rel=1e-9)
    for key in ("T_ref_evap_sat [°C]", "T_ref_cmp_out [°C]", "cmp_rpm [rpm]", "eta_ov [-]"):
        assert result[key] == pytest.approx(cycle[key], rel=1e-9), key
    # The refrigerant flow goes with the delivered heat, and the outdoor heat closes the row's energy balance.
    assert result["m_dot_ref [kg/s]"] == pytest.approx(cycle["m_dot_ref [kg/s]"] * request / gross, rel=1e-9)
    work = result["E_cmp [W]"] - result["Q_cmp_loss [W]"]
    assert result["Q_ref_tank [W]"] - result["Q_ref_ou [W]"] == pytest.approx(work, rel=1e-9)
    # The search ranked the mean: the frost-free optimum of the gross duty, averaged over its own
    # frost, delivers the request for no less input.
    other = frost_free.analyze_steady(T_tank_w=45.0, T0=T0, Q_ref_tank=gross)
    other_frost = DefrostModel().frost_state(T0, 0.84, T_coil_C=other["T_ref_evap_sat [°C]"])
    other_heat = other_frost.capacity_multiplier * gross - DefrostModel.defrost_load(
        other_frost, T0, frosting.hp_capacity
    )
    other_power = other_frost.power_multiplier * other["E_tot [W]"] + other_frost.defrost_fraction * other["E_cmp [W]"]
    assert result["E_tot [W]"] / request <= other_power / other_heat * (1.0 + 1e-6)
    # Frost costs efficiency: less than the frost-free row at the same request.
    assert result["cop_sys [-]"] < 0.95 * FROST_FREE_STEADY[(T0, 45.0, request)][4]


def test_correction_switches_on_at_five_degrees(frosting):
    """The EnergyPlus switch at 5 degC by default; continuous below it, and with a ramp continuous at 5 degC too."""
    cops = {
        T0: frosting.analyze_steady(T_tank_w=45.0, T0=T0, Q_ref_tank=10000.0)["cop_sys [-]"]
        for T0 in (5.2, 5.0, 4.8, 4.0, 3.0, 2.0)
    }
    assert cops[5.0] < 0.9 * cops[5.2]  # the switch
    assert cops[4.8] == pytest.approx(cops[5.0], rel=0.02)
    ordered = [cops[T0] for T0 in (5.0, 4.8, 4.0, 3.0, 2.0)]
    assert all(a > b for a, b in zip(ordered, ordered[1:], strict=False))
    ramp = _build(defrost=DefrostModel(transition_K=3.0))
    ramped = {
        T0: ramp.analyze_steady(T_tank_w=45.0, T0=T0, Q_ref_tank=10000.0)["cop_sys [-]"] for T0 in (5.2, 5.0, 2.0)
    }
    assert ramped[5.0] == pytest.approx(ramped[5.2], rel=0.01)
    assert ramped[2.0] == pytest.approx(cops[2.0], rel=1e-9)  # in full below the ramp


def test_outdoor_humidity_is_an_optional_input(frosting):
    point = {"T_tank_w": 45.0, "T0": 0.0, "Q_ref_tank": 8000.0}
    default = frosting.analyze_steady(**point)
    dry = frosting.analyze_steady(**point, RH_out=0.4)
    humid = frosting.analyze_steady(**point, RH_out=1.0)
    assert dry["RH_out [-]"] == 0.4 and humid["RH_out [-]"] == 1.0
    assert dry["defrost_fraction [-]"] < default["defrost_fraction [-]"] < humid["defrost_fraction [-]"]
    assert dry["cop_sys [-]"] > default["cop_sys [-]"] > humid["cop_sys [-]"]
    with pytest.raises(ValueError, match="relative humidity"):
        frosting.analyze_steady(**point, RH_out=84.0)
    frame = frosting.analyze_steady(**point, return_dict=False)
    assert isinstance(frame, pd.DataFrame) and frame["defrost_fraction [-]"].iloc[0] == default["defrost_fraction [-]"]


def test_request_the_unit_cannot_make_up_under_frost_is_delivered_short(frosting, frost_free):
    """A-7/W35 at the nameplate: the compressor is at its speed ceiling before the mean reaches 15 kW.

    (At A0/W35 the frost-free duty that makes up 15 kW, 18.9 kW, is still below the ceiling's 20.1 kW.)
    """
    result = frosting.analyze_steady(T_tank_w=35.0, T0=-7.0, Q_ref_tank=15000.0)
    assert result["failure_reason"] == "none" and result["capacity_clamped"] == "max"
    assert result["cmp_rpm [rpm]"] == pytest.approx(60.0 * frosting.rps_max, rel=1e-9)
    assert result["Q_request [W]"] == 15000.0
    delivered = result["frost_capacity_factor [-]"] * result["Q_ref_tank_frost_free [W]"] - result["Q_defrost [W]"]
    assert result["Q_ref_tank [W]"] == pytest.approx(delivered, rel=1e-12)
    assert 0.9 * 15000.0 < result["Q_ref_tank [W]"] < 15000.0 * (1.0 - 0.01)
    # Frost-free, the same request is met.
    assert frost_free.analyze_steady(T_tank_w=35.0, T0=-7.0, Q_ref_tank=15000.0)["capacity_clamped"] is None


def test_envelope_ceiling_under_frost_reports_the_mean_it_delivers(frosting, frost_free):
    """A-12/W55: the pressure-ratio ceiling sets the duty, frost lowers what reaches the tank."""
    limited = frost_free.analyze_steady(T_tank_w=55.0, T0=-12.0, Q_ref_tank=15000.0)
    assert limited["capacity_clamped"] == "max" and limited["capacity_binding"] == "pressure_ratio"
    result = frosting.analyze_steady(T_tank_w=55.0, T0=-12.0, Q_ref_tank=15000.0)
    assert result["capacity_clamped"] == "max" and result["capacity_binding"] == "pressure_ratio"
    assert result["Q_request [W]"] == 15000.0
    assert result["Q_max [W]"] == result["Q_ref_tank [W]"]
    # The frost is that of the ceiling's own operating point ...
    frost = _frost_of(result, -12.0)
    assert result["frost_capacity_factor [-]"] == pytest.approx(frost.capacity_multiplier, rel=1e-12)
    # ... held at the same ceiling as the frost-free request. Each search for the ceiling stops within 1 % of
    # the duty it was asked for (the bisection of the duty reduction), so the two agree to that resolution.
    assert result["Q_ref_tank_frost_free [W]"] == pytest.approx(limited["Q_ref_tank [W]"], rel=0.01)
    assert result["Q_ref_tank [W]"] == pytest.approx(
        result["frost_capacity_factor [-]"] * result["Q_ref_tank_frost_free [W]"] - result["Q_defrost [W]"], rel=1e-12
    )
    assert result["Q_ref_tank [W]"] < 0.9 * limited["Q_ref_tank [W]"]


def test_frosted_request_below_the_floor_is_off_and_the_floor_is_the_frosted_mean():
    """Below the bottom of the range the unit does not run; the bottom is the floor candidate's frosted mean.

    A unit with a high speed floor (45 rev/s). Each candidate of the search frosts at its own
    evaporating temperature (#280), so the least floor delivery the search finds (``Q_min [W]``) is
    already the mean over frosting and defrost: the request's basis.
    """
    T0 = 2.0
    boiler = _build(rps_min=45.0)
    result = boiler.analyze_steady(T_tank_w=35.0, T0=T0, Q_ref_tank=1500.0)
    assert result["failure_reason"] == "compressor_min_speed" and result["capacity_clamped"] == "min"
    assert result["Q_ref_tank [W]"] == 0.0 and result["E_tot [W]"] == 0.0
    assert result["Q_defrost [W]"] == 0.0 and result["defrost_fraction [-]"] == 0.0
    # Under the frost-free bottom of the range: the frost and its defrosts take their share.
    frost_free = _build(rps_min=45.0, defrost=False).analyze_steady(T_tank_w=35.0, T0=T0, Q_ref_tank=1500.0)
    assert frost_free["failure_reason"] == "compressor_min_speed"
    assert 1500.0 < result["Q_min [W]"] < 0.9 * frost_free["Q_min [W]"]
    # A vanishing request is off as well: no defrost loss is paid for nothing.
    small = boiler.analyze_steady(T_tank_w=35.0, T0=T0, Q_ref_tank=15.0)
    assert small["failure_reason"] == "compressor_min_speed" and small["Q_defrost [W]"] == 0.0
    assert small["Q_min [W]"] == pytest.approx(result["Q_min [W]"], rel=1e-9)
    # The bottom of the range runs, frosted at its own evaporating temperature: its mean is what was asked.
    floor = boiler.analyze_steady(T_tank_w=35.0, T0=T0, Q_ref_tank=1.001 * result["Q_min [W]"])
    assert floor["failure_reason"] == "none" and floor["cmp_rpm [rpm]"] / 60.0 == pytest.approx(45.0, rel=1e-6)
    # Met to the floor's search tolerance (tmhp._opt_utils.FLOOR_MATCH_RTOL).
    assert floor["Q_ref_tank [W]"] == pytest.approx(1.001 * result["Q_min [W]"], rel=2e-4)
    frost = _frost_of(floor, T0)
    assert frost.active and floor["frost_capacity_factor [-]"] == pytest.approx(frost.capacity_multiplier, rel=1e-12)
    assert floor["Q_ref_tank [W]"] == pytest.approx(
        floor["frost_capacity_factor [-]"] * floor["Q_ref_tank_frost_free [W]"] - floor["Q_defrost [W]"], rel=1e-9
    )


def test_bottom_of_the_range_frosts_at_its_own_evaporating_temperature(frosting, frost_free):
    """The default unit at A2/W35: 1.5 kW is below the bottom of the range with and without frost.

    The least floor delivery the search finds evaporates 5.5 K below the outdoor air, the approach the
    superheat needs, below the frost point of the air (-0.5 degC), and frosts: the frosted bottom of
    the range is lower than the frost-free one. Just above it the unit runs next to its speed floor,
    the coil at its own evaporating temperature.
    """
    point = {"T_tank_w": 35.0, "T0": 2.0, "Q_ref_tank": 1500.0}
    result, reference = frosting.analyze_steady(**point), frost_free.analyze_steady(**point)
    assert result["failure_reason"] == reference["failure_reason"] == "compressor_min_speed"
    assert result["defrost_fraction [-]"] == 0.0 and result["frost_capacity_factor [-]"] == 1.0
    assert 1500.0 < result["Q_min [W]"] < 0.9 * reference["Q_min [W]"]
    above = frosting.analyze_steady(**{**point, "Q_ref_tank": 1.01 * result["Q_min [W]"]})
    assert above["failure_reason"] == "none"
    assert frosting.rps_min <= above["cmp_rpm [rpm]"] / 60.0 < 1.02 * frosting.rps_min
    assert above["T_ref_evap_sat [°C]"] == pytest.approx(2.0 - 5.5, abs=1e-9) and above["defrost_fraction [-]"] > 1e-2
    frost = _frost_of(above, 2.0)
    assert above["frost_capacity_factor [-]"] == pytest.approx(frost.capacity_multiplier, rel=1e-12)


def test_rows_that_do_not_run_carry_neutral_frost_keys(frosting):
    off = frosting.analyze_steady(T_tank_w=45.0, T0=0.0, Q_ref_tank=0.0)
    refused = _build(ref="R32", hp_capacity=8000.0).analyze_steady(T_tank_w=65.0, T0=-7.0, Q_ref_tank=8000.0)
    assert refused["hp_is_on"] is False and refused["failure_reason"] != "none"
    for row in (off, refused):
        assert all(key in row for key in FROST_KEYS)
        assert row["defrost_fraction [-]"] == 0.0 and row["E_defrost [W]"] == 0.0 and row["Q_defrost [W]"] == 0.0
        assert row["frost_capacity_factor [-]"] == 1.0 and row["frost_power_factor [-]"] == 1.0
        assert row["Q_ref_tank_frost_free [W]"] == 0.0 and row["E_tot_frost_free [W]"] == 0.0


def test_undecorated_solve_is_still_reachable(frosting, frost_free):
    """``analyze_steady.__wrapped__`` is one solve of the request (with its frost: the search ranks the mean)."""
    raw = AirSourceHeatPumpBoiler.analyze_steady.__wrapped__(frosting, 45.0, 0.0, 8000.0)
    row = frosting.analyze_steady(T_tank_w=45.0, T0=0.0, Q_ref_tank=8000.0)
    assert raw["Q_ref_tank [W]"] == pytest.approx(8000.0, rel=1e-9)
    assert raw["cop_sys [-]"] == pytest.approx(row["cop_sys [-]"], rel=1e-12)
    assert raw["defrost_fraction [-]"] == row["defrost_fraction [-]"] > 0.0
    free = AirSourceHeatPumpBoiler.analyze_steady.__wrapped__(frost_free, 45.0, 0.0, 8000.0)
    assert free["cop_sys [-]"] == pytest.approx(FROST_FREE_STEADY[(0.0, 45.0, 8000.0)][4], rel=1e-6)


# ---------------------------------------------------------------------------
# dynamic run under frost
# ---------------------------------------------------------------------------


def test_dynamic_run_reports_the_mean_over_frost_and_defrost(cold_runs):
    on, off = cold_runs
    assert all(key in on.columns for key in FROST_KEYS)
    assert set(on.columns) == set(off.columns)
    running = on[on["hp_is_on"]]
    resting = on[~on["hp_is_on"]]
    assert len(running) >= 6 and len(resting) >= 6
    # Every running step is below 5 degC here: all of them frost.
    assert (running["defrost_fraction [-]"] > 0.0).all() and (running["frost_capacity_factor [-]"] < 1.0).all()
    assert (running["E_defrost [W]"] > 0.0).all() and (running["Q_defrost [W]"] > 0.0).all()
    assert (resting["defrost_fraction [-]"] == 0.0).all() and (resting["E_defrost [W]"] == 0.0).all()
    assert (resting["Q_ref_tank_frost_free [W]"] == 0.0).all()
    # Step averages: heat and power of the frost-free cycle scale with the run time like the delivered ones.
    full = running[running["runtime_fraction [-]"] == 1.0]
    part = running[running["runtime_fraction [-]"] < 1.0]
    assert len(full) >= 2 and len(part) >= 1
    for frame in (full, part):
        delivered = frame["frost_capacity_factor [-]"] * frame["Q_ref_tank_frost_free [W]"] - frame["Q_defrost [W]"]
        np.testing.assert_allclose(frame["Q_ref_tank [W]"], delivered, rtol=1e-9)
        np.testing.assert_allclose(frame["cop_sys [-]"], frame["Q_ref_tank [W]"] / frame["E_tot [W]"], rtol=1e-9)
    # The thermostat asks for the nameplate and gets it as the mean, or less at the ceiling.
    assert (full["Q_ref_tank [W]"] <= 15000.0 * (1.0 + 1e-9)).all()
    # The same water is heated for more electricity.
    e_on, q_on, *_ = _summary(on)
    e_off, q_off, *_ = _summary(off)
    assert q_on == pytest.approx(q_off, rel=0.05)
    assert q_on / e_on < 0.92 * (q_off / e_off)


def test_dynamic_humidity_schedule_and_step_input(frosting):
    n = 6
    schedule = {
        "simulation_period_sec": n * 600,
        "dt_s": 600,
        "T_tank_w_init_C": 55.0,
        "dhw_usage_schedule": np.zeros(n),
        "T0_schedule": np.full(n, 0.0),
    }
    default = frosting.analyze_dynamic(**schedule)
    dry = frosting.analyze_dynamic(**schedule, RH_out_schedule=np.full(n, 0.4))
    assert default["hp_is_on"].iloc[0] and dry["hp_is_on"].iloc[0]
    assert dry["RH_out [-]"].iloc[0] == 0.4 and default["RH_out [-]"].iloc[0] == 0.84
    assert dry["defrost_fraction [-]"].iloc[0] < default["defrost_fraction [-]"].iloc[0]
    assert dry["E_tot [W]"].sum() < default["E_tot [W]"].sum()
    with pytest.raises(ValueError, match="RH_out_schedule length"):
        frosting.analyze_dynamic(**schedule, RH_out_schedule=np.full(n + 1, 0.4))
    # The step kernel takes the humidity as an optional input and forgets it on the next call.
    inputs = {"n": 0, "current_time_s": 0.0, "T0": 0.0, "dV_mix_w_out": 0.0, "T_sup_w": 15.0, "T_sur": 20.0}
    state = frosting.make_initial_state(55.0)
    _, with_humidity = frosting.step(state, {**inputs, "RH_out": 0.4}, 600.0)
    _, without = frosting.step(state, inputs, 600.0)
    assert with_humidity["RH_out [-]"] == 0.4 and without["RH_out [-]"] == 0.84
    assert without["defrost_fraction [-]"] == pytest.approx(default["defrost_fraction [-]"].iloc[0], rel=1e-12)


def test_warm_day_is_untouched_by_the_default(frosting, frost_free):
    n = 6
    schedule = {
        "simulation_period_sec": n * 600,
        "dt_s": 600,
        "T_tank_w_init_C": 55.0,
        "dhw_usage_schedule": np.zeros(n),
        "T0_schedule": np.full(n, 8.0),
    }
    on, off = frosting.analyze_dynamic(**schedule), frost_free.analyze_dynamic(**schedule)
    shared = [c for c in off.columns if c not in ("RH_out [-]", "T_frost_coil [°C]")]
    pd.testing.assert_frame_equal(on[shared], off[shared], check_exact=True)
    running = on["hp_is_on"]
    assert running.any()
    np.testing.assert_array_equal(on.loc[running, "T_frost_coil [°C]"], on.loc[running, "T_ref_evap_sat [°C]"])


# ---------------------------------------------------------------------------
# every row carries the frost keys
# ---------------------------------------------------------------------------


def test_every_steady_row_has_the_same_keys_with_and_without_frost(frosting):
    """Running, frosting, speed-floor, capacity-limited, off, below-the-floor and refused rows: one key set."""
    rows = {
        "frost-free": frosting.analyze_steady(T_tank_w=45.0, T0=7.0, Q_ref_tank=8000.0),
        "frosting": frosting.analyze_steady(T_tank_w=45.0, T0=0.0, Q_ref_tank=8000.0),
        "speed floor": frosting.analyze_steady(T_tank_w=35.0, T0=2.0, Q_ref_tank=2900.0),
        # No operating point (#278): off, with the outdoor air the request was asked under.
        "below the floor": frosting.analyze_steady(T_tank_w=35.0, T0=2.0, Q_ref_tank=1500.0),
        "speed ceiling": frosting.analyze_steady(T_tank_w=35.0, T0=-7.0, Q_ref_tank=15000.0),
        "reduced": frosting.analyze_steady(T_tank_w=55.0, T0=-12.0, Q_ref_tank=15000.0),
        "off": frosting.analyze_steady(T_tank_w=45.0, T0=0.0, Q_ref_tank=0.0),
        # No duty runs against an 80 degC tank at -7 degC.
        "refused": frosting.analyze_steady(T_tank_w=80.0, T0=-7.0, Q_ref_tank=1500.0),
    }
    assert rows["refused"]["hp_is_on"] is False and rows["refused"]["failure_reason"] != "none"
    assert rows["speed floor"]["failure_reason"] == "none" and rows["speed floor"]["defrost_fraction [-]"] > 0.0
    assert rows["below the floor"]["failure_reason"] == "compressor_min_speed"
    assert rows["below the floor"]["RH_out [-]"] == 0.84
    keys = set(rows["frost-free"])
    for name, row in rows.items():
        assert set(row) == keys, (name, set(row) ^ keys)
        for key in FROST_KEYS:
            # The humidity is NaN where nothing is asked of the unit: no correction, no humidity used.
            expect_number = key != "RH_out [-]" or name != "off"
            assert isinstance(row[key], float) and math.isfinite(row[key]) is expect_number, (name, key)
    # A capacity-limited frosting row reports what it delivers, against what was asked.
    for name in ("speed ceiling", "reduced"):
        row = rows[name]
        assert row["capacity_clamped"] == "max" and row["capacity_binding"] is not None
        assert row["Q_max [W]"] == row["Q_ref_tank [W]"] < row["Q_request [W]"] == 15000.0


def test_every_dynamic_row_has_the_frost_keys(cold_runs):
    on, off = cold_runs
    numeric = [key for key in FROST_KEYS if key != "RH_out [-]"]
    assert not on[list(FROST_KEYS)].isna().any().any()
    assert not off[numeric].isna().any().any()
    assert off["RH_out [-]"].isna().all()  # no frost model, no humidity used
    # A step the thermostat called carries the nameplate request, frost or not.
    called = on[on["hp_is_on"]]
    assert (called["Q_request [W]"] == 15000.0).all()
    limited = called[called["capacity_clamped"] == "max"]
    running_heat = limited["Q_ref_tank [W]"] / limited["runtime_fraction [-]"]
    np.testing.assert_allclose(limited["Q_max [W]"], running_heat, rtol=1e-9)
