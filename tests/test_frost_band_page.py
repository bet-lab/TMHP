"""The frost-point band study and what the model page says about it (#231).

``validation/frost_band_sensitivity/`` asks how much depends on
``DefrostModel.frost_point_band_K`` (3 K, an input no measurement fixes): the
multipliers at the estimated coil temperature over outdoor temperature and humidity, and a heating
season in three cold climates. ``docs/source/concepts/shared/frost.rst`` ("How much the
band matters") quotes its tables. Here:

* the committed tables are what the model gives (the multipliers in full; two
  outdoor-temperature classes, one of them with loads met by cycling);
* a load below the least continuous duty is met by cycling at the floor (#379);
* every figure of the page's three tables and of the sentences around them is
  the study's.

The helpers that read figures off a page are ``tests/_docs_figures.py``.
"""

from __future__ import annotations

import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from validation.frost_band_sensitivity import study

from tests._docs_figures import quotes as _quotes
from tests._docs_figures import sentence as _sentence
from tests._docs_figures import table as _table
from tests._docs_figures import value as _value
from tmhp import AirSourceHeatPump
from tmhp.defrost import DefrostModel, frost_point, humidity_ratio

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"
RESULTS = study.OUT_DIR
#: Rows and columns of the page's two multiplier tables.
T_ROWS = (2.0, -5.0, -10.0, -15.0, -20.0, -25.0, -30.0)
RH_COLUMNS = (0.60, 0.70, 0.85, 1.00)
SITE_ROWS = {
    "Denver, CO (5B, cool and dry)": "denver",
    "Helena, MT (6B, cold and dry)": "helena",
    "Fairbanks, AK (8, subarctic)": "fairbanks",
}


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


@pytest.fixture(scope="module")
def page() -> str:
    return (DOCS / "concepts" / "shared" / "frost.rst").read_text()


@pytest.fixture(scope="module")
def multipliers() -> pd.DataFrame:
    return pd.read_csv(RESULTS / "multipliers.csv", dtype={"band": str})


@pytest.fixture(scope="module")
def season() -> pd.DataFrame:
    return pd.read_csv(RESULTS / "seasonal.csv", dtype={"band": str})


# ---------------------------------------------------------------------------
# the committed study is what the model gives
# ---------------------------------------------------------------------------


def test_committed_multipliers_are_the_frost_models(multipliers: pd.DataFrame) -> None:
    fresh = study.multipliers()
    assert list(fresh.columns) == list(multipliers.columns) and len(fresh) == len(multipliers) == 4 * 36 * 15
    assert (fresh["band"] == multipliers["band"]).all()
    for column in fresh.columns.drop("band"):
        np.testing.assert_allclose(multipliers[column], fresh[column], rtol=1e-9, atol=1e-12, err_msg=column)


@pytest.mark.parametrize(
    "site, band, low, high, name, hours, cycles",
    [
        # 35 hours in a handful of bins, all at the unit's own speed.
        ("helena", "3", -60.0, -20.0, "below -20", 35, False),
        # Continuous at 2 and 3 degC, cycling with a frosting coil at 4 degC.
        ("fairbanks", "none", 2.0, 5.0, "2 to 5", 484, True),
    ],
)
def test_committed_season_reproduces_in_a_class(
    site: str, band: str, low: float, high: float, name: str, hours: int, cycles: bool
) -> None:
    bins = pd.read_csv(study.WEATHER_BINS)
    weather = bins[(bins.site == site) & (bins.humidity == "dew_point") & (bins.T_out_C >= low) & (bins.T_out_C < high)]
    assert 3 <= len(weather) <= 60 and weather.hours.sum() == hours
    keys = ["site", "C_d", "band", "class"]
    fresh = study.totals(study.bin_results(weather, site, band), keys).set_index("C_d")
    by_class = pd.read_csv(RESULTS / "seasonal_by_temperature.csv", dtype={"band": str})
    committed = by_class[
        (by_class.site == site)
        & (by_class.humidity == "dew_point")
        & (by_class.band == band)
        & (by_class["class"] == name)
    ].set_index("C_d")
    assert tuple(fresh.index) == tuple(committed.index) == study.C_D
    assert (committed.cycling_hours > 0).all() == cycles
    for C_d in study.C_D:
        for key in committed.columns.drop(["site", "humidity", "band", "class"]):
            assert committed.loc[C_d, key] == pytest.approx(fresh.loc[C_d, key], rel=1e-6, abs=1e-9), (C_d, key)


