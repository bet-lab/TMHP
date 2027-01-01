"""Fold the entries of the API reference, so that a page of it can be read as a list.

An API page holds everything its modules define, and in full it is as long as all their parameter lists together. On
the built page an entry keeps its signature and the first paragraph of its docstring; the rest stands in a fold whose
line says what it holds.

- On the page of a module that is one fold for each function or class, with a class's members inside it.
- On the page of a model (``api/models/``) the class is the subject. Its members are entries of their own, its
  constructor has a fold for each group of arguments, which names them, and the attributes without a docstring share
  one fold.
- A module is named once, under its heading, instead of in each of its entries. Its docstring is folded after its
  first paragraph too, when it is long.
- A constructor without a docstring repeats the signature of its class. It is left out, and its address leads to the
  class.

A few lines are not folded: their fold would be as long. An address opens the folds around its target and the target's
own (``js/core/global.js``), and a page with folds has a button for all of them (``js/core/reference.js``).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from html import escape
from typing import Any

from docutils import nodes
from sphinx import addnodes
from sphinx.application import Sphinx

#: Characters of one line of an entry on a wide screen, and the lines from which a fold is worth its own.
_LINE = 95
_WORTH_A_FOLD = 4

#: What a docstring's fields are called in the line of a fold, in the order they are named.
_FIELDS = (
    ("parameters", {"Parameters", "Keyword Arguments", "Other Parameters"}),
    ("return value", {"Returns", "Return type", "Yields", "Yield type"}),
    ("errors", {"Raises"}),
    ("warnings", {"Warns"}),
)
#: Headings that every docstring may have; the line of a fold does not name them.
_COMMON = {"Notes", "Example", "Examples", "References"}
_MEMBERS = (
    ("method", "methods", {"method", "classmethod", "staticmethod"}),
    ("property", "properties", {"property"}),
    ("attribute", "attributes", {"attribute"}),
)


class api_fold(nodes.General, nodes.Element):  # noqa: N801 - docutils names nodes in lower case
    """A fold: ``title`` is its line, ``names`` the code names and ``topics`` the subjects that follow it."""


def _fold(title: str, blocks: Iterable[nodes.Node], names: Sequence[str] = (), topics: Sequence[str] = ()) -> api_fold:
    return api_fold("", *blocks, title=title, names=list(names), topics=list(topics))


def _visit(self: Any, node: api_fold) -> None:
    line = escape(node["title"])
    if node["names"]:
        line = f"<strong>{line}</strong> " + " ".join(f"<code>{escape(name)}</code>" for name in node["names"])
    elif node["topics"]:
        line += ": " + " · ".join(map(escape, node["topics"]))
    self.body.append(f'<details class="api-fold"><summary>{line}</summary>\n')


def _depart(self: Any, _node: api_fold) -> None:
    self.body.append("</details>\n")


def _lines(node: nodes.Node) -> int:
    """About how many lines a block takes."""
    if isinstance(node, (nodes.Invisible, nodes.target, addnodes.index)):
        return 0
    if isinstance(node, nodes.literal_block):
        return node.astext().count("\n") + 2
    if isinstance(node, (nodes.TextElement, nodes.math_block)):
        return max(1, math.ceil(len(node.astext()) / _LINE))
    return sum(map(_lines, node.children)) or 1


def _topics(blocks: Iterable[nodes.Node]) -> list[str]:
    """The subjects of long prose: its headings, or the bold words its paragraphs begin with."""
    found = []
    for block in blocks:
        head = block[0] if isinstance(block, (nodes.section, nodes.paragraph)) and len(block) else None
        if isinstance(head, (nodes.title, nodes.strong)):
            found.append(head.astext().rstrip(".:"))
    return found


def _content(entry: addnodes.desc) -> addnodes.desc_content:
    return next(child for child in entry.children if isinstance(child, addnodes.desc_content))


def _kind(block: nodes.Node) -> str:
    return block["objtype"] if isinstance(block, addnodes.desc) else ""


def _replace(parent: nodes.Element, blocks: Iterable[nodes.Node]) -> None:
    blocks = list(blocks)
    parent.children = []
    parent.extend(blocks)


def _split(content: nodes.Element) -> tuple[list[nodes.Node], list[nodes.Node]]:
    """The blocks that stand (the bases of a class, the first paragraph), and the others."""
    bases = [b for b in content.children if isinstance(b, nodes.paragraph) and b.astext().startswith("Bases: ")]
    rest = [b for b in content.children if b not in bases]
    lead = 1 if rest and isinstance(rest[0], nodes.paragraph) else 0
    return [b for b in bases if b.astext() != "Bases: object"] + rest[:lead], rest[lead:]


def _fields(blocks: Iterable[nodes.Node]) -> set[str]:
    return {field[0].astext() for block in blocks if isinstance(block, nodes.field_list) for field in block.children}


def _title(blocks: Sequence[nodes.Node]) -> str:
    """What a fold holds, as in "Parameters, return value and errors"."""
    kinds = [_kind(block) for block in blocks]
    parts = [name for name, fields in _FIELDS if fields & _fields(blocks)]
    for one, many, of_kind in _MEMBERS:
        if count := sum(kind in of_kind for kind in kinds):
            parts.append(f"{count} {one if count == 1 else many}")
    if not parts:
        return "Details"
    title = parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"
    return title[0].upper() + title[1:]


def _shortened(blocks: list[nodes.Node], prose: str = "") -> list[nodes.Node]:
    """``blocks`` in a fold, or as they are when they are short.

    The line of the fold is ``prose`` with the subjects of the blocks where that is given, else what they hold, after
    the headings of the docstring where it has some.
    """
    if sum(map(_lines, blocks)) < _WORTH_A_FOLD:
        return blocks
    if prose:
        return [_fold(prose, blocks, topics=_topics(blocks))]
    title = _title(blocks)
    headings = [b.astext() for b in blocks if isinstance(b, nodes.rubric) and b.astext() not in _COMMON]
    return [_fold("Details", blocks, topics=[*headings, title]) if headings else _fold(title, blocks)]


def _join_constructor(entry: addnodes.desc) -> None:
    """Drop a constructor that adds nothing to its class; the class takes its address."""
    content = _content(entry)
    for member in [b for b in content.children if isinstance(b, addnodes.desc)]:
        own = _content(member).children
        if not member[0].get("fullname", "").endswith(".__init__") or _fields(own) - {"Parameters"}:
            continue
        told = "Parameters" in _fields(content.children)
        if all(isinstance(block, nodes.field_list) for block in own) and (told or not own):
            entry[0]["ids"] += member[0]["ids"]
            content.remove(member)


def _fold_constructor(content: addnodes.desc_content) -> None:
    """Fold a model's constructor by the groups of its arguments (``tmhp._constructor_docs``)."""
    standing, rest = _split(content)
    prose, groups = [], []
    for block in rest:
        # The theme sets a table in a container.
        body = next(block.findall(nodes.tbody), None) if isinstance(block, (nodes.table, nodes.container)) else None
        if body is not None and prose and isinstance(prose[-1], nodes.rubric):
            groups.append(_fold(prose.pop().astext(), [block], [row[0].astext() for row in body.children]))
        else:
            prose.append(block)
    _replace(content, [*standing, *_shortened(prose, "Details"), *groups])


