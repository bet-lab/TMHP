"""The pages of the ground- and the water-source boiler quote sizes, edges and duties: these tests keep them.

``docs/source/concepts/models/gshpb.rst`` and ``wshpb.rst``, and on their guides in ``docs/source/models`` the
operating map of each machine (``scripts/data/figures/operating_map_gshpb.py``, ``operating_map_wshpb.py``). The
condensing limit, the tank set points and the g-function of the GSHPB page are in ``test_docs_ground_theory.py``.
"""

from __future__ import annotations

import json
import re
import warnings
from pathlib import Path
from typing import Any

import pytest

import tmhp
from tests._docs_figures import flat, quotes, sentence, table, value
from tmhp import GroundSourceHeatPumpBoiler, WaterSourceHeatPumpBoiler
from tmhp.constants import c_w, rho_w

DOCS = Path(__file__).resolve().parents[1] / "docs/source"
MODELS = {"gshpb": GroundSourceHeatPumpBoiler, "wshpb": WaterSourceHeatPumpBoiler}
Boiler = GroundSourceHeatPumpBoiler | WaterSourceHeatPumpBoiler


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _page(family: str) -> str:
    return (DOCS / f"concepts/models/{family}.rst").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def pages() -> dict[str, str]:
    return {family: _page(family) for family in MODELS}


@pytest.fixture(scope="module")
def default() -> dict[str, Any]:
    return {family: model() for family, model in MODELS.items()}


def _capacity_flow(boiler: Boiler) -> float:
    """Heat capacity flow of the loop [W/K]."""
    return boiler.source_fluid.rho * boiler.source_fluid.cp * boiler.dV_b_f_m3s


# --- The operating maps -----------------------------------------------------------------------------------


def _edges(family: str) -> dict[tuple[str, float], list[Any]]:
    rows = json.loads((DOCS / f"_static/data/figures/operating-map-{family}.json").read_text(encoding="utf-8"))
    return {(row[0].split(", ")[1], row[1]): row[2:] for row in rows["table"]["rows"]}


def _alt(family: str) -> str:
    guide = (DOCS / f"models/{family}.rst").read_text(encoding="utf-8")
    return guide.split(f"   :name: {family}-operating-map\n   :alt: ")[1].split("\n")[0]


def test_the_map_of_the_gshpb_is_described_with_its_own_edges() -> None:
    alt, edges = _alt("gshpb"), _edges("gshpb")
    cold, brine, warm = sentence(
        alt,
        "rises from {} kW at −5 °C, where the freezing limit of the loop liquid holds it, to {} kW at 0 °C and {} kW "
        "at 20 °C, where the compressor is at its highest speed",
    )
    assert [cold, brine, warm] == [edges["50 °C", at][1] for at in (-5, 0, 20)]
    assert [edges["50 °C", at][2] for at in (-5, 0, 20)] == ["Freezing limit", "Highest speed", "Highest speed"]
    smallest = sentence(alt, "The smallest rises from {} kW at −5 °C to {} kW at 20 °C.")
    assert smallest == [edges["50 °C", at][0] for at in (-5, 20)]


def test_the_map_of_the_wshpb_is_described_with_its_own_edges() -> None:
    alt, edges = _alt("wshpb"), _edges("wshpb")
    shown = sentence(
        alt,
        "is {} kW at 5 °C, where the freezing limit of the loop liquid holds it, and rises from {} kW at 10 °C to {} "
        "kW at 30 °C, where the compressor is at its highest speed",
    )
    assert shown == [edges["50 °C", at][1] for at in (5, 10, 30)]
    assert [edges["50 °C", at][2] for at in (5, 10, 30)] == ["Freezing limit", "Highest speed", "Highest speed"]
    assert sentence(alt, "The smallest rises from {} to {} kW") == [edges["50 °C", at][0] for at in (5, 30)]