def test_committed_season_cycles_below_the_floor_and_nowhere_else(season: pd.DataFrame) -> None:
    index = ["site", "humidity", "band"]
    assert list(season.C_d.unique()) == list(study.C_D)
    reference, lossless = (season[season.C_d == C_d].set_index(index) for C_d in study.C_D)
    # The coefficient moves the electricity of the cycling hours only.
    for key in ("hours", "load_kWh", "hp_heat_kWh", "backup_kWh", "cycling_hours", "cycling_load_kWh"):
        assert (reference[key] == lossless[key]).all(), key
    assert (reference.electricity_kWh > lossless.electricity_kWh).all()
    assert (season.cycling_load_kWh > 0.0).all()
    by_class = pd.read_csv(RESULTS / "seasonal_by_temperature.csv", dtype={"band": str})
    # The season is the sum of its temperature classes.
    summed = by_class.groupby([*index, "C_d"]).sum(numeric_only=True)
    rows = season.set_index([*index, "C_d"]).sort_index()
    for key in (
        "hours",
        "load_kWh",
        "hp_heat_kWh",
        "hp_electricity_kWh",
        "backup_kWh",
        "electricity_kWh",
        "cycling_hours",
        "cycling_load_kWh",
        "frosting_hours",
    ):
        assert rows[key].to_numpy() == pytest.approx(summed[key].to_numpy(), rel=1e-9, abs=1e-9), key
    # Resistance heat is left to the cold: no class with a cycling bin has any.
    cycles = by_class.cycling_hours > 0
    assert set(by_class["class"][cycles]) == {"2 to 5", "5 to 16"}
    assert (by_class.backup_kWh[by_class["class"].isin(["-5 to 2", "2 to 5", "5 to 16"])] < 1e-9).all()
    assert season.hp_heat_kWh.to_numpy() + season.backup_kWh.to_numpy() == pytest.approx(season.load_kWh, rel=1e-4)


def _one_bin(T_out: float, RH: float, hours: int = 10) -> pd.DataFrame:
    return pd.DataFrame([{"T_out_C": T_out, "RH": RH, "hours": hours}])


@pytest.mark.parametrize(
    "site, T_out, RH, frosts",
    [("denver", 10.0, 0.50, False), ("fairbanks", 4.0, 0.85, True)],
)
def test_a_load_below_the_floor_is_met_by_cycling_at_the_floor(
    site: str, T_out: float, RH: float, frosts: bool
) -> None:
    """No backup, and ``CR * E_floor / PLF`` of the operating point solved here from ``Q_min [W]`` (#379)."""
    hours = 10
    unit = AirSourceHeatPump(defrost=study._model(None))
    load = unit.hp_capacity * (study.T_BALANCE - T_out) / (study.T_BALANCE - study.SITES[site]["T_design"])
    condition = {"T0": T_out, "T_a_room": study.T_ROOM, "RH_out": RH}
    refused = unit.analyze_steady(Q_r_iu=-load, **condition)
    assert not refused["hp_is_on"] and refused["failure_reason"] == "compressor_min_speed"
    floor = unit.analyze_steady(Q_r_iu=-1.001 * refused["Q_min [W]"], **condition)
    assert floor["hp_is_on"] and floor["failure_reason"] == "none"
    assert floor["cmp_rpm [rpm]"] == pytest.approx(60.0 * unit.rps_min, rel=1e-6)
    assert (floor["frost_capacity_factor [-]"] < 1.0) == frosts
    heat, power = abs(floor["Q_ref_iu [W]"]), floor["E_tot [W]"]
    ratio = load / heat
    assert 0.0 < ratio < 1.0

    rows = study.bin_results(_one_bin(T_out, RH, hours), site, "none").set_index("C_d")
    assert tuple(rows.index) == study.C_D == (0.25, 0.0)
    for C_d, row in rows.iterrows():
        assert row.backup_kWh == 0.0
        assert row.hp_heat_kWh == row.load_kWh == row.cycling_load_kWh == pytest.approx(load * hours / 1000.0)
        assert row.cycling_hours == row.hours == hours
        assert row.frosting_hours == pytest.approx(ratio * hours if frosts else 0.0, rel=1e-6)
        mean_power = ratio * power / (1.0 - C_d * (1.0 - ratio))
        assert row.hp_electricity_kWh == pytest.approx(mean_power * hours / 1000.0, rel=1e-6)
    # Without a loss at the starts the hour has the COP of the floor.
    assert rows.loc[0.0].hp_electricity_kWh == pytest.approx(load / (heat / power) * hours / 1000.0, rel=1e-6)


