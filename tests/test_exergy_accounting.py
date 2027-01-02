"""Exergy delivered, bought, taken from nature and stored, on every row (#384).

The columns are the ones enex-analysis-engine's ``period_exergy_efficiency``
reads. :func:`efficiency` below repeats its formula, so the limits a period's
efficiency has to respect are checked on tmhp's own results.
"""

from __future__ import annotations

import warnings
from unittest import mock

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("pygfunction")

import tmhp  # noqa: E402
from tmhp import calc_util as cu  # noqa: E402
from tmhp import dynamic_context  # noqa: E402
from tmhp.constants import c_w, rho_w  # noqa: E402
from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem, SolarThermalCollector, UVLamp  # noqa: E402

DT, N = 1800, 48
HOUR = np.arange(N) * DT / 3600.0
DRAW = np.where((HOUR >= 9) & (HOUR < 11) | (HOUR >= 19) & (HOUR < 21), 4.0 / 60000.0, 0.0)
SUN = 800.0 * np.clip(np.sin(np.pi * (HOUR - 6) / 12), 0.0, None)
WINTER = 4.0 + 4.0 * np.sin(2 * np.pi * (HOUR - 9) / 24)
MAINS_C, INIT_C = 10.0, 55.0
C_ESS_J, SOC_INIT = 7.2e6, 0.3

BASE = ["AirSourceHeatPumpBoiler", "GroundSourceHeatPumpBoiler", "WaterSourceHeatPumpBoiler"]
PV = ["ASHPB_PV_ESS", "GSHPB_PV_ESS"]
STC = [
    "ASHPB_STC_preheat",
    "ASHPB_STC_tank",
    "GSHPB_STC_ground",
    "GSHPB_STC_preheat",
    "GSHPB_STC_routed",
    "GSHPB_STC_tank",
]
BOILERS = [*BASE, *PV, *STC]
SPACE = ["AirSourceHeatPump", "GroundSourceHeatPump"]

FLOWS = ("X_serv_net [W]", "X_grid_fuel [W]", "X_natural_in [W]")
START = ("dt [s]", "T_tank_w_start [°C]", "tank_level_start [-]", "T_makeup_w [°C]")


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def build(name: str, **kwargs):
    if name.startswith(("GSHPB", "Ground")):
        kwargs = dict(N_1=2, N_2=1, H_b=100.0, dt_s=float(DT), t_max_s=200 * 3600.0) | kwargs
    if name.endswith("PV_ESS"):
        kwargs |= dict(pv=PhotovoltaicSystem(A_pv=15.0), ess=EnergyStorageSystem(C_ess_max=C_ESS_J, SOC_init=SOC_INIT))
    elif "STC" in name:
        kwargs |= dict(stc=SolarThermalCollector(A_stc=4.0, start_time="2026-03-20 00:00"))
    return getattr(tmhp, name)(**kwargs)


def boiler_day(model, *, T0=WINTER, mains=MAINS_C, draw=DRAW, **schedules) -> pd.DataFrame:
    return model.analyze_dynamic(
        N * DT,
        DT,
        INIT_C,
        draw,
        np.broadcast_to(np.asarray(T0, dtype=float), N),
        T_sup_w_schedule=np.full(N, float(mains)),
        I_DN_schedule=SUN,
        I_dH_schedule=0.15 * SUN,
        **schedules,
    )


def space_day(model, *, cooling: bool, **schedules) -> pd.DataFrame:
    """A day with six hours off."""
    load = np.where((HOUR >= 10) & (HOUR < 16), 0.0, 3500.0 if cooling else -3500.0)
    T0 = 30.0 + 0.5 * WINTER if cooling else WINTER
    return model.analyze_dynamic(N * DT, DT, load, T0, np.full(N, 26.0 if cooling else 20.0), **schedules)


