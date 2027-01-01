"""The electricity of a ground-source heat pump against its loop flow, with the flow the model chooses."""

from __future__ import annotations

from typing import Any

import tmhp
from scripts.data._common import rounded, run_page

PAGES = ("concepts/shared/ground-flow.rst",)
DUTIES_W = (4000, 5000, 8000)  # heating; the page's example is the second
FLOWS_LPM = (16, 18, 20, 22, 25, 29, 34, 40, 48, 56, 64, 72, 80, 96)  # between the search limits
POINT = dict(T0=7, T_a_room=20, T_bhe_wall=16)
CURVES = (  # panel, name, role, result key
    (0, "Total", "ink", "E_tot [W]"),
    (1, "Compressor", "power", "E_cmp [W]"),
    (1, "Pump", "water", "E_pmp [W]"),
)
RESISTANCE = "R_b_eff [mK/W]"


def run(model: tmhp.GroundSourceHeatPump, duty: float, flow: float | None = None) -> dict[str, float]:
    """One steady point, at a given loop flow or at the one the model chooses."""
    row = model.analyze_steady(Q_r_iu=-duty, **POINT, **({} if flow is None else {"ground_flow_lpm": flow}))
    assert row["failure_reason"] == "none", (duty, flow, row["failure_reason"])
    return row


def default_loop() -> tmhp.GroundSourceHeatPump:
    """The example with the loop flow the model sizes from the capacity."""
    return tmhp.GroundSourceHeatPump(
        hp_capacity=8000,
        N_1=2,
        N_2=2,
        H_b=100,
        source_fluid="water",
        ground_flow_control="optimal_power",
        variable_Rb=True,
        variable_ground_hx_UA=True,
    )


def build() -> dict[str, Any]:
    example = run_page(PAGES[0], "GroundSourceHeatPump(")["model"]
    rated = example.ground_flow_ref_lpm
    assert (FLOWS_LPM[0], FLOWS_LPM[-1]) == (round(example.ground_flow_min_lpm), round(example.ground_flow_max_lpm))
    series: list[dict[str, Any]] = []
    marks: list[dict[str, Any]] = []
    rows: list[list[Any]] = []
    for index, duty in enumerate(DUTIES_W):
        swept = {float(flow): run(example, duty, flow) for flow in FLOWS_LPM}
        best = run(example, duty)
        chosen = best["ground_flow_ratio"] * rated
        swept[chosen] = best
        flows = sorted(swept)
        for panel, name, role, key in CURVES:
            change = [swept[flow][key] - swept[rated][key] for flow in flows]
            one = {"name": name, "role": role, "panel": panel, "x": rounded(flows, 1), "y": rounded(change, 1)}
            series.append({**one, "when": [index]})
        series.append(
            {
                "name": "Borehole",
                "role": "ground",
                "panel": 2,
                "x": rounded(flows, 1),
                "y": rounded([swept[flow][RESISTANCE] for flow in flows], 4),
                "when": [index],
            }
        )
        marks.append({"at": round(chosen, 1), "label": "Chosen", "when": [index]})
        loops = {"80 L/min": example} | ({"default": default_loop()} if duty != DUTIES_W[1] else {})
        for loop, model in loops.items():
            constant, optimal = (
                run(model, duty, model.ground_flow_ref_lpm),
                best if model is example else run(model, duty),
            )
            flow = optimal["ground_flow_ratio"] * model.ground_flow_ref_lpm
            total, least = constant["E_tot [W]"], optimal["E_tot [W]"]
            rows.append(
                [
                    f"{duty / 1000:g} kW, {loop} rated flow",
                    *rounded([model.ground_flow_ref_lpm, flow, total, least, 100 * (1 - least / total)], 2),
                ]
            )
    return {
        "choices": [{"name": "Heating", "options": [f"{duty // 1000} kW" for duty in DUTIES_W], "at": 1}],
        "at": next(mark["at"] for mark in marks if mark["when"] == [1]),
        "x": {
            "name": "Loop flow",
            "unit": "L/min",
            "digits": 0,
            "domain": [FLOWS_LPM[0], FLOWS_LPM[-1]],
            "ticks": [16, 32, 48, 64, 80, 96],
        },
        "panels": [
            {"name": "Electricity against 80 L/min", "unit": "W", "digits": 0, "height": 130},
            {"name": "Its parts", "unit": "W", "digits": 0, "height": 150},
            {"name": "Borehole resistance", "unit": "m·K/W", "digits": 3, "domain": [0.1, 0.3], "height": 90},
        ],
        "series": series,
        "marks": marks,
        "table": {
            "title": "Rated flow against the flow the model chooses",
            "columns": [
                "Case",
                "Rated flow [L/min]",
                "Chosen [L/min]",
                "At rated flow [W]",
                "At chosen flow [W]",
                "Saved [%]",
            ],
            "digits": [None, 0, 0, 0, 0, 1],
            "rows": rows,
        },
    }