def _fold_entry(entry: addnodes.desc) -> None:
    content = _content(entry)
    if any("constructor-parameters" in table["classes"] for table in content.findall(nodes.table)):
        _fold_constructor(content)
        return
    standing, rest = _split(content)
    _replace(content, [*standing, *_shortened(rest)])


def _fold_model(entry: addnodes.desc) -> None:
    """Keep the members of a model as entries of their own."""
    content = _content(entry)
    standing, rest = _split(content)
    members = [b for b in rest if isinstance(b, (addnodes.desc, addnodes.index))]
    bare = [b for b in members if _kind(b) == "attribute" and not _content(b).children]
    if len(bare) < _WORTH_A_FOLD:
        bare = []
    for member in members:
        if isinstance(member, addnodes.desc) and member not in bare:
            _fold_entry(member)
    prose = [b for b in rest if b not in members]
    about = "Details" if _topics(prose) else ""
    more = [_fold(f"{len(bare)} more attributes", bare)] if bare else []
    _replace(content, [*standing, *_shortened(prose, about), *(b for b in members if b not in bare), *more])


def _module(block: nodes.Node) -> str:
    """The module whose description begins with this index entry."""
    if isinstance(block, addnodes.index):
        for _, _, target, *_ in block["entries"]:
            if target.startswith("module-"):
                return target.removeprefix("module-")
    return ""


def _fold_modules(section: nodes.section) -> None:
    """Name each module of a section above its docstring, and fold that after its first paragraph."""
    blocks: list[nodes.Node] = []
    docstring: list[nodes.Node] | None = None
    module = ""

    def close() -> None:
        nonlocal docstring
        if docstring is not None:
            blocks.extend(docstring[:1])
            blocks.extend(_shortened(docstring[1:], "About this module"))
        docstring = None

    for child in section.children:
        if isinstance(child, addnodes.desc) and child[0].get("module") == module:
            for name in list(child[0].findall(addnodes.desc_addname)):
                name.parent.remove(name)
        if name := _module(child):
            close()
            module = name
            blocks += [child, nodes.paragraph("", "", nodes.literal("", module), classes=["api-module"])]
            docstring = []
        elif docstring is None or isinstance(child, (addnodes.desc, addnodes.index)):
            close()
            blocks.append(child)
        elif not docstring and not isinstance(child, nodes.paragraph):
            blocks.append(child)  # the target of the module, before its first paragraph
        else:
            docstring.append(child)
    close()
    _replace(section, blocks)


def _fold_page(app: Sphinx, doctree: nodes.document, docname: str) -> None:
    if app.builder.format != "html" or not docname.startswith("api/"):
        return
    entries = [entry for entry in doctree.findall(addnodes.desc) if not isinstance(entry.parent, addnodes.desc_content)]
    for entry in entries:
        _join_constructor(entry)
        if docname.startswith("api/models/") and entry["objtype"] == "class":
            _fold_model(entry)
        else:
            _fold_entry(entry)
    for section in list(doctree.findall(nodes.section)):
        _fold_modules(section)


def setup(app: Sphinx) -> dict[str, Any]:
    app.add_node(api_fold, html=(_visit, _depart))
    app.connect("doctree-resolved", _fold_page)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
