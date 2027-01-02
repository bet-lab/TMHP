"""The sizing page states what the constructors choose: every size of the example machines, the rules, the chart."""

from __future__ import annotations

import json
import re
import warnings
from typing import Any

import pytest

import tmhp

from ._docs_figures import NUMBER, flat, quotes, sentence, states, table
from .test_docs_examples import REPO_ROOT

DOCS = REPO_ROOT / "docs/source"
PAGE = (DOCS / "getting-started/minimal-input.rst").read_text(encoding="utf-8")


def _quiet(cls: type, **arguments: Any) -> Any:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return cls(**arguments)


@pytest.fixture(scope="module")
def machines() -> dict[str, Any]:
    """The five machines the page's code builds."""
    space, water = {"hp_capacity": 5_000, "ref": "R32"}, {"hp_capacity": 9_000, "ref": "R290"}
    return {
        "ASHP": _quiet(tmhp.AirSourceHeatPump, **space),
        "GSHP": _quiet(tmhp.GroundSourceHeatPump, **space),
        "ASHPB": _quiet(tmhp.AirSourceHeatPumpBoiler, **water),
        "GSHPB": _quiet(tmhp.GroundSourceHeatPumpBoiler, **water),
        "WSHPB": _quiet(tmhp.WaterSourceHeatPumpBoiler, **water),
    }


def _sizes(tab: str) -> dict[str, tuple[str, str]]:
    """The rows of one machine's tab: argument -> (value, rule)."""
    body = PAGE.split(f".. tab-item:: {tab}\n")[1].split(".. tab-item::")[0]
    body = re.split(r"\n(?=\S)", body)[0]  # up to the text after the tabs
    rows = re.findall(r"\* - (.+)\n +- (.+)\n +- (.+)\n", body)[1:]
    sizes = {label[label.index("``") :]: (size, rule) for label, size, rule in rows}
    assert len(sizes) == len(rows)
    return sizes


@pytest.mark.parametrize("name", ["ASHP", "GSHP", "ASHPB", "GSHPB", "WSHPB"])
def test_each_tab_gives_the_sizes_and_the_rules_of_its_constructor(name: str, machines: dict[str, Any]) -> None:
    machine = machines[name]
    for label, (size, rule) in _sizes(name).items():
        arguments = re.findall(r"``(\w+)``", label)
        numbers = [getattr(machine, argument, None) for argument in arguments]
        if arguments == ["dV_b_f_lpm"]:
            numbers = [60_000 * machine.dV_b_f_m3s]
        elif arguments == ["V_cmp_ref"]:
            numbers = [1e6 * numbers[0]]
        figures = re.findall(NUMBER, size)
        for figure, number in zip(figures, numbers, strict=True):
            quotes(figure, number, f"{name}, {label}")
        # The rule gives the size again at the capacity of the machine.
        kw = machine.hp_capacity / 1000
        given = re.findall(NUMBER, rule)
        if "× kW +" in rule:
            slope, offset = map(float, given)
            assert slope * kw + offset == pytest.approx(numbers[0], abs=6e-4)
        elif "per kW" in rule:
            assert float(given[0]) * kw == pytest.approx(numbers[0], rel=2e-3)
        elif "fan efficiency" in rule:
            flow = getattr(machine, label[2:-2].replace("E_", "dV_").replace("fan", "fan_a"))
            assert flow * float(given[0]) / (float(given[1]) / 100) == pytest.approx(numbers[0])
        elif "per metre" in rule:
            assert 750 * kw / (numbers[-1] * (numbers[0] if len(numbers) == 3 else 1)) <= float(given[0])
    assert (machine.rps_min, machine.rps_max) == (15.0, 120.0)


#: The conductance that follows from each rating-point LMTD.
CONDUCTANCES = {
    "LMTD_ou_cond_rated": "UA_ou_rated",
    "LMTD_ou_evap_rated": "UA_ou_evap_rated",
    "LMTD_ou_rated": "UA_ou_rated",
    "LMTD_iu_rated": "UA_iu_rated",
    "LMTD_ground_cond_rated": "UA_ground_rated",
    "LMTD_ground_evap_rated": "UA_ground_evap_rated",
    "LMTD_ground_rated": "UA_ground",
    "LMTD_water_rated": "UA_water",
    "LMTD_tank_hx_rated": "UA_tank_hx",
}


@pytest.mark.parametrize("name", ["ASHP", "GSHP", "ASHPB", "GSHPB", "WSHPB"])
def test_an_exchanger_gives_the_conductance_that_follows_from_its_lmtd(name: str, machines: dict[str, Any]) -> None:
    machine = machines[name]
    rules = {label[2:-2]: rule for label, (_, rule) in _sizes(name).items() if "LMTD_" in label}
    # Every exchanger of the machine is in its tab.
    assert set(rules) == {argument for argument in CONDUCTANCES if hasattr(machine, argument)}
    for argument, rule in rules.items():
        figure = re.fullmatch(NUMBER + r" W/K(?: as (?:a condenser|an evaporator))?", rule).group(1)
        quotes(figure, getattr(machine, CONDUCTANCES[argument]), f"{name}, {argument}")
        assert getattr(machine, CONDUCTANCES[argument]) == pytest.approx(
            machine.hp_capacity / getattr(machine, argument)
        )
        role = re.search(r"_(cond|evap)_", argument)
        assert (role is None) == (" as " not in rule)
        if role:
            assert rule.endswith("a condenser" if role.group(1) == "cond" else "an evaporator")
    assert "The conductance is ``hp_capacity`` over this LMTD" in flat(PAGE)


