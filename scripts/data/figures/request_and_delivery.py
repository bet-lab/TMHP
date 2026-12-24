"""What a boiler delivers for each requested duty at one source and tank temperature: nothing, the request, the most."""

from __future__ import annotations

from typing import Any

from scripts.data._common import rounded
from tmhp import AirSourceHeatPumpBoiler, operating_limits

#: The unit and the point of the page: an 8 kW machine with the default R290.
CAPACITY_W, TANK_C, OUTDOOR_C = 8000.0, 55.0, -12.0
TOP_W = 20_000


def build() -> dict[str, Any]:
    boiler = AirSourceHeatPumpBoiler(hp_capacity=CAPACITY_W)

    def solve(request: float) -> dict[str, Any]:
        with operating_limits.silenced():
            row: dict[str, Any] = boiler.analyze_steady(T_tank_w=TANK_C, T0=OUTDOOR_C, Q_ref_tank=float(request))
        return row

    least = solve(500.0)["Q_min [W]"]
    most = solve(TOP_W)["Q_max [W]"]
    # The requests of the curve, with the two edges it turns at; just below the least duty the unit is off.
    requests = sorted({*range(250, TOP_W + 1, 750), 500, TOP_W, least * 0.998, least * 1.002, most})
    rows = [solve(request) for request in requests]
    kilowatts = rounded([request / 1000 for request in requests], 3)
    named = [500, 4000, 8000, 12000, 20000, 40000]
    return {
        "x": {"name": "Requested duty", "unit": "kW", "digits": 1, "domain": [0, TOP_W / 1000]},
        "at": 12.25,
        "panels": [{"name": "Heat to the tank", "unit": "kW", "digits": 1, "domain": [0, 20], "height": 250}],
        "bands": [
            {"from": 0, "to": round(least / 1000, 3), "label": "Off"},
            {"from": round(most / 1000, 3), "to": TOP_W / 1000, "label": "Runs below the request"},
        ],
        "series": [
            {"name": "Request", "role": "context", "dash": True, "x": [0, 20], "y": [0, 20]},
            {
                "name": "Delivered",
                "role": "ink",
                "x": kilowatts,
                "y": rounded([row["Q_ref_tank [W]"] / 1000 for row in rows], 3),
            },
        ],
        "table": {
            "title": "Requests and answers",
            "columns": ["Request [W]", "Delivered [W]", "failure_reason", "capacity_clamped", "capacity_binding"],
            "digits": [0, 0, None, None, None],
            "rows": [
                [
                    request,
                    round(row["Q_ref_tank [W]"], 0),
                    row["failure_reason"],
                    row["capacity_clamped"],
                    row["capacity_binding"],
                ]
                for request, row in ((request, solve(request)) for request in named)
            ],
        },
    }
