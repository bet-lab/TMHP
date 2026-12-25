"""Natural convection of a vertical plate: the five correlations of ``calc_h_vertical_plate``."""

import math

import numpy as np
import pytest

from tmhp.heat_transfer import VERTICAL_PLATE_CORRELATIONS, calc_h_vertical_plate

ROOM = 293.15
HEIGHT = 0.8
WIDTH = 1.0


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
        # From dT = 50 K, L = 0.8 m and, for the last, D = 4 * 0.8 / 3.6 = 0.889 m.
        ("alamdari_hammond", 4.93),
        ("awbi_hatton", 5.82),
    ],
)
def test_each_correlation_at_a_heater_surface(correlation, expected):
    h = calc_h_vertical_plate(343.15, ROOM, HEIGHT, correlation=correlation, width=WIDTH)
    assert h == pytest.approx(expected, abs=0.006)


def test_default_is_churchill_chu():
    named = calc_h_vertical_plate(343.15, ROOM, HEIGHT, correlation="churchill_chu")
    assert calc_h_vertical_plate(343.15, ROOM, HEIGHT) == named


@pytest.mark.parametrize("correlation", VERTICAL_PLATE_CORRELATIONS)
def test_coefficient_rises_without_a_jump(correlation):
    """A drop of 4.7 % at Ra = 1e9 (42.3 °C here) gave a heated plate two steady states (#343)."""
    dT = np.arange(5.0, 90.0, 0.1)
    h = [calc_h_vertical_plate(ROOM + d, ROOM, HEIGHT, correlation=correlation, width=WIDTH) for d in dT]
    # h grows like dT**n with n between 1/4 and 1/3, a little less for the warmer film: a jump of 0.1 % shows.
    exponent = np.diff(np.log(h)) / np.diff(np.log(dT))
    assert np.all((exponent > 0.18) & (exponent < 0.34))


@pytest.mark.parametrize(
    ("surface", "Ra", "k", "Nu"),
    [
        (313.15, 9.119e8, 0.026618, lambda Ra: 0.59 * Ra ** (1 / 4)),
        # The branches meet at Ra = 5.9**12 = 1.78e9, not at the 1e9 where the textbooks change over.
        (323.15, 1.2683e9, 0.026987, lambda Ra: 0.59 * Ra ** (1 / 4)),
        (333.15, 1.5700e9, 0.027354, lambda Ra: 0.59 * Ra ** (1 / 4)),
        (353.15, 2.0378e9, 0.028083, lambda Ra: 0.10 * Ra ** (1 / 3)),
        (373.15, 2.3625e9, 0.028804, lambda Ra: 0.10 * Ra ** (1 / 3)),
    ],
)
def test_mcadams_takes_the_larger_branch(surface, Ra, k, Nu):
    h = calc_h_vertical_plate(surface, ROOM, HEIGHT, correlation="mcadams")
    assert h == pytest.approx(Nu(Ra) * k / HEIGHT, rel=2e-4)


def test_prandtl_number_of_the_fluid_counts():
    """Water at 30 °C: Pr = 5.42, beta = 3.03e-4 1/K, nu = 8.01e-7 m2/s, alpha = 1.476e-7 m2/s, k = 0.614 W/mK."""
    Ra = 9.81 * 3.03e-4 * 20 * 0.1**3 / (8.01e-7 * 1.476e-7)
    Nu = (0.825 + 0.387 * Ra ** (1 / 6) / (1 + (0.492 / 5.42) ** (9 / 16)) ** (8 / 27)) ** 2
    assert calc_h_vertical_plate(313.15, 293.15, 0.1, fluid="Water") == pytest.approx(Nu * 0.614 / 0.1, rel=5e-3)


def test_the_width_sets_the_length_of_awbi_and_hatton():
    """h = 1.823 dT**0.293 / D**0.121 with D = 4 * area / perimeter: 1.2 m for a wall 0.8 m high and 2.4 m wide."""
    h = calc_h_vertical_plate(343.15, ROOM, HEIGHT, correlation="awbi_hatton", width=2.4)
    assert h == pytest.approx(1.823 * 50**0.293 / 1.2**0.121)
    for width in (None, 0.0, -1.0):
        with pytest.raises(ValueError, match="positive width"):
            calc_h_vertical_plate(343.15, ROOM, HEIGHT, correlation="awbi_hatton", width=width)


def test_cold_water_has_a_coefficient():
    """Below 4 °C water expands as it cools: the flow is reversed, its strength is not."""
    assert 100 < calc_h_vertical_plate(274.15, 276.15, 0.1, fluid="Water") < 200


@pytest.mark.parametrize("correlation", VERTICAL_PLATE_CORRELATIONS)
def test_heating_and_cooling_are_symmetric_and_rest_is_finite(correlation):
    warm = calc_h_vertical_plate(303.15, 293.15, HEIGHT, correlation=correlation, width=WIDTH)
    assert calc_h_vertical_plate(293.15, 303.15, HEIGHT, correlation=correlation, width=WIDTH) == pytest.approx(warm)
    assert 0 <= calc_h_vertical_plate(ROOM, ROOM, HEIGHT, correlation=correlation, width=WIDTH) < 0.05


def test_unknown_name_and_air_only_correlations_are_refused():
    with pytest.raises(ValueError, match=r"one of churchill_chu, .*got 'churchill'"):
        calc_h_vertical_plate(343.15, ROOM, HEIGHT, correlation="churchill")
    for correlation in ("alamdari_hammond", "awbi_hatton"):
        with pytest.raises(ValueError, match="air only"):
            calc_h_vertical_plate(343.15, ROOM, HEIGHT, fluid="Water", correlation=correlation)


def test_inactive_plate_has_no_coefficient():
    assert math.isnan(calc_h_vertical_plate(343.15, ROOM, HEIGHT, is_active=False))