@pytest.mark.parametrize(
    ("family", "phrase"),
    [
        ("gshpb", "With liquid at {} °C and a {} °C tank the default machine delivers {} kW at its lowest speed"),
        ("wshpb", "with liquid at {} °C and a {} °C tank the default machine delivers {} kW at its lowest speed"),
    ],
)
def test_the_smallest_duty(family: str, phrase: str, pages: dict[str, str], default: dict[str, Any]) -> None:
    source, tank, smallest = sentence(pages[family], phrase)
    row = default[family].analyze_steady(T_tank_w=value(tank), T_source=value(source), Q_ref_tank=1000.0)
    assert row["failure_reason"] == "compressor_min_speed" and row["capacity_clamped"] == "min"
    quotes(smallest, row["Q_min [W]"] / 1e3, f"{family}, duty at the lowest speed")


# --- Sizes ------------------------------------------------------------------------------------------------


def test_the_table_of_sizes_of_the_gshpb(pages: dict[str, str], default: dict[str, Any]) -> None:
    page, boiler = pages["gshpb"], default["gshpb"]
    assert boiler.m_dot_w_rated == pytest.approx(boiler.hp_capacity / (c_w * boiler.dT_w_rated))
    source = 0.75 * boiler.hp_capacity
    assert source / _capacity_flow(boiler) == pytest.approx(3.0)
    per_kw, total, water = sentence(
        page, "{} L/min per kW with the default 25 % ethylene glycol ({} L/min at 8 kW), {} with water"
    )
    lpm = boiler.dV_b_f_m3s * 60e3
    quotes(per_kw, lpm / 8.0, "loop flow per kW")
    quotes(total, lpm, "loop flow at 8 kW")
    quotes(water, 6000.0 / (rho_w * c_w * 3.0) * 60e3 / 8.0, "loop flow per kW, water")
    pump, pump_8 = sentence(page, "ASHRAE ground-loop pumping grade B, {} W per kW ({} W at 8 kW)")
    quotes(pump, boiler.E_pmp / 8.0, "pump power per kW")
    quotes(pump_8, boiler.E_pmp, "pump power at 8 kW")


def test_the_bore_field_grows_with_the_capacity(pages: dict[str, str]) -> None:
    one, *rest = sentence(pages["gshpb"], "one borehole up to {} kW, {} at {} kW, {} × {} at {} kW, {} × {} at {} kW.")
    largest = value(one) * 1e3
    assert GroundSourceHeatPumpBoiler(hp_capacity=largest).N_1 == 1
    assert GroundSourceHeatPumpBoiler(hp_capacity=largest + 100.0).N_1 == 2
    count, at, a, b, at_2, c, d, at_3 = (int(value(cell)) for cell in rest)
    for kw, field in ((at, (count, 1)), (at_2, (a, b)), (at_3, (c, d))):
        built = GroundSourceHeatPumpBoiler(hp_capacity=kw * 1e3)
        assert (built.N_1, built.N_2, built.H_b) == (*field, 200.0)


def test_the_example_of_the_gshpb_prints_what_its_comments_say(pages: dict[str, str]) -> None:
    boiler = GroundSourceHeatPumpBoiler(hp_capacity=12_000)
    page = pages["gshpb"]
    assert f"# {boiler.N_1} {boiler.N_2} {boiler.H_b}\n" in page
    assert f"# {boiler.ground_flow_ref_lpm:.1f} L/min\n" in page
    assert f"# {boiler.E_pmp:.0f} W\n" in page


def test_the_differences_of_the_wshpb(pages: dict[str, str], default: dict[str, Any]) -> None:
    page, water, ground = pages["wshpb"], default["wshpb"], default["gshpb"]
    rows = table(page, "What differs from the ground-source boiler")
    assert f"``Ts``, {water.Ts:.0f} °C, at every step" in flat(page)
    assert f"down to {water.source_fluid.T_min_C:.0f} °C" in rows["Loop liquid"][0]
    assert f"down to −{-ground.source_fluid.T_min_C:.0f} °C" in rows["Loop liquid"][1]
    assert ground.source_fluid.name == "MEG-25%" and water.source_fluid.name == "water"
    for cell, boiler in zip(rows["Loop flow"], (water, ground), strict=True):
        (flow,) = sentence(cell, "{} L/min per kW")
        quotes(flow, boiler.dV_b_f_m3s * 60e3 / 8.0, "loop flow per kW")
    assert water.UA_water == pytest.approx(ground.UA_ground)
    for cell, boiler in zip(rows["Rating point"], (water, ground), strict=True):
        assert cell in boiler.rated_condition.standard
    assert not hasattr(water, "tank_model") and hasattr(ground, "tank_model")
    solar = [name for name in tmhp.__all__ if name.startswith("GSHPB_")]
    assert rows["Solar variants"] == ["None", {5: "Five"}[len(solar)]]
    assert not [name for name in tmhp.__all__ if name.startswith("WSHPB_")]


