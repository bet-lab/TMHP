"""The ASHP theory page quotes the default air-to-air units: these tests keep the figures the model's.

``docs/source/concepts/models/ashp.rst`` tables the wet outdoor coil in
heating and the wet indoor coil in cooling, and quotes, in sentences and in the
comments of its code, the low-load operating points, the ceiling state a request
may be answered with, and rows of the room-sensible request.
Each figure is read off the page and compared with what the model returns
(:mod:`tests._docs_figures`).
"""

from __future__ import annotations

import math
import re
import warnings
from collections.abc import Callable
from pathlib import Path

import pytest
from CoolProp.HumidAirProp import HAPropsSI

from tests._compressor_double import CompressorDouble, build
from tests._docs_figures import NUMBER
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import table as _table
from tests._docs_figures import value as _value
from tests.test_ashp_envelope_ceiling import _mid_speed_dip
from tests.test_docs_examples import _find_block, _rst_python_blocks
from tmhp import AirSourceHeatPump, air_properties, heat_exchanger
from tmhp.compressor_envelope import BINDING_COMPRESSOR, BINDING_DISCHARGE
from tmhp.standard_conditions import RH_ROOM_COOLING_DEFAULT

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"
PAGE = DOCS / "concepts" / "models" / "ashp.rst"
#: The coil a column names.
COILS = {"dry": False, "wet": True}

#: A figure that is not the tail of a longer one, and a whole word (a name, a limit).
FIGURE = r"(?<![\d.,−-])" + NUMBER
WORD = r"(?<![\w-])([A-Za-z][\w-]*)(?![\w-])"


def _pattern(template: str) -> str:
    parts = re.split(r"(\{w?\})", _flat(template))
    return "".join(FIGURE if part == "{}" else WORD if part == "{w}" else re.escape(part) for part in parts)


def _cell(cell: str, template: str) -> list[str]:
    """The figures and words of a table cell that is ``template`` and nothing else."""
    match = re.fullmatch(_pattern(template), _flat(cell).strip())
    assert match, f"{cell!r} is not {template!r}"
    return list(match.groups())


def _read(text: str, template: str) -> list[str]:
    """The figures at the ``{}`` and the words at the ``{w}`` of ``template``, which ``text`` has exactly once."""
    found = re.findall(_pattern(template), _flat(text))
    assert len(found) == 1, f"on the page {len(found)} times, not once: {template!r}"
    return [found[0]] if isinstance(found[0], str) else list(found[0])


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
    return PAGE.read_text()


WET_TABLE = "The default {} kW unit heating a {} °C room at {} kW, {} % outdoor humidity, frost and defrost included:"
#: The rows of the table, in their order.
WET_TABLE_ROWS = (
    ":math:`T_e` [°C]",
    "``Q_ou_latent [W]``",
    "Water taken out [kg/h]",
    "``cop_sys [-]``",
    "Ceiling, ``max_capacity`` [kW]",
)


def test_the_wet_outdoor_coil_table(page: str) -> None:
    capacity, room, request, humidity = _read(page, WET_TABLE)
    rows = _table(
        page, f"The default {capacity} kW unit heating a {room} °C room at {request} kW, {humidity} % outdoor"
    )
    columns = rows["Outdoor"]
    assert columns == ["7 °C dry", "7 °C wet", "2 °C dry", "2 °C wet", "−7 °C dry", "−7 °C wet"]
    # The header first, then the rows in their order.
    assert list(rows) == ["Outdoor", *WET_TABLE_ROWS]
    units = {wet: _unit(outdoor_wet_coil=wet) for wet in (False, True)}
    for unit in units.values():
        assert unit.hp_capacity == 1000.0 * _value(capacity) and unit.defrost is not None  # frost and defrost included
    T_room, RH_out, Q_r_iu = _value(room), _value(humidity) / 100.0, -1000.0 * _value(request)  # heating: negative
    for i, column in enumerate(columns):
        outdoor, coil = _cell(column, "{} °C {w}")
        unit, T0 = units[COILS[coil]], _value(outdoor)
        row = unit.analyze_steady(Q_r_iu=Q_r_iu, T0=T0, T_a_room=T_room, RH_out=RH_out, return_dict=True)
        assert row["failure_reason"] == "none" and row["Q_unmet [W]"] == 0.0, column
        ceiling = unit.max_capacity(T0, T_room, mode="heating", RH_out=RH_out)
        figures = (
            row["T_ref_evap_sat [°C]"],
            row["Q_ou_latent [W]"],
            row["m_dot_ou_condensate [kg/s]"] * 3600.0,
            row["cop_sys [-]"],
            ceiling["Q_max [W]"] / 1000.0,
        )
        for label, number in zip(WET_TABLE_ROWS, figures, strict=True):
            _quotes(rows[label][i], number, f"ashp.rst, wet outdoor coil table, {label}, {column}")