def test_the_speed_range_widens_for_a_small_compressor(machines: dict[str, Any]) -> None:
    low, high, factor = sentence(PAGE, "The compressor turns at {} to {} rev/s, or up to {} × ``rps_rated``")
    ashp = machines["ASHP"]
    assert (ashp.rps_min, ashp.rps_max) == (float(low), float(high))
    fast = _quiet(tmhp.AirSourceHeatPump, hp_capacity=5_000, V_cmp_ref=ashp.V_cmp_ref / 2)
    assert fast.rps_max == pytest.approx(float(factor) * fast.rps_rated) and fast.rps_max > float(high)


def test_the_chart_draws_the_constructed_boilers_and_marks_the_example(machines: dict[str, Any]) -> None:
    chart = json.loads((DOCS / "_static/data/figures/capacity-defaults.json").read_text(encoding="utf-8"))
    drawn = [dict(zip(series["x"], series["y"], strict=True)) for series in chart["series"]]
    for capacity in (3.0, 9.0, 30.0):
        model = _quiet(tmhp.AirSourceHeatPumpBoiler, hp_capacity=1000 * capacity)
        sizes = [1e6 * model.V_cmp_ref, model.UA_ou_rated, model.dV_fan_a_max, 1000 * model.V_tank_full]
        assert [curve[capacity] for curve in drawn] == pytest.approx(sizes, rel=2e-3)
    assert {mark["at"] for mark in chart["marks"]} == {machines["ASHPB"].hp_capacity / 1000}
    alt = flat(re.search(r":data: capacity-defaults\n.*\n   :alt: (.+)\n", PAGE).group(1))
    low, high = sentence(alt, "from {} to {} kW")
    assert (float(low), float(high)) == (min(drawn[0]), max(drawn[0]))
    figures = sentence(alt, "At {} kW they are {} cm³, {} W/K and {} m³/s. The tank stays at {} L.")
    for figure, number in zip(figures, [9.0, *(curve[9.0] for curve in drawn)], strict=True):
        quotes(figure, number, "caption of the sizes")


def test_the_defaults_that_do_not_follow_the_capacity(machines: dict[str, Any]) -> None:
    rows = {label: cells[0] for label, cells in table(PAGE, "These defaults describe an installation").items()}
    ashp, gshp, ashpb, gshpb, wshpb = machines.values()
    for figure, boiler in zip(
        sentence(rows["Tank volume (``r0``, ``H``)"], "{} L (ASHPB), {} L"), (ashpb, wshpb), strict=True
    ):
        quotes(figure, 1000 * boiler.V_tank_full, "tank volume")
    assert rows["Thermostat band"] == "60–65 °C (ASHPB), 55–65 °C (GSHPB, WSHPB)"
    assert (ashpb.T_tank_w_lower_bound, ashpb.T_tank_w_upper_bound) == (60.0, 65.0)
    for boiler in (gshpb, wshpb):
        assert (boiler.T_tank_w_lower_bound, boiler.T_tank_w_upper_bound) == (55.0, 65.0)
    tap, mains = sentence(rows["Hot water and mains"], "{} °C at the tap, {} °C mains")
    states(mains, ashpb.T_tank_w_in, "mains")
    states(tap, ashpb.T_mix_w_out, "tap")
    given = rows["Superheat and subcooling"].partition(". ")[0]
    assert given == "5 K and 3 K (ASHP, GSHPB), 5 K each (GSHP, ASHPB, WSHPB)"
    for machine, subcooling in ((ashp, 3), (gshpb, 3), (gshp, 5), (ashpb, 5), (wshpb, 5)):
        assert (machine.dT_superheat, machine.dT_subcool) == (5, subcooling)


def test_the_limits_that_follow_the_refrigerant() -> None:
    r32, r290 = (_quiet(tmhp.AirSourceHeatPumpBoiler, ref=ref, T_tank_w_upper_bound=80.0) for ref in ("R32", "R290"))
    for figure, model in zip(sentence(PAGE, "- {} °C for R32, {} °C for R290; :ref:"), (r32, r290), strict=True):
        states(figure, model.T_cond_max, "condensing limit")
    for figure, model in zip(
        sentence(PAGE, "- {} °C for R32, {} °C for every other refrigerant"), (r32, r290), strict=True
    ):
        states(figure, model.T_dis_max, "discharge limit")
    highest = sentence(PAGE, "at the smallest duty the compressor runs at: {} °C for R32, {} °C for R290.")
    for figure, model in zip(highest, (r32, r290), strict=True):
        quotes(figure, model.T_tank_w_upper_bound, "highest tank set point")
    approach, *highest = sentence(
        PAGE,
        'The layered tanks of the GSHPB, and ``condensing_limit_control="stop"``, end at the approach of the nameplate '
        "duty, {} K: {} °C and {} °C",
    )
    for figure, ref in zip(highest, ("R32", "R290"), strict=True):
        for cls, settings in (
            (tmhp.AirSourceHeatPumpBoiler, {"condensing_limit_control": "stop"}),
            (tmhp.GroundSourceHeatPumpBoiler, {"tank_model": "stratified"}),
        ):
            model = _quiet(cls, ref=ref, T_tank_w_upper_bound=80.0, **settings)
            quotes(figure, model.T_tank_w_upper_bound, "highest tank set point at the nameplate duty")
            quotes(approach, model.T_cond_max - model.T_tank_w_upper_bound, "approach")
