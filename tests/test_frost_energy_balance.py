"""The refrigerant cycle's energy balance on a row averaged over frost and defrost (#386).

The frost correction sets the delivered heat and the compressor input of a
row. The outdoor coil's heat is what the balance leaves:

    Q_ref_ou = delivered heat - (E_cmp - Q_cmp_loss)
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler
from tmhp import calc_util as cu
from tmhp.air_properties import air_heat_capacity_rate

OUTDOOR = ((3.0, 0.95), (0.0, 0.90), (-5.0, 0.90), (-15.0, 0.80))


@pytest.fixture(scope="module")
def boiler() -> AirSourceHeatPumpBoiler:
    return AirSourceHeatPumpBoiler()


@pytest.fixture(scope="module")
def space() -> AirSourceHeatPump:
    return AirSourceHeatPump()


def _row(family: str, boiler, space, T0: float, RH: float) -> tuple[dict, str]:
    if family == "ASHPB":
        return boiler.analyze_steady(50.0, T0, 5000.0, RH_out=RH), "Q_ref_tank [W]"
    return space.analyze_steady(-3000.0, T0, 20.0, RH_out=RH), "Q_ref_iu [W]"


def _imbalance(row, delivered: str):
    return row["Q_ref_ou [W]"] + row["E_cmp [W]"] - row["Q_cmp_loss [W]"] - row[delivered]


@pytest.mark.parametrize("family", ["ASHPB", "ASHP"])
@pytest.mark.parametrize(("T0", "RH"), [*OUTDOOR, (7.0, 0.84)])
def test_the_cycle_balance_closes_on_a_steady_row(family, T0, RH, boiler, space):
    row, delivered = _row(family, boiler, space, T0, RH)
    assert row["failure_reason"] == "none"
    assert (row["frost_capacity_factor [-]"] < 1.0) == (T0 <= 5.0)
    assert _imbalance(row, delivered) == pytest.approx(0.0, abs=1e-6 * row[delivered])


@pytest.mark.parametrize("family", ["ASHPB", "ASHP"])
@pytest.mark.parametrize(("T0", "RH"), OUTDOOR)
def test_the_outdoor_coil_and_its_air_follow_the_outdoor_heat(family, T0, RH, boiler, space):
    row, _ = _row(family, boiler, space, T0, RH)
    assert row["Q_ou_latent [W]"] > 0.0
    assert row["Q_ou_sensible [W]"] + row["Q_ou_latent [W]"] == pytest.approx(row["Q_ref_ou [W]"], rel=1e-5)
    # The air's temperatures are the frost-free coil's, so its flow carries the averaged sensible heat.
    C_air = air_heat_capacity_rate(row["dV_ou_a [m3/s]"], row["T_ou_a_in [°C]"])
    assert C_air * (row["T_ou_a_in [°C]"] - row["T_ou_a_mid [°C]"]) == pytest.approx(row["Q_ou_sensible [W]"], rel=1e-5)
    if "Q_ou_a [W]" in row:
        assert row["Q_ou_a [W]"] == pytest.approx(row["Q_ref_ou [W]"], rel=1e-5)
    # The refrigerant flow stays with the delivered heat: the evaporator's enthalpy difference is the frost-free one.
    evaporator = row["m_dot_ref [kg/s]"] * (row["h_ref_cmp_in [J/kg]"] - row["h_ref_exp_out [J/kg]"])
    assert 0.0 < row["Q_ref_ou [W]"] < 0.98 * evaporator


def test_the_outdoor_heat_is_what_heating_takes_less_what_defrost_returns(boiler):
    """The two parts of the mean at 0 degC and 90 %: the heat of the heating time, and that of the defrost."""
    row = boiler.analyze_steady(50.0, 0.0, 5000.0, RH_out=0.90)
    t_frac, power = row["defrost_fraction [-]"], row["frost_power_factor [-]"]
    # The shell keeps the share f_loss of either part of the input.
    gas_work = (1.0 - row["f_loss [-]"]) * row["E_cmp [W]"] / (power + t_frac)
    heating = row["Q_ref_tank [W]"] + row["Q_defrost [W]"] - power * gas_work
    defrost = row["Q_defrost [W]"] + t_frac * gas_work
    # 3376.6 W and 196.8 W before the ten-constant maps (#442)
    assert (heating, defrost) == (pytest.approx(3315.3, abs=1.0), pytest.approx(201.4, abs=0.5))
    assert row["Q_ref_ou [W]"] == pytest.approx(heating - defrost, rel=1e-9)


@pytest.fixture(scope="module", params=["stop", "reduce_duty"])
def frosting_day(request) -> tuple[AirSourceHeatPumpBoiler, pd.DataFrame]:
    """A day at 0 +- 4 degC and 90 % with one draw, 20-minute steps."""
    n = 72
    hours = np.arange(n) / 3.0
    model = AirSourceHeatPumpBoiler(condensing_limit_control=request.param)
    df = model.analyze_dynamic(
        simulation_period_sec=n * 1200,
        dt_s=1200,
        T_tank_w_init_C=45.0,
        dhw_usage_schedule=np.where((hours >= 7.0) & (hours < 8.0), 0.2 / 3600.0, 0.0),
        T0_schedule=4.0 * np.sin(2.0 * np.pi * (hours - 9.0) / 24.0),
        RH_out_schedule=np.full(n, 0.9),
    )
    return model, df


def test_the_cycle_balance_closes_on_every_step_of_a_frosting_day(frosting_day):
    _, df = frosting_day
    running = df["E_cmp [W]"] > 0.0
    assert running.sum() >= 3 and (df.loc[running, "frost_capacity_factor [-]"] < 1.0).all()
    residual = _imbalance(df, "Q_ref_tank [W]")[running]
    assert (residual.abs() <= 1e-6 * df.loc[running, "Q_ref_tank [W]"]).all()


def _destroyed(row, components: tuple[str, ...]):
    return sum(row[f"Xc_{name} [W]"] for name in components)


def _compressor_destruction(row, T0):
    """Shell loss and the entropy the gas gains: the compressor's destruction, whatever the row averages."""
    ds = row["s_ref_cmp_out [J/(kg·K)]"] - row["s_ref_cmp_in [J/(kg·K)]"]
    return row["Q_cmp_loss [W]"] + cu.C2K(T0) * row["m_dot_ref [kg/s]"] * ds


