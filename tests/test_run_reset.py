"""Per-run state of the ground-source boiler scenarios is restored at the start of every run (#285).

A ground-source boiler model is run through ``analyze_dynamic`` only: its
borehole response is history-dependent, so the point-state ``step()`` kernel
the air-source boilers offer is refused.  The per-run state a scenario carries
between steps (battery state of charge, collector controller flags, the solar
heat handed to the ground) and the model's source-fluid temperature are
therefore restored on that one path, before its arguments are validated.
These tests pin both facts:

* every ground-source scenario class refuses ``step()``, so there is no second
  entry point that could start a run from the previous run's state;
* state left behind by an earlier run (here: scribbled by hand, the worst case)
  does not change the next run, and a run refused for its arguments has still
  restored the source-fluid temperature.
"""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("pygfunction")

import tmhp  # noqa: E402
from tmhp._stc_scenarios import STAGNATION_RELEASE_K  # noqa: E402
from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem, SolarThermalCollector  # noqa: E402

DT = 3600
N = 24
GROUND = dict(N_1=2, N_2=1, H_b=100.0, dt_s=float(DT), t_max_s=200 * 3600.0)
STC_NAMES = ["GSHPB_STC_preheat", "GSHPB_STC_tank", "GSHPB_STC_ground", "GSHPB_STC_routed"]
SCENARIO_NAMES = ["GSHPB_PV_ESS", *STC_NAMES]


def build(name: str):
    """A fresh ground-source model of class *name* with a small battery or a 6 m2 collector."""
    if name == "GSHPB":
        return tmhp.GroundSourceHeatPumpBoiler(**GROUND)
    cls = getattr(tmhp, name)
    if name == "GSHPB_PV_ESS":
        return cls(pv=PhotovoltaicSystem(A_pv=20.0), ess=EnergyStorageSystem(C_ess_max=3.6e6, SOC_init=0.1), **GROUND)
    return cls(stc=SolarThermalCollector(A_stc=6.0, E_stc_pump=60.0), **GROUND)


def run(model) -> pd.DataFrame:
    """One 24 h run with a sunny day and two draws."""
    hod = np.arange(N) * DT / 3600.0
    sun = np.clip(800.0 * np.sin(np.pi * (hod - 6.0) / 12.0), 0.0, None)
    draw = np.where((hod >= 19) & (hod < 20), 8.0 / 60000.0, 0.0) + np.where((hod >= 7) & (hod < 8), 6.0 / 60000.0, 0.0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return model.analyze_dynamic(
            N * DT,
            DT,
            T_tank_w_init_C=55.0,
            dhw_usage_schedule=draw,
            T0_schedule=np.full(N, 10.0),
            I_DN_schedule=sun,
            I_dH_schedule=0.15 * sun,
            T_sup_w_schedule=np.full(N, 15.0),
            T_sur_schedule=np.full(N, 20.0),
        )


def scribble(model) -> None:
    """Leave behind what a run that ended mid-day could: every per-run attribute off its start value."""
    model.T_bhe_f_out_K = 330.0
    if hasattr(model, "_ess"):
        model._ess.SOC_ess = 0.9
    if hasattr(model, "_q_solar_ground_W"):
        model._q_solar_ground_W = 5.0e4
    if hasattr(model, "_stc"):
        model._subsystem_state_in = {"stc": {"pump_on": True, "limit_hold": True, "lockout": True}}


def assert_same_frame(a: pd.DataFrame, b: pd.DataFrame) -> None:
    """Numeric columns equal to 1e-9, the others identical."""
    numeric = a.select_dtypes("number").columns
    pd.testing.assert_frame_equal(a[numeric], b[numeric], rtol=1e-9, atol=1e-9)
    other = [c for c in a.columns if c not in numeric]
    pd.testing.assert_frame_equal(a[other], b[other])


@pytest.mark.parametrize("name", ["GSHPB", *SCENARIO_NAMES])
def test_ground_source_models_refuse_point_state_stepping(name):
    """No second entry point: a ground-source scenario cannot be driven through ``step()``."""
    with pytest.raises(NotImplementedError, match="history-dependent"):
        build(name).step(None, {}, float(DT))


@pytest.mark.parametrize("name", ["GSHPB", *SCENARIO_NAMES])
def test_two_consecutive_runs_give_the_same_frame(name):
    model = build(name)
    first = run(model)
    assert_same_frame(first, run(model))


@pytest.mark.parametrize("name", ["GSHPB", *SCENARIO_NAMES])
def test_state_left_behind_by_an_earlier_run_does_not_change_the_next(name):
    """A run starts from the start-of-run state whatever the previous run left in the model."""
    reference = run(build(name))
    model = build(name)
    scribble(model)
    assert_same_frame(reference, run(model))


@pytest.mark.parametrize("name", ["GSHPB", *SCENARIO_NAMES])
def test_a_rejected_run_has_still_restored_the_source_temperature(name):
    """The hook runs before validation: a run refused for its arguments leaves ``T_bhe_f_out_K`` at the ground."""
    model = build(name)
    model.T_bhe_f_out_K = 330.0
    with pytest.raises(ValueError):
        model.analyze_dynamic(2 * DT, DT, T_tank_w_init_C=55.0, dhw_usage_schedule=np.zeros(2), T0_schedule="cold")
    assert model.T_bhe_f_out_K == model.Ts_K


def noon_collector(name: str):
    """A collector scenario whose run starts at noon on 21 June, heat pump off, one 600 s step."""
    cls = getattr(tmhp, name)
    stc = SolarThermalCollector(A_stc=4.0, start_time="2026-06-21 12:00", preheat_start_hour=0.0, preheat_end_hour=24.0)
    ground = GROUND | dict(dt_s=600.0, t_max_s=12 * 3600.0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return cls(stc=stc, hp_on_schedule=[(0.0, 0.0)], **ground)


def noon_step(model) -> pd.DataFrame:
    """One 600 s step: tank at 55 °C, 28 °C outdoors, 525 W/m2 direct-normal and 110 W/m2 diffuse."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return model.analyze_dynamic(
            600.0,
            600.0,
            T_tank_w_init_C=55.0,
            dhw_usage_schedule=np.zeros(1),
            T0_schedule=np.full(1, 28.0),
            I_DN_schedule=np.full(1, 525.0),
            I_dH_schedule=np.full(1, 110.0),
            T_sup_w_schedule=np.full(1, 12.0),
            T_sur_schedule=np.full(1, 20.0),
        )


@pytest.mark.parametrize("name", ["GSHPB_STC_tank", "GSHPB_STC_ground", "GSHPB_STC_routed"])
def test_a_collector_locked_out_by_an_earlier_run_starts_the_next_unlocked(name):
    """Between the release and the lock-out temperature a lock-out holds only if the previous step had one.

    The step's stagnation temperature lies in that band, so a lock-out a new run inherited would hold.
    """
    model = noon_collector(name)
    reference = noon_step(model)
    T_stag = reference["T_stc_stag [°C]"].iloc[0]
    T_lockout = model._stc.T_stc_lockout
    assert T_lockout - STAGNATION_RELEASE_K <= T_stag < T_lockout, "the fixture must sit in the hold band to bite"
    assert reference["stc_active [-]"].iloc[0], "the collector must pump in this step for the test to bite"
    assert not reference["stc_stagnation_lockout [-]"].iloc[0]
    model = noon_collector(name)
    model._subsystem_state_in = {"stc": {"pump_on": False, "limit_hold": False, "lockout": True}}
    assert_same_frame(reference, noon_step(model))
