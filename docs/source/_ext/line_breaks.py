"""Keep a number and its unit on one line, and break a name that does not fit its line between two of its words.

A browser breaks a line at any space, after a dash and, in Firefox, after a slash, so a line can end in "58" and the next
begin with "°C". The space in a quantity ("58 °C"), a range ("0.5–1.2 kg/s") and the number of a table, an equation or a
standard ("EN 14511-2") is written as a no-break space, also where the number of a quantity stands in code font. The
dash in a range or such a number, the slash of a unit and the hyphen of an exponent ("1e-5") are joined to what follows
them. Code, formulas and raw HTML are left alone. In a table a range and such a number may still break: they would widen
their column. An inline element with ``white-space: nowrap`` would look the same, but Safari draws the words between two
of them twice.

A name in code font has no space, so a line too short for it would end at any letter ("UA_ground_evap_rat" and "ed").
It gets ``<wbr>`` at its joints instead. But a browser takes such a break wherever it helps to fill a line, also where
the whole name fits the next one, so a name has the breaks only where they are likely to be needed:

- in running text and headings, one that starts its line, and in a narrow column also a long one (``wbr.in-text``);
- in a table a long one, and where the columns are narrow also one of middle length (``wbr.in-cell``);
- in a signature the name of the function or class.

All of this is added to the HTML alone. The document keeps its spaces and names as written, for the search to find them.
"""

from __future__ import annotations

import re
from itertools import pairwise
from typing import Any

from docutils import nodes
from sphinx import addnodes
from sphinx.application import Sphinx

_NUMBER = r"[−+±~≈-]?\d+(?:[.,]\d+)*(?:e[−+-]?\d+)?"
_SYMBOL = r"(?:°[CF]|degC|K|%|[kMm]?Wh?|[kM]?J|[kMm]?Pa|bar|atm|[cmk]?m[²³]?|L|k?g|s|min|h|rpm|rev|Hz)"
_UNIT = rf"(?:{_SYMBOL}(?:[·/](?:\([^)\s]+\)|[A-Za-z]+[²³]?))*|(?:second|minute|hour|day|month|year)s?)(?![\w-])"
_LABEL = r"(?:Table|Figure|Fig\.|Eqs?\.|Section|Standard|EN|ISO|IEC|ASHRAE|AHRI|FMI|Python)"

_QUANTITY = rf"{_NUMBER}\s{_UNIT}"
_UNIT_FIRST = re.compile(rf"\A\s(?={_UNIT})")
_CELL = re.compile(rf"(?<![\w.,]){_QUANTITY}")
_TEXT = re.compile(
    rf"(?<![\w.,–-])(?:{_NUMBER}(?:[–-]|\.\.){_QUANTITY}|{_NUMBER}–{_NUMBER}(?!\w)|{_QUANTITY}"
    rf"|{_LABEL}\s\d[\d.]*(?:[–-]\d[\d.]*)?)"
)
#: The slash of a unit and the hyphen of an exponent.
_INSIDE = re.compile(rf"(?<!\w){_SYMBOL}/(?=[A-Za-z(])|(?<=\de-)(?=\d)")
_AS_WRITTEN = (nodes.FixedTextElement, nodes.literal, nodes.math, nodes.math_block, nodes.raw, addnodes.desc_signature)

_JOINT = re.compile(
    r"(?<=[A-Za-z_)\]]\.)(?=[A-Za-z_])|(?<=[A-Za-z0-9)][_/-])(?=[A-Za-z0-9])|(?<=[A-Za-z0-9]=)|(?<=[A-Za-z]:)(?=[A-Za-z])"
    r"|(?<=[A-Za-z0-9]\()(?=[A-Za-z0-9\"'])|(?<=[a-z0-9])(?=[A-Z][a-z])"
)
#: Characters of a long name, which the line of a phone may not hold, and of one that a column of a table may not.
_LONG, _MIDDLE = 28, 16


