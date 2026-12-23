"""Keep a number and its unit on one line.

A browser breaks a line at any space and after a dash, so a line can end in "58" and the next begin with "°C". In the
running text of the built pages a quantity ("58 °C", "0.5–1.2 kg/s", "1e-6 s"), a range, a rating condition
("A7/W35") and the number of a table, an equation or a standard ("EN 14825") become an inline element that does not
break (``.nw`` in ``custom.css``). Code, formulas and raw HTML are left alone. In a table only a quantity is kept
whole: a longer piece would widen its column.
"""

from __future__ import annotations

import re
from typing import Any

from docutils import nodes
from sphinx import addnodes
from sphinx.application import Sphinx
from sphinx.transforms.post_transforms import SphinxPostTransform

_NUMBER = r"[−+±~≈-]?\d+(?:[.,]\d+)*(?:e[−+-]?\d+)?"
_SYMBOL = r"(?:°[CF]|degC|K|%|[kMm]?Wh?|[kM]?J|[kMm]?Pa|bar|atm|[cmk]?m[²³]?|L|k?g|s|min|h|rpm|rev|Hz)"
_UNIT = rf"(?:{_SYMBOL}(?:[·/](?:\([^)\s]+\)|[A-Za-z]+[²³]?))*|(?:second|minute|hour|day|month|year)s?)(?![\w-])"
_LABEL = r"(?:Table|Figure|Fig\.|Eq\.|Section|EN|ISO|IEC|ASHRAE|AHRI|FMI|Python)"

_QUANTITY = rf"{_NUMBER} {_UNIT}"
_CELL = re.compile(rf"(?<![\w.,]){_QUANTITY}")
_TEXT = re.compile(
    rf"(?<![\w.,–-])(?:{_NUMBER}(?:[–-]|\.\.){_QUANTITY}|{_QUANTITY}|{_NUMBER}–{_NUMBER}(?!\w)|[ABW]−?\d+/[AW]\d+\b"
    rf"|{_LABEL} \d[\w:-]*(?:\.\d[\w:-]*)*)"
)
_AS_WRITTEN = (nodes.FixedTextElement, nodes.literal, nodes.math, nodes.math_block, nodes.raw, addnodes.desc_signature)


class KeepTogether(SphinxPostTransform):
    """Set each piece that must not break as an inline element of the class ``nw``."""

    default_priority = 900
    formats = ("html",)

    def run(self, **_kwargs: Any) -> None:
        for text in list(self.document.findall(nodes.Text)):
            around = text.parent
            pattern = _TEXT
            while around is not None and not isinstance(around, _AS_WRITTEN):
                if isinstance(around, nodes.entry):
                    pattern = _CELL
                around = around.parent
            if around is None and pattern.search(text):
                text.parent.replace(text, _pieces(text.astext(), pattern))


def _pieces(text: str, pattern: re.Pattern[str]) -> list[nodes.Node]:
    parts: list[nodes.Node] = []
    end = 0
    for found in pattern.finditer(text):
        if found.start() > end:
            parts.append(nodes.Text(text[end : found.start()]))
        parts.append(nodes.inline("", found.group(), classes=["nw"]))
        end = found.end()
    return [*parts, nodes.Text(text[end:])] if end < len(text) else parts


def setup(app: Sphinx) -> dict[str, Any]:
    app.add_post_transform(KeepTogether)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
