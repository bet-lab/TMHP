"""``.. system-diagram::`` draws a machine with the values of an example, and tells what sets and reports each part.

::

    .. system-diagram:: ashp ashp-cooling

       The caption, in reStructuredText.

The arguments name examples of ``_static/data/figures/system-examples.json``: calls the pages print, as
``scripts/data/figures/system_examples.py`` ran them. An example decides the drawing (``_machines/``, made in
``docs/drawings``) and fills in its numbers. Several examples become views of one figure, and a reader switches
between them.

Under the drawing every part has a panel: the arguments that set it and the result keys that tell how it did
(:mod:`system_parts`), with their value in the example and their meaning. The meaning is quoted from where the name
is documented, which is the docstring of the constructor or the method and the tables of ``results/result-keys``.
On a phone, where the names and values do not fit on the drawing, the panels are the list that its numbers refer to.
``:static:`` leaves the panels out.
"""

from __future__ import annotations

import html
import inspect
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from docutils import nodes
from docutils.parsers.rst import directives
from sphinx.application import Sphinx
from sphinx.environment import BuildEnvironment
from sphinx.util.docutils import SphinxDirective
from system_parts import (
    DRAWINGS,
    described_arguments,
    drawing_name,
    drawn_labels,
    drawn_parts,
    panel_of,
    phrase,
    quantity,
    unit_of,
)

_SOURCE = Path(__file__).resolve().parents[1]
_EXAMPLES = "_static/data/figures/system-examples.json"
_KEYS = "results/result-keys"
_VARIANT_KEYS = "models/solar-and-battery"

#: What a reader switches between, by what differs from view to view.
_CHOICES = {
    "class": ("Model", {}),
    "heating": ("Mode", {True: "Heating", False: "Cooling"}),
    "variant": (
        "Added",
        {
            "STC_tank": "Collector on tank",
            "STC_preheat": "Collector on mains",
            "STC_ground": "Collector on boreholes",
            "STC_routed": "Collector, routed",
            "PV_ESS": "PV and battery",
        },
    ),
}
_FAMILIES = {
    "AirSourceHeatPumpBoiler": "ASHPB",
    "AirSourceHeatPump": "ASHP",
    "GroundSourceHeatPumpBoiler": "GSHPB",
    "GroundSourceHeatPump": "GSHP",
    "WaterSourceHeatPumpBoiler": "WSHPB",
}
#: The widths of a drawing's words, in drawing units per character: the tinted plate behind an input fits both lines.
_KEY_WIDTH, _VALUE_WIDTH = 7.25, 8.3


class system_diagram(nodes.General, nodes.Element):  # noqa: N801 - docutils names nodes in lower case
    """The figure: its children are the caption's paragraphs."""


class SystemDiagram(SphinxDirective):
    """Place the drawing of one or more examples; see the module's docstring."""

    required_arguments = 1
    final_argument_whitespace = True
    has_content = True
    option_spec = {"static": directives.flag, "name": directives.unchanged}

    def run(self) -> list[nodes.Node]:
        names = self.arguments[0].split()
        examples = json.loads((_SOURCE / _EXAMPLES).read_text(encoding="utf-8"))
        for name in names:
            if name not in examples or name == "inputs":
                raise self.error(f"system-diagram: {_EXAMPLES} has no example {name!r}")
            self.env.note_dependency(f"_machines/{_drawing(examples[name])}.svg")
        for source in (_EXAMPLES, f"{_KEYS}.rst", f"{_VARIANT_KEYS}.rst", "_ext/system_parts.py"):
            self.env.note_dependency(source)
        node = system_diagram(
            views=[examples[name] for name in names],
            static="static" in self.options,
            serial=self.env.new_serialno("system-diagram") + 1,
        )
        self.state.nested_parse(self.content, self.content_offset, node)
        self.set_source_info(node)
        self.add_name(node)
        return [node]


def _drawing(example: dict[str, Any]) -> str:
    return drawing_name(**{key: example[key] for key in ("source", "demand", "heating", "variant")})


# ---------------------------------------------------------------------------------------------- what the names mean


@dataclass(frozen=True)
class Name:
    """An argument or a result key: how it is written, its unit, what its documentation says and where that is."""

    text: str
    unit: str
    meaning: str
    page: str
    anchor: str


