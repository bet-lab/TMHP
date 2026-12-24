"""COP of an air-to-air unit against its load at fixed temperatures, from the committed sweep of the study."""

from __future__ import annotations

from typing import Any

import pandas as pd

from scripts.data._common import REPO_ROOT, rounded
from scripts.data.figures.part_load import axes, celsius, dashed

SWEEP = "validation/data/ashp_part_load_sweep.csv"
INPUTS = (SWEEP, "scripts/data/figures/part_load.py")
RATED_W = 3500.0
#: The three outdoor temperatures of each mode, coldest first.
MODES = (("Heating", (-7.0, 2.0, 7.0)), ("Cooling", (25.0, 30.0, 35.0)))
ROLES = ("step-1", "step-3", "step-5")


def build() -> dict[str, Any]:
    sweep = pd.read_csv(REPO_ROOT / SWEEP)
    sweep = sweep[(sweep.capacity_kW == RATED_W / 1000) & (sweep.refrigerant == "R32")]
    series: list[dict[str, Any]] = []
    rated: list[dict[str, Any]] = []
    table = []
    for mode, (name, temperatures) in enumerate(MODES):
        dots: dict[str, Any] = {"name": "3.5 kW", "role": "context", "draw": "dots", "when": [mode, 0]}
        dots |= {"x": [], "y": [], "text": []}
        for role, outdoor in zip(ROLES, temperatures, strict=True):
            rows = sweep[(sweep.duty == name.lower()) & (sweep.t_outdoor_C == outdoor)].sort_values("q_delivered_W")
            q_max = float(rows.q_max_W.iloc[0])
            for axis, full in enumerate((q_max, RATED_W)):
                places = rounded(100 * rows.q_delivered_W / full, 1)
                series.append(
                    {
                        "name": celsius(outdoor),
                        "role": role,
                        "when": [mode, axis],
                        "x": places,
                        "y": rounded(rows.cop_sys, 3),
                        "dashed": dashed(places, rows.efficiency_extrapolated.tolist()),
                        "open": "start",
                        "label": True,
                    }
                )
            at_rated = rows[rows.plr_nameplate == 1.0].iloc[0]
            dots["x"].append(round(100 * at_rated.q_delivered_W / q_max, 1))
            dots["y"].append(round(at_rated.cop_sys, 3))
            dots["text"].append(f"3.5 kW at {celsius(outdoor)}, {at_rated.rps:.0f} rev/s")
            peak = rows.loc[rows.cop_sys.idxmax()]
            values = [
                rows.q_delivered_W.iloc[0] / 1000,
                q_max / 1000,
                rows.cop_sys.iloc[0],
                peak.cop_sys,
                100 * peak.q_delivered_W / q_max,
                at_rated.cop_sys,
                rows.cop_sys.iloc[-1],
            ]
            table.append([name, celsius(outdoor), *rounded(values, 3)])
        rated.append(dots)
    switch, places_of, marks = axes("3.5 kW")
    places_of[1]["domain"] = [0, 220]
    return {
        "x": places_of,
        "at": 60,
        "right": 58,
        "choices": [{"name": "Mode", "options": [name for name, _ in MODES]}, switch],
        "marks": marks,
        "panels": [{"name": "COP, outdoor air", "digits": 2, "height": 260, "domain": [2, 8]}],
        "series": series + rated,
        "table": {
            "title": "Smallest and largest heat, and the COP between them",
            "columns": [
                "Mode",
                "Outdoor air",
                "Least heat [kW]",
                "Most heat [kW]",
                "COP, least heat",
                "Highest COP",
                "Highest COP at [% of most heat]",
                "COP, 3.5 kW",
                "COP, most heat",
            ],
            "digits": [0, 0, 2, 2, 2, 2, 0, 2, 2],
            "rows": table,
        },
    }
