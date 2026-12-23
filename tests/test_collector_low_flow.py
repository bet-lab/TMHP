"""The collector's outlet at every flow: the loss law applied along the water's way (#387).

The efficiency of ISO 9806 is taken at the mean of inlet and outlet, which holds while the water warms along a
straight line: near the test flow. Water that stays longer approaches the stagnation temperature and warms ever
more slowly; the mean of the ends then says nothing, and the outlet used to pass the stagnation temperature.
"""

from __future__ import annotations

import numpy as np
import pytest
from scipy.integrate import solve_ivp
from scipy.optimize import brentq

import tmhp
from tmhp import calc_util as cu
from tmhp.constants import c_w, rho_w
from tmhp.subsystems import SolarThermalCollector

TEST_FLOW = 0.02  # kg/(s·m²), ISO 9806
T0 = cu.C2K(20.0)


def _plane(irradiance: float) -> dict:
    """Beam at normal incidence: the absorber takes eta0 of it."""
    return {"total": irradiance, "beam": irradiance, "aoi": 0.0, "sky": 0.0, "ground": 0.0}


def _run(stc: SolarThermalCollector, irradiance: float, T_in_C: float, kg_s: float) -> dict:
    return stc.calc_performance(0.0, 0.0, cu.C2K(T_in_C), T0, dV_stc=kg_s / rho_w, plane=_plane(irradiance))


def _marched(stc: SolarThermalCollector, irradiance: float, T_in_C: float, kg_s: float) -> tuple[float, float]:
    """Outlet [K] and heat loss [W] of the same loss law, marched over the collector's area."""

    def loss(T: float) -> float:
        return stc.a1_stc * (T - T0) + stc.a2_stc * (T - T0) * abs(T - T0)

    def per_area(_: float, state: np.ndarray) -> list[float]:
        q = loss(state[0])
        return [(stc.eta0_stc * irradiance - q) / (kg_s * c_w), q]

    end = solve_ivp(per_area, (0.0, stc.A_stc), [cu.C2K(T_in_C), 0.0], method="LSODA", rtol=1e-11, atol=1e-9)
    return float(end.y[0, -1]), float(end.y[1, -1])


@pytest.mark.parametrize("cell", [{}, {"a2_stc": 0.0}, {"a1_stc": 0.0}, {"A_stc": 6.0, "a1_stc": 1.2, "a2_stc": 0.006}])
@pytest.mark.parametrize("kg_s", [0.0004, 0.002, 0.01, 0.04])
@pytest.mark.parametrize(
    ("irradiance", "T_in_C"),
    [
        (150.0, 10.0),  # crosses the air temperature on the way
        (800.0, -20.0),  # crosses it from far below: the quadratic term is a gain first
        (800.0, 60.0),
        (0.0, 5.0),  # no sun: warms towards the air, and never passes it
        (100.0, 90.0),  # warmer than the idle collector: cools
    ],
)
def test_the_outlet_is_the_loss_law_marched_along_the_flow(cell, kg_s, irradiance, T_in_C):
    stc = SolarThermalCollector(**cell)
    r = _run(stc, irradiance, T_in_C, kg_s)
    T_out, loss = _marched(stc, irradiance, T_in_C, kg_s)
    assert r["T_stc_w_out_K"] == pytest.approx(T_out, abs=2e-6)
    assert r["Q_l_stc"] == pytest.approx(loss, abs=1e-3)
    assert r["Q_stc_w_out"] - r["Q_stc_w_in"] + r["Q_l_stc"] == pytest.approx(r["Q_sol_stc"], abs=1e-9)


@pytest.mark.parametrize("irradiance", [0.0, 150.0, 800.0])
@pytest.mark.parametrize("T_in_C", [-15.0, 10.0, 20.0, 60.0, 140.0])
def test_the_outlet_lies_between_the_inlet_and_the_stagnation_temperature(irradiance, T_in_C):
    stc = SolarThermalCollector()
    flows = np.geomspace(1e-7, 1.0, 40)
    runs = [_run(stc, irradiance, T_in_C, float(kg_s)) for kg_s in flows]
    T_out = np.array([r["T_stc_w_out_K"] for r in runs])
    T_in, T_stag = cu.C2K(T_in_C), runs[0]["T_stc_stag_K"]
    lo, hi = sorted((T_in, T_stag))
    assert (T_out >= lo - 1e-9).all() and (T_out <= hi + 1e-9).all()
    # The longer the water stays, the nearer it comes: to the stagnation temperature with hardly any flow.
    assert (np.diff(np.abs(T_out - T_stag)) >= -1e-9).all()
    assert T_out[0] == pytest.approx(T_stag, abs=1e-6)
    assert T_out[-1] == pytest.approx(T_in, abs=0.4)


