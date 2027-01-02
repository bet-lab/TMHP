"""The range rule of the three compressor quantities and the scale factors on the default maps (#274).

Each quantity has its own range (:func:`tmhp.compressor_efficiency.check_efficiencies`):
``eta_v > 0`` with no upper bound, ``0 < eta_ov <= 1`` and ``0 <= f_loss < 1``. A
value outside makes the operating point infeasible; nothing is clipped. The only
way to change a model's compressor is :class:`CompressorMapScale`, which checks
its own factors at construction.

The default maps themselves are examined in ``test_compressor_default_map.py``.
"""

from __future__ import annotations

import dataclasses
import math

import pytest

from tmhp.compressor_efficiency import (
    IDENTITY_SCALE,
    CompressorMapScale,
    InvalidCompressorEfficiency,
    check_efficiencies,
    efficiency_extrapolated,
    map_eta_ov,
    map_eta_v,
    map_f_loss,
)
from tmhp.refrigerant import compression_state

#: Discharge pressure and compression work [Pa] of R290 at a pressure ratio of 3 and 0 degC evaporating.
STATE = compression_state("R290", 0.0, 3.0)


@pytest.mark.parametrize(
    "values",
    [
        (0.0, 0.6, 0.1),
        (-0.1, 0.6, 0.1),
        (math.nan, 0.6, 0.1),
        (math.inf, 0.6, 0.1),
        (0.9, 0.0, 0.1),
        (0.9, 1.0 + 1e-12, 0.1),
        (0.9, math.nan, 0.1),
        (0.9, 0.6, -1e-12),
        (0.9, 0.6, 1.0),
        (0.9, 0.6, math.nan),
    ],
)
def test_a_quantity_outside_its_range_is_an_invalid_efficiency(values):
    with pytest.raises(InvalidCompressorEfficiency):
        check_efficiencies(*values)


def test_the_bounds_themselves_and_eta_v_above_one_are_valid():
    assert check_efficiencies(1.05, 1.0, 0.0) == (1.05, 1.0, 0.0)


def test_a_volumetric_efficiency_above_one_is_used_as_it_is():
    """The measured ratio has no upper bound, so a scaled map above one is not capped."""
    eta = CompressorMapScale(k_v=1.05).evaluate(1.5, 70.0, *compression_state("R290", 25.0, 1.5))
    assert eta.eta_v == 1.05 * map_eta_v(1.5, 70.0) > 1.0


@pytest.mark.parametrize(
    "factors",
    [
        {"k_v": 0.0},
        {"k_ov": -1.0},
        {"k_f": -0.1},
        {"k_ov": math.nan},
        {"k_v": math.inf},
    ],
)
def test_a_scale_checks_its_factors_at_construction(factors):
    with pytest.raises(ValueError):
        CompressorMapScale(**factors)


def test_a_scale_takes_real_numbers_only():
    with pytest.raises(TypeError):
        CompressorMapScale(k_ov="1.2")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        CompressorMapScale(k_v=True)


@pytest.mark.parametrize("name", ["delta_N", "w_N", "delta_r", "w_r"])
def test_a_removed_shape_factor_is_refused_with_the_reason(name):
    """A script that moved or stretched the polynomial map of before #442 is told why it cannot."""
    assert [f.name for f in dataclasses.fields(CompressorMapScale)] == ["k_v", "k_ov", "k_f"]
    with pytest.raises(TypeError, match=f"{name}.*#442"):
        CompressorMapScale(**{name: 1.0})


def test_the_factors_scale_the_maps():
    """``k_v`` and ``k_f`` multiply; ``k_ov`` multiplies the input beyond the isentropic work, over that work."""
    pr, rps = 3.0, 60.0
    P_discharge, work = STATE
    eta = CompressorMapScale(k_v=0.9, k_ov=1.5, k_f=2.0).evaluate(pr, rps, P_discharge, work)
    assert eta.eta_v == pytest.approx(0.9 * map_eta_v(pr, rps))
    base = map_eta_ov(work, P_discharge, rps)
    assert 1.0 / eta.eta_ov - 1.0 == pytest.approx(1.5 * (1.0 / base - 1.0))
    assert eta.f_loss == pytest.approx(2.0 * map_f_loss(pr, rps))


def test_k_ov_keeps_eta_ov_in_its_range_and_k_f_can_leave_it():
    """No level of the overall efficiency is out of reach, while a large heat-loss factor makes a point infeasible."""
    for k_ov in (1e-3, 0.5, 2.0, 50.0):
        assert 0.0 < CompressorMapScale(k_ov=k_ov).evaluate(3.0, 60.0, *STATE).eta_ov <= 1.0
    # f_loss is about 0.11 here: a k_f of 10 puts it above one, and the point is infeasible
    with pytest.raises(InvalidCompressorEfficiency, match="f_loss"):
        CompressorMapScale(k_f=10.0).evaluate(3.0, 60.0, *STATE)


def test_the_identity_scale_reads_the_maps_unchanged():
    """The default machine runs on the maps themselves, bit for bit."""
    assert CompressorMapScale().is_identity and not CompressorMapScale(k_ov=1.01).is_identity
    P_discharge, work = STATE
    expected = (map_eta_v(3.0, 47.0), map_eta_ov(work, P_discharge, 47.0), map_f_loss(3.0, 47.0))
    assert IDENTITY_SCALE.evaluate(3.0, 47.0, P_discharge, work) == expected


def test_the_extrapolation_flag_reads_the_point_itself():
    """Scaling a map does not move its data."""
    for scale in (None, CompressorMapScale(k_ov=1.3)):
        assert efficiency_extrapolated(scale, 3.0, 150.0)  # above the measured speeds
        assert efficiency_extrapolated(scale, 12.0, 60.0, 20.0)  # a lift the data reach only at low T_e
        assert not efficiency_extrapolated(scale, 3.0, 60.0, 0.0)
        assert not efficiency_extrapolated(scale, 3.0, 60.0)  # without T_e only the speed is checked


def test_an_invalid_efficiency_gives_an_infeasible_state():
    from tmhp import AirSourceHeatPump

    model = AirSourceHeatPump()
    model.compressor_scale = CompressorMapScale(k_f=20.0)
    assert model._calc_state(5, 5, -2000, 7, 20) is None
