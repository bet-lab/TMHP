"""The LG KSSJB481A unit and catalogue exactly as the manuscript benchmark runs them (#255).

Source of the setup: betlab-papers/ashp-enex-analysis
``analysis/code/run_ashp_benchmark.py`` (commit 0641b75), which produced the
baseline table of issue #255. The constants and the scoring rules are copied
here, not imported, so that this study does not depend on a checkout of the
manuscript repository; only the extracted catalogue CSV is read from there.
The CSV is not in this repository: ``$LG_KSSJB481A_CATALOG`` names it.

Scoring (as the benchmark and the parity harness):

* the catalogue total capacity is requested as the indoor-coil duty
  (positive = cooling) at the catalogue outdoor dry bulb and indoor dry bulb;
* model COP = ``cop_sys``, model PI = ``E_tot`` (compressor + both fans),
  the catalogue's boundary (PI = compressor + indoor fan + outdoor fan, net capacity);
* a point delivered at < 99 % of the request (``capacity_short``) or below the
  model's smallest continuous duty (the unit off, ``compressor_min_speed``) is
  not scored.

Heating requests carry the outdoor RH from the catalogue dry and wet bulb.

The indoor coil in cooling is a choice of the call. ``run_point(...)`` runs the
dry coil (``RH_room=0``: the requested total capacity is all sensible heat), as
the benchmark did; ``run_point(..., wet_coil=True)`` passes the room RH from the
catalogue indoor dry and wet bulb (``RH_in``), so the coil removes latent heat
and the requested total capacity is sensible plus latent. The library's default
room humidity enters neither. Heating is unchanged.
"""

from __future__ import annotations

import math
import os
from pathlib import Path

import pandas as pd
from CoolProp.HumidAirProp import HAPropsSI

from tmhp import AirSourceHeatPump

KBTUH_TO_W = 293.07107
CFM_TO_M3S = 4.71947443e-4

UNIT = "LG KSSJB481A (KUSXB481A + KNSJB481A)"
#: Equipment specification (LG Engineering Manual pp. 18-19), as the manuscript benchmark.
EQUIPMENT_SPEC = dict(
    ref="R32",
    hp_capacity=46.5 * KBTUH_TO_W,  # nameplate = rated cooling 46,500 Btu/h
    dV_iu_fan_a_rated=1765.0 * CFM_TO_M3S,  # indoor High 1,765 CFM
    dV_ou_fan_a_rated=2 * 1942.0 * CFM_TO_M3S,  # outdoor 2 x 1,942 CFM
    # Lowest compressor frequency 10 Hz (LG EM_SZ_MidStaticDucted_R32 p.10, 48k:
    # 10-120 Hz cooling, 10-135 Hz heating), read as 10 rev/s. The 168 rated
    # points run at 44-77 rev/s, so their results equal those at the library
    # default 15 rev/s (checked: max relative COP change 5e-15).
    rps_min=10.0,
    # V_cmp_ref not published (R1 scroll): TMHP estimate (41.06 cm3/rev).
)

CAPACITY_SHORT_TOL = 0.01
P_ATM = 101325.0


def outdoor_rh(t_db_c: float, t_wb_c: float) -> float:
    """RH from dry and wet bulb (ASHRAE HoF 2017 ch. 1 eqs. 33, 35), as the benchmark."""
    t, tw = t_db_c, t_wb_c
    ws = float(HAPropsSI("W", "T", tw + 273.15, "P", P_ATM, "R", 1.0))
    if tw >= 0.0:
        w = ((2501.0 - 2.326 * tw) * ws - 1.006 * (t - tw)) / (2501.0 + 1.86 * t - 4.186 * tw)
    else:
        w = ((2830.0 - 0.24 * tw) * ws - 1.006 * (t - tw)) / (2830.0 + 1.86 * t - 2.1 * tw)
    return float(min(1.0, HAPropsSI("R", "T", t + 273.15, "P", P_ATM, "W", max(w, 1e-6))))


def catalogue_csv() -> Path:
    """The catalogue CSV named by ``$LG_KSSJB481A_CATALOG``; ``FileNotFoundError`` when it is unset."""
    path = os.environ.get("LG_KSSJB481A_CATALOG")
    if not path:
        raise FileNotFoundError(
            "set LG_KSSJB481A_CATALOG to the path of lg_kssjb481a_catalog.csv, the catalogue extracted in "
            "betlab-papers/ashp-enex-analysis (analysis/references/); it is not in this repository."
        )
    return Path(path)


