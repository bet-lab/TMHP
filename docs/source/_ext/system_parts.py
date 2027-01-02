"""The parts of the five machines, and the part every result key belongs to.

The lookup of ``results/result-keys`` narrows the keys down by a part (:mod:`result_keys`). This module needs neither
Sphinx nor docutils: the tests import it as well.
"""

from __future__ import annotations

import re

#: The five models, each with its source and its demand.
FAMILIES = {
    "ASHP": ("air", "room"),
    "GSHP": ("ground", "room"),
    "ASHPB": ("air", "tank"),
    "GSHPB": ("ground", "tank"),
    "WSHPB": ("water", "tank"),
}

#: The parts of these models by the names the result-key lookup gives them, in the order heat reaches them.
PART_NAMES = {
    "machine": "Whole machine",
    "outdoor": "Outdoor unit",
    "boreholes": "Boreholes",
    "source-coil": "Submerged coil",
    "loop": "Loop and pump",
    "source-hx": "Source heat exchanger",
    "compressor": "Compressor",
    "expansion": "Expansion valve",
    "tank-hx": "Tank heat exchanger",
    "tank": "Tank",
    "draw": "Tap",
    "indoor": "Indoor unit",
    "room": "Room",
}

# Which part a result key belongs to, tried from the top. ``evaporator`` and ``condenser`` stand for the exchanger on
# the source or the demand side, whichever the mode makes it; ``source`` for what lies beyond the loop.
_KEYS: tuple[tuple[str, str], ...] = (
    ("array", r"E_pv_out|E_ctrl_out|E_dump|Q_l_ctrl"),
    ("battery", r"E_ess_\w+|SOC_ess|Q_l_ess"),
    ("inverter", r"E_pv_to_inv|E_inv_out|E_grid_import|Q_l_inv"),
    ("collector", r"\w*stc\w*|\w*solar\w*"),
    ("outdoor", r"\w*frost\w*|RH_out"),
    ("compressor", r"converged_rps|efficiency_extrapolated|discharge_control|pr_floor_active|cmp_rpm|n_star|pr_cmp"),
    ("compressor", r"eta_v|eta_ov|f_loss|m_dot_ref|dT_ref_superheat|\w*_cmp(_in|_out|_ref|_loss)?"),
    ("expansion", r"\w*_exp(_in|_out)?"),
    ("evaporator", r"[TPhs]_ref_evap_sat"),
    ("condenser", r"[TPhs]_ref_cond_sat_[lv]"),
    ("outdoor", r"ou_\w+|\w+_ou(_\w+)?"),
    ("indoor", r"iu_\w+|indoor_\w+|\w+_iu(_\w+)?"),
    ("room", r"T_a_room|RH_room|Q_room_sensible"),
    ("source-hx", r"\w*_bhe_hx|X_evap_in|Q_ref_(ground|water)|X_ref_(ground|water)|UA_ground\w*|source_hx_residual"),
    (
        "source-hx",
        r"hx_\w+|Q_HX_available|Q_ref_required|ground_approach|approach_\w+|ground_balance|Xc_(ground|water)",
    ),
    ("loop", r"\w+_pmp|\w+_bhe_f\w*|ground_flow\w*|candidate_ground_flow_ratio|pump_\w+|ground_pressure_drop\w*"),
    ("loop", r"flow_\w+"),
    ("source", r"Ts|T_bhe|T_bhe_wall|Q_bhe|R_b_eff|m_dot_borehole|ground_temperature_residual"),
    ("tank-hx", r"\w*ref_tank|\w*tank_hx\w*|C_w_tank|T_ref_cond_sat_l_peak|X_ratio_ref_to_tank"),
    ("draw", r"T_(sup|makeup)_w|X_feed_w|\w*_mix(_\w+)?|\w+_tank_w_(in|out)|Q_dhw_\w+"),
    ("tank", r"(T_tank_w(_top|_bottom|_geomean)?|tank_level)(_start)?|\w+_tank_loss|X\w*_tank|runtime_fraction"),
)


def reported_by(where: str) -> dict[str, str]:
    """The models that report a key, each with the methods: "sd", "s" for steady or "d" for dynamic results only.

    ``where`` is how the key tables write it, for example "ASHP; dynamic only: GSHP, ASHPB". "steady only" and
    "dynamic only" hold up to the next semicolon.
    """
    models: dict[str, str] = {}
    for statement in where.split(";"):
        methods = "s" if "steady only" in statement else "d" if "dynamic only" in statement else "sd"
        names = FAMILIES if "all models" in statement else re.findall(r"\b(?:ASHPB?|GSHPB?|WSHPB)\b", statement)
        models |= dict.fromkeys(names, methods)
    return models


def part_of_result(key: str, *, source: str, demand: str, heating: bool = True) -> str:
    """The part of a machine that ``key`` describes, or ``"machine"``.

    ``source`` is "air", "ground" or "water" and ``demand`` "tank" or "room", as in :data:`FAMILIES`.
    """
    name = key.partition(" [")[0]
    if name == "T0":
        return "outdoor" if source == "air" else "machine"
    near, far = ("outdoor" if source == "air" else "source-hx"), ("tank-hx" if demand == "tank" else "indoor")
    places = {
        "evaporator": near if heating else far,
        "condenser": far if heating else near,
        "source": "boreholes" if source == "ground" else "source-coil",
    }
    for part, pattern in _KEYS:
        # The sum of the two is the machine's, not the pump's.
        if re.fullmatch(pattern, name) and not name.endswith("_cmp_plus_pmp"):
            return places.get(part, part)
    return "machine"
