"""The frost sections of the model pages quote the default machines: these tests keep the figures the model's (#208).

``docs/source/concepts/models/ashp.rst`` and ``ashpb.rst`` ("Frost and defrost") carry
tables and sentences with numbers computed from a bare ``AirSourceHeatPump()``
and ``AirSourceHeatPumpBoiler()``. The default machine has changed several
times (catalogue inputs, R290 for the boiler, the compressor map) and the
boiler's table was left behind once. Every figure of the two sections is read
off the page here and compared with what the model returns, as
``tests/test_fan_control_page.py`` does for the fan section.

A quoted figure passes if it is a rounding of the model's value: half a unit
of its last digit, plus a tenth for the last digits of a solve that differ
between platforms. Figures of the frost model alone (no cycle solve) are
checked the same way.
"""

from __future__ import annotations

import warnings
from pathlib import Path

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
def ashp_page() -> str:
    return (DOCS / "concepts" / "models" / "ashp.rst").read_text()


@pytest.fixture(scope="module")
def ashpb_page() -> str:
    return (DOCS / "concepts" / "models" / "ashpb.rst").read_text()


def _cop_multiplier(frost) -> float:
    return frost.capacity_multiplier / (frost.power_multiplier + frost.defrost_fraction)


# ---------------------------------------------------------------------------
# ashp.rst
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def ashp() -> AirSourceHeatPump:
    return _build(AirSourceHeatPump)


def _ashp_row(model: AirSourceHeatPump, request: float, T0: float, **kwargs) -> dict:
    row = model.analyze_steady(Q_r_iu=-request, T0=T0, T_a_room=20.0, return_dict=True, **kwargs)
    assert row["failure_reason"] == "none" and row["Q_unmet [W]"] == 0.0
    return row


def test_ashp_table_of_the_adjustment_by_coil_temperature(ashp_page: str) -> None:
    rows = _table(ashp_page, "Frost adjustment at 2 °C and 84 % relative humidity, by coil temperature")
    assert list(rows)[1:] == ["2", "0", "−2", "−4", "−6.9", "−10"]
    correlation = 0.82 * 2.0 - 8.589
    for label, cells in list(rows.items())[1:]:
        coil = correlation if label == "−6.9" else _value(label)
        frost = DEFAULT.frost_state(2.0, 0.84, T_coil_C=coil)
        values = (frost.defrost_fraction, frost.capacity_multiplier, frost.power_multiplier, _cop_multiplier(frost))
        for cell, value, name in zip(cells, values, ("defrost_fraction", "capacity", "power", "cop"), strict=True):
            _quotes(cell, value, f"ashp.rst, frost adjustment at a {label} °C coil, {name}")
    (point,) = _sentence(ashp_page, "The frost point of that air is {} °C.")
    _quotes(point, frost_point(2.0, humidity_ratio(2.0, 0.84)), "ashp.rst, frost point at 2 °C / 84 %")
    (floor,) = _sentence(ashp_page, "only the fixed losses remain (the COP multiplier {}), down to the frost point")
    _quotes(floor, _cop_multiplier(DEFAULT.frost_state(2.0, 0.84, T_coil_C=0.0)), "ashp.rst, fixed losses alone")
    (coil,) = _sentence(ashp_page, "continuous in the coil temperature. {} °C is the coil of the correlation at 2 °C.")
    _quotes(coil, correlation, "ashp.rst, coil of the correlation at 2 °C")


