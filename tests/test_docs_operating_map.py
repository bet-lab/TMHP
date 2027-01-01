"""The operating maps of the documentation: their files against the library, and against what their script reads.

``scripts/data/figures/operating_map.py`` solves the map of each machine and ``operating_map_ratings.py`` puts the
standard rating points on them. The chart itself is ``docs/source/_static/js/widgets/operating-map.js``;
``scripts/check_docs_ui.py`` holds what it says against the files.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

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


ALL, RATINGS = _file("operating-map"), _file("operating-map-ratings")
FILES = {name: _file(name) for name in ALL["maps"]}
MACHINES = {machine["name"]: machine for data in FILES.values() for machine in data["machines"]}
CASES = [(name, case["name"]) for name, machine in MACHINES.items() for case in machine["cases"]]

#: Readings solved again: the places a review found a map with fewer points wrong at, by machine, case, source
#: temperature [°C] and request [kW], and twelve of every case drawn at random.
REVIEWED = [
    ("ASHPB", "65 °C", -22, 10.0),
    ("ASHPB", "65 °C", -22, 20.0),
    ("ASHPB", "65 °C", -22, 25.0),
    ("ASHPB", "65 °C", -22, 40.0),
    ("ASHPB", "65 °C", -15, 16.0),
    ("ASHPB", "65 °C", -15, 20.0),
    ("ASHPB", "65 °C", -15, 40.0),
    ("ASHPB", "65 °C", 5, 17.0),
    ("ASHPB", "65 °C", 5, 17.5),
    ("GSHPB", "65 °C", 13, 2.5),
    ("GSHP", "Heating, room 20 °C", 5, 7.8),
    ("ASHP", "Heating, room 20 °C", 16, 1.5),
    ("GSHP", "Cooling, room 27 °C", 18, 4.4),
    ("ASHPB", "30 °C", 27, 15.0),
    ("WSHPB", "30 °C", 22, 4.5),
]


def _columns(machine: str, case: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = next(item["columns"] for item in MACHINES[machine]["cases"] if item["name"] == case)
    return found


def _column(machine: str, case: str, at: float) -> dict[str, Any]:
    return next(column for column in _columns(machine, case) if column["at"] == at)


def _drawn() -> list[tuple[str, str, float, float]]:
    draw = random.Random(20261223)
    places = []
    for machine, case in CASES:
        steps = round(MACHINES[machine]["top"] / MACHINES[machine]["step"])
        for _ in range(12):
            at = draw.choice(_columns(machine, case))["at"]
            places.append((machine, case, at, round(draw.randint(1, steps) * MACHINES[machine]["step"], 3)))
    return places


def _read(column: dict[str, Any], step: int) -> tuple[str, dict[str, float]]:
    """What the script reads from a column at a step of the request: met, the limit that holds it, or why it is off."""
    for run in column["runs"]:
        if run["steps"][0] <= step <= run["steps"][1]:
            place = step - run["steps"][0] + 1
            return "met", {"cop": run["cop"][place], "rps": run["rps"][place]}
    for less in column["held"]:
        if less["steps"][0] <= step <= less["steps"][1]:
            each = {
                key: less[key][step - less["steps"][0] if len(less[key]) > 1 else 0] for key in less if key != "steps"
            }
            return each.pop("by"), each
    return next(reason for first, last, reason in column["off"] if first <= step <= last), {}


@pytest.fixture(scope="module")
def solves() -> dict[tuple[str, str], operating_map.Solve]:
    return {
        (machine.name, case): solve
        for machine in operating_map.machines()
        for case, (solve, _) in machine.cases.items()
    }


@pytest.mark.parametrize(("machine", "case"), CASES)
def test_a_reading_is_what_the_library_returns(
    machine: str, case: str, solves: dict[tuple[str, str], operating_map.Solve]
) -> None:
    places = [place for place in [*REVIEWED, *_drawn()] if place[:2] == (machine, case)]
    assert len(places) >= 12
    for _, _, at, request in places:
        with operating_limits.silenced():
            point = operating_map.ask(solves[machine, case], at, request)
        state, read = _read(_column(machine, case, at), round(request / MACHINES[machine]["step"]))
        assert state == ("met" if point.state == "met" else point.held or point.reason), (at, request)
        if point.runs:
            assert read["cop"] == pytest.approx(point.cop, abs=0.006), (at, request)
            assert read["rps"] == pytest.approx(point.speed, abs=0.15), (at, request)
            assert read.get("kW", request) == pytest.approx(point.duty, rel=1.5e-3), (at, request)


def test_every_place_the_sliders_reach_has_one_answer() -> None:
    for (machine, case), columns in [((name, case), _columns(name, case)) for name, case in CASES]:
        places = [column["at"] for column in columns]
        assert places == sorted(set(places))
        assert set(range(int(places[0]), int(places[-1]) + 1)) <= set(places), (machine, case)
        for column in columns:
            stretches = [*(run["steps"] for run in column["runs"]), *(less["steps"] for less in column["held"])]
            stretches += [[first, last] for first, last, _ in column["off"]]
            covered = [step for first, last in sorted(stretches) for step in range(first, last + 1)]
            steps = round(MACHINES[machine]["top"] / MACHINES[machine]["step"])
            assert covered == [*range(1, steps + 1)], (machine, case, column["at"])
            for run in column["runs"]:
                # The least duty, every step and the largest.
                assert len(run["cop"]) == len(run["rps"]) == run["steps"][1] - run["steps"][0] + 3
            for less in column["held"]:
                assert {len(less[key]) for key in ("kW", "cop", "rps", "by")} <= {
                    1,
                    less["steps"][1] - less["steps"][0] + 1,
                }
                assert len(less["kW"]) == len(less["cop"]) == len(less["rps"])


@pytest.mark.parametrize(
    ("machine", "case", "at", "limit"),
    [
        ("ASHP", "Heating, room 20 °C", -10, "compressor"),
        ("ASHP", "Cooling, room 27 °C", 50, "condensing_temperature"),
        ("GSHP", "Heating, room 20 °C", 10, "cycle"),
        ("ASHPB", "50 °C", -10, "compressor"),
        ("ASHPB", "65 °C", -15, "pressure_ratio"),
        ("ASHPB", "65 °C", 5, "compressor"),
        ("ASHPB", "65 °C", 20, "condensing_temperature"),
        ("GSHPB", "50 °C", -5, "source_fluid_freezing"),
        ("WSHPB", "65 °C", 20, "condensing_temperature"),
    ],
)
def test_the_edges_are_where_the_library_stops(
    machine: str, case: str, at: float, limit: str, solves: dict[tuple[str, str], operating_map.Solve]
) -> None:
    run = _column(machine, case, at)["runs"][-1]
    least, largest = run["kW"]
    with operating_limits.silenced():
        below, bottom, top, above = (
            operating_map.ask(solves[machine, case], at, duty)
            for duty in (least * 0.99, least * 1.001, largest * 0.99, largest * 1.02)
        )
    assert not below.runs and bottom.state == top.state == "met" and above.state == "held"
    assert bottom.cop == pytest.approx(run["cop"][0], abs=0.05), "it climbs steeply from the least duty"
    assert run["limit"] == limit


def test_a_request_far_above_the_range_can_come_to_less_than_the_largest_duty_or_to_none(
    solves: dict[tuple[str, str], operating_map.Solve],
) -> None:
    page = (DOCS / "results/operating-limits.rst").read_text(encoding="utf-8")
    met, asked, comes_to = sentence(
        page,
        "Against a 65 °C tank at 5 °C outdoors the default ASHPB meets a request of {} kW in full, and one of {} kW is "
        "reduced to {} kW.",
    )
    solve = solves["ASHPB", "65 °C"]
    with operating_limits.silenced():
        full, reduced = (operating_map.ask(solve, 5, value(duty)) for duty in (met, asked))
    assert full.state == "met" and full.duty == pytest.approx(value(met), rel=1e-3)
    assert value(comes_to) == round(reduced.duty, 1) < _column("ASHPB", "65 °C", 5)["runs"][-1]["kW"][1]
    cold, small, little, large = sentence(
        page,
        "The search can also find none: at {} °C a request of {} kW is reduced to {} kW, and one of {} kW leaves the "
        'machine off with ``failure_reason == "pr_above_max"``.',
    )
    with operating_limits.silenced():
        reduced, off = (operating_map.ask(solve, value(cold), value(duty)) for duty in (small, large))
    assert reduced.state == "held" and round(reduced.duty, 1) == value(little)
    assert off.state == "pr_above_max"


@pytest.mark.parametrize(
    ("machine", "case", "at", "ends"),
    [
        ("ASHPB", "50 °C", 7, "cycle_invalid"),
        ("GSHPB", "50 °C", 0, "cycle_invalid"),
        ("WSHPB", "50 °C", 10, "cycle_invalid"),
        ("ASHP", "Heating, room 20 °C", -7, "held"),
        ("GSHP", "Cooling, room 27 °C", 30, "held"),
    ],
)
def test_the_guide_says_whether_a_request_far_above_the_line_can_leave_the_machine_off(
    machine: str, case: str, at: float, ends: str, solves: dict[tuple[str, str], operating_map.Solve]
) -> None:
    line = _column(machine, case, at)["runs"][-1]["kW"][1]
    with operating_limits.silenced():
        above, far = (operating_map.ask(solves[machine, case], at, times * line) for times in (1.5, 5))
    assert above.state == "held" and above.duty == pytest.approx(line, rel=0.05)
    assert far.state == ends
    guide = (DOCS / f"models/{machine.lower()}.rst").read_text(encoding="utf-8")
    assert ("but one far above it can leave the machine off" in flat(guide)) is (ends != "held")


def test_the_step_of_the_air_source_ceiling_is_where_frost_begins() -> None:
    warm, cold = (
        _column("ASHPB", "50 °C", at)["runs"][-1]["kW"][-1]
        for at in (tmhp.defrost.T_OUT_MAX_DEFROST_C + 0.01, tmhp.defrost.T_OUT_MAX_DEFROST_C)
    )
    assert warm > 1.2 * cold


def test_every_column_lies_on_the_axes_and_names_what_the_script_can_say() -> None:
    assert ALL["start"] in MACHINES
    for data in FILES.values():
        assert data["bands"] == sorted(data["bands"]) and len(data["bands"]) == 5, "the ramp has six colours"
        assert {name: data[name] for name in ("bands", "limits", "reasons")} == {
            name: FILES["operating-map-ashp"][name] for name in ("bands", "limits", "reasons")
        }, "the map of all five takes the words of the first"
    limits, reasons = (set(FILES["operating-map-ashp"][name]) for name in ("limits", "reasons"))
    for machine in [*MACHINES.values(), *RATINGS["machines"]]:
        base = MACHINES[machine["name"]]
        assert 0 <= machine["at"] < len(machine["cases"])
        assert 0 < base["nameplate"] < base["top"]
        assert base["nameplate"] / base["step"] == pytest.approx(round(base["nameplate"] / base["step"])), "a step"
        for case in machine["cases"]:
            if "columns" not in case:
                assert case["from"] in {item["name"] for item in base["cases"]}
                continue
            places = [column["at"] for column in case["columns"]]
            assert places[0] <= case["start"] <= places[-1]
            for column in case["columns"]:
                for run in column["runs"]:
                    assert 0 < run["kW"][0] < run["kW"][1] <= base["top"] * 1.0001
                    assert run.get("limit") in {None, *limits}
                for less in column["held"]:
                    assert set(less["by"]) <= limits
                    if column["runs"]:
                        assert max(less["kW"]) <= column["runs"][-1]["kW"][1]
                    else:  # the range is one duty between two steps: only a larger request finds it
                        assert max(less["kW"]) - min(less["kW"]) < 0.01
                assert {reason for *_, reason in column["off"]} <= reasons


def test_the_map_of_all_five_has_a_table_for_theirs() -> None:
    assert len(ALL["maps"]) == len(set(ALL["maps"])) == len(MACHINES) == 5
    assert "rows" not in ALL["table"] and RATINGS["maps"] == ALL["maps"]
    for data in FILES.values():
        assert {len(row) for row in data["table"]["rows"]} == {len(ALL["table"]["columns"])}


def test_the_words_cover_the_limits_the_library_names() -> None:
    """A name the library gains without words here would stop the module, not a reader."""
    for data in FILES.values():
        assert set(data["limits"]) == set(operating_map.LIMITS)
        assert set(data["reasons"]) == set(operating_map.REASONS)
    assert set(operating_map.REASONS) <= {limit.reason for limit in operating_limits.LIMITS}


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
    assert ALL["start"] == "ASHPB" and "default ASHPB runs at against a 50 °C tank" in alt
    frost_ends = tmhp.defrost.T_OUT_MAX_DEFROST_C
    largest = [
        _column("ASHPB", "50 °C", at)["runs"][-1]["kW"][-1] for at in (-25, frost_ends, round(frost_ends + 0.01, 2))
    ]
    assert (
        "The largest duty rises from {:.1f} kW at −25 °C to {:.1f} kW at 5 °C and there steps to {:.1f} kW, where frost "
        "ends"
    ).format(*largest) in alt
    smallest = [_column("ASHPB", "50 °C", at)["runs"][0]["kW"][0] for at in (-25, 35)]
    assert "the smallest rises from {:.1f} to {:.1f} kW".format(*smallest) in alt


def test_the_map_of_the_gshp_is_described_with_its_own_numbers() -> None:
    alt = _alt("models/gshp.rst", "gshp-operating-map")
    heating = [_column("GSHP", "Heating, room 20 °C", at)["runs"] for at in (0, 20, -5)]
    smallest = [runs[0]["kW"][0] for runs in heating]
    largest = [runs[-1]["kW"][-1] for runs in heating]
    assert (
        f"In heating the smallest duty rises from {smallest[0]:.1f} kW at 0 °C to {smallest[1]:.1f} kW at 20 °C and the "
        f"largest from {largest[0]:.1f} to {largest[1]:.1f} kW. In colder liquid the freezing limit lowers the largest "
        f"duty, to {largest[2]:.1f} kW at −5 °C."
    ) in alt


def test_the_maps_of_the_air_source_machines_are_described_with_their_own_numbers() -> None:
    boiler = {(row[0], row[1]): row[2:] for row in FILES["operating-map-ashpb"]["table"]["rows"]}
    coldest, warmest = boiler["ASHPB, 50 °C", -15.0], boiler["ASHPB, 50 °C", 35.0]
    assert (
        f"the smallest duty rises from {coldest[0]} kW at −15 °C to {warmest[0]} kW at 35 °C, and the largest from "
        f"{coldest[1]} kW to {warmest[1].removesuffix('.0')} kW."
    ) in _alt("models/ashpb.rst", "ashpb-operating-map")
    unit = {(row[0], row[1]): row[2:] for row in FILES["operating-map-ashp"]["table"]["rows"]}
    alt = _alt("models/ashp.rst", "ashp-operating-map")
    cold, mild = (unit["ASHP, heating, room 20 °C", at] for at in (-15.0, 10.0))
    assert mild[2] == "Coil limit"
    assert (
        f"In heating the largest heat rises from {cold[1]} kW at −15 °C to {mild[1]} kW at 10 °C, where the indoor "
        f"coil limits it, and the smallest from {cold[0]} to {mild[0]} kW."
    ) in alt
    warm, hot = (unit["ASHP, cooling, room 27 °C", at] for at in (25.0, 45.0))
    assert (
        f"In cooling the unit runs from about {warm[0]} kW to {warm[1]} kW at 25 °C and from {hot[0]} to {hot[1]} kW "
        "at 45 °C."
    ) in alt


@pytest.mark.parametrize(
    ("family", "model"),
    [
        ("ashpb", tmhp.AirSourceHeatPumpBoiler),
        ("gshpb", tmhp.GroundSourceHeatPumpBoiler),
        ("wshpb", tmhp.WaterSourceHeatPumpBoiler),
        ("ashp", tmhp.AirSourceHeatPump),
        ("gshp", tmhp.GroundSourceHeatPump),
    ],
)
def test_the_guide_of_a_machine_shows_its_map(family: str, model: type) -> None:
    """One map per machine, on its guide; the theory page refers to it."""
    guide = (DOCS / f"models/{family}.rst").read_text(encoding="utf-8")
    section = guide.split("Operating range\n===============\n")[1].split("\nCommon failures\n===")[0]
    assert f"   :data: operating-map-{family}\n   :name: {family}-operating-map\n" in section
    assert f"Steady results of the default {model().hp_capacity / 1000:.0f} kW " in section
    assert "`Operating range`_\n" in guide.split("Base usage\n===")[0]
    theory = (DOCS / f"concepts/models/{family}.rst").read_text(encoding="utf-8")
    assert f"<{family}-operating-map>" in theory and ".. chart:: operating-map" not in theory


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
    # The example's machine falls short "in three of the eight": the eight conditions of an ASHPB.
    assert "falls short of its 15 kW in three of the eight" in flat(page)
    assert len([machine for machine, _ in points if machine == "ASHPB"]) == 8