@pytest.fixture(scope="module")
def days():
    """A winter day of every boiler."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return {name: boiler_day(build(name)) for name in BOILERS}


def specific_exergy(T_C, T0_C):
    """Exergy of water per heat capacity [K]: ``(T − T0) − T0·ln(T/T0)``."""
    T_K, T0_K = cu.C2K(T_C), cu.C2K(T0_C)
    return (T_K - T0_K) - T0_K * np.log(T_K / T0_K)


def energy(df: pd.DataFrame, key: str) -> float:
    """Sum of a column over the period [J]."""
    return float((df[key] * df["dt [s]"]).sum())


def efficiency(df: pd.DataFrame) -> tuple[float, float]:
    """``(X_eff_sys, X_eff_grid_fuel)`` of a period, the formula of enex-analysis-engine's ``period_exergy_efficiency``.

    A store that ends the period fuller counts with the product, one that ends
    it emptier with the input.
    """
    stored = [energy(df, key) for key in ("Xst_tank [W]", "Xst_ess [W]") if key in df.columns]
    product = energy(df, "X_serv_net [W]") + sum(max(change, 0.0) for change in stored)
    bought = energy(df, "X_grid_fuel [W]") + sum(max(-change, 0.0) for change in stored)
    return product / (bought + energy(df, "X_natural_in [W]")), product / bought


# ---------------------------------------------------------------------------
# every row has the columns, with their signs
# ---------------------------------------------------------------------------


def assert_columns(df: pd.DataFrame, keys) -> None:
    for key in keys:
        assert np.isfinite(df[key].to_numpy(dtype=float)).all(), key
    assert (df["X_grid_fuel [W]"] >= 0.0).all() and (df["X_natural_in [W]"] >= 0.0).all()


@pytest.mark.parametrize("name", BOILERS)
def test_every_row_of_a_boiler_has_the_columns(days, name):
    df = days[name]
    assert_columns(df, (*START, *FLOWS, "X_feed_w [W]", "Xst_tank [W]"))
    assert (df["X_feed_w [W]"] >= 0.0).all()
    assert (df["dt [s]"] == DT).all()
    assert df["T_makeup_w [°C]"].tolist() == pytest.approx([MAINS_C] * N)
    # A step begins where the one before it ended, and the first at the initial state.
    assert df["T_tank_w_start [°C]"].tolist() == pytest.approx([INIT_C, *df["T_tank_w [°C]"][:-1]], abs=1e-9)
    # Water is served or taken in only while it is drawn, here above the mains temperature.
    drawn = df["dV_mix_w_out [m3/s]"].fillna(0.0) > 0.0
    assert drawn.any() and (df.loc[drawn, "X_serv_net [W]"] > 0.0).all()
    assert (df.loc[~drawn, "X_serv_net [W]"] == 0.0).all()
    air_only = name == "AirSourceHeatPumpBoiler"
    assert energy(df, "X_natural_in [W]") == 0.0 if air_only else energy(df, "X_natural_in [W]") > 0.0
    system, grid = efficiency(df)
    assert 0.0 < system <= grid and system <= 1.0


def split_day(model, T0: float):
    """A day at one outdoor temperature, its steps with a stretch at full duty and one below it, and their two cycles.

    The cycles are read where ``merge_running_rows`` makes one row of them: per step, each cycle and the part of the
    step it ran.
    """
    merge = dynamic_context.merge_running_rows
    with mock.patch.object(dynamic_context, "merge_running_rows", wraps=merge) as merged:
        df = boiler_day(model, T0=T0)
    reduced = df["reduced_duty_fraction [-]"]
    split = df[(reduced > 0.0) & (reduced < df["runtime_fraction [-]"])]
    cycles = [((full, f), (below, g)) for full, f, below, g, _ in (call.args for call in merged.call_args_list)]
    assert len(split) == len(cycles) > 0
    return df, split, cycles


# A step of two stretches is one row: the mean heat of its two cycles, the condensing temperature of the one that ran
# longer, and the loop at the mean heat. Its exergy is that of these temperatures and not the sum over the two cycles.
# Largest differences over the 280 R32 days with such steps of a sweep of the three boilers (steps of 60 to 1800 s, −10 to
# 25 °C outdoors, a source of 5 to 25 °C): 4.1 % of the exergy given to the tank, 1.16 W of the source's and 0.026 % of a
# day's efficiency.
SPLIT_HEAT_RTOL, SPLIT_SOURCE_ATOL_W, SPLIT_EFFICIENCY_RTOL = 0.042, 1.2, 3e-4


@pytest.mark.parametrize("T0", [0.0, 20.0])
@pytest.mark.parametrize("name", BASE)
def test_a_charge_at_a_reduced_duty_has_the_columns(name, T0):
    """An R32 unit charges on along its condensing limit: a step can hold a stretch at full duty and one below it.

    The source is 16 °C: it gives exergy on every such step at 0 °C outdoors and takes it at 20 °C.
    """
    model = build(name, ref="R32")
    df, split, cycles = split_day(model, T0)
    assert_columns(df, (*START, *FLOWS, "X_feed_w [W]", "Xst_tank [W]"))
    assert df["T_tank_w_start [°C]"].tolist() == pytest.approx([INIT_C, *df["T_tank_w [°C]"][:-1]], abs=1e-9)
    change = tank_exergy(model.C_tank, df["T_tank_w [°C]"].iloc[-1], T0) - tank_exergy(model.C_tank, INIT_C, T0)
    assert energy(df, "Xst_tank [W]") == pytest.approx(change, rel=1e-9)
    system, grid = efficiency(df)
    assert 0.0 < system <= grid and system <= 1.0

    by_cycle = df.copy()
    for (i, row), pair in zip(split.iterrows(), cycles, strict=True):
        assert row["Q_ref_tank [W]"] == pytest.approx(sum(w * cycle["Q_ref_tank [W]"] for cycle, w in pair), rel=1e-9)
        longer, _ = max(pair, key=lambda stretch: stretch[1])
        assert row["T_ref_cond_sat_l [°C]"] == longer["T_ref_cond_sat_l [°C]"]
        given = sum(
            w * cycle["Q_ref_tank [W]"] * (1.0 - cu.C2K(T0) / cu.C2K(cycle["T_ref_cond_sat_l [°C]"]))
            for cycle, w in pair
        )
        assert row["X_ratio_ref_to_tank [-]"] == pytest.approx(given / row["E_cmp [W]"], rel=SPLIT_HEAT_RTOL)
        destroyed = given + row["X_tank_w_in [W]"] - row["X_tank_w_out [W]"] - row["Xst_tank [W]"]
        assert row["Xc_tank [W]"] == pytest.approx(destroyed, abs=SPLIT_HEAT_RTOL * given)
        source = 0.0
        if name != "AirSourceHeatPumpBoiler":
            loop = model.source_fluid
            source = sum(
                w
                * (loop.cp * loop.rho * cycle["dV_bhe_f [m3/s]"])
                * (specific_exergy(cycle["T_bhe_f_out [°C]"], T0) - specific_exergy(cycle["T_bhe_f_in [°C]"], T0))
                for cycle, w in pair
            )
            assert abs(source) > 15.0 and (source > 0.0) == (T0 == 0.0)
        by_cycle.loc[i, "X_natural_in [W]"] = max(source, 0.0)
        assert row["X_natural_in [W]"] == pytest.approx(max(source, 0.0), abs=SPLIT_SOURCE_ATOL_W)
    assert system == pytest.approx(efficiency(by_cycle)[0], rel=SPLIT_EFFICIENCY_RTOL)


def test_a_step_a_limit_leaves_off_has_the_columns():
    """The discharge temperature keeps the unit off: nothing is bought, and the tank goes on serving."""
    T0 = -12.0
    model = build("AirSourceHeatPumpBoiler", ref="R32")
    df = boiler_day(model, T0=T0)
    off = df["failure_reason"] == "discharge_temp_above_max"
    drawn = df["dV_mix_w_out [m3/s]"] > 0.0
    assert (off & drawn).any() and (off & ~drawn).any() and not off.all()
    assert_columns(df, (*START, *FLOWS, "X_feed_w [W]", "Xst_tank [W]"))
    assert (df.loc[off, "X_grid_fuel [W]"] == 0.0).all() and df.loc[off, "X_ratio_ref_to_tank [-]"].isna().all()
    # The service is the water delivered less the mains water it was made of, and there is none without a draw.
    assert (df.loc[off & ~drawn, "X_serv_net [W]"] == 0.0).all()
    served = df[off & drawn]
    assert (served["X_serv_net [W]"] > 0.0).all()
    gain = specific_exergy(served["T_mix_w_out [°C]"], T0) - specific_exergy(MAINS_C, T0)
    np.testing.assert_allclose(served["X_serv_net [W]"], c_w * rho_w * served["dV_mix_w_out [m3/s]"] * gain, rtol=1e-9)
    # Every one of these steps lowers the tank, and stores what its two ends differ by.
    ends = [[INIT_C, *df["T_tank_w [°C]"][:-1]], df["T_tank_w [°C]"]]
    start, end = (model.C_tank * specific_exergy(np.asarray(T, dtype=float), T0) for T in ends)
    assert (df.loc[off, "Xst_tank [W]"] < 0.0).all()
    np.testing.assert_allclose(df.loc[off, "Xst_tank [W]"], ((end - start) / DT)[off], rtol=1e-9)


@pytest.mark.parametrize("cooling", [False, True], ids=["heating", "cooling"])
@pytest.mark.parametrize("name", SPACE)
def test_every_row_of_a_space_unit_has_the_columns(name, cooling):
    df = space_day(build(name), cooling=cooling)
    assert_columns(df, ("dt [s]", *FLOWS))
    on = df["E_cmp [W]"].fillna(0.0) > 0.0
    assert on.any() and not on.all()
    assert (df["X_serv_net [W]"] == df["X_a_iu_out [W]"].fillna(0.0) - df["X_a_iu_in [W]"].fillna(0.0)).all()
    assert (df.loc[~on, list(FLOWS)] == 0.0).all(axis=None)
    np.testing.assert_allclose(df["X_grid_fuel [W]"], df["E_tot [W]"], rtol=1e-12)
    assert (energy(df, "X_natural_in [W]") == 0.0) == (name == "AirSourceHeatPump")
    system, grid = efficiency(df)
    assert 0.0 < system <= grid and system <= 1.0


@pytest.mark.parametrize("name", SPACE)
def test_a_day_the_unit_is_off_has_the_columns(name):
    df = build(name).analyze_dynamic(4 * DT, DT, np.zeros(4), np.full(4, 5.0), np.full(4, 20.0))
    assert_columns(df, ("dt [s]", *FLOWS))
    assert (df[list(FLOWS)] == 0.0).all(axis=None)


def test_rows_whose_coil_removes_water_report_the_service():
    """Their indoor coil has no exergy balance, and the period keeps an efficiency."""
    df = space_day(tmhp.AirSourceHeatPump(), cooling=True, RH_room_schedule=np.full(N, 0.6))
    wet = df["Q_iu_latent [W]"] > 0.0
    assert wet.any() and df.loc[wet, "Xc_iu_hx [W]"].isna().all()
    assert_columns(df, FLOWS)
    assert (df.loc[wet, "X_serv_net [W]"] > 0.0).all()
    assert 0.0 < efficiency(df)[0] < 1.0


def test_the_curve_fit_unit_reports_the_same_flows():
    model = tmhp.GroundSourceHeatPumpEmpirical(sim_hours=24)
    rows = []
    for load, T0 in [(-8000.0, 0.0)] * 6 + [(0.0, 5.0)] * 3 + [(9000.0, 32.0)] * 6:
        model.Q_r_iu, model.T0 = load, T0
        model.system_update()
        assert model.failure_reason == "none"
        rows.append({f"{key} [W]": getattr(model, key) for key in ("X_serv_net", "X_grid_fuel", "X_natural_in")})
        rows[-1] |= {"dt [s]": model.dt_sec, "load": load, "electricity": model.E_cmp + model.E_fan_iu + model.E_pmp}
    df = pd.DataFrame(rows)
    assert_columns(df, FLOWS)
    assert (df.loc[df["load"] == 0.0, list(FLOWS)] == 0.0).all(axis=None)
    on = df["load"] != 0.0
    np.testing.assert_allclose(df.loc[on, "X_grid_fuel [W]"], df.loc[on, "electricity"], rtol=1e-12)
    assert (df.loc[on, "X_serv_net [W]"] > 0.0).all()
    assert (df.loc[df["load"] < 0.0, "X_natural_in [W]"] > 0.0).all()
    system, grid = efficiency(df)
    assert 0.0 < system <= grid < 1.0


def test_a_steady_point_reports_the_flows_and_no_step():
    row = tmhp.AirSourceHeatPump().analyze_steady(Q_r_iu=-3000.0, T0=5.0, T_a_room=20.0)
    assert row["hp_is_on"] and all(np.isfinite(row[key]) for key in FLOWS) and "dt [s]" not in row


# ---------------------------------------------------------------------------
# the service
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", BASE)
def test_mains_water_at_the_service_temperature_is_no_service(name):
    model = build(name)
    df = boiler_day(model, mains=model.T_mix_w_out)
    drawn = df["dV_mix_w_out [m3/s]"].fillna(0.0) > 0.0
    assert (df.loc[drawn, "X_feed_w [W]"] > 50.0).all()
    np.testing.assert_allclose(df["X_serv_net [W]"], 0.0, atol=1e-9 * df["X_feed_w [W]"].max())


@pytest.mark.parametrize("name", ["ASHPB_STC_preheat", "GSHPB_STC_preheat"])
def test_the_feed_of_a_preheated_tank_is_mains_water(name):
    """The collector is part of the system, so the feed is the water it takes in, not what leaves the collector."""
    draw = np.where((HOUR >= 10) & (HOUR < 14), 3.0 / 60000.0, 0.0)
    df = boiler_day(build(name), draw=draw)
    preheated = (df["T_tank_w_in [°C]"] > MAINS_C + 1.0) & (df["dV_tank_w_in [m3/s]"] > 0.0)
    assert preheated.any()
    np.testing.assert_allclose(
        df["X_feed_w [W]"], c_w * rho_w * draw * specific_exergy(MAINS_C, df["T0 [°C]"]), rtol=1e-9, atol=1e-9
    )


# ---------------------------------------------------------------------------
# storage
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "level_varies", "first", "second"),
    [
        ("AirSourceHeatPumpBoiler", False, (-1385.86, 753.31), (-1358.61, 741.04)),
        ("GroundSourceHeatPumpBoiler", False, (-1377.22, 752.13), (-1336.40, 733.82)),
        ("WaterSourceHeatPumpBoiler", False, (-1377.22, 752.13), (-1336.40, 733.82)),
        ("AirSourceHeatPumpBoiler", True, (-663.29, 6.86), (-663.21, 6.86)),
    ],
)
def test_the_first_rows_of_a_draw_store_and_destroy_exergy(name, level_varies, first, second):
    """A 65 °C tank drawn at 0.1 L/s from a 20 °C outdoor temperature, 60 s steps (W).

    An estimate from the row above gave the first row no storage and a negative
    destruction, and left out the level.
    """
    model = build(name, tank_always_full=not level_varies)
    n = 2
    source = {"T_source_w_schedule": np.full(n, 12.0)} if name == "WaterSourceHeatPumpBoiler" else {}
    df = model.analyze_dynamic(n * 60, 60, 65.0, np.full(n, 1e-4), np.full(n, 20.0), **source)
    for i, (stored, destroyed) in enumerate((first, second)):
        assert df["Xst_tank [W]"].iloc[i] == pytest.approx(stored, abs=0.01)
        assert df["Xc_tank [W]"].iloc[i] == pytest.approx(destroyed, abs=0.01)


def tank_exergy(C, T_C, T0_C: float) -> float:
    """Exergy [J] of layers of water of heat capacity ``C`` [J/K] at ``T_C``."""
    return float(np.sum(np.asarray(C) * specific_exergy(np.asarray(T_C, dtype=float), T0_C)))


@pytest.mark.parametrize("T0", [-5.0, 20.0])
@pytest.mark.parametrize("name", BOILERS)
def test_the_storage_of_a_period_is_the_change_of_the_tanks_exergy(name, T0):
    model = build(name)
    df = boiler_day(model, T0=T0)
    change = tank_exergy(model.C_tank, df["T_tank_w [°C]"].iloc[-1], T0) - tank_exergy(model.C_tank, INIT_C, T0)
    assert energy(df, "Xst_tank [W]") == pytest.approx(change, rel=1e-9)


@pytest.mark.parametrize("settings", [dict(tank_always_full=False), dict(prevent_simultaneous_flow=True)], ids=str)
@pytest.mark.parametrize("name", BASE)
def test_the_storage_counts_the_level_of_the_tank(name, settings):
    model = build(name, **settings)
    df = boiler_day(model, T0=20.0, tank_level_init=0.9)
    level = df["tank_level [-]"].to_numpy(float)
    assert np.ptp(level) > 0.1
    assert df["tank_level_start [-]"].tolist() == pytest.approx([0.9, *level[:-1]])
    end = tank_exergy(model.C_tank * level[-1], df["T_tank_w [°C]"].iloc[-1], 20.0)
    change = end - tank_exergy(model.C_tank * 0.9, INIT_C, 20.0)
    assert energy(df, "Xst_tank [W]") == pytest.approx(change, rel=1e-9)


@pytest.mark.parametrize("name", BASE)
def test_a_tank_kept_full_holds_the_level_it_is_started_with(name):
    """The balance solves the water the run began with, and the row and its storage report that."""
    model = build(name)
    df = boiler_day(model, T0=20.0, tank_level_init=0.8)
    assert (df["tank_level_start [-]"] == 0.8).all()
    if "tank_level [-]" in df.columns:
        assert (df["tank_level [-]"] == 0.8).all()
    C = 0.8 * model.C_tank
    change = tank_exergy(C, df["T_tank_w [°C]"].iloc[-1], 20.0) - tank_exergy(C, INIT_C, 20.0)
    assert energy(df, "Xst_tank [W]") == pytest.approx(change, rel=1e-9)


def layers(tank) -> tuple[np.ndarray, np.ndarray]:
    """Volumes [m³] and temperatures [°C] of the water of a multi-node tank, its thermocline's node split at the barrier."""
    volumes, T = np.full(tank.n, tank.v_node), np.asarray(tank.T, dtype=float)
    if getattr(tank, "y_th", None) is None:
        return volumes, T
    above = (tank.height - tank.y_th) * tank.area_cross
    front = min(int(above / tank.v_node), tank.n - 1)
    upper = above - front * tank.v_node
    split = np.r_[volumes[:front], upper, tank.v_node - upper, volumes[front + 1 :]]
    return split, np.r_[T[:front], tank.front_temperatures, T[front + 1 :]]


