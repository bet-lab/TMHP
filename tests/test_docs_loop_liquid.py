"""The page on the loop liquid quotes limits, duties and properties: these tests keep them the library's.

``docs/source/concepts/shared/loop-liquid.rst`` with its two charts, whose data files are written from the library by
``scripts/data/figures/loop_liquid_limit.py`` and ``loop_liquids.py``.
"""

from __future__ import annotations

import dataclasses
import json
import re
import warnings
from pathlib import Path
from typing import Any

import pytest

import tmhp
from tests._docs_figures import NUMBER
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import sentence as _sentence
from tests._docs_figures import value as _value
from tmhp import GroundSourceHeatPump, GroundSourceHeatPumpBoiler, WaterSourceHeatPumpBoiler
from tmhp.source_fluid import SOURCE_FLUID_PRESETS, resolve_source_fluid

DOCS = Path(__file__).resolve().parents[1] / "docs/source"


def _table(name: str) -> dict[tuple[str, ...], dict[str, Any]]:
    """The rows of a chart's table by their words: each a value by the name of its column."""
    table = json.loads((DOCS / f"_static/data/figures/{name}.json").read_text(encoding="utf-8"))["table"]
    words = [column for column, value in zip(table["columns"], table["rows"][0], strict=True) if isinstance(value, str)]
    rows = [dict(zip(table["columns"], row, strict=True)) for row in table["rows"]]
    return {tuple(row[word] for word in words): row for row in rows}


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


@pytest.fixture(scope="module")
def page() -> str:
    return (DOCS / "concepts/shared/loop-liquid.rst").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def boiler() -> GroundSourceHeatPumpBoiler:
    return GroundSourceHeatPumpBoiler()


# --- The largest duty near the limit ----------------------------------------------------------------------


def test_the_limits_of_the_default_liquids(page: str, boiler: GroundSourceHeatPumpBoiler) -> None:
    ground, water = _sentence(
        page,
        "GSHP and GSHPB run on 25 % ethylene glycol by default, which may cool down to {} °C, and WSHPB on water, "
        "which may cool down to {} °C.",
    )
    for model in (boiler, GroundSourceHeatPump()):
        assert model.source_fluid.name == "MEG-25%"
        _quotes(ground, model.source_fluid.limit_C, "limit of the ground-source default")
    source = WaterSourceHeatPumpBoiler().source_fluid
    assert source.name == "water"
    _quotes(water, source.limit_C, "limit of the water-source default")


def test_the_duties_the_page_reads_off_the_chart(page: str) -> None:
    rows = _table("loop-liquid-limit")
    default = rows["Ethylene glycol 25 %", "Default"]
    full, off = _sentence(
        page, "With the default liquid the machine delivers its 8 kW down to {} °C and stops at {} °C."
    )
    assert (_value(full), _value(off)) == (default["8 kW from [°C]"], default["Runs from [°C]"])
    (doubled,) = _sentence(page, "At twice the default flow the machine delivers its 8 kW down to {} °C.")
    assert _value(doubled) == rows["Ethylene glycol 25 %", "Twice the default"]["8 kW from [°C]"]
    alt = _flat(page)
    minus = lambda value: f"{value:.1f}".replace("-", "−")  # noqa: E731
    glycol, propylene, water = (
        (minus(rows[name, "Default"]["8 kW from [°C]"]), minus(rows[name, "Default"]["Runs from [°C]"]))
        for name in ("Ethylene glycol 25 %", "Propylene glycol 30 %", "Water")
    )
    assert f"gives 8 kW from {glycol[0]} °C and runs from {glycol[1]} °C" in alt
    assert f"30 % propylene glycol from {propylene[0]} and {propylene[1]} °C" in alt
    assert f"and water from {water[0]} and {water[1]} °C" in alt


@pytest.mark.parametrize("liquid", ["water", "MEG-25%"])
def test_the_water_source_boiler_has_the_same_curves(page: str, liquid: str) -> None:
    (within,) = _sentence(page, "A WSHPB with the same liquid and tank has the same curves within {} %.")
    ground = GroundSourceHeatPumpBoiler(source_fluid=liquid)
    water = WaterSourceHeatPumpBoiler(source_fluid=liquid)
    limit = ground.source_fluid.limit_C
    for above in (1.0, 2.0, 3.0, 6.0):
        case = {"T_tank_w": 50.0, "T_source": limit + above, "Q_ref_tank": 20_000.0}
        duties = [model.analyze_steady(**case)["Q_ref_tank [W]"] / 1000 for model in (ground, water)]
        assert duties[0] > 0 and duties[0] == pytest.approx(duties[1], rel=_value(within) / 100), case


