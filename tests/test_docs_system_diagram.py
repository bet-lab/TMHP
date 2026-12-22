"""The machine drawings of the documentation, their panels and the library say the same.

``docs/drawings`` holds the components the drawings are made of, ``docs/source/_machines`` the drawings themselves.
``docs/source/_ext/system_parts.py`` lists what sets and reports each part, and the ``system-diagram`` directive
fills in the numbers of ``system-examples.json``. Neither Node nor Sphinx is needed here: the browser check
(``scripts/check_docs_ui.py``) looks at the result.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import re
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Any

import pytest

import tmhp
from tmhp._constructor_docs import parse_groups

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs/source"
KIT = ROOT / "docs/drawings"
sys.path.insert(0, str(DOCS / "_ext"))

import system_parts  # noqa: E402 - a module of the documentation, not of the library

DRAWINGS = {path.stem: path.read_text(encoding="utf-8") for path in sorted(system_parts.DRAWINGS.glob("*.svg"))}
EXAMPLES: dict[str, Any] = json.loads((DOCS / "_static/data/figures/system-examples.json").read_text(encoding="utf-8"))
EXAMPLES.pop("inputs")
BASES = (
    tmhp.AirSourceHeatPump,
    tmhp.AirSourceHeatPumpBoiler,
    tmhp.GroundSourceHeatPump,
    tmhp.GroundSourceHeatPumpBoiler,
    tmhp.WaterSourceHeatPumpBoiler,
)
FAMILIES = {"ASHP": ("air", "room"), "GSHP": ("ground", "room")} | {
    "ASHPB": ("air", "tank"),
    "GSHPB": ("ground", "tank"),
    "WSHPB": ("water", "tank"),
}


def _drawing(example: dict[str, Any]) -> str:
    return system_parts.drawing_name(**{key: example[key] for key in ("source", "demand", "heating", "variant")})


def _classes(markup: str) -> set[str]:
    return {name for names in re.findall(r'class="([^"]*)"', markup) for name in names.split()}


def _keys(family: str) -> set[str]:
    """The result keys the documentation gives a family."""
    keys: set[str] = set()
    for table in (DOCS / "results/result-keys.rst").read_text(encoding="utf-8").split(".. list-table::")[1:]:
        header, *rows = table.split("    * - ")
        for row in rows[1:]:
            if ":class: state-index" in header:
                keys.update(re.findall(r"``([^`]+)``", row.split("\n\n")[0]))
            elif ":class: key-index" in header:
                names, where, _ = row.split("\n      - ", 2)
                if re.search(rf"\b(all|{family})\b", where):
                    keys.update(re.findall(r"``([^`]+)``", names))
    return keys


# ------------------------------------------------------------------------------------------------------ the drawings


def test_the_drawings_are_what_the_components_give() -> None:
    """``npm run build`` in docs/drawings writes the digest of its sources into every drawing."""
    files = [path for path in (KIT / "src").rglob("*") if path.suffix in (".js", ".svelte")]
    digest = hashlib.sha256()
    for name in sorted([*(path.relative_to(KIT).as_posix() for path in files), "package-lock.json"]):
        digest.update(f"{name}\0".encode() + (KIT / name).read_bytes())
    sources = {name: re.search(r'data-sources="([^"]*)"', markup)[1] for name, markup in DRAWINGS.items()}  # type: ignore[index]
    assert sources == dict.fromkeys(DRAWINGS, digest.hexdigest()[:16]), "run npm run build in docs/drawings"


@pytest.mark.parametrize("name", DRAWINGS)
def test_a_drawing_takes_its_colours_from_the_page_and_its_numbers_from_the_example(name: str) -> None:
    markup = DRAWINGS[name]
    root = ElementTree.fromstring(markup)
    assert root.get("role") == "img" and root.get("aria-label")
    assert not re.search(r'style="|(?:fill|stroke|color|font-\w+)="(?!none|url\()|#[0-9a-f]{3,8}\b', markup)
    values = [text for text in root.iter() if text.get("class") == "sd-value"]
    assert values and not any(text.text for text in values)
    # Every class has a rule, except those that only carry a gradient's name.
    rules = set(re.findall(r"\.(sd-[\w-]+)", (DOCS / "_static/css/system-diagram.css").read_text(encoding="utf-8")))
    assert _classes(markup) - {"sd-drawing", "sd-part"} <= rules


@pytest.mark.parametrize("name", DRAWINGS)
def test_every_part_of_a_drawing_has_a_panel_and_every_label_belongs_to_the_part_it_describes(name: str) -> None:
    markup = DRAWINGS[name]
    parts = dict(system_parts.drawn_parts(markup))
    assert parts and set(parts) <= set(system_parts.PARTS)
    assert set(re.findall(r'data-part="([^"]+)"', markup)) >= set(parts)
    cooling = name.endswith("-cooling")
    source, demand = FAMILIES[name.split("-")[0].upper()]
    for part, key in system_parts.drawn_labels(markup):
        assert part in {*parts, "machine"}, key
        if key in system_parts.ARGUMENT_PARTS:
            assert system_parts.ARGUMENT_PARTS[key] == part, key
        else:
            assert system_parts.part_of_result(key, source=source, demand=demand, heating=not cooling) == part, key


# --------------------------------------------------------------------------------------------------------- the panels


def _documented(cls: type) -> tuple[set[str], set[str]]:
    """The documented arguments of the constructor, and of the two methods."""
    _, groups = parse_groups(inspect.getdoc(cls.__init__) or "")  # type: ignore[misc]
    built = {entry.name for group in groups for entry in group.entries}
    built |= set(system_parts.described_arguments(inspect.getdoc(cls) or ""))
    methods = (getattr(cls, name) for name in ("analyze_steady", "analyze_dynamic"))
    passed = {name for method in methods for name in system_parts.described_arguments(inspect.getdoc(method) or "")}
    return built, passed


def test_every_name_of_a_panel_is_documented_in_the_library() -> None:
    models = [*BASES, *(getattr(tmhp, example["class"]) for example in EXAMPLES.values() if example["variant"])]
    documented = [_documented(cls) for cls in models]
    built, passed = (set().union(*names) for names in zip(*documented, strict=True))
    keys = set().union(*(_keys(family) for family in FAMILIES))
    keys |= {key for example in EXAMPLES.values() if example["variant"] for key in example["results"]}
    for name, part in system_parts.PARTS.items():
        assert set(part.sets) <= built, name
        assert set(part.passes) <= passed, name
        assert set(part.reads) <= keys, name


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("heating", [True, False], ids=["heating", "cooling"])
def test_every_result_key_belongs_to_a_part_the_machine_has(family: str, heating: bool) -> None:
    source, demand = FAMILIES[family]
    if demand == "tank" and not heating:
        pytest.skip("a boiler heats only")
    name = system_parts.drawing_name(source=source, demand=demand, heating=heating, variant="")
    parts = {"machine", *dict(system_parts.drawn_parts(DRAWINGS[name]))}
    found = {
        key: system_parts.part_of_result(key, source=source, demand=demand, heating=heating) for key in _keys(family)
    }
    assert {key: part for key, part in found.items() if part not in parts} == {}
    assert set(found.values()) >= parts - {"room"}, "a part without a result key"


@pytest.mark.parametrize("name", EXAMPLES)
def test_an_example_has_a_drawing_and_a_value_for_its_inputs(name: str) -> None:
    example = EXAMPLES[name]
    drawn = {key for _, key in system_parts.drawn_labels(DRAWINGS[_drawing(example)])}
    # The ground machines take T0 as the dead state, which no part of the drawing stands for.
    assert set(example["given"]) <= drawn | set(system_parts.PARTS["machine"].passes)
    blank = drawn - set(example["results"]) - set(system_parts.ARGUMENT_PARTS)
    if example["variant"]:
        # Over a day the drawing shows energies: no temperature and no COP.
        assert not {key for key in blank if key.endswith("[W]")}
    else:
        assert not blank
        assert example["results"]["failure_reason"] == "none" and example["results"]["capacity_clamped"] is None


@pytest.mark.parametrize("name", [name for name, example in EXAMPLES.items() if not example["variant"]])
def test_the_flows_on_a_drawing_balance(name: str) -> None:
    """What enters the refrigerant leaves it: the numbers a reader can add up do add up."""
    example, results = EXAMPLES[name], EXAMPLES[name]["results"]
    aids = sum(results.get(key, 0) for key in ("E_ou_fan [W]", "E_iu_fan [W]", "E_pmp [W]"))
    assert results["E_cmp [W]"] + aids == pytest.approx(results["E_tot [W]"], rel=1e-3)
    if results.get("defrost_fraction [-]"):
        return  # A frosting row holds means over the frost cycle; the heat that melts the frost is not on the drawing.
    near = results[{"air": "Q_ref_ou [W]", "ground": "Q_ref_ground [W]", "water": "Q_ref_water [W]"}[example["source"]]]
    far = results["Q_ref_tank [W]" if example["demand"] == "tank" else "Q_ref_iu [W]"]
    taken, given = (near, far) if example["heating"] else (far, near)
    assert taken + results["E_cmp [W]"] == pytest.approx(given + results["Q_cmp_loss [W]"], rel=1e-3)


def test_every_diagram_of_a_page_names_examples() -> None:
    for page in DOCS.rglob("*.rst"):
        for names in re.findall(r"^ *\.\. system-diagram:: (.+)$", page.read_text(encoding="utf-8"), re.MULTILINE):
            assert set(names.split()) <= set(EXAMPLES), page


# ----------------------------------------------------------------------------------------------- numbers and phrases


@pytest.mark.parametrize(
    ("value", "unit", "result", "text"),
    [
        (2653.46, "W", True, "2,653 W"),
        (8_000, "W", False, "8,000 W"),
        (6.5, "°C", True, "6.5 °C"),
        (55.0, "°C", False, "55 °C"),
        (-0.04, "°C", True, "0.0 °C"),
        (-3_000, "W", False, "−3,000 W"),
        (2.954, "-", True, "2.95"),
        (8.434e-05, "m³/rev", False, "8.434 × 10⁻⁵ m³/rev"),
        (0.1588, "mK/W", True, "0.159 m·K/W"),
        (1.063, "m3/s", True, "1.06 m³/s"),
        (0, "kWh", True, "0.00 kWh"),
    ],
)
def test_a_quantity_is_written_the_way_the_pages_write_it(value: float, unit: str, result: bool, text: str) -> None:
    assert system_parts.quantity(value, unit, result=result) == text


@pytest.mark.parametrize(
    ("text", "first"),
    [
        ("System COP. Boilers: ``Q_ref_tank / E_tot``.", "System COP"),
        ("Method of J. Ossorio, fitted here; see below.", "Method of J. Ossorio, fitted here"),
        (
            "Highest speed (``120 rev/s`` by default), which the search holds although the drive could turn it faster.",
            "Highest speed",
        ),
        ("Fraction ``a; b`` of the step.", "Fraction ``a; b`` of the step"),
        ("Speed", "Speed"),
    ],
)
def test_a_phrase_is_the_first_statement_of_a_description(text: str, first: str) -> None:
    assert system_parts.phrase(text) == first
