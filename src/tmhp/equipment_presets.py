"""Named parameter presets for equipment models exposed by BES adapters."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

EquipmentPreset = Callable[..., dict[str, Any]]


def validated_rule_set(
    ref: str,
    hp_capacity: float,
    *,
    V_cmp_disp_cc: float,
    dV_fan_a_rated: float,
) -> dict[str, Any]:
    """Return the ASHPB rule set used by the paper validation benchmark.

    This is the Panasonic Aquarea nine-unit validation rule set. The
    compressor is the default maps (:mod:`tmhp.compressor_efficiency`), the
    same for all nine units (#274: the rule set's own efficiency formulas were
    removed; a unit is followed by calibrating scale factors, #189); capacity,
    compressor displacement, and rated fan flow carry the unit-specific
    scaling.

    ``ref`` is accepted as part of the common preset contract.  The working
    fluid itself remains a top-level model constructor argument.

    The rule set states its own conductances, sized for a condenser without
    circulating water (``UA_tank_hx = hp_capacity / 5`` working against the
    tank temperature, ``UA_ou_rated = 0.7 UA_tank_hx``), given as their
    rating-point LMTDs (``UA = hp_capacity / LMTD``, #311: 5 K and 5 / 0.7 K).
    It selects the no-flow form (``m_dot_w_rated = 0``); a caller that passes
    the loop flow to ``analyze_steady`` (``m_dot_w``) gets the plate condenser
    at that flow, as before. ``hp_capacity`` is accepted as part of the
    common preset contract; the conductances follow it through the model.
    """
    del ref, hp_capacity
    return {
        "V_cmp_ref": V_cmp_disp_cc * 1.0e-6,
        "LMTD_tank_hx_rated": 5.0,
        "LMTD_ou_rated": 5.0 / 0.7,
        "m_dot_w_rated": 0.0,
        "dV_fan_a_rated": dV_fan_a_rated,
        "dT_superheat": 5.0,
        "dT_subcool": 5.0,
        "n_ou": 0.65,
        "A_cross": 1.15,
        "dP_fan_rated": 60.0,
        "eta_fan_rated": 0.6,
        "PR_cycle_max": 20.0,
    }


PRESETS: dict[str, EquipmentPreset] = {"validated_rule_set": validated_rule_set}


def resolve_preset(name: str) -> EquipmentPreset:
    """Resolve a named equipment preset or raise a descriptive error."""
    try:
        return PRESETS[name]
    except KeyError as exc:
        available = ", ".join(sorted(PRESETS))
        raise ValueError(f"Unknown equipment preset {name!r}; available presets: {available}") from exc
