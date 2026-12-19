"""Scenario inputs every host runs, and the same-commit reference its outputs are judged against.

The reference is the oracle of the protocol: the in-process FMU slave (the very class the FMU archive wraps)
driven over the scenario's communication grid in this Python process. A host passes numerical equivalence
(level L2) when its outputs match this table, so the oracle and the host share the commit, the model and the
inputs, and nothing else.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

#: Input variables of both FMUs, in the column order of every inputs CSV.
INPUTS = ("T0", "RH_out", "dhw_draw", "T_sup_w")
#: Real outputs, compared within the comparator's tolerance.
OUTPUTS_REAL = ("E_cmp", "E_tot", "Q_ref_tank", "cop_sys", "T_tank_w")
#: Boolean and string outputs, compared exactly.
OUTPUTS_EXACT = ("hp_is_on", "converged", "failure_reason")

Fmi = Literal["fmi2", "fmi3"]

#: Parameters every scenario sets before initialization (spec §5.3). None is the FMU's start value, so a host
#: that drops one runs another model and fails L2.
PARAMETERS: Mapping[str, float | str] = {"ref": "R1234yf", "hp_capacity": 12000.0, "T_tank_w_init": 50.0, "T_sur": 15.0}


@dataclass(frozen=True)
class Scenario:
    """One host run: parameters, inputs held over each communication step, and the grid.

    ``inputs`` has a ``time`` column and one column per name in :data:`INPUTS`, one row per communication
    point ``0, step_s, …, stop_s - step_s``; the row at ``t`` holds the inputs of the step that starts at
    ``t``. ``reject_at_s`` names the communication point whose step the FMU must refuse (level L3).
    """

    id: str
    step_s: float
    stop_s: float
    parameters: Mapping[str, float | str]
    inputs: pd.DataFrame
    reject_at_s: float | None = None


def _daily_inputs(step_s: float, stop_s: float, start_hour: float = 0.0) -> pd.DataFrame:
    """A cold-climate winter day repeated: frosting nights, mild afternoons, morning and evening draws.

    ``start_hour`` is the clock hour at ``t = 0``; the formulas of spec §5.3 read the clock hour ``h``.
    """
    time = np.arange(0.0, stop_s, step_s)
    hour = (start_hour + time / 3600.0) % 24.0
    draw = (np.abs(hour - 7.0) < 0.5) | (np.abs(hour - 20.0) < 0.5)
    return pd.DataFrame(
        {
            "time": time,
            "T0": 2.5 + 7.5 * np.sin(2.0 * math.pi * (hour - 9.0) / 24.0),
            "RH_out": 0.8 + 0.15 * np.sin(2.0 * math.pi * (hour - 3.0) / 24.0),
            "dhw_draw": np.where(draw, 5e-5, 0.0),
            "T_sup_w": np.full_like(time, 10.0),
        }
    )


def _rejecting_inputs() -> pd.DataFrame:
    """The first six hours of S1 with an outdoor humidity of 150 % at 3 h, which the FMU must refuse."""
    inputs = _daily_inputs(900.0, 21600.0)
    inputs.loc[inputs["time"] == 10800.0, "RH_out"] = 1.5
    return inputs


SCENARIOS: Mapping[str, Scenario] = {
    "S1": Scenario("S1", 900.0, 172800.0, PARAMETERS, _daily_inputs(900.0, 172800.0)),
    # 04:00-10:00 holds the 07:00 draw, so the heat pump runs at both step sizes (00:00-06:00 holds none).
    "S2-60": Scenario("S2-60", 60.0, 21600.0, PARAMETERS, _daily_inputs(60.0, 21600.0, start_hour=4.0)),
    "S2-3600": Scenario("S2-3600", 3600.0, 21600.0, PARAMETERS, _daily_inputs(3600.0, 21600.0, start_hour=4.0)),
    "S3": Scenario("S3", 900.0, 21600.0, PARAMETERS, _rejecting_inputs(), reject_at_s=10800.0),
}


def _slave(fmi: Fmi, parameters: Mapping[str, float | str]) -> Any:
    """An initialized in-process slave of the requested FMI version."""
    if fmi == "fmi2":
        from tmhp.integrations.fmu import TmhpAshpbSlave

        slave: Any = TmhpAshpbSlave(instance_name="tmhp_compat_reference")
    else:
        from tmhp.integrations.fmu3 import TmhpAshpbFmi3Slave

        slave = TmhpAshpbFmi3Slave(instance_name="tmhp_compat_reference")
    for name, value in parameters.items():
        setattr(slave, name, value)
    slave.exit_initialization_mode()
    return slave


def _accepted(fmi: Fmi, result: Any) -> bool:
    """Whether ``do_step`` accepted the step: ``True`` in FMI 2, status ``ok`` in FMI 3."""
    if fmi == "fmi2":
        return bool(result)
    from pythonfmu3.enums import Fmi3Status

    return bool(result.status == Fmi3Status.ok)


def _row(slave: Any, time: float) -> dict[str, Any]:
    """The outputs the importer reads at ``time``."""
    row: dict[str, Any] = {"time": time}
    for name in OUTPUTS_REAL:
        row[name] = float(getattr(slave, name))
    for name in ("hp_is_on", "converged"):
        row[name] = bool(getattr(slave, name))
    row["failure_reason"] = str(slave.failure_reason)
    return row


def native_reference(scenario: Scenario, fmi: Fmi, *, inputs: pd.DataFrame | None = None) -> pd.DataFrame:
    """Drive the in-process slave over the scenario and return its outputs at every communication point.

    Rows are the outputs right after initialization (``t = 0``) and at the end of each step
    (``t = (k + 1)·step_s``). With ``inputs`` the run replays those values instead of the scenario's (the
    input-replay oracle for hosts that compute their own inputs). The run stops at the first refused step,
    which must be the scenario's ``reject_at_s``: a refusal anywhere else, or none where one is due, raises
    ``RuntimeError`` because the reference would then be judged against the wrong contract.
    """
    table = scenario.inputs if inputs is None else inputs
    slave = _slave(fmi, scenario.parameters)
    rows = [_row(slave, float(table["time"].iloc[0]))]
    rejected_at: float | None = None
    for record in table.itertuples(index=False):
        time = float(record.time)
        for name in INPUTS:
            setattr(slave, name, float(getattr(record, name)))
        if not _accepted(fmi, slave.do_step(time, scenario.step_s)):
            rejected_at = time
            break
        rows.append(_row(slave, time + scenario.step_s))
    if rejected_at != scenario.reject_at_s:
        raise RuntimeError(
            f"{scenario.id} ({fmi}): the slave refused the step at {rejected_at} s, the scenario expects "
            f"{scenario.reject_at_s} s"
        )
    return pd.DataFrame(rows, columns=["time", *OUTPUTS_REAL, *OUTPUTS_EXACT])


def write_inputs_csv(scenario: Scenario, path: Path) -> None:
    """Write the scenario's inputs for a host: header ``time,T0,RH_out,dhw_draw,T_sup_w``, full precision."""
    # repr is the shortest text that reads back to the same double; to_csv's default keeps 16 digits.
    scenario.inputs.to_csv(path, columns=["time", *INPUTS], index=False, float_format=lambda v: repr(float(v)))