def test_the_loop_difference_at_the_nameplate_and_the_default_pump_power(boiler: GroundSourceHeatPumpBoiler) -> None:
    """'by about 3 K at the nameplate duty', and 'The default ``E_pmp`` follows the capacity and not the flow'."""
    row = boiler.analyze_steady(T_tank_w=50.0, T_source=0.0, Q_ref_tank=8000.0)
    assert 2.5 <= row["T_bhe_f_out [°C]"] - row["T_bhe_f_in [°C]"] <= 3.0
    doubled = GroundSourceHeatPumpBoiler(ground_flow_ref_lpm=2 * boiler.ground_flow_ref_lpm)
    assert doubled.E_pmp == boiler.E_pmp > 0


# --- The liquids ------------------------------------------------------------------------------------------


def test_the_table_of_the_liquids_states_the_values_of_the_library(page: str) -> None:
    rows = {name: row for (name,), row in _table("loop-liquids").items()}
    assert set(rows) == set(SOURCE_FLUID_PRESETS)
    alt = _flat(page)
    for name, row in rows.items():
        fluid = resolve_source_fluid(name)
        assert row["Freezing point [°C]"] == pytest.approx(fluid.T_freeze_C, abs=1e-3)
        assert row["Limit [°C]"] == pytest.approx(fluid.T_freeze_C + 3.0, abs=1e-3)
        assert row["Viscosity at 0 °C [mPa·s]"] == pytest.approx(1000 * fluid.viscosity(0.0), abs=1e-3)
    for words, name in (
        ("−12.4 °C for 25 % ethanol", "ethanol-25%"),
        ("−11.6 °C for 30 % ethylene glycol", "MEG-30%"),
        ("−9.8 °C for 30 % propylene glycol", "MPG-30%"),
        ("−8.0 °C for 25 % ethylene glycol", "MEG-25%"),
        ("3.0 °C for water", "water"),
    ):
        assert words in alt
        _quotes(words.split()[0], rows[name]["Limit [°C]"], name)
    for name in ("water", "MEG-25%", "MPG-25%", "ethanol-20%"):
        assert f'``"{name}"``' in page and name in rows


def test_mixtures_are_two_to_four_times_as_viscous_as_water(page: str) -> None:
    water = resolve_source_fluid("water").viscosity(0.0)
    ratios = [resolve_source_fluid(name).viscosity(0.0) / water for name in SOURCE_FLUID_PRESETS if name != "water"]
    assert (round(min(ratios)), round(max(ratios))) == (2, 4), ratios
    assert "At 0 °C the mixtures are two to four times as viscous as water" in _flat(page)


def test_the_nameplates_at_which_the_default_flow_turns_laminar(page: str) -> None:
    glycol, propylene = _sentence(
        page,
        "25 % ethylene glycol stays turbulent down to about {} kW of nameplate for each borehole, and propylene glycol "
        "of the same strength down to about {} kW.",
    )
    rows = {name: row for (name,), row in _table("loop-liquids").items()}
    for cell, name in ((glycol, "MEG-25%"), (propylene, "MPG-25%")):
        flow_per_kW = GroundSourceHeatPumpBoiler(source_fluid=name).ground_flow_ref_lpm / 8.0
        _quotes(cell, rows[name]["Turbulent from [L/min per borehole]"] / flow_per_kW, name)


# --- What a row says --------------------------------------------------------------------------------------


def test_the_examples_deliver_what_their_comments_say(page: str) -> None:
    models = {
        "gshpb": GroundSourceHeatPumpBoiler(),
        "water": GroundSourceHeatPumpBoiler(source_fluid="water"),
    }
    calls = re.findall(
        r"^   (gshpb|water)\.analyze_steady\(T_tank_w=(\d+), T_source=(-?\d+), Q_ref_tank=(\d+)\) +# (.*)$", page, re.M
    )
    assert len(calls) == 6
    for name, tank, source, duty, comment in calls:
        row = models[name].analyze_steady(T_tank_w=float(tank), T_source=float(source), Q_ref_tank=float(duty))
        if comment == "off: source_fluid_freezing":
            assert (row["hp_is_on"], row["failure_reason"]) == (False, "source_fluid_freezing")
            assert row["Q_ref_tank [W]"] == row["E_tot [W]"] == 0
            continue
        heat, leaves = (figure for figure in re.findall(NUMBER, comment))
        _quotes(heat, row["Q_ref_tank [W]"] / 1000.0, comment)
        _quotes(leaves, row["T_bhe_f_in [°C]"], comment)
        reduced = row["Q_ref_tank [W]"] < float(duty) - 1.0
        assert row["capacity_clamped"] == ("max" if reduced else None)
        assert row["capacity_binding"] == ("source_fluid_freezing" if reduced else None)
        if reduced:
            assert row["Q_max [W]"] == pytest.approx(row["Q_ref_tank [W]"])


def test_evaporator_margin_to_the_leaving_liquid(page: str, boiler: GroundSourceHeatPumpBoiler) -> None:
    w55, w35 = _sentence(
        page,
        "the refrigerant evaporates {} K below the leaving liquid at the B0/W55 rating ({} K at B0/W35)",
    )
    rows = boiler.operating_range().set_index("condition")
    for cell, condition in ((w55, "B0/W55"), (w35, "B0/W35")):
        row = boiler.analyze_steady(**rows.loc[condition, "inputs"])
        _quotes(
            cell,
            row["T_bhe_f_in [°C]"] - row["T_ref_evap_sat [°C]"],
            f"loop-liquid.rst, evaporator margin at {condition}",
        )


