"""*Failure reasons*: its entries in the library's words, the models each names, its chart and its example.

The entries are written by ``docs/source/_ext/failure_reasons.py`` from ``tmhp.operating_limits.LIMITS``. The sentences
the page adds about single limits are checked in ``test_docs_general_concepts.py``, ``test_docs_corrected_statements.py``
and ``test_docs_air_ashpb_page.py``.
"""

from __future__ import annotations

import contextlib
import importlib.util
import inspect
import io
import json
import re
import warnings
from pathlib import Path

import pytest

import tmhp
from tests._docs_figures import failure_reason_entries, flat, sentence, value
from tests.test_docs_examples import _rst_python_blocks
from tmhp.operating_limits import LIMITS

DOCS = Path(__file__).resolve().parents[1] / "docs/source"
PAGE = (DOCS / "results/failure-reasons.rst").read_text(encoding="utf-8")
FAMILIES = {
    "ASHP": tmhp.AirSourceHeatPump,
    "ASHPB": tmhp.AirSourceHeatPumpBoiler,
    "GSHP": tmhp.GroundSourceHeatPump,
    "GSHPB": tmhp.GroundSourceHeatPumpBoiler,
    "WSHPB": tmhp.WaterSourceHeatPumpBoiler,
}


def test_the_directive_writes_the_words_of_the_library() -> None:
    spec = importlib.util.spec_from_file_location("failure_words", DOCS / "_ext/failure_words.py")
    assert spec and spec.loader
    words = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(words)
    for limit in LIMITS:
        assert words.limit_of(limit.reason or limit.binding) is limit
        meaning, remedy = words.sentences(limit)
        assert meaning.removesuffix(".").lower() == limit.meaning.lower() and remedy == limit.remedy
        for text in (meaning, remedy):
            pieces = words.around_names(text)
            assert "".join(pieces) == text and all("_" in name for name in pieces[1::2])
            assert not re.search(r"\w_\w", "".join(pieces[::2]))


@pytest.mark.parametrize(
    "reason",
    ["source_fluid_freezing", "t_cond_below_t_in", "optimizer_failed"],
)
def test_an_entry_names_the_models_whose_code_gives_the_reason(reason: str) -> None:
    """The reasons one family sets itself; ``SOURCE_FLUID_FREEZING`` is the constant of the liquid-source ones."""
    named = set(re.findall(r"\w+", failure_reason_entries()[reason].models)) - {"and"}
    given = {
        family
        for family, model in FAMILIES.items()
        if re.search(rf"\"{reason}\"|\b{reason.upper()}\b", Path(inspect.getfile(model)).read_text(encoding="utf-8"))
    }
    assert named == given


def test_the_ground_flow_reasons_name_the_ground_source_models_only() -> None:
    ground = [name for name, entry in failure_reason_entries().items() if "ground flow <" in entry.models]
    assert len(ground) == 6
    for family in ("ASHP", "ASHPB", "WSHPB"):
        source = Path(inspect.getfile(FAMILIES[family])).read_text(encoding="utf-8")
        assert not [reason for reason in ground if f'"{reason}"' in source], family


def test_the_chart_text_gives_the_two_duties_of_its_file() -> None:
    chart = json.loads((DOCS / "_static/data/figures/request-and-delivery.json").read_text(encoding="utf-8"))
    off, met, top = sentence(
        PAGE,
        "Below {} kW the unit is off. From there to {} kW it delivers the request. Every larger request gets {} kW.",
    )
    floor, ceiling = chart["bands"]
    assert value(off) == round(floor["to"], 1)
    assert value(met) == value(top) == round(ceiling["from"], 1) == round(max(chart["series"][1]["y"]), 1)
    assert {row[-1] for row in chart["table"]["rows"][3:]} == {"compressor"}


def test_the_example_prints_what_the_page_shows() -> None:
    code, shown = re.search(
        r"\.\. code-block:: python\n\n((?:   .*\n|\n)+)\.\. code-block:: text\n\n((?:   .*\n)+)", PAGE
    ).groups()
    printed, names = io.StringIO(), {}
    with warnings.catch_warnings(record=True) as caught, contextlib.redirect_stdout(printed):
        warnings.simplefilter("always")
        exec(re.sub(r"^   ", "", code, flags=re.M), names)
    # pandas writes a missing value of an object column as None or NaN, by version.
    assert flat(shown.replace("NaN", "None")).strip() == flat(printed.getvalue().replace("NaN", "None")).strip()
    assert names["failed"].tolist() == [False, True, False, False]
    assert names["short"].tolist() == [False, False, False, True]
    # "The run above ends with one [warning], which counts both steps."
    (notice,) = [w for w in caught if issubclass(w.category, tmhp.OperatingLimitWarning)]
    limits = names["df"].attrs["operating_limits"]
    assert limits["off_steps [-]"] == limits["limited_steps [-]"] == 1
    assert "compressor_min_speed" in str(notice.message) or "minimum speed" in str(notice.message)


def test_the_fields_read_in_order_sort_every_outcome() -> None:
    """The drawing: ``failure_reason``, then ``hp_is_on``, then ``capacity_clamped``, for the four outcomes."""

    def outcome(row: dict) -> str:
        if row["failure_reason"] != "none":
            return "could not run"
        if not row["hp_is_on"]:
            return "not asked"
        return "below" if row["capacity_clamped"] == "max" else "meets"

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        boiler, room = tmhp.AirSourceHeatPumpBoiler(), tmhp.AirSourceHeatPump()
        rows = [boiler.analyze_steady(55.0, -12.0, duty) for duty in (0.0, 500.0, 6000.0, 60000.0)]
        air = [room.analyze_steady(Q_r_iu=duty, T0=-10.0) for duty in (0.0, -500.0, -3000.0, -9000.0)]
    for answers in (rows, air):
        assert [outcome(row) for row in answers] == ["not asked", "could not run", "meets", "below"]
        assert all(row["capacity_binding"] for row in answers[3:])


def test_every_code_block_of_the_page_runs_in_order() -> None:
    names: dict = {}
    printed = io.StringIO()
    with warnings.catch_warnings(), contextlib.redirect_stdout(printed):
        warnings.simplefilter("ignore")
        for block in _rst_python_blocks(DOCS / "results/failure-reasons.rst"):
            exec(block, names)
    # "The same totals": those the run carries.
    assert names["limits"] == names["df"].attrs["operating_limits"]
    assert "compressor_min_speed" in printed.getvalue().splitlines()[-2]
    assert "'compressor': {'steps [-]': 1" in printed.getvalue().splitlines()[-1]
