"""The ASHP theory page quotes the default air-to-air units: these tests keep the figures the model's.

``docs/source/concepts/models/ashp.rst`` tables the wet outdoor coil in
heating and quotes, in sentences, the low-load operating points, the ceiling
state a request may be answered with, and rows of the room-sensible request.
Each figure is read off the page and compared with what the model returns
(:mod:`tests._docs_figures`).
"""

from __future__ import annotations

import re
import warnings
from pathlib import Path

import pytest

from tests._docs_figures import NUMBER
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import sentence as _sentence
from tests._docs_figures import table as _table
from tests._docs_figures import value as _value
from tmhp import AirSourceHeatPump

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _unit(**kwargs) -> AirSourceHeatPump:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return AirSourceHeatPump(**kwargs)


@pytest.fixture(scope="module")
def page() -> str:
    return (DOCS / "concepts" / "models" / "ashp.rst").read_text()


def test_the_wet_outdoor_coil_table(page: str) -> None:
    """The default 4 kW unit heating a 20 degC room at 4 kW, 84 % outdoor humidity, frost and defrost included."""
    rows = _table(page, "The default 4 kW unit heating a 20 °C room at 4 kW, 84 % outdoor humidity,")
    columns = rows["Outdoor"]
    assert columns == ["7 °C dry", "7 °C wet", "2 °C dry", "2 °C wet", "−7 °C dry", "−7 °C wet"]
    units = {wet: _unit(outdoor_wet_coil=wet) for wet in (False, True)}
    assert units[True].hp_capacity == 4000.0
    for i, column in enumerate(columns):
        outdoor, coil = column.split(" °C ")
        unit, T0 = units[coil == "wet"], _value(outdoor)
        row = unit.analyze_steady(Q_r_iu=-4000.0, T0=T0, T_a_room=20.0, RH_out=0.84, return_dict=True)
        assert row["failure_reason"] == "none" and row["Q_unmet [W]"] == 0.0, column
        ceiling = unit.max_capacity(T0, 20.0, mode="heating", RH_out=0.84)
        figures = {
            ":math:`T_e` [°C]": row["T_ref_evap_sat [°C]"],
            "``Q_ou_latent [W]``": row["Q_ou_latent [W]"],
            "Water taken out [kg/h]": row["m_dot_ou_condensate [kg/s]"] * 3600.0,
            "``cop_sys [-]``": row["cop_sys [-]"],
            "Ceiling, ``max_capacity`` [kW]": ceiling["Q_max [W]"] / 1000.0,
        }
        assert set(rows) - {"Outdoor"} == set(figures)
        for label, number in figures.items():
            _quotes(rows[label][i], number, f"ashp.rst, wet outdoor coil table, {label}, {column}")


#: The sentence of a request at the ceiling answered with the ceiling's own state, with its labels and figures.
CEILING_STATE = re.compile(
    r"the row is the ceiling's own state, re-solved, with ``capacity_clamped == \"(\w+)\"`` and "
    r"``capacity_binding`` naming the limit \(default 10 kW unit at "
    + NUMBER
    + r" °C outdoor and a "
    + NUMBER
    + r" °C room at "
    + NUMBER
    + r" %: "
    + NUMBER
    + r" W with ``capacity_binding == \"(\w+)\"``\)"
)