def test_ashp_table_of_the_system_cop_by_load(ashp_page: str, ashp: AirSourceHeatPump) -> None:
    rows = _table(ashp_page, "System COP under frost, by load (84 % relative humidity)")
    assert rows["Request"] == ["2 °C", "0 °C", "−7 °C", "−15 °C"]
    outdoor = (2.0, 0.0, -7.0, -15.0)
    correlation = _build(AirSourceHeatPump, defrost=ENERGYPLUS)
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
    assert ashp.hp_capacity == 4000.0  # "The default 4 kW unit against a 20 °C room"
    for label, (model, request, key) in cases.items():
        for cell, T0 in zip(rows[label], outdoor, strict=True):
            if label == "0.5 kW":
                continue  # off, checked after the loop
            row = _ashp_row(model, request, T0)
            _quotes(cell, row[key], f"ashp.rst, COP by load, {label} at {T0} °C")
            if model is ashp:
                assert row["T_frost_coil [°C]"] == row["T_ref_evap_sat [°C]"]
            assert row["capacity_clamped"] is None, (label, T0)
    # 0.5 kW has no operating point (#278): the unit is off, and the page quotes the least floor delivery.
    assert rows["0.5 kW"] == ["off"] * 4
    quoted = _sentence(ashp_page, "is {}, {}, {} and {} kW. A unit held at its capacity ceiling")
    for cell, T0 in zip(quoted, outdoor, strict=True):
        row = ashp.analyze_steady(Q_r_iu=-500.0, T0=T0, T_a_room=20.0, return_dict=True)
        assert row["failure_reason"] == "compressor_min_speed" and row["capacity_clamped"] == "min"
        assert row["Q_ref_iu [W]"] == 0.0 and row["Q_unmet [W]"] == 500.0
        _quotes(cell, row["Q_min [W]"] / 1000.0, f"ashp.rst, least floor delivery under frost at {T0} °C")


def test_ashp_ceiling_under_frost(ashp_page: str, ashp: AirSourceHeatPump) -> None:
    mean, frost_free, coil = _sentence(ashp_page, "at 2 °C a mean of {} kW from a frost-free {} kW, the coil at {} °C")
    ceiling = ashp.max_capacity(T0=2.0, T_a_room=20.0, mode="heating")
    _quotes(mean, ceiling["Q_max [W]"] / 1000.0, "ashp.rst, heating ceiling at 2 °C")
    _quotes(frost_free, ceiling["Q_max_frost_free [W]"] / 1000.0, "ashp.rst, frost-free heating ceiling at 2 °C")
    _quotes(coil, ceiling["T_frost_coil [°C]"], "ashp.rst, coil of the heating ceiling at 2 °C")


def test_ashp_step_of_the_energyplus_switch(ashp_page: str, ashp: AirSourceHeatPump) -> None:
    low, high = _sentence(
        ashp_page, "the COP of the default unit steps from {} to {} between 5.0 and 5.5 °C at nameplate capacity"
    )
    at = {T0: _ashp_row(ashp, ashp.hp_capacity, T0) for T0 in (5.0, 5.5)}
    _quotes(low, at[5.0]["cop_sys [-]"], "ashp.rst, EnergyPlus switch at 5.0 °C")
    _quotes(high, at[5.5]["cop_sys [-]"], "ashp.rst, EnergyPlus switch at 5.5 °C")
    assert at[5.0]["defrost_fraction [-]"] > 0.0 and at[5.5]["defrost_fraction [-]"] == 0.0
    # The ramp of earlier releases has no such step: at 5.0 degC its correction has not begun.
    ramp = _build(AirSourceHeatPump, defrost=DefrostModel(transition_K=3.0))
    assert _ashp_row(ramp, ramp.hp_capacity, 5.0)["defrost_fraction [-]"] == 0.0


