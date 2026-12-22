"""Natural convection of a vertical plate: the five correlations of ``calc_h_vertical_plate``."""

import math

import numpy as np
import pytest

from tmhp.heat_transfer import VERTICAL_PLATE_CORRELATIONS, calc_h_vertical_plate

ROOM = 293.15
HEIGHT = 0.8


def test_default_reproduces_the_fire_screen_of_the_textbook():
    """Bergman et al., Introduction to Heat Transfer, 6th ed., example 9.2: 0.71 m at 232 °C in air at 23 °C, h = 7.0."""
    assert calc_h_vertical_plate(505.15, 296.15, 0.71) == pytest.approx(7.0, rel=0.02)


@pytest.mark.parametrize(
    ("correlation", "expected"),
    [
        # From Ra = 1.824e9, Pr = 0.705 and k = 0.02772 W/mK (dry air at the film temperature of 45 °C).
        ("churchill_chu", 5.12),
        ("churchill_chu_laminar", 3.70),
        ("mcadams", 4.23),
        # From dT = 50 K and L = 0.8 m.
        ("alamdari_hammond", 4.93),
        ("awbi_hatton", 5.89),
    ],
)
def test_each_correlation_at_a_heater_surface(correlation, expected):
    assert calc_h_vertical_plate(343.15, ROOM, HEIGHT, correlation=correlation) == pytest.approx(expected, abs=0.006)


def test_default_is_churchill_chu():
    named = calc_h_vertical_plate(343.15, ROOM, HEIGHT, correlation="churchill_chu")
    assert calc_h_vertical_plate(343.15, ROOM, HEIGHT) == named


@pytest.mark.parametrize("correlation", VERTICAL_PLATE_CORRELATIONS)
def test_coefficient_rises_without_a_jump(correlation):
    """A drop of 4.7 % at Ra = 1e9 (42.3 °C here) gave a heated plate two steady states (#343)."""
    surfaces = ROOM + np.arange(5.0, 90.0, 0.1)
    h = np.array([calc_h_vertical_plate(t, ROOM, HEIGHT, correlation=correlation) for t in surfaces])
    steps = np.diff(h) / h[:-1]
    assert np.all(steps > 0)
    assert np.max(steps) < 0.01


def test_mcadams_branches_meet():
    """0.59 Ra^(1/4) = 0.10 Ra^(1/3) at Ra = 5.9^12, not at the 1e9 where the textbooks change over."""
    crossing = 5.9**12
    assert 0.59 * crossing**0.25 == pytest.approx(0.10 * crossing ** (1 / 3))
    assert crossing == pytest.approx(1.78e9, rel=1e-3)


def test_prandtl_number_of_the_fluid_counts():
    """Water at 30 °C: Pr = 5.42, beta = 3.03e-4 1/K, nu = 8.01e-7 m2/s, alpha = 1.476e-7 m2/s, k = 0.614 W/mK."""
    Ra = 9.81 * 3.03e-4 * 20 * 0.1**3 / (8.01e-7 * 1.476e-7)
    Nu = (0.825 + 0.387 * Ra ** (1 / 6) / (1 + (0.492 / 5.42) ** (9 / 16)) ** (8 / 27)) ** 2
    assert calc_h_vertical_plate(313.15, 293.15, 0.1, fluid="Water") == pytest.approx(Nu * 0.614 / 0.1, rel=5e-3)


@pytest.mark.parametrize("correlation", VERTICAL_PLATE_CORRELATIONS)
def test_heating_and_cooling_are_symmetric_and_rest_is_finite(correlation):
    warm = calc_h_vertical_plate(303.15, 293.15, HEIGHT, correlation=correlation)
    assert calc_h_vertical_plate(293.15, 303.15, HEIGHT, correlation=correlation) == pytest.approx(warm)
    assert 0 <= calc_h_vertical_plate(ROOM, ROOM, HEIGHT, correlation=correlation) < 0.05


def test_unknown_name_and_air_only_correlations_are_refused():
    with pytest.raises(ValueError, match=r"one of churchill_chu, .*got 'churchill'"):
        calc_h_vertical_plate(343.15, ROOM, HEIGHT, correlation="churchill")
    for correlation in ("alamdari_hammond", "awbi_hatton"):
        with pytest.raises(ValueError, match="air only"):
            calc_h_vertical_plate(343.15, ROOM, HEIGHT, fluid="Water", correlation=correlation)


def test_inactive_plate_has_no_coefficient():
    assert math.isnan(calc_h_vertical_plate(343.15, ROOM, HEIGHT, is_active=False))
