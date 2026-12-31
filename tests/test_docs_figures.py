"""The charts and drawings of the documentation and the data files the charts draw.

A page places a chart with ``.. chart:: <kind>`` and ``:data: <name>``. ``scripts/data/figures/<name>.py`` computes
the file from the library, ``docs/source/_static/js/widgets/<kind>.js`` draws it. The tests keep the three together
and hold the files to the shape the scripts read; the browser check (``scripts/check_docs_ui.py``) looks at the
drawings.
"""

from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from scripts.data import _common, figures

from tests import _chart_figures as chart_figures
from tests._chart_figures import Drawn

DOCS = Path(__file__).resolve().parents[1] / "docs/source"
FILES = {path.stem: path for path in sorted((DOCS / "_static/data/figures").glob("*.json"))}
#: The colours ``chart.css`` defines, by the quantity they stand for.
ROLES = {"heat", "power", "water", "ground", "ink", "context", *(f"step-{i}" for i in range(1, 6))}
CHART = re.compile(r"^(?P<indent> *)\.\. chart:: (?P<kind>\S+)\n(?P<options>(?:(?P=indent) +:.*\n)+)", re.MULTILINE)


def _charts() -> list[tuple[str, str, dict[str, str]]]:
    """Every chart on a page: the page, the kind and the options."""
    found = []
    for page in sorted(DOCS.rglob("*.rst")):
        for match in CHART.finditer(page.read_text(encoding="utf-8")):
            options = dict(re.findall(r":([\w-]+): *(.*)", match["options"]))
            found.append((page.relative_to(DOCS).as_posix(), match["kind"], options))
    return found


