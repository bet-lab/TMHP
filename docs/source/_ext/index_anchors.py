"""Keep the entries of the ``index`` directives above a heading in the search.

They point at the section, not at an empty mark before the heading. The search quotes the text at the anchor of an entry.
At the empty mark docutils leaves there is none, and the script of the search stops with an error.

The pages with a main entry (``!``) are read in every build. Sphinx leaves the entries of a page that it does not write
again out of the search.
"""

from __future__ import annotations

from typing import Any

from docutils import nodes
from sphinx import addnodes
from sphinx.application import Sphinx
from sphinx.environment import BuildEnvironment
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


def _pages_with_a_main_entry(_app: Sphinx, env: BuildEnvironment, *_changes: set[str]) -> list[str]:
    entries = env.get_domain("index").data.get("entries", {})
    return [page for page, listed in entries.items() if any(main for _, _, _, main, _ in listed)]


def setup(app: Sphinx) -> dict[str, Any]:
    app.add_transform(IndexAnchors)
    app.connect("env-get-outdated", _pages_with_a_main_entry)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
