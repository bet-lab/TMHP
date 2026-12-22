"""The tables of result keys: an anchor and a search entry for every key, and what the lookup filters by.

``results/result-keys`` documents what the models return, ``models/solar-and-battery`` what a collector or a battery
adds. The class of a table says how its rows are read:

``key-index``
    The first cell holds the keys and, in a paragraph of its own, the models that report them. The last cell says
    what they mean.
``state-index``
    A row is a point of the cycle and a column a property of it. Every model reports all of them.
``exergy-index``
    A row is a part and a column what a key says about it. A cell holds keys, each followed by its models: ASHP
    reports them from both methods, the others from ``analyze_dynamic``.
``former-index``
    As ``key-index``, for the keys of earlier releases.

:func:`system_parts.reported_by` reads the models. :mod:`system_diagram` quotes the meanings.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from docutils import nodes
from sphinx.application import Sphinx
from system_parts import FAMILIES, PART_NAMES, part_of_result, reported_by

#: The dictionary, and the page with the keys of the solar and battery variants.
PAGES = ("results/result-keys", "models/solar-and-battery")


@dataclass(frozen=True)
class Key:
    """A key where a table names it. A variant's key has no ``models``: its page says which variants report it."""

    name: str
    node: nodes.literal
    models: dict[str, str]
    meaning: str
    former: bool = False


def marked(node: nodes.Node) -> str:
    """The text of ``node`` with its literals in double backquotes."""
    if isinstance(node, nodes.literal):
        return f"``{node.astext()}``"
    if isinstance(node, nodes.Text):
        return node.astext()
    return "".join(marked(child) for child in node.children)


def documented(doctree: nodes.document) -> Iterator[Key]:
    """Every key the tables of a page name."""
    for table in doctree.findall(nodes.table):
        kind = next((name for name in table["classes"] if name.endswith("-index")), "")
        if kind not in ("key-index", "state-index", "exergy-index", "former-index"):
            continue
        heads = [entry.astext() for entry in next(table.findall(nodes.thead)).findall(nodes.entry)]
        for row in next(table.findall(nodes.tbody)).children:
            first, *cells = row.children
            if kind in ("key-index", "former-index"):
                names, *where = first.children
                models = reported_by(" ".join(part.astext() for part in where))
                meaning = marked(next(cells[-1].findall(nodes.paragraph)))
                for node in names.findall(nodes.literal):
                    yield Key(node.astext(), node, models, meaning, kind == "former-index")
                continue
            place = first.astext()
            for head, cell in zip(heads[1:], cells, strict=True):
                for node in cell.findall(nodes.literal):
                    models = dict.fromkeys(FAMILIES, "sd")
                    if kind == "exergy-index":
                        after = node.parent.children[node.parent.index(node) + 1 :]
                        words = next(
                            (item.astext() for item in after if isinstance(item, nodes.Text) and item.strip()), ""
                        )
                        models = {family: "sd" if family == "ASHP" else "d" for family in reported_by(words)}
                    yield Key(node.astext(), node, models, f"{head}, {place[0].lower()}{place[1:]}")


def _index(app: Sphinx, doctree: nodes.document) -> None:
    """Give every key an anchor that keeps its address, and the current ones an entry in the search."""
    if app.env.docname not in PAGES:
        return
    for page in PAGES:
        app.env.note_dependency(f"{page}.rst")
    standard = app.env.get_domain("std")
    for key in documented(doctree):
        anchor = "key-" + re.sub(r"[^a-zA-Z0-9_]+", "-", key.name).rstrip("-")
        key.node["ids"].append(f"former-{anchor}" if key.former else anchor)
        if not key.former:
            standard.note_object("result-key", key.name, anchor, location=key.node)


def _facts(app: Sphinx, page: str, doctree: nodes.document) -> dict[str, Any]:
    """What the lookup knows beyond the words of the tables.

    ``groups`` holds the names that share the same models, methods and parts: ``{"ASHP": ["sd", "outdoor"]}``.
    ``elsewhere`` gives the address of the keys another page documents.
    """
    groups: dict[str, list[str]] = {}
    for key in documented(doctree):
        models = {}
        for family, methods in key.models.items():
            source, demand = FAMILIES[family]
            modes = (True, False) if demand == "room" and not key.former else (True,)
            parts = {part_of_result(key.name, source=source, demand=demand, heating=heating) for heating in modes}
            models[family] = [methods] if key.former else [methods, *sorted(parts)]
        groups.setdefault(json.dumps({"former": key.former, "models": models}), []).append(key.name)
    elsewhere = {
        name: f"{app.builder.get_relative_uri(page, place)}#{anchor}"
        for (kind, name), (place, anchor) in app.env.get_domain("std").objects.items()
        if kind == "result-key" and place != page
    }
    return {
        "parts": PART_NAMES,
        "groups": [json.loads(group) | {"names": names} for group, names in groups.items()],
        "elsewhere": elsewhere,
    }


def _furnish(app: Sphinx, page: str, _template: str, context: dict[str, Any], doctree: nodes.document | None) -> None:
    """Load the styles of the tables, and the lookup with its facts."""
    if page not in PAGES or doctree is None:
        return
    app.add_css_file("css/key-tables.css", priority=823)
    if page == PAGES[0]:
        app.add_js_file("js/widgets/key-lookup.js", loading_method="defer")
        facts = json.dumps(_facts(app, page, doctree), ensure_ascii=False, separators=(",", ":")).replace(
            "<", r"\u003c"
        )
        context["body"] += f'<script type="application/json" class="key-facts">{facts}</script>'


def setup(app: Sphinx) -> dict[str, Any]:
    app.add_object_type("result-key", "result-key", objname="Result key")
    app.connect("doctree-read", _index)
    app.connect("html-page-context", _furnish)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
