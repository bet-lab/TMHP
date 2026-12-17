"""Check the inputs a host delivered to the FMU before judging its outputs (level L4).

When a host computes the FMU's inputs itself (a Modelica weather reader, an EnergyPlus plant loop), the outputs
are judged against the reference replayed with the inputs the FMU actually received. That oracle cannot see a
unit slip: an outdoor temperature in kelvin replays to a consistent but meaningless run. A value far outside the
range of the quantity is how such a slip shows, so it is reported first.
"""

from __future__ import annotations

import pandas as pd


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
