"""The frost page quotes the default machines: these tests keep the figures the model's (#208).

``docs/source/concepts/shared/frost.rst`` ("Frost and defrost": the adjustment the two air-source models share,
then a section for each) carries tables and sentences with numbers computed from a bare ``AirSourceHeatPump()``
and ``AirSourceHeatPumpBoiler()``. The default machine has changed several
times (catalogue inputs, R290 for the boiler, the compressor map) and the
boiler's table was left behind once. Every figure of the page is read
off the page here and compared with what the model returns, as
``tests/test_fan_control_page.py`` does for the fan section.

A quoted figure passes if it is a rounding of the model's value: half a unit
of its last digit, plus a tenth for the last digits of a solve that differ
between platforms. Figures of the frost model alone (no cycle solve) are
checked the same way.
"""

from __future__ import annotations

import json
import math
import re
import warnings
from pathlib import Path

import numpy as np
import pytest

import tmhp.defrost
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import sentence as _sentence
from tests._docs_figures import table as _table
from tests._docs_figures import value as _value
from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler
from tmhp.defrost import DefrostModel, frost_point, humidity_ratio

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"
DEFAULT = DefrostModel()
#: EnergyPlus as published: its coil-temperature correlation, a switch at the outdoor limit, the fixed losses
#: whatever the air deposits.
ENERGYPLUS = DefrostModel(coil_temperature="correlation")
#: The frost-point band of earlier releases, at the evaporating temperature.
BAND = DefrostModel(frost_point_band_K=3.0)


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _build(cls, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return cls(**kwargs)


@pytest.fixture(scope="module")
def frost_page() -> str:
    return (DOCS / "concepts" / "shared" / "frost.rst").read_text()


@pytest.fixture(scope="module")
def ashpb_page() -> str:
    """The ASHPB theory page, which keeps the wet outdoor coil."""
    return (DOCS / "concepts" / "models" / "ashpb.rst").read_text()


def _cop_multiplier(frost) -> float:
    return frost.capacity_multiplier / (frost.power_multiplier + frost.defrost_fraction)


# ---------------------------------------------------------------------------
# The shared adjustment and the ASHP's section of frost.rst
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def ashp() -> AirSourceHeatPump:
    return _build(AirSourceHeatPump)


@pytest.fixture(scope="module")
def ashp_correlation() -> AirSourceHeatPump:
    """The default unit with the coil temperature EnergyPlus estimates at every operating point."""
    return _build(AirSourceHeatPump, defrost=ENERGYPLUS)


def _ashp_row(model: AirSourceHeatPump, request: float, T0: float, T_a_room: float = 20.0, **kwargs) -> dict:
    row = model.analyze_steady(Q_r_iu=-request, T0=T0, T_a_room=T_a_room, return_dict=True, **kwargs)
    assert row["failure_reason"] == "none" and row["Q_unmet [W]"] == 0.0
    return row


#: The columns of the adjustment table, in their order, with what each quotes from a frost state.
ADJUSTMENT_COLUMNS = {
    "Time in defrost": lambda frost: frost.defrost_fraction,
    "Capacity multiplier": lambda frost: frost.capacity_multiplier,
    "Power multiplier": lambda frost: frost.power_multiplier,
    "COP multiplier": _cop_multiplier,
}
#: The paragraph after the table, whole.
ADJUSTMENT_TEXT = (
    "The frost point of that air is {} °C. A coil at or above it collects nothing: :math:`\\Delta\\omega` is at its "
    "floor of 10\\ :sup:`−6`, and only the fixed losses remain (the COP multiplier {}). EnergyPlus corrects only a coil "
    "below 0 °C. That limit would put a step into what the search minimizes, so here the correction goes on for a "
    "warmer coil. {} °C is the estimated coil temperature at {} °C."
)


def test_ashp_table_of_the_adjustment_by_coil_temperature(frost_page: str) -> None:
    rows = _table(frost_page, "Frost adjustment at 2 °C and 84 % relative humidity, by coil temperature")
    # The header and its columns in their order, then the coil temperatures.
    assert list(rows)[0] == "Coil [°C]" and rows["Coil [°C]"] == list(ADJUSTMENT_COLUMNS)
    assert list(rows)[1:] == ["2", "0", "−2", "−4", "−6.9", "−10"]
    correlation = 0.82 * 2.0 - 8.589
    for label, cells in list(rows.items())[1:]:
        coil = correlation if label == "−6.9" else _value(label)
        frost = DEFAULT.frost_state(2.0, 0.84, T_coil_C=coil)
        for cell, (name, quoted) in zip(cells, ADJUSTMENT_COLUMNS.items(), strict=True):
            _quotes(cell, quoted(frost), f"frost.rst, ASHP frost adjustment at a {label} °C coil, {name}")
    point, floor, coil, outdoor = _sentence(frost_page, ADJUSTMENT_TEXT)
    assert _value(outdoor) == 2.0  # the air of the table
    _quotes(point, frost_point(2.0, humidity_ratio(2.0, 0.84)), "frost.rst, ASHP frost point at 2 °C / 84 %")
    # The fixed losses alone from the frost point up, through 0 degC.
    for at in (frost_point(2.0, humidity_ratio(2.0, 0.84)), 0.0):
        _quotes(
            floor, _cop_multiplier(DEFAULT.frost_state(2.0, 0.84, T_coil_C=at)), f"frost.rst, ASHP fixed losses at {at}"
        )
    # Continuous in the coil temperature at 0 degC, where EnergyPlus would switch.
    above, under = (_cop_multiplier(DEFAULT.frost_state(2.0, 0.84, T_coil_C=d)) for d in (1e-6, -1e-6))
    assert abs(above - under) < 1e-4
    _quotes(coil, correlation, "frost.rst, ASHP estimated coil temperature at 2 °C")


#: The load table: the unit and room, the caption's humidity and coil, and the paragraph after it.
LOAD_TABLE = (
    "The default {} kW unit against a {} °C room: .. list-table:: System COP under frost, by load ({} % relative "
    "humidity), wet outdoor coil"
)
#: What the chart that opens the page shows, in the sentence under it and in its description.
HUMIDITY_AT_TWO = "at 2 °C the ASHP's is {} at {} % humidity and {} at {} %."
OPENING_ALT = (
    "At {} °C and {} % humidity the ASHP falls from {} to {} and spends {} % of the time defrosting; the ASHPB falls "
    "from {} to {} with {} %."
)


def test_the_opening_chart_shows_what_the_page_says_of_it(frost_page: str, ashp: AirSourceHeatPump) -> None:
    chart = json.loads((DOCS / "_static" / "data" / "figures" / "frost-cop.json").read_text())
    rows = {tuple(row[:3]): row[3:] for row in chart["table"]["rows"]}
    dry, dry_RH, humid, humid_RH = _sentence(frost_page, HUMIDITY_AT_TWO)
    for cell, humidity in ((dry, dry_RH), (humid, humid_RH)):
        _quotes(cell, rows["ASHP", f"{humidity} %", 2.0][1], f"frost.rst, COP with frost at {humidity} %")
    T0, humidity, *figures = _sentence(frost_page, OPENING_ALT)
    shown = [*rows["ASHP", f"{humidity} %", _value(T0)], *rows["ASHPB", f"{humidity} %", _value(T0)]]
    for cell, figure in zip(figures, shown, strict=True):
        _quotes(cell, figure, "frost.rst, description of the opening chart")
    # The chart is the model's.
    row = _ashp_row(ashp, 3000.0, 2.0, RH_out=_value(humid_RH) / 100.0)
    _quotes(humid, row["cop_sys [-]"], "frost.rst, COP with frost in humid air")


#: The part-load rule both models share, stated once on the page.
FIXED_LOSSES = (
    "The fixed losses ({} % of the capacity, {} % of the power) apply at every load; only the deposition follows the "
    "coil."
)
LOAD_TEXT = (
    "A 0.5 kW request has no operating point at any of the four temperatures, so the unit is off for it ("
    ":mod:`tmhp.min_capacity`). The least heat the search finds the compressor to deliver at its speed floor, as the "
    "mean over its own frost (``Q_min [W]``), is {}, {}, {} and {} kW at {}, {}, {} and {} °C."
)


def _fixed_factors() -> tuple[float, float]:
    """What a frosted coil keeps of its capacity and its power without the defrost time.

    A coil above the frost point carries only the fixed losses and the defrost time of the humidity floor; the
    multipliers are the fixed factors times ``1 - t_frac``, so dividing that out leaves the factors themselves.
    """
    frost = DEFAULT.frost_state(2.0, 0.84, T_coil_C=2.0)
    running = 1.0 - frost.defrost_fraction
    return frost.capacity_multiplier / running, frost.power_multiplier / running


def _fixed_losses_percent() -> tuple[float, float]:
    """The fixed losses of a frosted coil, % of the capacity and of the power."""
    capacity, power = _fixed_factors()
    return 100.0 * (1.0 - capacity), 100.0 * (1.0 - power)


#: The coil temperature of an averaged row, by the coil-temperature setting.
AVERAGED_COIL = (
    "``T_frost_coil [°C]`` is the coil temperature they were evaluated at. With the default "
    '``coil_temperature="evaporating"`` that is the row\'s own ``T_ref_evap_sat [°C]``; with '
    '``DefrostModel(coil_temperature="correlation")`` it is the correlation\'s :math:`{}\\,T_{out} - {}`, whatever '
    "the row evaporates at."
)


def test_averaged_row_coil_follows_the_coil_temperature_setting(frost_page: str) -> None:
    """The evaporating temperature is the row's coil only by default; the solved rows are checked in the tables."""
    slope, offset = _sentence(frost_page, AVERAGED_COIL)
    assert DEFAULT.coil_temperature == "evaporating"
    assert DEFAULT.coil_temperature_C(2.0, -3.0) == -3.0  # the operating point's own evaporating temperature
    for T_out in (2.0, -7.0):
        expected = _value(slope) * T_out - _value(offset)
        assert ENERGYPLUS.coil_temperature_C(T_out, -3.0) == pytest.approx(expected, abs=1e-12)


def test_fixed_losses_of_the_frosted_coil(frost_page: str) -> None:
    """The part-load rule of both models: the fixed losses at every load, only the deposition follows the coil."""
    capacity_loss, power_loss = _sentence(frost_page, FIXED_LOSSES)
    for cell, loss in zip((capacity_loss, power_loss), _fixed_losses_percent(), strict=True):
        _quotes(cell, loss, "frost.rst, fixed losses of the frosted coil [%]")


#: The dry-air paragraph: the frosted-coil multipliers are what a coil keeps; the fixed losses are the rest.
DRY_AIR = (
    "The frosted-coil multipliers {} and {} apply whenever the outdoor air is below the limit, whatever its "
    "humidity, as in EnergyPlus. They are the fractions of capacity and power that a coil keeps, on average, with "
    "the frost it carries between two defrosts; the rest, {} % and {} %, are the fixed losses."
)


def test_dry_air_paragraph_gives_what_a_frosted_coil_keeps_and_loses(frost_page: str) -> None:
    """0.875 and 0.954 multiply the capacity and the power; 12.5 % and 4.6 % are what they take away."""
    capacity, power, capacity_loss, power_loss = _sentence(frost_page, DRY_AIR)
    fixed_capacity, fixed_power = _fixed_factors()
    _quotes(capacity, fixed_capacity, "frost.rst, dry air, capacity factor")
    _quotes(power, fixed_power, "frost.rst, dry air, power factor")
    for cell, loss in zip((capacity_loss, power_loss), _fixed_losses_percent(), strict=True):
        _quotes(cell, loss, "frost.rst, dry air, fixed losses [%]")


def test_ashp_table_of_the_system_cop_by_load(
    frost_page: str, ashp: AirSourceHeatPump, ashp_correlation: AirSourceHeatPump
) -> None:
    capacity, room, humidity = _sentence(frost_page, LOAD_TABLE)
    assert ashp.hp_capacity == 1000.0 * _value(capacity) and ashp.outdoor_wet_coil  # the default unit, wet coil
    assert _value(humidity) / 100.0 == ashp.defrost.RH_out
    T_room = _value(room)
    rows = _table(frost_page, "System COP under frost, by load (84 % relative humidity)")
    assert list(rows)[0] == "Request" and rows["Request"] == ["2 °C", "0 °C", "−7 °C", "−15 °C"]
    outdoor = (2.0, 0.0, -7.0, -15.0)
    correlation = ashp_correlation
    cases = {
        "3 kW": (ashp, 3000.0, "cop_sys [-]"),
        "2 kW": (ashp, 2000.0, "cop_sys [-]"),
        '2 kW, ``coil_temperature="correlation"``': (correlation, 2000.0, "cop_sys [-]"),
        "1 kW": (ashp, 1000.0, "cop_sys [-]"),
        "0.5 kW": (ashp, 500.0, "cop_sys [-]"),
        "``T_frost_coil [°C]`` at 3 kW": (ashp, 3000.0, "T_frost_coil [°C]"),
        "``T_frost_coil [°C]`` at 1 kW": (ashp, 1000.0, "T_frost_coil [°C]"),
    }
    assert list(rows)[1:] == list(cases)
    for label, (model, request, key) in cases.items():
        for cell, T0 in zip(rows[label], outdoor, strict=True):
            if label == "0.5 kW":
                continue  # off, checked after the loop
            row = _ashp_row(model, request, T0, T_room)
            _quotes(cell, row[key], f"frost.rst, ASHP COP by load, {label} at {T0} °C")
            if model is ashp:
                assert row["T_frost_coil [°C]"] == row["T_ref_evap_sat [°C]"]
            else:  # the estimated coil temperature, whatever the row evaporates at (the averaged row)
                assert row["T_frost_coil [°C]"] == pytest.approx(_correlation_coil(T0), abs=1e-12)
                assert abs(row["T_frost_coil [°C]"] - row["T_ref_evap_sat [°C]"]) > 0.1, (label, T0)
            assert row["capacity_clamped"] is None, (label, T0)
    # 0.5 kW has no operating point (#278): the unit is off, and the page quotes the least floor delivery.
    assert rows["0.5 kW"] == ["off"] * 4
    *quoted, T_2, T_0, T_7, T_15 = _sentence(frost_page, LOAD_TEXT)
    assert len(outdoor) == 4  # "at any of the four temperatures"
    assert tuple(_value(cell) for cell in (T_2, T_0, T_7, T_15)) == outdoor  # the temperatures, in their order
    for cell, T0 in zip(quoted, outdoor, strict=True):
        row = ashp.analyze_steady(Q_r_iu=-500.0, T0=T0, T_a_room=T_room, return_dict=True)
        assert row["failure_reason"] == "compressor_min_speed" and row["capacity_clamped"] == "min"
        assert row["Q_ref_iu [W]"] == 0.0 and row["Q_unmet [W]"] == 500.0
        _quotes(cell, row["Q_min [W]"] / 1000.0, f"frost.rst, ASHP least floor delivery under frost at {T0} °C")


#: The coil a unit at its capacity ceiling frosts at, by the coil-temperature setting, and the ceiling of each.
CEILING_TEXT = (
    "A unit running at its capacity ceiling frosts, whatever was asked, at the evaporating temperature of the ceiling "
    'machine by default, and at the estimated coil temperature with ``DefrostModel(coil_temperature="correlation")``. '
    ":meth:`~tmhp.AirSourceHeatPump.max_capacity` reports that ceiling (``Q_max [W]``, with the frost-free one as "
    "``Q_max_frost_free [W]`` and its coil as ``T_frost_coil [°C]``): at {} °C a mean of {} kW from a frost-free "
    "{} kW, the coil at {} °C; with the estimated coil temperature, {} °C, a mean of {} kW."
)


def test_ashp_ceiling_under_frost(
    frost_page: str, ashp: AirSourceHeatPump, ashp_correlation: AirSourceHeatPump
) -> None:
    """The ceiling's coil by the coil-temperature setting: the ceiling machine's evaporating temperature by default,
    the estimated coil temperature otherwise; a request above the ceiling runs there with that coil (whatever was
    asked)."""
    T0, mean, frost_free, coil, correlation_coil, correlation_mean = _sentence(frost_page, CEILING_TEXT)
    T0 = _value(T0)
    # The default setting: the coil is the ceiling machine's own evaporating temperature.
    assert ashp.defrost.coil_temperature == "evaporating"
    ceiling = ashp.max_capacity(T0=T0, T_a_room=20.0, mode="heating")
    _quotes(mean, ceiling["Q_max [W]"] / 1000.0, "frost.rst, ASHP heating ceiling at 2 °C")
    _quotes(frost_free, ceiling["Q_max_frost_free [W]"] / 1000.0, "frost.rst, ASHP frost-free heating ceiling at 2 °C")
    _quotes(coil, ceiling["T_frost_coil [°C]"], "frost.rst, ASHP coil of the heating ceiling at 2 °C")
    assert ceiling["T_frost_coil [°C]"] == ceiling["T_ref_evap_sat [°C]"]
    # The estimated coil temperature: the same frost-free ceiling, frosted at 0.82 T_out - 8.589 instead of the
    # ceiling machine's evaporating temperature.
    assert ashp_correlation.defrost.coil_temperature == "correlation"
    at_correlation = ashp_correlation.max_capacity(T0=T0, T_a_room=20.0, mode="heating")
    _quotes(
        frost_free,
        at_correlation["Q_max_frost_free [W]"] / 1000.0,
        "frost.rst, ASHP frost-free heating ceiling at 2 °C, estimated coil temperature",
    )
    _quotes(correlation_coil, at_correlation["T_frost_coil [°C]"], "frost.rst, ASHP ceiling coil, correlation")
    assert at_correlation["T_frost_coil [°C]"] == pytest.approx(_correlation_coil(T0), abs=1e-12)
    assert abs(at_correlation["T_frost_coil [°C]"] - at_correlation["T_ref_evap_sat [°C]"]) > 0.1
    _quotes(correlation_mean, at_correlation["Q_max [W]"] / 1000.0, "frost.rst, ASHP heating ceiling, correlation")
    # Whatever was asked: a request above the ceiling runs at the ceiling, frosted at the ceiling's coil.
    for model, top in ((ashp, ceiling), (ashp_correlation, at_correlation)):
        row = model.analyze_steady(Q_r_iu=-9000.0, T0=T0, T_a_room=20.0, return_dict=True)
        assert row["capacity_clamped"] == "max" and row["Q_ref_iu [W]"] == pytest.approx(top["Q_max [W]"], rel=1e-9)
        assert row["T_frost_coil [°C]"] == pytest.approx(top["T_frost_coil [°C]"], abs=1e-9)


def test_ashp_step_of_the_energyplus_switch(frost_page: str, ashp: AirSourceHeatPump) -> None:
    onset, low, high, below, above = _sentence(
        frost_page,
        "The onset at {} °C is EnergyPlus' switch, a setting of the defrost controller and not the temperature at "
        "which a coil frosts over. The COP of the default ASHP at nameplate capacity steps from {} to {} between {} "
        "and {} °C.",
    )
    below, above = _value(below), _value(above)
    assert _value(onset) == ashp.defrost.T_out_max and below <= ashp.defrost.T_out_max < above
    at = {T0: _ashp_row(ashp, ashp.hp_capacity, T0) for T0 in (below, above)}
    _quotes(low, at[below]["cop_sys [-]"], f"frost.rst, ASHP EnergyPlus switch at {below} °C")
    _quotes(high, at[above]["cop_sys [-]"], f"frost.rst, ASHP EnergyPlus switch at {above} °C")
    assert at[below]["defrost_fraction [-]"] > 0.0 and at[above]["defrost_fraction [-]"] == 0.0
    # The ramp of earlier releases has no such step: at 5.0 degC its correction has not begun.
    ramp = _build(AirSourceHeatPump, defrost=DefrostModel(transition_K=3.0))
    assert _ashp_row(ramp, ramp.hp_capacity, 5.0)["defrost_fraction [-]"] == 0.0


def test_ashp_dry_air_paragraph(frost_page: str, ashp: AirSourceHeatPump) -> None:
    T_out, RH, load, point, coil, multiplier, share, cop, frost_free = _sentence(
        frost_page,
        "At {} °C and {} % relative humidity the air cannot deposit on the coil of the default ASHP delivering {} kW"
        ": its frost point, {} °C, is below the coil at {} °C. The correction still applies its COP multiplier "
        "of {}, with a defrost time of {} % of the runtime. The cycle then runs at the larger frost-free duty that "
        "mean needs, so the system COP falls further: {} against {} frost-free.",
    )
    T_out, RH, load = _value(T_out), _value(RH) / 100.0, 1000.0 * _value(load)
    row = _ashp_row(ashp, load, T_out, RH_out=RH)
    _quotes(point, frost_point(T_out, humidity_ratio(T_out, RH)), "frost.rst, ASHP frost point at −5 °C / 50 %")
    _quotes(coil, row["T_frost_coil [°C]"], "frost.rst, ASHP coil at −5 °C, 2 kW")
    assert frost_point(T_out, humidity_ratio(T_out, RH)) < row["T_frost_coil [°C]"]
    frost = DEFAULT.frost_state(T_out, RH, T_coil_C=row["T_frost_coil [°C]"])
    _quotes(multiplier, _cop_multiplier(frost), "frost.rst, ASHP COP multiplier in dry air")
    _quotes(share, 100.0 * row["defrost_fraction [-]"], "frost.rst, ASHP defrost time in dry air [%]")
    _quotes(cop, row["cop_sys [-]"], "frost.rst, ASHP COP in dry air")
    reference = _ashp_row(_build(AirSourceHeatPump, defrost=False), load, T_out, RH_out=RH)
    _quotes(frost_free, reference["cop_sys [-]"], "frost.rst, ASHP frost-free COP in dry air")
    # "falls further": the system COPs differ by more than the adjustment's multiplier.
    assert row["cop_sys [-]"] / reference["cop_sys [-]"] < _cop_multiplier(frost) - 0.01
    # "Air whose frost point is at or below the coil is not corrected, and the unit above draws the frost-free figure."
    banded = _ashp_row(_build(AirSourceHeatPump, defrost=BAND), load, T_out, RH_out=RH)
    assert banded["defrost_fraction [-]"] == 0.0
    assert banded["cop_sys [-]"] == pytest.approx(reference["cop_sys [-]"], rel=1e-9)


# ---------------------------------------------------------------------------
# ASHPB (the boiler's section of frost.rst; the wet outdoor coil of ashpb.rst)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def boilers() -> dict[str, AirSourceHeatPumpBoiler]:
    return {
        "default": _build(AirSourceHeatPumpBoiler),
        "frost_free": _build(AirSourceHeatPumpBoiler, defrost=False),
        "correlation": _build(AirSourceHeatPumpBoiler, defrost=ENERGYPLUS),
    }


#: The 8 kW table: the paragraph before it and its caption.
EIGHT_KW = (
    "The default {} kW unit delivering {} kW to a {} °C tank at {} % relative humidity (``defrost=False`` is the "
    "frost-free cycle; all with the wet outdoor coil, :ref:`ashpb-wet-outdoor-coil`): .. list-table:: The default {} "
    "kW unit delivering {} kW to a {} °C tank"
)
EIGHT_KW_ROWS = [
    "System COP, frost-free",
    "System COP, with frost and defrost",
    'System COP, ``coil_temperature="correlation"``',
    "``defrost_fraction [-]``",
    "``T_ref_evap_sat [°C]``, frost-free",
    "``T_ref_evap_sat [°C]``, with frost (``T_frost_coil``)",
    "Estimated coil temperature [°C]",
]


def _eight_kw(frost_page: str, boilers) -> tuple[float, float]:
    """The tank and the request of the 8 kW table, checked against its caption and the default unit."""
    capacity, request, tank, RH, *caption = _sentence(frost_page, EIGHT_KW)
    assert caption == [capacity, request, tank]
    default = boilers["default"]
    assert default.hp_capacity == 1000.0 * _value(capacity) and default.outdoor_wet_coil
    assert _value(RH) / 100.0 == default.defrost.RH_out
    return _value(tank), 1000.0 * _value(request)


def test_ashpb_table_by_outdoor_temperature(frost_page: str, boilers) -> None:
    tank, request = _eight_kw(frost_page, boilers)
    rows = _table(frost_page, "The default 15 kW unit delivering 8 kW to a 45 °C tank")
    assert list(rows) == ["Outdoor air", *EIGHT_KW_ROWS]  # the header, then the rows in their order
    assert rows["Outdoor air"] == ["7 °C", "4 °C", "2 °C", "0 °C", "−7 °C", "−15 °C"]
    for column, label in enumerate(rows["Outdoor air"]):
        T0 = _value(label.removesuffix(" °C"))
        point = {"T_tank_w": tank, "T0": T0, "Q_ref_tank": request}
        solved = {name: boilers[name].analyze_steady(**point) for name in ("default", "frost_free", "correlation")}
        for name, row in solved.items():
            assert row["failure_reason"] == "none" and row["capacity_clamped"] is None, (name, T0)
            assert row["Q_ref_tank [W]"] == pytest.approx(request, rel=1e-9)
        where = f"frost.rst, ASHPB 8 kW table at {label}"
        default, free = solved["default"], solved["frost_free"]
        _quotes(rows["System COP, frost-free"][column], free["cop_sys [-]"], f"{where}, frost-free")
        _quotes(rows["System COP, with frost and defrost"][column], default["cop_sys [-]"], f"{where}, with frost")
        _quotes(
            rows['System COP, ``coil_temperature="correlation"``'][column],
            solved["correlation"]["cop_sys [-]"],
            f"{where}, correlation",
        )
        _quotes(rows["``defrost_fraction [-]``"][column], default["defrost_fraction [-]"], f"{where}, defrost")
        _quotes(rows["``T_ref_evap_sat [°C]``, frost-free"][column], free["T_ref_evap_sat [°C]"], f"{where}, T_e")
        coil = rows["``T_ref_evap_sat [°C]``, with frost (``T_frost_coil``)"][column]
        _quotes(coil, default["T_ref_evap_sat [°C]"], f"{where}, T_e with frost")
        correlation = rows["Estimated coil temperature [°C]"][column]
        if T0 > 5.0:
            # Above the outdoor limit nothing frosts: no coil temperature to quote.
            assert correlation == "—" and default["defrost_fraction [-]"] == 0.0
        else:
            _quotes(correlation, 0.82 * T0 - 8.589, f"{where}, estimated coil temperature")
            # With the correlation the row's coil is the estimated one, not its evaporating temperature.
            coil_row = solved["correlation"]
            assert coil_row["T_frost_coil [°C]"] == pytest.approx(_correlation_coil(T0), abs=1e-12)
            assert abs(coil_row["T_frost_coil [°C]"] - coil_row["T_ref_evap_sat [°C]"]) > 0.1, T0
        assert default["T_frost_coil [°C]"] == default["T_ref_evap_sat [°C]"]


#: The light load and the ceiling under frost, two sentences and the one after.
LIGHT_LOAD = (
    "At {} kW the coil evaporates at the same {} °C at {} °C and frosts as much: the COP is {} with frost and {} "
    "frost-free (:ref:`part load <ashp-frost-load>`). Frost also lowers what the unit can deliver: at A2 against a {} °C "
    "tank the default unit reaches its speed ceiling at a frost-free {} kW, a mean of {} kW, which is what a {} kW "
    "request receives."
)


def test_ashpb_light_load_and_the_ceiling_under_frost(frost_page: str, boilers) -> None:
    tank, eight = _eight_kw(frost_page, boilers)
    light, coil, T0, frosted, frost_free, ceiling_tank, ceiling, mean, request = _sentence(frost_page, LIGHT_LOAD)
    point = {"T_tank_w": tank, "T0": _value(T0), "Q_ref_tank": 1000.0 * _value(light)}
    row, reference = boilers["default"].analyze_steady(**point), boilers["frost_free"].analyze_steady(**point)
    _quotes(frosted, row["cop_sys [-]"], "frost.rst, ASHPB light load")
    _quotes(coil, row["T_frost_coil [°C]"], "frost.rst, ASHPB light load, coil")
    _quotes(frost_free, reference["cop_sys [-]"], "frost.rst, ASHPB light load, frost-free")
    heavier = boilers["default"].analyze_steady(**{**point, "Q_ref_tank": eight})
    # "evaporates at the same temperature and frosts as much" as in the 8 kW table: both sit at the smallest approach.
    assert row["T_frost_coil [°C]"] == heavier["T_frost_coil [°C]"]
    assert row["defrost_fraction [-]"] == pytest.approx(heavier["defrost_fraction [-]"], rel=1e-9)
    assert row["defrost_fraction [-]"] > 0.0
    # The light load keeps the whole fixed loss on top of its deposition.
    fixed = DEFAULT.frost_state(2.0, 0.84, T_coil_C=2.0)  # a coil above the frost point: the fixed losses alone
    assert row["frost_capacity_factor [-]"] < fixed.capacity_multiplier
    assert row["frost_power_factor [-]"] < fixed.power_multiplier
    capacity_loss, power_loss = _sentence(frost_page, FIXED_LOSSES)
    for cell, loss in zip((capacity_loss, power_loss), _fixed_losses_percent(), strict=True):
        _quotes(cell, loss, "frost.rst, fixed losses the light load keeps [%]")

    asked = 1000.0 * _value(request)
    held = boilers["default"].analyze_steady(T_tank_w=_value(ceiling_tank), T0=2.0, Q_ref_tank=asked)  # A2
    assert held["capacity_clamped"] == "max" and held["capacity_binding"] == "compressor"
    assert held["cmp_rpm [rpm]"] == pytest.approx(60.0 * boilers["default"].rps_max, rel=1e-9)
    _quotes(ceiling, held["Q_ref_tank_frost_free [W]"] / 1000.0, "frost.rst, ASHPB A2 frost-free ceiling [kW]")
    _quotes(mean, held["Q_ref_tank [W]"] / 1000.0, "frost.rst, ASHPB A2 mean ceiling [kW]")
    assert held["Q_ref_tank [W]"] < asked < held["Q_ref_tank_frost_free [W]"]  # frost is what holds it short


#: The outdoor heat of an averaged row, with its two parts and the evaporator's heat.
OUTDOOR_HEAT = (
    "The default ASHPB delivering {} kW to a {} °C tank at {} °C and {} % takes up {} W: {} W while it heats, less {} W "
    "that the defrost gives back to the coil."
)
EVAPORATOR_HEAT = "``m_dot_ref`` times the enthalpy difference across the evaporator, {} W here:"
DEFROST_WORK = "the work the flow does not carry, {} W here, is destroyed at the outdoor coil:"


def test_the_outdoor_heat_of_an_averaged_row(frost_page: str, boilers) -> None:
    request, tank, T0, RH, net, heating, defrost = _sentence(frost_page, OUTDOOR_HEAT)
    row = boilers["default"].analyze_steady(
        T_tank_w=_value(tank), T0=_value(T0), Q_ref_tank=1000.0 * _value(request), RH_out=_value(RH) / 100.0
    )
    t_frac, power = row["defrost_fraction [-]"], row["frost_power_factor [-]"]
    gas_work = row["E_cmp [W]"] - row["Q_cmp_loss [W]"]
    given_back = row["Q_defrost [W]"] + gas_work * t_frac / (power + t_frac)
    _quotes(net, row["Q_ref_ou [W]"], "frost.rst, outdoor heat of the averaged row [W]")
    _quotes(heating, row["Q_ref_ou [W]"] + given_back, "frost.rst, outdoor heat while heating [W]")
    _quotes(defrost, given_back, "frost.rst, heat the defrost gives the coil [W]")
    flow, h1, h2 = (row[key] for key in ("m_dot_ref [kg/s]", "h_ref_cmp_in [J/kg]", "h_ref_cmp_out [J/kg]"))
    (evaporator,) = _sentence(frost_page, EVAPORATOR_HEAT)
    _quotes(evaporator, flow * (h1 - row["h_ref_exp_out [J/kg]"]), "frost.rst, evaporator heat of the flow [W]")
    (work,) = _sentence(frost_page, DEFROST_WORK)
    _quotes(work, gas_work - flow * (h2 - h1), "frost.rst, work the flow does not carry [W]")


#: The paragraph before the wet-coil table, and the table's header and rows in their order.
WET_COIL = (
    "The default {} kW unit, {} kW to a {} °C tank at {} °C and {} %, with frost and defrost. At this load both coils "
    "run at the smallest approach the superheat admits (:ref:`fixed-superheat`), so the latent heat saves outdoor air "
    "and does not raise the evaporating temperature. The multipliers of the two are the same, {} for the capacity and "
    "{} for the power:"
)
WET_COIL_ROWS = {
    "``T_ref_evap_sat [°C]``": "T_ref_evap_sat [°C]",
    "``dV_ou_a [m3/s]``": "dV_ou_a [m3/s]",
    "``E_ou_fan [W]``": "E_ou_fan [W]",
    "``E_tot [W]``": "E_tot [W]",
    "``cop_sys [-]``": "cop_sys [-]",
}
WET_COIL_HEAT = "``Q_ou_sensible`` / ``Q_ou_latent [W]``"
WET_COIL_WATER = "``w_ou_a_in`` → ``w_ou_a_out [g/kg]``"


def test_ashpb_wet_coil_table_frosts_each_coil_at_its_own_evaporating_temperature(ashpb_page: str) -> None:
    capacity, request, tank, T0, RH, capacity_factor, power_factor = _sentence(ashpb_page, WET_COIL)
    point = {"T_tank_w": _value(tank), "T0": _value(T0), "Q_ref_tank": 1000.0 * _value(request)}
    models = {wet: _build(AirSourceHeatPumpBoiler, outdoor_wet_coil=wet) for wet in (False, True)}
    for model in models.values():  # the default unit, with frost and defrost, at the default humidity
        assert model.hp_capacity == 1000.0 * _value(capacity) and model.defrost is not None
        assert _value(RH) / 100.0 == model.defrost.RH_out
    assert _build(AirSourceHeatPumpBoiler).outdoor_wet_coil  # the wet coil is the default
    rows = {wet: model.analyze_steady(**point) for wet, model in models.items()}
    for wet, row in rows.items():
        assert row["T_frost_coil [°C]"] == row["T_ref_evap_sat [°C]"]
        # "both coils run at the smallest approach the superheat admits"
        model = models[wet]
        assert _value(T0) - row["T_ref_evap_sat [°C]"] == pytest.approx(model.dT_superheat + model.dT_hx_min, abs=1e-9)
        _quotes(capacity_factor, row["frost_capacity_factor [-]"], f"ashpb.rst, wet-coil table, wet={wet}, capacity")
        _quotes(power_factor, row["frost_power_factor [-]"], f"ashpb.rst, wet-coil table, wet={wet}, power")
    table = _table(
        ashpb_page, f"The default {capacity} kW unit, {request} kW to a {tank} °C tank at {T0} °C and {RH} %"
    )
    # The header, then every row in its order.
    assert list(table) == ["Outdoor coil", *WET_COIL_ROWS, WET_COIL_HEAT, WET_COIL_WATER], list(table)
    assert table["Outdoor coil"] == ["dry coil", "wet coil (default)"]
    for column, wet in enumerate((False, True)):
        row, where = rows[wet], f"ashpb.rst, wet-coil table, wet={wet}"
        for label, key in WET_COIL_ROWS.items():
            _quotes(table[label][column], row[key], f"{where}, {label}")
        sensible, latent = table[WET_COIL_HEAT][column].split(" / ")
        _quotes(sensible, row["Q_ou_sensible [W]"], f"{where}, Q_ou_sensible")
        _quotes(latent, row["Q_ou_latent [W]"], f"{where}, Q_ou_latent")
        w_in, w_out = table[WET_COIL_WATER][column].split(" → ")
        _quotes(w_in, 1000.0 * row["w_ou_a_in [kg/kg]"], f"{where}, w_ou_a_in")
        _quotes(w_out, 1000.0 * row["w_ou_a_out [kg/kg]"], f"{where}, w_ou_a_out")


# ---------------------------------------------------------------------------
# tmhp.defrost (the module docstring the API reference renders)
# ---------------------------------------------------------------------------


def test_defrost_module_docstring_quotes_the_frost_model() -> None:
    text = _flat(tmhp.defrost.__doc__ or "").replace("-", "−")  # the docstring writes an ASCII minus

    def read(template: str) -> list[str]:
        return _sentence(text, template.replace("-", "−"))

    below, at_limit, above, past = read(
        "In EnergyPlus the correction is a switch at ``T_out_max``: with the estimated coil temperature, at {} degC "
        "and the default humidity the capacity multiplier is {}, at {} degC it is {}."
    )
    below, above = _value(below), _value(above)
    assert below <= ENERGYPLUS.T_out_max < above  # the two sides of the switch
    _quotes(at_limit, ENERGYPLUS.frost_state(below).capacity_multiplier, "defrost.py, switch, below")
    assert not ENERGYPLUS.frost_state(above).active
    _quotes(past, ENERGYPLUS.frost_state(above).capacity_multiplier, "defrost.py, switch, above")
    capacity_factor, power_factor, capacity_loss, power_loss, T_out, RH, share, multiplier = read(
        "The factors {} and {} are the fractions of capacity and power that a coil keeps, on average, between two "
        "defrosts; the rest, {} % and {} %, are the fixed losses of the frost that builds up on it. EnergyPlus "
        "applies them wherever the outdoor temperature is below the limit -- also to air that cannot "
        "deposit on the coil, where :math:`\\Delta\\omega` sits on its floor of 1e-6: at {} degC and {} % relative "
        "humidity the defrost time is {} % of the runtime and the COP is still multiplied by {}."
    )
    fixed_capacity, fixed_power = _fixed_factors()
    _quotes(capacity_factor, fixed_capacity, "defrost.py, fixed capacity factor")
    _quotes(power_factor, fixed_power, "defrost.py, fixed power factor")
    for cell, loss in zip((capacity_loss, power_loss), _fixed_losses_percent(), strict=True):
        _quotes(cell, loss, "defrost.py, fixed losses [%]")
    T_out, RH = _value(T_out), _value(RH) / 100.0
    dry = ENERGYPLUS.frost_state(T_out, RH)
    assert frost_point(T_out, humidity_ratio(T_out, RH)) < dry.T_coil_C  # the air cannot deposit on that coil
    _quotes(share, 100.0 * dry.defrost_fraction, "defrost.py, dry air defrost time [%]")
    _quotes(multiplier, _cop_multiplier(dry), "defrost.py, dry air COP multiplier")
    floor, point, at_two, at_correlation_cop, correlation = read(
        "The default units evaporate warmer than the estimated coil temperature all the same, by 3 to 5 K at 2 "
        "degC: at 2 degC and 84 % relative humidity the COP multiplier is {} for a coil at or above the frost point "
        "of the air ({} degC), {} at −2 degC and {} at the estimated {} degC."
    )
    _quotes(point, frost_point(2.0, humidity_ratio(2.0, 0.84)), "defrost.py, frost point at 2 degC / 84 %")
    _quotes(floor, _cop_multiplier(DEFAULT.frost_state(2.0, 0.84, T_coil_C=0.0)), "defrost.py, fixed losses alone")
    _quotes(at_two, _cop_multiplier(DEFAULT.frost_state(2.0, 0.84, T_coil_C=-2.0)), "defrost.py, coil at -2 degC")
    _quotes(correlation, 0.82 * 2.0 - 8.589, "defrost.py, estimated coil temperature at 2 degC")
    _quotes(
        at_correlation_cop,
        _cop_multiplier(ENERGYPLUS.frost_state(2.0, 0.84)),
        "defrost.py, at the estimated coil temperature",
    )


def _correlation_coil(T0: float) -> float:
    """EnergyPlus' coil temperature at outdoor air ``T0``, from the outdoor dry bulb alone."""
    return ENERGYPLUS.coil_temperature_C(T0, math.nan)


#: The ASHP's answer to the coil-temperature caveats.
ASHP_COIL = (
    "At {} °C the default ASHP, delivering {} to {} kW to a {} °C room, evaporates at {} °C, {} K warmer than the "
    "estimated coil temperature: at each of these loads its coil runs at the smallest approach the superheat admits "
    "(:ref:`fixed-superheat`), so the frost is the same."
)


def test_ashp_evaporates_warmer_than_the_estimated_coil_temperature(frost_page: str, ashp: AirSourceHeatPump) -> None:
    *cells, evaporating, warmer = _sentence(frost_page, ASHP_COIL)
    T0, least, most, room = (_value(figure) for figure in cells)
    coil = _correlation_coil(T0)
    assert coil == pytest.approx(0.82 * T0 - 8.589)
    rows = [_ashp_row(ashp, 1000.0 * request, T0, room) for request in np.arange(least, most + 0.5, 0.5)]
    for row in rows:
        assert T0 - row["T_ref_evap_sat [°C]"] == pytest.approx(ashp.dT_superheat + ashp.dT_hx_min, abs=1e-9)
        assert row["defrost_fraction [-]"] == pytest.approx(rows[0]["defrost_fraction [-]"], rel=1e-9)
        _quotes(evaporating, row["T_ref_evap_sat [°C]"], "frost.rst, ASHP evaporating temperature at part load")
        _quotes(warmer, row["T_ref_evap_sat [°C]"] - coil, "frost.rst, ASHP, warmer than the estimated coil")


#: The ASHPB paragraph after the 8 kW table, from its first sentence to the comparison at −15 °C.
ASHPB_FROST_FREE_DUTY = (
    "With frost the unit runs a frost-free duty of about {} kW to deliver the mean {} kW. Between {} and {} °C its "
    "outdoor fan then takes more power than in the frost-free {} kW cycle, although both evaporate {} K below the "
    "outdoor air, the smallest approach the superheat admits (:ref:`fixed-superheat`). The "
    "estimated coil temperature is {} to {} K colder than the evaporating temperature between {} and {} °C, and a "
    "coil that cold collects much more frost; at {} °C the two are within {} K."
)


def test_ashpb_frost_free_duty_near_freezing(frost_page: str, boilers) -> None:
    tank, request = _eight_kw(frost_page, boilers)
    duty, mean, fan_from, fan_to, frost_free_request, approach, low, high, coldest, warmest, cold, within = _sentence(
        frost_page, ASHPB_FROST_FREE_DUTY
    )
    assert (_value(fan_from), _value(fan_to)) == (_value(coldest), _value(warmest))
    assert 1000.0 * _value(mean) == 1000.0 * _value(frost_free_request) == request
    gaps = []
    for T0 in (_value(coldest), (_value(coldest) + _value(warmest)) / 2.0, _value(warmest)):
        point = {"T_tank_w": tank, "T0": T0, "Q_ref_tank": request}
        row, reference = boilers["default"].analyze_steady(**point), boilers["frost_free"].analyze_steady(**point)
        correlation = boilers["correlation"].analyze_steady(**point)
        _quotes(duty, row["Q_ref_tank_frost_free [W]"] / 1000.0, f"frost.rst, ASHPB frost-free duty at {T0} °C [kW]")
        for solved in (row, reference):
            _quotes(approach, T0 - solved["T_ref_evap_sat [°C]"], f"frost.rst, ASHPB outdoor approach at {T0} °C")
        assert row["E_ou_fan [W]"] > reference["E_ou_fan [W]"], T0
        assert correlation["defrost_fraction [-]"] > row["defrost_fraction [-]"], T0  # much more frost
        gaps.append(row["T_ref_evap_sat [°C]"] - _correlation_coil(T0))
    _quotes(low, min(gaps), "frost.rst, ASHPB, colder than the evaporating temperature, least")
    _quotes(high, max(gaps), "frost.rst, ASHPB, colder than the evaporating temperature, most")
    point = {"T_tank_w": tank, "T0": _value(cold), "Q_ref_tank": request}
    row = boilers["default"].analyze_steady(**point)
    assert abs(row["T_ref_evap_sat [°C]"] - _correlation_coil(_value(cold))) <= _value(within)


# ---------------------------------------------------------------------------
# What the sources of the adjustment say (#263)
# ---------------------------------------------------------------------------

#: The texts that describe the constants 0.01446, 0.875 and 0.954 and the coil correlation ``0.82 T_out - 8.589``.
SOURCE_TEXTS = {
    "frost.rst": DOCS / "concepts" / "shared" / "frost.rst",
    "scope-and-limits.rst": DOCS / "concepts" / "scope-and-limits.rst",
    "defaults.rst": DOCS / "validation" / "defaults.rst",
    "compressor-maps.rst": DOCS / "validation" / "compressor-maps.rst",
    "part-load.rst": DOCS / "validation" / "part-load.rst",
    "defrost.py": Path(tmhp.defrost.__file__),
    "frost_band_sensitivity/study.py": DOCS.parents[1] / "validation" / "frost_band_sensitivity" / "study.py",
}

#: A sentence about the frost adjustment's constants, multipliers or frosting.
FROST_TERMS = re.compile(
    r"0\.01446|0\.875|0\.954|8\.589|\bconstants\b|\bmultipliers?\b|\bfrost|\bdefrost|(?i:\bestimated coil)"
)
#: The correlation by name is the frost correlation unless the sentence is on the compressor's and does not name the
#: coil: ``compressor-maps.rst`` also discusses the compressor maps and the correlations of 2024 they were compared
#: with.
COMPRESSOR_CORRELATION = re.compile(r"\b(?:19|20)\d\d correlations?\b|\bcompressor|\bmaps?\b|\\eta|pressure ratio")


def _frost_subject(sentence: str) -> bool:
    if FROST_TERMS.search(sentence):
        return True
    if not re.search(r"\bcorrelation\b", sentence):
        return False
    # The coil's correlation is the frost correlation whatever else the sentence names.
    return bool(re.search(r"\bcoil", sentence)) or not COMPRESSOR_CORRELATION.search(sentence)


#: A sentence about the coil EnergyPlus estimates from the outdoor air, the estimated coil temperature (with or
#: without a word on frost).
CORRELATION_COIL = re.compile(r"correlation|8\.589|estimated coil", re.IGNORECASE)
#: What no source found supports (#263): the Engineering Reference cites the DOE-2.1E source code and an EPRI report
#: that was not obtained, and no source examined says what the constants and the correlation were fitted to, or
#: under what operating conditions.
UNKNOWN = re.compile(r"not known|do(?:es)? not say|no source found|not obtained")
#: The operating condition the estimated coil temperature was read as (a machine state no source gives).
MACHINE_STATE = re.compile(r"flat[ -]out|\brated[ -]load(?:s|ing)?\b|\bfull[ -]load", re.IGNORECASE)
#: The machine-state rule as it stood before the coil was named the estimated coil temperature, kept whole so that the
#: check refuses nothing less than it did: any correlation, case as written, "its/at rated load".
CORRELATION_BEFORE = re.compile(r"correlation|8\.589")
MACHINE_STATE_BEFORE = re.compile(r"flat[ -]out|\b(?:its|at) rated load|\bfull[ -]load")
#: A compressor correlation named as such (the 2024 correlations the maps were compared with): the wider rule leaves it.
COMPRESSOR_CORRELATION_NAMED = re.compile(
    r"\b(?:(?:19|20)\d\d )?compressor correlations?\b|\b(?:19|20)\d\d correlations?\b", re.IGNORECASE
)
#: The units the multipliers were read as fitted to or taken from.
FITTED_TO_UNITS = re.compile(r"(?:fitted to|come from|taken from|derived from) air-to-air")
#: The multipliers read as standing for rating conditions (no source gives the humidity they were fitted at).
RATING_CONDITIONS = re.compile(
    r"rating conditions? (?:they|it) (?:describes?|represents?)|(?:describe|represent|stand for)s? (?:the )?rating"
)
#: "fitted", not "refitted".
FITTED = re.compile(r"\bfitted\b")


def _sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.;])\s+", " ".join(text.split()))