@pytest.mark.parametrize("steps", [19, N])
@pytest.mark.parametrize("tank_model", ["stratified", "hybrid"])
def test_the_storage_of_a_layered_tank_is_the_sum_over_its_nodes(tank_model, steps):
    """The run of 19 steps ends in the morning draw, with cold water under hot."""
    model = build("GroundSourceHeatPumpBoiler", tank_model=tank_model, hp_on_schedule=[(0.0, 5.0)])
    df = model.analyze_dynamic(
        steps * DT, DT, INIT_C, DRAW[:steps], np.full(steps, 8.0), T_sup_w_schedule=np.full(steps, MAINS_C)
    )
    volumes, T = layers(model._tank)
    assert volumes.sum() * c_w * rho_w == pytest.approx(model.C_tank, rel=1e-12)
    if steps < N:
        assert np.ptp(T) > 20.0
        assert tank_model == "stratified" or model._tank.y_th is not None
    change = tank_exergy(c_w * rho_w * volumes, T, 8.0) - tank_exergy(model.C_tank, INIT_C, 8.0)
    assert energy(df, "Xst_tank [W]") == pytest.approx(change, rel=1e-9)


def test_a_step_taken_from_outside_stores_what_the_run_does():
    """``step()`` (FMU, EnergyPlus) gives a row its own start, so one row alone has its exergy."""
    model = tmhp.AirSourceHeatPumpBoiler()
    inputs = dict(n=0, current_time_s=0.0, T0=7.0, dV_mix_w_out=1e-4, T_sup_w=10.0, T_sur=20.0)
    state, row = model.step(model.make_initial_state(60.0), inputs, 300.0)
    frame = model.postprocess_exergy(pd.DataFrame([row]))
    change = tank_exergy(model.C_tank, cu.K2C(state.T_tank_w_K), 7.0) - tank_exergy(model.C_tank, 60.0, 7.0)
    assert frame["Xst_tank [W]"].iloc[0] == pytest.approx(change / 300.0, rel=1e-9)