def test_the_coil_and_the_rating_of_the_wshpb(pages: dict[str, str], default: dict[str, Any]) -> None:
    page, boiler = pages["wshpb"], default["wshpb"]
    (length,) = sentence(page, "the pipe is {} m long, or longer where the rated source heat")
    long, at = sentence(page, "at 50 W per metre: {} m at {} kW.")
    assert boiler.H_b == value(length)
    assert WaterSourceHeatPumpBoiler(hp_capacity=value(at) * 1e3).H_b == value(long)
    (cop,) = sentence(page, "At W10/W35 the default machine has a cycle COP of {}.")
    row = boiler.analyze_steady(**boiler.operating_range().set_index("condition").loc["W10/W35", "inputs"])
    quotes(cop, row["cop_ref [-]"], "WSHPB, cycle COP at W10/W35")
    (colder,) = sentence(page, "returns {} K colder than the water in the default machine at its rated duty")
    eps = boiler._coil_effectiveness()
    quotes(colder, 0.75 * boiler.hp_capacity / _capacity_flow(boiler) * (1.0 / eps - 1.0), "coil approach")


def test_the_freezing_edge_of_the_wshpb(pages: dict[str, str], default: dict[str, Any]) -> None:
    page, boiler = pages["wshpb"], default["wshpb"]
    duty, full, off = sentence(
        page,
        "so the machine delivers its {} kW down to about {} °C. Below that it delivers less, and below about {} °C it "
        "does not run.",
    )

    def row(source: float) -> dict[str, Any]:
        result: dict[str, Any] = boiler.analyze_steady(T_tank_w=50.0, T_source=source, Q_ref_tank=value(duty) * 1e3)
        return result

    assert row(value(full) + 0.5)["capacity_binding"] is None
    assert row(value(full) - 0.5)["capacity_binding"] == "source_fluid_freezing"
    assert row(value(off) + 0.5)["failure_reason"] == "none"
    assert row(value(off) - 0.5)["failure_reason"] == "source_fluid_freezing"


def test_the_mixture_example_of_the_wshpb(pages: dict[str, str]) -> None:
    page = pages["wshpb"]
    limit, duty = sentence(page, "# down to {} °C"), sentence(page, "Q_ref_tank=8_000) # {} kW")
    boiler = WaterSourceHeatPumpBoiler(source_fluid="MPG-25%")
    quotes(limit[0], boiler.source_fluid.T_min_C, "limit of 25 % propylene glycol")
    row = boiler.analyze_steady(T_tank_w=45, T_source=1.0, Q_ref_tank=8_000)
    quotes(duty[0], row["Q_ref_tank [W]"] / 1e3, "duty with 25 % propylene glycol")
    assert row["capacity_binding"] is None


def test_the_headings_answer_the_question_of_each_page(pages: dict[str, str]) -> None:
    """What the reader came for stands before the mechanics: the differences, the sizes, then where it runs."""
    for page in pages.values():
        titles = re.findall(r"^(.+)\n=+$", page, re.MULTILINE)
        assert (
            titles.index("Default sizing")
            < titles.index("Where the machine runs")
            < titles.index("Source-side mechanics")
        )
    assert flat(pages["wshpb"]).index("What differs from the ground-source boiler") < flat(pages["wshpb"]).index(
        "Default sizing"
    )
