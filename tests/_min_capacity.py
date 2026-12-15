"""Test helper: the running machine where a request has no operating point at the speed floor.

There ``analyze_steady`` returns the off row (``failure_reason ==
"compressor_min_speed"``, :mod:`tmhp.min_capacity`), whose ``Q_min [W]`` is the
least the search found the floor to deliver. A test that examines the machine
itself -- its air side, its coil, its state points -- asks for that duty, a
little above it, where the search finds an operating point.
"""

from __future__ import annotations

import math
import warnings
from typing import Any

from tmhp import OperatingLimitWarning

#: Factor above ``Q_min [W]`` at which the floor machine is asked for.
FLOOR_MARGIN = 1.001


def solve_running(model: Any, **call: Any) -> dict:
    """``model.analyze_steady(**call)``, or the same call at ``Q_min [W]`` where the speed floor refused it."""
    with warnings.catch_warnings():
        # The off row is the expected first answer here; the call at the floor is the one the test reads.
        warnings.filterwarnings("ignore", "the compressor does not run at this point", OperatingLimitWarning)
        warnings.filterwarnings("ignore", r".*analyze_steady.*the compressor does not run", OperatingLimitWarning)
        row = model.analyze_steady(**call)
    if isinstance(row, dict) and row.get("failure_reason") == "compressor_min_speed":
        duty = "Q_ref_tank" if "Q_ref_tank" in call else "Q_r_iu"
        call = {**call, duty: math.copysign(FLOOR_MARGIN * float(row["Q_min [W]"]), float(call[duty]))}
        row = model.analyze_steady(**call)
    return row
