"""The compressor closed with eta_v, eta_ov and f_loss alone (#274).

Every family solves the compressor with ::

    m_dot      = rho_1 V N eta_v
    E_cmp      = m_dot (h_2s - h_1) / eta_ov
    Q_cmp_loss = f_loss E_cmp
    h_2        = h_1 + (E_cmp - Q_cmp_loss) / m_dot

so the discharge enthalpy follows from the energy balance, and no isentropic or
electromechanical efficiency is defined. A model takes no efficiencies of its own,
only scale factors on the default maps (``compressor_scale``).
"""

from __future__ import annotations

import inspect

import pytest

from tests._min_capacity import solve_running
from tmhp import (
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPump,
    GroundSourceHeatPumpBoiler,
    WaterSourceHeatPumpBoiler,
)
from tmhp.compressor_efficiency import CompressorMapScale, map_eta_v
from tmhp.compressor_speed import RATED_POINT_AIR_TO_WATER, RatedPoint, refrigerant_aware_displacement
from tmhp.refrigerant import props_si

FAMILIES = (
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPump,
    GroundSourceHeatPumpBoiler,
    WaterSourceHeatPumpBoiler,
)
REMOVED = ("eta_cmp_isen", "eta_cmp_vol", "eta_cmp", "eta_cmp_mech", "eta_cmp_electro_mech", "eta_v", "eta_em")


def _isentropic_discharge(row: dict, ref: str) -> float:
    s1 = props_si("S", "P", row["P_ref_cmp_in [Pa]"], "H", row["h_ref_cmp_in [J/kg]"], ref)
    return props_si("H", "P", row["P_ref_cmp_out [Pa]"], "S", s1, ref)


def _balance(row: dict, ref: str) -> None:
    m_dot, e_cmp, q_loss = row["m_dot_ref [kg/s]"], row["E_cmp [W]"], row["Q_cmp_loss [W]"]
    h1, h2 = row["h_ref_cmp_in [J/kg]"], row["h_ref_cmp_out [J/kg]"]
    h2s = _isentropic_discharge(row, ref)
    assert e_cmp == pytest.approx(m_dot * (h2 - h1) + q_loss, rel=1e-9)
    assert e_cmp == pytest.approx(m_dot * (h2s - h1) / row["eta_ov [-]"], rel=1e-6)
    assert q_loss == pytest.approx(row["f_loss [-]"] * e_cmp, rel=1e-12)


@pytest.mark.parametrize("cls", FAMILIES)
@pytest.mark.parametrize("name", REMOVED)
def test_the_old_efficiency_arguments_are_gone(cls, name):
    assert name not in inspect.signature(cls.__init__).parameters
    with pytest.raises(TypeError):
        cls(**{name: 0.7})


@pytest.mark.parametrize("cls", FAMILIES)
def test_every_family_takes_the_scale_and_nothing_else(cls):
    assert "compressor_scale" in inspect.signature(cls.__init__).parameters
    with pytest.raises(TypeError, match="CompressorMapScale"):
        cls(compressor_scale={"k_ov": 1.2})


def _running_row(cls) -> tuple[dict, str]:
    """A running point of a default machine of a family, and its refrigerant."""
    hp = cls()
    if cls is AirSourceHeatPump or cls is GroundSourceHeatPump:
        row = hp.analyze_steady(T0=7.0, T_a_room=20.0, Q_r_iu=-2500.0)
    else:
        outside = {"T0": 7.0} if cls is AirSourceHeatPumpBoiler else {"T_source": 10.0}
        row = hp.analyze_steady(T_tank_w=45.0, Q_ref_tank=5000.0, return_dict=True, **outside)
    return row, hp.ref


@pytest.mark.parametrize("cls", FAMILIES)
def test_every_family_solves_on_the_equations_of_the_maps(cls):
    """The three quantities of a result are the ten-constant equations at its own states and speed (#442)."""
    row, ref = _running_row(cls)
    assert row["failure_reason"] == "none" and row["E_cmp [W]"] > 0.0
    n = row["cmp_rpm [rpm]"] / 60.0 / 60.0  # rpm -> rev/s, over the 60 rev/s of the maps
    h_1, P_1, P_2 = row["h_ref_cmp_in [J/kg]"], row["P_ref_cmp_in [Pa]"], row["P_ref_cmp_out [Pa]"]
    pr, p_c = P_2 / P_1, P_2 / 1e5
    w = props_si("D", "P", P_1, "H", h_1, ref) * (_isentropic_discharge(row, ref) - h_1) / 1e5
    eta_ov = w / (0.5031144244 * w + 0.2179763219 * p_c + 0.1028324847 * p_c / n + 0.7222787760 * n**2)
    assert row["eta_ov [-]"] == pytest.approx(eta_ov, rel=1e-6)
    assert row["eta_v [-]"] == pytest.approx(1.0075313414 - 0.0092769155 * pr - 0.0056427642 * pr / n, rel=1e-8)
    assert row["f_loss [-]"] == pytest.approx(0.0958334902 - 0.0027870411 * pr + 0.0083868803 * pr / n, rel=1e-8)


