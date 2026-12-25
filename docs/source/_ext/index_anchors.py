"""Let an ``index`` directive above a heading point at the section, not at an empty mark before the heading.

The search quotes the text at the anchor of an entry. At the empty mark docutils leaves there is none, and the script of
the search stops with an error.
"""

from __future__ import annotations

from typing import Any

from docutils import nodes
from sphinx import addnodes
from sphinx.application import Sphinx
from sphinx.transforms import SphinxTransform


class IndexAnchors(SphinxTransform):
    """Give the entries the id of their section and take the mark away."""

    #: After docutils has handed the mark to the section (260), before Sphinx collects the entries (850).
    default_priority = 800

    def apply(self, **_kwargs: Any) -> None:
        for section in self.document.findall(nodes.section):
            marks = [name for name in section["ids"][1:] if name.startswith("index-")]
            for index in self.document.findall(addnodes.index):
                index["entries"] = [
                    (kind, value, section["ids"][0] if target in marks else target, main, key)
                    for kind, value, target, main, key in index["entries"]
                ]
            section["ids"] = [name for name in section["ids"] if name not in marks]


def setup(app: Sphinx) -> dict[str, Any]:
    app.add_transform(IndexAnchors)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
