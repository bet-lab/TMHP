"""Give the columns of a table that hold nothing but numbers the class ``number``, which sets them flush right.

A column counts when every cell under its heading is one number, one range or a dash for a missing value, and at least two
of them are numbers. They have one unit or none: digits do not compare between 15.1 cm³ and 48.5 rev/s, whether the unit
stands in the cell or after the name of the row, as in "Rated speed [rev/s]". A column with a word in any cell stays as
text is set. So do the first column, which names its rows, the defaults in a table of arguments, and a table with a cell
that spans others.
"""

from __future__ import annotations

import re
from typing import Any

from docutils import nodes
from line_breaks import _NUMBER, _UNIT
from sphinx.application import Sphinx

_GROUPED = rf"(?:[−+±~≈-]?\d{{1,3}}(?:\s\d{{3}})+|{_NUMBER})"
_VALUE = re.compile(rf"(?:[<>≤≥]\s?)?{_GROUPED}(?:\s?(?:[–-]|±|to)\s?{_GROUPED})?(?:\s?(?P<unit>{_UNIT}|×))?")
_ROW_UNIT = re.compile(r"\[([^\]]+)\]$")
_MISSING = {"", "-", "–", "—"}


def _set_numbers(_app: Sphinx, doctree: nodes.document) -> None:
    for group in doctree.findall(nodes.tgroup):
        rows = [row for part in group if isinstance(part, (nodes.thead, nodes.tbody)) for row in part]
        body = [row for row in rows if isinstance(row.parent, nodes.tbody)]
        spans = any("morecols" in cell or "morerows" in cell for row in rows for cell in row)
        row_units = {tuple(_ROW_UNIT.findall(row[0].astext().strip())) for row in body}
        if spans or len(row_units) > 1 or "constructor-parameters" in group.parent["classes"]:
            continue
        for column in range(1, group["cols"]):
            shown = [text for row in body if (text := row[column].astext().strip()) not in _MISSING]
            values = [_VALUE.fullmatch(text) for text in shown]
            if len(values) > 1 and all(values) and len({value["unit"] for value in values if value}) == 1:
                for row in rows:
                    row[column]["classes"].append("number")


def setup(app: Sphinx) -> dict[str, Any]:
    app.connect("doctree-read", _set_numbers)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
