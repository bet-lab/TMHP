"""``solve_compressor_speed`` with an efficiency model that has no value at some speeds (#296)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from tests._compressor_double import CompressorDouble, build
from tmhp import AirSourceHeatPump
from tmhp.compressor_speed import CAPACITY_CLAMPED_MAX, solve_compressor_speed

pytestmark = pytest.mark.filterwarnings("error::RuntimeWarning")

LOW, HIGH = 15.0, 150.0


def _valid_on(*spans, residual, invalid=None):
    """``residual`` inside ``spans``; elsewhere a ``ValueError``, or the value ``invalid``."""

    def limited(rps):
        if any(a <= rps <= b for a, b in spans):
            return residual(rps)
        if invalid is None:
            raise ValueError("outside the fit")
        return invalid

    return limited


@pytest.mark.parametrize("invalid", [None, math.nan, math.inf, -math.inf], ids=["raises", "nan", "inf", "-inf"])
@pytest.mark.parametrize(
    ("spans", "root"),
    [
        pytest.param([(15, 30)], 25.0, id="valid-below-30"),
        pytest.param([(15, 30)], 29.9, id="root-between-the-last-sample-and-the-edge"),
        pytest.param([(15, 20), (130, 145)], 135.0, id="root-in-an-upper-band"),
        pytest.param([(15, 20), (70, 149)], 75.0, id="invalid-from-20-to-70"),
        pytest.param([(15, 20), (70, 150)], 75.0, id="invalid-from-20-to-70-valid-at-the-top"),
        pytest.param([(15, 60), (61, 150)], 100.0, id="small-gap-below-the-root"),
        pytest.param([(15, 20), (70, 90)], 70.5, id="root-between-the-edge-and-the-first-sample"),
        pytest.param([(50, 150)], 80.0, id="invalid-at-the-lowest-speed"),
        pytest.param([(50, 90)], 80.0, id="invalid-at-both-ends"),
        pytest.param([(15, 50), (110, 150)], 40.0, id="gap-between-50-and-110"),
    ],
)
def test_the_search_finds_the_root_of_a_valid_stretch(spans, root, invalid):
    residual = _valid_on(*spans, residual=lambda rps: 40.0 * (rps - root), invalid=invalid)
    speed, converged, clamped = solve_compressor_speed(residual, LOW, HIGH)
    assert converged and clamped is None
    assert speed == pytest.approx(root, abs=1e-6)


@pytest.mark.parametrize(("upper", "root"), [((130.0, 145.0), 135.0), ((70.0, 149.0), 75.0)])
def test_brentq_meeting_a_gap_below_the_peak_does_not_raise(upper, root):
    """A duty that is flat on the lower stretch sends brentq into the gap; its ``ValueError`` reached the caller."""
    residual = _valid_on((15, 20), upper, residual=lambda rps: -10.0 if rps <= 20.0 else rps - root)
    speed, converged, clamped = solve_compressor_speed(residual, LOW, HIGH)
    assert speed == pytest.approx(root, abs=1e-6) and converged and clamped is None


def test_the_edge_of_a_gap_is_not_a_root():
    """An ``-inf`` in the gap has the sign of a shortfall, so brentq closed in on the edge at 110 rev/s."""
    residual = _valid_on(
        (15, 50), (110, 150), residual=lambda rps: rps - 40.0 if rps <= 50.0 else (rps - 100.0) / 2, invalid=-math.inf
    )
    assert solve_compressor_speed(residual, LOW, HIGH)[0] == pytest.approx(40.0, abs=1e-6)


def test_the_first_of_several_roots_is_taken():
    """Two bands meet the request: the slower speed is the one the machine runs at."""

    def residual(rps):
        return 5.0 * (rps - 28.0) if rps < 50.0 else 5.0 * (rps - 120.0)

    solved = solve_compressor_speed(_valid_on((15, 30), (100, 140), residual=residual), LOW, HIGH)
    assert solved[0] == pytest.approx(28.0, abs=1e-6) and solved[1:] == (True, None)


def test_a_peak_between_two_samples_is_found():
    """The residual is above zero only on 40.5 to 41.5 rev/s, inside one sampling step."""
    residual = _valid_on((15, 60), residual=lambda rps: 1.0 - 4.0 * (rps - 41.0) ** 2)
    speed, converged, clamped = solve_compressor_speed(residual, LOW, HIGH)
    assert converged and clamped is None and speed == pytest.approx(40.5, abs=1e-6)


def test_a_request_above_every_valid_speed_is_clamped_at_the_largest_duty():
    speed, converged, clamped = solve_compressor_speed(_valid_on((15, 30), residual=lambda rps: rps - 40.0), LOW, HIGH)
    assert converged and clamped == CAPACITY_CLAMPED_MAX
    assert speed == pytest.approx(30.0, abs=1e-5) and speed <= 30.0


def test_the_largest_duty_is_also_the_clamp_when_the_lowest_speed_is_invalid():
    residual = _valid_on((50, 150), residual=lambda rps: rps - 200.0)
    assert solve_compressor_speed(residual, LOW, HIGH) == (HIGH, True, CAPACITY_CLAMPED_MAX)


def test_a_request_below_the_lowest_valid_speed_is_not_converged():
    """The machine can deliver neither the request nor, at ``rps_min``, its least duty."""
    residual = _valid_on((50, 150), residual=lambda rps: rps - 20.0)
    assert solve_compressor_speed(residual, LOW, HIGH) == (LOW, False, None)


def test_a_request_that_falls_in_a_gap_is_not_converged():
    """Below the gap the machine delivers less than asked, above it more: no speed meets the request."""
    for top in (140, 150):
        residual = _valid_on((15, 50), (90, top), residual=lambda rps: rps - 70.0)
        assert solve_compressor_speed(residual, LOW, HIGH)[1:] == (False, None)


def test_an_error_that_is_not_about_the_speed_reaches_the_caller():
    def residual(rps):
        if rps > 40.0:
            raise TypeError("a broken efficiency model")
        return rps - 100.0

    with pytest.raises(TypeError, match="broken"):
        solve_compressor_speed(residual, LOW, HIGH)


def test_a_residual_valid_everywhere_is_not_sampled():
    """The sampled search is for invalid speeds only: a request above the range costs what it did."""
    calls = []

    def residual(rps):
        calls.append(rps)
        return rps - 400.0

    assert solve_compressor_speed(residual, LOW, HIGH) == (HIGH, True, CAPACITY_CLAMPED_MAX)
    assert len(calls) < 40


def test_a_sampled_speed_that_is_the_root_is_taken():
    """The residual falls to exactly zero at a sampled speed, the last valid one."""
    root = LOW + 47 * (HIGH - LOW) / 64
    residual = _valid_on((15, 25), (105, root), residual=lambda rps: rps - 40.0 if rps < 50.0 else root - rps)
    assert solve_compressor_speed(residual, LOW, HIGH) == (root, True, None)


@pytest.mark.parametrize("valid_up_to", [HIGH, 30.0], ids=["valid-everywhere", "valid-below-30"])
def test_a_warning_of_the_model_itself_is_not_hidden(valid_up_to):
    """Also at 15 to 30 rev/s when the search has met invalid speeds above."""

    def residual(rps):
        if rps > valid_up_to:
            return math.nan
        if rps not in (LOW, HIGH):
            np.sqrt(np.float64(-1.0))
        return rps - 400.0

    before = np.geterr()
    with pytest.raises(RuntimeWarning, match="invalid value encountered in sqrt"):
        solve_compressor_speed(residual, LOW, HIGH)
    assert np.geterr() == before


def _falls_then_rises(request):
    """The heating duty above a speed at which the overall efficiency is zero: least at 34.1 rev/s, 4828 W."""

    def residual(rps):
        if rps <= 20.0:
            raise ValueError("no efficiency")
        return 100.0 * rps + 20000.0 / (rps - 20.0) - request

    return residual


def test_the_root_near_zero_efficiency_is_not_taken():
    """The residual is zero at 30 rev/s on the falling branch and at 40 rev/s on the rising one."""
    speed, converged, clamped = solve_compressor_speed(_falls_then_rises(5000.0), LOW, HIGH)
    assert speed == pytest.approx(40.0, abs=1e-6) and converged and clamped is None


def test_the_largest_duty_near_zero_efficiency_is_not_the_clamp():
    """The falling branch meets 20 kW at 21.1 rev/s; the rising one gives 15.2 kW at most, at the highest speed."""
    assert solve_compressor_speed(_falls_then_rises(20000.0), LOW, HIGH) == (HIGH, True, CAPACITY_CLAMPED_MAX)


def test_a_duty_that_only_falls_with_speed_is_met_where_it_can_be():
    """Below 34.1 rev/s there is no rising branch, and 30 rev/s delivers the request."""
    speed, converged, clamped = solve_compressor_speed(_falls_then_rises(5000.0), LOW, 34.0)
    assert speed == pytest.approx(30.0, abs=1e-6) and converged and clamped is None


def test_a_request_below_the_least_duty_between_the_branches_is_not_converged():
    assert solve_compressor_speed(_falls_then_rises(4000.0), LOW, HIGH) == (LOW, False, None)


@pytest.mark.parametrize("T_dis_max", [None, "auto"])
def test_a_heat_pump_whose_efficiency_is_zero_at_low_speed_runs_on_the_rising_branch(T_dis_max):
    """Such a unit was off before #296; the falling branch would give 32.3 rev/s with a discharge at 219 degC.

    The default maps stay positive at every speed, so the compressor is one shaped for the test: its overall
    efficiency is zero at 30 rev/s, negative below and 0.59 at the speed of the answer.
    """
    shaped = CompressorDouble(eta_ov=lambda pr, rps: 0.7 * (1.0 - (30.0 / rps) ** 4))
    unit = build(AirSourceHeatPump, shaped, T_dis_max=T_dis_max)
    result = unit.analyze_steady(Q_r_iu=-2800.0, T0=2.0, T_a_room=20.0)
    assert result["hp_is_on"] and result["converged"] and result["capacity_clamped"] is None
    assert result["cmp_rpm [rpm]"] / 60 == pytest.approx(47.2, abs=0.2)
    assert result["cop_ref [-]"] > 2.5