@pytest.mark.parametrize("C_d", study.C_D)
def test_cycling_joins_continuous_operation_at_the_floor(C_d: float) -> None:
    assert study.cycling_power(1000.0, 1000.0, 300.0, C_d) == (1.0, 300.0)
    loads = np.linspace(1000.0, 1.0, 50)
    ratios, powers = zip(*(study.cycling_power(load, 1000.0, 300.0, C_d) for load in loads), strict=True)
    assert ratios == pytest.approx(loads / 1000.0)
    assert (np.diff(powers) < 0.0).all()  # less power for less load
    cop = loads / np.array(powers)
    assert (np.diff(cop) <= 1e-12).all()  # and never a better COP than at the floor
    assert cop[-1] / cop[0] == pytest.approx(1.0 - C_d * (1.0 - ratios[-1]))


def test_only_the_floor_is_met_by_cycling(monkeypatch: pytest.MonkeyPatch) -> None:
    """A unit that is off for another reason, or runs short of the load, is made up by resistance heat."""
    row = {"frost_capacity_factor [-]": 1.0, "Q_min [W]": np.nan}
    off = row | {"hp_is_on": False, "failure_reason": "discharge_temp_above_max", "Q_ref_iu [W]": 0.0, "E_tot [W]": 0.0}
    short = row | {"hp_is_on": True, "failure_reason": "none", "Q_ref_iu [W]": -500.0, "E_tot [W]": 250.0}
    answers = {-10.0: off, 0.0: short}

    class Unit:
        hp_capacity = 4000.0

        def __init__(self, **_: object) -> None: ...

        def analyze_steady(self, Q_r_iu: float, T0: float, **_: object) -> dict:
            return answers[T0] | {"Q_request [W]": Q_r_iu}

    monkeypatch.setattr(study, "AirSourceHeatPump", Unit)
    weather = pd.concat([_one_bin(-10.0, 0.8, 1), _one_bin(0.0, 0.8, 1)])
    rows = study.bin_results(weather, "denver", "none")
    assert (rows.cycling_hours == 0).all() and (rows.cycling_load_kWh == 0.0).all()
    for T_out, answer in answers.items():
        load = 4.0 * (study.T_BALANCE - T_out) / (study.T_BALANCE - study.SITES["denver"]["T_design"])
        found = rows[np.isclose(rows.load_kWh, load)]
        assert len(found) == len(study.C_D)
        assert found.hp_electricity_kWh.tolist() == [answer["E_tot [W]"] / 1000.0] * 2
        assert found.backup_kWh.to_numpy() == pytest.approx(load + answer["Q_ref_iu [W]"] / 1000.0)


def test_weather_bins_cover_the_same_hours_under_both_readings() -> None:
    bins = pd.read_csv(study.WEATHER_BINS)
    assert set(bins.site) == set(study.SITES) and set(bins.humidity) == set(study.HUMIDITY_READINGS)
    hours = bins.groupby(["site", "humidity"]).hours.sum().unstack()
    assert (hours["dew_point"] == hours["relative_humidity"]).all()
    assert ((bins.T_out_C < study.T_BALANCE) & (bins.RH > 0.0) & (bins.RH <= 1.0)).all()
    # Read from the dew point (over water), cold air is more humid over ice than the column says.
    cold = bins[bins.T_out_C < -10.0]
    mean = (cold.RH * cold.hours).groupby([cold.site, cold.humidity]).sum() / cold.groupby(
        ["site", "humidity"]
    ).hours.sum()
    for site in study.SITES:
        assert mean[site, "dew_point"] > mean[site, "relative_humidity"] + 0.08


