"""The operating-limits page quotes the default machines and the committed results: keep those figures current.

``docs/source/results/operating-limits.rst`` gives the speed ceiling's rule with the rated speeds of the
default machines, the tank cut-outs the thermostat band is capped at, and an
operating point held by the pressure-ratio ceiling;
``docs/source/concepts/shared/discharge-limit.rst`` gives a few more points held by
that ceiling or by the discharge-temperature control. Each figure is read off
the page that gives it (the ``page``, ``charging``, ``compressor`` and ``discharge``
fixtures) and compared with what the model (or ``validation/results``) gives:
a quoted figure passes if it is a rounding of the value
(:mod:`tests._docs_figures`). ``docs/source/concepts/shared/fans.rst`` and the flow inputs of ``ground-flow.rst`` give the
inputs of the fans and of the ground loop. The operating-limits page also opens with the operating map
(``tests/test_docs_operating_map.py``) and a table of every ``capacity_binding`` value, which
must list exactly the values of :data:`tmhp.operating_limits.LIMITS`, and
with what the request, the delivered heat and the binding mean on the rows
that differ: a sensible-basis request, the discharge limit without the
suction control, and an off row at the speed floor. Under reduced-duty
charging, ``docs/source/concepts/shared/condensing-limit-charging.rst``
measures the charge itself -- the straight line under frost
against ``analyze_steady``, a charge on the limit at three step
sizes, the tank-loss table against a fine-step integral, where the charge
ends and where it gets to the boiling point, the stop with and without a minimum rest, the cycle at the stop, a
draw larger than the duty there, a tank that cools to the stop, and what the
stretch's cycles deliver -- and those runs are repeated here. It also lists
measured withheld cases and tables the verdict per whole
degree of the source; those runs are repeated here (the tables at the degrees
on both sides of each edge), with what qualifying adds over ``"stop"``.

A sentence is read whole (:func:`_in_sentence`), and a list item, a table
cell or a paragraph that carries measured figures is matched whole
(:func:`_whole`): a word changed anywhere in it fails the test. The names a
sentence gives (result keys, constructor inputs) are compared with the names
the code uses, not looked up by what the page says, and a bound the page
states is compared with a bound fixed here.
"""

from __future__ import annotations

import contextlib
import functools
import inspect
import io
import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import tmhp
from tests._docs_figures import NUMBER, decimals, value
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tmhp._operating_stop import STOP_REASON_OF_LIMIT
from tmhp.compressor_efficiency import InvalidCompressorEfficiency, check_efficiencies
from tmhp.compressor_envelope import (
    _REDUCTION_LADDER,
    BINDING_COMPRESSOR,
    BINDING_DISCHARGE,
    BINDING_PRESSURE_RATIO,
    RPS_MAX_ABSOLUTE,
    condensing_tank_cutout,
    condensing_tank_reach,
    default_rps_max,
)
from tmhp.dynamic_context import DUTY_MATCH_RTOL
from tmhp.operating_limits import LIMITS

ROOT = Path(__file__).resolve().parents[1]
PAGE_PATH = ROOT / "docs" / "source" / "results" / "operating-limits.rst"
#: The charging study and the compressor theory that left the operating-limits page.
CHARGING_PATH = ROOT / "docs" / "source" / "concepts" / "shared" / "condensing-limit-charging.rst"
COMPRESSOR_PATH = ROOT / "docs" / "source" / "concepts" / "shared" / "compressor.rst"
#: The control of the discharge temperature and the searches for a smaller duty.
DISCHARGE_PATH = ROOT / "docs" / "source" / "concepts" / "shared" / "discharge-limit.rst"
#: The inputs of the fans and of the ground loop, which have pages of their own.
FANS_PATH = ROOT / "docs" / "source" / "concepts" / "shared" / "fans.rst"
GROUND_FLOW_PATH = ROOT / "docs" / "source" / "concepts" / "shared" / "ground-flow.rst"
RESULTS = ROOT / "validation" / "results"
_N = NUMBER
_KEY = r"``([^`]+)``"


def unfolded(page: str) -> str:
    """The page with every fold (``.. dropdown::``) replaced by what it holds, so that a check reads either alike."""
    lines: list[str] = []
    inside = False
    for text in page.splitlines():
        if text.startswith(".. dropdown::"):
            inside = True
        elif inside and text and not text.startswith(" "):
            inside = False
        if text.startswith(".. dropdown::") or (inside and text.startswith("   :")):
            continue
        lines.append(text.removeprefix("   ") if inside else text)
    return "\n".join(lines) + "\n"