def test_what_a_wet_coil_is_worth(page: str) -> None:
    """The two sentences that stand for the folded tables: the outdoor cases solved, the indoor ones read."""
    request, coldest, mildest, *figures = _read(
        page,
        "At {} kW between {} and {} °C outdoors, the wet coil evaporates {} to {} K warmer than a dry one, "
        "and the COP is {} to {} % higher.",
    )
    columns = _table(page, "The default 4 kW unit heating a 20 °C room at 4 kW, 84 % outdoor")["Outdoor"]
    temperatures = sorted({_value(_cell(column, "{} °C {w}")[0]) for column in columns})
    assert [_value(coldest), _value(mildest)] == [temperatures[0], temperatures[-1]]
    units = [_unit(outdoor_wet_coil=wet) for wet in (False, True)]
    warmer, higher = [], []
    for T0 in temperatures:
        dry, wet = (
            unit.analyze_steady(Q_r_iu=-1000.0 * _value(request), T0=T0, T_a_room=20.0, RH_out=0.84, return_dict=True)
            for unit in units
        )
        warmer.append(wet["T_ref_evap_sat [°C]"] - dry["T_ref_evap_sat [°C]"])
        higher.append(100.0 * (wet["cop_sys [-]"] / dry["cop_sys [-]"] - 1.0))
    for cell, figure in zip(figures, (min(warmer), max(warmer), min(higher), max(higher)), strict=True):
        _quotes(cell, figure, "ashp.rst, what the wet outdoor coil is worth")
    indoor = _table(page, "Default 4 kW unit, 35 °C outdoor, 27 °C room, 4 kW coil heat")
    dry, humid, humidity, sensible_dry, sensible_humid = _read(
        page,
        "``E_tot`` falls from {} W with a dry coil to {} W at {} % room humidity, and the sensible part from {} to {} W.",
    )
    first, last = indoor["0, 0.3"], indoor[f"{_value(humidity) / 100:.1f}"]
    assert [_value(dry), _value(humid)] == [_value(first[-2]), _value(last[-2])]
    assert [_value(sensible_dry), _value(sensible_humid)] == [_value(row[2].split(" / ")[0]) for row in (first, last)]


def test_the_wet_indoor_coil_table(page: str) -> None:
    """The cooling table over the room humidity, each row solved; its first row holds for a dry coil and for 0.3."""
    given = _read(page, "Default {} kW unit, {} °C outdoor, {} °C room, {} kW coil heat")
    capacity, T0, T_room, request = (_value(figure) for figure in given)
    unit = _unit()
    assert unit.hp_capacity == 1000.0 * capacity
    rows = _table(page, "Default 4 kW unit, 35 °C outdoor, 27 °C room, 4 kW coil heat")
    assert list(rows) == ["Room humidity", "0, 0.3", "0.4", "0.47 (default)", "0.5", "0.6", "0.7", "0.8"]
    for label, (dew_points, evaporating, heats, *rest) in list(rows.items())[1:]:
        for humidity, dew_point in zip(
            label.split(", "), dew_points.split(" / ")[-len(label.split(", ")) :], strict=True
        ):
            number, _, default = humidity.partition(" ")
            assert not default or float(number) == RH_ROOM_COOLING_DEFAULT
            RH_room = None if default else float(number)  # the default row is solved without a humidity
            row = unit.analyze_steady(
                Q_r_iu=1000.0 * request, T0=T0, T_a_room=T_room, RH_room=RH_room, return_dict=True
            )
            assert row["failure_reason"] == "none" and row["Q_unmet [W]"] == 0.0, humidity
            if float(number) > 0.0:
                dew = HAPropsSI("D", "T", T_room + 273.15, "R", float(number), "P", 101325.0) - 273.15
                _quotes(dew_point, dew, f"ashp.rst, wet indoor coil table, dew point, {humidity}")
            figures = (
                row["T_ref_evap_sat [°C]"],
                row["Q_iu_sensible [W]"],
                row["Q_iu_latent [W]"],
                row["SHR_iu [-]"],
                row["m_dot_iu_condensate [kg/s]"] * 3600.0,
                row["E_tot [W]"],
                row["cop_sys [-]"],
            )
            for cell, figure in zip((evaporating, *heats.split(" / "), *rest), figures, strict=True):
                _quotes(cell, figure, f"ashp.rst, wet indoor coil table, {humidity}")


@pytest.mark.parametrize(
    ("marker", "values"),
    [
        ("row = ashp.analyze_steady(Q_r_iu=4000, T0=35.0, T_a_room=27.0, RH_room=0.5)", 7),
        ("zone = dict(T0=35.0, T_a_room=27.0, RH_room=0.5)", 6),
    ],
)
def test_the_rows_of_the_code_hold_what_their_comments_say(marker: str, values: int) -> None:
    """``row["key"]  # figure``: the figure a comment starts with (in W or kW) is the value before it."""
    code = _find_block(_rst_python_blocks(PAGE), marker)
    namespace: dict = {}
    exec(compile(code, str(PAGE), "exec"), namespace)
    stated = re.findall(r'^(\w+\["[^"]+"\]) +# (?:about )?([\d.]+(?:e-\d+)?)( kW)?', code, flags=re.MULTILINE)
    assert len(stated) == values, stated
    for expression, figure, kilowatt in stated:
        number = eval(expression, namespace) / (1000.0 if kilowatt else 1.0)
        mantissa, _, exponent = figure.partition("e")
        _quotes(mantissa, number / 10.0 ** int(exponent or 0), f"ashp.rst, {expression}")