# ---------------------------------------------------------------------------
# the page quotes the study
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "title, column",
    [
        ("COP multiplier at the estimated coil temperature with a frost-point band of 0 / 3 / 6 K", "cop_multiplier"),
        (
            "Capacity multiplier at the estimated coil temperature with a frost-point band of 0 / 3 / 6 K",
            "capacity_multiplier",
        ),
    ],
)
def test_page_tables_of_the_multipliers(page: str, multipliers: pd.DataFrame, title: str, column: str) -> None:
    rows = _table(page, title)
    assert rows["Outdoor"] == [f"{100.0 * rh:.0f} %" for rh in RH_COLUMNS]
    assert [_value(label.removesuffix(" °C")) for label in list(rows)[1:]] == list(T_ROWS)
    for label, cells in list(rows.items())[1:]:
        T_out = _value(label.removesuffix(" °C"))
        for cell, humidity in zip(cells, RH_COLUMNS, strict=True):
            quoted = cell.split(" / ")
            assert len(quoted) == 3, cell
            for figure, band in zip(quoted, ("0", "3", "6"), strict=True):
                row = multipliers[
                    (multipliers.band == band)
                    & (multipliers.T_out_C == T_out)
                    & ((multipliers.RH - humidity).abs() < 1e-9)
                ]
                assert len(row) == 1
                _quotes(figure, float(row[column].iloc[0]), f"frost.rst, {title}: {label}, {humidity:.0%}, {band} K")


def test_page_sentences_on_the_multipliers(page: str, multipliers: pd.DataFrame) -> None:
    RH_room, T_room, humid, T_low, T_high, RH_low, RH_high, largest, T_largest, RH_largest = _sentence(
        page,
        "In air as humid as a test room ({} % and more) down to {} °C, bands of 0 K and 3 K give the same figures, "
        "and a band of 6 K differs from them by at most {} in the COP multiplier. On the whole grid, {} to {} °C and "
        "{} to {} %, the largest difference from 3 K is {}, with a band of 0 K at {} °C and {} %",
    )
    cop = multipliers.pivot_table(index=["T_out_C", "RH"], columns="band", values="cop_multiplier")
    T_out, RH = cop.index.get_level_values("T_out_C"), cop.index.get_level_values("RH")
    # The grid the page names is the grid of the study.
    assert (T_out.min(), T_out.max()) == (_value(T_low), _value(T_high))
    assert (RH.min(), RH.max()) == (_value(RH_low) / 100.0, _value(RH_high) / 100.0)
    test_room = cop[(T_out >= _value(T_room)) & (_value(RH_room) / 100.0 - 1e-9 <= RH)]
    assert len(test_room) == 26 * 4
    assert (test_room["0"] - test_room["3"]).abs().max() < 1e-12
    _quotes(humid, (test_room["6"] - test_room["3"]).abs().max(), "frost.rst, 6 K against 3 K in humid air")
    from_default = pd.concat([(cop["0"] - cop["3"]).abs(), (cop["6"] - cop["3"]).abs()], axis=1, keys=["0", "6"])
    _quotes(largest, from_default.to_numpy().max(), "frost.rst, largest difference of the COP multiplier")
    assert from_default["0"].max() > from_default["6"].max() + 0.01
    assert from_default["0"].idxmax() == (_value(T_largest), _value(RH_largest) / 100.0)