def test_a_request_at_the_ceiling_answered_with_the_ceiling_state(page: str) -> None:
    found = CEILING_STATE.findall(_flat(page))
    assert len(found) == 1, "ashp.rst: the sentence of the ceiling's own state"
    clamped, T0, room, humidity, ceiling_W, binding = found[0]
    unit = _unit(hp_capacity=10000.0)
    ceiling = unit.max_capacity(_value(T0), _value(room), mode="cooling", RH_room=_value(humidity) / 100.0)
    assert ceiling["binding"] == binding
    _quotes(ceiling_W, ceiling["Q_max [W]"], "ashp.rst, ceiling of the hot-day condition")
    row = unit.analyze_steady(
        ceiling["Q_max [W]"], _value(T0), _value(room), RH_room=_value(humidity) / 100.0, return_dict=True
    )
    # The search of the request does not deliver it: the row is the ceiling's own state.
    assert (row["capacity_clamped"], row["capacity_binding"]) == (clamped, binding)
    assert row["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-9) and row["Q_unmet [W]"] == 0.0


def test_just_above_the_least_floor_delivery_the_fans_turn_down(page: str) -> None:
    figures = _sentence(
        page,
        "the default unit at 7/20 °C heating runs {} kW at a COP of {} with the outdoor fan at {} m³/s, near its "
        "smallest airflow of {} m³/s, against {} at {} kW; at 35/27 °C cooling it runs {} kW at {} with the indoor "
        "fan at {} m³/s, near its smallest airflow of {} m³/s, against {} at {} kW.",
    )
    unit = _unit()
    cases = (
        ("heating", -1.0, 7.0, 20.0, "dV_ou_a [m3/s]", unit.dV_ou_fan_a_min, figures[0:6]),
        ("cooling", 1.0, 35.0, 27.0, "dV_iu_a [m3/s]", unit.dV_iu_fan_a_min, figures[6:12]),
    )
    for mode, sign, T0, room, fan, smallest, (low, low_cop, flow, least, high_cop, high) in cases:
        rows = {}
        for cell in (low, high):
            row = unit.analyze_steady(sign * 1000.0 * _value(cell), T0, room, return_dict=True)
            assert row["failure_reason"] == "none" and row["Q_unmet [W]"] == 0.0, (mode, cell)
            rows[cell] = row
        assert rows[low]["cmp_rpm [rpm]"] / 60.0 == pytest.approx(unit.rps_min, abs=1e-6), mode
        assert rows[low]["cop_sys [-]"] < rows[high]["cop_sys [-]"], mode
        _quotes(low_cop, rows[low]["cop_sys [-]"], f"ashp.rst, {mode} COP just above the floor")
        _quotes(flow, rows[low][fan], f"ashp.rst, {mode} fan flow just above the floor")
        _quotes(least, smallest, f"ashp.rst, {mode} smallest fan airflow")
        _quotes(high_cop, rows[high]["cop_sys [-]"], f"ashp.rst, {mode} COP of the larger request")


def test_the_input_can_rise_with_the_room_humidity_on_the_pressure_ratio_floor(page: str) -> None:
    dry, humid, humidity = _sentence(
        page,
        "a 2.5 kW unit delivering 2 kW at 15 °C outdoor and 35 °C room draws {} W dry and {} W at {} % room humidity.",
    )
    unit = _unit(hp_capacity=2500.0)
    rows = [
        unit.analyze_steady(2000.0, 15.0, 35.0, return_dict=True),
        unit.analyze_steady(2000.0, 15.0, 35.0, RH_room=_value(humidity) / 100.0, return_dict=True),
    ]
    assert all(row["failure_reason"] == "none" for row in rows)
    _quotes(dry, rows[0]["E_tot [W]"], "ashp.rst, 2.5 kW unit dry")
    _quotes(humid, rows[1]["E_tot [W]"], "ashp.rst, 2.5 kW unit humid")
    assert rows[1]["E_tot [W]"] > rows[0]["E_tot [W]"]


def test_the_room_sensible_request_under_frost(page: str) -> None:
    capacity, request, room, T0, humidity, coil, power = _sentence(
        page,
        "(the default {} kW unit asked for {} kW of sensible heating in a {} °C room at {} °C outdoor and {} % outdoor "
        "humidity: a coil heat of {} W and an electrical input of {} W, both means)",
    )
    unit = _unit()
    assert unit.hp_capacity == 1000.0 * _value(capacity) and unit.defrost is not None
    frost = unit.analyze_steady(
        -1000.0 * _value(request),
        _value(T0),
        _value(room),
        RH_out=_value(humidity) / 100.0,
        request_basis="sensible",
        return_dict=True,
    )
    # The mean over frosting and defrost equals the request (the row reports the heat as a magnitude).
    assert frost["Q_room_sensible [W]"] == pytest.approx(1000.0 * _value(request), rel=1e-5)
    assert frost["Q_unmet [W]"] == 0.0 and frost["capacity_clamped"] is None
    _quotes(coil, abs(frost["Q_ref_iu [W]"]), "ashp.rst, coil heat of the sensible request under frost")
    # The coil heat hardly moves with the room; the input does, so it binds the room temperature.
    _quotes(power, frost["E_tot [W]"], "ashp.rst, electrical input of the sensible request under frost")


def test_the_room_sensible_request_at_the_ceiling(page: str) -> None:
    request, T0, room, humidity, delivered, unmet, coil_max = _sentence(
        page,
        "{} kW of sensible cooling in the room above ({} °C outdoor, a {} °C room at {} %) returns {} W with {} W "
        "unmet, at a coil heat of {} W.",
    )
    top = _unit().analyze_steady(
        1000.0 * _value(request),
        _value(T0),
        _value(room),
        RH_room=_value(humidity) / 100.0,
        request_basis="sensible",
        return_dict=True,
    )
    assert top["capacity_clamped"] == "max"
    _quotes(delivered, top["Q_room_sensible [W]"], "ashp.rst, sensible heat at the ceiling")
    _quotes(unmet, top["Q_unmet [W]"], "ashp.rst, unmet sensible load at the ceiling")
    _quotes(coil_max, top["Q_ref_iu [W]"], "ashp.rst, coil heat at the ceiling")