def _marked(node: nodes.Node) -> str:
    """The text of ``node`` with its literals in double backquotes."""
    if isinstance(node, nodes.literal):
        return f"``{node.astext()}``"
    if isinstance(node, nodes.Text):
        return node.astext()
    return "".join(_marked(child) for child in node.children)


@lru_cache(maxsize=1)
def _result_keys(env: BuildEnvironment) -> dict[str, tuple[str, str]]:
    """Each documented result key with the models that have it (as the table writes them) and its meaning."""
    keys: dict[str, tuple[str, str]] = {}
    for page in (_KEYS, _VARIANT_KEYS):
        for table in env.get_doctree(page).findall(nodes.table):
            states = "state-index" in table["classes"]
            if not states and "key-index" not in table["classes"]:
                continue
            heads = [entry.astext() for entry in next(table.findall(nodes.thead)).findall(nodes.entry)]
            for row in next(table.findall(nodes.tbody)).findall(nodes.row):
                cells = list(row.findall(nodes.entry))
                if states:
                    for head, cell in zip(heads[1:], cells[1:], strict=True):
                        place = cells[0].astext()
                        keys[cell.astext()] = ("all", f"{head}, {place[0].lower()}{place[1:]}")
                    continue
                scope = cells[1].astext() if len(cells) > 2 else "variant"
                paragraph = next(cells[-1].findall(nodes.paragraph))
                for key in cells[0].findall(nodes.literal):
                    keys[key.astext()] = (scope, _marked(paragraph))
    return keys


class Model:
    """The names of a model class, looked up where they are documented."""

    def __init__(self, env: BuildEnvironment, name: str) -> None:
        import tmhp
        from tmhp._constructor_docs import parse_groups

        self.env = env
        self.name = name
        self.cls = getattr(tmhp, name)
        self.base = next(cls for cls in self.cls.__mro__ if cls.__name__ in _FAMILIES)
        self.family = _FAMILIES[self.base.__name__]
        self.own = described_arguments(inspect.getdoc(self.cls) or "") if self.cls is not self.base else {}
        _, groups = parse_groups(inspect.getdoc(self.base.__init__) or "")
        self.entries = {entry.name: entry for group in groups for entry in group.entries}

    def argument(self, name: str) -> Name | None:
        """A constructor argument, of the variant or of the model it extends."""
        if name in self.own:
            return self._found(name, "", self.own[name], "model-parameter", f"{self.name}.{name}")
        if name not in self.entries:
            return None
        entry = self.entries[name]
        text = " ".join(entry.meaning)
        return self._found(name, entry.unit, text, "model-parameter", f"{self.base.__name__}.{name}")

    def added(self) -> str:
        """What a variant adds to its base model, from the table of the variants."""
        for table in self.env.get_doctree(_VARIANT_KEYS).findall(nodes.table):
            heads = [entry.astext() for entry in next(table.findall(nodes.thead)).findall(nodes.entry)]
            if "What it adds" in heads:
                for row in next(table.findall(nodes.tbody)).findall(nodes.row):
                    cells = list(row.findall(nodes.entry))
                    if cells[0].astext().endswith(self.name):
                        return _marked(cells[heads.index("What it adds")])
        raise LookupError(f"system-diagram: {_VARIANT_KEYS} does not say what {self.name} adds")

    def component(self, name: str) -> str:
        """The class of the object an argument takes (HTML), or that the argument may be left out."""
        from tmhp import subsystems

        kind = str(inspect.signature(self.cls).parameters[name].annotation).partition(" ")[0].strip("'")
        return f"<code>{kind}</code>" if hasattr(subsystems, kind) else "optional"

    def passed(self, method: str, name: str) -> Name | None:
        """An argument of a method."""
        text = described_arguments(inspect.getdoc(getattr(self.base, method)) or "").get(name)
        if text is None:
            return None
        unit = re.search(r"\[([^\]]+)\]", text)
        place = self.env.get_domain("py").objects[f"tmhp.{self.base.__name__}.{method}"]
        meaning = phrase(re.sub(r" \[[^\]]+\]", "", text))
        return Name(name, unit[1] if unit else "", meaning, place.docname, place.node_id)

    def result(self, key: str) -> Name | None:
        """A result key, if a row of this model has it."""
        scope, text = _result_keys(self.env).get(key, ("", ""))
        if not re.search(rf"\b(all|variant|{self.family})\b", scope):
            return None
        return self._found(key, unit_of(key), text, "result-key", key)

    def _found(self, name: str, unit: str, text: str, kind: str, target: str) -> Name:
        place = self.env.get_domain("std").objects.get((kind, target))
        if place is None:
            raise LookupError(f"system-diagram: {target} has no entry in the documentation")
        return Name(name, unit, phrase(text), *place)


