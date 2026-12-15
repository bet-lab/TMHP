"""Counting a field of identical parallel boreholes: number, total length, flow per U-tube.

These checks and divisions are what :mod:`tmhp.pump` needs of a borefield to
size its hydraulics. :mod:`tmhp.ground_loop`, where they are public, configures
the pump and so imports :mod:`tmhp.pump`; the helpers live here, below both,
so that neither import has to hide inside a function (#284).

The functions are pure: they read only their arguments and raise
``ValueError`` on inputs outside their domain.
"""

import math


def calc_borehole_count(N_1: int, N_2: int) -> int:
    """Return the number of identical parallel boreholes."""
    if any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in (N_1, N_2)):
        raise ValueError("N_1 and N_2 must be positive integers")
    return N_1 * N_2


def calc_total_borehole_length(n_boreholes: int, H_b: float) -> float:
    """Total active borehole length [m] (not the U-tube pipe length)."""
    calc_borehole_count(n_boreholes, 1)
    if not math.isfinite(H_b) or H_b <= 0:
        raise ValueError("H_b must be finite and positive")
    return n_boreholes * H_b


def calc_borehole_mass_flow(m_dot_total: float, n_boreholes: int) -> float:
    """Mass flow in one parallel U-tube [kg/s]."""
    calc_borehole_count(n_boreholes, 1)
    if not math.isfinite(m_dot_total) or m_dot_total < 0:
        raise ValueError("m_dot_total must be finite and nonnegative")
    return m_dot_total / n_boreholes
