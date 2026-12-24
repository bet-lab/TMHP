"""The run of *Heat and cool a room over a day*: an ASHP and a GSHP deliver the same loads."""

from __future__ import annotations

import contextlib
import io
from typing import Any

from scripts.data._common import rounded, run_page

PAGES = ("tutorials/heat-and-cool-a-room.rst",)


def build() -> dict[str, Any]:
    with contextlib.redirect_stdout(io.StringIO()):
        names = run_page(PAGES[0])
    air, ground, day = names["air"], names["ground"], names["day"]
    heating, cooling = day.index[day["load_W"] < 0], day.index[day["load_W"] > 0]

    def total(run: Any, mode: Any) -> list[Any]:
        hours = run.iloc[mode]
        kwh = float(hours["E_tot [W]"].sum()) / 1000
        heat = float(hours["Q_ref_iu [W]"].abs().sum()) / 1000
        room = float((hours["cop_sys [-]"] * hours["E_tot [W]"]).sum()) / 1000
        return [round(heat, 1), round(kwh, 2), round(room / kwh, 2)]

    return {
        "time": {
            "name": "Hour of the day",
            "start": 0,
            "step": 1,
            "count": len(day),
            "ticks": [0, 6, 12, 18, 24],
            "clock": True,
            "at": int(heating[-1]),
        },
        "bands": [
            {"from": int(heating[0]), "to": int(heating[-1]) + 1, "label": "Heating"},
            {"from": int(cooling[0]), "to": int(cooling[-1]) + 1, "label": "Cooling"},
        ],
        "panels": [
            {
                "name": "Electricity",
                "unit": "W",
                "series": [
                    {"name": "ASHP", "role": "ink", "values": rounded(air["E_tot [W]"], 1)},
                    {"name": "GSHP", "role": "ground", "values": rounded(ground["E_tot [W]"], 1)},
                ],
            },
            {
                "name": "Heat source and heat sink",
                "unit": "°C",
                "digits": 1,
                "zero": False,
                "series": [
                    {"name": "Outdoor air", "role": "ink", "values": rounded(day["outdoor_C"], 1)},
                    {
                        "name": "Ground loop into the GSHP",
                        "role": "ground",
                        "values": rounded(ground["T_bhe_f_out [°C]"], 2),
                    },
                ],
            },
        ],
        "table": {
            "title": "Totals of the day",
            "columns": ["Unit and mode", "Load [kWh]", "Electricity [kWh]", "System COP"],
            "digits": [None, 1, 2, 2],
            "rows": [
                ["ASHP, heating", *total(air, heating)],
                ["GSHP, heating", *total(ground, heating)],
                ["ASHP, cooling", *total(air, cooling)],
                ["GSHP, cooling", *total(ground, cooling)],
            ],
        },
    }