# ------------------------------------------------------------------------------------------------------- the drawing


def _values(example: dict[str, Any]) -> dict[str, str]:
    """What stands beside each label of the drawing, by its argument or key."""
    if example["variant"]:
        # A variant is shown over a day: its flows are energies.
        return {key: quantity(value, "kWh") for key, value in example["results"].items() if value is not None}
    values = {name: quantity(value, _given_unit(name), result=False) for name, value in example["given"].items()}
    values |= {
        key: quantity(value, unit_of(key))
        for key, value in example["results"].items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    }
    # What the call gives is not written a second time as a result.
    if "Q_ref_tank" in values:
        values.pop("Q_ref_tank [W]", None)
    if "T_source" in values:
        values.pop("T_bhe_f_out [°C]", None)
    return values


def _given_unit(name: str) -> str:
    return "W" if name.startswith("Q_") else "°C"


def _plate(label: str) -> str:
    """A tinted plate behind an input's name and value, both centred at the label's place."""
    x, y = (float(value) for value in re.search(r'<text class="sd-key" x="([-\d.]+)" y="([-\d.]+)"', label).groups())  # type: ignore[union-attr]
    key, value = (html.unescape(text) for text in re.findall(r">([^<>]+)</text>", label))
    width = max(len(key) * _KEY_WIDTH, len(value) * _VALUE_WIDTH) + 18
    plate = f'<rect class="sd-plate" x="{x - width / 2:.1f}" y="{y - 17:.1f}" width="{width:.1f}" height="44" rx="7"/>'
    return re.sub(r"(<g [^>]*>)", rf"\1{plate}", label, count=1)


def draw(example: dict[str, Any], prefix: str) -> tuple[str, str]:
    """The drawing with the example's values, and the drawing as it is stored.

    ``prefix`` keeps the names of its gradients apart from those of the other drawings on the page.
    """
    stored = (DRAWINGS / f"{_drawing(example)}.svg").read_text(encoding="utf-8")
    values = _values(example)

    def fill(match: re.Match[str]) -> str:
        label = match[0]
        key = html.unescape(re.search(r'data-key="([^"]+)"', label)[1])  # type: ignore[index]
        if key not in values:
            return ""
        label = label.replace("></text>", f">{html.escape(values[key])}</text>")
        return _plate(label) if "sd-given" in label else label

    # The group of all labels has the class sd-labels, one label the class sd-label.
    filled = re.sub(r'<g class="sd-label(?!s).*?</g>', fill, stored, flags=re.S)
    parts = ", ".join(name.lower() for _, name in drawn_parts(stored))
    filled = re.sub(r'aria-label="([^"]*)"', lambda m: f'aria-label="{m[1]}: {parts}"', filled, count=1)
    return re.sub(r'(id="|url\(#)sd-', rf"\g<1>{prefix}-", filled), stored


# -------------------------------------------------------------------------------------------------------- the panels


def _prose(text: str) -> str:
    """Plain text with double-backquoted literals as HTML."""
    return re.sub(r"``([^`]+)``", r"<code>\1</code>", html.escape(text, quote=False))


@dataclass(frozen=True)
class Row:
    """A line of a panel: a name, its value in the example (HTML) and whether that is a value or a remark."""

    name: Name
    value: str
    remark: bool = False


def _shown(value: Any, unit: str, *, result: bool, energy: bool = False) -> str:
    if value is None or isinstance(value, (bool, str)):
        return f"<code>{html.escape(json.dumps(value) if isinstance(value, str) else str(value), quote=False)}</code>"
    return html.escape(quantity(value, "kWh" if energy else unit, result=result))


