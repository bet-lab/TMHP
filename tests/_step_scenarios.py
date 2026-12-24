"""Shared deterministic ASHPB dynamic scenarios for the step()-kernel
regression suite.

Both the golden generator (``python -m`` / direct run, pre-refactor) and the
regression tests import from here so the *exact same* schedules drive both
the legacy ``analyze_dynamic`` path and the new public ``step()`` path.

Golden artifacts are gzip-compressed CSV (``%.17g`` round-trips float64) so
they stay git-diffable without a pyarrow dependency.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from tmhp import AirSourceHeatPumpBoiler
from tmhp.compressor_speed import refrigerant_aware_displacement

PERIOD_S: int = 3 * 86400  # 3-day horizon (spec: >= 3 days)
DTS: tuple[int, ...] = (300, 600)  # spec: dt in {300, 600} s
SCHEDULE_NAMES: tuple[str, ...] = ("diurnal_2draw", "cold_heavydraw")
SCENARIOS: list[tuple[str, int]] = [(name, dt) for name in SCHEDULE_NAMES for dt in DTS]
DATA_DIR: Path = Path(__file__).parent / "data"


def make_model() -> AirSourceHeatPumpBoiler:
    """Fixed ASHPB configuration shared by golden generation and tests."""
    # Freeze the archived machine recorded in the goldens: 40 rev/s rated and
    # the A7/W35 refrigerant-aware displacement. The constructor's default is
    # another displacement now, so leaving it implicit changes the run. The
    # compressor is the default maps: until #274 the goldens were recorded on
    # the v2026-09-24 correlations, which a model can no longer be given; they
    # were recorded again on the default maps then.
    return AirSourceHeatPumpBoiler(
        ref="R32",
        V_cmp_ref=refrigerant_aware_displacement(15000, "R32", eta_v=0.90),
        rps_rated=40.0,
        # Historical 5% correlation domain, frozen for this characterization.
        vsd_coeffs={"curve_type": "custom"},
        # The outdoor fan of the recorded machine: 1.5e-4 m3/s per watt of
        # capacity, the constructor's constant before the catalogue airflow (#86).
        dV_fan_a_rated=15000 * 0.00015,
        dV_fan_a_min=0.05 * 15000 * 0.00015,
        # Compressor envelope as recorded in the goldens (before 2026-11-13):
        # no discharge-temperature limit, PR ceiling 20, 150 rev/s. With the
        # current defaults the machine of the first goldens (v2026-09-24
        # efficiencies) discharged at 150-198 C on most called steps and those
        # steps were refused; and no
        # condensing limit (R32 charges this tank to 65 C at 70 C condensing,
        # above the 65 C envelope default).
        T_dis_max=None,
        T_cond_max=None,
        # With no condensing limit both options run the same steps; ``"stop"`` leaves
        # out the two columns of ``"reduce_duty"``, which the goldens do not carry.
        condensing_limit_control="stop",
        PR_cycle_max=20.0,
        rps_max=150.0,
        # The frost-free cycle, as recorded in the goldens (before 2026-11-14):
        # both schedules run below 5 degC, where the default now averages the
        # running cycle over frost and defrost (tests/test_ashpb_defrost.py).
        defrost=False,
        # The dry outdoor coil, as recorded in the goldens (before #279): the
        # coil takes no water out of the outdoor air. The goldens carry the
        # columns of the wet coil (#279) as the dry coil reports them.
        outdoor_wet_coil=False,
        # The heat exchangers of the recorded machine (before the approach-
        # temperature defaults, #115-#118): a tank exchanger without circulating
        # water at 5 K approach (hp_capacity / 5) and the outdoor coil at 0.7 of it.
        UA_tank_hx=15000 / 5.0,
        UA_ou_rated=0.7 * 15000 / 5.0,
        m_dot_w_rated=0.0,
    )


def scenario_kwargs(name: str, dt_s: int) -> dict:
    """Deterministic ``analyze_dynamic`` kwargs for a named schedule."""
    t = np.arange(0, PERIOD_S, dt_s)
    tN = len(t)
    hod = (t % 86400) / 3600.0
    if name == "diurnal_2draw":
        # Diurnal outdoor swing + morning/evening DHW draws (HP cycling).
        T0 = 5.0 + 5.0 * np.sin(2 * np.pi * (hod - 9) / 24)
        dhw = np.where((np.abs(hod - 7) < 0.5) | (np.abs(hod - 20) < 0.5), 5e-5, 0.0)
        Tsup = np.full(tN, 15.0)
        Tsur = np.full(tN, 20.0)
    elif name == "cold_heavydraw":
        # Constant cold source + long daytime draw active through end-of-day,
        # so the final step carries a non-zero dV_tank_w_out and the run
        # exercises the cross-step coupling path heavily (HP-on + refill).
        # (Note: with the default tank_always_full=True the legacy
        # self.dV_tank_w_out leak does not perturb the trajectory, so the
        # idempotency guard is GREEN both before and after the refactor.)
        T0 = np.full(tN, 0.0)
        dhw = np.where(hod >= 6.0, 3e-5, 0.0)
        Tsup = np.full(tN, 10.0)
        Tsur = np.full(tN, 18.0)
    else:  # pragma: no cover - guard
        raise ValueError(f"unknown schedule: {name}")
    return {
        "simulation_period_sec": PERIOD_S,
        "dt_s": dt_s,
        "T_tank_w_init_C": 55.0,
        "dhw_usage_schedule": dhw,
        "T0_schedule": T0,
        "T_sup_w_schedule": Tsup,
        "T_sur_schedule": Tsur,
    }


def golden_path(name: str, dt_s: int) -> Path:
    return DATA_DIR / f"golden_step_{name}_dt{dt_s}.csv.gz"


def run_step_driven(model: AirSourceHeatPumpBoiler, name: str, dt_s: int) -> pd.DataFrame:
    """Drive the public ``step()`` kernel manually over a scenario, mirroring
    ``analyze_dynamic``'s wrapper (array setup + ``_postprocess``).

    This is the FMU/EnergyPlus call pattern: one ``step()`` per exchange.
    """
    kw = scenario_kwargs(name, dt_s)
    time = np.arange(0, kw["simulation_period_sec"], dt_s)
    tN = len(time)
    dhw = np.asarray(kw["dhw_usage_schedule"], dtype=float)
    T0 = np.asarray(kw["T0_schedule"], dtype=float)
    Tsup = np.asarray(kw["T_sup_w_schedule"], dtype=float)
    Tsur = np.asarray(kw["T_sur_schedule"], dtype=float)

    # State that _postprocess relies on (analyze_dynamic sets these too).
    model.time = time
    model.dt = dt_s
    model.dhw_flow_m3s = dhw

    state = model.make_initial_state(kw["T_tank_w_init_C"], tank_level_init=1.0)
    rows: list[dict] = []
    for n in range(tN):
        inputs = {
            "n": n,
            "current_time_s": float(time[n]),
            "T0": float(T0[n]),
            "dV_mix_w_out": float(dhw[n]),
            "T_sup_w": float(Tsup[n]),
            "T_sur": float(Tsur[n]),
            "I_DN": 0.0,
            "I_dH": 0.0,
        }
        state, row = model.step(state, inputs, dt_s)
        rows.append(row)
    return model._postprocess(pd.DataFrame(rows))


def _generate_golden() -> None:
    """Capture pre-refactor analyze_dynamic output as committed golden."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for name, dt in SCENARIOS:
        df = make_model().analyze_dynamic(**scenario_kwargs(name, dt))
        out = golden_path(name, dt)
        df.to_csv(out, index=False, float_format="%.17g")
        print(f"wrote {out}  shape={df.shape}")


if __name__ == "__main__":
    _generate_golden()
