"""Reading figures off a documentation page, for the tests that keep quoted numbers the model's.

A model page quotes numbers computed from the default machines in tables
(``list-table``) and in sentences. These helpers find them and compare them
with a value: a quoted figure passes if it is a rounding of the value -- half
a unit of its last digit, plus a tenth for the last digits of a solve that
differ between platforms.
"""

from __future__ import annotations

import re
import textwrap
from pathlib import Path
from typing import NamedTuple

#: A figure as the pages write it: a typographic or ASCII minus, thousands separators, decimals.
#: A whole one: not the leading digits of a longer number.
NUMBER = r"([−-]?\d[\d,]*(?:\.\d+)?)(?![\d]|[.,]\d)"


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def value(cell: str) -> float:
    """A figure as the pages write it: a typographic minus, thousands separators."""
    return float(cell.replace("−", "-").replace(",", ""))


class Shown(float):
    """A figure read off a page: its number, which arithmetic takes as a plain float, and the text the page shows
    (:attr:`cell`), so that a comparison at the figure's digits takes them from the page (:func:`shown`), not from
    a formatting of the number (``f"{10.00001:g}"`` is ``"10"``)."""

    cell: str

    def __new__(cls, cell: str) -> Shown:
        figure = super().__new__(cls, value(cell))
        figure.cell = cell
        return figure


def shown(figure: float) -> str:
    """The text the page shows for ``figure``: only a :class:`Shown` has one (a number computed from a figure is a
    plain float, and has no digits of the page)."""
    assert isinstance(figure, Shown), f"{figure!r} was not read off the page"
    return figure.cell


def decimals(cell: str) -> int:
    return len(cell.split(".")[1]) if "." in cell else 0


def quotes(cell: str, number: float, what: str) -> None:
    """``cell`` is ``number`` rounded to the digits it shows (0.6 of the last digit: see the module docstring)."""
    step = 10.0 ** -decimals(cell)
    assert abs(value(cell) - number) <= 0.6 * step, f"{what}: the page says {cell}, the model gives {number:.6g}"


def states(cell: str, number: float, what: str) -> None:
    """``cell`` is ``number`` rounded to the digits it shows, with no allowance: for an exact constant.

    A constant of the code (a default, a limit) is not the result of a solve, so it is not given the
    platform allowance of :func:`quotes`: 149.45 is not "150".
    """
    shown = float(f"{number:.{decimals(cell)}f}")
    assert value(cell) == shown, f"{what}: the page says {cell}, the code gives {number:.6g}"


#: How far from a rounding boundary [in units of a figure's last shown digit] a computed number must lie for
#: :func:`states_clear` to take it as the figure.
ROUNDING_MARGIN = 0.1


def states_clear(cell: str, number: float, what: str) -> None:
    """``cell`` is ``number`` rounded to the digits it shows (:func:`states`), and ``number`` lies at least
    :data:`ROUNDING_MARGIN` of the last shown digit away from the nearest rounding boundary (the ``x.5`` of that
    digit): for a number a solve, an inversion, a bisection or a run gives, not an exact constant of the code.

    A computed number a hair from a boundary rounds one way or the other by less than the solve resolves, so the
    page cannot be said to state it: a code value at 10.50000001 that an inversion finds at 10.49999998 is not
    "10".
    """
    states(cell, number, what)
    clearance = abs((number * 10.0 ** decimals(cell)) % 1.0 - 0.5)
    assert clearance >= ROUNDING_MARGIN, (
        f"{what}: the page says {cell}, the code gives {number!r}, {clearance:.3g} of the last digit from a rounding "
        f"boundary (at least {ROUNDING_MARGIN})"
    )


def table(page: str, marker: str) -> dict[str, list[str]]:
    """Rows of the ``list-table`` titled ``marker``, or the first one after it: first cell -> the other cells.

    The first row is the header. A label that appears twice, or a row with
    another number of cells than the header, is an error: a second row under
    the same label would otherwise replace the first unseen.
    """
    start = page.index(marker)
    line_start = page.rfind("\n", 0, start) + 1
    titled = page[line_start:start].lstrip(" ").startswith(".. list-table::")
    directive = page.index(".. list-table::", line_start if titled else start)
    depth = directive - (page.rfind("\n", 0, directive) + 1)  # a table in a fold is indented
    lines = page[directive:].splitlines()[1:]
    rows: dict[str, list[str]] = {}
    label: str | None = None
    for line in lines:
        stripped = line.strip().replace("\u00a0", " ")
        if stripped and len(line) - len(line.lstrip()) <= depth:
            break  # the text after the table
        if stripped.startswith("* - "):
            label = stripped[4:]
            assert label not in rows, f"{marker}: two rows labelled {label!r}"
            rows[label] = []
        elif stripped.startswith("- ") and label is not None:
            rows[label].append(stripped[2:])
    assert rows, marker
    width = len(next(iter(rows.values())))
    uneven = {label: len(cells) for label, cells in rows.items() if len(cells) != width}
    assert not uneven, f"{marker}: rows with another number of cells than the header ({width}): {uneven}"
    return rows


def sentence(page: str, template: str) -> list[str]:
    """The figures at the ``{}`` of ``template`` in the page (whitespace-insensitive).

    The sentence has to be on the page exactly once: with two matches the
    figures of the wrong one could be the ones compared.
    """
    pattern = NUMBER.join(re.escape(part) for part in flat(template).split("{}"))
    found = re.findall(pattern, flat(page))
    assert found, f"sentence not on the page: {template!r}"
    assert len(found) == 1, f"sentence on the page {len(found)} times: {template!r}"
    groups = found[0]
    return [groups] if isinstance(groups, str) else list(groups)


class ReasonEntry(NamedTuple):
    """One ``failure-reason`` directive of *Failure reasons*: the models it names and the paragraphs the page adds."""

    models: str
    paragraphs: list[str]


def failure_reason_entries() -> dict[str, ReasonEntry]:
    """The entries of ``results/failure-reasons.rst`` in page order, by value; each value has one."""
    page = Path(__file__).resolve().parents[1] / "docs/source/results/failure-reasons.rst"
    entries: dict[str, ReasonEntry] = {}
    lines = page.read_text(encoding="utf-8").splitlines()
    for start, line in enumerate(lines):
        head = re.fullmatch(r"( *)\.\. failure-reason:: (\w+)", line)
        if not head:
            continue
        indent, name = head.groups()
        body = []
        for following in lines[start + 1 :]:
            if following.strip() and not following.startswith(indent + "   "):
                break
            body.append(following)
        option, *paragraphs = re.split(r"\n\s*\n", textwrap.dedent("\n".join(body)).strip())
        assert option.startswith(":models: ") and name not in entries, name
        entries[name] = ReasonEntry(option.removeprefix(":models: "), [flat(text).strip() for text in paragraphs])
    return entries