def _whole(found: re.Match[str]) -> str:
    """A quantity, a range or a numbered label that does not end a line at its space or after the dash in it."""
    return re.sub(r"(?<=\d[–-])", "\N{WORD JOINER}", re.sub(r"\s", "\N{NO-BREAK SPACE}", found.group()))


def _visit_text(self: Any, node: nodes.Text) -> None:
    around, pattern = node.parent, _TEXT
    while around is not None and not isinstance(around, _AS_WRITTEN):
        if isinstance(around, nodes.entry):
            pattern = _CELL
        around = around.parent
    text = pattern.sub(_whole, node.astext())
    if _follows_a_number(node):
        text = _UNIT_FIRST.sub("\N{NO-BREAK SPACE}", text)
    text = _INSIDE.sub("\\g<0>\N{WORD JOINER}", text)
    type(self).visit_Text(self, node if around else nodes.Text(text))


def _follows_a_number(node: nodes.Text) -> bool:
    """Whether the text stands right after code that ends in a digit."""
    before = next((one for one, two in pairwise(node.parent.children) if two is node), None)
    return isinstance(before, nodes.literal) and before.astext()[-1:].isdigit()


def words_of(name: str) -> list[str]:
    """The parts of a name between which it may break. The first has four characters or more, the last three."""
    joints = [found.start() for found in _JOINT.finditer(name) if 4 <= found.start() <= len(name) - 3]
    return [name[start:end] for start, end in pairwise([0, *joints, len(name)])]


def _joint(name: str, cell: bool, starts: bool) -> str:
    """The break to set between the words of a name in a table, or in running text where it may start its line."""
    if cell:
        if len(name) < _MIDDLE:
            return ""
        return "<wbr/>" if len(name) >= _LONG else '<wbr class="in-cell"/>'
    if starts:
        return "<wbr/>"
    return '<wbr class="in-text"/>' if len(name) >= _LONG else ""


def _written(self: Any, name: str, joint: str) -> str:
    return f'<span class="pre">{joint.join(map(self.encode, words_of(name)))}</span>'


def _visit_literal(self: Any, node: nodes.literal) -> None:
    """Write the names of a literal with their breaks, closed because the theme reads the table of contents as XML."""
    if {"code", "kbd"} & {*node["classes"]} or any(not isinstance(part, nodes.Text) for part in node.children):
        type(self).visit_literal(self, node)
        return
    starts, cell = _starts_a_line(node), _in_a_table(node)
    self.body.append(self.starttag(node, "code", "", CLASS="docutils literal notranslate"))
    for at, name in enumerate(self.words_and_spaces.findall(node.astext())):
        if name.isspace():
            self.body.append("&#160;" * (len(name) - 1) + name[-1])
            continue
        self.body.append(_written(self, name, _joint(name, cell, starts and at == 0)))
    self.body.append("</code>")
    raise nodes.SkipNode


def _visit_desc_name(self: Any, node: addnodes.desc_name) -> None:
    self.body.append(self.starttag(node, "span", ""))
    self.body.append(_written(self, node.astext(), "<wbr/>") + "</span>")
    raise nodes.SkipNode


def _starts_a_line(node: nodes.Node) -> bool:
    """Whether no text stands before an inline element in its paragraph, heading or term."""
    while isinstance(node, nodes.Inline):
        if any(part.astext().strip() for part in node.parent.children[: node.parent.index(node)]):
            return False
        node = node.parent
    return True


def _in_a_table(node: nodes.Node | None) -> bool:
    while node is not None and not isinstance(node, nodes.entry):
        node = node.parent
    return node is not None


def setup(app: Sphinx) -> dict[str, Any]:
    app.add_node(nodes.Text, override=True, html=(_visit_text, None))
    app.add_node(nodes.literal, override=True, html=(_visit_literal, None))
    app.add_node(addnodes.desc_name, override=True, html=(_visit_desc_name, None))
    return {"parallel_read_safe": True, "parallel_write_safe": True}
