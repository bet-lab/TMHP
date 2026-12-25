"""Exergy terms of the curve-fit GSHP: heat runs down the temperatures, the balances close, an idle unit draws nothing (#338)."""

from __future__ import annotations

import math

import pytest

from tmhp.gshp_empirical import GroundSourceHeatPumpEmpirical

COMPONENTS = ("indoor unit", "refrigerant loop", "ground heat exchanger", "ground")


def _stepped(model: GroundSourceHeatPumpEmpirical, load: float, T0: float) -> GroundSourceHeatPumpEmpirical:
    model.Q_r_iu, model.T0 = load, T0
    model.system_update()
    return model


def _assert_balances_close(model: GroundSourceHeatPumpEmpirical) -> None:
    assert set(model.exergy_bal) == set(COMPONENTS)
    for name, balance in model.exergy_bal.items():
        entering, leaving, consumed = (sum(balance[side].values()) for side in ("in", "out", "con"))
        assert entering - leaving - consumed == pytest.approx(0.0, abs=1e-8), name


@pytest.mark.parametrize("load, T0", [(12000.0, 30.0), (3000.0, 30.0), (-8000.0, 5.0), (-16000.0, 0.0)])
def test_the_ground_side_refrigerant_is_beyond_the_loop_water(load, T0):
    """3 K above the warmest loop water in cooling, 3 K below the coldest in heating, for hours on end."""
    model = GroundSourceHeatPumpEmpirical(sim_hours=24)
    for hour in range(12):
        _stepped(model, load, T0)
        assert model.failure_reason == "none", hour
        water = (model.T_f_in, model.T_f_out)
        if load > 0:
            assert model.T_r_ghx_K == pytest.approx(max(water) + 3.0), hour
        else:
            assert model.T_r_ghx_K == pytest.approx(min(water) - 3.0), hour
        assert model.T_r_ghx == pytest.approx(model.T_r_ghx_K - 273.15)
        for consumed in (model.X_c_ghx, model.X_c_r, model.X_c_iu):
            assert consumed > 0.0, hour
        _assert_balances_close(model)


def test_the_refrigerant_stays_below_a_loop_the_pump_warms():
    """At a small heating load the pump heat exceeds what the unit takes: the entering water is the colder end."""
    model = GroundSourceHeatPumpEmpirical(sim_hours=4, dV_f=1.0, E_pmp=600.0)
    _stepped(model, -300.0, 5.0)
    assert model.failure_reason == "none"
    assert model.T_f_out < model.T_f_in
    assert model.T_r_ghx_K == pytest.approx(model.T_f_out - 3.0)
    assert model.X_c_ghx > 0.0
    _assert_balances_close(model)


@pytest.mark.parametrize("load, T0", [(12000.0, 30.0), (-8000.0, 5.0)])
def test_the_indoor_air_enters_and_leaves_on_its_own_side_of_the_balance(load, T0):
    model = _stepped(GroundSourceHeatPumpEmpirical(sim_hours=4), load, T0)
    indoor = model.exergy_bal["indoor unit"]
    assert model.X_a_iu_in > 0.0  # the room is not at the outdoor temperature
    assert indoor["in"] == {"X_r_iu": model.X_r_iu, "E_fan_iu": model.E_fan_iu, "X_a_iu_in": model.X_a_iu_in}
    assert indoor["out"] == {"X_a_iu_out": model.X_a_iu_out}


def test_the_fan_of_a_unit_that_does_not_run_draws_nothing():
    """0 W with no load, and on a step the curve fit does not cover; the electricity of a run then sums."""
    model = _stepped(GroundSourceHeatPumpEmpirical(sim_hours=4), 8000.0, 30.0)
    assert model.E_fan_iu > 0.0

    _stepped(model, 0.0, 30.0)
    assert model.failure_reason == "none"
    assert model.E_fan_iu == 0.0 and model.COP_sys == 0.0
    _assert_balances_close(model)

    model.T_a_room = 35.0  # above the heating curve's entering air
    _stepped(model, -8000.0, 0.0)
    assert model.failure_reason == "outside_curve_domain"
    assert model.E_fan_iu == 0.0 and math.isnan(model.COP_sys)
    _assert_balances_close(model)