# ---------------------------------------------------------------------------
# what is bought and what nature gives
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", PV)
def test_the_array_and_the_battery_supply_the_lamp_too(name):
    """The lamp is in the load they share, so its power is not added to the system's input again."""
    lamp = UVLamp(lamp_watts=100.0, exposure_sec=3600.0, num_switching=1, period_sec=10800.0)
    model = build(name, uv=lamp)
    df = boiler_day(model)
    assert energy(df, "X_uv [W]") > 0.0
    np.testing.assert_allclose(df["E_inv_out [W]"] + df["E_grid_import [W]"], df["E_tot [W]"], rtol=1e-12, atol=1e-9)
    assert (df["X_grid_fuel [W]"] == df["E_grid_import [W]"]).all()
    assert (df["X_tot_sys [W]"] == df["X_grid_fuel [W]"] + df["X_natural_in [W]"]).all()
    source = 0.0 if name == "ASHPB_PV_ESS" else (df["X_bhe_f_out [W]"] - df["X_bhe_f_in [W]"]).clip(lower=0.0)
    np.testing.assert_allclose(df["X_natural_in [W]"], df["X_sol [W]"] + source, rtol=1e-12)
    # The battery's exergy is the energy in it.
    stored = (df["SOC_ess [-]"].iloc[-1] - SOC_INIT) * C_ESS_J
    assert energy(df, "Xst_ess [W]") == pytest.approx(stored, rel=1e-9)


