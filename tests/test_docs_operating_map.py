"""The operating map of the documentation: its file against the library, and against what its script reads.

``scripts/data/figures/operating_map.py`` solves the grid and ``operating_map_ratings.py`` puts the standard rating
points on it. The chart itself is ``docs/source/_static/js/widgets/operating-map.js``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scripts.data.figures import operating_map

import tmhp
from tests._docs_figures import flat, sentence, value
from tmhp import operating_limits

DOCS = Path(__file__).resolve().parents[1] / "docs/source"


def _file(name: str) -> dict[str, Any]:
    loaded = json.loads((DOCS / f"_static/data/figures/{name}.json").read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


MAP, RATINGS = _file("operating-map"), _file("operating-map-ratings")
MACHINES = {machine["name"]: machine for machine in MAP["machines"]}
#: Cells solved again: the machine, the case, a source temperature and what holds the largest duty there.
CELLS = [
    ("ASHP", "Heating, room 20 °C", -10, "compressor"),
    ("ASHP", "Cooling, room 27 °C", 50, "condensing_temperature"),
    ("GSHP", "Heating, room 20 °C", 10, "cycle"),
    ("ASHPB", "50 °C", -10, "compressor"),
    ("ASHPB", "65 °C", 5, "compressor"),
    ("ASHPB", "65 °C", 20, "condensing_temperature"),
    ("GSHPB", "50 °C", -5, "source_fluid_freezing"),
    ("WSHPB", "65 °C", 20, "condensing_temperature"),
]


def _column(machine: str, case: str, at: float) -> dict[str, Any]:
    columns = next(item["columns"] for item in MACHINES[machine]["cases"] if item["name"] == case)
    found: dict[str, Any] = next(column for column in columns if column["at"] == at)
    return found


@pytest.fixture(scope="module")
def solves() -> dict[tuple[str, str], operating_map.Solve]:
    return {
        (machine.name, case): solve
        for machine in operating_map.machines()
        for case, (solve, _) in machine.cases.items()
    }


@pytest.mark.parametrize(("machine", "case", "at", "held"), CELLS)
def test_the_map_is_what_the_library_returns(
    machine: str, case: str, at: float, held: str, solves: dict[tuple[str, str], operating_map.Solve]
) -> None:
    solve, column = solves[machine, case], _column(machine, case, at)
    run = column["runs"][-1]
    middle = len(run["kW"]) // 2
    with operating_limits.silenced():
        inside = operating_map.ask(solve, at, run["kW"][middle])
        reduced = operating_map.ask(solve, at, run["kW"][-1] * 1.05)
        small = operating_map.ask(solve, at, column["runs"][0]["kW"][0] * 0.95)
    assert inside.runs and inside.held is None
    assert inside.cop == pytest.approx(run["cop"][middle], abs=0.02)
    assert inside.speed == pytest.approx(run["rps"][middle], abs=0.2)
    assert reduced.held == column["held"] == held
    comes_to = column.get("reduced", {"kW": run["kW"][-1], "cop": run["cop"][-1]})
    assert reduced.duty == pytest.approx(comes_to["kW"], rel=0.01)
    assert reduced.cop == pytest.approx(comes_to["cop"], abs=0.02)
    assert not small.runs and small.reason == column["off"][0][2]


@pytest.mark.parametrize(
    ("machine", "case", "at"),
    [
        ("ASHP", "Heating, room 20 °C", 10),
        ("ASHP", "Cooling, room 27 °C", 35),
        ("GSHP", "Heating, room 20 °C", 5),
        ("GSHP", "Cooling, room 27 °C", 15),
        ("ASHPB", "65 °C", 5),
    ],
)
def test_a_reading_between_two_points_is_near_what_the_library_returns(
    machine: str, case: str, at: float, solves: dict[tuple[str, str], operating_map.Solve]
) -> None:
    """The COP climbs steeply just above the least duty, where a straight line between two coarse points misses it."""
    for run in _column(machine, case, at)["runs"]:
        least, largest = run["kW"][0], run["kW"][-1]
        for share in (0.01, 0.03, 0.06, 0.12, 0.3, 0.6, 0.97):
            duty = least + share * (largest - least)
            with operating_limits.silenced():
                point = operating_map.ask(solves[machine, case], at, duty)
            assert point.runs and point.held is None
            read = {name: np.interp(duty, run["kW"], run[name]) for name in ("cop", "rps")}
            assert read["cop"] == pytest.approx(point.cop, abs=2 * operating_map.NEAR_COP), duty
            assert read["rps"] == pytest.approx(point.speed, abs=2 * operating_map.NEAR_RPS), duty


def test_a_request_far_above_the_range_can_come_to_less_than_the_largest_duty(
    solves: dict[tuple[str, str], operating_map.Solve],
) -> None:
    column = _column("ASHPB", "65 °C", 5)
    page = (DOCS / "results/operating-limits.rst").read_text(encoding="utf-8")
    met, asked, comes_to = sentence(
        page,
        "Against a 65 °C tank at 5 °C outdoors the default ASHPB meets a request of {} kW in full, and one of {} kW is "
        "reduced to {} kW.",
    )
    with operating_limits.silenced():
        full, reduced = (operating_map.ask(solves["ASHPB", "65 °C"], 5, value(duty)) for duty in (met, asked))
    assert full.held is None and full.duty == pytest.approx(value(met), rel=1e-3)
    assert value(comes_to) == round(reduced.duty, 1) == round(column["reduced"]["kW"], 1) < column["runs"][-1]["kW"][-1]


def test_the_step_of_the_air_source_ceiling_is_where_frost_begins() -> None:
    warm, cold = (
        _column("ASHPB", "50 °C", at)["runs"][-1]["kW"][-1]
        for at in (tmhp.defrost.T_OUT_MAX_DEFROST_C + 0.01, tmhp.defrost.T_OUT_MAX_DEFROST_C)
    )
    assert warm > 1.2 * cold


def test_every_column_lies_on_the_axes_and_names_what_the_script_can_say() -> None:
    assert MAP["bands"] == sorted(MAP["bands"]) and len(MAP["bands"]) == 5, "the ramp has six colours"
    assert MAP["start"] in MACHINES
    for machine in [*MAP["machines"], *RATINGS["machines"]]:
        base = MACHINES[machine["name"]]
        assert 0 <= machine["at"] < len(machine["cases"])
        assert 0 < base["nameplate"] < base["top"]
        for case in machine["cases"]:
            if "columns" not in case:
                assert case["from"] in {item["name"] for item in base["cases"]}
                continue
            places = [column["at"] for column in case["columns"]]
            assert places == sorted(set(places)) and places[0] <= case["start"] <= places[-1]
            for column in case["columns"]:
                for run in column["runs"]:
                    assert len(run["kW"]) == len(run["cop"]) == len(run["rps"]) and run["kW"] == sorted(run["kW"])
                    assert run["kW"][0] > 0 and run["kW"][-1] <= base["top"] * 1.0001
                if "reduced" in column:
                    assert column["held"] and 0 < column["reduced"]["kW"] < column["runs"][-1]["kW"][-1]
                assert {reason for *_, reason in column["off"]} <= set(MAP["reasons"])
                assert column.get("held") in {None, *MAP["limits"]}


def test_the_words_cover_the_limits_the_library_names() -> None:
    """A name the library gains without words here would stop the module, not a reader."""
    assert set(MAP["limits"]) == set(operating_map.LIMITS)
    assert set(MAP["reasons"]) == set(operating_map.REASONS) <= {limit.reason for limit in operating_limits.LIMITS}


@pytest.mark.parametrize("model", [tmhp.AirSourceHeatPump, tmhp.GroundSourceHeatPumpBoiler])
def test_the_rating_points_on_the_map_are_those_of_operating_range(model: type) -> None:
    machine = model()
    name = {tmhp.AirSourceHeatPump: "ASHP", tmhp.GroundSourceHeatPumpBoiler: "GSHPB"}[model]
    shown = next(item for item in RATINGS["machines"] if item["name"] == name)
    points = {point["name"]: point for case in shown["cases"] for point in case["points"]}
    rows = machine.operating_range()
    assert set(points) == {row["condition"].replace("-", "−") for _, row in rows.iterrows()}
    for _, row in rows.iterrows():
        point = points[row["condition"].replace("-", "−")]
        assert (point["status"] == "meets") == row["meets_request"]
        assert point["at"] == row["T_source_side [°C]"]
        assert point["cop"] == pytest.approx(row["cop_sys [-]"], abs=0.006)


def _alt(page: str, chart: str) -> str:
    """The alternative text of the chart named ``chart`` on a page."""
    text = (DOCS / page).read_text(encoding="utf-8")
    found: str = text.split(f"   :name: {chart}\n   :alt: ")[1].split("\n")[0]
    return found


def test_the_map_is_described_with_its_own_numbers() -> None:
    alt = _alt("results/operating-limits.rst", "operating-map-chart")
    assert MAP["start"] == "ASHPB" and "default ASHPB runs at against a 50 °C tank" in alt
    frost_ends = tmhp.defrost.T_OUT_MAX_DEFROST_C
    largest = [
        _column("ASHPB", "50 °C", at)["runs"][-1]["kW"][-1] for at in (-25, frost_ends, round(frost_ends + 0.01, 2))
    ]
    assert (
        "The largest duty rises from {:.1f} kW at −25 °C to {:.1f} kW at 5 °C, steps to {:.1f} kW where frost ends"
    ).format(*largest) in alt
    smallest = [_column("ASHPB", "50 °C", at)["runs"][0]["kW"][0] for at in (-25, 35)]
    assert "the smallest rises from {:.1f} to {:.1f} kW".format(*smallest) in alt


def test_the_map_of_the_gshp_is_described_with_its_own_numbers() -> None:
    alt = _alt("concepts/models/gshp.rst", "gshp-operating-map-chart")
    heating = [_column("GSHP", "Heating, room 20 °C", at)["runs"] for at in (0, 20, -5)]
    smallest = [runs[0]["kW"][0] for runs in heating]
    largest = [runs[-1]["kW"][-1] for runs in heating]
    assert (
        f"In heating the smallest duty rises from {smallest[0]:.1f} kW at 0 °C to {smallest[1]:.1f} kW at 20 °C and the "
        f"largest from {largest[0]:.1f} to {largest[1]:.1f} kW. In colder liquid the freezing limit lowers the largest "
        f"duty, to {largest[2]:.1f} kW at −5 °C."
    ) in alt


def test_the_fan_and_condensing_charts_are_described_with_their_own_numbers() -> None:
    fan = {row[0]: row[1:] for row in _file("fan-power")["table"]["rows"]}
    alt = _alt("concepts/shared/fans.rst", "fan-power-chart")
    assert f"to {fan[50.0][0]:.0f} % at half" in alt and f"at its floor of {fan[15.0][0]:.0f} % below about 42 %" in alt
    assert f"the ASHRAE curve gives {fan[50.0][1]:.0f} % at half and {fan[15.0][1]:.0f} % at 15 %" in alt
    default, _ = _file("fan-power")["series"]
    assert min(x for x, y in zip(default["x"], default["y"], strict=True) if y > fan[15.0][0]) == 42.5

    rows = _file("condensing-limits")["table"]["rows"]
    alt = _alt("results/operating-limits.rst", "condensing-limits-chart")
    assert len(rows) == 9 and "of nine refrigerants" in alt
    assert "from 65 °C for R407C, R410A and R32 to 100 °C for R600a" in alt
    assert [name for name, limit, _ in rows if limit == 65] == ["R407C", "R410A", "R32"] and rows[-1][:2] == [
        "R600a",
        100,
    ]
    assert all(limit - cutout == pytest.approx(7, abs=0.11) for name, limit, cutout in rows if name != "R407C")
    below = [name for name, _, cutout in rows if cutout < 65]
    assert f"The cut-outs of {', '.join(below[:-1])} and {below[-1]} lie below the 65 °C upper set point" in alt


def test_standard_conditions_says_what_the_rating_points_show() -> None:
    """The opening of the page and the text of its chart, against the points of the file."""
    page = (DOCS / "tutorials/standard-conditions.rst").read_text(encoding="utf-8")
    points = {
        (machine["name"], point["name"]): point
        for machine in RATINGS["machines"]
        for case in machine["cases"]
        for point in case["points"]
    }
    assert "The five default machines run at all of theirs and deliver the nameplate duty" in flat(page)
    assert len({machine for machine, _ in points}) == 5
    assert all(point["status"] == "meets" for point in points.values())
    warm, cold = sentence(page, "the default ASHPB with a system COP of {} at A7/W35 and {} at A−15/W55.")
    assert value(warm) == points["ASHPB", "A7/W35"]["cop"]
    assert value(cold) == points["ASHPB", "A−15/W55"]["cop"]
    # The example's machine falls short "in one of the eight": the eight conditions of an ASHPB.
    assert "falls short of its 15 kW in one of the eight" in flat(page)
    assert len([machine for machine, _ in points if machine == "ASHPB"]) == 8
