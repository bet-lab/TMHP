"""Test helper: the running machine where a request is below the smallest continuous duty.

Below that duty ``analyze_steady`` returns the off row (``failure_reason ==
"compressor_min_speed"``, :mod:`tmhp.min_capacity`), whose ``Q_min [W]`` is the
duty. A test that examines the machine itself -- its air side, its coil, its
state points -- reads it at that duty, a little above it so that it runs.
"""

from __future__ import annotations

import math
from typing import Any

#: Factor above ``Q_min [W]`` at which the floor machine is asked for.
FLOOR_MARGIN = 1.001


def solve_running(model: Any, **call: Any) -> dict:
    """``model.analyze_steady(**call)``, or the same call at the smallest continuous duty where it is off below it."""
    row = model.analyze_steady(**call)
    if isinstance(row, dict) and row.get("failure_reason") == "compressor_min_speed":
        duty = "Q_ref_tank" if "Q_ref_tank" in call else "Q_r_iu"
        call = {**call, duty: math.copysign(FLOOR_MARGIN * float(row["Q_min [W]"]), float(call[duty]))}
        row = model.analyze_steady(**call)
    return row
