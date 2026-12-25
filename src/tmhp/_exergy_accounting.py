"""Exergy delivered, taken in and stored, on every row of a dynamic result.

tmhp reports these flows and computes no exergy efficiency of a system: an
efficiency holds for a period, and enex-analysis-engine's
``period_exergy_efficiency`` forms it from the columns below. They are step
means [W], finite on every row, and the names and signs are the ones that
function reads:

- ``X_serv_net [W]`` -- the service: of a boiler, the mixed hot water delivered
  less the mains water taken in for it (``X_feed_w [W]``); of a
  space-conditioning unit, what the room air gains. Negative where the service
  has less exergy than what it was made from.
- ``X_grid_fuel [W]`` -- electricity bought, at least 0.
- ``X_natural_in [W]`` -- sunlight, and what the ground or the source water
  gives net, at least 0. The outdoor air is the dead state and gives none.
- ``Xst_tank [W]``, ``Xst_ess [W]`` -- change of the exergy stored in the tank
  and in the battery over the step, divided by the step.

The change of a store is the difference of its two states, so a boiler's row
carries the state its step began at (:func:`write_step_start`) beside the one
it ended at, and its exergy needs neither the row above nor the model's last
run.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from . import calc_util as cu
from .constants import c_w, rho_w
from .dynamic_context import TANK_LEVEL_MIN
from .thermodynamics import calc_exergy_flow

if TYPE_CHECKING:
    from .dynamic_context import StepContext

#: Entropy-mean temperatures of a multi-node tank at the start and the end of
#: the step: the mean of its nodes' temperatures by volume is not enough for
#: their exergy (:func:`stored_tank_exergy`).
GEOMEAN_START_KEY = "T_tank_w_geomean_start [°C]"
GEOMEAN_END_KEY = "T_tank_w_geomean [°C]"


def write_step_start(row: dict, ctx: StepContext, dt_s: float, *, tank_level: float | None = None) -> dict:
    """Write the length of a boiler's step and the state it began at to its row (in place).

    ``dt [s]``, the tank's temperature and level (``T_tank_w_start [°C]``,
    ``tank_level_start [-]``) and the mains water of the step
    (``T_makeup_w [°C]``), which a preheater warms before it enters the tank at
    ``T_tank_w_in [°C]``. ``tank_level`` replaces the level of ``ctx`` for a
    tank that is full whatever level the run was started with.
    """
    row["dt [s]"] = float(dt_s)
    row["T_tank_w_start [°C]"] = cu.K2C(ctx.T_tank_w_K)
    row["tank_level_start [-]"] = float(ctx.tank_level if tank_level is None else tank_level)
    row["T_makeup_w [°C]"] = cu.K2C(ctx.T_sup_w_K)
    return row


def stored_tank_exergy(C_tank: float, level: Any, T_K: Any, T_geomean_K: Any, T0_K: Any) -> Any:
    """Exergy of the water in a tank [J], ``C·L·[(T − T0) − T0·ln(T_g/T0)]``.

    ``C_tank`` is the heat capacity [J/K] of the full tank and ``level`` the
    share of it that is filled, at least the
    :data:`~tmhp.dynamic_context.TANK_LEVEL_MIN` the tank balance uses. ``T_K``
    and ``T_geomean_K`` are the arithmetic and the geometric mean of the water's
    temperature by volume: with nodes of one heat capacity per volume, the
    first carries their energy and the second their entropy, so the sum over
    the nodes is exact. They are the same for mixed water.
    """
    return C_tank * np.maximum(TANK_LEVEL_MIN, level) * ((T_K - T0_K) - T0_K * np.log(T_geomean_K / T0_K))


def tank_exergy_storage_rate(df: pd.DataFrame, C_tank: float, T0_K: pd.Series) -> pd.Series:
    """``Xst_tank [W]``: change of the tank's exergy over each row's step, at the row's dead state.

    0 where the frame has no step (a steady result): nothing is stored at a
    single point.
    """
    if not {"dt [s]", "T_tank_w_start [°C]", "tank_level_start [-]"} <= set(df.columns):
        return pd.Series(0.0, index=df.index)
    level_start = df["tank_level_start [-]"]
    # A tank that is kept full reports no level: it ends the step at the level it began with.
    level_end = df["tank_level [-]"] if "tank_level [-]" in df.columns else level_start
    T_start_K, T_end_K = cu.C2K(df["T_tank_w_start [°C]"]), cu.C2K(df["T_tank_w [°C]"])
    mixed = GEOMEAN_START_KEY not in df.columns
    T_g_start_K = T_start_K if mixed else cu.C2K(df[GEOMEAN_START_KEY])
    T_g_end_K = T_end_K if mixed else cu.C2K(df[GEOMEAN_END_KEY])
    start = stored_tank_exergy(C_tank, level_start, T_start_K, T_g_start_K, T0_K)
    end = stored_tank_exergy(C_tank, level_end, T_end_K, T_g_end_K, T0_K)
    return (end - start) / df["dt [s]"]


def mains_temperature(df: pd.DataFrame) -> pd.Series:
    """Temperature of the mains water [°C], before any preheater; the tank's inlet in a frame without steps."""
    return df["T_makeup_w [°C]"] if "T_makeup_w [°C]" in df.columns else df["T_tank_w_in [°C]"]


def add_hot_water_service(df: pd.DataFrame, T0_K: pd.Series) -> None:
    """Add ``X_feed_w [W]`` and ``X_serv_net [W]`` to a boiler's frame that has its water streams (in place).

    The feed is all the mains water the system takes in at the temperature it
    is supplied at: the tank's make-up, before a preheater, and the cold side
    of the mixing valve.
    """
    G_make_up = c_w * rho_w * df["dV_tank_w_in [m3/s]"].fillna(0)
    make_up = calc_exergy_flow(G_make_up, cu.C2K(mains_temperature(df)), T0_K)
    df["X_feed_w [W]"] = make_up + df["X_mix_sup_w_in [W]"]
    df["X_serv_net [W]"] = df["X_mix_w_out [W]"] - df["X_feed_w [W]"]


def net_source_exergy(X_out: pd.Series, X_in: pd.Series) -> pd.Series:
    """Exergy the ground or the source water gives the loop [W]: what leaves it less what enters, at least 0.

    A loop that gives exergy up to its source (heat taken from ground or water
    colder than the outdoor air, or put into ground warmer than it) receives
    none; what it gave up is lost to the system.
    """
    return (X_out - X_in).clip(lower=0.0).fillna(0.0)
