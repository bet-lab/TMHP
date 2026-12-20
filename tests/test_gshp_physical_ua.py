"""Physical HX sizing, legacy adapter and GSHP compressor loss accounting."""

import math

import pytest

from tmhp import GroundSourceHeatPump
from tmhp.compressor_efficiency import CompressorMapScale
from tmhp.ground_flow_control import failed_ground_point
from tmhp.ground_loop import ground_hx_UA
from tmhp.heat_exchanger import calc_ground_hx_UA_from_capacity

from ._compressor_double import CompressorDouble, build

_KW = dict(ref="R410A", hp_capacity=8000, R_b=0.2, t_max_s=3600)


def model(**kwargs):
    return GroundSourceHeatPump(**_KW, **kwargs)


@pytest.mark.parametrize("capacity,expected", [(4000, 720), (8000, 1440), (10000, 1800), (12000, 2160)])
def test_ground_UA_capacity_scaling(capacity, expected):
    """The proportional rule, selected by ``ground_hx_ua_per_capacity`` (deprecated), for both refrigerant roles.

    The default is the rating-point LMTD of the stratum (tests/test_hx_rated_lmtd.py).
    """
    assert calc_ground_hx_UA_from_capacity(capacity) == pytest.approx(expected)
    hp = GroundSourceHeatPump(hp_capacity=capacity, R_b=0.2, t_max_s=3600, ground_hx_ua_per_capacity=0.18)
    assert hp.UA_ground_rated == pytest.approx(expected)
    assert hp.UA_ground_evap_rated == hp.UA_ground_rated
    assert not {"LMTD_ground_cond_rated", "LMTD_ground_evap_rated"} & set(hp.default_input_estimates)
    assert calc_ground_hx_UA_from_capacity(2 * capacity) == pytest.approx(2 * expected)


@pytest.mark.parametrize(
    "capacity,k",
    [
        (0, 0.18),
        (-1, 0.18),
        (math.nan, 0.18),
        (math.inf, 0.18),
        (8000, 0),
        (8000, -1),
        (8000, math.nan),
        (8000, math.inf),
        (1e308, 1e308),
    ],
)
def test_invalid_ground_UA_inputs(capacity, k):
    with pytest.raises(ValueError):
        calc_ground_hx_UA_from_capacity(capacity, k)


def test_explicit_ground_UA_and_air_UA_are_independent():
    automatic = model(ground_hx_ua_per_capacity=0.2)
    assert automatic.UA_ground_rated == pytest.approx(1600)
    overridden = model(UA_ground_rated=2300, ground_hx_ua_per_capacity=0.2)
    assert overridden.UA_ground_rated == 2300
    # The indoor coil keeps its own default (the water-to-air indoor-coil LMTD) whatever the ground side.
    assert automatic.UA_iu_rated == overridden.UA_iu_rated
    assert automatic.UA_iu_rated == pytest.approx(8000.0 / automatic.default_input_estimates["LMTD_iu_rated"].value)
    assert model(UA_ground_rated=2300, UA_iu_rated=900).UA_iu_rated == 900


@pytest.mark.parametrize("load,mode", [(4000, "cooling"), (-4000, "heating")])
def test_physical_UA_is_identical_across_modes(load, mode):
    hp = model(UA_ground_rated=1440, UA_iu_rated=640, variable_ground_hx_UA=True, m_dot_ref_rated=0.04)
    assert hp._rated_hx_UAs(mode) == (1440, 640)
    row = hp._calc_state(10, 10, load, 26, 26)
    assert row is not None
    assert row["UA_ground_rated [W/K]"] == 1440
    assert row["UA_iu_rated [W/K]"] == 640
    assert row["UA_ground [W/K]"] == pytest.approx(ground_hx_UA(hp._ground_settings, 1440, 1, row["m_dot_ref [kg/s]"]))
    assert ground_hx_UA(hp._ground_settings, hp.UA_ground_rated, 1, 0.04) == pytest.approx(1440)


def test_deprecated_roles_preserve_explicit_legacy_mapping_and_physical_inputs_win():
    with pytest.warns(
        DeprecationWarning, match=r"UA_(cond|evap)=\.\.\.\) is deprecated; use LMTD_ground_cond_rated and LMTD_iu_rated"
    ):
        legacy = model(UA_cond=2000, UA_evap=1500)
    assert legacy._rated_hx_UAs("cooling") == (2000, 1500)
    assert legacy._rated_hx_UAs("heating") == (1500, 2000)
    with pytest.warns(DeprecationWarning):
        physical = model(UA_cond=2000, UA_evap=1500, UA_ground_rated=1440, UA_iu_rated=640)
    assert physical._rated_hx_UAs("cooling") == physical._rated_hx_UAs("heating") == (1440, 640)