def _groups(model: Model, example: dict[str, Any], part: str) -> Iterator[tuple[str, list[Row]]]:
    """The panel of a part: what its rows are passed to, or "" for results, and the rows."""
    entry = panel_of(part, heating=example["heating"], variant=example["variant"])
    variant = bool(example["variant"])
    if not variant or part in ("machine", "collector", "array", "battery", "inverter"):
        # The page of a variant explains what it adds; its base model's page explains the rest.
        rows = []
        for name in entry.sets:
            if (not variant or name in model.own) and (found := model.argument(name)):
                if name in example["arguments"]:
                    rows.append(Row(found, _shown(example["arguments"][name], found.unit, result=False)))
                else:
                    rows.append(Row(found, model.component(name), True))
        yield model.name, rows
        steady, dynamic = [], []
        for name in entry.passes:
            if name in example["given"]:
                found = model.passed("analyze_steady", name)
                steady.append(Row(found, _shown(example["given"][name], found.unit, result=False)))  # type: ignore[union-attr,arg-type]
            elif found := model.passed("analyze_steady", name):
                steady.append(Row(found, "optional", True))
            elif found := model.passed("analyze_dynamic", name):
                dynamic.append(Row(found, f"{html.escape(found.unit)}{' per step' * name.endswith('_schedule')}", True))
        yield "analyze_steady", steady
        yield "analyze_dynamic", dynamic
    rows = []
    for key in entry.reads:
        if key in example["results"]:
            found = model.result(key)
            if found is None:
                raise LookupError(f"system-diagram: {model.family} is not among the models of {key} in {_KEYS}")
            rows.append(Row(found, _shown(example["results"][key], found.unit, result=True, energy=variant)))
        elif not variant and (found := model.result(key)):
            rows.append(Row(found, "over time", True))
    yield "", rows


class _Page:
    """Writes the figure for one page of the documentation."""

    def __init__(self, writer: Any, node: system_diagram) -> None:
        self.builder = writer.builder
        self.page = writer.builder.current_docname
        self.node = node
        self.serial = node["serial"]

    def address(self, page: str, anchor: str = "", query: str = "") -> str:
        uri = self.builder.get_relative_uri(self.page, page) if page != self.page else ""
        return html.escape(f"{uri}{f'?{query}' if query else ''}{f'#{anchor}' if anchor else ''}")

    def rows(self, rows: list[Row]) -> str:
        lines = (
            f'<div><dt><a href="{self.address(row.name.page, row.name.anchor)}"><code>{html.escape(row.name.text)}'
            f'</code></a></dt><dd class="sd-amount{" sd-remark" * row.remark}">{row.value}</dd>'
            f'<dd class="sd-meaning">{_prose(row.name.meaning)}</dd></div>'
            for row in rows
        )
        return f"<dl>{''.join(lines)}</dl>"

    def panel(self, model: Model, example: dict[str, Any], view: str, part: str, name: str, mark: str) -> str:
        """A part's panel; ``mark`` is the number and the name in its summary, with the values of its labels."""
        columns: dict[str, list[str]] = {"in": [], "out": []}
        for taker, rows in _groups(model, example, part):
            if rows and taker:
                target = taker if taker == model.name else f"{model.base.__name__}.{taker}"
                place = self.builder.env.get_domain("py").objects[f"tmhp.{target}"]
                link = f'<a href="{self.address(place.docname, place.node_id)}"><code>{taker}</code></a>'
                columns["in"].append(f'<p class="sd-from">Pass to {link}</p>{self.rows(rows)}')
            elif rows:
                columns["out"].append(f'<p class="sd-from">Read from the result</p>{self.rows(rows)}')
        if columns["out"] and not example["variant"]:
            query = f"model={model.family}{f'&part={part}' if part != 'machine' else ''}"
            label = "All keys of the result" if part == "machine" else f"All keys of the {name[0].lower()}{name[1:]}"
            columns["out"].append(f'<p class="sd-more"><a href="{self.address(_KEYS, query=query)}">{label}</a></p>')
        entry = panel_of(part, heating=example["heating"], variant=example["variant"])
        what = _prose(entry.what or model.added())
        body = "".join(f'<div class="sd-{side}">{"".join(blocks)}</div>' for side, blocks in columns.items() if blocks)
        return (
            f'<details class="sd-panel" data-part="{part}" id="{view}-{part}"{" open" * (part == "machine")}>'
            f'<summary>{mark}</summary><div class="sd-sheet"><p class="sd-what">{what}</p>'
            f'<div class="sd-columns">{body}</div></div></details>'
        )

    def view(self, index: int, example: dict[str, Any], options: list[str]) -> str:
        """One example: its drawing, the choice of a part and the panels, or the list of a drawing without panels."""
        view = f"sd{self.serial}-{index}"
        drawing, stored = draw(example, view)
        values = _values(example)
        parts = [("machine", "Whole machine"), *drawn_parts(stored)]
        marks = {}
        for order, (part, name) in enumerate(parts):
            brief = " ".join(
                f"<span{' class="sd-input"' * (key in example['given'])}><code>{html.escape(key.partition(' [')[0])}"
                f"</code> {html.escape(values[key])}</span>"
                for of, key in drawn_labels(stored)
                if of == part and key in values
            )
            badge = f'<span class="sd-number">{order}</span>' if order else ""
            marks[part] = f'{badge}<span class="sd-title">{name}</span><span class="sd-brief">{brief}</span>'
        if self.node["static"]:
            under = f'<ul class="sd-legend">{"".join(f"<li>{mark}</li>" for mark in marks.values())}</ul>'
        else:
            model = Model(self.builder.env, example["class"])
            chosen = "".join(
                f'<label><input type="radio" name="{view}" value="{part}" aria-controls="{view}-{part}"'
                f"{' checked' * (part == 'machine')}><span>{name}</span></label>"
                for part, name in parts
            )
            panels = "".join(self.panel(model, example, view, part, name, marks[part]) for part, name in parts)
            under = (
                f'<fieldset class="sd-parts"><legend>Part</legend><div>{chosen}</div></fieldset>'
                f'<div class="sd-panels">{panels}</div>'
            )
        data = html.escape(json.dumps(options, ensure_ascii=False))
        return f'<div class="sd-view" data-options="{data}"><div class="sd-frame">{drawing}</div>{under}</div>'

    def figure(self) -> str:
        """The views, and a row of options for everything that differs between them."""
        examples = self.node["views"]
        rows, options = [], [[] for _ in examples]
        for key, (title, names) in _CHOICES.items():
            of = [
                _FAMILIES[Model(self.builder.env, example["class"]).base.__name__] if key == "class" else example[key]
                for example in examples
            ]
            if len(set(of)) < 2:
                continue
            for mine, value in zip(options, of, strict=True):
                mine.append(names.get(value, value))
            offered = [name for value, name in names.items() if value in of] or list(dict.fromkeys(of))
            labels = "".join(
                f'<label><input type="radio" name="sd{self.serial}-{key}" value="{html.escape(name)}"'
                f"{' checked' * (name == options[0][-1])}><span>{html.escape(name)}</span></label>"
                for name in offered
            )
            many = " sd-many" * (len(offered) > 3)
            rows.append(f'<fieldset class="sd-choice{many}"><legend>{title}</legend><div>{labels}</div></fieldset>')
        controls = f'<div class="sd-choices">{"".join(rows)}</div>' if rows else ""
        return controls + "".join(self.view(i, *pair) for i, pair in enumerate(zip(examples, options, strict=True)))