def test_ashp_dry_air_paragraph(ashp_page: str, ashp: AirSourceHeatPump) -> None:
    point, coil, multiplier, share, cop, frost_free = _sentence(
        ashp_page,
        "its frost point, {} °C, is below the coil at {} °C — and the correction still multiplies the COP by {}, "
        "with a defrost time of {} % of the runtime: {} against {} frost-free",
    )
    T_out, RH = -5.0, 0.50
    assert "At −5 °C and 50 % relative humidity the air cannot deposit on the coil of the default unit" in _flat(
        ashp_page
    )
    row = _ashp_row(ashp, 2000.0, T_out, RH_out=RH)
    _quotes(point, frost_point(T_out, humidity_ratio(T_out, RH)), "ashp.rst, frost point at −5 °C / 50 %")
    _quotes(coil, row["T_frost_coil [°C]"], "ashp.rst, coil at −5 °C, 2 kW")
    assert frost_point(T_out, humidity_ratio(T_out, RH)) < row["T_frost_coil [°C]"]
    frost = DEFAULT.frost_state(T_out, RH, T_coil_C=row["T_frost_coil [°C]"])
    _quotes(multiplier, _cop_multiplier(frost), "ashp.rst, COP multiplier in dry air")
    _quotes(share, 100.0 * row["defrost_fraction [-]"], "ashp.rst, defrost time in dry air [%]")
    _quotes(cop, row["cop_sys [-]"], "ashp.rst, COP in dry air")
    reference = _ashp_row(_build(AirSourceHeatPump, defrost=False), 2000.0, T_out, RH_out=RH)
    _quotes(frost_free, reference["cop_sys [-]"], "ashp.rst, frost-free COP in dry air")
    # "With the band that unit draws the frost-free figure."
    banded = _ashp_row(_build(AirSourceHeatPump, defrost=BAND), 2000.0, T_out, RH_out=RH)
    assert banded["defrost_fraction [-]"] == 0.0
    assert banded["cop_sys [-]"] == pytest.approx(reference["cop_sys [-]"], rel=1e-9)


# ---------------------------------------------------------------------------
# ashpb.rst
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def boilers() -> dict[str, AirSourceHeatPumpBoiler]:
    return {
        "default": _build(AirSourceHeatPumpBoiler),
        "frost_free": _build(AirSourceHeatPumpBoiler, defrost=False),
        "correlation": _build(AirSourceHeatPumpBoiler, defrost=ENERGYPLUS),
        "band": _build(AirSourceHeatPumpBoiler, defrost=BAND),
    }


def test_ashpb_dry_air_paragraph(ashpb_page: str, boilers) -> None:
    here_50, frost_free_50, here_60, band_60, rating = _sentence(
        ashpb_page,
        "At −5 °C and 50 % relative humidity the default 15 kW unit delivering 10 kW to a 40 °C tank draws {} W, "
        "where the frost-free cycle draws {} W;",
    ) + _sentence(
        ashpb_page,
        "At 60 % it draws {} W against {} W with the band, and at the rating humidity, 84 %, {} W either way.",
    )
    point = {"T_tank_w": 40.0, "T0": -5.0, "Q_ref_tank": 10000.0}
    assert boilers["default"].hp_capacity == 15000.0

    def power(name: str, RH_out: float) -> float:
        row = boilers[name].analyze_steady(**point, RH_out=RH_out)
        assert row["failure_reason"] == "none" and row["capacity_clamped"] is None
        return float(row["E_tot [W]"])

    _quotes(here_50, power("default", 0.50), "ashpb.rst, dry air, 50 %")
    # The same air: the wet outdoor coil reads the humidity without a frost model too (#279).
    _quotes(frost_free_50, power("frost_free", 0.50), "ashpb.rst, dry air, 50 %, frost-free")
    assert power("band", 0.50) == pytest.approx(power("frost_free", 0.50), rel=1e-9)  # "the frost-free figure"
    _quotes(here_60, power("default", 0.60), "ashpb.rst, dry air, 60 %")
    _quotes(band_60, power("band", 0.60), "ashpb.rst, dry air, 60 %, with the band")
    _quotes(rating, power("default", 0.84), "ashpb.rst, dry air, 84 %")
    assert power("band", 0.84) == pytest.approx(power("default", 0.84), rel=1e-9)  # "either way"


