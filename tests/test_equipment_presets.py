"""Equipment parameter preset tests."""

from __future__ import annotations

import pytest

from tmhp.equipment_presets import resolve_preset, validated_rule_set


def test_validated_rule_set_values() -> None:
    """The paper benchmark preset exposes every validated rule-set value."""
    kwargs = validated_rule_set(
        "R32",
        9000.0,
        V_cmp_disp_cc=42.0,
        dV_fan_a_rated=1.153,
    )

    assert set(kwargs) == {
        "V_cmp_ref",
        "LMTD_tank_hx_rated",
        "LMTD_ou_rated",
        "m_dot_w_rated",
        "dV_fan_a_rated",
        "dT_superheat",
        "dT_subcool",
        "n_ou",
        "A_cross",
        "dP_fan_rated",
        "eta_fan_rated",
        "PR_cycle_max",
    }
    assert kwargs["V_cmp_ref"] == pytest.approx(4.2e-5)
    # UA_tank_hx = hp_capacity / 5 and UA_ou_rated = 0.7 of it, as rating-point LMTDs (#311).
    assert kwargs["LMTD_tank_hx_rated"] == 5.0
    assert kwargs["LMTD_ou_rated"] == pytest.approx(5.0 / 0.7)
    assert kwargs["m_dot_w_rated"] == 0.0  # the rule set's condenser has no circulating water of its own
    assert kwargs["dV_fan_a_rated"] == pytest.approx(1.153)
    assert kwargs["dT_superheat"] == 5.0
    assert kwargs["dT_subcool"] == 5.0
    assert kwargs["n_ou"] == 0.65
    assert kwargs["A_cross"] == 1.15
    assert kwargs["dP_fan_rated"] == 60.0
    assert kwargs["eta_fan_rated"] == 0.6
    assert kwargs["PR_cycle_max"] == 20.0


def test_resolve_preset_rejects_unknown_name() -> None:
    with pytest.raises(ValueError, match="Unknown equipment preset 'missing'.*validated_rule_set"):
        resolve_preset("missing")