@pytest.mark.parametrize("kg_s", [0.0007, 0.004, 0.04])
def test_two_collectors_in_line_are_one_of_the_double_area(kg_s):
    one, half = SolarThermalCollector(A_stc=4.0), SolarThermalCollector(A_stc=2.0)
    first = _run(half, 500.0, 12.0, kg_s)
    second = _run(half, 500.0, cu.K2C(first["T_stc_w_out_K"]), kg_s)
    whole = _run(one, 500.0, 12.0, kg_s)
    assert second["T_stc_w_out_K"] == pytest.approx(whole["T_stc_w_out_K"], abs=1e-9)
    assert first["Q_l_stc"] + second["Q_l_stc"] == pytest.approx(whole["Q_l_stc"], rel=1e-9)


@pytest.mark.parametrize("T_in_C", [0.0, 10.0, 30.0, 50.0, 95.0])
@pytest.mark.parametrize("irradiance", [20.0, 300.0, 800.0, 1200.0])
def test_at_the_test_flow_it_is_the_efficiency_of_iso_9806(irradiance, T_in_C):
    """Where the coefficients were measured, the mean of inlet and outlet gives the same heat to 0.4 W/m²."""
    stc = SolarThermalCollector()
    G = c_w * TEST_FLOW * stc.A_stc

    def closes(T_out: float) -> float:
        dTm = 0.5 * (cu.C2K(T_in_C) + T_out) - T0
        q = stc.eta0_stc * irradiance - stc.a1_stc * dTm - stc.a2_stc * dTm * abs(dTm)
        return stc.A_stc * q - G * (T_out - cu.C2K(T_in_C))

    iso = G * (brentq(closes, 200.0, 500.0, xtol=1e-12) - cu.C2K(T_in_C))
    r = _run(stc, irradiance, T_in_C, TEST_FLOW * stc.A_stc)
    assert r["Q_stc_w_out"] - r["Q_stc_w_in"] == pytest.approx(iso, abs=0.4 * stc.A_stc)
    assert r["T_stc_K"] == pytest.approx(0.5 * (r["T_stc_w_in_K"] + r["T_stc_w_out_K"]), abs=0.1)


@pytest.mark.parametrize("kg_s", [0.0007, 0.04])
@pytest.mark.parametrize("T_in_C", [-10.0, 20.0, 70.0])
def test_the_reported_collector_temperature_is_the_one_that_loses_the_reported_heat(kg_s, T_in_C):
    stc = SolarThermalCollector()
    r = _run(stc, 600.0, T_in_C, kg_s)
    y = r["T_stc_K"] - T0
    assert stc.A_stc * (stc.a1_stc * y + stc.a2_stc * y * abs(y)) == pytest.approx(r["Q_l_stc"], abs=1e-9)
    assert min(r["T_stc_w_in_K"], r["T_stc_w_out_K"]) < r["T_stc_K"] < max(r["T_stc_w_in_K"], r["T_stc_w_out_K"])


def test_a_collector_without_losses_only_adds_the_sun():
    stc = SolarThermalCollector(a1_stc=0.0, a2_stc=0.0)
    r = _run(stc, 500.0, 15.0, 0.001)
    assert r["T_stc_w_out_K"] - cu.C2K(15.0) == pytest.approx(
        stc.A_stc * stc.eta0_stc * 500.0 / (0.001 * c_w), rel=1e-12
    )
    assert r["Q_l_stc"] == pytest.approx(0.0, abs=1e-9)
    assert r["T_stc_K"] == pytest.approx(0.5 * (r["T_stc_w_in_K"] + r["T_stc_w_out_K"]), rel=1e-12)


@pytest.mark.parametrize("cell", [{}, {"a1_stc": 0.0}, {"a1_stc": 0.0, "a2_stc": 0.0}])
def test_without_sun_the_idle_collector_is_at_the_air_temperature(cell):
    assert SolarThermalCollector(**cell).stagnation_temperature_K(_plane(0.0), T0) == T0


@pytest.mark.parametrize("name", ["ASHPB_STC_preheat", "GSHPB_STC_preheat"])
def test_a_draw_given_as_hourly_means_never_heats_the_feed_past_stagnation(name):
    """200 L a day spread over 15 h is 3 % of the test flow of 4 m²: the outlet passed the idle collector's."""
    n = 144
    hour = (np.arange(n) + 0.5) / 6.0
    sun = np.clip(np.sin((hour - 6.0) * np.pi / 12.0), 0.0, 1.0)
    draw = np.where((hour >= 7.0) & (hour < 22.0), 0.2 / (15.0 * 3600.0), 0.0)
    m = getattr(tmhp, name)(stc=SolarThermalCollector(A_stc=4.0, start_time="2026-03-20"))
    df = m.analyze_dynamic(
        86400.0,
        600.0,
        55.0,
        draw,
        np.full(n, 10.0),
        I_DN_schedule=800.0 * sun,
        I_dH_schedule=100.0 * sun,
        T_sup_w_schedule=np.full(n, 10.0),
    )
    on = df["stc_active [-]"].to_numpy(dtype=bool)
    assert on.sum() > 10
    assert (df["T_stc_w_out [°C]"] <= df["T_stc_stag [°C]"] + 1e-9)[on].all()
    assert (df["Q_solar_tank [W]"] >= 0.0).all() and df["Q_solar_tank [W]"].sum() > 0.0