@pytest.mark.parametrize("name", STC)
def test_the_collector_adds_its_sunlight_and_its_pump(days, name):
    df = days[name]
    pump, light = df["E_stc_pump [W]"].fillna(0.0), df["X_sol_stc [W]"].fillna(0.0)
    assert (light > 0.0).any() and (light[pump > 0.0] > 0.0).all()
    # The mains pressure moves the make-up through a preheater, which has no pump.
    assert (pump > 0.0).any() != name.endswith("preheat")
    np.testing.assert_allclose(df["X_grid_fuel [W]"], df["E_tot [W]"], rtol=1e-12)
    np.testing.assert_allclose(df["X_tot [W]"], df["E_tot [W]"], rtol=1e-12)
    ground = 0.0
    if name.startswith("GSHPB"):
        ground = (df["X_bhe_f_out [W]"] - df["X_bhe_f_in [W]"]).clip(lower=0.0)
    np.testing.assert_allclose(df["X_natural_in [W]"], light + ground, rtol=1e-12)


@pytest.mark.parametrize("name", ["GroundSourceHeatPumpBoiler", "WaterSourceHeatPumpBoiler"])
def test_the_loops_exergy_is_that_of_its_own_liquid(name):
    """The exergy the source gives is that of the heat the loop carries, for a brine as for water."""
    for fluid in ("water", "MPG-30%"):
        df = boiler_day(build(name, source_fluid=fluid))
        run = df[df["runtime_fraction [-]"] == 1.0]
        assert len(run)
        T_in, T_out = cu.C2K(run["T_bhe_f_in_running [°C]"]), cu.C2K(run["T_bhe_f_out_running [°C]"])
        heat = run["Q_ref_ground [W]" if name.startswith("Ground") else "Q_ref_water [W]"] - run["E_pmp [W]"]
        net = heat * (1.0 - cu.C2K(run["T0 [°C]"]) * np.log(T_out / T_in) / (T_out - T_in))
        np.testing.assert_allclose(run["X_bhe_f_out [W]"] - run["X_bhe_f_in [W]"], net, rtol=2e-3, atol=0.2)