@pytest.mark.parametrize("load", [4000, -4000])
def test_efficiencies_correct_power_speed_and_refrigerant_energy_balance(load):
    # Two compressors with the same discharge enthalpy (1 - f_loss) / eta_ov = 1.25: the second delivers 0.9 of
    # the swept volume and loses 0.2 of its input through the shell.
    ideal_compressor = CompressorDouble(eta_v=1.0, eta_ov=0.8, f_loss=0.0)
    real_compressor = CompressorDouble(eta_v=0.9, eta_ov=0.64, f_loss=0.2)
    ideal = build(GroundSourceHeatPump, ideal_compressor, **_KW, V_cmp_ref=1.2e-5)._calc_state(10, 10, load, 26, 26)
    real = build(GroundSourceHeatPump, real_compressor, **_KW, V_cmp_ref=1.2e-5)._calc_state(10, 10, load, 26, 26)
    assert ideal is not None and real is not None
    assert real["eta_v [-]"] == 0.9 and real["f_loss [-]"] == 0.2
    assert real["m_dot_ref [kg/s]"] == pytest.approx(ideal["m_dot_ref [kg/s]"])
    assert real["E_cmp [W]"] == pytest.approx(ideal["E_cmp [W]"] / 0.8)
    assert real["cmp_rpm [rpm]"] == pytest.approx(ideal["cmp_rpm [rpm]"] / 0.9)
    assert real["E_cmp_ref [W]"] == pytest.approx(0.8 * real["E_cmp [W]"])
    assert real["E_cmp_loss [W]"] == pytest.approx(0.2 * real["E_cmp [W]"])
    assert real["Q_cmp_loss [W]"] == pytest.approx(real["E_cmp_loss [W]"])
    condenser = real["Q_ref_ground [W]"] if load > 0 else real["Q_ref_iu [W]"]
    evaporator = real["Q_ref_iu [W]"] if load > 0 else real["Q_ref_ground [W]"]
    assert condenser == pytest.approx(evaporator + real["E_cmp_ref [W]"])
    assert real["E_tot [W]"] == pytest.approx(real["E_cmp [W]"] + real["E_pmp [W]"] + real["E_iu_fan [W]"])
    net_air_heat = abs(real["Q_a_iu_out [W]"] - real["Q_a_iu_in [W]"])
    assert real["cop_sys [-]"] == pytest.approx(net_air_heat / real["E_tot [W]"])


@pytest.mark.parametrize(
    "kwargs",
    [
        {"UA_ground_rated": 0},
        {"UA_iu_rated": -1},
    ],
)
def test_invalid_physical_UA(kwargs):
    with pytest.raises(ValueError):
        model(**kwargs)


def test_off_and_failed_points_have_no_compressor_loss_or_work():
    row = model()._calc_state(5, 5, 0, 26, 26)
    assert row is not None
    assert row["E_cmp [W]"] == row["E_cmp_ref [W]"] == row["E_cmp_loss [W]"] == 0
    failed = failed_ground_point("ground_hx_capacity_insufficient", {"E_cmp_ref [W]": 80, "E_cmp_loss [W]": 20})
    assert failed["E_cmp_ref [W]"] == failed["E_cmp_loss [W]"] == 0


def test_a_volumetric_efficiency_above_one_reaches_the_cycle_as_it_is():
    """eta_v has no upper bound (#274): a scale that lifts it above one is not clipped back to one."""
    hp = model(compressor_scale=CompressorMapScale(k_v=1.1))
    row = hp._calc_state(10, 10, 4000, 26, 26)
    assert row is not None
    assert row["eta_v [-]"] > 1.0
    speed = row["cmp_rpm [rpm]"] / 60.0
    assert row["m_dot_ref [kg/s]"] == pytest.approx(
        hp.V_cmp_ref * row["rho_ref_cmp_in [kg/m3]"] * row["eta_v [-]"] * speed
    )
    assert row["Q_ref_iu [W]"] == pytest.approx(4000)
