"""``.. failure-reason::`` writes the entry of one ``failure_reason`` in the words of the library.

::

    .. failure-reason:: pr_above_max
       :models: All five models

       What the page adds, in reStructuredText.

The meaning and the remedy are those of ``tmhp.operating_limits.LIMITS``, which the warnings print too, so the page
cannot disagree with the library. A reduced duty that the same limit holds is named by ``capacity_binding``; the entry
gives that value and links its row on the page *Operating limits*. A value ``LIMITS`` does not have (``none``, those of
the curve-fit GSHP) takes the first two paragraphs of the content as its meaning and its next step.

Below a heading the entry is a section of its own with the id ``reason-<value>``; inside a fold, which cannot hold a
section, it is a block with that id. The lookup at the top of the page (``js/core/reference.js``) reads the entries.
"""

from __future__ import annotations

import re
from typing import Any

from docutils import nodes
from docutils.parsers.rst import directives
from sphinx import addnodes
from sphinx.application import Sphinx
from sphinx.util.docutils import SphinxDirective

from tmhp.operating_limits import LIMITS, Limit

#: An argument, attribute or result key inside a sentence of ``LIMITS``, with the value or the unit it is given with.
_NAME = re.compile(r"[A-Za-z]\w*_\w+(?:=(?:<[^>]+>|'[^']+'))?(?: \[W\])?")


def limit_of(name: str) -> Limit | None:
    """The limit a ``failure_reason`` names or, for one that only reduces a duty, a ``capacity_binding``."""
    return next((limit for limit in LIMITS if name in (limit.reason, None if limit.reason else limit.binding)), None)


def sentences(limit: Limit) -> tuple[str, str]:
    """The meaning as a sentence of its own, and the remedy."""
    return limit.meaning[0].upper() + limit.meaning[1:] + ".", limit.remedy


def with_code(text: str) -> list[nodes.Node]:
    """``text`` with the names of arguments and keys set as code."""
    parts: list[nodes.Node] = []
    end = 0
    for found in _NAME.finditer(text):
        parts += [nodes.Text(text[end : found.start()]), nodes.literal("", found.group())]
        end = found.end()
    return [*parts, nodes.Text(text[end:])]


class FailureReason(SphinxDirective):
    """Write one entry; see the module's docstring."""

    required_arguments = 1
    has_content = True
    option_spec = {"models": directives.unchanged_required}

    def run(self) -> list[nodes.Node]:
        name = self.arguments[0]
        limit = limit_of(name)
        if "models" not in self.options:
            raise self.error("failure-reason needs the option :models:")
        added = nodes.Element()
        self.state.nested_parse(self.content, self.content_offset, added)
        if limit:
            meaning, remedy = (nodes.paragraph("", "", *with_code(text)) for text in sentences(limit))
        elif [type(node) for node in added.children[:2]] == [nodes.paragraph] * 2:
            meaning, remedy = added.children[:2]
        else:
            raise self.error(f"{name} is not in tmhp.operating_limits.LIMITS: give its meaning and its next step")
        # The classes stand on inline nodes: a fold gives every paragraph in it a class of its own instead.
        meaning = nodes.paragraph("", "", nodes.inline("", "", *meaning.children, classes=["reason-meaning"]))
        remedy = nodes.paragraph(
            "", "", nodes.strong("", "What to do: "), nodes.inline("", "", *remedy.children, classes=["reason-next"])
        )

        scope, messages = self.parse_inline(self.options["models"])
        about = nodes.inline("", "", *scope, classes=["reason-scope"])
        if limit and limit.binding:
            label = "binding-" + limit.binding.replace("_", "-")
            link = addnodes.pending_xref(
                "",
                refdomain="std",
                reftype="ref",
                reftarget=label,
                refexplicit=True,
                refwarn=True,
                refdoc=self.env.docname,
            )
            link += nodes.inline("", "", nodes.literal("", f'"{limit.binding}"'))
            about += [
                nodes.Text(". On a reduced duty " if limit.reason else ". "),
                nodes.literal("", "capacity_binding"),
                nodes.Text(" is "),
                link,
            ]

        in_section = isinstance(self.state.parent, (nodes.section, nodes.document))
        entry: nodes.Element = nodes.section() if in_section else nodes.container()
        title: nodes.Element = nodes.title() if in_section else nodes.paragraph()
        title += nodes.literal("", name) if in_section else nodes.strong("", "", nodes.literal("", name))
        entry["ids"].append(f"reason-{name}")
        entry["classes"].append("failure-reason" if limit is None or limit.reason else "reduced-duty-limit")
        entry += [
            title,
            nodes.paragraph("", "", about),
            meaning,
            remedy,
            *messages,
            *(added.children if limit else added.children[2:]),
        ]
        self.state.document.set_id(entry)
        self.set_source_info(entry)
        return [entry]


def setup(app: Sphinx) -> dict[str, Any]:
    app.add_directive("failure-reason", FailureReason)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