# ---------------------------------------------------------------------------
# the exergy balance
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("T0", [WINTER, 20.0], ids=["winter", "warm"])
@pytest.mark.parametrize(
    ("name", "settings"),
    [
        ("AirSourceHeatPumpBoiler", {}),
        ("AirSourceHeatPumpBoiler", dict(tank_always_full=False)),
        ("AirSourceHeatPumpBoiler", dict(ref="R32")),
        ("GroundSourceHeatPumpBoiler", {}),
        ("GroundSourceHeatPumpBoiler", dict(ref="R32")),
        ("GroundSourceHeatPumpBoiler", dict(tank_model="stratified")),
        ("GroundSourceHeatPumpBoiler", dict(tank_model="hybrid")),
        ("WaterSourceHeatPumpBoiler", {}),
        ("WaterSourceHeatPumpBoiler", dict(ref="R32")),
        ("ASHPB_PV_ESS", {}),
        ("GSHPB_PV_ESS", {}),
    ],
    ids=str,
)
def test_product_storage_losses_and_destruction_are_the_input(name, settings, T0):
    """Electricity and what nature gives end in the service, the stores, the losses and the destructions.

    A source colder than the outdoor air gives nothing and takes exergy up, which leaves the system.
    """
    day = boiler_day(build(name, **settings), T0=T0)
    # There is no ratio without compressor electricity; the sums below read it as 0.
    assert (day["X_ratio_ref_to_tank [-]"].isna() == (day["E_cmp [W]"].fillna(0.0) == 0.0)).all()
    df = day.select_dtypes("number").fillna(0.0)
    given = df["X_grid_fuel [W]"] + df["X_natural_in [W]"]
    used = df["X_serv_net [W]"] + df["Xst_tank [W]"]
    if name in PV:
        # What the electrical devices lose and the surplus nobody takes leave the system.
        out = df.filter(regex=r"^X_l_(pv|ctrl|ess|inv) ").sum(axis=1) + df["E_dump [W]"]
        used = used + df["Xst_ess [W]"] + out + df["Xc_sys_tot [W]"]
    else:
        used = used + df.filter(regex=r"^Xc_").sum(axis=1)
    if name in ("AirSourceHeatPumpBoiler", "ASHPB_PV_ESS"):
        used = used + df["X_a_ou_out [W]"] - df["X_a_ou_in [W]"]
    else:
        returned = (df["X_bhe_f_in [W]"] - df["X_bhe_f_out [W]"]).clip(lower=0.0)
        assert (returned > 0.0).any() == (T0 is not WINTER)
        used = used + returned
        # The evaporator is charged at its saturation temperature, the refrigerant's gain across it is the stream's.
        at_saturation = df["X_ref_water [W]" if name.startswith("Water") else "X_ref_ground [W]"]
        used = used + at_saturation - (df["X_ref_cmp_in [W]"] - df["X_ref_exp_out [W]"])
    np.testing.assert_allclose(used, given, rtol=1e-9, atol=1e-6)
    assert (df["Xc_tank [W]"] > 0.0).all()
    # The ratio is the exergy the tank's own balance takes from the refrigerant, per unit of compressor electricity.
    taken = df["Xc_tank [W]"] + df["Xst_tank [W]"] + df["X_tank_w_out [W]"] - df["X_tank_w_in [W]"]
    np.testing.assert_allclose(df["X_ratio_ref_to_tank [-]"] * df["E_cmp [W]"], taken, rtol=1e-9, atol=1e-6)


