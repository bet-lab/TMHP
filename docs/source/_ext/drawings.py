"""``.. drawing::`` puts a line drawing on a page as inline SVG, so that it follows the theme and stays sharp.

::

    .. drawing:: plate-approach
       :name: plate-approach
       :alt: The water warms towards the condensing temperature and stays 7 K below it at the tank end.

       The caption, in reStructuredText.

The argument names a file in ``docs/source/_drawings/``. Its text and lines take the classes of ``drawing.css``
(``dw-text``, ``dw-line``, ``dw-flow is-heat`` …), never a colour of their own. The drawing is shown at the size of its
``viewBox`` and shrinks with the column. Text that would become too small on a phone needs a second file,
``<name>-narrow.svg``, at most 360 units wide; it takes over where the column is narrower than 560 px.
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Any

from docutils import nodes
from docutils.parsers.rst import directives
from sphinx.application import Sphinx
from sphinx.util.docutils import SphinxDirective

_DRAWINGS = Path(__file__).resolve().parents[1] / "_drawings"


class drawing(nodes.General, nodes.Element):  # noqa: N801 - docutils names nodes in lower case
    """The figure: its children are the caption's paragraphs."""


class Drawing(SphinxDirective):
    """Place a drawing; see the module's docstring."""

    required_arguments = 1
    has_content = True
    option_spec = {"alt": directives.unchanged_required, "name": directives.unchanged}

    def run(self) -> list[nodes.Node]:
        name = self.arguments[0]
        if "alt" not in self.options:
            raise self.error("drawing needs the option :alt:")
        files = [path for path in (_DRAWINGS / f"{name}.svg", _DRAWINGS / f"{name}-narrow.svg") if path.is_file()]
        if not files or files[0].stem != name:
            raise self.error(f"drawing: _drawings/{name}.svg does not exist")
        for path in files:
            self.env.note_dependency(f"_drawings/{path.name}")
        node = drawing(sources=[path.read_text(encoding="utf-8") for path in files], alt=self.options["alt"])
        self.state.nested_parse(self.content, self.content_offset, node)
        self.set_source_info(node)
        self.add_name(node)
        return [node]


def inline(source: str, alt: str, kind: str) -> str:
    """The SVG with its name, its class and the width at which its text has its own size."""
    root = ElementTree.fromstring(source)
    width = float(root.attrib["viewBox"].split()[2])
    body = source[source.index("<svg") :]
    return re.sub(
        r"<svg\b",
        f'<svg role="img" aria-label="{html.escape(alt)}" class="dw-drawing dw-{kind}" style="max-width:{width:g}px"',
        body,
        count=1,
    )


def _visit(self: Any, node: drawing) -> None:
    self.body.append(self.starttag(node, "figure", "", CLASS="tmhp-drawing"))
    self.body += [
        inline(source, node["alt"], kind) for source, kind in zip(node["sources"], ("wide", "narrow"), strict=False)
    ]
    self.body.append("<figcaption>")


def _depart(self: Any, node: drawing) -> None:
    self.body.append("</figcaption></figure>\n")


def _describe(self: Any, node: drawing) -> None:
    """Other formats say what the drawing shows."""
    self.add_text(node["alt"]) if hasattr(self, "add_text") else self.body.append(node["alt"])


def _load_styles(app: Sphinx, _page: str, _template: str, _context: dict[str, Any], doctree: nodes.document) -> None:
    if doctree and next(iter(doctree.findall(drawing)), None) is not None:
        app.add_css_file("css/chart.css", priority=820)
        app.add_css_file("css/drawing.css", priority=821)


def setup(app: Sphinx) -> dict[str, Any]:
    plain = (_describe, lambda self, node: None)
    app.add_node(drawing, html=(_visit, _depart), text=plain, latex=plain, man=plain, texinfo=plain)
    app.add_directive("drawing", Drawing)
    app.connect("html-page-context", _load_styles)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
