"""What sets each part of a machine, which result keys tell how it did, and how a drawing shows it.

The ``system-diagram`` directive (:mod:`system_diagram`) and the result-key dictionary read the same two things from
here: the short list a part's panel shows, and the part every result key belongs to. Only names stand here. What an
argument or a key means is quoted from its own documentation, and its value comes from the example the page runs, so
neither can fall behind the library. ``tests/test_docs_system_diagram.py`` checks that every name exists and that
every key has a part.

This module needs neither Sphinx nor docutils: the tests and the example generator import it as well.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

#: The drawings, written by ``npm run build`` in ``docs/drawings``.
DRAWINGS = Path(__file__).resolve().parents[1] / "_machines"


#: The five models, with the source and the demand of their drawings.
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


@dataclass(frozen=True)
class Part:
    """A part's panel: what it does, then names in the order a reader needs them.

    ``sets`` are constructor arguments, ``passes`` arguments of a call and ``reads`` result keys. A name is listed for
    the machines that have it, so one entry serves models that name the same thing differently.
    """

    what: str
    sets: tuple[str, ...] = ()
    passes: tuple[str, ...] = ()
    reads: tuple[str, ...] = ()


#: The panels by part. A name with ``-cooling`` replaces the part's entry while the machine cools, one with
#: ``-variant`` where the machine has a collector or a battery.
PARTS: dict[str, Part] = {
    "machine": Part(
        "The request, the electricity it takes and how the solve ended.",
        sets=("ref", "hp_capacity"),
        passes=("T_tank_w", "Q_r_iu", "T0", "T_a_room", "T_source", "Q_ref_tank"),
        reads=("cop_sys [-]", "E_tot [W]", "Q_ref_tank [W]", "Q_ref_iu [W]", "failure_reason", "capacity_clamped"),
    ),
    # What a variant adds is said by the table of the variants, in models/solar-and-battery.
    "machine-variant": Part(
        "",
        sets=("stc", "solar_router", "pv", "ess"),
        passes=("I_DN_schedule", "I_dH_schedule"),
        reads=("E_tot [W]", "Q_ref_tank [W]", "Q_solar_tank [W]", "Q_solar_ground [W]", "E_grid_import [W]"),
    ),
    "compressor": Part(
        "Raises the refrigerant to the condensing pressure. TMHP finds the speed that meets the request.",
        sets=("V_cmp_ref", "rps_min", "rps_max", "T_dis_max", "T_cond_max"),
        reads=(
            "E_cmp [W]",
            "Q_cmp_loss [W]",
            "cmp_rpm [rpm]",
            "pr_cmp [-]",
            "eta_ov [-]",
            "T_ref_cmp_in [°C]",
            "T_ref_cmp_out [°C]",
        ),
    ),
    "expansion": Part(
        "Drops the liquid back to the evaporating pressure. Its enthalpy stays the same.",
        sets=("dT_subcool",),
        reads=("T_ref_exp_in [°C]", "T_ref_exp_out [°C]", "m_dot_ref [kg/s]"),
    ),
    "outdoor": Part(
        "The evaporator: takes heat from the outdoor air, at the airflow that needs the least electricity.",
        sets=(
            "UA_ou_evap_rated",
            "UA_ou_rated",
            "dV_ou_fan_a_max",
            "dV_fan_a_max",
            "E_ou_fan_rated",
            "E_fan_rated",
            "dT_superheat",
            "defrost",
        ),
        passes=("T0", "RH_out"),
        reads=(
            "Q_ref_ou [W]",
            "E_ou_fan [W]",
            "dV_ou_a [m3/s]",
            "T_ou_a_out [°C]",
            "T_ref_evap_sat [°C]",
            "defrost_fraction [-]",
        ),
    ),
    "outdoor-cooling": Part(
        "The condenser: gives the heat to the outdoor air, at the airflow that needs the least electricity.",
        sets=("UA_ou_rated", "dV_ou_fan_a_max", "E_ou_fan_rated"),
        passes=("T0",),
        reads=("Q_ref_ou [W]", "E_ou_fan [W]", "dV_ou_a [m3/s]", "T_ou_a_out [°C]", "T_ref_cond_sat_l [°C]"),
    ),
    "loop": Part(
        "Carries the heat between the source and the heat pump. The pump's own heat goes into the liquid.",
        sets=("source_fluid", "ground_flow_control", "ground_flow_ref_lpm", "dV_b_f_lpm", "E_pmp"),
        passes=("T_source",),
        reads=("E_pmp [W]", "dV_bhe_f [m3/s]", "T_bhe_f_out [°C]", "T_bhe_f_in [°C]"),
    ),
    "source-hx": Part(
        "The evaporator: takes heat from the loop liquid.",
        sets=("UA_ground_evap_rated", "UA_ground", "UA_water", "dT_superheat"),
        reads=("Q_ref_ground [W]", "Q_ref_water [W]", "T_ref_evap_sat [°C]"),
    ),
    "source-hx-cooling": Part(
        "The condenser: gives the heat to the loop liquid.",
        sets=("UA_ground_rated",),
        reads=("Q_ref_ground [W]", "T_ref_cond_sat_l [°C]"),
    ),
    "boreholes": Part(
        "Exchange heat with the ground. In a run over time the borehole wall carries the effect of every earlier load.",
        sets=("N_1", "N_2", "H_b", "B", "Ts", "k_s"),
        passes=("T_bhe_wall",),
        reads=("Ts [°C]", "T_bhe [°C]", "Q_bhe [W]", "R_b_eff [mK/W]"),
    ),
    "source-coil": Part(
        "Takes heat from the water around it. That water keeps the temperature you give it.",
        sets=("Ts", "H_b", "R_b", "v_river"),
        passes=("T_source_w_schedule",),
        reads=("Ts [°C]", "Q_bhe [W]", "T_bhe_f [°C]"),
    ),
    "tank-hx": Part(
        "The condenser: heats the tank water a circulation pump sends through it.",
        sets=("UA_tank_hx", "dT_w_rated", "m_dot_w_rated"),
        passes=("Q_ref_tank",),
        reads=("Q_ref_tank [W]", "T_ref_cond_sat_l [°C]", "dT_ref_tank [K]"),
    ),
    "tank": Part(
        "Stores the heat. In a run over time a thermostat starts the compressor at the lower set point and stops it at "
        "the upper one.",
        sets=("T_tank_w_lower_bound", "T_tank_w_upper_bound", "r0", "H", "x_ins", "tank_model"),
        passes=("T_tank_w", "T_tank_w_init_C"),
        reads=("T_tank_w [°C]", "Q_tank_loss [W]", "runtime_fraction [-]"),
    ),
    "draw": Part(
        "Blends tank water with mains water to the delivery temperature. Mains water refills the tank.",
        sets=("T_mix_w_out", "T_sup_w", "T_tank_w_in", "tank_always_full"),
        passes=("dhw_usage_schedule",),
        reads=("Q_dhw_request [W]", "Q_dhw_unmet [W]", "dV_mix_w_out [m3/s]"),
    ),
    "indoor": Part(
        "The condenser: warms the room air the fan sends through it.",
        sets=("UA_iu_rated", "dV_iu_fan_a_max", "E_iu_fan_rated"),
        reads=("Q_ref_iu [W]", "E_iu_fan [W]", "dV_iu_a [m3/s]", "T_iu_a_out [°C]", "T_ref_cond_sat_l [°C]"),
    ),
    "indoor-cooling": Part(
        "The evaporator: cools the room air the fan sends through it, and dries it when the coil is below the dew point.",
        sets=("UA_iu_rated", "dV_iu_fan_a_max", "E_iu_fan_rated", "dT_superheat"),
        passes=("RH_room",),
        reads=(
            "Q_ref_iu [W]",
            "E_iu_fan [W]",
            "dV_iu_a [m3/s]",
            "T_iu_a_out [°C]",
            "T_ref_evap_sat [°C]",
            "SHR_iu [-]",
        ),
    ),
    "room": Part(
        "You give the load and the air temperature. TMHP does not simulate the building.",
        passes=("Q_r_iu", "T_a_room"),
        reads=("Q_unmet [W]", "Q_room_sensible [W]"),
    ),
    "collector": Part(
        "Turns sunshine into heat for the machine.",
        sets=("stc", "solar_router"),
        passes=("I_DN_schedule", "I_dH_schedule"),
        reads=("Q_solar_tank [W]", "Q_solar_ground [W]", "E_stc_pump [W]", "Q_sol_stc [W]", "Q_l_stc [W]"),
    ),
    "array": Part(
        "Turns sunshine into electricity. The controller discards what neither the machine nor the battery takes.",
        sets=("pv",),
        passes=("I_DN_schedule", "I_dH_schedule"),
        reads=("E_pv_out [W]", "E_ctrl_out [W]", "E_dump [W]"),
    ),
    "battery": Part(
        "Stores what the array has to spare and gives it back when the array falls short.",
        sets=("ess",),
        reads=("E_ess_chg [W]", "E_ess_dis [W]", "Q_l_ess [W]"),
    ),
    "inverter": Part(
        "Feeds the machine from the array and the battery. The grid supplies the rest.",
        reads=("E_pv_to_inv [W]", "E_inv_out [W]", "E_grid_import [W]"),
    ),
}

#: The part an argument on the drawing is written beside.
ARGUMENT_PARTS = {
    "T0": "outdoor",
    "T_source": "loop",
    "T_tank_w": "tank",
    "Q_ref_tank": "tank-hx",
    "Q_r_iu": "room",
    "T_a_room": "room",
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
    ("tank-hx", r"\w*ref_tank|\w*tank_hx\w*|C_w_tank|T_ref_cond_sat_l_peak"),
    ("draw", r"T_sup_w|\w*_mix(_\w+)?|\w+_tank_w_(in|out)|Q_dhw_\w+"),
    ("tank", r"T_tank_w(_top|_bottom)?|tank_level|\w+_tank_loss|X\w*_tank|runtime_fraction"),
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

    ``source`` is "air", "ground" or "water" and ``demand`` "tank" or "room", as in the examples.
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


def panel_of(part: str, *, heating: bool, variant: str) -> Part:
    """The entry of :data:`PARTS` for a part of a machine that heats or cools, plain or a variant."""
    if variant and part == "machine":
        return PARTS["machine-variant"]
    return PARTS[part] if heating else PARTS.get(f"{part}-cooling", PARTS[part])


def drawing_name(*, source: str, demand: str, heating: bool, variant: str) -> str:
    """The file in :data:`DRAWINGS`, without its suffix, that shows such a machine."""
    base = {
        ("air", "tank"): "ashpb",
        ("ground", "tank"): "gshpb",
        ("water", "tank"): "wshpb",
        ("air", "room"): "ashp",
        ("ground", "room"): "gshp",
    }[source, demand]
    if variant:
        return f"{base}-{variant.lower().replace('_', '-')}"
    return base if heating else f"{base}-cooling"


def drawn_parts(markup: str) -> list[tuple[str, str]]:
    """The key and the name of each part of a drawing, in the order heat reaches them."""
    return re.findall(r'<g data-badge="([^"]+)" data-name="([^"]+)"', markup)


def drawn_labels(markup: str) -> list[tuple[str, str]]:
    """The part and the name, an argument or a result key, of each label of a drawing."""
    return re.findall(r'data-of="([^"]+)" data-key="([^"]+)"', markup)


_RAISED = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")
_UNITS = {"-": "", "m3/s": "m³/s", "mK/W": "m·K/W"}
#: Decimals of a result by its unit; a result in another unit keeps three significant digits.
_DECIMALS = {"W": 0, "°C": 1, "K": 1, "rpm": 0, "-": 2, "kWh": 2}


def number(value: float, digits: int = 4) -> str:
    """``value`` to ``digits`` significant digits as the pages write numbers: 8,000, 0.62, 8.434 × 10⁻⁵."""
    if value and not 1e-3 <= abs(value) < 1e6:
        mantissa, exponent = f"{value:.{digits - 1}e}".split("e")
        text = f"{float(mantissa):g} × 10{str(int(exponent)).translate(_RAISED)}"
    else:
        text = f"{float(f'{value:.{digits}g}'):,}".removesuffix(".0")
    return text.replace("-", "−")


def quantity(value: float, unit: str, *, result: bool = True) -> str:
    """A value with its unit. A ``result`` is rounded by its unit, what a reader gives keeps its digits."""
    if result and unit in _DECIMALS:
        # Adding zero turns a negative zero into zero.
        text = f"{round(value, _DECIMALS[unit]) + 0.0:,.{_DECIMALS[unit]}f}".replace("-", "−")
    else:
        text = number(value, 3 if result else 4)
    return f"{text} {_UNITS.get(unit, unit)}".rstrip()


def unit_of(key: str) -> str:
    """The unit a result key carries in brackets, or an empty string."""
    match = re.search(r" \[(.+)\]$", key)
    return match[1] if match else ""


def phrase(text: str, limit: int = 72) -> str:
    """The first statement of a description, cut at a comma when it is longer than ``limit``.

    ``text`` is plain text with ``literals`` in double backquotes; none of them is cut.
    """
    text = re.sub(r"\s+", " ", text).strip()
    held: list[str] = []

    def hold(match: re.Match[str]) -> str:
        held.append(match[0])
        return f"\0{len(held) - 1}\0"

    text = re.sub(r"``[^`]+``", hold, text)

    def size(part: str) -> int:
        return len(re.sub(r"\0(\d+)\0", lambda m: held[int(m[1])].strip("`"), part))

    # A statement ends at a full stop that is not an initial's, a semicolon, a colon or a dash. Brackets hold an aside.
    text = re.split(r"(?<!\b[A-Z])\.(?= |$)|;|:(?= )| [—–] | -- ", text, maxsplit=1)[0]
    if size(text) > limit:
        text = re.sub(r" \([^()]*\)", "", text)
    while size(text) > limit and ", " in text:
        text = text.rpartition(", ")[0]
    if text.count("(") > text.count(")"):
        text = text.rpartition("(")[0]
    return re.sub(r"\0(\d+)\0", lambda m: held[int(m[1])], text).strip(" ,")


def described_arguments(docstring: str) -> dict[str, str]:
    """The arguments a method's or a class's ``Parameters`` section lists, each with its description."""
    match = re.search(r"^Parameters\n-{4,}\n(.*?)(?=^\S[^\n]*\n-{4,}$|\Z)", docstring, flags=re.M | re.S)
    if match is None:
        return {}
    entries = re.split(r"^(\w[\w, ]*) : [^\n]*\n", match[1], flags=re.M)
    return {
        name.strip(): re.sub(r"\s+", " ", text).strip()
        for names, text in zip(entries[1::2], entries[2::2], strict=True)
        for name in names.split(",")
    }
