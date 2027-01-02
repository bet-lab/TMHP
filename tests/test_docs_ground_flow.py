"""The numbers of ``docs/source/concepts/shared/ground-flow.rst`` are the library's.

Its chart and the table of savings are computed by ``scripts/data/figures/ground_flow_power.py``;
``tests/test_docs_figures.py`` keeps the file current. Here the page is read and compared with that file and with a
few runs of the example.
"""

from __future__ import annotations

import inspect
import json
import re
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scripts.data.figures import ground_flow_power

from tests._docs_figures import flat, quotes, sentence, states
from tmhp import GroundSourceHeatPump
from tmhp.heat_exchanger import calc_UA_two_stream_scaled

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "source"
PAGE = (DOCS / "concepts" / "shared" / "ground-flow.rst").read_text()
CHART: dict[str, Any] = json.loads((DOCS / "_static" / "data" / "figures" / "ground-flow-power.json").read_text())


def curve(name: str, case: int) -> tuple[np.ndarray, np.ndarray]:
    (series,) = [one for one in CHART["series"] if one["name"] == name and one["when"] == [case]]
    return np.array(series["x"]), np.array(series["y"])


def test_the_savings_are_the_charts() -> None:
    rows = {row[0]: row[1:] for row in CHART["table"]["rows"]}
    big, flow_4, load_4, saved_4, load_8, flow_8, saved_8 = sentence(
        PAGE,
        "With {} L/min for an 8 kW GSHP, the model chooses {} L/min at a load of {} kW and saves {} % of the "
        "electricity; at {} kW it chooses {} L/min and saves {} %.",
    )
    for load, flow, saved in ((load_4, flow_4, saved_4), (load_8, flow_8, saved_8)):
        rated, chosen, _, _, percent = rows[f"{load} kW, 80 L/min rated flow"]
        states(big, rated, "generous rated flow")
        quotes(flow, chosen, f"chosen flow at {load} kW")
        quotes(saved, percent, f"saved at {load} kW")
    default, *low, flow, high_saved, high_load = sentence(
        PAGE,
        "{} L/min for the same machine: {} % at {} kW, where the model chooses {} L/min, and {} % at {} kW. The choice "
        "at 8 kW is the upper search limit, 1.2 times the rated flow,",
    )
    for saved, load, chosen_flow in ((*low, flow), (high_saved, high_load, None)):
        rated, chosen, _, _, percent = rows[f"{load} kW, default rated flow"]
        quotes(default, rated, "default rated flow with water")
        quotes(saved, percent, f"saved at {load} kW, default rated flow")
        if chosen_flow is None:
            assert chosen == pytest.approx(1.2 * rated, rel=1e-3), "the chosen flow is the upper search limit"
        else:
            quotes(chosen_flow, chosen, f"chosen flow at {load} kW, default rated flow")
        assert percent < 1.5, "about 1 %"


def test_what_the_page_reads_off_the_chart() -> None:
    chosen = [mark["at"] for mark in CHART["marks"]]
    for cell, flow in zip(sentence(PAGE, "a flat minimum at {}, {} and {} L/min."), chosen, strict=True):
        quotes(cell, flow, "minimum")
    # Flat at 5 kW: within 1 % of the best between two flows of the curve.
    low, high = sentence(PAGE, "at 5 kW every flow between {} and {} L/min needs at most 1 % more than the best one.")
    flow, change = curve("Total", 1)
    least = next(row[4] for row in CHART["table"]["rows"] if row[0].startswith("5 kW"))
    near = (flow >= float(low)) & (flow <= float(high))
    assert {float(low), float(high)} <= set(flow) and (change[near] - change.min()).max() < 0.01 * least
    # A larger load makes too little flow expensive.
    excess = [curve("Total", case)[1][0] - curve("Total", case)[1].min() for case in range(3)]
    assert excess[2] > 2 * max(excess[:2])
    turn, laminar, slow, turbulent, fast = sentence(
        PAGE,
        "Below about {} L/min the four pipes turn laminar, and the borehole resistance reaches {} m·K/W at {} L/min "
        "against {} at {}.",
    )
    flow, resistance = curve("Borehole", 0)
    quotes(laminar, np.interp(float(slow), flow, resistance), "resistance, laminar")
    quotes(turbulent, np.interp(float(fast), flow, resistance), "resistance, turbulent")
    steepest = int(np.argmin(np.diff(resistance) / np.diff(flow)))
    assert flow[steepest] < float(turn) <= flow[steepest + 1]


def test_what_the_example_says_and_what_the_search_costs() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        page = ground_flow_power.run_page(ground_flow_power.PAGES[0], "GroundSourceHeatPump(")
    model, row = page["model"], page["row"]
    ratio, cop = re.search(r"# ([\d.]+) of the rated flow\n.*# ([\d.]+)", PAGE).groups()  # type: ignore[union-attr]
    quotes(ratio, row["ground_flow_ratio"], "example, flow ratio")
    quotes(cop, row["cop_sys [-]"], "example, system COP")
    (about,) = sentence(PAGE, "Each operating point is solved for about {} flows instead of one.")
    # Over loads of 1.5 to 9 kW in both modes, the search took the fewest and the most flows at these cooling loads.
    generous, default = model, ground_flow_power.default_loop()
    cooling = [(generous, 9000, 16.0), (generous, 3000, 22.0), (default, 3200, 22.0)]
    solved = [row, *(ground_flow_power.run(one, 4000) for one in (generous, default))]
    solved += [one.analyze_steady(Q_r_iu=load, T0=35, T_a_room=27, T_bhe_wall=wall) for one, load, wall in cooling]
    counts = [one["flow_optimizer_nfev"] for one in solved]
    assert all(one["failure_reason"] == "none" for one in solved)
    assert max(abs(count - float(about)) for count in counts) <= 5 and max(counts) > min(counts), counts
    # The fan of the total, and the pump power of the two controls.
    low, high = (ground_flow_power.run(model, 4000, flow) for flow in (16.0, 96.0))
    assert abs(high["E_iu_fan [W]"] - low["E_iu_fan [W]"]) < 1.0
    fixed, hydraulic, flow = sentence(
        PAGE, "power, {} W for this 8 kW unit, by the pressure loss of the borehole pipes, {} W at {} L/min."
    )
    quotes(hydraulic, ground_flow_power.run(model, 5000, float(flow))["E_pmp [W]"], "pump power, borehole pipes")
    assert row["ground_pressure_drop_aux [Pa]"] == 0.0
    plain = GroundSourceHeatPump(hp_capacity=8000, N_1=2, N_2=2, H_b=100, source_fluid="water")
    quotes(fixed, plain.analyze_steady(Q_r_iu=-5000, T0=7, T_a_room=20, T_bhe_wall=16)["E_pmp [W]"], "fixed pump")
    states("0.2", model.ground_flow_min_lpm / model.ground_flow_ref_lpm, "lower search limit")
    states("1.2", model.ground_flow_max_lpm / model.ground_flow_ref_lpm, "upper search limit")
    assert "limits, 0.2 and 1.2 times that flow" in flat(PAGE)
    # The assumptions of the exchanger's resistance.
    *shares, exponent = sentence(PAGE, "({}, {} and {} of the rated one) with flow exponents of {}.")
    defaults = {key: one.default for key, one in inspect.signature(calc_UA_two_stream_scaled).parameters.items()}
    named = ("fluid_fraction", "refrigerant_fraction", "constant_fraction", "fluid_exponent", "refrigerant_exponent")
    for cell, name in zip((*shares, exponent, exponent), named, strict=True):
        states(cell, defaults[name], name)