def _payload(name: str) -> dict[str, Any]:
    loaded = json.loads(FILES[name].read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _files_of(kind: str) -> list[str]:
    return sorted({options["data"] for _, name, options in _charts() if name == kind})


def test_every_figure_has_a_module_and_every_module_its_file() -> None:
    assert sorted(FILES) == figures.figure_names()


@pytest.mark.parametrize(
    ("page", "kind", "options"), _charts(), ids=lambda value: value if isinstance(value, str) else ""
)
def test_every_chart_has_its_script_its_data_and_a_description(page: str, kind: str, options: dict[str, str]) -> None:
    assert (DOCS / f"_static/js/widgets/{kind}.js").is_file()
    assert options["data"] in FILES
    assert options["alt"].endswith("."), "the description is a sentence"


#: Figures of a description that its chart does not show: what the run was asked for, and what is known elsewhere.
GIVEN = {
    "charge-over-time": {"4.7 kW"},  # the smallest continuous duty; the last step runs at it for a part of its time
    "condensing-limits": {"7 K"},  # between the limit and the cut-out
    "cop-by-k-ov": {"45 °C"},  # the water
    "fan-power": {"42 %"},  # where the curve reaches its floor; test_docs_operating_map.py reads it from the curve
    "frost-band": {"−20 °C"},  # where the curves part, by eye
    "ground-fields": {"4", "9", "25"},  # boreholes of the fields that the chart names 2 × 2, 3 × 3 and 5 × 5
    "ground-flow-power": {"25 L/min"},  # where the curve flattens, by eye
    "loop-liquid-limit": {"50 °C"},  # the tank
    "loop-liquids": {"3 K"},  # between the limit and the freezing point
    "part-load-certified": {"14825", "80 %"},  # the standard; from the 10th to the 90th percentile
    "pv-battery-day": {"10 m²", "10:00"},  # the array; the hour before which the battery is full
    "request-and-delivery": {"55 °C", "−12 °C"},  # the tank and the outdoor air
}


def _drawn(name: str) -> Drawn:
    return Drawn([_payload(name), *map(_payload, _payload(name).get("maps", []))])


@pytest.mark.parametrize(
    ("page", "kind", "options"), _charts(), ids=lambda value: value.get("data", "") if isinstance(value, dict) else ""
)
def test_the_figures_of_a_description_are_in_the_chart(page: str, kind: str, options: dict[str, str]) -> None:
    """The text a screen reader reads follows the data when a default moves."""
    name = options["data"]
    absent = set(_drawn(name).absent(options["alt"]))
    assert absent == GIVEN.get(name, set()), f"{page}: the description of {name} says this, and the chart does not"


@pytest.mark.parametrize(
    ("name", "said", "wrong"),
    [
        ("operating-map-ashp", r"\S+ kW at 10 °C", "6.7 kW at 10 °C"),
        ("operating-map-ashp", r"\S+ kW at −15 °C", "5.4 kW at −15 °C"),
        ("parity-ashpb", r"\S+ % at −15 °C", "+3.2 % at −15 °C"),
        ("parity-groups", r"Daikin \S+", "Daikin +9.3"),
        ("ground-fields", r"2, 4, 9 and 25", "3, 7, 11 and 17"),
        # Beside these stands the height of a level line: the discharge gas at its limit, a floor, a pump that is off.
        ("discharge-steps", r"between \d+ and \d+ °C", "between 45 and 48 °C"),
        ("discharge-steps", r"up to \d+ °C", "up to 40 °C"),
        ("fan-power", r"to \d+ % at half", "to 40 % at half"),
        ("fan-power", r"below about \d+ %", "below about 20 %"),
        ("ground-cycling", r"\d+ minutes on and \d+ minutes off", "50 minutes on and 90 minutes off"),
        ("loop-hour", r"in \d+ minutes", "in 45 minutes"),
        # The tank is at the temperature of the clause before, "to 58 °C at once, the second starts at".
        ("first-day", r"starts at \d+:\d+", "starts at 22:42"),
    ],
)
def test_a_figure_the_chart_does_not_have_is_found(name: str, said: str, wrong: str) -> None:
    """``said`` is a pattern: the figures of the descriptions move with the defaults."""
    (description,) = (options["alt"] for *_, options in _charts() if options["data"] == name)
    changed, count = re.subn(said, wrong, description)
    assert count == 1 and changed != description
    assert set(_drawn(name).absent(changed)) != GIVEN.get(name, set())


def test_a_description_can_name_every_unit_of_the_charts() -> None:
    """A unit that is not among ``UNITS`` reads as none, and the figure before it meets no number of the chart."""
    written = set()
    for data in map(_payload, FILES):
        axes = data.get("x", {})
        items = [*(axes if isinstance(axes, list) else [axes]), *data.get("panels", [])]
        written |= {item["unit"] for item in (*items, data.get("y", {}), data.get("time", {})) if item.get("unit")}
        table = data.get("table", {})
        heads = [*table.get("columns", []), *(str(row[0]) for row in table.get("rows", []))]
        written |= {unit for head in heads for unit in re.findall(r"\[([^\]]+)\]$", head)}
    assert len(written) > 20
    for unit in sorted(written):
        (figure,) = chart_figures.figures(f"It is 5 {unit}.")
        assert figure.unit == chart_figures.unit_of(unit), unit
    for time in ("second", "minute", "hour", "day", "week", "year"):
        one, several = chart_figures.figures(f"It takes 1 {time} or 5 {time}s.")
        assert one.unit == several.unit and one.unit[0] == "h", time


def test_most_wrong_figures_are_found() -> None:
    """A figure can meet another number of its quantity by chance, a whole one above all. Of the figures of all
    descriptions, each moved by a tenth up and down, five in six are found."""
    found = moved = 0
    for *_, options in _charts():
        drawn, text, given = _drawn(options["data"]), options["alt"], GIVEN.get(options["data"], set())
        for figure in chart_figures.figures(text):
            shown = re.search(r"\d[\d,]*(?:\.\d+)?", figure.text)
            if shown is None or ":" in figure.text:
                continue
            digits = len(shown[0].partition(".")[2])
            size = float(shown[0].replace(",", ""))
            for wrong in (size + max(0.1 * size, 10.0**-digits), size - max(0.1 * size, 10.0**-digits)):
                changed = figure.text.replace(shown[0], f"{abs(wrong):.{digits}f}")
                moved += 1
                found += set(drawn.absent(text[: figure.start] + changed + text[figure.end :])) != given
    assert moved > 700 and found / moved > 5 / 6


def test_no_two_charts_share_a_name() -> None:
    names = [options["name"] for *_, options in _charts() if "name" in options]
    assert len(names) == len(set(names))


def _check_roles(series: list[dict[str, Any]]) -> None:
    roles = {item["role"] for item in series}
    assert roles <= ROLES
    assert not {"heat", "ground"} <= roles, "red-green colour-blind readers see one colour"
    assert not {"ink", "power"} <= roles, "no reader tells the two apart"


def _check_switches(data: dict[str, Any], items: list[dict[str, Any]]) -> None:
    """An item with ``when`` names options that the switches above the chart have."""
    counts = [len(choice["options"]) for choice in data.get("choices", [])]
    for item in items:
        for wanted, count in zip(item.get("when", [None] * len(counts)), counts, strict=True):
            options = [] if wanted is None else wanted if isinstance(wanted, list) else [wanted]
            assert all(0 <= option < count for option in options), item


@pytest.mark.parametrize("name", _files_of("run-chart"))
def test_a_run_over_time_has_one_value_for_every_step(name: str) -> None:
    data = _payload(name)
    count = data["time"]["count"]
    assert 0 <= data["time"].get("at", 0) < count
    for panel in data["panels"]:
        for series in panel["series"]:
            assert len(series["values"]) == count + bool(series.get("ends")), (panel["name"], series["name"])
        _check_roles(panel["series"])
        _check_switches(data, [panel, *panel["series"], *panel.get("limits", [])])
    _check_switches(data, [*data.get("bands", []), *data.get("events", [])])


@pytest.mark.parametrize("name", _files_of("xy-chart"))
def test_curves_have_a_height_for_every_place_and_name_the_switches_that_show_them(name: str) -> None:
    data = _payload(name)
    axes = data["x"] if isinstance(data["x"], list) else [data["x"]]
    assert len(axes) == 1 or all("domain" in axis for axis in axes)
    _check_switches(data, [*axes, *data["panels"], *data["series"]])
    _check_switches(data, [*data.get("bands", []), *data.get("marks", []), *data.get("notes", [])])
    for panel in data["panels"]:
        _check_switches(data, panel.get("limits", []))
    for index in range(len(data["panels"])):
        series = [item for item in data["series"] if item.get("panel", 0) == index]
        assert series, f"panel {index} is empty"
        _check_roles(series)
    for item in data["series"]:
        assert (
            len(item["x"]) == len(item["y"]) == len(item.get("base", item["y"])) == len(item.get("text", item["y"]))
        ), item["name"]
        if item.get("draw") != "dots":
            assert item["x"] == sorted(item["x"]), item["name"]
        assert len(item.get("labels", item["y"])) == len(item.get("sides", item["y"])) == len(item["y"]), item["name"]
        assert set(item.get("sides", [])) <= {"left", "right", "above", "below"}, item["name"]
        assert item.get("open") in (None, "start", "end"), item["name"]
        assert all(low <= high for low, high in item.get("dashed", [])), item["name"]


def _shown_together(one: dict[str, Any], other: dict[str, Any]) -> bool:
    """Whether some setting of the switches shows both items."""

    def options(item: dict[str, Any]) -> list[set[int] | None]:
        wanted = item.get("when", [])
        return [None if one is None else set(one) if isinstance(one, list) else {one} for one in wanted]

    return all(a is None or b is None or a & b for a, b in zip(options(one), options(other), strict=False))


def _check_axis(axis: dict[str, Any], values: list[float | None], item: str) -> None:
    """The stated range of an axis holds every value: the drawing cuts off what lies outside."""
    low, high = axis.get("domain", [-math.inf, math.inf])
    outside = [value for value in values if value is not None and not low <= value <= high]
    assert not outside, f"{item}: {outside} outside {axis['domain']}"


@pytest.mark.parametrize("name", [*_files_of("run-chart"), *_files_of("xy-chart")])
def test_every_value_lies_on_its_axis(name: str) -> None:
    data = _payload(name)
    for index, panel in enumerate(data["panels"]):
        for item in panel.get("series", [item for item in data.get("series", []) if item.get("panel", 0) == index]):
            for values in (item.get("values", []), item.get("y", []), item.get("base", [])):
                _check_axis(panel, values, f"{panel['name']}, {item['name']}")
        _check_axis(panel, [limit["value"] for limit in panel.get("limits", [])], f"limits of {panel['name']}")
    axes = data["x"] if isinstance(data.get("x"), list) else [data.get("x", {})]
    for axis in axes:
        for item in data.get("series", []):
            if _shown_together(axis, item):
                _check_axis(axis, item["x"], f"{axis['name']}, {item['name']}")


@pytest.mark.parametrize("name", _files_of("range-chart"))
def test_ranges_lie_on_their_axis(name: str) -> None:
    data = _payload(name)
    low, high = data["x"]["domain"]
    parts = [part for row in data["rows"] for part in [*row.get("segments", []), *row.get("marks", [])]]
    _check_roles([part for part in [*data.get("keys", []), *parts] if "role" in part])
    for row in data["rows"]:
        for part in row.get("segments", []):
            assert low <= part["from"] <= part["to"] <= high and part["role"] in ROLES, row["name"]
        assert all(low <= mark["at"] <= high for mark in row.get("marks", [])), row["name"]


@pytest.mark.parametrize("name", _files_of("bar-chart"))
def test_bars_have_a_value_for_every_label(name: str) -> None:
    data = _payload(name)
    assert {len(item["values"]) for item in data["series"]} == {len(data["x"]["labels"])}
    _check_roles(data["series"])


@pytest.mark.parametrize("name", sorted(FILES))
def test_every_table_row_has_a_cell_for_each_column(name: str) -> None:
    data = _payload(name)
    table = data.get("table")
    if table is None:
        pytest.skip("no table")
    # A chart of several files has theirs one after the other (docs/source/_ext/charts.py).
    rows = (
        table["rows"] if "rows" in table else [row for part in data["maps"] for row in _payload(part)["table"]["rows"]]
    )
    assert table["title"] and rows
    assert {len(row) for row in rows} == {len(table["columns"])}
    assert len(table.get("digits", table["columns"])) == len(table["columns"])


@pytest.mark.parametrize("name", sorted(FILES))
def test_every_file_was_written_by_its_module_as_it_is(name: str) -> None:
    assert _payload(name)["inputs"] == figures.own_digest(name), (
        f"the module of {name}, a shared one, its inputs or the example it runs changed: "
        "run uv run python -m scripts.data.figures"
    )


def test_a_file_names_the_sources_of_its_figure_and_not_the_library(monkeypatch: pytest.MonkeyPatch) -> None:
    before = figures.own_digest("first-day")
    assert before != figures.own_digest("one-step")
    with monkeypatch.context() as patch:
        patch.setattr(figures, "page_code", lambda page: ["another example"])
        assert figures.own_digest("first-day") != before
    with monkeypatch.context() as patch:
        patch.setattr(figures, "_library", lambda: b"another library")
        assert figures.own_digest("first-day") == before


@pytest.mark.parametrize(
    ("old", "new", "same"),
    [
        (2.95, 2.96, True),
        (2.95, 2.97, False),
        (2708.0, 2709.0, True),
        (2708.0, 2710.0, False),
        # A whole number is a count or a position: 146 points are not 145.
        (145, 146, False),
        (["Samsung", 145, 6.4], ["Samsung", 146, 6.4], False),
        # Beside 51.42 a 50.0 has two decimals.
        ([50.0, 51.42], [50.01, 51.42], True),
        ([50.0, 51.42], [50.1, 51.42], False),
        ([1.5, None], [1.5, None], True),
        ([1.5, None], [None, 1.5], False),
        ([1.5], [1.5, 1.5], False),
        (1 / 60, 1 / 60 * (1 + 1e-12), True),
        ({"COP": 3.0}, {"EER": 3.0}, False),
        ("R32", "R290", False),
    ],
)
def test_numbers_agree_to_the_last_digit_they_are_printed_with(old: object, new: object, same: bool) -> None:
    assert figures.agree(old, new) is same


def test_a_change_of_the_library_writes_only_the_files_whose_numbers_moved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    computed = {"cop": 2.95}
    for module in (_common, figures):
        monkeypatch.setattr(module, "DATA_DIR", tmp_path)
    monkeypatch.setattr(figures, "RECORD", tmp_path / "build/figures.json")
    monkeypatch.setattr(figures, "figure_names", lambda: ["answer"])
    monkeypatch.setattr(figures, "own_digest", lambda name: "sources")
    monkeypatch.setattr(figures, "_module", lambda name: SimpleNamespace(build=lambda: dict(computed)))
    monkeypatch.setattr(figures, "_library", lambda: b"one library")
    written = tmp_path / "figures/answer.json"

    assert not figures.is_current("answer"), "no file yet"
    figures.write("answer")
    assert not figures.is_current("answer"), "nothing is on record"
    figures.record("answer")
    assert figures.is_current("answer")

    monkeypatch.setattr(figures, "_library", lambda: b"another library")
    assert not figures.is_current("answer")
    computed["cop"] = 2.96
    figures.write("answer")
    figures.record("answer")
    assert json.loads(written.read_text(encoding="utf-8"))["cop"] == 2.95
    assert figures.is_current("answer"), "held against this library too"

    computed["cop"] = 3.1
    figures.write("answer")
    figures.record("answer")
    assert json.loads(written.read_text(encoding="utf-8"))["cop"] == 3.1

    written.write_text(written.read_text(encoding="utf-8").replace("3.1", "3.2"), encoding="utf-8")
    assert not figures.is_current("answer"), "edited by hand"


def test_a_figure_runs_the_code_its_page_prints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_common, "DOCS_DIR", tmp_path)
    (tmp_path / "page.rst").write_text(
        "Text.\n\n.. code-block:: python\n   :caption: one\n\n   a = 2\n\n   b = a + 1\n\nMore.\n\n"
        ".. container:: x\n\n   .. code-block:: python\n\n      c = b * 2\n\n.. code-block:: bash\n\n   ls\n",
        encoding="utf-8",
    )
    assert _common.page_code("page.rst") == ["a = 2\n\nb = a + 1", "c = b * 2"]
    assert _common.run_page("page.rst")["c"] == 6
    first = _common.run_page("page.rst", "a = 2")
    assert "c" not in first
    assert _common.run_page("page.rst", "c = b", names=first)["c"] == 6
    with pytest.raises(ValueError, match="0 code blocks contain"):
        _common.run_page("page.rst", "missing")


DRAWINGS = sorted((DOCS / "_drawings").glob("*.svg"))


def test_every_drawing_is_on_a_page_and_every_page_has_its_drawing() -> None:
    placed = {
        name
        for page in DOCS.rglob("*.rst")
        for name in re.findall(r"^ *\.\. drawing:: (\S+)", page.read_text("utf-8"), re.M)
    }
    assert placed == {path.stem.removesuffix("-narrow") for path in DRAWINGS}


@pytest.mark.parametrize("path", DRAWINGS, ids=lambda path: path.stem)
def test_a_drawing_leaves_its_colours_and_type_to_the_style_sheet(path: Path) -> None:
    root = ElementTree.fromstring(path.read_text(encoding="utf-8"))
    left, top, width, height = map(float, root.attrib["viewBox"].split())
    assert width <= (360 if path.stem.endswith("-narrow") else 800)
    for node in root.iter():
        fixed = {"fill", "stroke", "style", "font-family", "font-size", "id"} & set(node.attrib)
        assert not {name for name in fixed if node.attrib[name] != "none"}, f"{node.tag}: {sorted(fixed)}"
