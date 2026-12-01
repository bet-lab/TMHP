"""The range rule of the three compressor quantities and the scale factors on the default maps (#274).

Each quantity has its own range (:func:`tmhp.compressor_efficiency.check_efficiencies`):
``eta_v > 0`` with no upper bound, ``0 < eta_ov <= 1`` and ``0 <= f_loss < 1``. A
value outside makes the operating point infeasible; nothing is clipped. The only
way to change a model's compressor is :class:`CompressorMapScale`, which checks
its own factors at construction.

The default maps themselves are examined in ``test_compressor_default_map.py``.
"""

from __future__ import annotations

import math

import pytest

from tmhp.compressor_efficiency import (
    DOMAIN,
    ETA_OV_PEAK_PR,
    ETA_OV_PEAK_RPS,
    IDENTITY_SCALE,
    CompressorMapScale,
    InvalidCompressorEfficiency,
    check_efficiencies,
    efficiency_extrapolated,
    map_eta_ov,
    map_eta_v,
    map_f_loss,
)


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


def test_the_default_volumetric_map_above_one_is_used_as_it_is():
    """The volumetric map passes one at a low pressure ratio and a warm evaporator; it is not capped."""
    raw = map_eta_v(1.5, 70.0, 25.0)
    assert raw > 1.0
    assert IDENTITY_SCALE.evaluate(1.5, 70.0, 298.15).eta_v == raw


@pytest.mark.parametrize("T_evap_C", [-30.0, -10.0, 0.0, 15.0, 25.0])
def test_default_maps_stay_in_their_ranges(T_evap_C):
    for pr in (1.5, 2.5, 4.0, 6.0, 9.0, 11.0):
        for rps in (15.0, 30.0, 60.0, 90.0, 120.0, 150.0):
            eta = IDENTITY_SCALE.evaluate(pr, rps, T_evap_C + 273.15)
            assert eta.eta_v > 0.0 and 0.0 < eta.eta_ov <= 1.0 and 0.0 <= eta.f_loss < 1.0, (T_evap_C, pr, rps)


@pytest.mark.parametrize(
    "factors",
    [
        {"k_v": 0.0},
        {"k_ov": -1.0},
        {"k_f": -0.1},
        {"w_N": 0.0},
        {"w_r": -1.0},
        {"delta_N": math.nan},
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


def test_the_level_factors():
    pr, rps, T_e = 3.0, 60.0, 0.0
    scale = CompressorMapScale(k_v=0.9, k_ov=1.5, k_f=2.0)
    eta = scale.evaluate(pr, rps, T_e + 273.15)
    assert eta.eta_v == pytest.approx(0.9 * map_eta_v(pr, rps, T_e))
    base = map_eta_ov(pr, rps, T_e)
    assert 1.0 / eta.eta_ov - 1.0 == pytest.approx(1.5 * (1.0 / base - 1.0))
    assert eta.f_loss == pytest.approx(2.0 * map_f_loss(pr, rps))


def test_k_ov_keeps_eta_ov_in_its_range_and_k_f_can_leave_it():
    for k_ov in (1e-3, 0.5, 2.0, 50.0):
        assert 0.0 < CompressorMapScale(k_ov=k_ov).evaluate(3.0, 60.0, 273.15).eta_ov <= 1.0
    # f_loss is about 0.12 here: a k_f of 10 puts it above one, and the point is infeasible
    with pytest.raises(InvalidCompressorEfficiency, match="f_loss"):
        CompressorMapScale(k_f=10.0).evaluate(3.0, 60.0, 273.15)


def test_the_shape_factors_move_and_stretch_eta_ov_about_its_peak():
    scale = CompressorMapScale(delta_N=10.0, w_N=1.5, delta_r=0.2, w_r=0.8)
    # the moved peak reads the default map at its own peak
    pr_map, rps_map = scale.eta_ov_coordinates(ETA_OV_PEAK_PR + 0.2, ETA_OV_PEAK_RPS + 10.0)
    assert pr_map == pytest.approx(ETA_OV_PEAK_PR) and rps_map == pytest.approx(ETA_OV_PEAK_RPS)
    # w_N = 1.5: a point 15 rev/s from the moved peak reads the map 10 rev/s from its peak
    assert scale.eta_ov_coordinates(ETA_OV_PEAK_PR + 0.2, ETA_OV_PEAK_RPS + 25.0)[1] == pytest.approx(80.0)
    # w_r stretches the ratio to the peak: ln(PR~/PR*) = ln((PR - delta_r)/PR*) / w_r
    pr_map = scale.eta_ov_coordinates(2.2, 60.0)[0]
    assert math.log(pr_map / ETA_OV_PEAK_PR) == pytest.approx(math.log(2.0 / ETA_OV_PEAK_PR) / 0.8)
    # eta_v and f_loss are read at the point itself
    eta = scale.evaluate(2.2, 60.0, 273.15)
    assert eta.eta_v == map_eta_v(2.2, 60.0, 0.0) and eta.f_loss == map_f_loss(2.2, 60.0)
    assert eta.eta_ov == pytest.approx(map_eta_ov(*scale.eta_ov_coordinates(2.2, 60.0), 0.0))


def test_a_shift_that_leaves_no_pressure_ratio_is_an_invalid_efficiency():
    with pytest.raises(InvalidCompressorEfficiency, match="delta_r"):
        CompressorMapScale(delta_r=2.0).evaluate(1.8, 60.0, 273.15)


def test_the_identity_scale_reads_the_maps_unchanged():
    assert CompressorMapScale().is_identity and IDENTITY_SCALE.eta_ov_coordinates(3.3, 47.0) == (3.3, 47.0)
    assert not CompressorMapScale(w_r=1.01).is_identity


def test_the_extrapolation_flag_reads_eta_ov_at_its_scaled_coordinates():
    assert efficiency_extrapolated(None, 3.0, 150.0)  # above the measured speeds
    assert efficiency_extrapolated(None, 12.0, 60.0, 20.0)  # a lift the data reach only at low T_e
    assert not efficiency_extrapolated(None, 3.0, 60.0, 0.0)
    assert not efficiency_extrapolated(None, 3.0, 60.0)  # without T_e only the speed is checked
    # 100 rev/s is inside the data; with the peak moved 40 rev/s down, eta_ov is read at 140 rev/s
    moved = CompressorMapScale(delta_N=-40.0)
    assert DOMAIN.contains(3.0, 100.0, 0.0)
    assert moved.eta_ov_coordinates(3.0, 100.0)[1] == pytest.approx(140.0)
    assert efficiency_extrapolated(moved, 3.0, 100.0, 0.0)
    assert not efficiency_extrapolated(moved, 3.0, 40.0, 0.0)


def test_an_invalid_efficiency_gives_an_infeasible_state():
    from tmhp import AirSourceHeatPump

    model = AirSourceHeatPump()
    model.compressor_scale = CompressorMapScale(k_f=20.0)
    assert model._calc_state(5, 5, -2000, 7, 20) is None
