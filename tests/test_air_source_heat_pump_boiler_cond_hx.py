"""Condenser ε-NTU and reverse-heat-transfer regression tests."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from tmhp import AirSourceHeatPumpBoiler, OperatingLimitWarning
from tmhp import air_source_heat_pump_boiler as ashpb_module
from tmhp import calc_util as cu

from ._compressor_double import CompressorDouble, build
from ._expected_warnings import ENVELOPE_BELOW_SET_POINT

pytestmark = [
    pytest.mark.earlier_defaults,
    pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT),
]  # scenarios pinned on the earlier default machine: tests/conftest.py


@pytest.fixture
def hp() -> AirSourceHeatPumpBoiler:
    # Keep the fixed-UA characterization independent of a changed default map: the compressor of the
    # recorded numbers, in the quantities of #274 (until then given as eta_cmp_isen = 0.90 - 0.02 PR,
    # eta_cmp_vol = 1 - 0.020 (PR - 1) and eta_cmp = 0.80 - 3e-5 (N - 55)^2, the same compressor).
    compressor = CompressorDouble(
        eta_v=lambda pr, rps, te: 1 - 0.020 * (pr - 1),
        eta_ov=lambda pr, rps, te: (0.90 - 0.02 * pr) * (0.80 - 3e-5 * (rps - 55) ** 2),
        f_loss=lambda pr, rps, te: 0.20 + 3e-5 * (rps - 55) ** 2,
    )
    return build(
        AirSourceHeatPumpBoiler,
        compressor,
        ref="R32",
        # Historical 5% correlation domain, frozen for this characterization.
        vsd_coeffs={"curve_type": "custom"},
        dV_fan_a_min=0.05 * 15000 * 0.00015,
        hp_capacity=15000.0,
    )


def test_analyze_steady_without_loop_flow_preserves_fixed_ua_baseline(hp):
    """Omitting m_dot_w retains the pre-ε-NTU standalone result."""
    omitted = hp.analyze_steady(T_tank_w=54.0, T0=7.0, Q_ref_tank=10000.0)
    explicit_none = hp.analyze_steady(T_tank_w=54.0, T0=7.0, Q_ref_tank=10000.0, m_dot_w=None)

    # Re-baselined when the default compressor displacement was tied to the
    # nominal capacity (42.0 cm^3/rev per 9 kW) instead of the previous
    # oversized 200 cm^3/rev: the same duty is now met by a smaller compressor
    # turning faster, which is more efficient here. The ε-NTU-vs-fixed-UA
    # identity this test guards is unaffected. Re-baselined again (relative
    # change 1e-8) when the evaporator-approach search switched to the
    # specific-energy objective: the bounded optimiser stops at a marginally
    # different approach although the modulating point is physically the same.
    # The optimiser result is not bit-reproducible across platforms: macOS /
    # Python 3.14 differs from Linux by a relative 4.3e-8, so the golden values
    # are compared at rel=1e-6 (still far tighter than any physical change).
    # Re-baselined (E_cmp -0.06 %) when the outdoor coil took the density of
    # the air it draws in instead of 15 °C standard air: at 7 °C the same fan
    # volume carries 2.9 % more air, so the evaporating temperature is 0.03 K
    # higher (E_cmp 3460.8733 -> 3458.7151, cop_ref 2.889444 -> 2.891247).
    baseline = {
        "Q_ref_tank [W]": 10000.0,
        "E_cmp [W]": 3458.7151133389,
        "cop_ref [-]": 2.891247088097,
    }
    assert omitted["converged"] is True
    assert omitted["failure_reason"] == "none"
    for key, expected in baseline.items():
        assert omitted[key] == pytest.approx(expected, rel=1e-6)
        assert explicit_none[key] == pytest.approx(omitted[key], rel=1e-12)


def test_lower_loop_flow_raises_condensing_temperature_and_reduces_cop(hp):
    low_flow = hp.analyze_steady(T_tank_w=54.0, T0=7.0, Q_ref_tank=10000.0, m_dot_w=0.5)
    high_flow = hp.analyze_steady(T_tank_w=54.0, T0=7.0, Q_ref_tank=10000.0, m_dot_w=3.0)

    assert low_flow["converged"] is True
    assert high_flow["converged"] is True
    assert low_flow["T_ref_cond_sat_l [°C]"] > high_flow["T_ref_cond_sat_l [°C]"]
    assert low_flow["cop_ref [-]"] < high_flow["cop_ref [-]"]


def test_high_loop_flow_approaches_fixed_ua_limit(hp):
    fallback = hp.analyze_steady(T_tank_w=54.0, T0=7.0, Q_ref_tank=10000.0)
    high_flow = hp.analyze_steady(T_tank_w=54.0, T0=7.0, Q_ref_tank=10000.0, m_dot_w=1.0e6)

    assert high_flow["converged"] is True
    for key in ("T_ref_cond_sat_l [°C]", "Q_ref_tank [W]", "E_cmp [W]", "cop_ref [-]"):
        assert high_flow[key] == pytest.approx(fallback[key], rel=1e-3)


def test_final_pr_clamped_condensing_temperature_cannot_be_at_loop_inlet(hp, monkeypatch):
    """The active guard uses the final saturation temperature after PR clamping."""

    monkeypatch.setattr(hp, "_optimize_operation", lambda *args, **kwargs: SimpleNamespace(x=5.0, success=True))
    monkeypatch.setattr(hp, "PR_cycle_min", 3.0)
    # Project the condensing temperature exactly onto the loop-inlet boundary.
    monkeypatch.setattr(ashpb_module, "props_si", lambda *args: cu.C2K(50.0))

    with pytest.warns(OperatingLimitWarning, match="t_cond_below_t_in"):
        result = hp.analyze_steady(T_tank_w=50.0, T0=45.0, Q_ref_tank=1000.0, m_dot_w=1.0)

    assert result["converged"] is False
    assert result["failure_reason"] == "t_cond_below_t_in"
    assert result["Q_ref_tank [W]"] == 0.0
    assert result["E_cmp [W]"] == 0.0