@pytest.mark.parametrize(("T0", "RH"), [*OUTDOOR, (7.0, 0.84)])
def test_the_compressor_destroys_its_shell_loss_and_its_entropy_gain_space(space, T0, RH):
    row = space.analyze_steady(-3000.0, T0, 20.0, RH_out=RH)
    assert row["Xc_cmp [W]"] == pytest.approx(_compressor_destruction(row, T0), rel=1e-6)
    for name in ("cmp", "ou_hx"):
        assert row[f"Xc_{name} [W]"] == pytest.approx(
            row[f"X_in_{name} [W]"] - row[f"X_out_{name} [W]"], abs=1e-9 * row["E_cmp [W]"]
        )
    assert row["X_eff_cmp [-]"] == pytest.approx(1.0 - row["Xc_cmp [W]"] / row["X_in_cmp [W]"], rel=1e-12)
    assert row["X_eff_ou_hx [-]"] == pytest.approx(1.0 - row["Xc_ou_hx [W]"] / row["X_in_ou_hx [W]"], rel=1e-12)
    # Nothing is lost between the components: input less what the two air streams take away.
    air = sum(row[f"X_a_{unit}_out [W]"] - row[f"X_a_{unit}_in [W]"] for unit in ("iu", "ou"))
    components = ("cmp", "exp", "iu_hx", "ou_hx", "iu_fan", "ou_fan")
    assert _destroyed(row, components) == pytest.approx(row["X_tot [W]"] - air, rel=1e-9)


def test_the_compressor_destroys_its_shell_loss_and_its_entropy_gain_boiler(frosting_day):
    model, df = frosting_day
    row = model.postprocess_exergy(df)
    row = row[row["E_cmp [W]"] > 0.0]
    assert row["Xc_cmp [W]"].to_numpy() == pytest.approx(
        _compressor_destruction(row, row["T0 [°C]"]).to_numpy(), rel=1e-6
    )
    air = row["X_a_ou_out [W]"] - row["X_a_ou_in [W]"]
    total = row["X_tot [W]"] - row["X_ref_tank [W]"] - air
    components = ("cmp", "ref_tank", "exp", "ou_hx", "ou_fan")
    assert _destroyed(row, components).to_numpy() == pytest.approx(total.to_numpy(), rel=1e-9)
    assert row["X_eff_ou_hx [-]"].between(0.0, 1.0).all()


def test_nothing_is_moved_to_the_outdoor_coil_without_frost():
    """``defrost=False``: the compressor's exergy balance is the refrigerant's own."""
    row = AirSourceHeatPump(defrost=False).analyze_steady(-3000.0, 0.0, 20.0, RH_out=0.90)
    assert row["X_out_cmp [W]"] == row["X_ref_cmp_out [W]"]
    assert row["X_in_ou_hx [W]"] == row["X_ref_exp_out [W]"] + row["X_a_ou_in [W]"]