def _unsupported(sentence: str) -> str | None:
    """What in ``sentence`` no source supports (#263), or None.

    A sentence on the constants, multipliers or correlation says they were fitted only to say that to what is not
    known, does not say they were fitted to or come from air-to-air units, and does not make them describe rating
    conditions; a sentence on the estimated coil temperature gives it no machine state (flat out, rated load, full
    load). The wider rule leaves a compressor correlation named as such; the rule from before applies to it as before.
    """
    on_the_coil = CORRELATION_COIL.search(COMPRESSOR_CORRELATION_NAMED.sub(" ", sentence))
    if (on_the_coil and MACHINE_STATE.search(sentence)) or (
        CORRELATION_BEFORE.search(sentence) and MACHINE_STATE_BEFORE.search(sentence)
    ):
        return "the estimated coil temperature as a machine state"
    if not _frost_subject(sentence):
        return None
    for fitted in FITTED.finditer(sentence):
        # Fitting only as an indirect question ("what they were fitted to", "under what conditions it was fitted")
        # in a sentence that says the answer is not known: not "were fitted with the correlation's coil", whatever
        # else the sentence leaves unknown.
        if not (re.search(r"\bwhat\b", sentence[: fitted.start()]) and UNKNOWN.search(sentence)):
            return "fitted, and not that it is unknown to what"
    if FITTED_TO_UNITS.search(sentence):
        return "fitted to or taken from air-to-air units"
    if RATING_CONDITIONS.search(sentence):
        return "the multipliers as rating conditions"
    return None


