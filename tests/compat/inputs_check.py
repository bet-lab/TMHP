"""Check the inputs a host delivered to the FMU before judging its outputs (level L4).

When a host computes the FMU's inputs itself (a Modelica weather reader, an EnergyPlus plant loop), the outputs
are judged against the reference replayed with the inputs the FMU actually received. That oracle cannot see a
unit slip: an outdoor temperature in kelvin replays to a consistent but meaningless run. A value far outside the
range of the quantity is how such a slip shows, so it is reported first.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .compare import TIME_TOL
from .scenarios import INPUTS, Scenario


def check_delivered_inputs(
    delivered: pd.DataFrame,
    *,
    t0_range_c: tuple[float, float] = (-60.0, 60.0),
    rh_range: tuple[float, float] = (0.0, 1.1),
) -> list[str]:
    """Sentences naming each delivered ``T0`` [°C] or ``RH_out`` [-] outside its range, and when; ``[]`` if none.

    The ranges hold any outdoor air on Earth in degrees Celsius and relative humidity as a fraction up to the
    110 % the FMU treats as saturated. Kelvin (above 213 K) and percent (above 1.1) fall outside them.
    """
    problems = []
    for column, (low, high), unit in (("T0", t0_range_c, "°C"), ("RH_out", rh_range, "")):
        if column not in delivered.columns:
            problems.append(f"{column} was not recorded, so the delivered values cannot be checked")
            continue
        values = pd.to_numeric(delivered[column], errors="coerce")
        outside = delivered.loc[~values.between(low, high), "time"]
        if len(outside):
            first = outside.index[0]
            problems.append(
                f"{column} = {delivered.at[first, column]!r} at t = {delivered.at[first, 'time']!r} s is outside "
                f"[{low}, {high}]{' ' + unit if unit else ''} ({len(outside)} values outside)"
            )
    return problems


def replay_problem(replayed: pd.DataFrame, scenario: Scenario) -> str | None:
    """Why ``replayed`` cannot stand in for ``scenario``'s inputs, or ``None`` when it can.

    A replay must give ``time`` and the four inputs as finite numbers, one row per step of the scenario at
    its communication points; otherwise its reference would describe a different run.
    """
    missing = [column for column in ("time", *INPUTS) if column not in replayed.columns]
    if missing:
        return f"the replay has no column {', '.join(missing)}"
    values = replayed[["time", *INPUTS]].apply(pd.to_numeric, errors="coerce")
    if not np.isfinite(values.to_numpy(dtype=float)).all():
        return "the replay has a value that is not a finite number"
    grid = scenario.inputs["time"].to_numpy(dtype=float)
    times = values["time"].to_numpy(dtype=float)
    if len(times) != len(grid) or bool(np.abs(times - grid).max(initial=0.0) > TIME_TOL):
        return f"the replay has {len(times)} steps, not the {len(grid)} steps of {scenario.id} at its times"
    return None
