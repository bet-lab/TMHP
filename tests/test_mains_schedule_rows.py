"""The rows of a run with ``T_sup_w_schedule`` state the mains water each step was solved with.

The balances here are set up from the reported columns alone: the heat stored in the tank against the heat of
the condenser, the wall loss and the water through the tank, and the enthalpy of the two streams the mixing valve
joins. A row that states another mains temperature than the one the step drew closes neither (GSHPB and WSHPB
stated the constructor's ``T_tank_w_in``).
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

import tmhp
from tmhp.constants import c_w, rho_w
from tmhp.subsystems import SolarThermalCollector

from ._expected_warnings import BEAM_BELOW_HORIZON

pytestmark = pytest.mark.filterwarnings(BEAM_BELOW_HORIZON)

DT = 60.0
T0 = 20.0
DRAW = 1e-4
CONSTRUCTOR_MAINS = 15.0
#: Colder and warmer than the constructor's 15 °C, constant and changing, and once above the 40 °C set point.
SCHEDULE = np.array([5.0, 5.0, 12.0, 20.0, 45.0, 8.0])
BOILERS = (tmhp.AirSourceHeatPumpBoiler, tmhp.GroundSourceHeatPumpBoiler, tmhp.WaterSourceHeatPumpBoiler)


def _run(model, T_init: float, mains=SCHEDULE) -> pd.DataFrame:
    n = len(SCHEDULE)
    schedule = {} if mains is None else {"T_sup_w_schedule": mains}
    return model.analyze_dynamic(n * DT, DT, T_init, np.full(n, DRAW), np.full(n, T0), **schedule)


def _mains_argument(cls) -> str:
    return "T_sup_w" if cls is tmhp.AirSourceHeatPumpBoiler else "T_tank_w_in"


def _water_exergy(flow: np.ndarray, T_C: np.ndarray) -> np.ndarray:
    """Flow exergy of liquid water over the dead state ``T0`` [W]."""
    T, Z = T_C + 273.15, T0 + 273.15
    return rho_w * c_w * flow * (T - Z - Z * np.log(T / Z))


@pytest.mark.parametrize("T_init", [65.0, 50.0], ids=["compressor off", "compressor on"])
@pytest.mark.parametrize("cls", BOILERS)
def test_the_tank_balance_closes_with_the_reported_inlet(cls, T_init):
    model = cls(**{_mains_argument(cls): CONSTRUCTOR_MAINS})
    df = _run(model, T_init)
    assert df["hp_is_on"].iloc[0] == (T_init < 60.0)
    T = df["T_tank_w [°C]"].to_numpy()
    start = np.concatenate([[T_init], T[:-1]])
    through = rho_w * c_w * df["dV_tank_w_out [m3/s]"].to_numpy() * (T - df["T_tank_w_in [°C]"].to_numpy())
    stored = model.C_tank * (T - start) / DT
    residual = df["Q_ref_tank [W]"].to_numpy() - df["Q_tank_loss [W]"].to_numpy() - through - stored
    assert np.abs(residual).max() < 1e-3
    assert df["T_tank_w_in [°C]"].to_numpy() == pytest.approx(SCHEDULE, abs=1e-9)


@pytest.mark.parametrize("cls", BOILERS)
def test_the_mixing_valve_closes_with_the_reported_mains(cls):
    df = _run(cls(**{_mains_argument(cls): CONSTRUCTOR_MAINS}), 65.0)
    hot, cold = df["dV_tank_w_out [m3/s]"].to_numpy(), df["dV_mix_sup_w_in [m3/s]"].to_numpy()
    mixed = (hot * df["T_tank_w [°C]"].to_numpy() + cold * SCHEDULE) / (hot + cold)
    assert df["T_mix_w_out [°C]"].to_numpy() == pytest.approx(mixed, abs=1e-9)
    # Mains water above the set point is delivered as it is.
    assert df["T_mix_w_out [°C]"].iloc[4] == pytest.approx(45.0, abs=1e-9)


@pytest.mark.parametrize("cls", BOILERS)
def test_the_mains_exergy_is_that_of_the_scheduled_water(cls):
    df = _run(cls(**{_mains_argument(cls): CONSTRUCTOR_MAINS}), 65.0)
    for flow, exergy in (("dV_tank_w_in [m3/s]", "X_tank_w_in [W]"), ("dV_mix_sup_w_in [m3/s]", "X_mix_sup_w_in [W]")):
        expected = _water_exergy(df[flow].to_numpy(), SCHEDULE)
        assert df[exergy].to_numpy() == pytest.approx(expected, rel=1e-6, abs=1e-6), exergy


@pytest.mark.parametrize("cls", BOILERS)
def test_a_schedule_replaces_the_constructor_value_everywhere(cls):
    """A constant schedule and the same constructor value are the same run, whatever the constructor said before."""
    name = _mains_argument(cls)
    scheduled = _run(cls(**{name: CONSTRUCTOR_MAINS}), 50.0, np.full(len(SCHEDULE), 5.0))
    constructed = _run(cls(**{name: 5.0}), 50.0, None)
    pd.testing.assert_frame_equal(scheduled, constructed, check_exact=False, rtol=1e-9, atol=1e-9)


def test_a_multi_node_tank_reports_the_scheduled_mains_and_mixes_it_with_the_water_leaving_its_top():
    model = tmhp.GroundSourceHeatPumpBoiler(tank_model="stratified", T_tank_w_in=CONSTRUCTOR_MAINS)
    df = _run(model, 65.0)
    hot, cold = df["dV_tank_w_out [m3/s]"].to_numpy(), df["dV_mix_sup_w_in [m3/s]"].to_numpy()
    mixed = (hot * df["T_tank_w_out [°C]"].to_numpy() + cold * SCHEDULE) / (hot + cold)
    assert df["T_tank_w_in [°C]"].to_numpy() == pytest.approx(SCHEDULE, abs=1e-9)
    assert df["T_mix_w_out [°C]"].to_numpy() == pytest.approx(mixed, abs=1e-9)


def test_an_idle_preheat_collector_passes_the_scheduled_mains():
    """At night the collector is bypassed: the tank takes the mains water of the step."""
    model = tmhp.GSHPB_STC_preheat(stc=SolarThermalCollector(start_time="2026-03-20"), T_tank_w_in=CONSTRUCTOR_MAINS)
    n = len(SCHEDULE)
    dark = np.zeros(n)
    df = model.analyze_dynamic(
        n * DT,
        DT,
        65.0,
        np.full(n, DRAW),
        np.full(n, T0),
        I_DN_schedule=dark,
        I_dH_schedule=dark,
        T_sup_w_schedule=SCHEDULE,
    )
    assert not df["stc_active [-]"].astype(bool).any()
    assert df["T_tank_w_in [°C]"].to_numpy() == pytest.approx(SCHEDULE, abs=1e-9)
    assert math.isclose(df["T_mix_w_out [°C]"].iloc[4], 45.0, abs_tol=1e-9)
