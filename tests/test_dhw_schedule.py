"""Annex 42 draw schedules preserve timing and daily volume across time grids."""

import numpy as np
import pytest

from tmhp.dhw import (
    build_dhw_usage_ratio,
    calc_total_water_use_from_schedule,
    make_dhw_schedule_from_Annex_42_profile,
)


def test_source_pulse_is_split_by_time_overlap():
    """A one-minute pulse crossing a target boundary contributes to both bins."""
    flow = np.zeros(1440)
    flow[1] = 12.0
    entries = make_dhw_schedule_from_Annex_42_profile(flow, 1, 90)

    assert entries == [
        ("00:00", "00:01:30", pytest.approx(1 / 3)),
        ("00:01:30", "00:03", pytest.approx(1 / 3)),
    ]
    assert build_dhw_usage_ratio(entries, np.array([0, 89, 90, 179, 180])) == pytest.approx([1 / 3] * 4 + [0])


@pytest.mark.parametrize("target_seconds", [30, 61, 300, 700])
def test_resampled_daily_volume_matches_profile(target_seconds):
    """The whole day, including a partial final interval, delivers the input litres."""
    rng = np.random.default_rng(42)
    flow = rng.uniform(0, 15, 288)
    entries = make_dhw_schedule_from_Annex_42_profile(flow, 5, target_seconds)

    volume = calc_total_water_use_from_schedule(entries, np.max(flow) / 60_000, info=False)
    assert volume * 1000 == pytest.approx(5 * np.sum(flow))


def test_daily_volume_counts_seconds_in_schedule_times():
    """A draw crossing a minute boundary retains the actual duration in seconds."""
    volume = calc_total_water_use_from_schedule([("01:00:45", "01:01:15", 0.5)], 0.001, info=False)
    assert volume == pytest.approx(0.015)


def test_numpy_integer_sample_step_preserves_long_intervals():
    """Converting twelve-hour samples to seconds must not overflow a narrow dtype."""
    entries = make_dhw_schedule_from_Annex_42_profile(np.array([0.0, 10.0]), np.int16(720), 43200)
    assert entries == [("12:00", "24:00", 1.0)]
    assert calc_total_water_use_from_schedule(entries, 10 / 60000, info=False) == pytest.approx(7.2)


DAY = 86400


def _step_means(entries, dt, days):
    """The answer on a one-second grid: the largest fraction of each second, averaged over each step."""
    seconds = np.zeros(DAY)
    for start, end, fraction in entries:
        a, b = (sum(int(x) * k for x, k in zip(t.split(":"), (3600, 60, 1), strict=False)) for t in (start, end))
        seconds[a:b] = np.maximum(seconds[a:b], fraction)
    return np.tile(seconds, days).reshape(-1, dt).mean(axis=1)


@pytest.mark.parametrize("dt", [30, 300, 600, 900, 1800, 3600, 7200])
@pytest.mark.parametrize(
    "entries",
    [
        [("07:10", "07:25", 1.0)],
        [("07:00", "07:30", 0.7), ("07:15", "09:00", 0.4)],
        [("22:00", "24:00", 1.0), ("00:00", "02:00", 1.0)],
        [("00:01:30", "00:03", 1 / 3)],
    ],
)
def test_step_means_draw_the_same_volume_at_every_step_length(entries, dt):
    for days in (1, 2):
        ratio = build_dhw_usage_ratio(entries, np.arange(0, days * DAY, dt), dt_s=dt)
        assert ratio == pytest.approx(_step_means(entries, dt, days), abs=1e-12)