def load_catalogue(table: str = "rated") -> pd.DataFrame:
    """Rated (or maximum) rows inside the outdoor operating range, in the benchmark's order."""
    cat = pd.read_csv(catalogue_csv())
    cat = cat[cat["in_operating_range"] & (cat["table"] == table)].reset_index(drop=True)
    cat["COP_cat"] = cat["TC_kW"] / cat["PI_kW"]
    cat["RH_out"] = [
        math.nan if m == "cooling" else outdoor_rh(db, wb)
        for m, db, wb in zip(cat["mode"], cat["T_out_DB_C"], cat["T_out_WB_C"], strict=True)
    ]
    # Room RH of the cooling rows from the indoor dry and wet bulb (wet indoor coil only).
    cat["RH_in"] = [
        outdoor_rh(db, wb) if m == "cooling" else math.nan
        for m, db, wb in zip(cat["mode"], cat["T_in_DB_C"], cat["T_in_WB_C"], strict=True)
    ]
    # Split on the published degF value: 70 degF itself belongs to ">= 21.1 degC" (66 / 78 points, #255).
    cat["segment"] = [
        "heating" if m == "heating" else ("cooling_low" if t_f < 70.0 else "cooling_high")
        for m, t_f in zip(cat["mode"], cat["T_out_DB_F"], strict=True)
    ]
    return cat


def build_model(efficiencies: dict | None = None, **overrides) -> AirSourceHeatPump:
    """The benchmark's model; ``efficiencies`` / ``overrides`` go to the constructor."""
    kwargs = dict(EQUIPMENT_SPEC)
    kwargs.update(efficiencies or {})
    kwargs.update(overrides)
    return AirSourceHeatPump(**kwargs)


def _num(res: dict, key: str) -> float:
    try:
        return float(res.get(key, math.nan))
    except (TypeError, ValueError):
        return math.nan


def run_point(
    hp: AirSourceHeatPump, row: pd.Series, T0_floor_cooling: float | None = None, wet_coil: bool = False
) -> dict:
    """One catalogue point (the benchmark's ``run_point`` without the max-capacity probe).

    ``T0_floor_cooling``: analysis-only emulation of head-pressure control in
    cooling -- the cycle is solved as if the outdoor air were at
    ``max(T0, T0_floor_cooling)`` (the condenser is held where it would be at
    that outdoor temperature). Not a library feature.

    ``wet_coil``: in cooling, pass ``RH_room`` = the catalogue indoor RH
    (``RH_in``), so the indoor coil is wet where it is below the room dew point;
    without it ``RH_room=0``, the dry coil.
    """
    cooling = row["mode"] == "cooling"
    requested_w = row["TC_kW"] * 1000.0
    T0 = float(row["T_out_DB_C"])
    if cooling and T0_floor_cooling is not None:
        T0 = max(T0, T0_floor_cooling)
    kwargs = dict(Q_r_iu=requested_w if cooling else -requested_w, T0=T0, T_a_room=row["T_in_DB_C"], return_dict=True)
    if not cooling:
        kwargs["RH_out"] = row["RH_out"]
    else:
        kwargs["RH_room"] = float(row["RH_in"]) if wet_coil else 0.0
    try:
        res = hp.analyze_steady(**kwargs)
    except Exception as exc:  # noqa: BLE001 - a candidate that cannot solve is a failed point
        return {"failure_reason": f"exception:{type(exc).__name__}", "scored": False}
    delivered_w = abs(_num(res, "Q_ref_iu [W]"))
    failure = res.get("failure_reason", "none") or "none"
    if failure == "none" and math.isfinite(delivered_w) and delivered_w < requested_w * (1 - CAPACITY_SHORT_TOL):
        failure = "capacity_short"
    cop = _num(res, "cop_sys [-]")
    scored = failure == "none" and math.isfinite(cop) and cop > 0
    p_cond, p_evap = _num(res, "P_ref_cond_sat_v [Pa]"), _num(res, "P_ref_evap_sat [Pa]")
    return {
        "cop": cop if scored else math.nan,
        "pi_kW": _num(res, "E_tot [W]") / 1000.0 if scored else math.nan,
        "capacity_kW": delivered_w / 1000.0,
        "E_cmp_kW": _num(res, "E_cmp [W]") / 1000.0,
        "E_ou_fan_kW": _num(res, "E_ou_fan [W]") / 1000.0,
        "E_iu_fan_kW": _num(res, "E_iu_fan [W]") / 1000.0,
        "rps": _num(res, "cmp_rpm [rpm]") / 60.0,
        "pr": p_cond / p_evap if p_evap > 0 else math.nan,
        "pr_cmp": _num(res, "pr_cmp [-]"),
        "T_evap_C": _num(res, "T_ref_evap_sat [°C]"),
        "T_cond_C": _num(res, "T_ref_cond_sat_v [°C]"),
        "T_dis_C": _num(res, "T_ref_cmp_out [°C]"),
        "eta_v": _num(res, "eta_v [-]"),
        "eta_ov": _num(res, "eta_ov [-]"),
        "f_loss": _num(res, "f_loss [-]"),
        "defrost_fraction": _num(res, "defrost_fraction [-]"),
        "SHR_iu": _num(res, "SHR_iu [-]"),
        "Q_iu_sensible_kW": _num(res, "Q_iu_sensible [W]") / 1000.0,
        "Q_iu_latent_kW": _num(res, "Q_iu_latent [W]") / 1000.0,
        "failure_reason": failure,
        "scored": scored,
    }