def _visit(self: Any, node: system_diagram) -> None:
    kind = "system-diagram sd-static" if node["static"] else "system-diagram"
    self.body.append(self.starttag(node, "figure", "", CLASS=kind))
    if node["static"]:
        self.body.append(_Page(self, node).figure())
    self.body.append("<figcaption>" if node.children else "")


def _depart(self: Any, node: system_diagram) -> None:
    self.body.append("</figcaption>" if node.children else "")
    if not node["static"]:
        # What a reader can do with the figure stands before it, not under its panels.
        self.body.append(_Page(self, node).figure())
    self.body.append("</figure>\n")


def _describe(self: Any, node: system_diagram) -> None:
    """Other formats name the machines and their parts."""
    for example in node["views"]:
        stored = (DRAWINGS / f"{_drawing(example)}.svg").read_text(encoding="utf-8")
        text = re.search(r'aria-label="([^"]*)"', stored)[1]  # type: ignore[index]
        text += f": {', '.join(name.lower() for _, name in drawn_parts(stored))}."
        self.add_text(text) if hasattr(self, "add_text") else self.body.append(text)


def _load_assets(app: Sphinx, _page: str, _template: str, _context: dict[str, Any], doctree: nodes.document) -> None:
    found = list(doctree.findall(system_diagram)) if doctree else []
    if found:
        app.add_css_file("css/system-diagram.css", priority=822)
    if any(not node["static"] or len(node["views"]) > 1 for node in found):
        app.add_js_file("js/widgets/system-diagram.js", loading_method="defer")


def setup(app: Sphinx) -> dict[str, Any]:
    plain = (_describe, lambda self, node: None)
    app.add_node(system_diagram, html=(_visit, _depart), text=plain, latex=plain, man=plain, texinfo=plain)
    app.add_directive("system-diagram", SystemDiagram)
    app.connect("html-page-context", _load_assets)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