@pytest.mark.parametrize("name", sorted(SOURCE_TEXTS))
def test_no_unsupported_reading_of_the_frost_sources(name: str) -> None:
    """No fitting basis, units or operating condition for the constants or the correlation that no source gives."""
    for sentence in _sentences(SOURCE_TEXTS[name].read_text()):
        reason = _unsupported(sentence)
        assert reason is None, f"{name}: {reason}: {sentence!r}"


@pytest.mark.parametrize(
    "sentence, refused",
    [
        # what the pages carried before #263, and readings the reviews of the correction put forward
        ("The constants 0.01446, 0.875 and 0.954 were fitted with the correlation's coil temperature.", True),
        ("The multipliers were fitted to air-to-air units; the boiler takes them unchanged.", True),
        ("The multipliers come from air-to-air DX coils.", True),
        ("EnergyPlus estimates it, T_coil = 0.82 T_out - 8.589: the coil of a unit running flat out.", True),
        ('With coil_temperature="correlation" (the coil of a unit running flat out) point B is below.', True),
        ('With coil_temperature="correlation" (the coil of a unit at rated load) point B is below.', True),
        ('With coil_temperature="correlation" (the full-load coil temperature) point B is below.', True),
        ("At the coil of the correlation (a unit at its rated load) with the 3 K onset.", True),
        ("At the estimated coil temperature (a unit at its rated load) with the 3 K onset.", True),
        ("The estimated coil temperature is that of a unit running flat out.", True),
        ("The estimated coil temperature is that of a unit at the rated load.", True),
        ("Estimated coil temperature is that of a unit at full load.", True),
        ("The estimated coil temperature corresponds to rated load.", True),
        ("The estimated coil temperature is the rated-load coil temperature.", True),
        ("The EnergyPlus correlation assumes the compressor runs at full load.", True),
        ("The correlation gives the coil temperatures of units operating at rated loads.", True),
        ("The EnergyPlus correlation gives the coil temperature at rated loading.", True),
        ("The estimated coil temperature was fitted to air-to-air units.", True),
        ("The estimated coil temperature represents the rating conditions.", True),
        ("The constants were fitted with the correlation's coil temperature, but the range is not known.", True),
        (
            "They are what a coil loses, on average, to the frost it carries between two defrosts, and the rating "
            "conditions they describe are humid.",
            True,
        ),
        ("The correlation was fitted to air-to-air units.", True),
        ("The coil temperature correlation was fitted to air-to-air units at a fixed compressor speed.", True),
        # what the pages say now, and sentences on other subjects
        (
            "EnergyPlus uses the constants with its coil-temperature correlation, and what they were fitted to is not "
            "known.",
            False,
        ),
        (
            "T_coil = 0.82 T_out - 8.589, whatever the load or the airflow (no source found says under what operating "
            "conditions it was fitted).",
            False,
        ),
        ("The constants are not refitted.", False),
        (
            "At the estimated coil temperature, which follows the outdoor air alone, with the 3 K onset.",
            False,
        ),
        ("The 2024 correlation, fitted to the same tests, says the same.", False),
        ("The compressor correlation was fitted to the same tests.", False),
        ("The 2024 compressor correlation predicts efficiency at the rated load.", False),
        ("The ceiling is the unit running flat out, both fans at their largest airflow.", False),
    ],
)
def test_the_source_check_refuses_what_no_source_supports(sentence: str, refused: bool) -> None:
    assert (_unsupported(" ".join(sentence.split())) is not None) == refused, _unsupported(sentence)