@pytest.mark.parametrize("name", ["AirSourceHeatPumpBoiler", "ASHPB_PV_ESS", "ASHPB_STC_preheat", "ASHPB_STC_tank"])
def test_the_tanks_efficiency_counts_all_that_enters_it(days, name):
    """What leaves the tank or stays in it, over what enters: also where a collector loop returns its water to it."""
    df = days[name].select_dtypes("number").fillna(0.0)
    entering = df["X_ref_tank [W]"] + df["X_tank_w_in [W]"]
    leaving = df["X_tank_w_out [W]"] + df["Xst_tank [W]"]
    if name == "ASHPB_STC_tank":
        entering, leaving = entering + df["X_stc_pump_w_out [W]"], leaving + df["X_stc_w_in [W]"]
        assert ((df["X_stc_pump_w_out [W]"] > 0.0) & (df["X_ref_tank [W]"] == 0.0)).any()
    column = days[name]["X_eff_tank [-]"]
    assert (column.isna() == (entering == 0.0)).all() and (column.dropna() < 1.0).all()
    np.testing.assert_allclose(column.dropna(), (leaving / entering)[entering > 0.0], rtol=1e-9, atol=1e-12)


@pytest.mark.parametrize("sink", ["tank", "ground"])
def test_the_routed_loop_is_in_the_tanks_balance_only_where_it_charges_the_tank(days, sink):
    """A router that always names one sink destroys in the tank what the variant with that sink does."""
    df = boiler_day(build("GSHPB_STC_routed", solar_router=lambda **_: sink))
    assert (df["solar_route [-]"] == sink).any()
    np.testing.assert_allclose(df["Xc_tank [W]"], days[f"GSHPB_STC_{sink}"]["Xc_tank [W]"], rtol=1e-9)
    assert (df["Xc_tank [W]"] > 0.0).all()


