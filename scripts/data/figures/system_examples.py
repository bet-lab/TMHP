"""The example behind every machine drawing: what its page passes, what comes back, and how the machine is built.

The steady examples are the calls the pages print. A solar or battery variant has nothing to show at one operating
point, so its values are the energies of the day ``models/solar-and-battery`` runs, in kWh. Only the names a drawing
or its panels show are kept.

No page fetches this file: the ``system-diagram`` directive reads it when the documentation is built.
"""

from __future__ import annotations

import ast
import contextlib
import inspect
import io
import math
import sys
from typing import Any

import tmhp
from scripts.data._common import DOCS_DIR, page_code, run_page
from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem, SolarThermalCollector

sys.path.insert(0, str(DOCS_DIR / "_ext"))
from system_parts import (  # noqa: E402 - the parts are a module of the documentation, not of the library
    DRAWINGS,
    PARTS,
    drawing_name,
    drawn_labels,
)

#: The page and the names of its examples; a page with one ``analyze_steady`` call gives its model's name.
MODEL_PAGES = {f"models/{name}.rst": name for name in ("ashp", "ashpb", "gshp", "gshpb", "wshpb")}
FIRST_POINT = "getting-started/first-point.inc"
CHOICES = "models/index.rst"
VARIANT_PAGE = "models/solar-and-battery.rst"
PAGES = (*MODEL_PAGES, FIRST_POINT, CHOICES, VARIANT_PAGE)
INPUTS = ("docs/drawings/src/layout.js", "docs/source/_ext/system_parts.py")

SOURCES = {"A": "air", "G": "ground", "W": "water"}
COOLING = {"Q_r_iu": 3_000, "T0": 35, "T_a_room": 27}
VARIANTS = (
    "ASHPB_STC_tank",
    "ASHPB_STC_preheat",
    "ASHPB_PV_ESS",
    "GSHPB_STC_tank",
    "GSHPB_STC_preheat",
    "GSHPB_STC_ground",
    "GSHPB_STC_routed",
    "GSHPB_PV_ESS",
)
_SHOWN = {name for part in PARTS.values() for name in (*part.sets, *part.reads)}
#: At one operating point the tank is held: it loses nothing and nobody draws from it. A run over time tells these.
_HELD = ("Q_tank_loss [W]", "dV_mix_w_out [m3/s]")


def plain(value: Any) -> Any:
    """``value`` as JSON holds it: four significant digits, and None for what is no number."""
    if value is None or isinstance(value, (bool, str)):
        return value
    number = float(value)
    return float(f"{number:.4g}") if math.isfinite(number) else None


def built(machine: Any) -> dict[str, Any]:
    """The shown constructor arguments by name: what the machine keeps under the name, else the default."""
    arguments: dict[str, Any] = {}
    for owner in type(machine).__mro__:
        if "__init__" not in vars(owner):
            continue
        for name, parameter in inspect.signature(vars(owner)["__init__"]).parameters.items():
            value = getattr(machine, name, parameter.default)
            if name in _SHOWN and name not in arguments and isinstance(value, (bool, int, float, str)):
                arguments[name] = plain(value)
    return arguments


def example(machine: Any, given: dict[str, Any], results: dict[str, Any], variant: str = "") -> dict[str, Any]:
    """An entry of the file; the class says the source and the demand, the sign of the load the mode."""
    name = type(machine).__name__
    source = SOURCES[name[0]]
    demand = "tank" if "Boiler" in name or name.startswith(("ASHPB", "GSHPB")) else "room"
    heating = given.get("Q_r_iu", -1) < 0
    drawing = DRAWINGS / f"{drawing_name(source=source, demand=demand, heating=heating, variant=variant)}.svg"
    shown = _SHOWN | {key for _, key in drawn_labels(drawing.read_text(encoding="utf-8"))}
    if not variant:
        shown -= set(_HELD)
    return {
        "class": name,
        "source": source,
        "demand": demand,
        "heating": heating,
        "variant": variant,
        "given": given,
        "results": {
            key: plain(value)
            for key, value in results.items()
            if key in shown and (value is None or isinstance(value, (bool, int, float, str)))
        },
        "arguments": built(machine),
    }


def steady(block: str) -> tuple[Any, dict[str, Any], dict[str, Any]]:
    """The machine of a code block that calls ``analyze_steady`` once, what the call gives it and what comes back."""
    calls = [
        node
        for node in ast.walk(ast.parse(block))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "analyze_steady"
        and isinstance(node.func.value, ast.Name)
    ]
    if len(calls) != 1:
        raise ValueError(f"{len(calls)} calls of analyze_steady in a block; a drawing shows one:\n{block}")
    names: dict[str, Any] = {}
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(block, "<page>", "exec"), names)
    given = {str(word.arg): ast.literal_eval(word.value) for word in calls[0].keywords}
    return names[calls[0].func.value.id], given, names["result"]  # type: ignore[attr-defined]


def day(name: str, schedule: dict[str, Any]) -> dict[str, Any]:
    """A variant with its default component, and what flowed through it over the page's day in kWh."""
    start, variant = "2026-03-20", name.partition("_")[2]
    component: dict[str, Any] = (
        {"pv": PhotovoltaicSystem(start_time=start), "ess": EnergyStorageSystem()}
        if variant == "PV_ESS"
        else {"stc": SolarThermalCollector(start_time=start)}
    )
    machine = getattr(tmhp, name)(**component)
    rows = machine.analyze_dynamic(**schedule)
    flows = {
        key: float(rows[key].astype(float).sum()) * schedule["dt_s"] / 3.6e6
        for key in rows.columns
        if key.startswith(("Q_", "E_")) and key.endswith("[W]")
    }
    return example(machine, {}, flows, variant)


def build() -> dict[str, Any]:
    examples: dict[str, Any] = {}
    for page, name in MODEL_PAGES.items():
        (block,) = (block for block in page_code(page) if "analyze_steady" in block)
        machine, given, result = steady(block)
        examples[name] = example(machine, given, result)
        if examples[name]["demand"] == "room":
            examples[f"{name}-cooling"] = example(machine, COOLING, machine.analyze_steady(**COOLING))
    examples["first-point"] = example(*steady(page_code(FIRST_POINT)[0]))
    for block in page_code(CHOICES):
        chosen = example(*steady(block))
        load = "dhw" if chosen["demand"] == "tank" else "heating" if chosen["heating"] else "cooling"
        examples[f"{chosen['source']}-{load}"] = chosen
    schedule = run_page(VARIANT_PAGE, "day = dict(")["day"]
    for name in VARIANTS:
        examples[name.lower().replace("_", "-")] = day(name, schedule)
    return examples