def test_the_refrigerant_can_be_colder_than_the_freezing_point(page: str, boiler: GroundSourceHeatPumpBoiler) -> None:
    tank, source, leaves, above, freezing, evaporates = _sentence(
        page,
        "with a {} °C tank, a {} °C source and 8 kW, the default liquid leaves at {} °C, {} K above its freezing point "
        "of {} °C, and the refrigerant evaporates at {} °C.",
    )
    row = boiler.analyze_steady(T_tank_w=_value(tank), T_source=_value(source), Q_ref_tank=8000.0)
    _quotes(leaves, row["T_bhe_f_in [°C]"], "leaving liquid")
    _quotes(freezing, boiler.source_fluid.T_freeze_C, "freezing point")
    _quotes(above, row["T_bhe_f_in [°C]"] - boiler.source_fluid.T_freeze_C, "margin")
    _quotes(evaporates, row["T_ref_evap_sat [°C]"], "evaporating temperature")
    assert row["T_ref_evap_sat [°C]"] < boiler.source_fluid.T_freeze_C


# --- What the liquid changes ------------------------------------------------------------------------------


def test_at_the_default_flow_the_liquid_changes_the_limit_and_the_borehole_only(
    page: str, boiler: GroundSourceHeatPumpBoiler
) -> None:
    """'heat and COP are the same for glycol and for water', and the two borehole resistances."""
    glycol, water = _sentence(page, "{} m·K/W for the default GSHPB, against {} with water.")
    with_water = GroundSourceHeatPumpBoiler(source_fluid="water")
    _quotes(glycol, boiler.R_b, "borehole resistance with glycol")
    _quotes(water, with_water.R_b, "borehole resistance with water")
    case = {"T_tank_w": 50.0, "T_source": 10.0, "Q_ref_tank": 8000.0}
    rows = [model.analyze_steady(**case) for model in (boiler, with_water)]
    for key in ("Q_ref_tank [W]", "cop_sys [-]", "T_bhe_f_in [°C]"):
        assert rows[0][key] == pytest.approx(rows[1][key], rel=1e-6), key


def test_the_coupled_solver_reports_the_borehole_wall_too_low_with_glycol(page: str) -> None:
    """The loop balance takes the heat capacity of water: exact with water, 0.05 to 0.2 K low with the default glycol."""
    share, given, four, one = _sentence(
        page,
        "is then too low by {} % of the loop temperature difference. A wall given as {} °C comes back as {} °C from "
        "the four boreholes of the example in :doc:`/concepts/shared/ground-flow`, and as {} °C from the default GSHPB",
    )
    wall = _value(given)

    def field(fluid: str) -> dict:
        model = GroundSourceHeatPump(
            hp_capacity=8000.0,
            N_1=2,
            N_2=2,
            H_b=100.0,
            source_fluid=fluid,
            ground_flow_ref_lpm=80.0,
            ground_flow_control="optimal_power",
            variable_Rb=True,
            variable_ground_hx_UA=True,
        )
        return model.analyze_steady(Q_r_iu=-5000.0, T0=7.0, T_a_room=20.0, T_bhe_wall=wall)

    def single(fluid: str) -> dict:
        model = GroundSourceHeatPumpBoiler(source_fluid=fluid, ground_flow_control="optimal_power")
        return model.analyze_steady(T_tank_w=45.0, T_source=wall, Q_ref_tank=8000.0, T_bhe_wall=wall)

    for cell, run in ((four, field), (one, single)):
        row = run("MEG-25%")
        _quotes(cell, row["T_bhe [°C]"], "loop-liquid.rst, borehole wall of the coupled solver")
        difference = row["T_bhe_f_out [°C]"] - row["T_bhe_f_in [°C]"]
        _quotes(share, 100.0 * (wall - row["T_bhe [°C]"]) / difference, "loop-liquid.rst, share of the loop difference")
        assert run("water")["T_bhe [°C]"] == pytest.approx(wall, abs=1e-3)


def test_the_liquids_of_your_own_are_accepted(page: str) -> None:
    """The fold's two fluids: a limit of its own, and one the loop never reaches."""
    code = page[page.index("      brine = SourceFluid(") : page.index("      no_limit =")]
    assert "T_min_C=-10.0" in code
    never = dataclasses.replace(resolve_source_fluid("water"), T_freeze_C=-60.0, T_min_C=None)
    row = GroundSourceHeatPumpBoiler(source_fluid=never).analyze_steady(T_tank_w=50.0, T_source=0.0, Q_ref_tank=8000.0)
    assert row["failure_reason"] == "none" and row["Q_ref_tank [W]"] == pytest.approx(8000.0)
    assert issubclass(tmhp.OperatingLimitWarning, UserWarning)