def test_page_table_and_sentences_of_the_season(page: str, season: pd.DataFrame) -> None:
    rows = _table(page, "Electricity of a heating season against a band of 3 K")
    assert list(rows)[1:] == list(SITE_ROWS)
    assert rows["Site (ASHRAE 169 zone)"] == [
        "Heating hours (below −10 °C)",
        "Seasonal COP, 3 K",
        "Seasonal COP, 3 K, C_d = 0",
        "No band (%)",
        "0 K (%)",
        "6 K (%)",
    ]
    bins = pd.read_csv(study.WEATHER_BINS)
    # The table is that of C_d = 0.25 but for one column.
    assert "with C_d = 0.25 except where noted" in page and study.C_D == (0.25, 0.0)
    assert "(humidity read from the dew point / from the relative-humidity column)" in page
    assert tuple(study.HUMIDITY_READINGS) == ("dew_point", "relative_humidity")
    season, lossless = season[season.C_d == 0.25], season[season.C_d == 0.0]
    spans: dict[str, list[float]] = {"band": [], "none": [], "reading": []}
    for label, site in SITE_ROWS.items():
        hours, cop, cop_lossless, *against = rows[label]
        zone = label.split("(")[1].split(",")[0]
        assert zone == study.SITES[site]["zone"]
        weather = bins[(bins.site == site) & (bins.humidity == "dew_point")]
        total, cold = hours.replace(")", "").split(" (")
        assert _value(total) == weather.hours.sum() and _value(cold) == weather[weather.T_out_C < -10.0].hours.sum()
        at = {(r.humidity, r.band): r for r in season[season.site == site].itertuples()}
        for figure, reading in zip(cop.split(" / "), study.HUMIDITY_READINGS, strict=True):
            _quotes(figure, at[reading, "3"].scop_system, f"frost.rst, seasonal COP at {site}, {reading}")
        without = {r.humidity: r for r in lossless[(lossless.site == site) & (lossless.band == "3")].itertuples()}
        for figure, reading in zip(cop_lossless.split(" / "), study.HUMIDITY_READINGS, strict=True):
            _quotes(figure, without[reading].scop_system, f"frost.rst, seasonal COP at {site}, {reading}, C_d = 0")
        for cell, band in zip(against, ("none", "0", "6"), strict=True):
            for figure, reading in zip(cell.split(" / "), study.HUMIDITY_READINGS, strict=True):
                value = at[reading, band].electricity_vs_default_pct
                _quotes(figure.replace("+", ""), value, f"frost.rst, {site}, band {band}, {reading}")
                spans["none" if band == "none" else "band"].append(value)
        both = [at[reading, "3"].electricity_kWh for reading in study.HUMIDITY_READINGS]
        spans["reading"].append(100.0 * (1.0 - both[1] / both[0]))

    low, high = _sentence(page, "a band of 0 or 6 K moves a season's electricity by {} to +{} % against 3 K")
    _quotes(low, min(spans["band"]), "frost.rst, least effect of the band")
    _quotes(high, max(spans["band"]), "frost.rst, largest effect of the band")
    least, most = _sentence(
        page,
        "and dropping the band (the fixed losses in any air below 5 °C, the default) by +{} to +{} %",
    )
    _quotes(least, min(spans["none"]), "frost.rst, least effect of dropping the band")
    _quotes(most, max(spans["none"]), "frost.rst, largest effect of dropping the band")
    # The default takes the most electricity of the four settings (#280).
    assert DefrostModel().frost_point_band_K is None
    for _, part in season.groupby(["site", "humidity"]):
        assert part.set_index("band").electricity_kWh.idxmax() == "none"
    assert "The default is the most pessimistic of the four settings at every site and reading." in re.sub(
        r"\s+", " ", page
    )
    readings = _sentence(page, "moves it by as much: {} % (Denver), {} % (Helena) and {} % (Fairbanks) with 3 K")
    for figure, value, site in zip(readings, spans["reading"], SITE_ROWS.values(), strict=True):
        _quotes(figure, value, f"frost.rst, effect of the humidity reading at {site}")