@pytest.mark.parametrize("dt", [300, 3600 / 7])
def test_a_step_without_a_draw_is_exactly_zero_on_every_day(dt):
    """A dynamic run refuses a draw of -5e-18 and counts one of 5e-18 as a draw."""
    entries = [("06:40", "10:35", 0.29), ("11:10", "16:15", 0.69), ("19:30", "20:20", 0.76)]
    days, per_day = 60, round(DAY / dt)
    ratio = build_dhw_usage_ratio(entries, np.arange(days * per_day) * dt, dt_s=dt).reshape(days, per_day)
    start = np.arange(per_day) * dt
    windows = [(24000, 38100), (40200, 58500), (70200, 73200)]
    draws = np.any([(start + dt > a + 1e-6) & (start < b - 1e-6) for a, b in windows], axis=0)
    assert np.array_equal(ratio > 0, np.tile(draws, (days, 1)))
    assert (ratio >= 0).all()
    assert ratio.sum() * dt == pytest.approx(days * (0.29 * 14100 + 0.69 * 18300 + 0.76 * 3000), rel=1e-12)


@pytest.mark.parametrize("dt", [60, 300, 360, 59.9])
def test_a_step_beside_a_draw_is_zero_when_the_draw_starts_or_ends_at_a_decimal(dt):
    """8.2 h is 29519.999999999996 s, and 07:25:00.7 less a day is not the same number on every day."""
    start = np.arange(round(40 * DAY / dt)) * dt
    entries = [(f"{h / 20:g}", f"{h / 20 + 0.5:g}", 180.0 * h, 180.0 * h + 1800.0) for h in range(0, 470, 3)]
    entries.append(("07:10", "07:25:00.7", 25800.0, 26700.7))
    for begin, end, first, last in entries:
        ratio = build_dhw_usage_ratio([(begin, end, 1.0)], start, dt_s=dt)
        since = np.round(start - first, 6) % DAY  # of the step's start, from the draw's
        draws = (since < last - first - 1e-6) | (since > DAY - dt + 1e-6)
        assert np.array_equal(ratio > 0, draws), (begin, end)
        assert (ratio >= 0).all()


def test_step_means_agree_with_the_daily_volume_and_instants_do_not():
    entries, peak = [("07:10", "07:25", 1.0)], 1e-4
    t = np.arange(0, DAY, 3600)
    assert build_dhw_usage_ratio(entries, t, dt_s=3600).sum() * peak * 3600 == pytest.approx(0.09)
    assert calc_total_water_use_from_schedule(entries, peak, info=False) == pytest.approx(0.09)
    assert not build_dhw_usage_ratio(entries, t).any()  # without dt_s: the fraction at each step's start


def test_an_entry_across_midnight_is_refused():
    entries = [("06:00", "07:00", 1.0), ("22:00", "02:00", 1.0)]
    split = (
        r"\[1\] must be a window with .* \(a window crossing midnight must be split in two\), got \('22:00', '02:00'\)"
    )
    for dt_s in (None, 3600):
        with pytest.raises(ValueError, match="entries" + split):
            build_dhw_usage_ratio(entries, np.arange(24) * 3600.0, dt_s)
    with pytest.raises(ValueError, match="schedule" + split):
        calc_total_water_use_from_schedule(entries, 1e-4, info=False)


def test_step_means_refuse_an_entry_past_midnight_and_a_step_without_length():
    with pytest.raises(ValueError, match=r"entries\[0\] end must be"):
        build_dhw_usage_ratio([("22:00", "26:00", 1.0)], np.zeros(1), dt_s=3600)
    with pytest.raises(ValueError, match="dt_s must be"):
        build_dhw_usage_ratio([], np.zeros(1), dt_s=0)


@pytest.mark.parametrize("step", [0, -10, 0.5, np.nan, np.inf])
def test_invalid_target_step_rejected(step):
    """Reject steps that cannot be expressed as a positive duration in seconds."""
    with pytest.raises(ValueError, match="simulation_time_step"):
        make_dhw_schedule_from_Annex_42_profile(np.ones(24), 60, step)


@pytest.mark.parametrize("invalid", [-1.0, np.nan, np.inf])
def test_invalid_flow_rejected(invalid):
    """A missing or invalid rate must not silently erase the day's draws."""
    profile = np.ones(24)
    profile[12] = invalid
    with pytest.raises(ValueError, match="flow rates"):
        make_dhw_schedule_from_Annex_42_profile(profile, 60, 1800)
