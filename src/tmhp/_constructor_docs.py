"""The grouped argument lists in the models' ``__init__`` docstrings.

Each model's ``__init__`` docstring lists its arguments in groups::

    Compressor
    ----------
    ref
        Refrigerant, as a CoolProp fluid name.
    V_cmp_ref [m³/rev]
        Compressor displacement per revolution. ...

A group is a title underlined with ``-``. An entry is the argument's name, followed by its unit in brackets when
it has one, with its meaning indented by four spaces underneath. The API reference renders each group as a table
of name, default, unit and meaning (:func:`parameter_tables`), and the tests check that every argument the
constructor takes under its current name is listed exactly once.
"""

from __future__ import annotations

import inspect
import re
import textwrap
from collections.abc import Sequence
from dataclasses import dataclass

#: The units an entry may give, so that one quantity is always written the same way.
UNITS = frozenset(
    {
        "°C",
        "K",
        "1/K",
        "W",
        "W/K",
        "W/(m·K)",
        "W/(m²·K)",
        "m·K/W",
        "Pa",
        "m",
        "m²",
        "m³",
        "m³/rev",
        "m³/s",
        "m/s",
        "L/min",
        "kg/s",
        "kg/m³",
        "J/(kg·K)",
        "s",
        "h",
        "rev/s",
        "%",
    }
)

_ENTRY = re.compile(r"(?P<name>[A-Za-z_]\w*)(?: \[(?P<unit>[^\]]+)\])?")
_INDENT = "    "


@dataclass(frozen=True)
class Entry:
    """One argument: its name, its unit ("" for none) and its meaning (reStructuredText lines)."""

    name: str
    unit: str
    meaning: tuple[str, ...]


@dataclass(frozen=True)
class Group:
    """A titled group of arguments."""

    title: str
    entries: tuple[Entry, ...]


def _is_title(lines: Sequence[str], i: int) -> bool:
    title = lines[i]
    return (
        i + 1 < len(lines)
        and bool(title.strip())
        and not title.startswith(" ")
        and set(lines[i + 1]) == {"-"}
        and len(lines[i + 1]) == len(title)
    )


def parse_groups(docstring: str | Sequence[str]) -> tuple[list[str], list[Group]]:
    """Split a docstring into the text before its first group and its groups.

    Raises ``ValueError`` for an entry line that is not a name with an optional ``[unit]``, for a unit outside
    :data:`UNITS`, for an entry without a meaning and for a group without entries.
    """
    if isinstance(docstring, str):
        lines = textwrap.dedent(docstring.expandtabs()).splitlines()
        # A docstring's first line has no indent of its own.
        lines = [lines[0].strip(), *textwrap.dedent("\n".join(lines[1:])).splitlines()] if lines else []
    else:
        lines = list(docstring)
    first = next((i for i in range(len(lines)) if _is_title(lines, i)), len(lines))
    intro, groups = lines[:first], []
    i = first
    while i < len(lines):
        title, i = lines[i], i + 2
        entries: list[Entry] = []
        while i < len(lines) and not _is_title(lines, i):
            line = lines[i]
            if not line.strip():
                i += 1
                continue
            match = _ENTRY.fullmatch(line.rstrip())
            if match is None or line.startswith(" "):
                raise ValueError(f"{title}: {line.strip()!r} is not an argument name with an optional [unit]")
            unit = match["unit"] or ""
            if unit and unit not in UNITS:
                raise ValueError(f"{title}: {match['name']} has the unit {unit!r}, which is not in UNITS")
            i += 1
            meaning: list[str] = []
            while i < len(lines) and (not lines[i].strip() or lines[i].startswith(_INDENT)):
                meaning.append(lines[i].removeprefix(_INDENT))
                i += 1
            while meaning and not meaning[-1].strip():
                meaning.pop()
            if not meaning:
                raise ValueError(f"{title}: {match['name']} has no meaning")
            entries.append(Entry(match["name"], unit, tuple(meaning)))
        if not entries:
            raise ValueError(f"the group {title!r} lists no arguments")
        groups.append(Group(title.strip(), tuple(entries)))
    while intro and not intro[-1].strip():
        intro.pop()
    return intro, groups


def _default(parameter: inspect.Parameter) -> str:
    if parameter.default is inspect.Parameter.empty:
        return "required"
    return f"``{parameter.default!r}``"


def parameter_tables(model: type, groups: Sequence[Group]) -> list[str]:
    """reStructuredText for ``groups``: a rubric and a table per group, with the defaults of ``model``."""
    parameters = inspect.signature(model).parameters
    lines: list[str] = []
    for group in groups:
        lines += [
            f".. rubric:: {group.title}",
            "",
            ".. list-table::",
            "   :header-rows: 1",
            "   :class: constructor-parameters",
            "",
            "   * - Argument",
            "     - Default",
            "     - Unit",
            "     - Meaning",
        ]
        for entry in group.entries:
            lines += [
                f"   * - ``{entry.name}``",
                f"     - {_default(parameters[entry.name])}",
                f"     - {entry.unit}" if entry.unit else "     -",
                f"     - {entry.meaning[0]}",
                *(f"       {line}" if line.strip() else "" for line in entry.meaning[1:]),
            ]
        lines.append("")
    return lines