def test_ashpb_table_by_outdoor_temperature(ashpb_page: str, boilers) -> None:
    rows = _table(ashpb_page, "The default 15 kW unit delivering 8 kW to a 45 °C tank")
    assert rows["Outdoor air"] == ["7 °C", "4 °C", "2 °C", "0 °C", "−7 °C", "−15 °C"]
    assert list(rows)[1:] == [
        "System COP, frost-free",
        "System COP, with frost and defrost",
        'System COP, ``coil_temperature="correlation"``',
        "``defrost_fraction [-]``",
        "``T_ref_evap_sat [°C]``, frost-free",
        "``T_ref_evap_sat [°C]``, with frost (``T_frost_coil``)",
        "Coil of the correlation [°C]",
    ]
    for column, label in enumerate(rows["Outdoor air"]):
        T0 = _value(label.removesuffix(" °C"))
        point = {"T_tank_w": 45.0, "T0": T0, "Q_ref_tank": 8000.0}
        solved = {name: boilers[name].analyze_steady(**point) for name in ("default", "frost_free", "correlation")}
        for name, row in solved.items():
            assert row["failure_reason"] == "none" and row["capacity_clamped"] is None, (name, T0)
            assert row["Q_ref_tank [W]"] == pytest.approx(8000.0, rel=1e-9)
        where = f"ashpb.rst, 8 kW to a 45 °C tank at {label}"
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
        correlation = rows["Coil of the correlation [°C]"][column]
        if T0 > 5.0:
            # Above the outdoor limit nothing frosts: no coil temperature to quote.
            assert correlation == "—" and default["defrost_fraction [-]"] == 0.0
        else:
            _quotes(correlation, 0.82 * T0 - 8.589, f"{where}, coil of the correlation")
        assert default["T_frost_coil [°C]"] == default["T_ref_evap_sat [°C]"]


def test_ashpb_light_load_and_the_ceiling_under_frost(ashpb_page: str, boilers) -> None:
    frosted, coil, frost_free = _sentence(
        ashpb_page, "At 4 kW the unit frosts less ({} at 2 °C, evaporating at {} °C, against {} frost-free)"
    )
    point = {"T_tank_w": 45.0, "T0": 2.0, "Q_ref_tank": 4000.0}
    row, reference = boilers["default"].analyze_steady(**point), boilers["frost_free"].analyze_steady(**point)
    _quotes(frosted, row["cop_sys [-]"], "ashpb.rst, 4 kW at 2 °C")
    _quotes(coil, row["T_frost_coil [°C]"], "ashpb.rst, 4 kW at 2 °C, coil")
    _quotes(frost_free, reference["cop_sys [-]"], "ashpb.rst, 4 kW at 2 °C, frost-free")
    eight = boilers["default"].analyze_steady(T_tank_w=45.0, T0=2.0, Q_ref_tank=8000.0)
    assert 0.0 < row["defrost_fraction [-]"] < eight["defrost_fraction [-]"]  # "frosts less"

    ceiling, mean, request = _sentence(
        ashpb_page,
        "at A2 against a 35 °C tank the default unit reaches its speed ceiling at a frost-free {} kW, "
        "a mean of {} kW -- what a {} kW request receives",
    )
    asked = 1000.0 * _value(request)
    held = boilers["default"].analyze_steady(T_tank_w=35.0, T0=2.0, Q_ref_tank=asked)
    assert held["capacity_clamped"] == "max" and held["capacity_binding"] == "compressor"
    assert held["cmp_rpm [rpm]"] == pytest.approx(60.0 * boilers["default"].rps_max, rel=1e-9)
    _quotes(ceiling, held["Q_ref_tank_frost_free [W]"] / 1000.0, "ashpb.rst, A2/W35 frost-free ceiling [kW]")
    _quotes(mean, held["Q_ref_tank [W]"] / 1000.0, "ashpb.rst, A2/W35 mean ceiling [kW]")
    assert held["Q_ref_tank [W]"] < asked < held["Q_ref_tank_frost_free [W]"]  # frost is what holds it short


