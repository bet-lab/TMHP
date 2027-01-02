"""A boiler's run, and the exergy of its table, do not depend on what the model ran before (#297, #352).

The mains and surroundings temperatures of a step are written to the model
for its helpers to read, and a run without a schedule starts from the same
attributes; the exergy step needs the length of the table's steps. Each of
these once came from the model's previous run.
"""

from __future__ import annotations

import threading
import warnings

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("pygfunction")

import tmhp  # noqa: E402
from tmhp import calc_util as cu  # noqa: E402
from tmhp._model_lock import model_lock  # noqa: E402
from tmhp.constants import c_w, rho_w  # noqa: E402
from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem, SolarThermalCollector  # noqa: E402
from tmhp.thermodynamics import calc_exergy_flow  # noqa: E402

DT, N = 1800, 14
GROUND = dict(N_1=2, N_2=1, H_b=100.0, dt_s=float(DT), t_max_s=200 * 3600.0)
BASE = ["AirSourceHeatPumpBoiler", "GroundSourceHeatPumpBoiler", "WaterSourceHeatPumpBoiler"]
VARIANTS = [
    "ASHPB_PV_ESS",
    "ASHPB_STC_preheat",
    "ASHPB_STC_tank",
    "GSHPB_PV_ESS",
    "GSHPB_STC_preheat",
    "GSHPB_STC_tank",
    "GSHPB_STC_ground",
    "GSHPB_STC_routed",
]
RUN_INPUTS = ("T_sup_w", "T_sup_w_K", "T_tank_w_in", "T_tank_w_in_K", "T_sur_K")


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def build(name: str, **kwargs):
    if name.startswith(("GSHPB", "Ground")):
        kwargs = GROUND | kwargs
    if name.endswith("PV_ESS"):
        kwargs |= dict(pv=PhotovoltaicSystem(A_pv=20.0), ess=EnergyStorageSystem(C_ess_max=3.6e6, SOC_init=0.1))
    elif "STC" in name:
        # In line around the clock: the run below starts at midnight of the collector's clock.
        stc = SolarThermalCollector(A_stc=6.0, start_time="2026-06-21 06:00", preheat_start_hour=0, preheat_end_hour=24)
        kwargs |= dict(stc=stc)
    return getattr(tmhp, name)(**kwargs)


def run(model, *, dt: int = DT, n: int = N, draw_L_min: float = 7.0, **schedules) -> pd.DataFrame:
    """*n* steps from a 55 °C tank in the sun, with a draw in the second hour and one in the sixth."""
    hour = np.arange(n) * dt / 3600.0
    draw = np.where((hour >= 1) & (hour < 2) | (hour >= 5) & (hour < 6), draw_L_min / 60000.0, 0.0)
    sun = np.full(n, 700.0)
    return model.analyze_dynamic(
        n * dt, dt, 55.0, draw, np.linspace(2.0, 9.0, n), I_DN_schedule=sun, I_dH_schedule=0.15 * sun, **schedules
    )


def run_something_else(model) -> pd.DataFrame:
    """A shorter run with every optional schedule the model takes, at another step length."""
    n = 6
    schedules = dict(T_sup_w_schedule=np.linspace(12.0, 5.0, n), T_sur_schedule=np.linspace(25.0, 35.0, n))
    if isinstance(model, tmhp.AirSourceHeatPumpBoiler):
        schedules["RH_out_schedule"] = np.full(n, 0.99)
    if isinstance(model, tmhp.WaterSourceHeatPumpBoiler):
        schedules["T_source_w_schedule"] = np.linspace(12.0, 4.0, n)
    return run(model, dt=600, n=n, **schedules)


def inputs_on(model) -> dict[str, float]:
    return {name: getattr(model, name) for name in RUN_INPUTS if hasattr(model, name)}