def test_what_the_density_of_the_inlet_air_is_worth(page: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The default unit against the same model with standard air of 15 degC on both coils."""
    unit = _unit()
    warm = {"nameplate": (4000.0, 35.0, 27.0), "half": (2000.0, 35.0, 27.0), "hot": (4000.0, 45.0, 30.0)}
    cold = [(-duty, T0, 20.0) for duty in (4000.0, 2000.0) for T0 in (7.0, 0.0, -7.0, -15.0)]
    fan_law = {T0: air_properties.air_density(T0) / 1.225 - 1.0 for T0 in (-25.0, 35.0)}

    def solve() -> tuple[dict, list, float]:
        ceiling = unit.max_capacity(7.0, 20.0, mode="heating")["Q_max [W]"]
        return (
            {name: unit.analyze_steady(*case) for name, case in warm.items()},
            [unit.analyze_steady(*case) for case in cold],
            ceiling,
        )

    cooling, heating, ceiling = solve()
    with monkeypatch.context() as patch:
        for module in (air_properties, heat_exchanger):
            patch.setattr(module, "air_density", lambda *_: 1.225)
        standard_cooling, standard_heating, standard_ceiling = solve()

    def lower(row: dict, standard: dict) -> float:
        return 100.0 * (1.0 - row["cop_sys [-]"] / standard["cop_sys [-]"])

    warmer, liquid = _read(
        page,
        "(at −7 to −15 °C the evaporating temperature is {} K higher at nameplate capacity; at half load it is the "
        "lowest one the superheat needs, with either air) and the indoor coil loses 1.7 % at a 20 °C room (the "
        "condensing temperature is {} K higher).",
    )
    for row, standard in zip(heating[2:4], standard_heating[2:4], strict=True):
        _quotes(warmer, row["T_ref_evap_sat [°C]"] - standard["T_ref_evap_sat [°C]"], "ashp.rst, density, evaporating")
    for row, standard in zip(heating[:4], standard_heating[:4], strict=True):
        _quotes(
            liquid, row["T_ref_cond_sat_l [°C]"] - standard["T_ref_cond_sat_l [°C]"], "ashp.rst, density, condensing"
        )
    for row, standard in zip(heating[4:], standard_heating[4:], strict=True):
        assert row["T_ref_evap_sat [°C]"] == pytest.approx(standard["T_ref_evap_sat [°C]"], abs=0.01)
    at_rating, higher, at_half, higher_at_half = _read(
        page,
        "from 7 to −15 °C the COP at nameplate capacity is between {} % lower and {} % higher, and at half load "
        "between {} % lower and {} % higher.",
    )
    changes = [-lower(row, standard) for row, standard in zip(heating, standard_heating, strict=True)]
    _quotes(at_rating, -changes[0], "ashp.rst, density, heating at 7/20 degC")
    _quotes(higher, changes[3], "ashp.rst, density, heating at -15/20 degC")
    assert (changes[0], changes[3]) == (min(changes[:4]), max(changes[:4]))
    _quotes(at_half, -min(changes[4:]), "ashp.rst, density, heating at half load")
    _quotes(higher_at_half, max(changes[4:]), "ashp.rst, density, heating at half load, the most it gains")
    assert (changes[4], changes[7]) == (min(changes[4:]), max(changes[4:]))  # the mildest and the coldest case
    colder, nameplate, half, hot = _read(
        page,
        "At 35 °C outdoors and a 27 °C room the evaporating temperature at nameplate capacity is {} K lower and the "
        "COP {} % lower ({} % at half load). At a 30 °C room and 45 °C outdoors the COP at nameplate capacity is {} % "
        "lower.",
    )
    evaporating = [rows["nameplate"]["T_ref_evap_sat [°C]"] for rows in (cooling, standard_cooling)]
    _quotes(colder, evaporating[1] - evaporating[0], "ashp.rst, density, evaporating temperature in cooling")
    for figure, case in ((nameplate, "nameplate"), (half, "half"), (hot, "hot")):
        _quotes(figure, lower(cooling[case], standard_cooling[case]), f"ashp.rst, density, cooling, {case}")
    ceiling_loss, share = _read(
        page,
        "falls with the room-air density, by {} % at a 20 °C room. It is the heating ceiling of the default unit "
        "in mild weather: at 7 °C / 20 °C, {} % of its nameplate",
    )
    _quotes(ceiling_loss, 100.0 * (1.0 - ceiling / standard_ceiling), "ashp.rst, density, heating ceiling")
    _quotes(share, 100.0 * ceiling / unit.hp_capacity, "ashp.rst, heating ceiling at 7/20 degC")
    # The fan law that is not applied: the change of the outdoor fan's power, and its share of the total input.
    add, take, of_total = _read(
        page,
        "Applied, it would add {} % to the outdoor fan's power at −25 °C and take {} % off it at 35 °C, which is about "
        "{} % of the total input in both cases.",
    )
    _quotes(add, 100.0 * fan_law[-25.0], "ashp.rst, fan law at -25 degC")
    _quotes(take, -100.0 * fan_law[35.0], "ashp.rst, fan law at 35 degC")
    coldest = unit.analyze_steady(-3100.0, -25.0, 20.0)  # near the most it delivers there, 3.19 kW
    for row, T0 in ((coldest, -25.0), (cooling["nameplate"], 35.0)):
        assert row["failure_reason"] == "none" and row["Q_unmet [W]"] == 0.0
        _quotes(of_total, 100.0 * abs(fan_law[T0]) * row["E_ou_fan [W]"] / row["E_tot [W]"], f"ashp.rst, fan law, {T0}")


def test_what_sets_the_largest_heating_duty_of_a_default_unit(page: str) -> None:
    """In mild, cold and colder air: the ceiling of three default units as a share of the nameplate, and its limit."""
    template = (
        "at {}/{} °C, {} % of the nameplate at {} kW, {} % at {} kW and {} % at {} kW, with ``capacity_binding == "
        '"{w}"``.'
    )
    mild, cold, colder = re.findall(_pattern(template), _flat(page))
    assert (mild[-1], cold[-1], colder[-1]) == ("cycle", BINDING_COMPRESSOR, BINDING_DISCHARGE)
    assert _value(mild[0]) > _value(cold[0]) > _value(colder[0])
    for T0, room, *shares, binding in (mild, cold, colder):
        for share, capacity in zip(shares[::2], shares[1::2], strict=True):
            unit = _unit(hp_capacity=1000.0 * _value(capacity))
            ceiling = unit.max_capacity(_value(T0), _value(room), mode="heating")
            assert ceiling["binding"] == binding, (T0, capacity)
            _quotes(share, 100.0 * ceiling["Q_max [W]"] / unit.hp_capacity, f"ashp.rst, ceiling at {T0} °C, {capacity}")


def test_the_fans_share_of_the_nameplate(page: str) -> None:
    indoor, least, most = _read(
        page, "The indoor fan draws about {} % of the nameplate capacity at rated flow, both fans together {} to {} %."
    )
    unit = _unit()
    rows = [unit.analyze_steady(*case) for case in ((-4000.0, 7.0, 20.0), (4000.0, 35.0, 27.0))]
    both = sorted(100.0 * (row["E_iu_fan [W]"] + row["E_ou_fan [W]"]) / unit.hp_capacity for row in rows)
    for row in rows:
        _quotes(indoor, 100.0 * row["E_iu_fan [W]"] / unit.hp_capacity, "ashp.rst, indoor fan's share")
    _quotes(least, both[0], "ashp.rst, fans' share in heating")
    _quotes(most, both[1], "ashp.rst, fans' share in cooling")


#: The sentence of a request at the ceiling answered with the ceiling's own state, with its labels and figures.
CEILING_STATE = (
    "Where it does not, the row is the ceiling's own state, re-solved, with "
    '``capacity_clamped == "{w}"`` and ``capacity_binding`` naming the limit (default {} kW unit at {} °C outdoor '
    'and a {} °C room at {} %: {} W with ``capacity_binding == "{w}"``).'
)


def test_a_request_at_the_ceiling_answered_with_the_ceiling_state(page: str) -> None:
    clamped, capacity, T0, room, humidity, ceiling_W, binding = _read(page, CEILING_STATE)
    unit = _unit(hp_capacity=1000.0 * _value(capacity))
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
    figures = _read(
        page,
        "The smallest requests run at wider approaches, with a coil turned down to its fan's smallest airflow, and "
        "their COP is lower: "
        "the default unit at {}/{} °C heating runs {} kW at a COP of {} with the outdoor fan "
        "at {} m³/s, near its smallest airflow of {} m³/s, against {} at {} kW; at {}/{} °C cooling it runs {} kW at "
        "{} with the indoor fan at {} m³/s, near its smallest airflow of {} m³/s, against {} at {} kW.",
    )
    unit = _unit()
    cases = (
        ("heating", -1.0, "dV_ou_a [m3/s]", unit.dV_ou_fan_a_min, figures[0:8]),
        ("cooling", 1.0, "dV_iu_a [m3/s]", unit.dV_iu_fan_a_min, figures[8:16]),
    )
    for mode, sign, fan, smallest, (T0, room, low, low_cop, flow, least, high_cop, high) in cases:
        rows = {}
        for cell in (low, high):
            row = unit.analyze_steady(sign * 1000.0 * _value(cell), _value(T0), _value(room), return_dict=True)
            assert row["failure_reason"] == "none" and row["Q_unmet [W]"] == 0.0, (mode, cell)
            rows[cell] = row
        assert rows[low]["cmp_rpm [rpm]"] / 60.0 == pytest.approx(unit.rps_min, abs=1e-6), mode
        assert low != high and rows[low]["cop_sys [-]"] < rows[high]["cop_sys [-]"], mode
        assert rows[low][fan] < rows[high][fan], mode  # the smaller request's coil is turned down
        _quotes(low_cop, rows[low]["cop_sys [-]"], f"ashp.rst, {mode} COP just above the floor")
        _quotes(flow, rows[low][fan], f"ashp.rst, {mode} fan flow just above the floor")
        _quotes(least, smallest, f"ashp.rst, {mode} smallest fan airflow")
        _quotes(high_cop, rows[high]["cop_sys [-]"], f"ashp.rst, {mode} COP of the larger request")


def test_the_input_can_rise_with_the_room_humidity_on_the_pressure_ratio_floor(page: str) -> None:
    capacity, request, T0, room, dry, humid, humidity = _read(
        page,
        "Where the pressure ratio is on its floor a warmer evaporator lifts the condensing temperature with it, and "
        "the input can rise: a {} kW unit delivering {} kW at {} °C outdoor and {} °C room draws {} W dry "
        "(``RH_room=0``) and {} W at {} % room humidity.",
    )
    unit = _unit(hp_capacity=1000.0 * _value(capacity))
    conditions = (1000.0 * _value(request), _value(T0), _value(room))  # cooling: a positive request
    rows = [
        unit.analyze_steady(*conditions, RH_room=0.0, return_dict=True),
        unit.analyze_steady(*conditions, RH_room=_value(humidity) / 100.0, return_dict=True),
    ]
    assert all(row["failure_reason"] == "none" for row in rows)
    _quotes(dry, rows[0]["E_tot [W]"], "ashp.rst, 2.5 kW unit dry")
    _quotes(humid, rows[1]["E_tot [W]"], "ashp.rst, 2.5 kW unit humid")
    assert rows[1]["E_tot [W]"] > rows[0]["E_tot [W]"]
    # On the pressure-ratio floor, the wetter room's warmer evaporator lifts the condensing temperature.
    assert all(row["pr_cmp [-]"] == pytest.approx(unit.PR_cycle_min, rel=1e-9) for row in rows)
    assert rows[1]["T_ref_evap_sat [°C]"] > rows[0]["T_ref_evap_sat [°C]"]
    assert rows[1]["T_ref_cond_sat_v [°C]"] > rows[0]["T_ref_cond_sat_v [°C]"]


def test_the_room_sensible_request_under_frost(page: str) -> None:
    capacity, request, room, T0, humidity, coil, power = _read(
        page,
        "In heating with frost the row is the mean over frosting and defrost, and that mean equals the request "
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
    request, delivered, unmet, coil_max = _read(
        page,
        "Asked for {} kW of sensible cooling in the room above, the unit delivers {} W with {} W unmet, at a coil "
        "heat of {} W.",
    )
    unit = _unit()
    # The room above is the zone of the example.
    zone = re.search(r"zone = dict\(T0=([\d.]+), T_a_room=([\d.]+), RH_room=([\d.]+)\)", page)
    assert zone
    conditions = dict(zip(("T0", "T_a_room", "RH_room"), map(float, zone.groups()), strict=True))
    top = unit.analyze_steady(1000.0 * _value(request), **conditions, request_basis="sensible", return_dict=True)
    assert top["capacity_clamped"] == "max"
    # The largest coil duty the unit delivers there.
    ceiling = unit.max_capacity(conditions["T0"], conditions["T_a_room"], mode="cooling", RH_room=conditions["RH_room"])
    assert top["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-6)
    _quotes(delivered, top["Q_room_sensible [W]"], "ashp.rst, sensible heat at the ceiling")
    _quotes(unmet, top["Q_unmet [W]"], "ashp.rst, unmet sensible load at the ceiling")
    _quotes(coil_max, top["Q_ref_iu [W]"], "ashp.rst, coil heat at the ceiling")


def test_a_wet_indoor_coil_has_no_exergy_destruction_of_its_own(page: str) -> None:
    assert (
        "On a row whose coil removes water, ``Xc_iu_hx [W]``, ``X_eff_iu_hx [-]`` and ``X_eff_sys [-]`` are therefore "
        "NaN."
    ) in _flat(page)
    row = _unit(hp_capacity=2500.0).analyze_steady(2000.0, 15.0, 35.0, RH_room=0.9, return_dict=True)
    assert row["failure_reason"] == "none" and row["Q_iu_latent [W]"] > 0.0  # cooling, and the coil removes water
    # Exergy into the indoor coil less exergy out of it: refrigerant from the expansion valve to the compressor
    # suction, air from the coil inlet to the coil outlet (before the fan).
    balance = row["X_ref_exp_out [W]"] + row["X_a_iu_in [W]"] - row["X_ref_cmp_in [W]"] - row["X_a_iu_mid [W]"]
    assert balance < 0.0  # negative: not a destruction
    assert all(math.isnan(row[key]) for key in ("Xc_iu_hx [W]", "X_eff_iu_hx [-]", "X_eff_sys [-]"))


def _edge(state: Callable[[float], object], low: float, high: float) -> float:
    """The duty [W] between ``low`` and ``high`` at which ``state`` changes, to 0.1 W."""
    below = state(low)
    assert state(high) != below, (low, high, below)
    while high - low > 0.1:
        middle = 0.5 * (low + high)
        low, high = (middle, high) if state(middle) == below else (low, middle)
    return high


def test_where_the_default_room_humidity_leaves_the_indoor_coil_dry(page: str) -> None:
    T0, room, capacity, least, lower, upper, share_small, small, share_large, large = _read(
        page,
        "At the default room humidity, {} °C outdoor and a {} °C room, the default {} kW unit runs from {} kW up. It "
        "removes water at requests below {} kW and above {} kW, and its coil stays dry between them. The upper bound "
        "is {} % of the nameplate on a {} kW unit and {} % on a {} kW unit.",
    )

    def wet(unit: AirSourceHeatPump) -> Callable[[float], bool]:
        def removes_water(request: float) -> bool:
            row = unit.analyze_steady(request, _value(T0), _value(room), return_dict=True)
            assert row["failure_reason"] == "none", request
            water = row["Q_iu_latent [W]"] > 0.0
            # No moist-air exergy: the coil's balance is reported where it removes no water, and nowhere else.
            assert all(math.isnan(row[key]) is water for key in ("Xc_iu_hx [W]", "X_eff_iu_hx [-]")), request
            return water

        return removes_water

    default = wet(_unit())
    assert _unit().hp_capacity == 1000.0 * _value(capacity)
    middle = 500.0 * (_value(upper) + _value(lower))
    assert not default(middle)
    _quotes(lower, _edge(default, 900.0 * _value(lower), middle) / 1000.0, "ashp.rst, indoor coil dry from")

    def runs(request: float) -> bool:
        row = _unit().analyze_steady(request, _value(T0), _value(room), return_dict=True)
        if row["failure_reason"] != "none":
            assert row["failure_reason"] == "compressor_min_speed" and row["Q_iu_latent [W]"] == 0.0, request
        return row["failure_reason"] == "none"

    _quotes(least, _edge(runs, 800.0 * _value(least), 1000.0 * _value(lower)) / 1000.0, "ashp.rst, least that runs")
    (off,) = _read(page, "With a request below {} kW the unit is off and removes no water.")
    assert off == least
    # Dry room air gives the coil's exergy columns in every row that runs; an off row has no efficiency there either.
    assert "``RH_room=0`` gives them at every cooling point that runs." in _flat(page)
    for request in (300.0, 1000.0, 2000.0, 4000.0, 12000.0):
        row = _unit().analyze_steady(request, _value(T0), _value(room), RH_room=0.0, return_dict=True)
        assert (row["failure_reason"] == "none") is (request > 300.0), request
        assert math.isfinite(row["Xc_iu_hx [W]"]), request
        assert math.isfinite(row["X_eff_iu_hx [-]"]) is (request > 300.0), request
    _quotes(upper, _edge(default, middle, 1000.0 * _value(capacity)) / 1000.0, "ashp.rst, indoor coil dry to")
    for share, size in ((share_small, small), (share_large, large)):
        nameplate = 1000.0 * _value(size)
        edge = _edge(wet(_unit(hp_capacity=nameplate)), 0.45 * nameplate, nameplate)
        _quotes(share, 100.0 * edge / nameplate, f"ashp.rst, indoor coil dry to, {size} kW unit")


#: The smallest cooling requests that run in mild weather, and the reason below them.
SMALL_REQUESTS = (
    'Such a request is off with ``failure_reason == "{w}"``: about {} kW is the least for the default unit at {} °C '
    "outdoor and a {} °C room at {} %. At the default {} % and with the dry coil the unit runs down to {} and {} kW "
    "there, and a smaller request is off for the compressor's lowest speed "
    '(``"{w}"``). At {} °C outdoor the reason is ``"{w}"`` at the default humidity too, below {} kW.'
)


def test_the_smallest_cooling_request_in_mild_weather_and_what_stops_it(page: str) -> None:
    figures = _read(page, SMALL_REQUESTS)
    coil, least_wet, T0, room, humid, default, least_default, least_dry, speed, cooler, again, least_cooler = figures
    unit = _unit()
    assert _value(default) == 100.0 * RH_ROOM_COOLING_DEFAULT
    for floor, outdoor, humidity, reason in (
        (least_wet, T0, {"RH_room": _value(humid) / 100.0}, coil),
        (least_default, T0, {}, speed),
        (least_dry, T0, {"RH_room": 0.0}, speed),
        (least_cooler, cooler, {}, again),
    ):

        def outcome(request: float, outdoor: str = outdoor, humidity: dict = humidity) -> str:
            return unit.analyze_steady(request, _value(outdoor), _value(room), return_dict=True, **humidity)[
                "failure_reason"
            ]

        page_floor = 1000.0 * _value(floor)
        assert outcome(1.1 * page_floor) == "none"
        assert {outcome(share * page_floor) for share in (0.05, 0.3, 0.6, 0.9)} == {reason}, (outdoor, humidity)
        _quotes(floor, _edge(outcome, 0.9 * page_floor, 1.1 * page_floor) / 1000.0, f"ashp.rst, floor at {outdoor} °C")


def test_every_duty_between_the_floor_and_the_ceiling_runs_in_the_cold(page: str) -> None:
    capacity, T0, room, floor, top, reason, reported = _read(
        page,
        "It is a diagnostic, not a threshold: the default {} kW unit at {} °C outdoor and a {} °C room runs every duty "
        "from {} kW up to its ceiling of {} kW, a smaller request is off with "
        '``failure_reason == "{w}"``, and that off row reports ``Q_min [W]`` as {} kW.',
    )
    unit = _unit()
    assert unit.hp_capacity == 1000.0 * _value(capacity)
    T0, room = _value(T0), _value(room)
    ceiling = unit.max_capacity(T0, room, mode="heating")["Q_max [W]"]
    _quotes(top, ceiling / 1000.0, "ashp.rst, heating ceiling in the cold")

    def runs(duty: float) -> bool:
        row = unit.analyze_steady(-duty, T0, room, return_dict=True)  # heating: negative
        if row["failure_reason"] == "none":
            assert row["capacity_clamped"] is None and row["Q_unmet [W]"] == 0.0, duty
            return True
        assert (row["failure_reason"], row["capacity_clamped"]) == (reason, "min"), duty
        return False

    off = unit.analyze_steady(-500.0 * _value(floor), T0, room, return_dict=True)  # half the floor
    assert (off["failure_reason"], off["capacity_clamped"]) == (reason, "min")
    _quotes(reported, off["Q_min [W]"] / 1000.0, "ashp.rst, Q_min of the off row in the cold")
    # The smallest duty that runs, to 1 W: below it every request is off.
    lo, hi = 500.0 * _value(floor), off["Q_min [W]"]
    assert not runs(lo) and runs(hi)
    while hi - lo > 1.0:
        mid = 0.5 * (lo + hi)
        lo, hi = (lo, mid) if runs(mid) else (mid, hi)
    least = hi
    _quotes(floor, least / 1000.0, "ashp.rst, smallest duty that runs in the cold")
    start = 500.0 * _value(floor)
    assert not any(runs(start + f * (lo - start)) for f in (0.25, 0.5, 0.75, 1.0))  # smaller requests are off
    # The off row's Q_min is the smallest duty that runs, to the 1 W of the bisection (it was 20 W above it
    # before the rating-point LMTD defaults of #311).
    assert 0.0 <= off["Q_min [W]"] - least < 1.0
    # Every duty between the two runs as asked: no refusal below a duty that runs.
    n = 24
    for i in range(n + 1):
        duty = least * 1.001 + (ceiling * 0.999 - least * 1.001) * i / n
        row = unit.analyze_steady(-duty, T0, room, return_dict=True)
        assert row["failure_reason"] == "none" and row["capacity_clamped"] is None, duty
        assert row["Q_unmet [W]"] == 0.0, duty


@pytest.mark.earlier_defaults  # the constructed case of tests/test_ashp_envelope_ceiling.py, on its machine
def test_a_refused_request_runs_at_a_smaller_duty_or_is_off(page: str) -> None:
    """A request below the ceiling that is refused runs at a smaller duty or is off, and can be off although a
    smaller duty runs.

    The compressor of the case is least efficient at mid speed (``_mid_speed_dip``), with the outdoor fan held at
    its largest airflow, at -25 degC outdoor and a 24.5 degC room: 3.05 kW runs as asked, a 1.7 kW request runs at a
    smaller duty (0.82 kW, held by the discharge limit), and a 1.4 kW request is off although 0.81 kW runs.
    """
    text = _flat(page)
    assert (
        "A request below the ceiling that is refused either runs at a smaller duty, again with ``capacity_clamped == "
        '"max"`` and the binding that names the limit, as the water-heating models do, or is off with a '
        "``failure_reason``. The smaller duty need not be the largest one that runs, and a request can be off "
        "although a smaller duty runs."
    ) in text
    default = _unit(ref="R32", defrost=None)
    unit = build(
        AirSourceHeatPump,
        CompressorDouble(eta_ov=_mid_speed_dip),
        ref="R32",
        defrost=None,
        dV_ou_fan_a_min=default.dV_ou_fan_a_max,
    )

    def solve(duty: float) -> dict:
        return unit.analyze_steady(-duty, -25.0, 24.5, return_dict=True, postprocess=False)

    assert unit.max_capacity(-25.0, 24.5, mode="heating")["Q_max [W]"] > 3050.0
    larger = solve(3050.0)
    assert larger["failure_reason"] == "none" and larger["capacity_clamped"] is None
    # A refused request below it runs at a smaller duty, short of the request.
    reduced = solve(1700.0)
    assert reduced["failure_reason"] == "none" and reduced["capacity_clamped"] == "max"
    assert reduced["capacity_binding"] == BINDING_DISCHARGE
    assert abs(reduced["Q_ref_iu [W]"]) < 1400.0
    # A request between them can be off although a smaller duty runs.
    smaller, off = solve(810.0), solve(1400.0)
    assert smaller["failure_reason"] == "none" and smaller["capacity_clamped"] is None
    assert not off["hp_is_on"] and off["failure_reason"] != "none"


def test_a_cooling_request_just_under_the_ceiling_can_run_at_the_ceiling(page: str) -> None:
    """With a wet indoor coil, a cooling request a little under the ceiling can run at the ceiling, above the request:
    at the hot-day condition the page quotes for a request at the ceiling, 0.001 % under its ceiling."""
    text = _flat(page)
    assert (
        "A cooling request just under the ceiling can instead run at the ceiling, a little above the request, where "
        "the indoor coil is solved wet (*Requests near the ends of the range with a wet coil*, below)."
    ) in text
    clamped, capacity, T0, room, humidity, _, binding = _read(page, CEILING_STATE)
    unit = _unit(hp_capacity=1000.0 * _value(capacity))
    RH_room = _value(humidity) / 100.0
    ceiling = unit.max_capacity(_value(T0), _value(room), mode="cooling", RH_room=RH_room)["Q_max [W]"]
    request = ceiling * (1.0 - 1e-5)
    row = unit.analyze_steady(request, _value(T0), _value(room), RH_room=RH_room, return_dict=True)
    assert (row["capacity_clamped"], row["capacity_binding"]) == (clamped, binding)
    assert request < row["Q_ref_iu [W]"] == pytest.approx(ceiling, rel=1e-9) and row["Q_unmet [W]"] == 0.0


def test_a_request_refused_from_below_is_off_while_a_larger_one_runs(page: str) -> None:
    """With a room humidity, a cooling request the fans' smallest airflows refuse from below is off with
    ``hx_not_converged`` while a larger one runs: the default 4 kW unit at 0 degC outdoor and a 27 degC room at 2 %
    humidity, the case the page quotes for the coil equation (1 150 W was refused before the rating-point LMTD
    defaults of #311, whose smallest airflows refuse up to 1 138 W there)."""
    text = _flat(page)
    assert (
        'Asked for 1,130 W at 0 °C outdoor and a 27 °C room, the default unit is off with ``"cycle_invalid"`` at '
        '``RH_room=0`` and, with ``RH_room=0.02``, off for the coil (0 W, ``"hx_not_converged"``), while 1,140 W runs.'
    ) in text
    unit = _unit()
    dry = unit.analyze_steady(1130.0, 0.0, 27.0, return_dict=True, RH_room=0.0)
    assert dry["failure_reason"] == "cycle_invalid" and dry["Q_ref_iu [W]"] == 0.0
    refused = unit.analyze_steady(1130.0, 0.0, 27.0, return_dict=True, RH_room=0.02)
    assert refused["failure_reason"] == "hx_not_converged" and refused["capacity_clamped"] is None
    assert refused["Q_ref_iu [W]"] == 0.0 and refused["Q_unmet [W]"] == pytest.approx(1130.0, rel=1e-12)
    larger = unit.analyze_steady(1140.0, 0.0, 27.0, return_dict=True, RH_room=0.02)
    assert larger["failure_reason"] == "none" and larger["capacity_clamped"] is None


def test_code_searches_no_smaller_duty_for_a_request_refused_from_below(monkeypatch: pytest.MonkeyPatch) -> None:
    """Code behaviour, not a page figure: for a request the fans' smallest airflows refuse from below
    (``AirSourceHeatPump._MIN_AIRFLOW``) the unit is off without a search of smaller duties
    (``_largest_deliverable_duty`` is never started under that request). The page states only the outcome; this
    keeps the exception in ``analyze_steady`` that leaves such a request out of the reduction. The case is the one
    above: the default 4 kW unit, cooling 1,130 W at 0 degC outdoor and a 27 degC room at 2 % humidity."""
    unit = _unit()
    searched: list[float] = []
    search = AirSourceHeatPump._largest_deliverable_duty

    def spy(self, sign, q_top, *args, **kwargs):
        searched.append(abs(float(q_top)))
        return search(self, sign, q_top, *args, **kwargs)

    monkeypatch.setattr(AirSourceHeatPump, "_largest_deliverable_duty", spy)
    refused = unit.analyze_steady(1130.0, 0.0, 27.0, return_dict=True, RH_room=0.02)
    assert refused["failure_reason"] == "hx_not_converged" and not refused["hp_is_on"]
    assert 1130.0 not in searched, f"a smaller duty was searched under the refused request: {searched}"


def test_the_sensible_heat_does_not_rise_with_the_coil_duty_everywhere(page: str) -> None:
    capacity, T0, room, humidity, *figures = _read(
        page,
        "A {} kW unit at {} °C outdoor and a {} °C room at {} % takes {} W at a coil heat of {} W and {} W at {} W. A "
        "request in such a stretch is met",
    )
    unit = _unit(hp_capacity=1000.0 * _value(capacity))
    conditions = dict(T0=_value(T0), T_a_room=_value(room), RH_room=_value(humidity) / 100.0)
    rows = [unit.analyze_steady(_value(duty), **conditions) for duty in figures[1::2]]
    for row, sensible in zip(rows, figures[::2], strict=True):
        _quotes(sensible, row["Q_room_sensible [W]"], "ashp.rst, sensible heat where condensation sets in")
    assert rows[0]["Q_ref_iu [W]"] < rows[1]["Q_ref_iu [W]"]
    assert rows[0]["Q_room_sensible [W]"] > rows[1]["Q_room_sensible [W]"]


def test_a_held_outdoor_fan_leaves_a_sensible_request_without_a_duty(page: str) -> None:
    capacity, T0, room, humidity, low, low_coil, high, high_coil = _read(
        page,
        "A {} kW unit at {} °C outdoor and a {} °C room at {} % takes {} W at a coil heat of {} W and {} W at {} W. A "
        "request between the two gets the lower row and the difference as ``Q_unmet [W]``.",
    )
    largest = _unit().dV_ou_fan_a_max
    unit = _unit(hp_capacity=1000.0 * _value(capacity), dV_ou_fan_a_min=largest, dV_ou_fan_a_max=largest)
    conditions = dict(T0=_value(T0), T_a_room=_value(room), RH_room=_value(humidity) / 100.0)
    for sensible, coil in ((low, low_coil), (high, high_coil)):
        row = unit.analyze_steady(_value(coil), **conditions)
        _quotes(sensible, row["Q_room_sensible [W]"], "ashp.rst, sensible heat with the outdoor fan held")
    between = 0.5 * (_value(low) + _value(high))
    row = unit.analyze_steady(between, **conditions, request_basis="sensible")
    assert row["Q_room_sensible [W]"] == pytest.approx(_value(low), rel=0.01)
    assert row["Q_unmet [W]"] == pytest.approx(between - row["Q_room_sensible [W]"])


def test_a_held_fan_can_leave_a_request_short_under_the_ceiling(page: str) -> None:
    capacity, T0, room, ceiling_W, below, delivered = _read(
        page,
        "A {} kW unit with its outdoor fan held at the largest flow, at {} °C outdoor and a saturated {} °C room, has "
        "a ceiling of {} W and runs a request {} % under it at {} W.",
    )
    largest = _unit(hp_capacity=1000.0 * _value(capacity)).dV_ou_fan_a_max
    unit = _unit(hp_capacity=1000.0 * _value(capacity), dV_ou_fan_a_min=largest, dV_ou_fan_a_max=largest)
    ceiling = unit.max_capacity(_value(T0), _value(room), mode="cooling", RH_room=1.0)["Q_max [W]"]
    row = unit.analyze_steady((1.0 - _value(below) / 100.0) * ceiling, _value(T0), _value(room), RH_room=1.0)
    _quotes(ceiling_W, ceiling, "ashp.rst, ceiling with the outdoor fan held")
    _quotes(delivered, row["Q_ref_iu [W]"], "ashp.rst, delivered under that ceiling")
    assert row["capacity_clamped"] == "max" and row["Q_unmet [W]"] > 0.0


def test_the_calibration_solves_water_heating_rows_by_default() -> None:
    """The page: ``calibrate_compressor`` solves water-heating rows by default, and no air-to-air adapter ships."""
    import inspect

    from tmhp import compressor_calibration

    default = inspect.signature(compressor_calibration.calibrate_compressor).parameters["adapter"].default
    assert default is None  # None: BoilerCatalogue
    adapters = [
        obj
        for _, obj in inspect.getmembers(compressor_calibration, inspect.isclass)
        if obj.__module__ == compressor_calibration.__name__ and callable(getattr(obj, "solve", None))
    ]
    assert [obj.__name__ for obj in adapters if obj is not compressor_calibration.CatalogueAdapter] == [
        "BoilerCatalogue"
    ]
    assert compressor_calibration.BoilerCatalogue().name.startswith("AirSourceHeatPumpBoiler")
