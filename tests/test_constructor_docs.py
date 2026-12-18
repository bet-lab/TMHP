"""Each model's ``__init__`` docstring lists every current argument once, in groups the API reference tables."""

from __future__ import annotations

import inspect
import re

import pytest

from tmhp import (
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPump,
    GroundSourceHeatPumpBoiler,
    WaterSourceHeatPumpBoiler,
)
from tmhp._constructor_docs import UNITS, Entry, Group, parameter_tables, parse_groups
from tmhp._deprecated_arguments import DEPRECATED_ARGUMENTS

MODELS = {
    "ASHPB": AirSourceHeatPumpBoiler,
    "ASHP": AirSourceHeatPump,
    "GSHP": GroundSourceHeatPump,
    "GSHPB": GroundSourceHeatPumpBoiler,
    "WSHPB": WaterSourceHeatPumpBoiler,
}

#: Text that belongs in the changelog or a work log, not in an argument's meaning.
NOT_IN_A_MEANING = re.compile(
    r"#\d+|\b20\d\d-\d\d|current paper|\blegacy\b|\bpreviously\b|\bformerly\b|\bTBD\b|\bTODO\b|placeholder",
    re.IGNORECASE,
)


def _groups(scope: str) -> tuple[list[str], list[Group]]:
    return parse_groups(MODELS[scope].__init__.__doc__ or "")


@pytest.mark.parametrize("scope", MODELS)
def test_the_constructor_lists_each_current_argument_once(scope: str) -> None:
    intro, groups = _groups(scope)
    assert intro and intro[0].strip(), "the docstring opens with a summary line"
    listed = [entry.name for group in groups for entry in group.entries]
    older = {argument.name for argument in DEPRECATED_ARGUMENTS[scope]}
    current = [name for name in inspect.signature(MODELS[scope]).parameters if name not in older]
    duplicates = sorted({name for name in listed if listed.count(name) > 1})
    assert not duplicates, duplicates
    assert sorted(set(current) - set(listed)) == [], "not listed"
    assert sorted(set(listed) - set(current)) == [], "not a current argument"


@pytest.mark.parametrize("scope", MODELS)
def test_the_meanings_hold_no_history_or_work_notes(scope: str) -> None:
    for group in _groups(scope)[1]:
        for entry in group.entries:
            text = " ".join(entry.meaning)
            assert not NOT_IN_A_MEANING.search(text), (entry.name, NOT_IN_A_MEANING.search(text))


DOCSTRING = """Set up the machine.

    More about it.

    Compressor
    ----------
    ref
        Refrigerant.
    V_cmp_ref [m³/rev]
        Displacement per revolution.

        A second paragraph.

    Tank
    ----
    r0 [m]
        Inner radius.
    """


def test_the_parser_reads_groups_units_and_meanings() -> None:
    intro, groups = parse_groups(DOCSTRING)
    assert intro == ["Set up the machine.", "", "More about it."]
    assert groups == [
        Group(
            "Compressor",
            (
                Entry("ref", "", ("Refrigerant.",)),
                Entry("V_cmp_ref", "m³/rev", ("Displacement per revolution.", "", "A second paragraph.")),
            ),
        ),
        Group("Tank", (Entry("r0", "m", ("Inner radius.",)),)),
    ]


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        ("r0 [furlong]\n    Inner radius.", "not in UNITS"),
        ("r0\n", "has no meaning"),
        ("r0 (m)\n    Inner radius.", "not an argument name"),
    ],
)
def test_the_parser_refuses_what_it_cannot_table(bad: str, message: str) -> None:
    with pytest.raises(ValueError, match=re.escape(message)):
        parse_groups(f"Summary.\n\nTank\n----\n{bad}")
    assert "m" in UNITS


def test_the_tables_take_each_default_from_the_signature() -> None:
    class Machine:
        def __init__(self, ref: str = "R290", r0: float = 0.2, V_cmp_ref: float | None = None) -> None:
            pass

    _, groups = parse_groups(DOCSTRING)
    text = "\n".join(parameter_tables(Machine, groups))
    assert ".. rubric:: Compressor" in text and ".. rubric:: Tank" in text
    assert "   * - ``ref``\n     - ``'R290'``\n     -\n     - Refrigerant." in text
    assert "   * - ``V_cmp_ref``\n     - ``None``\n     - m³/rev\n     - Displacement per revolution.\n\n" in text
    assert "       A second paragraph." in text
    assert "   * - ``r0``\n     - ``0.2``\n     - m\n" in text