def test_the_sources_of_the_frost_adjustment_as_far_as_they_were_found(frost_page: str) -> None:
    """The module names the sources the Engineering Reference cites and says the report was not obtained."""
    module = " ".join(tmhp.defrost.__doc__.split())
    for statement in (
        "which it takes from the model in DOE-2.1E. For that model the Engineering Reference cites the DOE-2.1E source "
        "code (ESTSC 2001) and Miller and Jaster (1985), *Performance of Air-Source Heat Pumps*, EPRI EM-4226.",
        "That report was not obtained (#263), and no source found says what units, test data or range of temperature "
        "and humidity the constants below were fitted to",
        "``T_coil = 0.82 T_out - 8.589``, whatever the load or the airflow; no source found says under what "
        "operating conditions it was fitted (#263).",
        "EnergyPlus uses 0.01446, 0.875 and 0.954 with its estimated coil temperature, and what they were fitted "
        "to is not known (#263)",
    ):
        assert statement in module, statement
    page = " ".join(frost_page.split())
    for statement in (
        # the adjustment: where the sources are
        "(:mod:`tmhp.defrost` gives the sources; the EPRI report the Engineering Reference cites for the model was "
        "not obtained)",
        # the coil temperature: the correlation
        ":math:`T_{coil} = 0.82\\,T_{out} - 8.589`, whatever the load or the airflow (no source found says under "
        "what operating conditions it was fitted).",
        # the coil temperature: the constants
        "EnergyPlus uses the constants 0.01446, 0.875 and 0.954 with its estimated coil temperature; what they "
        "were fitted to is not known, and they are not refitted here. At the evaporating temperature, and for ASHPB, "
        "which is no air-to-air coil, they are an extrapolation.",
        # dry air: the catalogue's conditions, apart from the multipliers
        "The conditions of a catalogue rating are humid (EN 14511 puts the wet bulb 1 K below the dry bulb",
    ):
        assert statement in page, statement
    limits = " ".join(SOURCE_TEXTS["scope-and-limits.rst"].read_text().split())
    for statement in (
        "EnergyPlus uses the constants with its coil-temperature correlation, and what they were fitted to is not "
        "known.",
        "EnergyPlus applies the multipliers to air-to-air DX coils;",
    ):
        assert statement in limits, statement