CLIMATES = [(-10.0, 5.0), (10.0, 10.0), (30.0, 25.0)]  # outdoor, mains [°C]
SOURCES_C = [5.0, 15.0, 25.0]


@pytest.mark.parametrize("T_source", SOURCES_C)
@pytest.mark.parametrize(("T0", "mains"), CLIMATES)
@pytest.mark.parametrize("name", ["GroundSourceHeatPumpBoiler", "WaterSourceHeatPumpBoiler", "GSHPB_STC_ground"])
def test_a_periods_efficiency_is_at_most_one(name, T0, mains, T_source):
    """Outdoors below and above the source."""
    if name == "WaterSourceHeatPumpBoiler":
        df = boiler_day(build(name), T0=T0, mains=mains, T_source_w_schedule=np.full(N, T_source))
    else:
        df = boiler_day(build(name, Ts=T_source), T0=T0, mains=mains)
    assert (df["E_cmp [W]"] > 0.0).any()
    system, grid = efficiency(df)
    assert 0.0 < system <= grid and system <= 1.0


@pytest.mark.parametrize("T0", [-10.0, 10.0, 30.0])
@pytest.mark.parametrize("name", ["AirSourceHeatPumpBoiler", "ASHPB_PV_ESS", "ASHPB_STC_tank", "GSHPB_PV_ESS"])
def test_a_periods_efficiency_is_at_most_one_with_the_sun(name, T0):
    mains = dict(CLIMATES)[T0]
    system, grid = efficiency(boiler_day(build(name), T0=T0, mains=mains))
    assert 0.0 < system <= grid and system <= 1.0


@pytest.mark.parametrize(("cooling", "T0"), [(False, -5.0), (False, 15.0), (True, 22.0), (True, 38.0)])
@pytest.mark.parametrize("name", SPACE)
def test_a_space_units_efficiency_is_at_most_one(name, cooling, T0):
    load = np.full(N, 3500.0 if cooling else -3500.0)
    df = build(name).analyze_dynamic(N * DT, DT, load, np.full(N, T0), np.full(N, 26.0 if cooling else 20.0))
    assert (df["E_cmp [W]"] > 0.0).any()
    system, grid = efficiency(df)
    assert 0.0 < system <= grid and system <= 1.0


def test_water_nearer_the_dead_state_than_the_mains_is_a_negative_service():
    """40 °C water from 10 °C mains at 35 °C outdoors: the column keeps the sign."""
    df = boiler_day(build("AirSourceHeatPumpBoiler"), T0=35.0)
    drawn = df["dV_mix_w_out [m3/s]"].fillna(0.0) > 0.0
    assert (df.loc[drawn, "X_serv_net [W]"] < 0.0).all()
    assert (df.loc[drawn, "X_feed_w [W]"] > 0.0).all()
