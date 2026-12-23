"""Exergy balances for the air-source space conditioner and water heater.

Both consume completed cycle results. The model supplies its property functions
and operating parameters. The space conditioner also has a scalar path for a
single steady point, with the same arithmetic and column order as its frame.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from . import calc_util as cu
from ._exergy_accounting import add_hot_water_service, tank_exergy_storage_rate
from .constants import c_w, rho_w

if TYPE_CHECKING:
    from .dynamic_context import SubsystemExergy

#: Exergy columns left NaN on a row whose indoor coil removes water: the
#: indoor coil's destruction and its efficiency, which need the exergy of the
#: water in the air (``AirSourceHeatPump.postprocess_exergy``).
_NO_MOIST_AIR_BALANCE: tuple[str, ...] = ("Xc_iu_hx [W]", "X_eff_iu_hx [-]")


#: Columns :func:`_defrost_work` reads.
_DEFROST_WORK_COLUMNS: tuple[str, ...] = (
    "frost_capacity_factor [-]",
    "E_cmp [W]",
    "Q_cmp_loss [W]",
    "m_dot_ref [kg/s]",
    "h_ref_cmp_in [J/kg]",
    "h_ref_cmp_out [J/kg]",
)


def _defrost_work(df: pd.DataFrame) -> pd.Series:
    """Compressor work [W] a row averaged over frost spends at the outdoor coil; 0 on every other row.

    Frost lowers the delivered heat by more than the compressor input
    (:func:`tmhp.defrost.apply_defrost`), so on such a row the refrigerant
    flow, which is averaged with the heat, carries less than the input less
    the shell loss. The balance charges the rest to the outdoor coil, whose
    heat ``Q_ref_ou [W]`` is smaller by it. The compressor's exergy
    destruction then is that of the running compressor, the shell loss and
    ``T0`` times the gas's entropy gain, and this work is destroyed at the
    outdoor coil (#386).
    """
    if not set(_DEFROST_WORK_COLUMNS) <= set(df.columns):
        return pd.Series(0.0, index=df.index)
    gas_work = df["m_dot_ref [kg/s]"] * (df["h_ref_cmp_out [J/kg]"] - df["h_ref_cmp_in [J/kg]"])
    work = df["E_cmp [W]"] - df["Q_cmp_loss [W]"] - gas_work
    return work.where(df["frost_capacity_factor [-]"] < 1.0, 0.0)


class _NotARow(Exception):
    """A steady result that :func:`space_exergy_row` leaves to the frame form of the post-processing."""


def _boxed(value: Any) -> Any:
    """A cell of a one-row frame as ``DataFrame.iloc[0].to_dict()`` hands it back.

    Only the types a steady result holds are decided here; any other goes
    through the frame.
    """
    kind = type(value)
    if value is None or kind in (float, str, bool, int):
        return value
    if kind is np.float64:
        return float(value)
    if kind is np.bool_:
        return bool(value)
    if kind is np.int64:
        return int(value)
    raise _NotARow(kind)


def space_exergy_row(
    result: dict,
    ref: str,
    *,
    props: Callable[[str, str, float, str, float, str], tuple[float, ...]],
    air_heat_capacity_rate: Callable[[np.ndarray, np.ndarray], np.ndarray],
) -> dict:
    """The exergy variables of one steady result: ``AirSourceHeatPump.postprocess_exergy`` on scalars.

    Every line is the corresponding line of ``postprocess_exergy`` and of the
    helpers it calls (``calc_refrigerant_exergy``, ``convert_electricity_to_exergy``,
    ``calc_exergy_flow``), with the operations in the same order, so a one-row
    frame and this give the same bits. Arithmetic is on ``np.float64``: a zero
    divisor gives ``inf``/``nan`` as in a frame, not ``ZeroDivisionError``.
    Raises :class:`_NotARow` where the frame would not behave as written
    (a number held as anything but a float, a string where a frame holds a
    number); a missing key raises ``KeyError`` where the frame does. A dead
    state that fails numerically (CoolProp's ``ValueError``, or a
    ``RuntimeError`` or ``ArithmeticError``) gives NaN refrigerant exergy,
    as in ``calc_refrigerant_exergy``; any other exception propagates (#283).
    """
    row = {key: _boxed(value) for key, value in result.items()}
    if "T0 [°C]" not in row or "h_ref_cmp_in [J/kg]" not in row:
        raise _NotARow("no refrigerant state: the frame returns the row unchanged")

    def num(key: str) -> np.float64:
        """Require a floating-point cell, otherwise let pandas handle the row."""
        value = row[key]
        if type(value) is not float and type(value) is not np.float64:
            raise _NotARow(key)
        return np.float64(value)

    def filled(key: str) -> np.float64:
        """``fillna(0)`` of a number column."""
        value = num(key)
        return np.float64(0.0) if value != value else value

    def divided(numerator: np.float64, denominator: np.float64) -> np.float64:
        """``numerator / denominator.replace(0, nan)``."""
        return numerator / (np.float64(np.nan) if denominator == 0 else denominator)

    def exergy_flow(G: np.float64, T: np.float64, T0: np.float64) -> np.float64:
        """``calc_exergy_flow`` on a one-row series: zero where a temperature is not positive."""
        invalid = T <= 0 or T0 <= 0
        T_safe = np.float64(1.0) if T <= 0 else T
        T0_safe = np.float64(1.0) if T0 <= 0 else T0
        # np.log of a one-element array: the loop a frame's column goes through.
        log = np.log(np.array([T_safe / T0_safe]))[0]
        return np.float64(0.0) if invalid else G * ((T_safe - T0_safe) - T0_safe * log)

    with np.errstate(all="ignore"):
        T0_K = cu.C2K(num("T0 [°C]"))

        # ── 1. Refrigerant exergy ────────────────────────
        h0 = s0 = np.float64(np.nan)
        if T0_K == T0_K:
            try:
                h0, s0 = (np.float64(v) for v in props("HS", "T", float(T0_K), "P", 101325, ref))
            except (ValueError, RuntimeError, ArithmeticError):
                h0 = s0 = np.float64(np.nan)
        m_dot = num("m_dot_ref [kg/s]") if "m_dot_ref [kg/s]" in row else np.float64(np.nan)
        for name in ("cmp_in", "cmp_out", "exp_in", "exp_out"):
            h_key, s_key = f"h_ref_{name} [J/kg]", f"s_ref_{name} [J/(kg·K)]"
            if h_key not in row or s_key not in row:
                continue
            x_val = (num(h_key) - h0) - T0_K * (num(s_key) - s0)
            row[f"x_ref_{name} [J/kg]"] = x_val
            row[f"X_ref_{name} [W]"] = m_dot * x_val

        # ── 2. Electricity = exergy ─────────────────────
        for key in list(row):
            if key.startswith("E_") and key.endswith(" [W]"):
                row["X_" + key[2:]] = row[key]
        if "E_iu_fan [W]" in row:
            row["X_iu_fan [W]"] = row["E_iu_fan [W]"]

        # ── 3. Air exergy (outdoor unit, indoor unit) ───
        for side in ("ou", "iu"):
            if f"dV_{side}_a [m3/s]" in row and f"T_{side}_a_in [°C]" in row:
                T_in_C = num(f"T_{side}_a_in [°C]")
                G = air_heat_capacity_rate(np.array([filled(f"dV_{side}_a [m3/s]")]), np.array([T_in_C]))[0]
                T_in, T_mid = cu.C2K(T_in_C), cu.C2K(num(f"T_{side}_a_mid [°C]"))
                T_out = cu.C2K(num(f"T_{side}_a_out [°C]")) if f"T_{side}_a_out [°C]" in row else T_in
                row[f"X_a_{side}_in [W]"] = exergy_flow(G, T_in, T0_K)
                row[f"X_a_{side}_out [W]"] = exergy_flow(G, T_out, T0_K)
                row[f"X_a_{side}_mid [W]"] = exergy_flow(G, T_mid, T0_K)

        # ── 4. HX Carnot exergy (mode-aware IU/OU) ─────
        mode = row.get("mode")
        if mode is not None and type(mode) is not str:
            raise _NotARow("mode")
        # The bubble point, as in ``postprocess_exergy`` (``T_ref_cond_sat_v`` is a zeotrope's dew point).
        if "T_ref_cond_sat_l [°C]" in row and "T_ref_evap_sat [°C]" in row and "mode" in row:
            heating = mode == "heating"
            cond, evap = num("T_ref_cond_sat_l [°C]"), num("T_ref_evap_sat [°C]")
            T_iu_sat_K = cu.C2K(cond if heating else evap)
            T_ou_sat_K = cu.C2K(evap if heating else cond)
            row["X_ref_iu [W]"] = num("Q_ref_iu [W]") * (1 - T0_K / T_iu_sat_K)
            row["X_ref_ou [W]"] = num("Q_ref_ou [W]") * (1 - T0_K / T_ou_sat_K)

        # ── 5. Total exergy input ───────────────────────
        X_tot = num("E_cmp [W]") + filled("E_ou_fan [W]") + filled("E_iu_fan [W]")
        row["X_tot [W]"] = X_tot

        # ── 6. Component exergy destruction (IU/OU naming) ──
        def air(key: str) -> np.float64:
            """Use zero for an absent air stream or a missing flow value."""
            return filled(key) if key in row else np.float64(0.0)

        X_a_ou_in, X_a_ou_mid, X_a_ou_out = air("X_a_ou_in [W]"), air("X_a_ou_mid [W]"), air("X_a_ou_out [W]")
        X_a_iu_in, X_a_iu_mid, X_a_iu_out = air("X_a_iu_in [W]"), air("X_a_iu_mid [W]"), air("X_a_iu_out [W]")

        # The service, the electricity bought and what nature gives: the outdoor air is the dead state.
        row["X_serv_net [W]"] = X_a_iu_out - X_a_iu_in
        row["X_grid_fuel [W]"] = X_tot
        row["X_natural_in [W]"] = np.float64(0.0)

        if "X_cmp [W]" not in row:
            return {key: _boxed(value) for key, value in row.items()}

        heating, cooling = row["mode"] == "heating", row["mode"] == "cooling"
        X_ref_cmp_in, X_ref_cmp_out = num("X_ref_cmp_in [W]"), num("X_ref_cmp_out [W]")
        X_ref_exp_in, X_ref_exp_out = num("X_ref_exp_in [W]"), num("X_ref_exp_out [W]")

        # Compressor work spent at a frosting outdoor coil (``_defrost_work``).
        X_defrost_work = np.float64(0.0)
        if all(key in row for key in _DEFROST_WORK_COLUMNS) and num("frost_capacity_factor [-]") < 1.0:
            gas_work = num("m_dot_ref [kg/s]") * (num("h_ref_cmp_out [J/kg]") - num("h_ref_cmp_in [J/kg]"))
            X_defrost_work = num("E_cmp [W]") - num("Q_cmp_loss [W]") - gas_work

        # ── 6a. Compressor ──
        row["X_in_cmp [W]"] = X_in_cmp = num("X_cmp [W]") + X_ref_cmp_in
        row["X_out_cmp [W]"] = X_out_cmp = X_ref_cmp_out + X_defrost_work
        row["Xc_cmp [W]"] = Xc_cmp = X_in_cmp - X_out_cmp

        # ── 6b. Expansion valve ──
        row["X_in_exp [W]"] = X_ref_exp_in
        row["X_out_exp [W]"] = X_ref_exp_out
        row["Xc_exp [W]"] = Xc_exp = X_ref_exp_in - X_ref_exp_out

        # ── 6c / 6d. Indoor and outdoor unit HX (a mode that is neither leaves zeros) ──
        X_in_iu = X_out_iu = X_in_ou = X_out_ou = np.float64(0.0)
        if heating:
            X_in_iu, X_out_iu = X_ref_cmp_out + X_a_iu_in, X_ref_exp_in + X_a_iu_mid
            X_in_ou, X_out_ou = X_ref_exp_out + X_a_ou_in + X_defrost_work, X_ref_cmp_in + X_a_ou_mid
        elif cooling:
            X_in_iu, X_out_iu = X_ref_exp_out + X_a_iu_in, X_ref_cmp_in + X_a_iu_mid
            X_in_ou, X_out_ou = X_ref_cmp_out + X_a_ou_in, X_ref_exp_in + X_a_ou_mid
        row["X_in_iu_hx [W]"], row["X_out_iu_hx [W]"] = X_in_iu, X_out_iu
        row["Xc_iu_hx [W]"] = Xc_iu_hx = X_in_iu - X_out_iu
        row["X_in_ou_hx [W]"], row["X_out_ou_hx [W]"] = X_in_ou, X_out_ou
        row["Xc_ou_hx [W]"] = Xc_ou_hx = X_in_ou - X_out_ou

        # ── 6e / 6f. Outdoor and indoor fan ──
        X_in_ou_fan = filled("X_ou_fan [W]") + X_a_ou_mid
        row["X_in_ou_fan [W]"], row["X_out_ou_fan [W]"] = X_in_ou_fan, X_a_ou_out
        row["Xc_ou_fan [W]"] = Xc_ou_fan = X_in_ou_fan - X_a_ou_out
        X_in_iu_fan = filled("X_iu_fan [W]") + X_a_iu_mid
        row["X_in_iu_fan [W]"], row["X_out_iu_fan [W]"] = X_in_iu_fan, X_a_iu_out
        row["Xc_iu_fan [W]"] = Xc_iu_fan = X_in_iu_fan - X_a_iu_out

        # ── 7. Exergy efficiency of each component ──────
        row["X_eff_cmp [-]"] = 1 - divided(Xc_cmp, X_in_cmp)
        row["X_eff_exp [-]"] = 1 - divided(Xc_exp, X_ref_exp_in)
        row["X_eff_iu_hx [-]"] = 1 - divided(Xc_iu_hx, X_in_iu)
        row["X_eff_ou_hx [-]"] = 1 - divided(Xc_ou_hx, X_in_ou)
        row["X_eff_ou_fan [-]"] = 1 - divided(Xc_ou_fan, X_in_ou_fan)
        row["X_eff_iu_fan [-]"] = 1 - divided(Xc_iu_fan, X_in_iu_fan)

        # ── 8. A coil that removes water: no indoor-coil balance (see ``postprocess_exergy``) ──
        if "Q_iu_latent [W]" in row and num("Q_iu_latent [W]") > 0:
            for key in _NO_MOIST_AIR_BALANCE:
                row[key] = np.float64(np.nan)

    return {key: _boxed(value) for key, value in row.items()}


def space_exergy(
    df: pd.DataFrame,
    *,
    ref: str,
    air_heat_capacity_rate: Callable[[pd.Series, pd.Series], pd.Series],
) -> pd.DataFrame:
    """Return a copy with the air-to-air balances, preserving rows without refrigerant states."""
    from .enex_functions import (
        calc_exergy_flow,
        calc_refrigerant_exergy,
        convert_electricity_to_exergy,
    )

    df = df.copy()

    # Guard: if T0 [°C] is missing (very defensive), skip
    if "T0 [°C]" not in df.columns:
        return df

    T0_K = cu.C2K(df["T0 [°C]"])

    # ── 1. Refrigerant exergy ────────────────────────
    if "h_ref_cmp_in [J/kg]" in df.columns:
        df = calc_refrigerant_exergy(df, ref, T0_K)
    else:
        return df  # OFF-only DataFrame, skip exergy

    # ── 2. Electricity = exergy ─────────────────────
    df = convert_electricity_to_exergy(df)
    # Add indoor fan exergy (electricity = exergy)
    if "E_iu_fan [W]" in df.columns:
        df["X_iu_fan [W]"] = df["E_iu_fan [W]"]

    # ── 3. Air exergy (outdoor unit) ────────────────
    if "dV_ou_a [m3/s]" in df.columns and "T_ou_a_in [°C]" in df.columns:
        # Same air mass as the cycle solve: density at the coil inlet.
        G_a_ou = air_heat_capacity_rate(df["dV_ou_a [m3/s]"].fillna(0), df["T_ou_a_in [°C]"])
        Tin_ou = cu.C2K(df["T_ou_a_in [°C]"])
        Tmid_ou = cu.C2K(df["T_ou_a_mid [°C]"])
        Tout_ou = cu.C2K(df["T_ou_a_out [°C]"]) if "T_ou_a_out [°C]" in df.columns else Tin_ou
        df["X_a_ou_in [W]"] = calc_exergy_flow(G_a_ou, Tin_ou, T0_K)
        df["X_a_ou_out [W]"] = calc_exergy_flow(G_a_ou, Tout_ou, T0_K)
        df["X_a_ou_mid [W]"] = calc_exergy_flow(G_a_ou, Tmid_ou, T0_K)

    # ── 3b. Air exergy (indoor unit) ────────────────
    if "dV_iu_a [m3/s]" in df.columns and "T_iu_a_in [°C]" in df.columns:
        G_a_iu = air_heat_capacity_rate(df["dV_iu_a [m3/s]"].fillna(0), df["T_iu_a_in [°C]"])
        Tin_iu = cu.C2K(df["T_iu_a_in [°C]"])
        Tmid_iu = cu.C2K(df["T_iu_a_mid [°C]"])
        Tout_iu = cu.C2K(df["T_iu_a_out [°C]"]) if "T_iu_a_out [°C]" in df.columns else Tin_iu
        df["X_a_iu_in [W]"] = calc_exergy_flow(G_a_iu, Tin_iu, T0_K)
        df["X_a_iu_out [W]"] = calc_exergy_flow(G_a_iu, Tout_iu, T0_K)
        df["X_a_iu_mid [W]"] = calc_exergy_flow(G_a_iu, Tmid_iu, T0_K)

    # ── 4. HX Carnot exergy (mode-aware IU/OU) ─────
    # calc_ref_state always uses mode="heating" internally:
    #   cmp_out → condenser inlet (high-pressure superheated)
    #   exp_in  → condenser outlet (high-pressure subcooled)
    #   exp_out → evaporator inlet (low-pressure two-phase)
    #   cmp_in  → evaporator outlet (low-pressure superheated)
    #
    # Mapping to physical units:
    #   Heating: IU = condenser, OU = evaporator
    #   Cooling: IU = evaporator, OU = condenser
    # The Carnot factor for each location uses the saturation temperature of
    # the refrigerant role it plays in the current mode. Output exergy is
    # labelled by location (X_ref_iu/X_ref_ou); the refrigerant-state
    # saturation keys remain cond/evap (refrigerant-intrinsic).
    # The condenser's factor uses the temperature the cycle condenses at,
    # the bubble point ``T_ref_cond_sat_l`` -- the value
    # ``T_ref_cond_sat_v`` repeated before it reported a zeotrope's dew point.
    if {"T_ref_cond_sat_l [°C]", "T_ref_evap_sat [°C]", "mode"} <= set(df.columns):
        is_heating = df["mode"] == "heating"
        T_iu_sat_K = cu.C2K(df["T_ref_cond_sat_l [°C]"].where(is_heating, df["T_ref_evap_sat [°C]"]))
        T_ou_sat_K = cu.C2K(df["T_ref_evap_sat [°C]"].where(is_heating, df["T_ref_cond_sat_l [°C]"]))
        df["X_ref_iu [W]"] = df["Q_ref_iu [W]"] * (1 - T0_K / T_iu_sat_K)
        df["X_ref_ou [W]"] = df["Q_ref_ou [W]"] * (1 - T0_K / T_ou_sat_K)

    # ── 5. Total exergy input ───────────────────────
    X_tot = df["E_cmp [W]"] + df["E_ou_fan [W]"].fillna(0) + df["E_iu_fan [W]"].fillna(0)
    df["X_tot [W]"] = X_tot

    # ── 6. Component exergy destruction (IU/OU naming) ──
    # Air exergy helper Series
    X_a_ou_in = df.get("X_a_ou_in [W]", pd.Series(0.0, index=df.index)).fillna(0)
    X_a_ou_mid = df.get("X_a_ou_mid [W]", pd.Series(0.0, index=df.index)).fillna(0)
    X_a_ou_out = df.get("X_a_ou_out [W]", pd.Series(0.0, index=df.index)).fillna(0)
    X_a_iu_in = df.get("X_a_iu_in [W]", pd.Series(0.0, index=df.index)).fillna(0)
    X_a_iu_mid = df.get("X_a_iu_mid [W]", pd.Series(0.0, index=df.index)).fillna(0)
    X_a_iu_out = df.get("X_a_iu_out [W]", pd.Series(0.0, index=df.index)).fillna(0)

    # The service, the electricity bought and what nature gives: the outdoor air is the dead state.
    df["X_serv_net [W]"] = X_a_iu_out - X_a_iu_in
    df["X_grid_fuel [W]"] = X_tot
    df["X_natural_in [W]"] = 0.0

    if "X_cmp [W]" not in df.columns:
        return df

    # Mode masks
    is_heating = df["mode"] == "heating"
    is_cooling = df["mode"] == "cooling"

    # Compressor work spent at a frosting outdoor coil: out of the compressor, into the coil.
    X_defrost_work = _defrost_work(df)

    # ── 6a. Compressor (X_in, Xc, X_out) ──
    df["X_in_cmp [W]"] = df["X_cmp [W]"] + df["X_ref_cmp_in [W]"]
    df["X_out_cmp [W]"] = df["X_ref_cmp_out [W]"] + X_defrost_work
    df["Xc_cmp [W]"] = df["X_in_cmp [W]"] - df["X_out_cmp [W]"]

    # ── 6b. Expansion valve (X_in, Xc, X_out) ──
    df["X_in_exp [W]"] = df["X_ref_exp_in [W]"]
    df["X_out_exp [W]"] = df["X_ref_exp_out [W]"]
    df["Xc_exp [W]"] = df["X_in_exp [W]"] - df["X_out_exp [W]"]

    # ── 6c. Indoor Unit HX (mode-aware: X_in, Xc, X_out) ──
    # Heating: IU = condenser → ref enters from cmp_out, exits to exp_in
    # Cooling: IU = evaporator → ref enters from exp_out, exits to cmp_in
    X_in_iu_hx = pd.Series(0.0, index=df.index)
    X_out_iu_hx = pd.Series(0.0, index=df.index)
    X_in_iu_hx[is_heating] = df.loc[is_heating, "X_ref_cmp_out [W]"] + X_a_iu_in[is_heating]
    X_out_iu_hx[is_heating] = df.loc[is_heating, "X_ref_exp_in [W]"] + X_a_iu_mid[is_heating]
    X_in_iu_hx[is_cooling] = df.loc[is_cooling, "X_ref_exp_out [W]"] + X_a_iu_in[is_cooling]
    X_out_iu_hx[is_cooling] = df.loc[is_cooling, "X_ref_cmp_in [W]"] + X_a_iu_mid[is_cooling]
    df["X_in_iu_hx [W]"] = X_in_iu_hx
    df["X_out_iu_hx [W]"] = X_out_iu_hx
    df["Xc_iu_hx [W]"] = X_in_iu_hx - X_out_iu_hx

    # ── 6d. Outdoor Unit HX (mode-aware: X_in, Xc, X_out) ──
    # Heating: OU = evaporator → ref enters from exp_out, exits to cmp_in
    # Cooling: OU = condenser → ref enters from cmp_out, exits to exp_in
    X_in_ou_hx = pd.Series(0.0, index=df.index)
    X_out_ou_hx = pd.Series(0.0, index=df.index)
    X_in_ou_hx[is_heating] = (
        df.loc[is_heating, "X_ref_exp_out [W]"] + X_a_ou_in[is_heating] + X_defrost_work[is_heating]
    )
    X_out_ou_hx[is_heating] = df.loc[is_heating, "X_ref_cmp_in [W]"] + X_a_ou_mid[is_heating]
    X_in_ou_hx[is_cooling] = df.loc[is_cooling, "X_ref_cmp_out [W]"] + X_a_ou_in[is_cooling]
    X_out_ou_hx[is_cooling] = df.loc[is_cooling, "X_ref_exp_in [W]"] + X_a_ou_mid[is_cooling]
    df["X_in_ou_hx [W]"] = X_in_ou_hx
    df["X_out_ou_hx [W]"] = X_out_ou_hx
    df["Xc_ou_hx [W]"] = X_in_ou_hx - X_out_ou_hx

    # ── 6e. Outdoor fan (X_in, Xc, X_out) ──
    df["X_in_ou_fan [W]"] = df["X_ou_fan [W]"].fillna(0) + X_a_ou_mid
    df["X_out_ou_fan [W]"] = X_a_ou_out
    df["Xc_ou_fan [W]"] = df["X_in_ou_fan [W]"] - df["X_out_ou_fan [W]"]

    # ── 6f. Indoor fan (X_in, Xc, X_out) ──
    df["X_in_iu_fan [W]"] = df["X_iu_fan [W]"].fillna(0) + X_a_iu_mid
    df["X_out_iu_fan [W]"] = X_a_iu_out
    df["Xc_iu_fan [W]"] = df["X_in_iu_fan [W]"] - df["X_out_iu_fan [W]"]

    # ── 7. Exergy efficiency of each component ──────
    # Compressor exergetic efficiency
    df["X_eff_cmp [-]"] = 1 - df["Xc_cmp [W]"] / df["X_in_cmp [W]"].replace(0, np.nan)

    # Expansion valve exergetic efficiency
    df["X_eff_exp [-]"] = 1 - df["Xc_exp [W]"] / df["X_in_exp [W]"].replace(0, np.nan)

    # Indoor unit HX exergetic efficiency
    df["X_eff_iu_hx [-]"] = 1 - df["Xc_iu_hx [W]"] / df["X_in_iu_hx [W]"].replace(0, np.nan)

    # Outdoor unit HX exergetic efficiency
    df["X_eff_ou_hx [-]"] = 1 - df["Xc_ou_hx [W]"] / df["X_in_ou_hx [W]"].replace(0, np.nan)

    # Outdoor fan exergetic efficiency
    df["X_eff_ou_fan [-]"] = 1 - df["Xc_ou_fan [W]"] / df["X_in_ou_fan [W]"].replace(0, np.nan)

    # Indoor fan exergetic efficiency
    df["X_eff_iu_fan [-]"] = 1 - df["Xc_iu_fan [W]"] / df["X_in_iu_fan [W]"].replace(0, np.nan)

    # ── 8. A coil that removes water: no indoor-coil balance ──
    if "Q_iu_latent [W]" in df.columns:
        removes_water = df["Q_iu_latent [W]"] > 0
        if removes_water.any():
            df.loc[removes_water, list(_NO_MOIST_AIR_BALANCE)] = np.nan

    return df


def boiler_exergy(
    df: pd.DataFrame,
    *,
    ref: str,
    C_tank: float,
    air_heat_capacity_rate: Callable[[pd.Series, pd.Series], pd.Series],
    mixed_water_exergy: Callable[[pd.DataFrame, pd.Series], pd.Series],
    subsystem_exergy: "Callable[[pd.DataFrame, pd.Series], SubsystemExergy | None] | None" = None,
) -> pd.DataFrame:
    """Append boiler balances to a copy using full tank capacity [J/K].

    *subsystem_exergy* adds the columns of the subsystems' ``calc_exergy()`` to the copy and returns the sum of
    their terms (:func:`tmhp._subsystem_coupling.subsystem_exergy`), which joins the system input and the tank
    balance.
    """
    from .thermodynamics import (
        calc_exergy_flow,
        calc_refrigerant_exergy,
        convert_electricity_to_exergy,
    )

    df = df.copy()
    T0_K = cu.C2K(df["T0 [°C]"])
    T_tank_K = cu.C2K(df["T_tank_w [°C]"])

    # ── 1. Refrigerant exergy (uses pre-computed h/s from calc_ref_state)
    df = calc_refrigerant_exergy(df, ref, T0_K)

    # ── 2. Electricity = exergy ────────────────────────
    df = convert_electricity_to_exergy(df)

    # ── 3. Air exergy (outdoor unit) ───────────────────
    if "dV_ou_a [m3/s]" in df.columns and "T_ou_a_in [°C]" in df.columns:
        # Same air mass as the cycle solve: density at the coil inlet.
        G_a = air_heat_capacity_rate(df["dV_ou_a [m3/s]"], df["T_ou_a_in [°C]"])
        Tin = cu.C2K(df["T_ou_a_in [°C]"])
        Tmid = cu.C2K(df["T_ou_a_mid [°C]"])
        Tout = cu.C2K(df["T_ou_a_out [°C]"]) if "T_ou_a_out [°C]" in df.columns else Tin
        df["X_a_ou_in [W]"] = calc_exergy_flow(G_a, Tin, T0_K)
        df["X_a_ou_out [W]"] = calc_exergy_flow(G_a, Tout, T0_K)
        df["X_a_ou_mid [W]"] = calc_exergy_flow(G_a, Tmid, T0_K)

    # ── 4. HX exergy (Carnot form) ─────────────────────
    Q_ref_tank = df["Q_ref_tank [W]"].fillna(0)
    Q_ref_ou = df["Q_ref_ou [W]"].fillna(0)
    df["X_ref_tank [W]"] = np.where(
        Q_ref_tank > 0,
        # Condenser heat at the bubble-point condensing temperature: the value
        # T_ref_cond_sat_v repeated before it reported a zeotrope's dew point.
        Q_ref_tank * (1 - T0_K / cu.C2K(df["T_ref_cond_sat_l [°C]"])),
        0.0,
    )
    df["X_ref_ou [W]"] = np.where(
        Q_ref_ou > 0,
        Q_ref_ou * (1 - T0_K / cu.C2K(df["T_ref_evap_sat [°C]"])),
        0.0,
    )

    # ── 5. Water exergy (inlet / outlet) ───────────────
    df["X_tank_w_in [W]"] = calc_exergy_flow(
        c_w * rho_w * df["dV_tank_w_in [m3/s]"].fillna(0),
        cu.C2K(df["T_tank_w_in [°C]"]),
        T0_K,
    )
    df["X_tank_w_out [W]"] = calc_exergy_flow(
        c_w * rho_w * df["dV_tank_w_out [m3/s]"].fillna(0),
        cu.C2K(df["T_tank_w [°C]"]),
        T0_K,
    )
    # 0 on a step without a draw (its T_mix_w_out is NaN), as the other water streams.
    df["X_mix_w_out [W]"] = mixed_water_exergy(df, T0_K)
    df["X_mix_sup_w_in [W]"] = calc_exergy_flow(
        c_w * rho_w * df["dV_mix_sup_w_in [m3/s]"].fillna(0),
        cu.C2K(df["T_sup_w [°C]"]),
        T0_K,
    )
    add_hot_water_service(df, T0_K)

    # ── 6. Heat loss exergy ────────────────────────────
    df["X_tank_loss [W]"] = df["Q_tank_loss [W]"] * (1 - T0_K / T_tank_K)

    # ── 7. Tank stored exergy ──────────────────────────
    df["Xst_tank [W]"] = tank_exergy_storage_rate(df, C_tank, T0_K)

    # ── 8. Subsystem exergy (calc_exergy of the Subsystem protocol) ──
    sub_exergy = subsystem_exergy(df, T0_K) if subsystem_exergy is not None else None

    # ── 9. Total exergy input (system-level) ──────────
    X_tot = df["E_cmp [W]"] + df["E_ou_fan [W]"]
    if "X_uv [W]" in df.columns:
        X_tot = X_tot + df["X_uv [W]"].fillna(0)
    if sub_exergy is not None:
        X_tot = X_tot + sub_exergy.X_tot_add
    df["X_tot [W]"] = X_tot
    df["X_grid_fuel [W]"] = X_tot
    # The outdoor air is the dead state and gives no exergy.
    df["X_natural_in [W]"] = 0.0
    if sub_exergy is not None:
        df["X_natural_in [W]"] = df["X_natural_in [W]"] + sub_exergy.X_natural_add

    # ── 10. Component exergy destruction ───────────────
    # Xc = ΣX_in − ΣX_out ≥ 0 (2nd law)
    # Compressor work spent at a frosting outdoor coil: out of the compressor, into the coil.
    X_defrost_work = _defrost_work(df)
    df["Xc_cmp [W]"] = df["X_cmp [W]"] + df["X_ref_cmp_in [W]"] - (df["X_ref_cmp_out [W]"] + X_defrost_work)
    ref_tank_active = Q_ref_tank > 0
    df["Xc_ref_tank [W]"] = np.where(
        ref_tank_active,
        df["X_ref_cmp_out [W]"] - df["X_ref_exp_in [W]"] - df["X_ref_tank [W]"],
        0.0,
    )
    df["Xc_exp [W]"] = df["X_ref_exp_in [W]"] - df["X_ref_exp_out [W]"]
    df["Xc_ou_hx [W]"] = (df["X_ref_exp_out [W]"] + df["X_a_ou_in [W]"] + X_defrost_work) - (
        df["X_ref_cmp_in [W]"] + df["X_a_ou_mid [W]"]
    )
    df["Xc_ou_fan [W]"] = df["X_ou_fan [W]"] + df["X_a_ou_mid [W]"] - df["X_a_ou_out [W]"]
    df["Xc_mix [W]"] = df["X_tank_w_out [W]"] + df["X_mix_sup_w_in [W]"] - df["X_mix_w_out [W]"]

    # 10g. Storage tank
    X_in_tank = df["X_ref_tank [W]"].fillna(0) + df["X_tank_w_in [W]"].fillna(0)
    if "X_uv [W]" in df.columns:
        X_in_tank = X_in_tank + df["X_uv [W]"].fillna(0)
    if sub_exergy is not None:
        X_in_tank = X_in_tank + sub_exergy.X_in_tank_add

    X_out_tank = df["Xst_tank [W]"]  # X_tank_loss is intentionally excluded here: it is treated as
    # part of the tank's exergy consumption rather than an outflow.
    if "X_tank_w_out [W]" in df.columns:
        X_out_tank = X_out_tank + df["X_tank_w_out [W]"].fillna(0)
    if sub_exergy is not None:
        X_out_tank = X_out_tank + sub_exergy.X_out_tank_add

    df["Xc_tank [W]"] = X_in_tank - X_out_tank

    # ── 11. Exergy efficiency of each component ────────
    # Exergy given to the tank per compressor electricity: a ratio, not an efficiency.
    df["X_ratio_ref_to_tank [-]"] = df["X_ref_tank [W]"] / df["X_cmp [W]"].replace(0, np.nan)

    df["X_eff_tank [-]"] = 1 - df["Xc_tank [W]"] / X_in_tank.replace(0, np.nan)

    X_in_mix = df["X_tank_w_out [W]"].fillna(0) + df["X_mix_sup_w_in [W]"].fillna(0)
    df["X_eff_mix [-]"] = 1 - df["Xc_mix [W]"] / X_in_mix.replace(0, np.nan)

    X_in_cmp = df["X_cmp [W]"] + df["X_ref_cmp_in [W]"]
    df["X_eff_cmp [-]"] = 1 - df["Xc_cmp [W]"] / X_in_cmp.replace(0, np.nan)

    df["X_eff_ref_tank [-]"] = 1 - df["Xc_ref_tank [W]"] / df["X_ref_cmp_out [W]"].replace(0, np.nan)

    df["X_eff_exp [-]"] = 1 - df["Xc_exp [W]"] / df["X_ref_exp_in [W]"].replace(0, np.nan)

    a_ou_in = df["X_a_ou_in [W]"].fillna(0) if "X_a_ou_in [W]" in df.columns else 0.0
    X_in_ref_ou = df["X_ref_exp_out [W]"] + a_ou_in + X_defrost_work
    df["X_eff_ou_hx [-]"] = 1 - df["Xc_ou_hx [W]"] / X_in_ref_ou.replace(0, np.nan)

    a_ou_mid = df["X_a_ou_mid [W]"].fillna(0) if "X_a_ou_mid [W]" in df.columns else 0.0
    X_in_ou_fan = df["X_ou_fan [W]"] + a_ou_mid
    df["X_eff_ou_fan [-]"] = 1 - df["Xc_ou_fan [W]"] / X_in_ou_fan.replace(0, np.nan)

    return df
