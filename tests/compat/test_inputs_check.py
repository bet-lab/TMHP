"""The check of the inputs a host delivered to the FMU: a unit slip shows up as a value out of range."""

from __future__ import annotations

import pandas as pd

from .inputs_check import check_delivered_inputs


def _delivered(t0: list[float], rh: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"time": [0.0, 900.0, 1800.0], "T0": t0, "RH_out": rh})


def test_kelvin_input_is_flagged():
    """An outdoor temperature in kelvin (280.15) is reported with its time."""
    problems = check_delivered_inputs(_delivered([-2.0, 280.15, -1.5], [0.8, 0.8, 0.8]))
    assert len(problems) == 1
    assert "T0" in problems[0] and "280.15" in problems[0] and "900" in problems[0]


def test_celsius_weather_passes():
    """Chicago January air in degrees Celsius and humidity as a fraction pass."""
    assert check_delivered_inputs(_delivered([-12.2, -8.9, -6.1], [0.71, 0.78, 1.0])) == []


def test_rh_percent_is_flagged():
    """Relative humidity in percent (85) is reported with its time."""
    problems = check_delivered_inputs(_delivered([-2.0, -2.0, -2.0], [0.8, 0.8, 85.0]))
    assert len(problems) == 1
    assert "RH_out" in problems[0] and "85" in problems[0] and "1800" in problems[0]