def test_ashpb_wet_coil_table_frosts_each_coil_at_its_own_evaporating_temperature(ashpb_page: str) -> None:
    capacity_dry, capacity_wet, power_dry, power_wet = _sentence(
        ashpb_page, "the multipliers differ: capacity {} dry and {} wet, power {} and {}"
    )
    point = {"T_tank_w": 45.0, "T0": 2.0, "Q_ref_tank": 6000.0}
    rows = {wet: _build(AirSourceHeatPumpBoiler, outdoor_wet_coil=wet).analyze_steady(**point) for wet in (False, True)}
    _quotes(capacity_dry, rows[False]["frost_capacity_factor [-]"], "ashpb.rst, wet-coil table, dry capacity")
    _quotes(capacity_wet, rows[True]["frost_capacity_factor [-]"], "ashpb.rst, wet-coil table, wet capacity")
    _quotes(power_dry, rows[False]["frost_power_factor [-]"], "ashpb.rst, wet-coil table, dry power")
    _quotes(power_wet, rows[True]["frost_power_factor [-]"], "ashpb.rst, wet-coil table, wet power")
    table = _table(ashpb_page, "The default 15 kW unit, 6 kW to a 45 °C tank at 2 °C and 84 %")
    keys = {
        "``T_ref_evap_sat [°C]``": "T_ref_evap_sat [°C]",
        "``dV_ou_a [m3/s]``": "dV_ou_a [m3/s]",
        "``E_ou_fan [W]``": "E_ou_fan [W]",
        "``E_tot [W]``": "E_tot [W]",
        "``cop_sys [-]``": "cop_sys [-]",
    }
    for label, key in keys.items():
        for cell, wet in zip(table[label], (False, True), strict=True):
            _quotes(cell, rows[wet][key], f"ashpb.rst, wet-coil table, {label}, wet={wet}")


# ---------------------------------------------------------------------------
# tmhp.defrost (the module docstring the API reference renders)
# ---------------------------------------------------------------------------


def test_defrost_module_docstring_quotes_the_frost_model() -> None:
    text = _flat(tmhp.defrost.__doc__ or "").replace("-", "−")  # the docstring writes an ASCII minus

    def read(template: str) -> list[str]:
        return _sentence(text, template.replace("-", "−"))

    (at_limit,) = read(
        "with the correlation's coil at 5.0 degC and the default humidity the capacity multiplier is {}, "
        "at 5.1 degC it is 1"
    )
    _quotes(at_limit, ENERGYPLUS.frost_state(5.0).capacity_multiplier, "defrost.py, switch at 5.0")
    assert not ENERGYPLUS.frost_state(5.1).active
    share, multiplier = read(
        "at −5 degC and 50 % relative humidity the defrost time is {} % of the runtime and the COP is still "
        "multiplied by {}"
    )
    dry = ENERGYPLUS.frost_state(-5.0, 0.50)
    assert frost_point(-5.0, humidity_ratio(-5.0, 0.50)) < dry.T_coil_C  # the air cannot deposit on that coil
    _quotes(share, 100.0 * dry.defrost_fraction, "defrost.py, dry air defrost time [%]")
    _quotes(multiplier, _cop_multiplier(dry), "defrost.py, dry air COP multiplier")
    floor, point, at_two, at_correlation_cop, correlation = read(
        "at 2 degC and 84 % relative humidity the COP multiplier is {} for a coil at or above the frost point "
        "of the air ({} degC), {} at −2 degC and {} at the correlation's {} degC"
    )
    _quotes(point, frost_point(2.0, humidity_ratio(2.0, 0.84)), "defrost.py, frost point at 2 degC / 84 %")
    _quotes(floor, _cop_multiplier(DEFAULT.frost_state(2.0, 0.84, T_coil_C=0.0)), "defrost.py, fixed losses alone")
    _quotes(at_two, _cop_multiplier(DEFAULT.frost_state(2.0, 0.84, T_coil_C=-2.0)), "defrost.py, coil at -2 degC")
    _quotes(correlation, 0.82 * 2.0 - 8.589, "defrost.py, coil of the correlation at 2 degC")
    _quotes(at_correlation_cop, _cop_multiplier(ENERGYPLUS.frost_state(2.0, 0.84)), "defrost.py, correlation coil")