def test_the_energy_balance_closes_on_an_air_source_boiler():
    # The running cycle: frost and defrost average a row's powers and heats over a period, and a
    # request below the smallest continuous duty is the unit off (read at that duty instead).
    hp = AirSourceHeatPumpBoiler(defrost=False)
    for T0, T_tank, Q in ((-7.0, 45.0, 6000.0), (7.0, 35.0, 4000.0), (15.0, 55.0, 3000.0)):
        row = solve_running(hp, T_tank_w=T_tank, T0=T0, Q_ref_tank=Q, return_dict=True)
        assert row["failure_reason"] == "none"
        _balance(row, hp.ref)


def test_the_energy_balance_closes_on_an_air_to_air_unit_in_both_modes():
    hp = AirSourceHeatPump()
    for T0, room, Q in ((7.0, 20.0, 2500.0), (35.0, 27.0, -2500.0)):
        row = hp.analyze_steady(T0=T0, T_a_room=room, Q_r_iu=Q)
        assert row["failure_reason"] == "none"
        _balance(row, hp.ref)


def test_a_large_heat_loss_puts_the_discharge_below_the_isentropic_enthalpy():
    """eta_ov near 0.75 and f_loss near 0.3: h_2 < h_2s, and the power is m_dot (h_2s - h_1) / eta_ov."""
    hp = AirSourceHeatPumpBoiler(compressor_scale=CompressorMapScale(k_ov=0.35, k_f=2.6))
    row = solve_running(hp, T_tank_w=35.0, T0=7.0, Q_ref_tank=4000.0, return_dict=True)
    assert row["failure_reason"] == "none"
    assert row["eta_ov [-]"] > 0.7 and row["f_loss [-]"] > 0.28
    assert row["h_ref_cmp_out [J/kg]"] < _isentropic_discharge(row, hp.ref)
    _balance(row, hp.ref)


def test_the_identity_scale_is_the_default_machine():
    a = AirSourceHeatPumpBoiler()
    b = AirSourceHeatPumpBoiler(compressor_scale=CompressorMapScale())
    ra = a.analyze_steady(T_tank_w=45.0, T0=2.0, Q_ref_tank=5000.0, return_dict=True)
    rb = b.analyze_steady(T_tank_w=45.0, T0=2.0, Q_ref_tank=5000.0, return_dict=True)
    assert a.rps_rated == b.rps_rated
    for key in ("E_cmp [W]", "Q_cmp_loss [W]", "cmp_rpm [rpm]", "T_ref_cmp_out [°C]"):
        assert ra[key] == rb[key], key


def test_a_scaled_compressor_takes_more_power_for_the_same_heat():
    base = AirSourceHeatPumpBoiler()
    worse = AirSourceHeatPumpBoiler(compressor_scale=CompressorMapScale(k_ov=1.3))
    a = base.analyze_steady(T_tank_w=45.0, T0=7.0, Q_ref_tank=5000.0, return_dict=True)
    b = worse.analyze_steady(T_tank_w=45.0, T0=7.0, Q_ref_tank=5000.0, return_dict=True)
    assert b["eta_ov [-]"] < a["eta_ov [-]"] and b["E_cmp [W]"] > a["E_cmp [W]"]


def test_an_off_row_has_no_heat_loss():
    hp = AirSourceHeatPumpBoiler()
    row = hp.analyze_steady(T_tank_w=45.0, T0=7.0, Q_ref_tank=0.0, return_dict=True)
    assert row["E_cmp [W]"] == 0.0 and row["Q_cmp_loss [W]"] == 0.0


def test_the_displacement_reads_the_maps_at_the_rating_point():
    """Without an eta_v the displacement takes the (scaled) map's at the rated point; a heating rating also eta_ov and f_loss."""
    rated = RatedPoint(T_evap_C=2.0, T_cond_C=40.0, rps=60.0, duty="cooling", basis="test")
    p_e = props_si("P", "T", rated.T_evap_C + 273.15, "Q", 1, "R32")
    p_c = props_si("P", "T", rated.T_cond_C + 273.15, "Q", 1, "R32")
    eta_v = map_eta_v(p_c / p_e, 60.0)
    with_map = refrigerant_aware_displacement(5000.0, "R32", rated)
    given = refrigerant_aware_displacement(5000.0, "R32", rated, eta_v=eta_v)
    assert with_map == pytest.approx(given, rel=1e-12)
    assert refrigerant_aware_displacement(
        5000.0, "R32", rated, compressor_scale=CompressorMapScale(k_v=0.5)
    ) == pytest.approx(2.0 * with_map, rel=1e-12)
    heating = refrigerant_aware_displacement(5000.0, "R32", RATED_POINT_AIR_TO_WATER)
    lossless = refrigerant_aware_displacement(
        5000.0, "R32", RATED_POINT_AIR_TO_WATER, compressor_scale=CompressorMapScale(k_f=0.0)
    )
    # all of the input reaches the gas: more heat per kilogram, a smaller displacement
    assert lossless < heating
