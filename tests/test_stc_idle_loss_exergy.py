"""Exergy of the collector's heat loss on a step the loop runs for only a part (issue #390).

``Q_l_stc [W]`` holds two losses at two temperatures: what the running collector loses at
``T_stc [°C]``, and all that the idle collector absorbs, lost at ``T_stc_stag [°C]``. The
reference is built here from the reported heat and temperatures.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("pygfunction")

import tmhp  # noqa: E402
from tmhp import calc_util as cu  # noqa: E402
from tmhp.subsystems import SolarThermalCollector  # noqa: E402


def _expected_loss_exergy(row: pd.Series) -> float:
    T0_K = cu.C2K(row["T0 [°C]"])
    absorbed = row["Q_sol_stc [W]"]
    idle = (1.0 - row["stc_runtime_fraction [-]"]) * absorbed
    running = row["Q_l_stc [W]"] - idle
    return running * (1 - T0_K / cu.C2K(row["T_stc [°C]"])) + idle * (1 - T0_K / cu.C2K(row["T_stc_stag [°C]"]))


def _tank_at_its_limit(name: str, T_tank_C: float) -> pd.Series:
    """One 600 s step at noon with the heat pump off and the tank at ``T_tank_C`` (limit 85 °C)."""
    stc = SolarThermalCollector(A_stc=4.0, start_time="2026-03-20 12:00")
    model = getattr(tmhp, name)(stc=stc, hp_on_schedule=[(0.0, 0.0)])
    df = model.analyze_dynamic(
        600.0,
        600.0,
        T_tank_C,
        np.zeros(1),
        np.array([20.0]),
        I_DN_schedule=np.array([850.0]),
        I_dH_schedule=np.array([110.0]),
    )
    return df.iloc[0]


@pytest.mark.parametrize("name", ["ASHPB_STC_tank", "GSHPB_STC_tank"])
def test_the_idle_part_of_the_step_loses_heat_at_the_stagnation_temperature(name):
    row = _tank_at_its_limit(name, 84.0)
    assert 0.1 < row["stc_runtime_fraction [-]"] < 0.9
    assert row["X_l_stc [W]"] == pytest.approx(_expected_loss_exergy(row), rel=1e-9)


def test_a_step_run_in_full_keeps_the_running_temperature():
    row = _tank_at_its_limit("ASHPB_STC_tank", 60.0)
    assert row["stc_runtime_fraction [-]"] == 1.0
    at_running = row["Q_l_stc [W]"] * (1 - cu.C2K(20.0) / cu.C2K(row["T_stc [°C]"]))
    assert row["X_l_stc [W]"] == pytest.approx(at_running, rel=1e-12)


def test_the_collector_destroys_what_the_two_parts_destroy():
    """The step's destruction is the run share of a running collector plus the idle share of an idle one."""
    row = _tank_at_its_limit("ASHPB_STC_tank", 84.0)
    f, T0_K = row["stc_runtime_fraction [-]"], cu.C2K(20.0)
    stc = SolarThermalCollector(A_stc=4.0, start_time="2026-03-20 12:00")
    plane = stc.plane_irradiance(850.0, 110.0, 0.0, 600.0)
    r = stc.calc_performance(850.0, 110.0, cu.C2K(row["T_stc_w_in [°C]"]), T0_K, plane=plane)
    G = (r["Q_stc_w_out"] - r["Q_stc_w_in"]) / (r["T_stc_w_out_K"] - r["T_stc_w_in_K"])
    X_gain = G * (
        r["T_stc_pump_w_out_K"] - r["T_stc_w_in_K"] - T0_K * np.log(r["T_stc_pump_w_out_K"] / r["T_stc_w_in_K"])
    )
    running = r["X_sol_stc"] + stc.E_stc_pump - X_gain - r["Q_l_stc"] * (1 - T0_K / r["T_stc_K"])
    idle = r["X_sol_stc"] - r["Q_sol_stc"] * (1 - T0_K / r["T_stc_stag_K"])
    assert row["Xc_stc [W]"] == pytest.approx(f * running + (1 - f) * idle, rel=1e-6)


def test_a_preheat_collector_bypassed_for_a_part_of_the_step():
    """The preheat collector is bypassed once its outlet reaches the limit."""
    stc = SolarThermalCollector(
        A_stc=8.0, start_time="2026-06-20 12:00", T_stc_tank_max=60.0, preheat_start_hour=0, preheat_end_hour=24
    )
    model = tmhp.ASHPB_STC_preheat(stc=stc)
    n = 12
    df = model.analyze_dynamic(
        n * 600.0,
        600.0,
        55.0,
        np.linspace(2e-5, 8e-5, n),
        np.full(n, 25.0),
        I_DN_schedule=np.full(n, 850.0),
        I_dH_schedule=np.full(n, 110.0),
    )
    part = df[(df["stc_runtime_fraction [-]"] > 0.0) & (df["stc_runtime_fraction [-]"] < 1.0)]
    assert len(part) > 0
    for _, row in part.iterrows():
        assert row["X_l_stc [W]"] == pytest.approx(_expected_loss_exergy(row), rel=1e-9)