def test_page_sentences_on_the_cycling_and_the_resistance_heat(page: str, season: pd.DataFrame) -> None:
    reference = _sentence(page, "The table takes {}, the default for heating with a variable-speed unit")
    lossless = _sentence(page, "and shows the seasonal COP without that loss, ``C_d = {}``, beside it")
    assert tuple(_value(cell) for cell in reference + lossless) == study.C_D
    assert "``PLF = 1 − C_d(1 − CR)``" in page
    band, *shares = _sentence(
        page,
        "With a band of {} K the loads met by cycling are {} % (Denver), {} % (Helena) and {} % (Fairbanks) of the "
        "season's",
    )
    assert band == study.DEFAULT_BAND
    share = 100.0 * season.cycling_load_kWh / season.load_kWh
    for figure, site in zip(shares, SITE_ROWS.values(), strict=True):
        for value in share[(season.site == site) & (season.band == band)]:  # either reading and coefficient
            _quotes(figure, value, f"frost.rst, load met by cycling at {site}")
    backup = (100.0 * season.backup_kWh / season.load_kWh).groupby(season.site).max()
    fairbanks, elsewhere = _sentence(
        page, "That is at most {} % of the season's load in Fairbanks and below {} % in Denver and Helena"
    )
    _quotes(fairbanks, backup["fairbanks"], "frost.rst, resistance heat in Fairbanks")
    assert backup[["denver", "helena"]].max() < _value(elsewhere)

    loss, points = _sentence(
        page,
        "The loss at the starts lowers the seasonal COP by up to {} and changes the effect of a band by at most {} "
        "percentage points",
    )
    index = ["site", "humidity", "band"]
    with_loss, without = (season[season.C_d == C_d].set_index(index) for C_d in study.C_D)
    _quotes(loss, (without.scop_system - with_loss.scop_system).max(), "frost.rst, COP lost at the starts")
    effect = without.electricity_vs_default_pct - with_loss.electricity_vs_default_pct
    _quotes(points, effect.abs().max(), "frost.rst, effect of the starts on that of a band")


def test_page_sentence_on_the_resistance_heat_in_the_coldest_hours(page: str) -> None:
    """In Fairbanks the discharge limit takes the coldest hours, with 3 K and the dew-point reading."""
    band, held, stopped, share, T_class = _sentence(
        page,
        "With {} K and the dew-point reading, in Fairbanks the discharge limit begins to hold the unit (R32) below the "
        "load at {} °C and stops it at {} °C, the coldest hours of the year, and resistance heat carries {} % of the "
        "load below {} °C.",
    )
    assert band == study.DEFAULT_BAND
    by_class = pd.read_csv(RESULTS / "seasonal_by_temperature.csv", dtype={"band": str})
    classes = by_class.query("site == 'fairbanks' and humidity == 'dew_point' and band == @band")
    coldest = classes[classes["class"] == f"below {_value(T_class):g}"]
    assert tuple(coldest.C_d) == study.C_D
    for value in 100.0 * coldest.backup_kWh / coldest.load_kWh:
        _quotes(share, value, "frost.rst, resistance heat in the coldest hours")
    bins = pd.read_csv(study.WEATHER_BINS).query("site == 'fairbanks' and humidity == 'dew_point'")
    at = {T: study.bin_results(bins[bins.T_out_C == T], "fairbanks", band) for T in (-26.0, -27.0, -37.0, -38.0)}
    assert _value(held) == -27.0 and at[-26.0].backup_kWh.max() < 1e-9 < at[-27.0].backup_kWh.max()
    assert _value(stopped) == -38.0 == bins.T_out_C.min()
    assert at[-37.0].hp_heat_kWh.min() > 0.0 == at[-38.0].hp_heat_kWh.max()


def test_page_statement_on_the_cop_of_the_floor(page: str) -> None:
    """ "at a lower COP than with more air at the same compressor speed": the floor against 20 % more heat."""
    assert "at a lower COP than with more air at the same compressor speed" in re.sub(r"\s+", " ", page)
    unit = AirSourceHeatPump()
    condition = {"T0": 10.0, "T_a_room": study.T_ROOM, "RH_out": 0.5}
    q_min = unit.analyze_steady(Q_r_iu=-500.0, **condition)["Q_min [W]"]
    floor, more = (unit.analyze_steady(Q_r_iu=-factor * q_min, **condition) for factor in (1.001, 1.2))
    assert floor["cmp_rpm [rpm]"] == pytest.approx(more["cmp_rpm [rpm]"], rel=1e-6)
    assert min(more[key] / floor[key] for key in ("dV_iu_a [m3/s]", "dV_ou_a [m3/s]")) > 1.2
    assert abs(more["Q_ref_iu [W]"]) / more["E_tot [W]"] > 1.2 * abs(floor["Q_ref_iu [W]"]) / floor["E_tot [W]"]


