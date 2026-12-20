"""Rated fan power given directly (#266): ``E_*_fan_rated`` in place of pressure and efficiency."""

import math
import warnings

import pytest

from tests._min_capacity import solve_running
from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler, GroundSourceHeatPump
from tmhp.heat_exchanger import DEFAULT_FAN_EFFICIENCY, DEFAULT_FAN_PRESSURE_PA, resolve_fan_rated_power

#: (model class, power argument, pressure argument, efficiency argument, flow attribute, extra deprecated aliases)
FANS = [
    (
        AirSourceHeatPump,
        "E_iu_fan_rated",
        "dP_iu_fan_rated",
        "eta_iu_fan_rated",
        "dV_iu_fan_a_rated",
        ("dP_iu_fan_design", "eta_iu_fan_design"),
    ),
    (
        AirSourceHeatPump,
        "E_ou_fan_rated",
        "dP_ou_fan_rated",
        "eta_ou_fan_rated",
        "dV_ou_fan_a_rated",
        ("dP_ou_fan_design", "eta_ou_fan_design"),
    ),
    (
        AirSourceHeatPumpBoiler,
        "E_fan_rated",
        "dP_fan_rated",
        "eta_fan_rated",
        "dV_fan_a_rated",
        ("dP_ou_fan_design", "eta_ou_fan_design"),
    ),
    (
        GroundSourceHeatPump,
        "E_iu_fan_rated",
        "dP_iu_fan_rated",
        "eta_iu_fan_rated",
        "dV_iu_fan_a_rated",
        ("dP_iu_fan_design", "eta_iu_fan_design"),
    ),
]
IDS = ["ashp-indoor", "ashp-outdoor", "ashpb-outdoor", "gshp-indoor"]


def _fan_params(model, power_arg):
    if isinstance(model, AirSourceHeatPumpBoiler):
        return model.fan_params
    return model.fan_params_iu if "iu" in power_arg else model.fan_params_ou


@pytest.mark.parametrize(("cls", "power", "pressure", "efficiency", "flow", "aliases"), FANS, ids=IDS)
def test_default_is_flow_times_pressure_over_efficiency(cls, power, pressure, efficiency, flow, aliases):
    model = cls()
    assert getattr(model, pressure) == DEFAULT_FAN_PRESSURE_PA
    assert getattr(model, efficiency) == DEFAULT_FAN_EFFICIENCY
    assert getattr(model, power) == pytest.approx(getattr(model, flow) * 60.0 / 0.6, rel=1e-15)


@pytest.mark.parametrize(("cls", "power", "pressure", "efficiency", "flow", "aliases"), FANS, ids=IDS)
def test_given_power_is_used_as_given(cls, power, pressure, efficiency, flow, aliases):
    model = cls(**{power: 400.0})
    assert getattr(model, power) == 400.0
    assert getattr(model, pressure) is None
    assert getattr(model, efficiency) is None
    params = _fan_params(model, power)
    assert params["fan_rated_power"] == params["fan_ref_power"] == 400.0


@pytest.mark.parametrize(("cls", "power", "pressure", "efficiency", "flow", "aliases"), FANS, ids=IDS)
def test_power_with_pressure_or_efficiency_is_refused(cls, power, pressure, efficiency, flow, aliases):
    for other, value in [(pressure, 100.0), (efficiency, 0.5), *((alias, 0.5) for alias in aliases)]:
        with warnings.catch_warnings(), pytest.raises(ValueError, match=power):
            warnings.simplefilter("ignore", DeprecationWarning)  # the *_design aliases may warn
            cls(**{power: 400.0, other: value})


@pytest.mark.parametrize(("cls", "power", "pressure", "efficiency", "flow", "aliases"), FANS, ids=IDS)
@pytest.mark.parametrize("bad", [0.0, -1.0, math.inf, math.nan])
def test_power_must_be_positive_and_finite(cls, power, pressure, efficiency, flow, aliases, bad):
    with pytest.raises(ValueError):
        cls(**{power: bad})


def test_same_rated_power_same_result_ashp():
    """A power equal to flow x pressure / efficiency gives the pressure model's result, cooling and heating."""
    by_pressure = AirSourceHeatPump(dP_iu_fan_rated=288.0, dP_ou_fan_rated=90.0)
    by_power = AirSourceHeatPump(
        E_iu_fan_rated=by_pressure.dV_iu_fan_a_rated * 288.0 / 0.6,
        E_ou_fan_rated=by_pressure.dV_ou_fan_a_rated * 90.0 / 0.6,
    )
    for kwargs in (dict(Q_r_iu=3000.0, T0=35.0, T_a_room=27.0), dict(Q_r_iu=-3000.0, T0=7.0, T_a_room=20.0)):
        a = by_pressure.analyze_steady(**kwargs, return_dict=True)
        b = by_power.analyze_steady(**kwargs, return_dict=True)
        for key in ("E_tot [W]", "E_iu_fan [W]", "E_ou_fan [W]", "E_cmp [W]", "dV_iu_a [m3/s]"):
            assert b[key] == pytest.approx(a[key], rel=1e-9), key


def test_same_rated_power_same_result_ashpb():
    by_pressure = AirSourceHeatPumpBoiler(dP_fan_rated=90.0)
    by_power = AirSourceHeatPumpBoiler(E_fan_rated=by_pressure.dV_fan_a_rated * 90.0 / 0.6)
    kwargs = dict(Q_ref_tank=6000.0, T_tank_w=45.0, T0=7.0)
    a = by_pressure.analyze_steady(**kwargs, return_dict=True)
    b = by_power.analyze_steady(**kwargs, return_dict=True)
    for key in ("E_tot [W]", "E_cmp [W]"):
        assert b[key] == pytest.approx(a[key], rel=1e-9), key


def test_same_rated_power_same_result_gshp():
    by_pressure = GroundSourceHeatPump(dP_iu_fan_rated=150.0)
    by_power = GroundSourceHeatPump(E_iu_fan_rated=by_pressure.dV_iu_fan_a_rated * 150.0 / 0.6)
    assert by_power.E_iu_fan_rated == pytest.approx(by_pressure.E_iu_fan_rated, rel=1e-15)
    assert by_power.fan_params_iu == pytest.approx(by_pressure.fan_params_iu, rel=1e-15)


def test_fan_power_follows_the_flow_at_part_load():
    """The given power is that at the rated flow: at a third of the load the fan draws less."""
    model = AirSourceHeatPump(E_iu_fan_rated=400.0)
    # Below the smallest continuous duty the floor machine is read (tmhp.min_capacity).
    row = solve_running(model, Q_r_iu=0.35 * model.hp_capacity, T0=27.8, T_a_room=26.7, return_dict=True)
    assert row["dV_iu_a [m3/s]"] < model.dV_iu_fan_a_rated
    assert 0.0 < row["E_iu_fan [W]"] < 400.0


def test_helper_refuses_both_and_names_them():
    with pytest.raises(ValueError, match="dP_x.*E_x"):
        resolve_fan_rated_power(1.0, 10.0, 60.0, None, names=("E_x", "dP_x", "eta_x"))
    assert resolve_fan_rated_power(2.0, None, None, None, names=("E", "dP", "eta")) == (200.0, 60.0, 0.6)
    assert resolve_fan_rated_power(2.0, None, 30.0, 0.5, names=("E", "dP", "eta")) == (120.0, 30.0, 0.5)