@pytest.mark.parametrize("name", [*BASE, *VARIANTS])
def test_a_run_after_another_run_is_the_run_of_a_new_model(name):
    expected = run(build(name))
    model = build(name)
    before = inputs_on(model)
    run_something_else(model)
    assert inputs_on(model) == before
    pd.testing.assert_frame_equal(run(model), expected, check_exact=True)


@pytest.mark.parametrize("name", BASE)
def test_the_temperature_set_on_the_model_is_the_one_a_run_without_a_schedule_uses(name):
    """The model's ``T_sur_K`` stays a setting: what is put back is what was there when the run began."""
    model = build(name)
    model.T_sur_K = cu.C2K(30.0)
    pd.testing.assert_frame_equal(run(model), run(build(name, T_sur=30.0)), check_exact=True)


class _FailsInTheThirdStep:
    """A tank subsystem that stops the run."""

    def step(self, ctx, ctrl, dt, T_tank_w_in_K):
        if ctx.n == 2:
            raise RuntimeError("stopped in the third step")
        return {"E_subsystem": 0.0, "Q_contribution": 0.0, "T_tank_w_in_override_K": None}

    def assemble_results(self, ctx, ctrl, step_state, T_solved_K):
        return {}


@pytest.mark.parametrize("name", BASE)
def test_a_run_that_stops_with_an_error_leaves_the_temperatures_as_they_were(name):
    model = build(name, stc=_FailsInTheThirdStep())
    before = inputs_on(model)
    with pytest.raises(RuntimeError, match="third step"):
        run(model, T_sup_w_schedule=np.full(N, 5.0), T_sur_schedule=np.full(N, 35.0))
    assert inputs_on(model) == before


def test_a_step_leaves_the_temperatures_as_they_were():
    """``step()`` driven from outside (FMU, EnergyPlus) uses its own inputs, and a run after it the model's."""
    model = tmhp.AirSourceHeatPumpBoiler(T_sup_w=15.0, T_sur=20.0)
    before = inputs_on(model)
    inputs = dict(n=0, current_time_s=0.0, T0=7.0, dV_mix_w_out=1e-4, T_sup_w=5.0, T_sur=35.0)
    _, row = model.step(model.make_initial_state(55.0), inputs, 600.0)
    assert row["T_sup_w [°C]"] == pytest.approx(5.0)
    assert row["Q_tank_loss [W]"] == pytest.approx(model.UA_tank_wall * (row["T_tank_w [°C]"] - 35.0))
    assert inputs_on(model) == before


@pytest.mark.parametrize("name", BASE)
def test_a_thread_that_waits_puts_back_the_models_own_temperatures(name):
    """It notes them when its turn comes, not while the other thread's step has its inputs on the model."""
    model = build(name)
    before = inputs_on(model)
    if name == "AirSourceHeatPumpBoiler":
        inputs = dict(n=0, current_time_s=0.0, T0=7.0, dV_mix_w_out=1e-4, T_sup_w=5.0, T_sur=35.0)
        state = model.make_initial_state(55.0)
        thread = threading.Thread(target=lambda: model.step(state, inputs, 600.0))
    else:
        thread = threading.Thread(target=lambda: run(model, n=2, T_sur_schedule=np.full(2, 35.0)))
    with model_lock(model):  # this thread is in the middle of a step
        for attribute, value in before.items():
            setattr(model, attribute, value + 1.0)
        thread.start()
        thread.join(timeout=0.2)
        assert thread.is_alive()
        for attribute, value in before.items():
            setattr(model, attribute, value)
    thread.join()
    assert inputs_on(model) == before


@pytest.mark.parametrize("name", BASE)
def test_the_exergy_of_a_table_does_not_depend_on_the_models_last_run(name):
    """The stored exergy takes the step from the table, after a run at another step and on a model that never ran."""
    model = build(name)
    table = run(model)
    assert table["Xst_tank [W]"].abs().max() > 100.0
    run_something_else(model)
    pd.testing.assert_frame_equal(model.postprocess_exergy(table), table, check_exact=True)
    pd.testing.assert_frame_equal(build(name).postprocess_exergy(table), table, check_exact=True)


