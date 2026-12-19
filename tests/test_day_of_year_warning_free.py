"""The day-of-year paths run without a warning under the locked pandas.

pandas 3.1 deprecates ``dayofyear`` on ``Timestamp``, ``DatetimeIndex`` and ``Series.dt``
(``Pandas4Warning``) in favour of ``day_of_year``. ``start_day_of_year`` runs on every solar-position
and plane-irradiance evaluation, so a run with warnings as errors would stop at its first step.
"""

from __future__ import annotations

import warnings

import pandas as pd
import pytest

from tmhp.dhw import calc_cold_water_temp
from tmhp.weather import start_day_of_year


@pytest.mark.parametrize(
    "start_time",
    [
        "2024-02-29 06:30:15",
        "2023-12-31 23:59:59",
        pd.Timestamp("2024-02-29 23:30", tz="UTC"),
        pd.Timestamp("2023-12-31 22:00", tz="America/New_York"),
    ],
)
def test_start_day_of_year_warns_nothing(start_time):
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        doy = start_day_of_year(start_time, 9.0)
    assert 1.0 <= doy < 367.0


def test_start_day_of_year_on_a_leap_day_and_across_new_year():
    assert start_day_of_year("2024-02-29 06:00", 9.0) == 60.25
    assert start_day_of_year(pd.Timestamp("2023-12-31 18:00", tz="UTC"), 9.0) == 1.125


def test_mains_temperature_warns_nothing():
    monthly = pd.DataFrame({"T_avg": [-2.4, 0.4, 5.7, 12.5, 17.8, 22.2, 24.9, 25.7, 21.2, 14.8, 7.2, 0.4]})
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        north = calc_cold_water_temp(monthly, "2024-02-29")
        south = calc_cold_water_temp(monthly, "2024-02-29", latitude=-33.9)
    assert north != south