def test_page_statement_on_a_duty_below_the_reported_least(page: str) -> None:
    """The floor of the study is the reported ``Q_min [W]``, and in some bins the unit runs at a smaller duty.

    The bin with the largest gap, 7 °C and saturated air. Once the search reports the least duty that runs, this
    fails: take the paragraph out of the page and the sentence out of the study's docstring.
    """
    (smaller,) = _sentence(
        page,
        "In some hours the unit still runs at a duty up to {} % smaller, with less indoor air and a lower COP",
    )
    bins = pd.read_csv(study.WEATHER_BINS)
    assert ((bins.T_out_C == 7.0) & (bins.RH == 1.0)).any()
    unit = AirSourceHeatPump()
    condition = {"T0": 7.0, "T_a_room": study.T_ROOM, "RH_out": 1.0}
    q_min = unit.analyze_steady(Q_r_iu=-500.0, **condition)["Q_min [W]"]
    floor, below, off = (
        unit.analyze_steady(Q_r_iu=-factor * q_min, **condition)
        # It runs and it stops at the two ends of what rounds to the quoted percentage.
        for factor in (1.001, 1.0 - (_value(smaller) - 0.5) / 100.0, 1.0 - (_value(smaller) + 0.5) / 100.0)
    )
    assert floor["hp_is_on"] and below["hp_is_on"] and below["failure_reason"] == "none"
    assert not off["hp_is_on"] and off["failure_reason"] == "compressor_min_speed"
    assert below["dV_iu_a [m3/s]"] < floor["dV_iu_a [m3/s]"]
    assert abs(below["Q_ref_iu [W]"]) / below["E_tot [W]"] < abs(floor["Q_ref_iu [W]"]) / floor["E_tot [W]"]


def test_page_sentence_on_the_two_readings_in_cold_air(page: str) -> None:
    T_cell, from_dew_point, threshold, from_column = _sentence(
        page,
        "Below {} °C in Fairbanks {} % of the hours are at {} % or more under the first reading and {} % under "
        "the second",
    )
    bins = pd.read_csv(study.WEATHER_BINS)
    cold = bins[(bins.site == "fairbanks") & (bins.T_out_C < _value(T_cell))]
    assert cold.groupby("humidity").hours.sum().nunique() == 1
    shares = {
        reading: 100.0 * part[_value(threshold) / 100.0 - 1e-9 <= part.RH].hours.sum() / part.hours.sum()
        for reading, part in cold.groupby("humidity")
    }
    _quotes(from_dew_point, shares["dew_point"], "frost.rst, humid cold hours in Fairbanks from the dew point")
    _quotes(from_column, shares["relative_humidity"], "frost.rst, humid cold hours in Fairbanks from the RH column")


def test_page_statements_about_humidity_over_ice_and_the_onset(page: str) -> None:
    over_water, T_cell, over_ice = _sentence(page, "{} % over water at {} °C is {} % over ice")
    T = _value(T_cell)
    vapour = _value(over_water) / 100.0 * float(study._vapour_pressure_over_water(np.array([T]))[0])
    _quotes(over_ice, 100.0 * vapour / study._model_saturation_pressure(T), "frost.rst, relative humidity over ice")
    (onset,) = _sentence(page, "the frost point reaches the estimated coil temperature at {} % at 0 °C")
    coil = 0.82 * 0.0 - 8.589
    humidity = _value(onset) / 100.0
    # The quoted humidity, to its last digit, brackets the one whose frost point is the coil temperature.
    assert (
        frost_point(0.0, humidity_ratio(0.0, humidity - 0.005))
        < coil
        < frost_point(0.0, humidity_ratio(0.0, humidity + 0.005))
    )
    banded = DefrostModel(coil_temperature="correlation", frost_point_band_K=3.0)
    assert banded.frost_state(0.0, humidity + 0.005).active
    assert not banded.frost_state(0.0, humidity - 0.005).active