@pytest.mark.parametrize("name", BASE)
def test_rows_that_follow_no_step_store_no_exergy(name):
    """One row, the first row of an appended run, and rows without a time."""
    model = build(name)
    coarse, fine = run(model), run_something_else(model)
    assert model.postprocess_exergy(coarse.iloc[[5]])["Xst_tank [W]"].tolist() == [0.0]

    both = model.postprocess_exergy(pd.concat([coarse, fine]))  # the index repeats
    assert both["Xst_tank [W]"].tolist() == [*coarse["Xst_tank [W]"], *fine["Xst_tank [W]"]]
    assert both["Xc_tank [W]"].tolist() == [*coarse["Xc_tank [W]"], *fine["Xc_tank [W]"]]

    # The time may be the index, be given in hours only, or be a date.
    dates = pd.date_range("2026-01-01", periods=len(coarse), freq=f"{coarse['time [s]'].iloc[1]:.0f}s")
    timeless = coarse.drop(columns=["time [s]", "time [h]"])
    for frame in (
        timeless.set_index(dates),
        timeless.set_index(dates.rename("time [s]")),
        timeless.set_index((dates - dates[0]).rename("time [h]")),
        timeless.set_index(dates.to_period().rename("time [s]")),
        timeless.set_index(dates.to_period()),
        timeless.assign(**{"time [s]": dates}),
        timeless.set_index(dates - dates[0]),
        coarse.set_index("time [s]"),
        coarse.drop(columns=["time [s]"]),
        coarse.drop(columns=["time [s]"]).set_index("time [h]"),
    ):
        stored = model.postprocess_exergy(frame)["Xst_tank [W]"]
        assert stored.tolist() == pytest.approx(coarse["Xst_tank [W]"].tolist(), rel=1e-9)

    points = model.postprocess_exergy(timeless)
    assert (points["Xst_tank [W]"] == 0.0).all()


def test_seconds_since_previous_row():
    from tmhp._boiler_results import seconds_since_previous_row

    def seconds(*times: float) -> list[float]:
        return seconds_since_previous_row(pd.DataFrame({"time [s]": times})).fillna(-1.0).tolist()

    assert seconds(0.0) == [-1.0]
    assert seconds(0, 60, 120) == [-1.0, 60.0, 60.0]
    assert seconds(0, 600, 1800) == [-1.0, 600.0, 1200.0]  # a row left out: the time that passed
    assert seconds(0, 600, 0, 60) == [-1.0, 600.0, -1.0, 60.0]  # a second run below the first
    assert seconds_since_previous_row(pd.DataFrame({"T0 [°C]": [7.0, 7.0]})).isna().all()


@pytest.mark.parametrize("name", ["ASHPB_STC_preheat", "GSHPB_STC_preheat"])
def test_preheat_exergy_step_can_be_repeated(name):
    """The mixing valve's cold side takes mains water, not the preheated feed, each time the exergy step is called."""
    model = build(name)
    table = run(model, draw_L_min=2.0, T_sup_w_schedule=np.full(N, 5.0))
    mixing = (table["dV_mix_sup_w_in [m3/s]"] > 0.0) & (table["T_tank_w_in [°C]"] > 15.0)
    assert mixing.any(), "no step mixes mains water beside a preheated feed"

    again = model.postprocess_exergy(table)
    pd.testing.assert_frame_equal(again, table, check_exact=True)
    rows = again[mixing]
    cold = calc_exergy_flow(
        c_w * rho_w * rows["dV_mix_sup_w_in [m3/s]"], pd.Series(cu.C2K(5.0), rows.index), cu.C2K(rows["T0 [°C]"])
    )
    assert rows["X_mix_sup_w_in [W]"].to_numpy(float) == pytest.approx(cold.to_numpy(float), rel=1e-9)