@pytest.fixture(scope="module")
def page() -> str:
    """The operating-limits page."""
    return PAGE_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def charging() -> str:
    """The page of reduced-duty charging at the condensing limit."""
    return unfolded(CHARGING_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def compressor() -> str:
    """The compressor page: sizing, the reference state and the efficiency maps."""
    return COMPRESSOR_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def discharge() -> str:
    """The discharge-limit page: the discharge-temperature control and the duty searches."""
    return DISCHARGE_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def fans() -> str:
    """The page of the fans: their airflow limits, the constant-speed case and the power curve."""
    return FANS_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def ground_flow() -> str:
    """The page of the ground-loop flow, with its inputs."""
    return GROUND_FLOW_PATH.read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _build(cls, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return cls(**kwargs)


def _steady(model, **point) -> dict:
    with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("ignore")
        return model.analyze_steady(return_dict=True, **point)


# ---------------------------------------------------------------------------
# Reading the page
# ---------------------------------------------------------------------------


def _in_sentence(text: str, pattern: str) -> tuple[str, ...]:
    """The groups of ``pattern``, which has to be one whole sentence of the text, found once.

    The match starts where a sentence starts (the start of the text, after a
    full stop, or after a list or table mark) and ends with the sentence's
    full stop, so no clause of the sentence is left unread.
    """
    assert pattern.endswith(r"\."), pattern
    anchored = rf"(?:^|(?<=\. )|(?<=[^-]- )|(?<= \* )){pattern}(?= |$)"
    found = [match for block in _blocks(text) for match in re.findall(anchored, _flat(block).strip())]
    assert len(found) == 1, f"{len(found)} sentences match {pattern!r}"
    return found[0] if isinstance(found[0], tuple) else (found[0],)


def _whole(text: str, pattern: str) -> tuple[str, ...]:
    """The groups of ``pattern``, which has to match the whole of the (flattened) text."""
    text = _flat(text).strip()
    found = re.fullmatch(pattern, text)
    assert found, f"the text is not the one this test reads:\n{text}\n-- against --\n{pattern}"
    return found.groups()


def _blocks(page: str) -> list[str]:
    return [block.strip("\n") for block in re.split(r"\n\s*\n", page)]


def _block(page: str, anchor: str) -> str:
    """The paragraph (the text between blank lines) holding ``anchor``; only one may."""
    found = [block for block in _blocks(page) if anchor in _flat(block)]
    assert len(found) == 1, f"{len(found)} paragraphs hold {anchor!r}"
    return found[0]


def _items(block: str) -> list[str]:
    """The items of a top-level ``*`` or ``-`` list, without their marks."""
    assert re.match(r"[*-] ", block), block[:80]
    return re.split(r"(?m)^[*-] ", block)[1:]


def _bullet(page: str, anchor: str) -> str:
    """The item of a top-level list holding ``anchor``; only one may."""
    items = [item for block in _blocks(page) if re.match(r"[*-] ", block) for item in _items(block)]
    found = [item for item in items if anchor in _flat(item)]
    assert len(found) == 1, f"{len(found)} list items hold {anchor!r}"
    return found[0]


def _cells(page: str, marker: str) -> tuple[str, list[list[str]]]:
    """The caption and the rows of the ``list-table`` titled ``marker`` (or the first one after it).

    Each row is the list of its cells, each cell with its continuation lines.
    """
    at = page.index(marker)
    line = page.rfind("\n", 0, at) + 1
    if not page.startswith(".. list-table::", line):
        line = page.index(".. list-table::", at)
    lines = page[line:].splitlines()
    caption = lines[0][len(".. list-table::") :].strip()
    rows: list[list[str]] = []
    for text in lines[1:]:
        stripped = text.strip()
        if stripped.startswith("* - "):
            rows.append([stripped[4:]])
        elif stripped.startswith("- ") and rows:
            rows[-1].append(stripped[2:])
        elif stripped and text.startswith(" ") and rows:
            rows[-1][-1] += " " + stripped
        elif stripped and not text.startswith(" "):
            break  # the text after the table
    assert rows and len({len(row) for row in rows}) == 1, marker
    return caption, rows


def _within(low: str, high: str, number: float, what: str) -> None:
    """``number`` lies in the range ``low`` to ``high`` the page gives, each end read as a rounding."""
    slack_low, slack_high = (0.6 * 10.0 ** -decimals(cell) for cell in (low, high))
    assert value(low) - slack_low <= number <= value(high) + slack_high, (what, low, high, number)


def _runs(cycle: dict) -> bool:
    """The cycle has an operating point."""
    return bool(cycle.get("hp_is_on", False)) and cycle.get("failure_reason", "none") == "none"


def _pressure_ratio(cycle: dict) -> float:
    return cycle["P_ref_cmp_out [Pa]"] / cycle["P_ref_cmp_in [Pa]"]


def _kwh(df, column, dt) -> float:
    return float(df[column].sum() * dt) / 3.6e6


# ---------------------------------------------------------------------------
# Reading capacity_binding
# ---------------------------------------------------------------------------


def test_the_page_opens_with_the_map_and_the_capacity_binding_table(page: str) -> None:
    """The map and the table of its limits come before any detail; the inputs of fans and loops are elsewhere."""
    headings = re.findall(r"^(\S.*)\n-{3,}$", page, flags=re.MULTILINE)
    assert headings[:2] == ["Reading ``capacity_binding``", "Compressor operating envelope"], headings[:3]
    assert page.index(".. chart:: operating-map") < page.index("Reading ``capacity_binding``\n---")


#: The limits an input sets: the input, and the first sentence of the limit's row in the table.
_INPUT_OF_THE_LIMIT = (
    ("discharge_temperature", "T_dis_max", r"The compressor discharge temperature reached ``(\w+)``[.,]"),
    (
        "condensing_temperature",
        "T_cond_max",
        r"The condensing temperature reached ``(\w+)``, the top of the compressor envelope\.",
    ),
    (
        BINDING_PRESSURE_RATIO,
        "PR_cycle_max",
        r"The compressor pressure ratio reached ``(\w+)``, the single-stage limit\.",
    ),
    (BINDING_COMPRESSOR, "rps_max", r"The compressor runs at its speed ceiling ``(\w+)``\."),
)


def _capacity_binding_rows(page: str) -> dict[str, list[str]]:
    _, (header, *rows) = _cells(page, "Reading ``capacity_binding``")
    assert header == ["``capacity_binding``", "The limit it reached", "What to change"]
    found = {}
    for label, *cells in rows:
        anchor, binding = _whole(label, r'\.\. _binding-([\w-]+): ``"(\w+)"``')
        assert anchor == binding.replace("_", "-"), label  # the operating map links the row
        found[binding] = cells
    return found


def test_the_capacity_binding_table_lists_every_binding(page: str) -> None:
    rows = _capacity_binding_rows(page)
    expected = [limit.binding for limit in LIMITS if limit.binding is not None]
    assert sorted(rows) == sorted(expected) and len(rows) == len(expected)
    # The input that sets each envelope limit opens its row, and it is the model's input.
    model = _build(tmhp.AirSourceHeatPumpBoiler)
    for binding, name, first in _INPUT_OF_THE_LIMIT:
        found = re.match(first, _flat(rows[binding][0]))
        assert found and found.group(1) == name and hasattr(model, name), binding


def _models_whose_steady_call_takes(parameter: str) -> set[str]:
    """Public model classes whose ``analyze_steady`` has ``parameter``."""
    return {
        name
        for name in tmhp.__all__
        if inspect.isclass(obj := getattr(tmhp, name))
        and hasattr(obj, "analyze_steady")
        and parameter in inspect.signature(obj.analyze_steady).parameters
    }


def _heating_beyond_the_ceiling(model) -> tuple[float, dict]:
    request = -5.0 * model.hp_capacity
    with contextlib.redirect_stdout(io.StringIO()):
        return request, model.analyze_steady(request, 0.0, 20.0)


def test_the_request_and_the_delivered_duty_are_compared_as_the_page_says(page: str) -> None:
    """``Q_max [W]`` is a magnitude and ``Q_request [W]`` signed; a sensible-basis request is room-side heat."""
    clamped, delivered, requested = _in_sentence(
        page,
        rf"A running result with ``capacity_clamped == \"(\w+)\"`` delivered less than it was asked for: {_KEY} "
        rf"is the duty delivered and {_KEY} the duty requested\.",
    )
    assert (delivered, requested) == ("Q_max [W]", "Q_request [W]")
    magnitude, signed_key, family_a, family_b, compared, signed = _in_sentence(
        page,
        rf"{_KEY} is a magnitude, while {_KEY} keeps the sign of the request, negative for heating in "
        rf"{_KEY} and {_KEY}, so compare {_KEY} with ``abs\(([^`]+)\)``\.",
    )
    assert magnitude == compared == delivered and signed_key == signed == requested
    # The two families are exactly the models asked with a signed heat request (Q_r_iu).
    assert {family_a, family_b} == _models_whose_steady_call_takes("Q_r_iu") and family_a != family_b
    for family in (family_a, family_b):
        model = _build(getattr(tmhp, family))
        request, row = _heating_beyond_the_ceiling(model)
        assert row["capacity_clamped"] == clamped, family
        assert row[requested] == request < 0.0, family  # the request, signed
        assert 0.0 < row[delivered] < abs(request), family  # the delivered duty, a magnitude
        assert row[delivered] == pytest.approx(row["Q_ref_iu [W]"], rel=1e-9), family
        assert row["Q_unmet [W]"] == pytest.approx(abs(row[requested]) - row[delivered], rel=1e-9), family

    sensible_model, basis, request_key_s, coil, signed_s, room, unmet = _in_sentence(
        page,
        rf"One case differs: an {_KEY} asked with ``request_basis=\"(\w+)\"`` takes {_KEY} as the room's net "
        rf"sensible heat, while {_KEY} stays the refrigerant-side heat of the indoor coil\. Compare "
        rf"``abs\(([^`]+)\)`` with {_KEY}, the net sensible heat the room gave up or received; {_KEY} is the "
        r"shortfall on that basis\.",
    )
    assert (basis, room, unmet) == ("sensible", "Q_room_sensible [W]", "Q_unmet [W]")
    # The model named is the only one that takes a request basis.
    assert _models_whose_steady_call_takes("request_basis") == {sensible_model}
    assert request_key_s == signed_s == requested and coil == delivered
    model = _build(getattr(tmhp, sensible_model))
    for sign, outdoor, indoor in ((1.0, 35.0, 27.0), (-1.0, 0.0, 20.0)):  # cooling and heating
        request = sign * 5.0 * model.hp_capacity
        row = model.analyze_steady(request, outdoor, indoor, request_basis=basis, verbose=False)
        assert row["capacity_clamped"] == clamped and row["request_basis"] == basis
        assert row[requested] == request
        assert row[coil] == pytest.approx(row["Q_ref_iu [W]"], rel=1e-9)  # coil heat ...
        assert abs(row[coil] - row[room]) > 1.0  # ... not what the room received
        assert row[unmet] == pytest.approx(abs(row[requested]) - row[room], rel=1e-9)


def test_the_discharge_limit_binds_at_the_set_superheat(page: str) -> None:
    """The suction stays dry by default: the limit binds at the set superheat (#357, #373)."""
    cell = _capacity_binding_rows(page)["discharge_temperature"][0]
    assert "<discharge-control-stages>` holds the limit." in _flat(cell)
    default_superheat = _in_sentence(
        page,
        r"By default the suction gas stays dry, and nothing but the duty is lowered to hold ``T_dis_max``\. The limit is "
        rf"reached at the set superheat ``dT_superheat``, {_N} K \(:ref:`fixed-superheat`\)\.",
    )
    assert _build(tmhp.AirSourceHeatPumpBoiler, ref="R32").dT_superheat == value(*default_superheat)
    # The set superheat, whatever it is and whatever dT_hx_min leaves of the approach at the entering air.
    for settings, outdoor in (({"dT_superheat": 3.0}, -6.0), ({"dT_superheat": 10.0}, 3.0), ({"dT_hx_min": 2.0}, -4.0)):
        model = _build(tmhp.AirSourceHeatPumpBoiler, ref="R32", **settings)
        row = _steady(model, Q_ref_tank=15000.0, T_tank_w=55.0, T0=outdoor)
        assert row["capacity_clamped"] == "max" and row["capacity_binding"] == "discharge_temperature", settings
        assert row["T_ref_cmp_out [°C]"] <= model.T_dis_max + 0.01, settings
        assert row["dT_ref_superheat [K]"] == pytest.approx(model.dT_superheat, abs=1e-9), settings
        approach = row["T_ou_a_in [°C]"] - row["T_ref_evap_sat [°C]"]
        assert approach >= model.dT_superheat + model.dT_hx_min - 1e-9, settings
        assert row["quality_ref_cmp_in [-]"] == 1.0 and row["discharge_control"] is False, settings


def test_the_discharge_limit_ends_a_charge_inside_a_long_step(page: str) -> None:
    """The tank an hour's charge reaches is the hottest one a cycle runs for, whatever the step (#401)."""
    start, outdoor, capacity, end, long_step, short_step, reason = _in_sentence(
        page,
        rf"Charged for one hour from {_N} °C at {_N} °C outdoor, the default {_N} kW R32 boiler reaches {_N} °C, in one "
        rf"{_N} s step and in {_N} s steps alike, and holds the tank there \(``hp_stop_reason == \"(\w+)\"``\)\.",
    )
    model = _build(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=value(capacity) * 1000.0)
    assert value(long_step) == 3600.0 > value(short_step)
    for step in (long_step, short_step):
        n = round(3600.0 / value(step))
        df = model.analyze_dynamic(3600.0, value(step), value(start), np.zeros(n), np.full(n, value(outdoor)))
        reached = float(df["T_tank_w [°C]"].iloc[-1])
        _quotes(end, reached, f"tank after an hour in {step} s steps")
        assert df["hp_stop_reason"].iloc[-1] == reason
    # "the hottest tank for which a cycle still runs": a tank a little hotter leaves no duty.
    for warmer, runs in ((-0.02, True), (0.05, False)):
        row = _steady(model, Q_ref_tank=model.hp_capacity, T_tank_w=reached + warmer, T0=value(outdoor))
        assert (row["Q_ref_tank [W]"] > 0.0) is runs, warmer
        assert row["failure_reason"] == ("none" if runs else "discharge_temp_above_max")


def test_an_off_row_at_the_floor_names_the_compressor(page: str, r32_boiler) -> None:
    reason, clamped = _in_sentence(
        page,
        r"An off row at the speed floor \(``failure_reason == \"(\w+)\"``\) carries ``capacity_clamped == "
        r"\"(\w+)\"``: the least duty the unit delivers is more than the request, and ``Q_min \[W\]`` is that least "
        r"duty\.",
    )
    (floor_binding,) = _in_sentence(
        page,
        r"Its ``capacity_binding`` is ``\"(\w+)\"``, the compressor at ``rps_min``\.",
    )
    point = dict(T_tank_w=50.0, T0=0.0)
    below = _steady(r32_boiler, Q_ref_tank=1500.0, **point)
    assert below["failure_reason"] == reason and not below["hp_is_on"]
    assert below["capacity_clamped"] == clamped and below["capacity_binding"] == floor_binding
    assert below["Q_min [W]"] > 1500.0
    # Just above that least duty the unit runs, at the speed floor.
    running = _steady(r32_boiler, Q_ref_tank=1.0001 * below["Q_min [W]"], **point)
    assert running["hp_is_on"] and running["failure_reason"] == "none"
    assert running["cmp_rpm [rpm]"] / 60.0 == pytest.approx(r32_boiler.rps_min, rel=1e-6)
    # The other families say the same, in heating and in cooling.
    others = [
        _steady(_build(tmhp.AirSourceHeatPump), Q_r_iu=load, T0=outdoor, T_a_room=room)
        for load, outdoor, room in ((-100.0, 0.0, 20.0), (100.0, 35.0, 27.0))
    ]
    others.append(_steady(_build(tmhp.GroundSourceHeatPump), Q_r_iu=-100.0, T0=0.0, T_a_room=20.0))
    for cls in (tmhp.GroundSourceHeatPumpBoiler, tmhp.WaterSourceHeatPumpBoiler):
        others.append(_steady(_build(cls), T_tank_w=55.0, T_source=10.0, Q_ref_tank=300.0))
    for row in others:
        assert (row["failure_reason"], row["capacity_clamped"], row["capacity_binding"]) == (
            reason,
            clamped,
            floor_binding,
        )
    # A small duty refused by the discharge limit is no speed-floor row: it names that limit as its reason.
    refused = _steady(r32_boiler, T_tank_w=55.0, T0=-15.0, Q_ref_tank=1000.0)
    assert refused["failure_reason"] == "discharge_temp_above_max" and refused["capacity_clamped"] is None


# ---------------------------------------------------------------------------
# Ground loop
# ---------------------------------------------------------------------------


def test_default_ground_reference_flows(ground_flow: str) -> None:
    gshp, gshpb = _build(tmhp.GroundSourceHeatPump), _build(tmhp.GroundSourceHeatPumpBoiler)
    gshp_water = _build(tmhp.GroundSourceHeatPump, source_fluid="water")
    gshpb_water = _build(tmhp.GroundSourceHeatPumpBoiler, source_fluid="water")
    share, name, flow, cap, flow_b, cap_b, water, water_b = _in_sentence(
        ground_flow,
        rf"With the default loop liquid, {_N} % ethylene glycol \(``source_fluid=\"(MEG-\d+%)\"``\), that is {_N} "
        rf"L/min for the default {_N} kW GSHP and {_N} L/min for the default {_N} kW GSHPB \({_N} and {_N} L/min "
        r"with water\); see :ref:`GSHP capacity defaults <gshp-defaults>`\.",
    )
    assert gshp.source_fluid.name == gshpb.source_fluid.name == name == f"MEG-{share}%"
    _quotes(flow, gshp.ground_flow_ref_lpm, "GSHP reference flow")
    _quotes(cap, gshp.hp_capacity / 1000.0, "GSHP capacity")
    _quotes(flow_b, gshpb.ground_flow_ref_lpm, "GSHPB reference flow")
    _quotes(cap_b, gshpb.hp_capacity / 1000.0, "GSHPB capacity")
    _quotes(water, gshp_water.ground_flow_ref_lpm, "GSHP reference flow with water")
    _quotes(water_b, gshpb_water.ground_flow_ref_lpm, "GSHPB reference flow with water")
    ((low, high),) = re.findall(rf"- {_N} and {_N} times the rated flow", _flat(ground_flow))  # a cell of the table
    for model in (gshp, gshpb):
        _quotes(low, model.ground_flow_min_lpm / model.ground_flow_ref_lpm, "lowest ratio")
        _quotes(high, model.ground_flow_max_lpm / model.ground_flow_ref_lpm, "highest ratio")


def test_the_flow_inputs_have_separate_roles(ground_flow: str) -> None:
    """The example of the section: a rated flow of 24 L/min, limits around it, the conductance above its rated value;
    a flow outside the limits is refused, and the older inputs give way to those in L/min with a warning."""
    rated, low, high, largest, above, at_rated = _in_sentence(
        ground_flow,
        rf"In a study that keeps the rated and the constant flow at {_N} L/min and lets the model choose between {_N} "
        rf"and {_N} L/min, the conductance of the exchanger at {_N} L/min is above the rated one if it follows the "
        rf"flow: {_N} against {_N} W/K for the default GSHP with water\.",
    )
    assert largest == high
    flows = dict(ground_flow_ref_lpm=float(rated), ground_flow_constant_lpm=float(rated))
    limits = dict(ground_flow_min_lpm=float(low), ground_flow_max_lpm=float(high))
    model = _build(tmhp.GroundSourceHeatPump, source_fluid="water", variable_ground_hx_UA=True, **flows, **limits)
    point = dict(Q_r_iu=-3000.0, T0=0.0, T_a_room=20.0)
    for cell, flow in ((at_rated, float(rated)), (above, float(high))):
        row = _steady(model, **point, ground_flow_lpm=flow)
        assert row["failure_reason"] == "none" and row["ground_flow_at_max"] == (flow == float(high))
        _quotes(cell, row["UA_ground [W/K]"], f"conductance at {flow} L/min")
    for outside in (0.9 * float(low), 1.1 * float(high)):
        with pytest.raises(ValueError, match="outside"):
            _steady(model, **point, ground_flow_lpm=outside)
        with pytest.raises(ValueError, match="outside"):
            _build(tmhp.GroundSourceHeatPump, **limits, ground_flow_constant_lpm=outside)
    assert "All of them still work, with a ``DeprecationWarning``, and the inputs in L/min take precedence." in _flat(
        ground_flow
    )
    for cls in (tmhp.GroundSourceHeatPump, tmhp.GroundSourceHeatPumpBoiler):
        for old in (dict(dV_b_f_lpm=20.0), dict(ground_flow_min_ratio=0.3), dict(ground_flow_max_ratio=1.5)):
            with pytest.warns(DeprecationWarning, match=next(iter(old))):
                cls(**old)
        with pytest.warns(DeprecationWarning, match="dV_b_f_lpm"):
            both = cls(dV_b_f_lpm=20.0, ground_flow_ref_lpm=25.0)
        assert both.ground_flow_ref_lpm == 25.0 and both.dV_b_f_m3s == pytest.approx(25.0 / 60000.0)
    with pytest.warns(DeprecationWarning, match="ground_flow_ratio"):
        assert model.analyze_steady(**point, ground_flow_ratio=1.2)["ground_flow_ratio"] == pytest.approx(1.2)


def test_the_fan_inputs_are_the_rated_names_and_the_older_ref_names_are_deprecated_aliases(fans: str) -> None:
    """The fan section names ``*_rated`` as the inputs and ``*_ref`` as their deprecated aliases, the older winning.

    The constructor names are compared with the signatures, and the alias rule with the registry the
    ``DeprecationWarning`` is issued from (``tests/test_deprecated_arguments.py`` checks that the older name wins).
    """
    from tmhp._deprecated_arguments import DEPRECATED_ARGUMENTS

    _, (_, *rows) = _cells(fans, "Airflow limits and rated airflow")
    tabled = {
        prefix: (machines, power.strip("`"))
        for machines, airflows, power in rows
        for prefix in {re.sub(r"_(rated|min|max)$", "", name) for name in re.findall(r"``(\w+)``", airflows)}
        if set(re.findall(r"``(\w+)``", airflows)) == {f"{prefix}_{end}" for end in ("rated", "min", "max")}
    }
    assert tabled == {
        "dV_ou_fan_a": ("ASHP, outdoor", "E_ou_fan_rated"),
        "dV_iu_fan_a": ("ASHP and GSHP, indoor", "E_iu_fan_rated"),
        "dV_fan_a": ("ASHPB, outdoor", "E_fan_rated"),
    }
    stated = {
        "ASHP": ("dV_ou_fan_a", "dV_iu_fan_a"),
        "GSHP": ("dV_iu_fan_a",),
        "ASHPB": ("dV_fan_a",),
    }
    classes = {
        "ASHP": tmhp.AirSourceHeatPump,
        "GSHP": tmhp.GroundSourceHeatPump,
        "ASHPB": tmhp.AirSourceHeatPumpBoiler,
    }
    assert (
        "The older ``*_ref`` names are deprecated aliases of ``*_rated`` and issue a ``DeprecationWarning``; when "
        "both are given, the older name wins."
    ) in _flat(fans)
    for scope, prefixes in stated.items():
        parameters = inspect.signature(classes[scope]).parameters
        aliases = {a.name: a for a in DEPRECATED_ARGUMENTS[scope]}
        fans = {name.removesuffix("_rated") for name in parameters if re.fullmatch(r"dV_\w*fan_a_rated", name)}
        assert fans == set(prefixes), (scope, fans)  # GSHP: the indoor fan only
        for prefix in prefixes:
            names = {f"{prefix}_rated", f"{prefix}_min", f"{prefix}_max", tabled[prefix][1]}
            assert names <= set(parameters), (scope, prefix)
            older = aliases[f"{prefix}_ref"]
            assert older.use == (f"{prefix}_rated",) and "the older name wins" in older.note, (scope, older)


def test_the_rated_airflow_normalizes_the_fan_and_the_generic_curve_holds_its_stated_range(fans: str) -> None:
    """The rated airflow, not the hardware maximum, normalizes the fan; the generic curve keeps 0.15–1.0 of it.

    An ASHPB with a maximum twice its rated airflow keeps that maximum (its default fan curve is not the generic
    one), takes its default face area at the rated airflow (0.5 m3/s at 2 m/s) and computes its fan power at the
    rated airflow: its own fan settings run the rated airflow at a flow ratio of 1 and the default curve's power
    there (0.998262 of the rated power), not a ratio of 0.5 against the maximum. The generic ASHRAE curve cuts the
    same limits to the stated fraction of the normalization airflow; a custom curve keeps them.
    """
    from tmhp.heat_exchanger import resolve_fan_flow_limits
    from tmhp.hx_fan import calc_fan_operating_point

    section = _flat(fans)
    assert (
        "The rated airflow is also the normalization airflow: the coil UA and the fan power scale from it"
    ) in section
    assert "The normalization airflow and the hardware maximum remain independent inputs." in section
    assert (
        "Cross-sectional area and the fan power at the normalization airflow are computed at that fixed airflow, "
        "independently of the solver limits."
    ) in section
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model = tmhp.AirSourceHeatPumpBoiler(dV_fan_a_rated=0.5, dV_fan_a_max=1.0)
    assert model.dV_fan_a_ref == 0.5 and model.dV_fan_a_max == 1.0
    assert model.E_fan_rated == pytest.approx(0.5 * model.dP_fan_rated / model.eta_fan_rated)
    assert model.A_cross == pytest.approx(0.25, rel=1e-12)
    rated = calc_fan_operating_point(0.5, model.fan_params, model.vsd_coeffs)
    assert rated["flow_ratio_to_ref"] == pytest.approx(1.0, rel=1e-12)
    assert rated["power_W"] == pytest.approx(0.998262 * model.E_fan_rated, rel=1e-9)

    found = re.search(r"Method 2 correlation is used only over ([\d.]+)–([\d.]+) of the normalization airflow", section)
    assert found, "generic fan range"
    low, high = (float(v) for v in found.groups())
    assert resolve_fan_flow_limits(1.0, 0.0, 2.0) == (low, high)
    assert resolve_fan_flow_limits(1.0, 0.0, 2.0, custom_curve=True) == (0.0, 2.0)


def test_the_ground_flow_keys_name_one_flow_and_its_ratio_to_the_rated_flow(ground_flow: str) -> None:
    """``dV_bhe_f [m3/s]`` is ``ground_flow [m3/s]``; ``ground_flow_ratio`` is that flow over the rated flow.

    Checked on a running row of each default ground family, at the rated flow and at a prescribed one.
    """
    assert (
        "The result key ``dV_bhe_f [m3/s]`` is the same flow as ``ground_flow [m3/s]``; ``ground_flow_ratio`` is "
        "that flow over the rated flow."
    ) in _flat(ground_flow)
    gshp, gshpb = _build(tmhp.GroundSourceHeatPump), _build(tmhp.GroundSourceHeatPumpBoiler)
    rows = [
        _steady(gshp, Q_r_iu=-3000.0, T0=0.0, T_a_room=20.0),
        _steady(gshp, Q_r_iu=-3000.0, T0=0.0, T_a_room=20.0, ground_flow_lpm=12.0),
        _steady(gshpb, T_tank_w=45.0, T_source=10.0, Q_ref_tank=4000.0),
        _steady(gshpb, T_tank_w=45.0, T_source=10.0, Q_ref_tank=4000.0, ground_flow_lpm=24.0),
    ]
    for model, row in zip((gshp, gshp, gshpb, gshpb), rows, strict=True):
        assert row["hp_is_on"] and row["failure_reason"] == "none"
        assert row["dV_bhe_f [m3/s]"] == row["ground_flow [m3/s]"] > 0.0
        assert row["ground_flow_ratio"] == pytest.approx(row["ground_flow [m3/s]"] / model.dV_b_f_m3s, rel=1e-12)
    # Not one value: the ratio is 1 at the rated flow, where the flow is not.
    assert rows[0]["ground_flow_ratio"] == pytest.approx(1.0) != rows[0]["dV_bhe_f [m3/s]"]
    assert rows[1]["ground_flow [m3/s]"] == pytest.approx(12.0 / 60000.0) and rows[1]["ground_flow_ratio"] < 1.0


# ---------------------------------------------------------------------------
# Speed ceiling
# ---------------------------------------------------------------------------


def test_speed_ceiling_rule_quotes_the_catalogues_and_the_default_machines(page: str) -> None:
    frames = [pd.read_csv(p) for p in sorted(RESULTS.glob("*.csv")) if p.name != "summary.csv"]
    points = pd.concat(frames, ignore_index=True)
    adopted = points[points.status == "adopted"]
    top = adopted.loc[adopted.n_star.idxmax()]
    ceiling, ratio, source, sink, rps = _in_sentence(
        page,
        rf"{_N} rev/s is the top of variable-speed scroll and rotary ranges and a property of the compressor, not of "
        r"the nameplate \(:func:`tmhp\.compressor_envelope\.default_rps_max`\); the scored catalogues run at up to "
        rf"{_N} × their rated speed \({re.escape(str(top.unit))} at {_N} °C outdoor and {_N} °C leaving water, {_N} "
        r"rev/s\)\.",
    )
    assert value(ceiling) == RPS_MAX_ABSOLUTE
    _quotes(ratio, top.n_star, "largest speed over rated speed")
    _quotes(source, top.t_source_C, "outdoor temperature")
    _quotes(sink, top.t_sink_C, "leaving water temperature")
    _quotes(rps, top.rps, "speed")

    defaults = [
        _build(cls)
        for cls in (
            tmhp.AirSourceHeatPump,
            tmhp.AirSourceHeatPumpBoiler,
            tmhp.GroundSourceHeatPump,
            tmhp.GroundSourceHeatPumpBoiler,
            tmhp.WaterSourceHeatPumpBoiler,
        )
    ]
    # The rule as the page writes it is default_rps_max's: the floor, the
    # multiplier, and the rated speed above which the multiplier takes over.
    floor, multiplier = _in_sentence(
        page,
        rf"``None``: ``max\({_N}, {_N} × rps_rated\)``\.",
    )
    threshold, kept = _in_sentence(
        page,
        rf"A machine rated above {_N} rev/s keeps {_N} × its rated speed, the catalogue maximum-to-rated capacity "
        r"ratio\.",
    )
    assert kept == multiplier
    assert default_rps_max(0.0) == value(floor)
    assert default_rps_max(1000.0) == pytest.approx(1000.0 * value(multiplier))
    assert default_rps_max(value(threshold)) == value(floor)
    assert default_rps_max(value(threshold) + 1e-6) > value(floor)
    r290_rps, r134a_rps, every = _in_sentence(
        page,
        r"No default machine is rated that high: the fastest is the GSHPB, rated at B0/W55 at "
        rf"{_N} rev/s with its default R290 and {_N} rev/s with R134a, so every default machine has ``rps_max`` = "
        rf"{_N} rev/s\.",
    )
    assert all(m.rps_rated <= value(threshold) for m in defaults)
    assert all(m.rps_max == default_rps_max(m.rps_rated) == RPS_MAX_ABSOLUTE == value(every) for m in defaults)
    fastest = max(defaults, key=lambda m: m.rps_rated)
    assert isinstance(fastest, tmhp.GroundSourceHeatPumpBoiler) and fastest.ref == "R290"
    r134a = _build(tmhp.GroundSourceHeatPumpBoiler, ref="R134a")
    _quotes(r290_rps, fastest.rps_rated, "GSHPB rated speed, R290")
    _quotes(r134a_rps, r134a.rps_rated, "GSHPB rated speed, R134a")
    assert r134a.rps_max == RPS_MAX_ABSOLUTE


# ---------------------------------------------------------------------------
# Thermostat band and the cut-out
# ---------------------------------------------------------------------------


def test_cut_outs_and_the_capped_band(page: str) -> None:
    _in_sentence(
        page,
        r"The \*cut-out\* is the tank temperature at which the nameplate duty condenses on the limit: ``T_cond_max`` "
        r"\(as the cycle's bubble point\) less ``hp_capacity / K_tank_hx`` \(``K_tank_hx``: the heat the tank heat "
        r"exchanger carries per kelvin of condensing temperature above the tank water\)\.",
    )
    r410a, r32, r290 = _in_sentence(
        page,
        rf"With the default tank heat exchanger it is {_N} °C for R410A, {_N} °C for R32 and {_N} °C for R290, the "
        r"same at every capacity and in all three boiler families\.",
    )
    for cell, ref in ((r410a, "R410A"), (r32, "R32"), (r290, "R290")):
        machines = [
            _build(tmhp.AirSourceHeatPumpBoiler, ref=ref, hp_capacity=8000.0),
            _build(tmhp.AirSourceHeatPumpBoiler, ref=ref),
            _build(tmhp.GroundSourceHeatPumpBoiler, ref=ref),
            _build(tmhp.WaterSourceHeatPumpBoiler, ref=ref),
        ]
        for model in machines:  # "the same at every capacity and in all three boiler families"
            cut = condensing_tank_cutout(model)
            assert cut == pytest.approx(condensing_tank_reach(model) - model.hp_capacity / model.K_tank_hx)
            _quotes(cell, cut, f"{type(model).__name__} {ref} cut-out")
    # Per option: the cap, and the band the ASHPB's default becomes with R410A.
    *reduced, coldest_Ts = _whole(
        _bullet(page, "at the tank temperature at which the smallest duty the compressor runs at"),
        r"with ``\"reduce_duty\"`` at the tank temperature at which the smallest duty the compressor runs at condenses "
        r"on the limit, evaluated at the rating point's source "
        r"\(:func:`tmhp\.compressor_envelope\.limit_tank_setpoints_to_charge_limit`; "
        rf"the ASHPB's {_N}–{_N} °C becomes {_N}–{_N} °C with R410A\), or at the cut-out where another limit withholds "
        r"the reduced duty at that source \(such as the freezing limit of the WSHPB's water loop with ``Ts`` at "
        rf"{_N} °C or colder\);",
    )
    stopped = _whole(
        _bullet(page, "at the cut-out (:func:`tmhp.compressor_envelope.limit_tank_setpoints_to_envelope`"),
        r"with ``\"stop\"`` at the cut-out \(:func:`tmhp\.compressor_envelope\.limit_tank_setpoints_to_envelope`; "
        rf"the ASHPB's {_N}–{_N} °C becomes {_N}–{_N} °C with R410A\);",
    )
    _whole(
        _bullet(page, "is moved down to keep"),
        r"a ``T_tank_w_lower_bound`` that is not below the cap is moved down to keep the width of the band;",
    )
    _whole(
        _bullet(page, "says what was changed"),
        r"an ``OperatingLimitWarning`` says what was changed, and ``T_tank_w_setpoints_requested`` keeps the values asked for\.",
    )
    for settings, (asked_low, asked_high, low, high) in (
        ({}, reduced),
        ({"condensing_limit_control": "stop"}, stopped),
    ):
        with pytest.warns(tmhp.OperatingLimitWarning):
            ashpb = tmhp.AirSourceHeatPumpBoiler(ref="R410A", **settings)
        assert ashpb.T_tank_w_setpoints_requested == (value(asked_low), value(asked_high))
        _quotes(low, ashpb.T_tank_w_lower_bound, f"capped lower set point, {settings}")
        _quotes(high, ashpb.T_tank_w_upper_bound, f"capped upper set point, {settings}")
        if settings:
            assert ashpb.T_tank_w_upper_bound == pytest.approx(condensing_tank_cutout(ashpb))
            assert ashpb.T_tank_w_upper_bound - ashpb.T_tank_w_lower_bound == pytest.approx(
                value(asked_high) - value(asked_low)
            )
        else:  # the default charges past the cut-out, and its lower set point lies below the cap
            assert ashpb.condensing_limit_control == "reduce_duty"
            assert ashpb.T_tank_w_upper_bound > condensing_tank_cutout(ashpb) + 1.0
            assert ashpb.T_tank_w_lower_bound == value(asked_low)
    for ref in ("R32", "R410A"):  # the default set points, above the cut-out of both
        for Ts, withheld in (
            (value(coldest_Ts), True),
            (value(coldest_Ts) - 1.0, True),
            (value(coldest_Ts) + 1.0, False),
        ):
            wshpb = _build(tmhp.WaterSourceHeatPumpBoiler, ref=ref, Ts=Ts)
            assert wshpb.condensing_limit_control == "reduce_duty"
            above = wshpb.T_tank_w_upper_bound - condensing_tank_cutout(wshpb)
            assert (above == pytest.approx(0.0, abs=1e-9)) if withheld else (above > 4.5), (ref, Ts)
    (untouched,) = _in_sentence(
        page,
        rf"A set point inside the envelope is untouched and nothing warns -- {_N} °C with R290 or R134a, which is why "
        r"ASHPB, GSHPB and WSHPB default to R290\.",
    )
    for ref in ("R290", "R134a"):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            kept = tmhp.AirSourceHeatPumpBoiler(ref=ref)
        assert not [w for w in caught if issubclass(w.category, UserWarning)], ref
        assert kept.T_tank_w_setpoints_requested[1] == value(untouched) == kept.T_tank_w_upper_bound, ref
        assert condensing_tank_cutout(kept) > value(untouched), ref
    for cls in (tmhp.AirSourceHeatPumpBoiler, tmhp.GroundSourceHeatPumpBoiler, tmhp.WaterSourceHeatPumpBoiler):
        assert _build(cls).ref == "R290", cls.__name__


#: The hour of a ``"stop"`` machine: capacity, tank, start, outdoor, heat, end, step sizes.
_TO_THE_CUT_OUT = (
    r"The machine runs at its nameplate duty up to the cut-out: the "
    rf"{_N} kW R410A ASHPB with its default {_N} L tank, one hour from {_N} "
    rf"°C at {_N} °C outdoor without a draw, delivers {_N} kWh of heat and stops at {_N} °C with {_N} s and with "
    rf"{_N} s steps alike\."
)


def test_one_hour_charge_to_the_cut_out(page: str) -> None:
    capacity, volume, start, outdoor, heat, stop, short, long = _in_sentence(
        page,
        _TO_THE_CUT_OUT,
    )
    assert value(short) < value(long)
    for dt in (value(short), value(long)):
        n = int(round(3600.0 / dt))
        assert n * dt == 3600.0
        model = _build(
            tmhp.AirSourceHeatPumpBoiler,
            ref="R410A",
            hp_capacity=value(capacity) * 1000.0,
            condensing_limit_control="stop",
        )
        _quotes(volume, model.V_tank_full * 1000.0, "default tank volume")
        with contextlib.redirect_stderr(io.StringIO()):
            df = model.analyze_dynamic(n * dt, dt, value(start), np.zeros(n), np.full(n, value(outdoor)))
        assert (df["failure_reason"] == "none").all() and df["capacity_binding"].isna().all()
        on = df["runtime_fraction [-]"] > 0
        duty = df.loc[on, "Q_ref_tank [W]"] / df.loc[on, "runtime_fraction [-]"]
        assert np.allclose(duty, model.hp_capacity, rtol=1e-3)  # at its nameplate duty while it runs
        _quotes(heat, _kwh(df, "Q_ref_tank [W]", dt), f"heat delivered, {dt:g} s steps")
        _quotes(stop, float(df["T_tank_w [°C]"].max()), f"tank temperature at the stop, {dt:g} s steps")
        # "Up to the cut-out": the band is capped there, and the tank does not pass it.
        assert model.T_tank_w_upper_bound == pytest.approx(condensing_tank_cutout(model))
        assert float(df["T_tank_w [°C]"].max()) <= condensing_tank_cutout(model) + 1e-9
        # The thermostat, at that capped set point, ends the runs: no row names a stop.
        assert df["hp_stop_reason"].isna().all()


def test_which_end_of_the_run_the_stop_reason_names(page: str) -> None:
    """``hp_stop_reason`` names the end of the charge where it, not the thermostat, stopped the compressor."""
    _in_sentence(
        page,
        r"The row says what stopped the compressor in its step: ``hp_stop_reason == \"condensing_limit\"`` where the "
        r"end of the charge stopped it while the thermostat would still have run it \(its call stands, or a minimum run "
        r"time has not passed\), ``\"pressure_ratio_limit\"`` or ``\"discharge_limit\"`` where one of those two did so at a "
        r"colder tank, ``None`` where the thermostat ended the run itself, as at an upper set point capped at the "
        r"cut-out\.",
    )
    _in_sentence(
        page,
        r"Its upper set point is the capped one, so the thermostat ends those runs and no row has a "
        r"``hp_stop_reason``\.",
    )
    capacity, _, start, outdoor, *_ = _in_sentence(page, _TO_THE_CUT_OUT)
    moved, held, short, long = _in_sentence(
        page,
        rf"With its upper set point moved to {_N} °C after "
        rf"construction the same boiler holds the tank at {_N} °C, running for a small part of each step, and every row "
        rf"from the one in which it gets there has ``hp_stop_reason == "
        rf"\"condensing_limit\"``, with {_N} s and with {_N} s steps\.",
    )
    assert value(short) < value(long)
    for dt in (value(short), value(long)):
        n = int(round(3600.0 / dt))
        model = _build(
            tmhp.AirSourceHeatPumpBoiler,
            ref="R410A",
            hp_capacity=value(capacity) * 1000.0,
            condensing_limit_control="stop",
        )
        cut = condensing_tank_cutout(model)
        assert model.T_tank_w_upper_bound == pytest.approx(cut) and cut < value(moved)
        model.T_tank_w_upper_bound = value(moved)
        with contextlib.redirect_stderr(io.StringIO()):
            df = model.analyze_dynamic(n * dt, dt, value(start), np.zeros(n), np.full(n, value(outdoor)))
        assert (df["failure_reason"] == "none").all() and df["capacity_binding"].isna().all()  # no duty reduction
        stopped = df["hp_stop_reason"].notna().to_numpy()
        first = int(np.argmax(stopped))
        assert stopped[first] and stopped[first:].all() and not stopped[:first].any(), dt
        assert set(df["hp_stop_reason"].dropna()) == {"condensing_limit"}
        tank = df["T_tank_w [°C]"].to_numpy()
        _quotes(held, cut, "cut-out")
        assert np.allclose(tank[first:], cut, atol=1e-6) and tank.max() <= cut + 1e-9, dt
        # Held there, not ended: the compressor runs for a small part of each later step and is not restarted.
        held_rows = df.iloc[first + 1 :]
        assert held_rows["hp_is_on"].all() and (held_rows["hp_starts [-]"] == 0).all(), dt
        assert ((held_rows["runtime_fraction [-]"] > 0.0) & (held_rows["runtime_fraction [-]"] < 0.1)).all(), dt


# ---------------------------------------------------------------------------
# Reduced-duty charging: the event model, the stop and the hold
# ---------------------------------------------------------------------------

#: The R32 boiler of the reduced-duty figures: the page gives them for the dry outdoor coil.
_R32_DRY = dict(ref="R32", outdoor_wet_coil=False, condensing_limit_control="reduce_duty")
#: The speed floor of that machine [rev/s], read off the class's default.
_R32_RPS_MIN = inspect.signature(tmhp.AirSourceHeatPumpBoiler).parameters["rps_min"].default
#: Words the page uses for a count.
_COUNTS = {"one": 1, "two": 2, "three": 3, "four": 4}

# The cases the page measures, fixed here: a condition the result does not move with (a lower set point the
# tank never falls to, an upper one above the cap, the outdoor air of a charge at the nameplate duty) could
# not be checked by a run, so the page has to state the case these runs are.
#: Inside the step: capacity [kW], outdoor [°C], start [°C], set points [°C], step sizes [s].
_EVENT_CASE = (15.0, 15.0, 50.0, 60.0, 62.0, 60.0, 600.0, 3600.0)
#: The table: capacity [kW], outdoor [°C], minutes, start [°C], step sizes [s] (tests/test_reduced_duty_charge.py).
_LOSS_CASE = (15.0, 15.0, 20.0, 50.0, 60.0, 600.0, 1200.0)
#: The stop with a minimum rest: outdoor, set points, minimum times, step, start, draw [L/min], mixed water [°C].
_REST_CASE = (35.0, 62.0, 65.0, 1800.0, 1200.0, 61.0, 0.6, 40.0)
#: The draw larger than the duty at the stop: outdoor, set points, step, start, draw [L/min], mixed water [°C].
_DRAW_CASE = (35.0, 62.0, 65.0, 1200.0, 61.0, 6.0, 40.0)
#: The tank that cools to the stop: capacity, outdoor, set points, draw [L/min], start, step sizes [s].
_COOLING_CASE = (15.0, 35.0, 62.5, 66.0, 0.6, 62.65, 60.0, 600.0, 3600.0)
#: The stretch's cycles: capacity [kW] and the outdoor air [°C] they are measured at.
_STRETCH_CASE = (15.0, 10.0, 15.0, 35.0)


def _states(cells, case: tuple[float, ...], what: str) -> None:
    """The page states this case: each figure is the value fixed here."""
    assert tuple(value(cell) for cell in cells) == case, (what, cells, case)


def _sentence_of(page: str, template: str) -> tuple[str, ...]:
    """The figures at the ``{}`` of ``template``, which has to be one whole sentence of the page."""
    pattern = _N.join(re.escape(part) for part in _flat(template).split("{}"))
    return _in_sentence(page, pattern)


def _litres_per_minute(cell: str) -> float:
    """A draw the page gives in L/min, in m³/s."""
    return value(cell) / 1000.0 / 60.0


def _r32_steps(low, high, T0, T_init, dt, n, draw, rest=0.0, spy=None, ref="R32"):
    """``n`` steps of the dry-coil R32 boiler (or ``ref``): the model, its carried state and its rows.

    ``spy(asked, cycle, T_C)`` sees every cycle a step solves on the condensing limit.
    """
    model = _build(
        tmhp.AirSourceHeatPumpBoiler,
        **{**_R32_DRY, "ref": ref},
        T_tank_w_lower_bound=low,
        T_tank_w_upper_bound=high,
        min_on_time_s=rest,
        min_off_time_s=rest,
    )
    if spy is not None:
        inner = model._solve_cycle_on_limit

        def on_limit(ctx, T_C, asked):
            cycle = inner(ctx, T_C, asked)
            spy(asked, cycle, T_C)
            return cycle

        model._solve_cycle_on_limit = on_limit
    state, rows = model.make_initial_state(T_init), []
    supply, surroundings = model.T_sup_w_K - 273.15, model.T_sur_K - 273.15
    for i in range(n):
        inputs = dict(n=i, current_time_s=i * dt, T0=T0, dV_mix_w_out=draw, T_sup_w=supply, T_sur=surroundings)
        with contextlib.redirect_stdout(io.StringIO()):
            state, row = model.step(state, inputs, dt)
        rows.append(row)
    return model, state, rows


def _stop_of(model) -> tuple[float, float]:
    """The stop of the last step's source state [°C] and the smallest duty there [W]."""
    floor = model._charge_stretch_cache[1]
    return condensing_tank_reach(model) - floor / model.K_tank_hx, floor


def _mixed_water(page_temperature: str, model) -> None:
    """The draw is of mixed water at the model's default temperature, the one the page gives."""
    assert model.T_mix_w_out == value(page_temperature)


_INVERTER = (
    "At the cut-out an inverter unit lowers its frequency and keeps charging at a smaller duty; a fixed-speed unit "
    "stops."
)
_CHARGES_ON = (
    "A dynamic run charges on past the cut-out at a duty that falls along a straight line in "
    "the tank temperature (:doc:`/concepts/shared/condensing-limit-charging` derives that line and says where it "
    "applies)."
)
#: Where the default R32 machine charges its tank to at the rating point's outdoor air, and with ``"stop"``.
_CHARGES_TO = (
    'At the rating point\'s outdoor air the {} kW R32 ASHPB charges its tank to {} °C, against {} °C with ``"stop"``.'
)
_WITHOUT_FROST = (
    "The cycle condenses at the tank temperature plus ``Q / K_tank_hx`` (:ref:`the tank heat exchanger "
    "<ashpb-tank-hx>`). Held at the condensing limit ``T_reach``, the bubble point of the limit pressure "
    "(:func:`tmhp.compressor_envelope.condensing_tank_reach`), it can therefore deliver .. math:: "
    r"Q_\mathrm{lim}(T) = K_\mathrm{tank,hx} \, (T_\mathrm{reach} - T) to a tank at ``T``."
)
_FROST_LINE = (
    "With a frosting outdoor coil a dynamic run takes the heat on the limit as the mean over frosting and defrost, "
    "with one frost correction ``m`` and one defrost heat ``Q_defrost`` held over the whole stretch: again a "
    "straight line in the tank temperature, ``m K_tank_hx (T_reach − T) − Q_defrost``."
)
_BELOW_THE_STEADY_DUTY = (
    'With the default frost correction (``DefrostModel(coil_temperature="evaporating")``) the line can lie below '
    "what ``analyze_steady`` delivers (R290 {} kW, {} °C outdoor, the middle of the stretch at {} °C: {} W on the "
    "line, where ``analyze_steady`` asked for {} kW delivers {} W and asked for {} W delivers all of it)."
)
#: The line under frost: refrigerant, capacity [kW], outdoor [°C].
_FROST_LINE_CASE = ("R290", 15.0, -3.0)


#: Per refrigerant: the start and the set points [°C] of that step, 3 to 7 K above the machine's cut-out.
_STRETCH_STEP = {"R32": (61.0, 62.0, 65.0), "R290": (71.0, 72.0, 75.0)}


def _stretch_cycles(T0: float, ref: str = "R32"):
    """One 1200 s step of the dry-coil machine (``_STRETCH_STEP``): the model and the stretch's three cycles.

    The cycles are ``(tank [°C], asked [W], cycle)`` at the knee, the middle and the stop.
    """
    import tmhp.air_source_heat_pump_boiler as ashpb

    inner = ashpb.condensing_stretch
    checked: list[tuple[float, float, dict]] = []

    def stretch(solve, *args, **kwargs):
        def seen(T_C, duty):
            cycle = solve(T_C, duty)
            checked.append((T_C, duty, cycle))
            return cycle

        return inner(seen, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ashpb, "condensing_stretch", stretch)
        start, low, high = _STRETCH_STEP[ref]
        model, _, _ = _r32_steps(low, high, T0, start, 1200.0, 1, 0.0, ref=ref)
    assert model._charge_stretch_cache[2] is None and len(checked) == 3, T0  # qualified, three cycles
    return model, checked


def _line_terms(model) -> tuple[float, float]:
    """``(m, Q_defrost)`` of the step's straight line: ``m K_tank_hx (T_reach - T) - Q_defrost``; ``(1, 0)`` without frost."""
    cached = model._frost_terms_cache
    return (1.0, 0.0) if cached is None else cached[1]


def test_the_line_under_frost_lies_below_the_steady_duty(page: str, charging: str) -> None:
    # The pages do not say that a dynamic run follows the largest duty: the line is the frost-free cycle's, or
    # with frost the one with one frost correction. The option and its reason are on the operating-limits page, the
    # line on the charging page.
    for sentence in (_INVERTER, _CHARGES_ON):
        _in_sentence(page, re.escape(_flat(sentence)))
    assert _WITHOUT_FROST in _flat(charging)
    _in_sentence(charging, re.escape(_flat(_FROST_LINE)))
    for text in (page, charging):
        assert "a dynamic run follows the unit along the limit" not in _flat(text)
    capacity, T0, middle, on_line, nameplate, steady, smaller = _sentence_of(charging, _BELOW_THE_STEADY_DUTY)
    ref = _FROST_LINE_CASE[0]
    assert f"({ref} " in _BELOW_THE_STEADY_DUTY
    _states((capacity, T0), _FROST_LINE_CASE[1:], "the line under frost")
    model, checked = _stretch_cycles(value(T0), ref)
    assert model.hp_capacity == value(capacity) * 1000.0 == value(nameplate) * 1000.0
    # The default frost correction: the model's, and the one a DefrostModel() has.
    assert model.defrost.coil_temperature == tmhp.DefrostModel().coil_temperature == "evaporating"
    multiplier, q_defrost = _line_terms(model)
    assert multiplier < 1.0 and q_defrost > 0.0  # the coil frosts
    reach, K = condensing_tank_reach(model), model.K_tank_hx
    for T_C, asked, _ in checked:  # one frost correction: every duty asked lies on one straight line
        assert asked == pytest.approx(multiplier * K * (reach - T_C) - q_defrost, rel=1e-9)
    T_knee, asked_at_knee, _ = checked[0]
    assert asked_at_knee == pytest.approx(model.hp_capacity, rel=1e-9)  # the line meets the nameplate duty there
    T_mid, asked, _ = checked[1]
    _quotes(middle, T_mid, "the middle of the stretch")
    _quotes(on_line, asked, "the duty on the line")
    largest = _steady(model, T_tank_w=T_mid, T0=value(T0), Q_ref_tank=model.hp_capacity)
    _quotes(steady, largest["Q_ref_tank [W]"], "analyze_steady asked for the nameplate")
    assert largest["Q_ref_tank [W]"] > asked  # below the largest duty
    assert asked < value(smaller) < largest["Q_ref_tank [W]"]
    met = _steady(model, T_tank_w=T_mid, T0=value(T0), Q_ref_tank=value(smaller))
    assert met["Q_ref_tank [W]"] == pytest.approx(value(smaller), rel=1e-9) and met["capacity_binding"] is None
    # With the default correction the cycles at the middle and the stop frost less than the line's one correction.
    assert all(cycle["frost_capacity_factor [-]"] > multiplier for _, _, cycle in checked[1:])


_EVENT_MODEL = (
    "Within that event model -- the free heat ``P(T)`` a straight line in the tank temperature, the condensing "
    "limit the one that governs the stretch (checked per source state at three tank temperatures; *Where it "
    "applies* below has the check and the case it does not see) -- the run time and the heat of a step are exact "
    "whatever the step: on an hour's charge of the R32 {} kW unit ({} °C outdoor, from {} °C, set points {}–{} °C, "
    "no draw), {} s, {} s and {} s steps give the same run time to the second and the same heat to {} %."
)


def _at_the_speed_floor(cycle: dict) -> bool:
    """The cycle's compressor runs at the speed floor of the default R32 machine (the one these runs build)."""
    return cycle["cmp_rpm [rpm]"] == pytest.approx(_R32_RPS_MIN * 60.0, abs=1e-6)


@functools.cache
def _hour_of_a_charge(capacity: float, T0: float, start: float, low: float, high: float, dt: float):
    """Run time [s], heat [J], the cycles on the limit, and the rows withheld.

    Each cycle on the limit is ``(delivered over asked, at the speed floor)``.
    """
    ratios: list[tuple[float, bool]] = []
    model, _, rows = _r32_steps(
        low,
        high,
        T0,
        start,
        dt,
        int(round(3600.0 / dt)),
        0.0,
        spy=lambda q, c, _T: ratios.append((c["Q_ref_tank [W]"] / q, _at_the_speed_floor(c))),
    )
    assert model.hp_capacity == capacity
    assert (model.T_tank_w_lower_bound, model.T_tank_w_upper_bound) == (low, high)  # no cap: below the stop
    run = sum(row["runtime_fraction [-]"] for row in rows) * dt
    heat = sum(row["Q_ref_tank [W]"] for row in rows) * dt
    on_limit = sum(row["reduced_duty_fraction [-]"] for row in rows) * dt
    withheld = sum(row["reduced_duty_withheld"] is not None for row in rows)
    return run, heat, on_limit, tuple(ratios), withheld


def test_a_charge_on_the_limit_gives_the_same_run_time_and_heat_at_every_step(charging: str) -> None:
    capacity, T0, start, low, high, *sizes, spread = _sentence_of(charging, _EVENT_MODEL)
    _states((capacity, T0, start, low, high, *sizes), _EVENT_CASE, "the charge at three step sizes")
    hours = [
        _hour_of_a_charge(value(capacity) * 1000.0, value(T0), value(start), value(low), value(high), value(dt))
        for dt in sizes
    ]
    assert [value(dt) for dt in sizes] == [60.0, 600.0, 3600.0]
    for run, _heat, on_limit, ratios, withheld in hours:
        assert on_limit > 60.0 and ratios and not withheld  # a charge on the condensing limit, not withheld
        assert round(run) == round(hours[0][0]), (run, hours[0][0])  # the same run time to the second
    heats = [hour[1] for hour in hours]
    assert (max(heats) - min(heats)) / min(heats) <= value(spread) / 100.0, heats


_LOSS_LEAD = (
    r"That is a statement about the events, not about every tank\. The tank temperature a step ends at does not "
    r"come from them: as on every step of either option it is one implicit solve of the tank balance with the "
    r"step's mean heat and the loss at the end-of-step temperature\. The two agree as far as the loss changes little "
    r"over a step, which is the kernel's property and the same with ``\"stop\"``\. Against a fine-step integral that "
    rf"uses nothing of the event model \(R32 {_N} kW, {_N} °C outdoor, {_N} minutes from {_N} °C, steps of {_N}, "
    rf"{_N} and {_N} s; ``tests/test_reduced_duty_charge\.py``\):"
)
#: The tanks of the table, in its order: the default, thinner insulation, next to none.
_LOSS_TANKS = ({}, dict(x_ins=0.01), dict(x_ins=0.001, k_ins=0.3, h_o=50.0))
_LOSS_BAND = dict(T_tank_w_lower_bound=60.0, T_tank_w_upper_bound=62.0)


def _fine_step_charge(model, horizon: float, start: float, reduce: bool, h: float = 0.05) -> tuple[float, float]:
    """End temperature [°C] and heat [J] of the tank integrated in ``h`` s steps, nothing of the event model used.

    ``C dT/dt = Q(T) − UA (T − T_sur)`` with the thermostat's band; the compressor delivers the nameplate duty,
    and with ``reduce`` no more than ``K_tank_hx (T_reach − T)``.
    """
    T_reach, surroundings = condensing_tank_reach(model), model.T_sur_K - 273.15
    low, high = model.T_tank_w_lower_bound, model.T_tank_w_upper_bound
    tank, heat, on = start, 0.0, True
    for _ in range(int(round(horizon / h))):
        if on and tank >= high:
            on = False
        elif not on and tank <= low:
            on = True
        q = (min(model.hp_capacity, model.K_tank_hx * (T_reach - tank)) if reduce else model.hp_capacity) if on else 0.0
        heat += q * h
        tank += h * (q - model.UA_tank_wall * (tank - surroundings)) / model.C_tank
    return tank, heat


@functools.cache
def _loss_case(extra: tuple, control: str, capacity: float, T0: float, minutes: float, start: float, sizes: tuple):
    """The model, and the largest departure over ``sizes`` from the fine-step integral: [K] and [-] of the heat."""
    horizon, worst_T, worst_Q, end = minutes * 60.0, 0.0, 0.0, None
    for dt in sizes:
        model = _build(
            tmhp.AirSourceHeatPumpBoiler,
            ref="R32",
            outdoor_wet_coil=False,
            hp_capacity=capacity,
            **_LOSS_BAND,
            **dict(extra),
            condensing_limit_control=control,
        )
        T_ref, Q_ref = _fine_step_charge(model, horizon, start, control == "reduce_duty")
        n = int(round(horizon / dt))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            df = model.analyze_dynamic(n * dt, dt, start, np.zeros(n), np.full(n, T0))
        worst_T = max(worst_T, abs(float(df["T_tank_w [°C]"].iloc[-1]) - T_ref))
        worst_Q = max(worst_Q, abs(float(df["Q_ref_tank [W]"].sum() * dt) / Q_ref - 1.0))
        end = T_ref
    return model, worst_T, worst_Q, end


def test_the_table_against_a_fine_step_integral(charging: str) -> None:
    capacity, T0, minutes, start, *sizes = _whole(_block(charging, "That is a statement about the events"), _LOSS_LEAD)
    _states((capacity, T0, minutes, start, *sizes), _LOSS_CASE, "the charge of the table")
    case = (value(capacity) * 1000.0, value(T0), value(minutes), value(start), tuple(value(dt) for dt in sizes))
    caption, rows = _cells(charging, "Against a fine-step integral that uses nothing of the event model")
    assert caption == "" and rows[0] == ["tank loss coefficient (``C_tank / UA``)", '``"stop"``', '``"reduce_duty"``']
    assert len(rows) == 1 + len(_LOSS_TANKS)
    for extra, (label, *cells) in zip(_LOSS_TANKS, rows[1:], strict=True):
        ua, hours = re.fullmatch(rf"{_N} W/K(?:, the default)? \({_N} h\)", label).groups()
        assert ("the default" in label) == (not extra), label
        for control, cell in zip(('"stop"', '"reduce_duty"'), cells, strict=True):
            kelvin, percent = re.fullmatch(rf"{_N} K, {_N} %(?: of heat)?", cell).groups()
            model, worst_T, worst_Q, _ = _loss_case(tuple(extra.items()), control.strip('"'), *case)
            _quotes(ua, model.UA_tank_wall, "loss coefficient")
            _quotes(hours, model.C_tank / model.UA_tank_wall / 3600.0, "C_tank / UA")
            _quotes(kelvin, worst_T, f"{label}, {control}: end temperature")
            _quotes(percent, 100.0 * worst_Q, f"{label}, {control}: heat")
    # "a tank that loses a large part of the compressor's heat (the last row: 3 of 15 kW)"
    lost, of = _sentence_of(
        charging,
        "On the limit the duty itself follows the tank temperature, so a difference in the temperature a step ends at "
        "carries into the next step's heat; a tank that loses a large part of the compressor's heat (the last row: "
        "{} of {} kW) needs short steps with either option.",
    )
    model, _, _, end = _loss_case(tuple(_LOSS_TANKS[-1].items()), "reduce_duty", *case)
    _quotes(of, model.hp_capacity / 1000.0, "nameplate")
    _quotes(lost, model.UA_tank_wall * (end - (model.T_sur_K - 273.15)) / 1000.0, "loss at the end of the charge")


_CHARGE_ENDS = (
    "The charge ends at the hottest tank at which the compressor runs at the duty of the line of *The limit as a duty* "
    "(:func:`tmhp.compressor_envelope.smallest_duty_on_condensing_limit`)."
)
_CHARGING_LIMIT = (
    "With ``Q_min`` for the duty there, that is ``T_reach − Q_min / K_tank_hx`` without frost and "
    "``T_reach − (Q_min + Q_defrost) / (m K_tank_hx)`` on a frosting coil's line."
)
_FLOOR_END = (
    r"The compressor's speed floor\. ``Q_min`` is the smallest duty the compressor runs at continuously "
    r"\(:func:`tmhp\.compressor_envelope\.smallest_continuous_duty`; the probe is the lowest rung of the duty "
    rf"reduction's ladder, {_N} % of the nameplate, so the floor is the one ``analyze_steady`` has: the least duty its "
    r"search finds the speed floor to deliver, ``Q_min \[W\]`` of the probe's off row\)\. "
    rf"The R32 {_N} kW unit at {_N} °C outdoor stops at {_N} °C, found in (\w+) cycle solves\. "
    r"No duty runs above that temperature\."
)
_DISCHARGE_END = (
    r"The discharge limit, where the discharge at the line's duty reaches ``T_dis_max`` before the compressor is down "
    rf"to its lowest speed\. The temperature is then bracketed and halved to {_N} K\. "
    rf"The R32 {_N} kW unit with the wet coil at {_N} °C outdoor stops at {_N} °C, found in {_N} cycle solves: the "
    rf"compressor delivers {_N} kW at {_N} rev/s and discharges at {_N} °C\. "
    r"Above that temperature the line's duty discharges too hot\. "
    r"At some source temperatures a smaller duty, held by the discharge limit, would still run against a slightly "
    rf"warmer tank \({_N} K for that unit without frost, ``defrost=False``, at {_N} °C outdoor\); the model does not "
    r"follow it\."
)
_BOILING = (
    "The search stays where a tank can be: for a refrigerant whose limit lies high enough the smallest "
    "duty would meet the limit above {} °C, and the stop is then the boiling point, as it is without a condensing "
    "limit."
)
_TO_THE_BOILING_POINT = (
    rf"The {_N} kW ASHPB with R600a, ``T_cond_max = {_N} °C``, set points {_N}–{_N} °C and a minimum run time of {_N} s "
    rf"is such a case at {_N} °C outdoor: one {_N} s step from {_N} °C charges on the limit until the boiling point "
    r"stops the compressor \(``hp_stop_reason == \"(\w+)\"``\)\."
)
_KEPT_AT_THE_CUT_OUT = (
    "Its set points are kept as {}–{} °C: at the rating point's {} °C outdoor air the pressure-ratio ceiling holds the "
    "compressor below the limit's duty above the cut-out, so the cap is the cut-out."
)
#: The R600a charge to the boiling point: capacity, T_cond_max, set points, minimum run time, outdoor, step [s], start.
_BOILING_CASE = (15.0, 101.5, 97.0, 100.0, 5000.0, 12.0, 2400.0, 90.0)


def _r600a_steps(T_cond_max, low, high, T0, T_init, dt, n, min_on=0.0):
    """``n`` steps of the dry-coil R600a air-source boiler without a draw: the model and its rows."""
    model = _build(
        tmhp.AirSourceHeatPumpBoiler,
        ref="R600a",
        outdoor_wet_coil=False,
        T_cond_max=T_cond_max,
        T_tank_w_lower_bound=low,
        T_tank_w_upper_bound=high,
        min_on_time_s=min_on,
        condensing_limit_control="reduce_duty",
    )
    state, rows = model.make_initial_state(T_init), []
    supply, surroundings = model.T_sup_w_K - 273.15, model.T_sur_K - 273.15
    for i in range(n):
        inputs = dict(n=i, current_time_s=i * dt, T0=T0, dV_mix_w_out=0.0, T_sup_w=supply, T_sur=surroundings)
        with contextlib.redirect_stdout(io.StringIO()):
            state, row = model.step(state, inputs, dt)
        rows.append(row)
    return model, rows


def test_where_a_charge_gets_to_the_boiling_point(charging: str) -> None:
    from tmhp.compressor_envelope import smallest_duty_on_condensing_limit
    from tmhp.dynamic_context import STOP_BOILING_LIMIT, T_WATER_BOIL_C

    (boiling,) = _sentence_of(charging, _BOILING)
    assert value(boiling) == T_WATER_BOIL_C
    *conditions, name = _in_sentence(charging, _TO_THE_BOILING_POINT)
    _states(conditions, _BOILING_CASE, "the charge to the boiling point")
    capacity, T_cond_max, low, high, min_on, T0, dt, start = conditions
    model, (row,) = _r600a_steps(
        value(T_cond_max), value(low), value(high), value(T0), value(start), value(dt), 1, min_on=value(min_on)
    )
    assert model.hp_capacity == value(capacity) * 1000.0
    # The smallest duty would meet the limit above the boiling point, and that point stops the compressor.
    floor = smallest_duty_on_condensing_limit(
        model, model._frost_free_steady_floor(value(T0)), solve=model._frost_free_steady_cycle(value(T0))
    )
    assert condensing_tank_reach(model) - floor / model.K_tank_hx > T_WATER_BOIL_C
    assert name == STOP_BOILING_LIMIT == row["hp_stop_reason"]
    assert row["reduced_duty_fraction [-]"] > 0.0 and row["reduced_duty_withheld"] is None
    assert row["failure_reason"] == "none" and 99.0 < row["T_tank_w [°C]"] <= T_WATER_BOIL_C
    # At the rating point's outdoor air the pressure ratio leaves no reduced stretch: the cap is the cut-out.
    kept_low, kept_high, reference = _sentence_of(charging, _KEPT_AT_THE_CUT_OUT)
    assert model.charge_limit_reference_C == value(reference)
    _quotes(kept_low, model.T_tank_w_lower_bound, "lower set point kept")
    _quotes(kept_high, model.T_tank_w_upper_bound, "upper set point kept")
    cut = condensing_tank_cutout(model)
    assert model.T_tank_w_upper_bound == pytest.approx(cut)
    warmer = cut + 0.5
    limit = model.K_tank_hx * (condensing_tank_reach(model) - warmer)
    above = _steady(model, T_tank_w=warmer, T0=value(reference), Q_ref_tank=limit)
    assert above["Q_ref_tank [W]"] < limit * (1.0 - DUTY_MATCH_RTOL)
    held = _steady(model, T_tank_w=cut, T0=value(reference), Q_ref_tank=model.hp_capacity)
    assert held["capacity_binding"] == BINDING_PRESSURE_RATIO


def test_where_the_charge_ends(charging: str) -> None:
    import tmhp.air_source_heat_pump_boiler as ashpb

    for sentence in (_CHARGE_ENDS, _CHARGING_LIMIT):
        _in_sentence(charging, re.escape(_flat(sentence)))
    rung, capacity, T0, stop, solves = _whole(_bullet(charging, "The compressor's speed floor."), _FLOOR_END)
    _quotes(rung, 100.0 * _REDUCTION_LADDER[-1], "the probe's rung")
    floors = []
    inner = ashpb.smallest_continuous_duty
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ashpb, "smallest_continuous_duty", lambda *a, **k: (floors.append(1), inner(*a, **k))[1])
        model, _, _ = _r32_steps(62.0, 65.0, value(T0), 61.0, 1200.0, 1, 0.0)
    assert model.hp_capacity == value(capacity) * 1000.0
    assert _line_terms(model) == (1.0, 0.0)  # the 35 °C case: no frost, the first formula
    _quotes(stop, _stop_of(model)[0], "the stop")
    assert len(floors) == _COUNTS[solves], len(floors)
    stop_C, floor_W = _stop_of(model)
    assert _steady(model, T_tank_w=stop_C + 0.05, T0=value(T0), Q_ref_tank=floor_W)["Q_ref_tank [W]"] == 0.0
    # On a frosting coil's line the stop is the second formula; the first would put it elsewhere.
    frosting, checked = _stretch_cycles(_FROST_LINE_CASE[2], _FROST_LINE_CASE[0])
    multiplier, q_defrost = _line_terms(frosting)
    assert multiplier < 1.0 and q_defrost > 0.0
    reach, K, floor = condensing_tank_reach(frosting), frosting.K_tank_hx, frosting._charge_stretch_cache[1]
    T_stop = checked[2][0]
    assert T_stop == pytest.approx(reach - (floor + q_defrost) / (multiplier * K), abs=1e-9)
    assert abs(T_stop - (reach - floor / K)) > 0.1


@functools.cache
def _end_of_the_stretch(T0: float, **extra) -> dict:
    """The end of the default wet-coil R32 unit's stretch at ``T0``, as a 600 s step finds it.

    ``extra`` changes the unit: ``defrost=False`` takes the frost away.

    The end [°C], the duty there [W], the cycle at both, the number of cycle solves the search took, the speed
    floor, and ``warmer(dT)``: whether a duty smaller than the line's runs ``dT`` K above the end.
    """
    import tmhp.air_source_heat_pump_boiler as ashpb
    from tmhp.compressor_envelope import smallest_continuous_duty

    cut = condensing_tank_cutout(_build(tmhp.AirSourceHeatPumpBoiler, ref="R32"))
    kwargs = dict(ref="R32", T_tank_w_lower_bound=cut + 2.0, T_tank_w_upper_bound=cut + 4.0, **extra)
    model = _build(tmhp.AirSourceHeatPumpBoiler, **kwargs)
    assert model.condensing_limit_control == "reduce_duty" and model.outdoor_wet_coil is True
    solved: list = []
    inner, search = model._solve_cycle_at_duty, ashpb.smallest_duty_on_condensing_limit
    solves = []

    def spy(ctx, T_tank_w, q):
        solved.append(ctx)
        return inner(ctx, T_tank_w, q)

    def counted(*args, **kwargs):
        before = len(solved)
        duty = search(*args, **kwargs)
        solves.append(len(solved) - before)
        return duty

    model._solve_cycle_at_duty = spy
    with pytest.MonkeyPatch.context() as patch, contextlib.redirect_stderr(io.StringIO()):
        patch.setattr(ashpb, "smallest_duty_on_condensing_limit", counted)
        model.analyze_dynamic(600.0, 600.0, cut - 0.5, np.zeros(1), np.full(1, T0))
    duty, withheld = model._charge_stretch_cache[1:]
    assert withheld is None and len(solves) == 1, T0
    ctx = solved[0]
    multiplier, q_defrost = _line_terms(model)
    K, zero = multiplier * model.K_tank_hx, condensing_tank_reach(model) - q_defrost / (multiplier * model.K_tank_hx)
    end = zero - duty / K

    def warmer(dT: float) -> bool:
        with contextlib.redirect_stdout(io.StringIO()):
            floor = smallest_continuous_duty(model, lambda q: inner(ctx, end + dT, q))
        return floor is not None and floor <= K * (zero - end - dT)

    with contextlib.redirect_stdout(io.StringIO()):
        cycle = inner(ctx, end, duty)
    knee = zero - model.hp_capacity / K
    return dict(end=end, duty=duty, cycle=cycle, solves=solves[0], model=model, warmer=warmer, knee=knee)


def test_where_the_default_r32_machine_charges_to(page: str) -> None:
    capacity, end, cut_out = _sentence_of(page, _CHARGES_TO)
    model = _build(tmhp.AirSourceHeatPumpBoiler, ref="R32")
    assert model.hp_capacity == value(capacity) * 1000.0
    outdoor = model.charge_limit_reference_C
    with contextlib.redirect_stderr(io.StringIO()):
        df = model.analyze_dynamic(7200.0, 60.0, 50.0, np.zeros(120), np.full(120, outdoor))
    _quotes(end, float(df["T_tank_w [°C]"].max()), "tank charged at the rating point's outdoor air")
    _quotes(cut_out, condensing_tank_cutout(model), "with stop")


def test_where_the_discharge_limit_ends_the_charge(charging: str) -> None:
    """The second end of a charge: the discharge at the line's duty reaches the limit above the speed floor."""
    from tmhp.compressor_envelope import _FLOOR_CLOSE_K

    figures = _whole(_bullet(charging, "The discharge limit, where the discharge at the line's duty"), _DISCHARGE_END)
    closes, capacity, T0, stop, solves, duty, speed, discharge, warmer, warmer_at = figures
    assert value(closes) == _FLOOR_CLOSE_K
    found = _end_of_the_stretch(value(T0))
    model, cycle = found["model"], found["cycle"]
    assert model.hp_capacity == value(capacity) * 1000.0
    _quotes(stop, found["end"], "the end of the stretch")
    assert found["solves"] == value(solves)
    _quotes(duty, found["duty"] / 1000.0, "the duty there")
    assert _runs(cycle)
    _quotes(speed, cycle["cmp_rpm [rpm]"] / 60.0, "compressor speed there")
    assert cycle["cmp_rpm [rpm]"] / 60.0 > model.rps_min + 1.0  # not down to its lowest speed
    _quotes(discharge, cycle["T_ref_cmp_out [°C]"], "discharge temperature there")
    assert model.T_dis_max - 0.1 < cycle["T_ref_cmp_out [°C]"] <= model.T_dis_max + 0.01
    # A smaller duty runs that far above the end, to the digit given, and not farther.
    half = 0.5 * 10.0 ** -decimals(warmer)
    other = _end_of_the_stretch(value(warmer_at), defrost=False)
    assert other["warmer"](value(warmer) - half) and not other["warmer"](value(warmer) + half)
    assert not found["warmer"](half)
    # The knee of the frosting line lies below the nameplate cut-out.
    knee, cut_out, capacity, T0 = _in_sentence(
        charging,
        rf"With frost it lies below it: at {_N} °C against {_N} °C for the {_N} kW R32 unit with the default wet coil at "
        rf"{_N} °C outdoor\.",
    )
    assert model.hp_capacity == value(capacity) * 1000.0
    _quotes(knee, _end_of_the_stretch(value(T0))["knee"], "the knee with frost")
    _quotes(cut_out, condensing_tank_cutout(model), "the nameplate cut-out")


_HOLD_AND_REST = (
    "Run time, starts and timers then describe the same compressor (R32, {} °C outdoor, set points {}–{} °C, kept "
    "as {}–{} °C, both minimum times {} s, three {} s steps from {} °C with a draw of {} L/min of {} °C mixed water: "
    "{} s to the stop at {} °C, {} s of rest, a second run of {} s; without minimum times the same case holds the "
    "tank at the stop, {} s of run time from one start)."
)


def test_the_stop_with_and_without_a_minimum_rest(charging: str) -> None:
    (T0, low, high, kept_low, kept_high, minimum, dt, start, draw, mixed, first, stop, rest, second, held) = (
        _sentence_of(charging, _HOLD_AND_REST)
    )
    _states((T0, low, high, minimum, dt, start, draw, mixed), _REST_CASE, "the stop with a minimum rest")
    case = (value(low), value(high), value(T0), value(start), value(dt), 3, _litres_per_minute(draw))
    model, state, rows = _r32_steps(*case, rest=value(minimum))
    _mixed_water(mixed, model)
    _quotes(kept_low, model.T_tank_w_lower_bound, "lower set point kept")
    _quotes(kept_high, model.T_tank_w_upper_bound, "upper set point kept")
    T_stop, _ = _stop_of(model)
    _quotes(stop, T_stop, "the stop")
    runs = [row["runtime_fraction [-]"] * value(dt) for row in rows]
    # The first run ends at the stop; the second starts in the next step, after the rest, and ends there too.
    assert [row["hp_starts [-]"] for row in rows] == [1, 1, 0]
    assert [row["hp_stop_reason"] for row in rows[:2]] == ["condensing_limit"] * 2 and runs[2] == 0.0
    _quotes(first, runs[0], "the first run")
    _quotes(second, runs[1], "the second run")
    _, after_two, _ = _r32_steps(*case[:5], 2, case[6], rest=value(minimum))
    assert not after_two.hp_running_prev
    rested = 2.0 * value(dt) - runs[0] - runs[1] - after_two.hp_phase_age_s
    _quotes(rest, rested, "the rest")
    assert rested == pytest.approx(value(minimum), abs=1e-6)
    # Without minimum times: one start, the tank held at the stop to the end.
    model, state, rows = _r32_steps(*case)
    assert sum(row["hp_starts [-]"] for row in rows) == 1 and rows[0]["hp_starts [-]"] == 1
    assert all(row["hp_stop_reason"] == "condensing_limit" for row in rows) and state.hp_running_prev
    assert rows[-1]["T_tank_w [°C]"] == pytest.approx(T_stop, abs=1e-5)
    _quotes(held, sum(row["runtime_fraction [-]"] for row in rows) * value(dt), "the hold's run time")


_EXCESS = (
    "A compressor on the limit near the stop runs at its lowest speed, and the cycle there can have a little more "
    "than the duty it is asked for ({} parts in a million for that unit at the stop: asked for {} W, its cycle "
    "delivers {} W)."
)
_BOUND = (
    "What bounds the excess is the {} % within which a cycle counts as delivering the duty asked "
    "(:data:`tmhp.dynamic_context.DUTY_MATCH_RTOL`), so the rates are lowered by at most {} %, and a cycle further "
    "off withholds the step (*Where it applies*)."
)


def test_the_cycle_at_the_stop_and_the_bound_of_its_excess(charging: str) -> None:
    T0, low, high, _, _, _, dt, start, draw, *_ = _sentence_of(charging, _HOLD_AND_REST)
    solved = []
    model, _, rows = _r32_steps(
        value(low),
        value(high),
        value(T0),
        value(start),
        value(dt),
        3,
        _litres_per_minute(draw),
        spy=lambda q, c, T_C: solved.append((q, c, T_C)),
    )
    asked, cycle, T_C = solved[-1]  # the hold of the last step
    assert pytest.approx(_stop_of(model)[0], abs=1e-6) == T_C and rows[-1]["hp_starts [-]"] == 0
    assert cycle["cmp_rpm [rpm]"] == pytest.approx(model.rps_min * 60.0)  # its lowest speed
    ppm, page_asked, delivered = _sentence_of(charging, _EXCESS)
    _quotes(page_asked, asked, "asked at the stop")
    _quotes(delivered, cycle["Q_ref_tank [W]"], "delivered at the stop")
    _quotes(ppm, 1e6 * (cycle["Q_ref_tank [W]"] / asked - 1.0), "excess at the stop")
    rtol, lowered = _sentence_of(charging, _BOUND)
    assert value(rtol) / 100.0 == DUTY_MATCH_RTOL
    _quotes(lowered, 100.0 * (1.0 - 1.0 / (1.0 + DUTY_MATCH_RTOL)), "the largest lowering")


_SETTLES = (
    "If the tank loses more at the stop than ``Q_min`` (a draw), the compressor is not held to that duty: it runs on, "
    "the tank cools, the limit leaves it more, and the tank settles below the stop where the limit's duty is the "
    "loss (R32, {} °C outdoor, set points {}–{} °C, three {} s steps from {} °C with a draw of {} L/min of {} °C "
    "mixed water: the stop is {} °C with {} kW, and the tank settles at {} °C, where the limit leaves {} kW, with "
    "the compressor running throughout)."
)


def test_a_draw_larger_than_the_duty_at_the_stop(charging: str) -> None:
    T0, low, high, dt, start, draw, mixed, stop, duty, settled, leaves = _sentence_of(charging, _SETTLES)
    _states((T0, low, high, dt, start, draw, mixed), _DRAW_CASE, "the draw larger than the duty at the stop")
    model, _, rows = _r32_steps(
        value(low), value(high), value(T0), value(start), value(dt), 3, _litres_per_minute(draw)
    )
    _mixed_water(mixed, model)
    T_stop, floor = _stop_of(model)
    _quotes(stop, T_stop, "the stop")
    _quotes(duty, floor / 1000.0, "the duty at the stop")
    # Running throughout from one start, below the stop, on the limit.
    assert all(row["runtime_fraction [-]"] == 1.0 == row["reduced_duty_fraction [-]"] for row in rows)
    assert [row["hp_starts [-]"] for row in rows] == [1, 0, 0] and rows[-1]["hp_stop_reason"] is None
    last = rows[-1]["T_tank_w [°C]"]
    assert last < T_stop and abs(last - rows[-2]["T_tank_w [°C]"]) < 0.01  # settled
    _quotes(settled, last, "where the tank settles")
    heat = rows[-1]["Q_ref_tank [W]"]
    assert heat == pytest.approx(model.K_tank_hx * (condensing_tank_reach(model) - last), rel=1e-3)  # the limit's duty
    _quotes(leaves, heat / 1000.0, "what the limit leaves")


_COOLING_TO_THE_STOP = (
    "With this heat the {} kW R32 unit at {} °C outdoor (set points {}–{} °C, kept as {}–{} °C, a draw of {} L/min), "
    "cooling from {} °C to its stop of {} °C, ends the step in which it gets there at the stop, and the run has one "
    "start, with {} s, {} s and {} s steps."
)
_THE_HOUR = (
    "The hour of this case delivers {}, {} and {} kJ with {}, {} and {} s steps -- {} % apart -- and ends at the "
    "stop with all three."
)
_ONE_STRETCH = (
    "One stretch is deliberately not the events': the hold of a step in which the tank first cooled to the stop "
    "takes its heat from the balance that closes the step, and so depends on the step length (*Where the charge "
    "ends*; {} % of the heat of an hour in the case measured there)."
)


def test_a_tank_that_cools_to_the_stop(charging: str) -> None:
    capacity, T0, low, high, kept_low, kept_high, draw, start, stop, *sizes = _sentence_of(
        charging, _COOLING_TO_THE_STOP
    )
    _states((capacity, T0, low, high, draw, start, *sizes), _COOLING_CASE, "the tank that cools to the stop")
    *heats, a, b, c, spread = _sentence_of(charging, _THE_HOUR)
    assert [value(dt) for dt in sizes] == [value(a), value(b), value(c)] == [60.0, 600.0, 3600.0]
    delivered = []
    for dt in (value(size) for size in sizes):
        model, state, rows = _r32_steps(
            value(low), value(high), value(T0), value(start), dt, int(round(3600.0 / dt)), _litres_per_minute(draw)
        )
        assert model.hp_capacity == value(capacity) * 1000.0
        _quotes(kept_low, model.T_tank_w_lower_bound, "lower set point kept")
        _quotes(kept_high, model.T_tank_w_upper_bound, "upper set point kept")
        T_stop, _ = _stop_of(model)
        _quotes(stop, T_stop, "the stop")
        assert sum(row["hp_starts [-]"] for row in rows) == 1, dt
        started = next(i for i, row in enumerate(rows) if row["hp_starts [-]"])
        assert all(not row["hp_is_on"] and row["T_tank_w [°C]"] > T_stop for row in rows[:started]), dt
        for row in rows[started:]:  # at the stop from the step in which the tank gets there
            assert row["T_tank_w [°C]"] == pytest.approx(T_stop, abs=1e-6), dt
            assert row["hp_stop_reason"] == "condensing_limit", dt
        assert state.T_tank_w_K - 273.15 == pytest.approx(T_stop, abs=1e-6)
        delivered.append(sum(row["Q_ref_tank [W]"] for row in rows) * dt)
    for cell, heat in zip(heats, delivered, strict=True):
        _quotes(cell, heat / 1000.0, "the heat of the hour [kJ]")
    apart = 100.0 * (max(delivered) - min(delivered)) / min(delivered)
    _quotes(spread, apart, "how far apart the hours are")
    (again,) = _sentence_of(charging, _ONE_STRETCH)
    _quotes(again, apart, "the same case, from the section on the event model")


_QUALIFIES = (
    "The stretch qualifies if all three run, deliver that duty to {} % (:data:`tmhp.dynamic_context.DUTY_MATCH_RTOL`; "
    "where the condensing limit governs, the R32 {} kW unit at {}, {} and {} °C outdoor delivers {} of the duty asked "
    "at the knee and the middle, and {} at the stop, where its compressor runs at its speed floor) and name no limit "
    "but the condensing one."
)
_ASKED_ON_THE_LINE = (
    "So the stretch is qualified before it is used, once per source state "
    "(:func:`tmhp.compressor_envelope.condensing_stretch`): the step's cycle is solved at the knee, at the middle of "
    "the stretch and at the stop, each time asked for the duty of the straight line there (*The limit as a duty*; "
    "with a frosting coil, the line with its one frost correction)."
)
_ONE_NEEDED_IT = (
    "Of the charges of the default machines measured here only that of the R32 GSHPB on ground at {} °C needed it "
    "(*Where the charge ends*)."
)
_DELIVERED_OVER_ASKED = (
    "In the others the cycles delivered {} of the duty asked where the compressor runs above its speed floor, and {} "
    "where it runs at the floor: at the stop, and on the first run of the case with a minimum rest, whose mean water "
    "temperature, {} °C, lies below the stop."
)


def test_what_the_cycles_of_the_stretch_deliver(charging: str) -> None:
    rtol, capacity, *outdoor, along, at_the_stop = _sentence_of(charging, _QUALIFIES)
    _states((capacity, *outdoor), _STRETCH_CASE, "the stretch's cycles")
    assert value(rtol) / 100.0 == DUTY_MATCH_RTOL
    _sentence_of(charging, _ASKED_ON_THE_LINE)
    for T0 in (value(temperature) for temperature in outdoor):
        model, checked = _stretch_cycles(T0)
        assert model.hp_capacity == value(capacity) * 1000.0
        # The duty asked is the straight line's (with frost, the one with its one frost correction).
        multiplier, q_defrost = _line_terms(model)
        reach, K = condensing_tank_reach(model), model.K_tank_hx
        for T_C, asked, _ in checked:
            assert asked == pytest.approx(multiplier * K * (reach - T_C) - q_defrost, rel=1e-9), T0
        for _, asked, cycle in checked[:2]:
            _quotes(along, cycle["Q_ref_tank [W]"] / asked, f"knee and middle at {T0} °C")
            assert not _at_the_speed_floor(cycle)
        _, asked, cycle = checked[2]
        _quotes(at_the_stop, cycle["Q_ref_tank [W]"] / asked, f"the stop at {T0} °C")
        assert _at_the_speed_floor(cycle) and model.rps_min == _R32_RPS_MIN
    # The charges of this page: the hour's charge in the section on the event model stops short of the stop and
    # runs above the speed floor; the case of the minimum rest runs at the floor at the stop and on its first run,
    # below the stop; without minimum times the same case holds at the stop.
    above, at_floor, first_mean = _sentence_of(charging, _DELIVERED_OVER_ASKED)

    def check(cycles: list[tuple[float, bool]], what: str) -> None:
        for ratio, floor in cycles:
            _quotes(at_floor if floor else above, ratio, f"{what}, {'at' if floor else 'above'} the speed floor")

    capacity, T0, start, low, high, *_ = _sentence_of(charging, _EVENT_MODEL)
    charge = (value(capacity) * 1000.0, value(T0), value(start), value(low), value(high))
    _, _, _, cycles, withheld = _hour_of_a_charge(*charge, 60.0)
    assert not withheld and cycles and not any(floor for _, floor in cycles)
    check(list(cycles), "the hour's charge")
    T0, low, high, _, _, minimum, dt, start, draw, *_ = _sentence_of(charging, _HOLD_AND_REST)
    case = (value(low), value(high), value(T0), value(start), value(dt), 3, _litres_per_minute(draw))
    for rest in (value(minimum), 0.0):
        seen: list[tuple[int, float, float, bool]] = []
        model, _, rows = _r32_steps(
            *case,
            rest=rest,
            spy=lambda q, c, T_C, seen=seen: seen.append(
                (len(seen), T_C, c["Q_ref_tank [W]"] / q, _at_the_speed_floor(c))
            ),
        )
        assert all(row["reduced_duty_withheld"] is None for row in rows)
        check([(ratio, floor) for _, _, ratio, floor in seen], f"the case with rest {rest:g} s")
        T_stop, _ = _stop_of(model)
        if rest:
            # The first run, which ends at the stop and rests: its mean lies below the stop, at the floor.
            _, T_first, _, floor = seen[0]
            assert floor and T_first < T_stop
            _quotes(first_mean, T_first, "the first run's mean water temperature")
            assert any(not floor for *_, floor in seen)  # the second run starts lower and runs above the floor
        else:
            assert all(floor for *_, floor in seen)  # held at the stop, at the floor


# ---------------------------------------------------------------------------
# Reduced-duty charging: the hold of the ground-source boiler on cold ground
# ---------------------------------------------------------------------------

_COLD_GROUND = (
    "That is the case of the {} kW R32 unit on undisturbed ground at {} to {} °C, where its stop lies between {} °C (at "
    "{} °C) and {} °C (at {} °C)."
)
_WARMER_GROUND = (
    "From {} °C up the speed floor sets its stop, as it sets that of the default R290 unit on ground at {} to {} °C."
)
#: The end of the paragraph, in front of its table.
_COLD_HOURS = rf" Three hours of the R32 unit from {_N} °C without a draw, on ground at {_N} °C:$"
_COLD_STOP_BELOW = (
    "At such a stop the discharge is on its limit, and the step's own cycle, which runs for a part of the step, can "
    "discharge slightly above it. The compressor then stops at the hottest tank at which the cycle runs, less than {} K "
    'below, and the row says ``hp_stop_reason == "discharge_limit"``.'
)


def _ground_stop(ref: str, Ts: float) -> tuple[float, dict]:
    """The stop [°C] of a default GSHPB in its first step against undisturbed ground at ``Ts``, and the cycle there."""
    model = _build(tmhp.GroundSourceHeatPumpBoiler, ref=ref, Ts=Ts)
    cut, reach = condensing_tank_cutout(model), condensing_tank_reach(model)
    model.T_tank_w_lower_bound, model.T_tank_w_upper_bound = cut + 1.0, reach - 0.3
    found = {}
    inner = model._charge_stretch

    def stretch(ctx):
        Q_min, reason = inner(ctx)
        assert reason is None, (ref, Ts, reason)
        T_stop = reach - Q_min / model.K_tank_hx
        found["stop"] = T_stop, model._solve_cycle_at_duty(ctx, T_stop, Q_min)
        return Q_min, reason

    model._charge_stretch = stretch
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        model.analyze_dynamic(60.0, 60.0, cut + 0.1, np.zeros(1), np.full(1, 10.0))
    T_stop, cycle = found["stop"]
    at_floor = cycle["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_min, rel=1e-4)
    at_limit = cycle["T_ref_cmp_out [°C]"] == pytest.approx(model.T_dis_max, abs=0.011)
    assert at_floor != at_limit, (ref, Ts)
    return T_stop, {"speed floor": at_floor, "discharge limit": at_limit}


def test_what_sets_the_stop_of_the_ground_source_boiler(charging: str) -> None:
    kW, low, high, at_low, T_low, at_high, T_high = _sentence_of(charging, _COLD_GROUND)
    warmer, r290_low, r290_high = _sentence_of(charging, _WARMER_GROUND)
    assert _build(tmhp.GroundSourceHeatPumpBoiler, ref="R32").hp_capacity == value(kW) * 1000.0
    assert _build(tmhp.GroundSourceHeatPumpBoiler).ref == "R290"
    assert (value(low), value(high)) == (value(T_low), value(T_high))
    for quoted, Ts in ((at_low, T_low), (at_high, T_high)):
        stop, by = _ground_stop("R32", value(Ts))
        assert by["discharge limit"], Ts
        _quotes(quoted, stop, f"the stop of the R32 GSHPB on ground at {Ts} °C")
    for ref, Ts in (("R32", value(warmer)), ("R32", 10.0), ("R290", value(r290_low)), ("R290", value(r290_high))):
        assert _ground_stop(ref, Ts)[1]["speed floor"], (ref, Ts)


def test_the_hold_on_cold_ground_depends_on_the_step(charging: str) -> None:
    """Heat and starts of the three hours by step length, with and without a minimum rest time, and where it stops.

    The starts of the 60 s steps without a rest hang on the 0.01 K the discharge limit is held to (119 to 125 on ground
    0.01 K colder to 0.01 K warmer), so they are compared to a tenth; the small counts exactly.
    """
    paragraph = "That is the case of the 8 kW R32 unit on undisturbed ground"
    run = re.search(_COLD_HOURS, _flat(_block(charging, paragraph)).strip())
    assert run, "the run of the table"
    start, Ts = run.groups()
    seconds = 3 * 3600.0
    assert value(_sentence_of(charging, _ONE_NEEDED_IT)[0]) == value(Ts)
    low, high = (value(cell) for cell in _sentence_of(charging, _COLD_GROUND)[1:3])
    assert low <= value(Ts) <= high
    (below,) = _sentence_of(charging, _COLD_STOP_BELOW)
    _, (header, *body) = _cells(charging, paragraph)
    assert header[:2] == ["Steps", "No minimum rest (default)"]
    (rest,) = _whole(header[2], rf"``min_off_time_s={_N}``")
    assert _build(tmhp.GroundSourceHeatPumpBoiler).min_off_time_s == 0.0
    starts = {}
    for cells in body:
        (dt,) = _whole(cells[0], rf"{_N} s")
        for cell, off in ((cells[1], 0.0), (cells[2], value(rest))):
            heat, count = _whole(cell, rf"{_N} kWh of heat, {_N} starts?")
            n = round(seconds / value(dt))
            model = _build(tmhp.GroundSourceHeatPumpBoiler, ref="R32", Ts=value(Ts), min_off_time_s=off)
            stops: dict[int, float] = {}
            inner, reach = model._charge_stretch, condensing_tank_reach(model)

            def stretch(ctx, inner=inner, stops=stops, reach=reach, K=model.K_tank_hx):
                floor, reason = inner(ctx)
                assert reason is None
                stops[ctx.n] = reach - floor / K
                return floor, reason

            model._charge_stretch = stretch
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                df = model.analyze_dynamic(seconds, value(dt), value(start), np.zeros(n), np.full(n, 10.0))
            _quotes(heat, _kwh(df, "Q_ref_tank [W]", value(dt)), f"heat, {dt} s steps, rest {off:g} s")
            starts[value(dt), off] = int(df["hp_starts [-]"].sum())
            assert starts[value(dt), off] == pytest.approx(
                value(count), abs=0.1 * value(count) if value(count) > 10 else 0
            ), (dt, off)
            assert df["reduced_duty_withheld"].isna().all(), (dt, off)
            if (value(dt), off) == (60.0, 0.0):
                tank = df["T_tank_w [°C]"]
                held = [stops[i] - tank[i] for i in df.index[df["hp_stop_reason"] == "discharge_limit"]]
                assert held and min(held) > 0.0 and max(held) < value(below)
    # Without a rest the count follows the step; with one it does not.
    assert len({count for (_, off), count in starts.items() if off}) == 1
    assert max(starts.values()) > 10 * min(starts.values())


# ---------------------------------------------------------------------------
# Reduced-duty charging withheld: the measured cases
# ---------------------------------------------------------------------------

#: The two columns only a ``"reduce_duty"`` model writes.
_REDUCE_ONLY = {"reduced_duty_fraction [-]", "reduced_duty_withheld"}
#: How far apart two runs may be to count as not differing [kWh]: fixed here; the page has to give the same.
_SAME_RUN_KWH = 1e-4


def _reduce_duty_run(cls, kwargs, T_init, T0, horizon, dt, T_source=None):
    """A ``"reduce_duty"`` run without a draw: the model, its rows, and a cycle ``(T, duty asked, row)`` of its check.

    The cycle is the one at the knee, or, where the check ended on the way there, the one that ended it.
    """
    model = _build(cls, **kwargs, condensing_limit_control="reduce_duty")
    asked = []
    ended = []
    inner = model._solve_cycle_at

    def spy(ctx, T_tank_w, Q_delivered=None, **options):
        out = inner(ctx, T_tank_w, Q_delivered, **options)
        asked.append((T_tank_w, Q_delivered, out))
        return out

    model._solve_cycle_at = spy
    if cls is tmhp.AirSourceHeatPumpBoiler:
        frost_terms = model._frost_mean_terms

        def spy_on_the_way(ctx):
            terms = frost_terms(ctx)
            if model._frost_terms_cache is not None and model._frost_terms_cache[2] is not None and not ended:
                T_tank_w, _, out = asked[-1]
                ended.append((T_tank_w, model.hp_capacity, out))
            return terms

        model._frost_mean_terms = spy_on_the_way
    n = int(round(horizon / dt))
    assert n * dt == horizon
    schedule = {} if T_source is None else {"T_source_w_schedule": np.full(n, T_source)}
    with (
        warnings.catch_warnings(),
        contextlib.redirect_stdout(io.StringIO()),
        contextlib.redirect_stderr(io.StringIO()),
    ):
        warnings.simplefilter("ignore")
        df = model.analyze_dynamic(n * dt, dt, T_init, np.zeros(n), np.full(n, T0), **schedule)
    # The first cycle asked for a duty of its own is the check's at the knee.
    knee = next(((T, q, out) for T, q, out in asked if q is not None), None)
    assert not (ended and knee)
    return model, df, ended[0] if ended else knee


def _assert_rows_of_stop(cls, kwargs, model, df, T_init, T0, horizon, dt, T_source=None) -> None:
    """``df`` is the run of a ``"stop"`` model given the band of ``model``: every column of its rows, no tolerance."""
    stop = _build(cls, **kwargs, condensing_limit_control="stop")
    # "stop" caps set points above the cut-out when it is built; the band is set afterwards.
    assert stop.T_tank_w_upper_bound == pytest.approx(condensing_tank_cutout(stop))
    assert stop.T_tank_w_upper_bound < kwargs["T_tank_w_upper_bound"]
    stop.T_tank_w_lower_bound, stop.T_tank_w_upper_bound = model.T_tank_w_lower_bound, model.T_tank_w_upper_bound
    n = int(round(horizon / dt))
    schedule = {} if T_source is None else {"T_source_w_schedule": np.full(n, T_source)}
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        reference = stop.analyze_dynamic(n * dt, dt, T_init, np.zeros(n), np.full(n, T0), **schedule)
    assert set(df.columns) == set(reference.columns) | _REDUCE_ONLY
    pd.testing.assert_frame_equal(df[list(reference.columns)], reference, check_dtype=False, check_exact=True)


_LIST_LEAD = (
    r"Measured without a draw of hot water \(``(\w+)`` zero throughout\)\. The ASHPB cases are the "
    rf"{_N} kW R32 and R290 boilers with the default wet outdoor coil, one hour from {_N} °C; the WSHPB case is the "
    rf"default {_N} kW R290 boiler\. Each of these source states gives the rows of a ``\"stop\"`` model with the "
    r"same band, in every column of those rows and with no tolerance; the band is set on that model after it is "
    r"built, because ``\"stop\"`` caps set points above the cut-out at construction "
    r"\(``tests/test_reduced_duty_charge\.py``, ``tests/test_docs_limits_operating_page\.py``\):"
)
#: The items of the list, in the page's order, each matched whole.
_LIST_ITEMS = (
    (
        "outdoor coil",
        rf"outdoor {_N} °C, (\w+), with an outdoor coil of a fifth of the default conductance \(``LMTD_ou_rated={_N}``\), "
        rf"set points {_N}–{_N} °C\. At the knee \({_N} °C\) that coil, at the fan's largest "
        rf"airflow, lets the cycle deliver {_N} of the {_N} kW the condensing limit would leave, so "
        r"``reduced_duty_withheld == \"(\w+)\"``\. The compressor runs to the nameplate cut-out and holds the tank "
        rf"there, {_N} to {_N} s of run time in the hour: {_N} °C, {_N} kWh of heat and {_N} kWh of electricity, the "
        rf"same to the last digit shown with {_N} s, {_N} s and {_N} s steps;",
    ),
    (
        "pressure ratio",
        rf"outdoor {_N} °C, (\w+), set points {_N}–{_N} °C: on the way to the knee, at {_N} °C, the pressure ratio is "
        rf"at its ceiling ``PR_cycle_max`` of {_N} and the cycle delivers {_N} kW \(``\"(\w+)\"``\); {_N} °C, {_N} kWh "
        rf"and {_N} kWh at the three step sizes;",
    ),
    (
        "discharge limit",
        rf"outdoor {_N} °C, (\w+), set points {_N}–{_N} °C: on the way to the knee, at {_N} °C, the discharge limit "
        rf"``T_dis_max = {_N} °C``, at the set superheat, holds the cycle at {_N} kW \(``\"(\w+)\"``\); {_N} °C, {_N} "
        rf"kWh and {_N} kWh at the three step sizes;",
    ),
    (
        "speed ceiling",
        rf"outdoor {_N} °C, (\w+), with a compressor ceiling of {_N} rev/s \(``rps_max={_N}``\), set points "
        rf"{_N}–{_N} °C: at "
        rf"its ceiling the compressor delivers {_N} kW at the knee \(``\"(\w+)\"``\); {_N} °C, {_N} kWh and {_N} kWh "
        r"at the three step sizes;",
    ),
    (
        "water source",
        rf"the {_N} kW R290 WSHPB with source water at {_N} °C and ``T_dis_max = None``, set points "
        rf"{_N}–{_N} °C \(kept as {_N}–{_N} °C, the charging limit at the reference source\), ten minutes from {_N} "
        rf"°C: the source water's freezing limit leaves {_N} of {_N} kW at the knee \(``\"(\w+)\"``\), and the "
        rf"compressor stays off above the cut-out of {_N} °C in {_N} s steps and in one step alike\. With source "
        rf"water at {_N} °C no cycle runs at the knee, and the key carries the cycle's ``failure_reason``, also "
        r"``\"(\w+)\"``\.",
    ),
)


@functools.cache
def _the_list(page: str) -> tuple[tuple[str, ...], dict[str, tuple[str, ...]], list[float]]:
    """The measured list: the figures of its lead-in, of each item, and the three step sizes of the hour."""
    blocks = _blocks(page)
    (at,) = [i for i, block in enumerate(blocks) if block.startswith("Measured without a draw of hot water")]
    lead = _whole(blocks[at], _LIST_LEAD)
    items = _items(blocks[at + 1])
    assert len(items) == len(_LIST_ITEMS), len(items)
    found = {name: _whole(item, pattern) for (name, pattern), item in zip(_LIST_ITEMS, items, strict=True)}
    steps = [value(size) for size in found["outdoor coil"][-3:]]
    return lead, found, steps


def test_the_lead_in_and_the_step_sizes_of_the_list(charging: str) -> None:
    (draw, capacity, _, water_capacity), _, steps = _the_list(charging)
    # The draw named is the schedule the runs here give as zeros (the fourth argument).
    for cls in (tmhp.AirSourceHeatPumpBoiler, tmhp.WaterSourceHeatPumpBoiler):
        assert list(inspect.signature(cls.analyze_dynamic).parameters)[4] == draw, cls.__name__
    air = _build(tmhp.AirSourceHeatPumpBoiler, ref="R32")
    assert air.hp_capacity == value(capacity) * 1000.0 and air.outdoor_wet_coil is True
    water = _build(tmhp.WaterSourceHeatPumpBoiler)
    assert water.ref == "R290" and water.hp_capacity == value(water_capacity) * 1000.0
    # Three step sizes, different from one another, each a whole number of steps in the hour.
    assert steps == sorted(set(steps)) and len(steps) == 3
    assert all(3600.0 / dt == int(3600.0 / dt) for dt in steps)


_AIR_ITEMS = ("outdoor coil", "pressure ratio", "discharge limit", "speed ceiling")
#: The items whose check ends on the way to the knee.
_ENDED_ON_THE_WAY = ("pressure ratio", "discharge limit")
#: Of the outdoor-coil item: the step (by its place among the three) with the shortest and the longest run time.
_RUN_TIME_ENDS = {2: "shortest", 0: "longest"}


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize("item", _AIR_ITEMS)
def test_an_air_source_case_of_the_list(charging: str, item: str, index: int) -> None:
    (_, capacity, start, _), items, steps = _the_list(charging)
    found, dt = items[item], steps[index]
    knee_T = None
    if item == "outdoor coil":
        outdoor, ref, lmtd, low, high, knee_T, knee_kW, of_kW, label, *rest = found[:-3]
        run_low, run_high, tank, heat, electricity = rest
    elif item == "pressure ratio":
        outdoor, ref, low, high, knee_T, ceiling, knee_kW, label, tank, heat, electricity = found
    elif item == "discharge limit":
        outdoor, ref, low, high, knee_T, limit, knee_kW, label, tank, heat, electricity = found
    else:
        outdoor, ref, speed, speed_again, low, high, knee_kW, label, tank, heat, electricity = found
    kwargs = dict(ref=ref, hp_capacity=value(capacity) * 1000.0)
    if item == "discharge limit":
        assert value(limit) == _build(tmhp.AirSourceHeatPumpBoiler, ref=ref).T_dis_max  # the default limit
        kwargs["T_dis_max"] = value(limit)
    elif item == "speed ceiling":
        assert speed == speed_again
        kwargs["rps_max"] = value(speed)
    elif item == "outdoor coil":
        # "a fifth of the default conductance": the rating point's duty over the log-mean difference.
        default = _build(tmhp.AirSourceHeatPumpBoiler, **kwargs)
        kwargs["LMTD_ou_rated"] = value(lmtd)
        coil = _build(tmhp.AirSourceHeatPumpBoiler, **kwargs)
        assert coil.UA_ou_rated == pytest.approx(0.2 * default.UA_ou_rated, rel=1e-6)
    kwargs.update(T_tank_w_lower_bound=value(low), T_tank_w_upper_bound=value(high))
    model, df, (T, asked, cycle) = _reduce_duty_run(
        tmhp.AirSourceHeatPumpBoiler, kwargs, value(start), value(outdoor), 3600.0, dt
    )
    assert set(df["reduced_duty_withheld"].dropna()) == {label} and (df["reduced_duty_fraction [-]"] == 0).all()
    assert asked == pytest.approx(model.hp_capacity, rel=1e-12)  # the nameplate duty at the knee
    assert model._frost_terms_cache[2] == (label if item in _ENDED_ON_THE_WAY else None)
    if knee_T is not None:
        _quotes(knee_T, T, "tank temperature of the cycle")
    if item == "outdoor coil":
        _quotes(of_kW, asked / 1000.0, "the condensing limit's duty at the knee")
        assert cycle["capacity_binding"] == label
        assert bool(cycle["ou_fan_flow_max_limit"]) and not bool(cycle["ou_fan_flow_min_limit"])  # largest airflow
    elif item == "pressure ratio":
        assert cycle["capacity_binding"] == label and model.PR_cycle_max == value(ceiling)
        assert _pressure_ratio(cycle) == pytest.approx(model.PR_cycle_max, rel=1e-3)
    elif item == "discharge limit":
        assert cycle["capacity_binding"] == label
        # The duty search resolves 1 % of the duty: the discharge is at the limit to a few tenths of a kelvin.
        assert model.T_dis_max - 0.5 < cycle["T_ref_cmp_out [°C]"] <= model.T_dis_max + 0.01
    else:  # held at the speed ceiling: no other limit named
        assert label == BINDING_COMPRESSOR and cycle.get("capacity_binding") is None
        assert cycle["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_max)
    _quotes(knee_kW, cycle["Q_ref_tank [W]"] / 1000.0, "duty the cycle delivers")
    # The compressor runs to the nameplate cut-out and holds the tank there. An hour in one step ends a little
    # below it: the tank gives its heat loss for the whole hour and no later step makes it up.
    _quotes(tank, float(df["T_tank_w [°C]"].max()), f"tank, {dt:g} s steps")
    below = condensing_tank_cutout(model) - float(df["T_tank_w [°C]"].max())
    if len(df) > 1:
        assert below == pytest.approx(0.0, abs=0.005)
    else:
        assert 0.0 < below < 0.01
    assert "condensing_limit" in set(df["hp_stop_reason"].dropna())
    _quotes(heat, _kwh(df, "Q_ref_tank [W]", dt), f"heat, {dt:g} s steps")
    _quotes(electricity, _kwh(df, "E_tot [W]", dt), f"electricity, {dt:g} s steps")
    if item == "outdoor coil":
        run_time = float(df["runtime_fraction [-]"].sum() * dt)
        _within(run_low, run_high, run_time, f"run time in the hour, {dt:g} s steps")
        if index in _RUN_TIME_ENDS:
            end = run_low if _RUN_TIME_ENDS[index] == "shortest" else run_high
            _quotes(end, run_time, f"{_RUN_TIME_ENDS[index]} run time in the hour")
    _assert_rows_of_stop(tmhp.AirSourceHeatPumpBoiler, kwargs, model, df, value(start), value(outdoor), 3600.0, dt)


def test_the_water_source_case_of_the_list(charging: str) -> None:
    (*_, water_capacity), items, _ = _the_list(charging)
    (
        capacity,
        source,
        low,
        high,
        kept_low,
        kept_high,
        start,
        knee_kW,
        of_kW,
        label,
        cut_out,
        short,
        colder,
        label_colder,
    ) = items["water source"]
    assert capacity == of_kW == water_capacity
    horizon = 600.0  # "ten minutes", in steps of the size given and in one step
    assert 0.0 < value(short) < horizon and horizon / value(short) == int(horizon / value(short))
    kwargs = dict(T_dis_max=None, T_tank_w_lower_bound=value(low), T_tank_w_upper_bound=value(high))
    for dt in (value(short), horizon):
        model, df, (T, asked, cycle) = _reduce_duty_run(
            tmhp.WaterSourceHeatPumpBoiler, kwargs, value(start), 7.0, horizon, dt, value(source)
        )
        assert model.ref == "R290" and model.T_dis_max is None
        assert model.T_tank_w_upper_bound < value(high)  # kept below the set point asked for
        _quotes(kept_low, model.T_tank_w_lower_bound, "kept lower set point")
        _quotes(kept_high, model.T_tank_w_upper_bound, "kept upper set point")
        _quotes(cut_out, condensing_tank_cutout(model), "cut-out")
        assert value(start) > condensing_tank_cutout(model)
        _quotes(of_kW, model.hp_capacity / 1000.0, "nameplate")
        assert asked == pytest.approx(model.hp_capacity, rel=1e-12) and cycle["capacity_binding"] == label
        _quotes(knee_kW, cycle["Q_ref_tank [W]"] / 1000.0, "duty left by the freezing limit")
        assert set(df["reduced_duty_withheld"].dropna()) == {label}
        assert (df["Q_ref_tank [W]"] == 0.0).all()  # off above the cut-out throughout
        _assert_rows_of_stop(
            tmhp.WaterSourceHeatPumpBoiler, kwargs, model, df, value(start), 7.0, horizon, dt, value(source)
        )
    _, df, (_, _, cycle) = _reduce_duty_run(
        tmhp.WaterSourceHeatPumpBoiler, kwargs, value(start), 7.0, horizon, horizon, value(colder)
    )
    assert not _runs(cycle) and cycle["failure_reason"] == label_colder
    assert set(df["reduced_duty_withheld"].dropna()) == {label_colder}


# ---------------------------------------------------------------------------
# Reduced-duty charging: the verdict per whole degree of the source
# ---------------------------------------------------------------------------


@functools.cache
def _verdict(
    ref: str,
    T0: float,
    rps_max: float | None = None,
    frost: bool = True,
    wet: bool = True,
    other_run: bool = False,
) -> tuple[str | None, dict]:
    """What withholds reduced-duty charging at one outdoor temperature (``None``: it qualifies), and a cycle of the check.

    One 600 s step from 0.5 K below the cut-out, set points 2 and 4 K above
    it (``other_run``: two 300 s steps from 2 K below, set points 1 and 3 K
    above): the stretch is checked on that step, and the model keeps the
    verdict of the outdoor state (``_charge_stretch_cache``: the state,
    ``Q_min``, the reason). The cycle is the knee's, or the one on the way to
    it that ended the check (:func:`_reduce_duty_run`). The default wet coil
    unless ``wet`` is false, at the frost model's humidity.
    """
    extra: dict = {} if rps_max is None else {"rps_max": rps_max}
    if not frost:
        extra["defrost"] = False
    if not wet:
        extra["outdoor_wet_coil"] = False
    cut = condensing_tank_cutout(_build(tmhp.AirSourceHeatPumpBoiler, ref=ref, **extra))
    below, above, dt = (2.0, 1.0, 300.0) if other_run else (0.5, 2.0, 600.0)
    kwargs = dict(ref=ref, T_tank_w_lower_bound=cut + above, T_tank_w_upper_bound=cut + above + 2.0, **extra)
    model, _, (_, asked, cycle) = _reduce_duty_run(tmhp.AirSourceHeatPumpBoiler, kwargs, cut - below, T0, 600.0, dt)
    assert model.outdoor_wet_coil is wet and (model.defrost is not None) is frost
    assert asked == pytest.approx(model.hp_capacity, rel=1e-12)
    assert model._charge_stretch_cache is not None, (ref, T0)
    Q_min, reason = model._charge_stretch_cache[1:]
    assert (Q_min is None) is (reason is not None), (ref, T0)
    return reason, cycle


@functools.cache
def _water_verdict(T_source: float) -> tuple[str | None, dict]:
    """The same for the default water-source boiler, at one source water temperature."""
    cut = condensing_tank_cutout(_build(tmhp.WaterSourceHeatPumpBoiler))
    kwargs = dict(T_tank_w_lower_bound=cut + 2.0, T_tank_w_upper_bound=cut + 4.0)
    model, _, (_, asked, cycle) = _reduce_duty_run(
        tmhp.WaterSourceHeatPumpBoiler, kwargs, cut - 0.5, 7.0, 600.0, 600.0, T_source
    )
    assert asked == pytest.approx(model.hp_capacity, rel=1e-12)
    return model._charge_stretch_cache[2], cycle


def _ground_verdict(Ts: float) -> str | None:
    """The same for the default ground-source boiler, in its first step against undisturbed ground at ``Ts``."""
    cut = condensing_tank_cutout(_build(tmhp.GroundSourceHeatPumpBoiler, Ts=Ts))
    model = _build(
        tmhp.GroundSourceHeatPumpBoiler,
        Ts=Ts,
        condensing_limit_control="reduce_duty",
        T_tank_w_lower_bound=cut + 2.0,
        T_tank_w_upper_bound=cut + 4.0,
    )
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        model.analyze_dynamic(600.0, 600.0, cut - 0.5, np.zeros(1), np.full(1, 7.0))
    assert model._charge_stretch_cache is not None, Ts
    return model._charge_stretch_cache[2]


_RANGE = rf"{_N} to {_N} °C|{_N} °C"


def _degrees(cell: str) -> list[tuple[float, float]]:
    """The cell, which has to be ``none`` or nothing but ranges ``a to b °C`` and single degrees ``a °C``."""
    if cell == "none":
        return []
    _whole(cell, rf"(?:{_RANGE})(?:, (?:{_RANGE}))*")
    ranges = []
    for a, b, single in re.findall(_RANGE, _flat(cell)):
        if single:
            ranges.append((value(single), value(single)))
        else:
            assert value(a) < value(b), cell
            ranges.append((value(a), value(b)))
    return ranges


def _tiled(ranges: list[tuple[float, float]], low: float, high: float) -> None:
    """The ranges cover every whole degree from ``low`` to ``high`` once."""
    assert ranges and low < high, (ranges, low, high)
    ranges = sorted(ranges)
    assert ranges[0][0] == low and ranges[-1][1] == high, ranges
    for (_, b), (c, _) in zip(ranges, ranges[1:], strict=False):
        assert c == b + 1.0, ranges


_TABLE_INTRO = (
    r"Which source states those are depends on the machine\. The verdict is the stretch check's, so it depends on "
    r"the machine and the source state alone, not on the step, the tank temperature or the set points\. The tables "
    r"below give it for the default machines on the default compressor map at every whole degree of the source in "
    r"the range named; the ASHPB has the default wet outdoor coil and frost correction at the default "
    rf"outdoor humidity of {_N} % \(``tests/test_docs_limits_operating_page\.py`` solves the degrees on both sides "
    r"of each edge\)\. They say nothing about temperatures outside those ranges or about other humidities\. With the "
    r"dry outdoor coil \(``outdoor_wet_coil=False``\) the R290 edges are the same and the R32 ones are others; the "
    r"second table gives them\."
)
_AIR_TABLE = "ASHPB, outdoor air from"
#: A row of the air-source table: the verdict, and whether no cycle runs at the knee.
_VERDICT_ROW = r'qualifies|withheld, ``"(\w+)"``(?: \(no cycle at the (knee)\))?'


@functools.cache
def _air_table(page: str) -> tuple[float, float, float, dict[str, dict[str | None, list]], frozenset[str]]:
    """The air-source table: capacity, outdoor range, per refrigerant the ranges of each verdict, and no-cycle rows.

    The no-cycle rows are those without a cycle at the knee.
    """
    caption, (header, *rows) = _cells(page, _AIR_TABLE)
    capacity, low, high = _whole(caption, rf"The {_N} kW ASHPB, outdoor air from {_N} to {_N} °C")
    assert header == ["verdict", "R290", "R32"]
    verdicts: dict[str, dict[str | None, list]] = {ref: {} for ref in header[1:]}
    no_cycle = set()
    for label, *cells in rows:
        verdict, without_cycle = _whole(label, _VERDICT_ROW)
        assert verdict not in verdicts["R290"], label  # one row per verdict
        if without_cycle:
            no_cycle.add(verdict)
        for ref, cell in zip(header[1:], cells, strict=True):
            verdicts[ref][verdict] = _degrees(cell)
    return value(capacity), value(low), value(high), verdicts, frozenset(no_cycle)


def _band_of(verdicts: dict, verdict: str | None) -> tuple[float, float]:
    """The one range of a verdict."""
    ((low, high),) = verdicts[verdict]
    return low, high


def test_the_conditions_of_the_tables(charging: str) -> None:
    (humidity,) = _whole(_block(charging, "Which source states those are depends on the machine."), _TABLE_INTRO)
    _, _, _, verdicts, _ = _air_table(charging)
    for ref in ("R290", "R32"):
        model = _build(tmhp.AirSourceHeatPumpBoiler, ref=ref)
        assert model.outdoor_wet_coil is True and model.defrost is not None
        _quotes(humidity, model.defrost.RH_out * 100.0, "default outdoor humidity")
        # Not on the step, the tank temperature or the set points: another run, the same verdicts.
        for verdict, ranges in verdicts[ref].items():
            if not ranges:
                continue
            T0 = ranges[0][1]
            assert _verdict(ref, T0, other_run=True)[0] == verdict == _verdict(ref, T0)[0], (ref, T0)
    # The dry coil's edges: R290's are the same, and this degree qualifies for R32 with the wet coil only.
    for ranges in verdicts["R290"].values():
        for T0 in {T for degrees in ranges for T in degrees}:
            assert _verdict("R290", T0, wet=False)[0] == _verdict("R290", T0)[0], T0
    T0 = -1.0
    assert any(low <= T0 <= high for low, high in verdicts["R32"][None])
    assert _verdict("R32", T0)[0] is None and _verdict("R32", T0, wet=False)[0] is not None


@pytest.mark.parametrize("ref", ["R290", "R32"])
def test_the_per_degree_table_of_the_air_source_boilers(charging: str, ref: str) -> None:
    """Every whole degree has one verdict, and the degrees on both sides of each edge have the verdict given."""
    capacity, low, high, verdicts, no_cycle = _air_table(charging)
    assert _build(tmhp.AirSourceHeatPumpBoiler, ref=ref).hp_capacity == capacity * 1000.0
    _tiled([r for ranges in verdicts[ref].values() for r in ranges], low, high)
    for verdict, ranges in verdicts[ref].items():
        for a, b in ranges:
            for T0 in (a, b):
                withheld, cycle = _verdict(ref, T0)
                assert withheld == verdict, (ref, T0)
                if verdict in no_cycle:
                    assert not _runs(cycle) and cycle["failure_reason"] == verdict, (ref, T0)
                elif verdict is not None:
                    assert _runs(cycle) and cycle["capacity_binding"] == verdict, (ref, T0)
                else:
                    assert _runs(cycle), (ref, T0)
                    assert cycle["Q_ref_tank [W]"] == pytest.approx(capacity * 1000.0, rel=DUTY_MATCH_RTOL)


_FROST_PARAGRAPH = (
    rf"From {_N} to {_N} °C the discharge limit sets the end of the R32 unit's stretch \({_N} °C at {_N} °C, {_N} °C "
    rf"at {_N} °C\), from {_N} °C up the speed floor does\. "
    rf"From {_N} to {_N} °C the discharge limit holds a cycle of the check below the nameplate duty, at the knee or "
    rf"on the way to it \({_N} kW at {_N} °C, {_N} kW at {_N} °C\), and colder than that the first cycle on the way "
    r"does not run\. For the R290 unit it is the pressure ratio at its ceiling that holds such a cycle in cold air "
    rf"\({_N} kW at {_N} °C, {_N} kW at {_N} °C\)\. Where the first cycle does not run the verdict is its "
    r"``failure_reason``\. "
    r"Below the cut-out the pressure ratio or the discharge limit then stops the compressor or keeps it off, and "
    rf"the tank does not get to the cut-out\. The R290 unit at {_N} °C, set points "
    rf"{_N}–{_N} °C, one hour from {_N} °C without a draw, stops at {_N} °C in {_N} s steps and in {_N} s steps, and "
    r"its rows carry the ``hp_stop_reason`` "
    rf"``\"(\w+)\"`` and no ``reduced_duty_withheld``\. A tank above the cut-out of {_N} °C, where the compressor "
    r"stays off while the call stands, has ``reduced_duty_withheld == \"(\w+)\"``\."
)


#: One phrase of each of the paragraphs that ``_FROST_PARAGRAPH`` reads as one text, in their order.
_FROST_PARAGRAPHS = (
    "the discharge limit sets the end of the R32 unit's stretch",
    "Where the first cycle does not run the verdict is",
)


@functools.cache
def _frost_paragraph(page: str) -> tuple[str, ...]:
    return _whole(" ".join(_flat(_block(page, anchor)) for anchor in _FROST_PARAGRAPHS), _FROST_PARAGRAPH)


def _held(ref: str, T0: float, label: str, capacity: float) -> dict:
    """The cycle that ended the check at ``T0``: it runs, bound by ``label`` below the nameplate duty."""
    withheld, cycle = _verdict(ref, T0)
    assert withheld == label and _runs(cycle) and cycle["capacity_binding"] == label, (ref, T0)
    assert cycle["Q_ref_tank [W]"] < (1.0 - DUTY_MATCH_RTOL) * capacity * 1000.0, (ref, T0)
    return cycle


def test_what_withholds_it_in_the_air_source_table(charging: str) -> None:
    """The paragraph after the table: which cycle of the check withholds each band, and the duty it delivers."""
    (
        end_low,
        end_high,
        end_at_low,
        at_low,
        end_at_high,
        at_high,
        floor_from,
        discharge_low,
        discharge_high,
        discharge_kW_low,
        discharge_at_low,
        discharge_kW_high,
        discharge_at_high,
        ratio_kW_high,
        ratio_at_high,
        ratio_kW_low,
        ratio_at_low,
    ) = _frost_paragraph(charging)[:17]
    capacity, _, _, verdicts, no_cycle_rows = _air_table(charging)
    # R32, from the coldest qualifying degree: what sets the end of the stretch, the discharge limit or the speed floor.
    assert value(end_low) == value(at_low) == _band_of(verdicts["R32"], None)[0]
    assert value(end_low) < value(end_high) == value(at_high) == value(floor_from) - 1.0
    for T0, end in ((value(end_low), end_at_low), (value(end_high), end_at_high), (value(floor_from), None)):
        found = _end_of_the_stretch(T0)
        rps, at_the_limit = found["cycle"]["cmp_rpm [rpm]"] / 60.0, found["cycle"]["T_ref_cmp_out [°C]"]
        if end is not None:
            _quotes(end, found["end"], f"the end of the stretch at {T0:g} °C")
            # Just below the degree where the speed floor takes over the speed is close to it, but not on it.
            assert rps > found["model"].rps_min + 0.1 and at_the_limit > found["model"].T_dis_max - 0.1, T0
        else:
            assert rps == pytest.approx(found["model"].rps_min, abs=1e-3), T0
    # R32: the discharge band, the duties at both ends, and no cycle colder than it.
    band = _band_of(verdicts["R32"], BINDING_DISCHARGE)
    assert band == (value(discharge_low), value(discharge_high))
    assert (value(discharge_at_low), value(discharge_at_high)) == band
    for kW, T0 in ((discharge_kW_low, band[0]), (discharge_kW_high, band[1])):
        cycle = _held("R32", T0, BINDING_DISCHARGE, capacity)
        _quotes(kW, cycle["Q_ref_tank [W]"] / 1000.0, f"R32 duty at {T0:g} °C")
    colder = [r for verdict in no_cycle_rows for r in verdicts["R32"][verdict]]
    assert colder and max(b for _, b in colder) == band[0] - 1.0
    assert not verdicts["R32"][BINDING_PRESSURE_RATIO]
    # R290, colder than it qualifies: the pressure ratio at its ceiling, then no cycle.
    model = _build(tmhp.AirSourceHeatPumpBoiler)
    ratio, none = (_band_of(verdicts["R290"], v) for v in (BINDING_PRESSURE_RATIO, "pr_above_max"))
    assert none[1] == ratio[0] - 1.0 and ratio[1] == min(a for a, _ in verdicts["R290"][None]) - 1.0
    assert (value(ratio_at_low), value(ratio_at_high)) == ratio
    for kW, T0 in ((ratio_kW_low, ratio[0]), (ratio_kW_high, ratio[1])):
        cycle = _held("R290", T0, BINDING_PRESSURE_RATIO, capacity)
        assert _pressure_ratio(cycle) == pytest.approx(model.PR_cycle_max, rel=1e-3), T0
        _quotes(kW, cycle["Q_ref_tank [W]"] / 1000.0, f"R290 duty at {T0:g} °C")
    # Where the first cycle does not run: the verdict is its failure reason.
    for ref in ("R290", "R32"):
        for verdict in no_cycle_rows:
            for a, b in verdicts[ref][verdict]:
                for T0 in (a, b):
                    withheld, cycle = _verdict(ref, T0)
                    assert withheld == verdict and not _runs(cycle) and cycle["failure_reason"] == verdict


def test_the_rows_where_no_cycle_runs_at_the_knee(charging: str) -> None:
    """Below the cut-out the pressure ratio stops the compressor, in short steps and in long ones."""
    outdoor, low, high, start, stopped, short, long, stop, cut_out, no_cycle = _frost_paragraph(charging)[17:]
    _, _, _, verdicts, no_cycle_rows = _air_table(charging)
    coldest, warmest = _band_of(verdicts["R290"], no_cycle)
    assert no_cycle in no_cycle_rows and coldest <= value(outdoor) <= warmest
    kwargs = dict(ref="R290", T_tank_w_lower_bound=value(low), T_tank_w_upper_bound=value(high))
    # Stopped by the pressure ratio below the cut-out, whatever the step; the cut-out never acts.
    assert value(short) < value(long)
    for dt in (value(short), value(long)):
        model, df, _ = _reduce_duty_run(tmhp.AirSourceHeatPumpBoiler, kwargs, value(start), value(outdoor), 3600.0, dt)
        cut = condensing_tank_cutout(model)
        _quotes(stopped, float(df["T_tank_w [°C]"].max()), f"tank where the pressure ratio stops it, {dt:g} s steps")
        assert float(df["T_tank_w [°C]"].max()) < cut - 0.1
        assert set(df["hp_stop_reason"].dropna()) == {stop} and df["reduced_duty_withheld"].isna().all()
    _quotes(cut_out, cut, "cut-out")
    # A tank above the cut-out, with the call standing: off, with the verdict.
    above = cut + 0.5
    assert above < model.T_tank_w_lower_bound
    _, df, _ = _reduce_duty_run(tmhp.AirSourceHeatPumpBoiler, kwargs, above, value(outdoor), 600.0, 600.0)
    assert (df["Q_ref_tank [W]"] == 0.0).all() and set(df["reduced_duty_withheld"].dropna()) == {no_cycle}


def test_the_source_boiler_table(charging: str) -> None:
    """The 8 kW water- and ground-source boilers: verdicts on both sides of each edge, and the knee duties."""
    caption, (header, water, ground) = _cells(charging, ".. list-table:: The 8 kW")
    capacity, ref = _whole(caption, rf"The {_N} kW (\w+) WSHPB and GSHPB")
    assert header == ["machine (source, range)", "qualifies", "withheld"]
    for cls in (tmhp.WaterSourceHeatPumpBoiler, tmhp.GroundSourceHeatPumpBoiler):
        model = _build(cls)
        assert model.ref == ref and model.hp_capacity == value(capacity) * 1000.0, cls.__name__
    # Water source.
    low, high = _whole(water[0], rf"WSHPB \(source water, {_N} to {_N} °C\)")
    ((qualifies_low, qualifies_high),) = _degrees(water[1])
    withheld_low, withheld_high, label, knee_kW, of_kW, at, colder_kW, colder_at, no_cycle_at = _whole(
        water[2],
        rf"{_N} to {_N} °C \(``\"(\w+)\"``: {_N} of {_N} kW at the knee at {_N} °C, {_N} kW at {_N} °C, no cycle at "
        rf"{_N} °C\)",
    )
    ranges = {None: (qualifies_low, qualifies_high), label: (value(withheld_low), value(withheld_high))}
    _tiled(list(ranges.values()), value(low), value(high))
    for verdict, (a, b) in ranges.items():
        for T in (a, b):
            assert _water_verdict(T)[0] == verdict, T
    assert value(at) == value(withheld_high) and value(of_kW) == value(capacity)
    assert value(withheld_low) <= value(no_cycle_at) < value(colder_at) < value(at)
    for kW, T in ((knee_kW, at), (colder_kW, colder_at)):
        cycle = _water_verdict(value(T))[1]
        assert _runs(cycle) and cycle["capacity_binding"] == label
        _quotes(kW, cycle["Q_ref_tank [W]"] / 1000.0, f"knee duty with source water at {T} °C")
    cycle = _water_verdict(value(no_cycle_at))[1]
    assert not _runs(cycle) and cycle["failure_reason"] == label
    # Ground source.
    low, high = _whole(ground[0], rf"GSHPB \(undisturbed ground, {_N} to {_N} °C\)")
    assert _degrees(ground[1]) == [(value(low), value(high))] and ground[2] == "none"
    for Ts in (value(low), value(high)):
        assert _ground_verdict(Ts) is None, Ts


# ---------------------------------------------------------------------------
# Reduced-duty charging: what qualifying adds over "stop"
# ---------------------------------------------------------------------------


def _one_hour(cls, control: str, low: float, high: float, source: float, dt: float, **extra):
    """One hour from 50 °C without a draw of a model built with ``control`` and these set points."""
    if cls is tmhp.GroundSourceHeatPumpBoiler:
        extra["Ts"] = source
    model = _build(cls, condensing_limit_control=control, T_tank_w_lower_bound=low, T_tank_w_upper_bound=high, **extra)
    n = int(round(3600.0 / dt))
    schedule = {"T_source_w_schedule": np.full(n, source)} if cls is tmhp.WaterSourceHeatPumpBoiler else {}
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        df = model.analyze_dynamic(3600.0, dt, 50.0, np.zeros(n), np.full(n, source), **schedule)
    return model, df


def _against_stop(cls, low: float, high: float, source: float, dt: float, **extra):
    """The ``"reduce_duty"`` model and its rows, and the rows of ``"stop"``, both built with the same set points."""
    reduce_model, reduce_rows = _one_hour(cls, "reduce_duty", low, high, source, dt, **extra)
    stop_model, stop_rows = _one_hour(cls, "stop", low, high, source, dt, **extra)
    # "which it caps at the cut-out"
    assert stop_model.T_tank_w_upper_bound == pytest.approx(condensing_tank_cutout(stop_model))
    assert stop_model.T_tank_w_upper_bound < high
    assert (reduce_model.T_tank_w_lower_bound, reduce_model.T_tank_w_upper_bound) == (low, high)
    return reduce_model, reduce_rows, stop_rows


_WHAT_QUALIFYING_ADDS = (
    r"What qualifying adds, against a ``\"stop\"`` model built with the same set points \(which it caps at the "
    rf"cut-out\), one hour from {_N} °C without a draw in {_N} s steps, set points {_N}–{_N} °C for R32 and "
    rf"{_N}–{_N} °C for R290: with outdoor air, source water or undisturbed ground at {_N} °C the charge goes on to "
    rf"the upper set point, and the hour ends {_N} K warmer and delivers {_N} kWh more \({_N} kW units\) or {_N} kWh "
    rf"more \({_N} kW units\)\. Where the stretch ends below the upper set point, as in warm air, it adds less: the "
    rf"R32 unit at {_N} °C outdoor stops at the end of the stretch, {_N} °C, and ends the hour {_N} K warmer with "
    rf"{_N} kWh more\. Where it is withheld the run differs from that ``\"stop\"`` model only by the band it keeps\. "
    r"Where the compressor gets to the cut-out the call stands, and the compressor holds the tank there instead of "
    rf"letting it cool: {_N} to {_N} kWh more\. Where it does not \(``\"(\w+)\"``, ``\"(\w+)\"`` at {_N} °C and "
    rf"colder, and source water at {_N} °C and colder\), the two runs differ by less than {_N} kWh in heat and in "
    r"electricity\."
)
_ADDS_NAMES = (
    "start",
    "dt",
    "low32",
    "high32",
    "low290",
    "high290",
    "source",
    "warmer",
    "more_a",
    "units_a",
    "more_b",
    "units_b",
    "warm_outdoor",
    "stops_at",
    "warm_warmer",
    "warm_more",
    "least",
    "most",
    "no_cycle",
    "no_cycle_discharge",
    "colder_air",
    "colder_water",
    "bound",
)


@functools.cache
def _what_qualifying_adds(page: str) -> dict[str, str]:
    """The figures of the paragraph on what qualifying adds, by name; the paragraph is matched whole."""
    found = _whole(_block(page, "What qualifying adds, against a"), _WHAT_QUALIFYING_ADDS)
    figures = dict(zip(_ADDS_NAMES, found, strict=True))
    assert value(figures["start"]) == 50.0  # _one_hour starts there
    return figures


def _band(figures: dict[str, str], ref: str) -> tuple[float, float]:
    suffix = {"R32": "32", "R290": "290"}[ref]
    return value(figures["low" + suffix]), value(figures["high" + suffix])


def _more_for(figures: dict[str, str], capacity: float) -> str:
    """The extra heat the page gives for units of this capacity [W]."""
    found = [figures["more_" + k] for k in ("a", "b") if value(figures["units_" + k]) * 1000.0 == capacity]
    assert len(found) == 1, (capacity, figures["units_a"], figures["units_b"])
    return found[0]


_QUALIFYING = {
    "ASHPB R32": (tmhp.AirSourceHeatPumpBoiler, {"ref": "R32"}),
    "ASHPB R290": (tmhp.AirSourceHeatPumpBoiler, {"ref": "R290"}),
    "WSHPB R290": (tmhp.WaterSourceHeatPumpBoiler, {}),
    "GSHPB R290": (tmhp.GroundSourceHeatPumpBoiler, {}),
}


@pytest.mark.parametrize("machine", list(_QUALIFYING))
def test_what_qualifying_adds(charging: str, machine: str) -> None:
    figures = _what_qualifying_adds(charging)
    cls, extra = _QUALIFYING[machine]
    model = _build(cls, **extra)
    assert machine.endswith(model.ref)
    step, band = value(figures["dt"]), _band(figures, model.ref)
    reduce_model, red, stop = _against_stop(cls, *band, value(figures["source"]), step, **extra)
    assert (red["reduced_duty_fraction [-]"] > 0).any() and red["reduced_duty_withheld"].isna().all()
    # "the charge goes on to the upper set point"
    assert float(red["T_tank_w [°C]"].max()) == pytest.approx(band[1], abs=0.02)
    warmer = float(red["T_tank_w [°C]"].iloc[-1] - stop["T_tank_w [°C]"].iloc[-1])
    _quotes(figures["warmer"], warmer, f"{machine}: warmer at the end of the hour")
    more = _kwh(red, "Q_ref_tank [W]", step) - _kwh(stop, "Q_ref_tank [W]", step)
    _quotes(_more_for(figures, reduce_model.hp_capacity), more, f"{machine}: more heat")


def test_what_qualifying_adds_in_warm_air(charging: str) -> None:
    """Where the stretch ends below the upper set point: the tank stops at the end of the stretch."""
    figures = _what_qualifying_adds(charging)
    step, band = value(figures["dt"]), _band(figures, "R32")
    model, red, stop = _against_stop(
        tmhp.AirSourceHeatPumpBoiler, *band, value(figures["warm_outdoor"]), step, ref="R32"
    )
    assert (red["reduced_duty_fraction [-]"] > 0).any() and red["reduced_duty_withheld"].isna().all()
    # The end of the stretch: where the smallest continuous duty meets the condensing limit.
    Q_min = model._charge_stretch_cache[1]
    end = condensing_tank_reach(model) - Q_min / model.K_tank_hx
    assert end < band[1]
    highest = float(red["T_tank_w [°C]"].max())
    assert highest == pytest.approx(end, abs=0.01) and "condensing_limit" in set(red["hp_stop_reason"].dropna())
    _quotes(figures["stops_at"], highest, "end of the stretch in warm air")
    warmer = float(red["T_tank_w [°C]"].iloc[-1] - stop["T_tank_w [°C]"].iloc[-1])
    _quotes(figures["warm_warmer"], warmer, "warmer, warm air")
    more = _kwh(red, "Q_ref_tank [W]", step) - _kwh(stop, "Q_ref_tank [W]", step)
    _quotes(figures["warm_more"], more, "more heat, warm air")


#: Withheld source states: the machine, its source temperature, what the page's sentence says of it --
#: ``"least"`` / ``"most"`` (the cut-out acted: the ends of the range of extra heat), ``"between"`` (inside it),
#: ``"same"`` (it did not) -- and what its rows name: the ``reduced_duty_withheld`` of the steps at the cut-out, or,
#: where the cut-out did not act, the ``failure_reason`` of the steps that are off or the ``hp_stop_reason`` of the
#: steps in which a limit stopped the compressor below the cut-out.
_WITHHELD = [
    ("ASHPB R32", -3.0, "between", "discharge_temperature"),
    ("ASHPB R32", -4.0, "between", "discharge_temperature"),
    ("ASHPB R290", -13.0, "most", "pressure_ratio"),
    ("ASHPB R290", -16.0, "between", "pressure_ratio"),
    ("WSHPB R290", 5.0, "between", "source_fluid_freezing"),
    ("WSHPB R290", 4.0, "least", "source_fluid_freezing"),
    ("ASHPB R32", -5.0, "same", "discharge_limit"),  # the discharge limit stops it below the cut-out
    ("ASHPB R32", -18.0, "same", "discharge_temp_above_max"),
    ("ASHPB R32", -23.0, "same", "pr_above_max"),
    ("ASHPB R290", -21.0, "same", "pressure_ratio_limit"),
    ("WSHPB R290", 3.0, "same", "source_fluid_freezing"),  # no cycle at all
    ("WSHPB R290", 2.0, "same", "source_fluid_freezing"),
]


@pytest.mark.parametrize(("machine", "source", "role", "reason"), _WITHHELD)
def test_what_a_withheld_state_differs_by(charging: str, machine: str, source: float, role: str, reason: str) -> None:
    figures = _what_qualifying_adds(charging)
    assert value(figures["bound"]) == _SAME_RUN_KWH
    _, _, _, _, no_cycle_rows = _air_table(charging)
    no_cycle = {figures["no_cycle"], figures["no_cycle_discharge"]}
    assert no_cycle == no_cycle_rows
    cls, extra = _QUALIFYING[machine]
    if machine == "WSHPB R290":
        # The source water of the table's "no cycle" degree, and colder water.
        _, (_, water, _) = _cells(charging, ".. list-table:: The 8 kW")
        assert water[2].endswith(f"no cycle at {figures['colder_water']} °C)")
        assert (role == "same") == (source <= value(figures["colder_water"]))
    elif machine == "ASHPB R32":
        assert (role == "same") == (source <= value(figures["colder_air"]))
    step = value(figures["dt"])
    _, red, stop = _against_stop(cls, *_band(figures, _build(cls, **extra).ref), source, step, **extra)
    assert (red["reduced_duty_fraction [-]"] == 0).all()
    withheld = set(red["reduced_duty_withheld"].dropna())
    heat = _kwh(red, "Q_ref_tank [W]", step) - _kwh(stop, "Q_ref_tank [W]", step)
    if role == "same":  # the cut-out did not act
        assert not withheld and "condensing_limit" not in set(red["hp_stop_reason"].dropna())
        ran = bool((red["Q_ref_tank [W]"] > 0).any())
        assert ran == (reason in STOP_REASON_OF_LIMIT.values())
        assert (set(red["hp_stop_reason"].dropna()) if ran else set(red["failure_reason"])) == {reason}
        assert abs(heat) < _SAME_RUN_KWH
        assert abs(_kwh(red, "E_tot [W]", step) - _kwh(stop, "E_tot [W]", step)) < _SAME_RUN_KWH
        return
    assert withheld == {reason} and reason != figures["no_cycle"]
    assert "condensing_limit" in set(red["hp_stop_reason"].dropna())  # the compressor got to the cut-out
    _within(figures["least"], figures["most"], heat, f"{machine} at {source:g} °C: extra heat")
    if role != "between":
        end = figures["least"] if role == "least" else figures["most"]
        _quotes(end, heat, f"{machine} at {source:g} °C: extra heat")


def test_the_knee_speed_and_the_lower_speed_ceilings(charging: str) -> None:
    text = _block(charging, "The qualification is strict about the knee.")
    rtol, label = _in_sentence(
        text,
        rf"A compressor that falls short of the nameplate duty there by more than {_N} % at its speed ceiling "
        r"withholds the charging \(``\"(\w+)\"``\), although only the lower end of the stretch is affected\.",
    )
    assert value(rtol) / 100.0 == DUTY_MATCH_RTOL and label == BINDING_COMPRESSOR
    default, top, top_at = _in_sentence(
        text,
        rf"With the default ceiling of {_N} rev/s that does not occur for the machines above: the knee cycle runs at "
        rf"{_N} rev/s at most \(R290 at {_N} °C\), and in colder air another limit holds it first\.",
    )
    _, _, _, verdicts, _ = _air_table(charging)
    for ref in ("R290", "R32"):
        assert _build(tmhp.AirSourceHeatPumpBoiler, ref=ref).rps_max == value(default), ref
        # The ends of every qualifying range run below the fastest; the degree below the coldest is another limit's.
        for a, b in verdicts[ref][None]:
            for T0 in (a, b):
                assert _verdict(ref, T0)[1]["cmp_rpm [rpm]"] / 60.0 <= value(top) + 0.06, (ref, T0)
        coldest = min(a for a, _ in verdicts[ref][None])
        assert _verdict(ref, coldest - 1.0)[0] not in (None, BINDING_COMPRESSOR), ref
    assert value(top_at) == min(a for a, _ in verdicts["R290"][None])
    _quotes(top, _verdict("R290", value(top_at))[1]["cmp_rpm [rpm]"] / 60.0, "fastest knee cycle")
    capacity, *found = _in_sentence(
        text,
        r"It does occur for a compressor given a lower ceiling \(``rps_max``\): the "
        rf"{_N} kW R290 unit with {_N} rev/s is withheld as ``\"compressor\"`` from {_N} to {_N} °C \({_N} kW at "
        rf"the knee at {_N} °C\), with {_N} rev/s from {_N} to {_N} °C \({_N} kW at {_N} °C\); in colder air the "
        r"pressure ratio holds both\.",
    )
    assert _build(tmhp.AirSourceHeatPumpBoiler, ref="R290").hp_capacity == value(capacity) * 1000.0
    ratio_coldest = _band_of(verdicts["R290"], BINDING_PRESSURE_RATIO)[0]
    for ceiling, coldest, warmest, kW, at in (found[:5], found[5:]):
        rps = value(ceiling)
        assert rps < value(default) and value(coldest) < value(warmest) and value(at) == value(warmest)
        assert _verdict("R290", value(warmest) + 1.0, rps)[0] is None
        for T0 in (value(warmest), value(coldest)):
            withheld, cycle = _verdict("R290", T0, rps)
            assert withheld == BINDING_COMPRESSOR, (rps, T0)
            assert cycle["cmp_rpm [rpm]"] / 60.0 == pytest.approx(rps), (rps, T0)
        _quotes(kW, _verdict("R290", value(warmest), rps)[1]["Q_ref_tank [W]"] / 1000.0, f"knee duty at {rps:g} rev/s")
        # The degree below the compressor's band, and the coldest at which the ratio holds the default unit.
        assert _verdict("R290", value(coldest) - 1.0, rps)[0] == BINDING_PRESSURE_RATIO
        assert _verdict("R290", ratio_coldest, rps)[0] == BINDING_PRESSURE_RATIO


# ---------------------------------------------------------------------------
# Operating points held by a limit
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def r32_boiler():
    return _build(tmhp.AirSourceHeatPumpBoiler, ref="R32")


def test_pressure_ratio_ceiling_and_the_running_range_at_a_minus_20(page: str, discharge: str) -> None:
    """The envelope's row on the operating-limits page, the running range in the duty search of the discharge-limit page."""
    capacity, ref, asked, outdoor, tank, held = _in_sentence(
        page,
        rf"It binds at high lift inside the discharge limit: the default {_N} kW ASHPB with (\w+), asked "
        rf"for {_N} kW at {_N} °C outdoor against a {_N} °C tank, is held at {_N} kW by it\.",
    )
    boiler = _build(tmhp.AirSourceHeatPumpBoiler, ref=ref)
    assert boiler.hp_capacity == value(capacity) * 1000.0 == value(asked) * 1000.0
    point = dict(T_tank_w=value(tank), T0=value(outdoor))
    full = _steady(boiler, Q_ref_tank=value(asked) * 1000.0, **point)
    assert full["capacity_clamped"] == "max" and full["capacity_binding"] == BINDING_PRESSURE_RATIO
    assert _pressure_ratio(full) == pytest.approx(boiler.PR_cycle_max, rel=1e-3)
    assert full["T_ref_cmp_out [°C]"] < boiler.T_dis_max  # inside the discharge limit
    _quotes(held, full["Q_ref_tank [W]"] / 1000.0, "duty held by the pressure ratio")
    capacity_b, ref_b, outdoor_b, tank_b, low, high = _in_sentence(
        discharge,
        rf"The range that runs can be narrow: the {_N} kW (\w+) boiler at A{_N} against a {_N} °C tank runs from about "
        rf"{_N} kW, where its speed floor sets the least duty, to {_N} kW, where the pressure-ratio ceiling holds it\.",
    )
    assert (capacity_b, ref_b, value(outdoor_b), value(tank_b)) == (capacity, ref, point["T0"], point["T_tank_w"])
    _quotes(high, full["Q_ref_tank [W]"] / 1000.0, "top of the running range")
    below = _steady(boiler, Q_ref_tank=1000.0, **point)
    assert below["failure_reason"] == "compressor_min_speed" and not below["hp_is_on"]
    assert below["capacity_binding"] == BINDING_COMPRESSOR  # the speed floor sets the least duty
    _quotes(low, below["Q_min [W]"] / 1000.0, "least duty at the speed floor")
    above = _steady(boiler, Q_ref_tank=1.05 * below["Q_min [W]"], **point)
    assert above["hp_is_on"] and above["failure_reason"] == "none"


def test_a_request_below_the_ladder_rung(discharge: str) -> None:
    ref, outdoor, tank, request, delivered, rung = _in_sentence(
        discharge,
        rf"This finds a range that lies between two rungs: (\w+) at A{_N} against a {_N} °C tank, asked for {_N} kW, "
        rf"runs at {_N} kW, below the {_N} % rung, held by the pressure ratio\.",
    )
    model = _build(tmhp.AirSourceHeatPumpBoiler, ref=ref)
    point = dict(T_tank_w=value(tank), T0=value(outdoor))
    _quotes(request, model.hp_capacity / 1000.0, "request")
    row = _steady(model, Q_ref_tank=model.hp_capacity, **point)
    assert row["capacity_clamped"] == "max" and row["capacity_binding"] == BINDING_PRESSURE_RATIO
    _quotes(delivered, row["Q_ref_tank [W]"] / 1000.0, "duty delivered")
    # Between two neighbouring rungs of the ladder, both refused at their own duty.
    share = value(rung) / 100.0
    assert share in _REDUCTION_LADDER and _REDUCTION_LADDER.index(share) + 1 < len(_REDUCTION_LADDER)
    lower = _REDUCTION_LADDER[_REDUCTION_LADDER.index(share) + 1]
    assert lower * model.hp_capacity < row["Q_ref_tank [W]"] < share * model.hp_capacity
    upper_rung = _steady(model, Q_ref_tank=share * model.hp_capacity, **point)  # above the range: reduced onto it
    assert upper_rung["capacity_clamped"] == "max" and upper_rung["capacity_binding"] == BINDING_PRESSURE_RATIO
    lower_rung = _steady(model, Q_ref_tank=lower * model.hp_capacity, **point)  # below the range: off
    assert not lower_rung["hp_is_on"] and lower_rung["failure_reason"] not in ("none", "pr_above_max")


# ---------------------------------------------------------------------------
# Statements the code contradicts
# ---------------------------------------------------------------------------


def test_no_clipping_of_the_compressor_quantities(page: str, compressor: str) -> None:
    """Every quantity outside its range is infeasible, not set to the bound; the page says only that."""
    _in_sentence(
        compressor,
        r"An evaluated quantity outside its range -- ``eta_v > 0``, ``0 < eta_ov <= 1``, ``0 <= f_loss < 1`` "
        r"-- makes the operating point infeasible; nothing is clipped\.",
    )
    for outside in ((0.0, 0.5, 0.1), (1.0, 0.0, 0.1), (1.0, 1.01, 0.1), (1.0, 0.5, -0.01), (1.0, 0.5, 1.0)):
        with pytest.raises(InvalidCompressorEfficiency):
            check_efficiencies(*outside)
    for inside in ((1.02, 1.0, 0.0), (0.5, 0.3, 0.2)):
        assert tuple(check_efficiencies(*inside)) == inside  # nothing clipped
    for text in (page, compressor):
        assert "Values above one are set to one" not in _flat(text)


def test_no_stale_statements(page: str, charging: str, compressor: str, discharge: str) -> None:
    # The sections that left the page are checked where they went.
    text = " ".join(_flat(each) for each in (page, charging, compressor, discharge))
    assert "no shell heat loss" not in text
    _in_sentence(
        page,
        r"The model uses the protection value: its discharge temperature is that of the gas leaving the compressor, "
        r"from the energy balance with the map's shell heat loss ``Q_cmp_loss = f_loss E_cmp`` "
        r"\(:doc:`/concepts/shared/compressor`\), not the pipe temperature a unit controller reads\.",
    )
    assert "references/fan_model" not in text  # an untracked folder
    assert "the current paper, these are" not in text


def test_wshpb_has_no_fan_and_sets_its_conductances_at_construction(fans: str) -> None:
    _in_sentence(
        fans,
        re.escape(
            "WSHPB has no fan, so none of these airflow limits apply to it: the conductances of its source-water and "
            "tank heat exchangers are set at construction, as ``hp_capacity`` over their rating-point LMTDs "
            "(``LMTD_water_rated`` and ``LMTD_tank_hx_rated``, defaults when they are not given)."
        ),
    )
    cls = tmhp.WaterSourceHeatPumpBoiler
    assert not [name for name in inspect.signature(cls).parameters if "fan" in name.lower()]
    small, large = _build(cls, hp_capacity=10000.0), _build(cls, hp_capacity=20000.0)
    for name, lmtd in (("UA_water", "LMTD_water_rated"), ("UA_tank_hx", "LMTD_tank_hx_rated")):
        assert lmtd in small.default_input_estimates  # a default when not given
        assert getattr(small, name) == pytest.approx(small.hp_capacity / getattr(small, lmtd), rel=1e-12)
        assert getattr(large, name) == pytest.approx(2.0 * getattr(small, name), rel=1e-9)  # from hp_capacity
    conductances = (small.UA_water, small.UA_tank_hx)
    _steady(small, T_tank_w=45.0, Q_ref_tank=5000.0, T_source=12.0)
    assert (small.UA_water, small.UA_tank_hx) == conductances  # a solve does not change them


def test_a_forced_optimizing_ground_loop_gives_the_constant_operating_point(ground_flow: str) -> None:
    from tests.test_reference_flow_limits import ground_model, run

    _in_sentence(
        ground_flow,
        re.escape(
            '``ground_flow_control="optimal_power"`` always computes the pump power with the hydraulic pump model.'
        ),
    )
    (quantities,) = _in_sentence(
        ground_flow,
        r"With that model on for the constant control as well \(``hydraulic_pump=True``\), forcing "
        r"``\"optimal_power\"`` with ``ground_flow_lpm`` to the constant flow gives the operating point of "
        r"``ground_flow_control=\"constant\"``: the same ([^.]+)\.",
    )
    keys = {
        "ground UA": ["UA_ground [W/K]"],
        "effective borehole resistance": ["R_b_eff [mK/W]"],
        "refrigerant flow": ["m_dot_ref [kg/s]"],
        "compressor pressures": ["P_ref_cmp_in [Pa]", "P_ref_cmp_out [Pa]"],
        "pump, compressor and total power": ["E_pmp [W]", "E_cmp [W]", "E_tot [W]"],
    }
    assert quantities == ", ".join(list(keys)[:-1]) + ", and " + list(keys)[-1]
    for cls in (tmhp.GroundSourceHeatPump, tmhp.GroundSourceHeatPumpBoiler):
        with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
            warnings.simplefilter("ignore")
            # The optimizing control turns the hydraulic pump model on by itself.
            assert ground_model(cls, control="optimal_power", hydraulic_pump=False)._ground_settings["hydraulic_pump"]
            for flow_dependent in (True, False):
                over = dict(hydraulic_pump=True, variable_Rb=flow_dependent, variable_ground_hx_UA=flow_dependent)
                constant_model = ground_model(cls, control="constant", **over)
                forced_model = ground_model(cls, control="optimal_power", **over)
                setpoint = constant_model._ground_settings["volume_flow_constant"] * 60000
                constant, forced = run(constant_model), run(forced_model, setpoint)
                assert constant["converged"] and forced["converged"]
                assert forced["ground_flow [m3/s]"] == pytest.approx(constant["ground_flow [m3/s]"], rel=1e-12)
                for key in (key for group in keys.values() for key in group):
                    assert forced[key] == pytest.approx(constant[key], rel=1e-10), (cls.__name__, over, key)
