"""``.. chart::`` puts an interactive chart on a page, with its values as a table and a caption.

::

    .. chart:: run-chart
       :data: first-day
       :name: first-day-run
       :alt: The tank warms from 50 to 58 °C, cools through the day and is heated again at 21:40.

       The caption, in reStructuredText.

The argument names the script in ``_static/js/widgets/`` that draws it, and ``data`` the file in
``_static/data/figures/`` it draws. That file is written by the module of the same name in
``scripts/data/figures/`` from the library itself. Its ``table`` entry, ``{"title", "columns", "rows"}`` and
the decimals of each column as ``digits``, is rendered here at build time: the values are on the page without
JavaScript, and for a reader who wants numbers rather than a picture. A file that draws others names them in ``maps``;
a ``table`` without rows then has theirs, one file after the other.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
from pathlib import Path
from typing import Any

from docutils import nodes
from docutils.parsers.rst import directives
from sphinx.application import Sphinx
from sphinx.util.docutils import SphinxDirective
from sphinx.util.osutil import relative_uri

_STATIC = Path(__file__).resolve().parents[1] / "_static"
_DATA = "data/figures/{}.json"


def _load(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((_STATIC / _DATA.format(name)).read_bytes())
    return loaded


class chart(nodes.General, nodes.Element):  # noqa: N801 - docutils names nodes in lower case
    """The figure: its children are the caption's paragraphs."""


class Chart(SphinxDirective):
    """Place a chart; see the module's docstring."""

    required_arguments = 1
    has_content = True
    option_spec = {
        "data": directives.unchanged_required,
        "alt": directives.unchanged_required,
        "name": directives.unchanged,
        "class": directives.class_option,
    }

    def run(self) -> list[nodes.Node]:
        kind = self.arguments[0]
        for option in ("data", "alt"):
            if option not in self.options:
                raise self.error(f"chart needs the option :{option}:")
        self._needs(f"js/widgets/{kind}.js")
        self._needs(_DATA.format(self.options["data"]))
        for name in _load(self.options["data"]).get("maps", []):
            self._needs(_DATA.format(name))
        node = chart(
            kind=kind, data=self.options["data"], alt=self.options["alt"], classes=self.options.get("class", [])
        )
        self.state.nested_parse(self.content, self.content_offset, node)
        self.set_source_info(node)
        self.add_name(node)
        return [node]

    def _needs(self, asset: str) -> None:
        """Stop where a file is missing, and read the page again when it changes."""
        if not (_STATIC / asset).is_file():
            raise self.error(f"chart: _static/{asset} does not exist; run make -C docs data")
        self.env.note_dependency(f"_static/{asset}")


def format_cell(value: Any, digits: int | None = None) -> str:
    """A table value as the charts write numbers: grouped thousands and a true minus sign."""
    if value is None:
        return "–"
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    return (f"{value:,}" if digits is None else f"{value:,.{digits}f}").replace("-", "−")


def _whole(text: str) -> str:
    """Text as HTML, with a number on the line of its unit (``whole`` in ``chart.js``) and no break after a slash."""
    return re.sub(r"(?<=\d) ", "\u00a0", html.escape(text)).replace("/", "/\u2060")


def _table(data: dict[str, Any]) -> str:
    table = data["table"]
    head = "".join(f'<th scope="col">{_whole(column)}</th>' for column in table["columns"])
    digits = table.get("digits") or [None] * len(table["columns"])
    rows = "".join(
        "<tr>"
        + "".join(f"<td>{html.escape(format_cell(*cell))}</td>" for cell in zip(row, digits, strict=True))
        + "</tr>"
        for part in ([data] if "rows" in table else map(_load, data["maps"]))
        for row in part["table"]["rows"]
    )
    title = table.get("title", "Values in this chart")
    return (
        f'<details class="tc-table"><summary>{_whole(title)}</summary><div class="tc-scroll" tabindex="0" role="region" '
        f'aria-label="{html.escape(title)}"><table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div></details>'
    )


def _visit_chart(self: Any, node: chart) -> None:
    asset, data = _DATA.format(node["data"]), _load(node["data"])
    source = (_STATIC / asset).read_bytes()
    page = self.builder.get_target_uri(self.builder.current_docname)
    address = f"{relative_uri(page, f'_static/{asset}')}?v={hashlib.sha256(source).hexdigest()[:8]}"
    attributes = {
        "CLASS": "tmhp-chart",
        "data-chart": node["kind"],
        "data-src": address,
        "role": "group",
        "aria-label": node["alt"],
    }
    self.body.append(self.starttag(node, "figure", "", **attributes))
    self.body.append('<div class="tc-view"></div>')
    self.body.append(_table(data) if "table" in data else "")
    self.body.append("<figcaption>")


def _depart_chart(self: Any, node: chart) -> None:
    self.body.append("</figcaption></figure>\n")


def _describe(self: Any, node: chart) -> None:
    """Other formats show what the chart says."""
    self.add_text(node["alt"]) if hasattr(self, "add_text") else self.body.append(node["alt"])


def _load_assets(app: Sphinx, _page: str, _template: str, _context: dict[str, Any], doctree: nodes.document) -> None:
    """Load the shared script before the widgets, on the pages that have a chart."""
    kinds = sorted({node["kind"] for node in doctree.findall(chart)}) if doctree else []
    if not kinds:
        return
    app.add_css_file("css/chart.css", priority=820)
    app.add_js_file("js/core/chart.js", loading_method="defer")
    for kind in kinds:
        if not re.fullmatch(r"[a-z][a-z0-9-]*", kind):
            raise ValueError(f"{kind!r} is not the name of a chart")
        if (_STATIC / f"css/{kind}.css").is_file():
            app.add_css_file(f"css/{kind}.css", priority=821)
        app.add_js_file(f"js/widgets/{kind}.js", loading_method="defer")


def setup(app: Sphinx) -> dict[str, Any]:
    plain = (_describe, lambda self, node: None)
    app.add_node(chart, html=(_visit_chart, _depart_chart), text=plain, latex=plain, man=plain, texinfo=plain)
    app.add_directive("chart", Chart)
    app.connect("html-page-context", _load_assets)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
