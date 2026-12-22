"""The charts and diagrams of the documentation and the data files they draw.

A page places a chart with ``.. chart:: <kind>`` and ``:data: <name>``. ``scripts/data/figures/<name>.py`` computes
the file from the library, ``docs/source/_static/js/widgets/<kind>.js`` draws it. The tests keep the three together
and hold the files to the shape the scripts read; the browser check (``scripts/check_docs_ui.py``) looks at the
drawings.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from scripts.data import _common, figures

DOCS = Path(__file__).resolve().parents[1] / "docs/source"
FILES = {path.stem: path for path in sorted((DOCS / "_static/data/figures").glob("*.json"))}
#: The colours ``chart.css`` defines, by the quantity they stand for.
ROLES = {"heat", "power", "water", "ground", "ink", "context"}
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


RUNS = sorted({options["data"] for _, kind, options in _charts() if kind == "run-chart"})


def test_every_figure_has_a_module_and_every_module_its_file() -> None:
    assert sorted(FILES) == figures.figure_names()


@pytest.mark.parametrize(
    ("page", "kind", "options"), _charts(), ids=lambda value: value if isinstance(value, str) else ""
)
def test_every_chart_has_its_script_its_data_and_a_description(page: str, kind: str, options: dict[str, str]) -> None:
    assert (DOCS / f"_static/js/widgets/{kind}.js").is_file()
    assert options["data"] in FILES
    assert options["alt"].endswith("."), "the description is a sentence"


def test_no_two_charts_share_a_name() -> None:
    names = [options["name"] for *_, options in _charts() if "name" in options]
    assert len(names) == len(set(names))


@pytest.mark.parametrize("name", RUNS)
def test_a_run_over_time_has_one_value_for_every_step(name: str) -> None:
    data = _payload(name)
    count = data["time"]["count"]
    assert 0 <= data["time"].get("at", 0) < count
    for panel in data["panels"]:
        for series in panel["series"]:
            assert len(series["values"]) == count + bool(series.get("ends")), (panel["name"], series["name"])
            assert series["role"] in ROLES
        roles = {series["role"] for series in panel["series"]}
        assert not {"heat", "ground"} <= roles, "red-green colour-blind readers see one colour"


@pytest.mark.parametrize("name", sorted(FILES))
def test_every_table_row_has_a_cell_for_each_column(name: str) -> None:
    table = _payload(name).get("table")
    if table is None:
        pytest.skip("no table")
    assert table["title"] and table["rows"]
    assert {len(row) for row in table["rows"]} == {len(table["columns"])}
    assert len(table.get("digits", table["columns"])) == len(table["columns"])


def test_a_figure_is_due_when_the_library_its_module_or_its_page_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    before = figures.inputs_digest("first-day")
    assert figures.inputs_digest("first-day") == before != figures.inputs_digest("one-step")
    with monkeypatch.context() as patch:
        patch.setattr(figures, "page_code", lambda page: ["another example"])
        assert figures.inputs_digest("first-day") != before
    with monkeypatch.context() as patch:
        patch.setattr(figures, "_shared_inputs", lambda: b"another library")
        assert figures.inputs_digest("first-day") != before
    assert figures.inputs_digest("first-day") == before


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
