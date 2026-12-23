"""The same 4 kW asked for as coil heat and as sensible heat of the room: what the coil and the room get."""

from __future__ import annotations

from typing import Any

from scripts.data._common import run_page

PAGES = ("concepts/models/ashp.rst",)


def build() -> dict[str, Any]:
    names = run_page(PAGES[0], "room = ashp.analyze_steady")
    rows, table = [], []
    for basis, title in (("total", "Total basis"), ("sensible", "Sensible basis")):
        row = names["coil" if basis == "total" else "room"]
        assert row["request_basis"] == basis and not row["Q_unmet [W]"]
        sensible, latent, room = (row[f"{key} [W]"] for key in ("Q_iu_sensible", "Q_iu_latent", "Q_room_sensible"))
        rows += [
            {
                "name": f"{title}: coil",
                "text": f"uses {row['E_tot [W]']:,.0f} W",
                "segments": [
                    {"from": 0, "to": round(sensible, 0), "role": "water", "label": f"{sensible:,.0f} W"},
                    {
                        "from": round(sensible, 0),
                        "to": round(sensible + latent, 0),
                        "role": "context",
                        "label": f"{latent:,.0f} W",
                    },
                ],
            },
            {
                "name": f"{title}: room",
                "segments": [{"from": 0, "to": round(room, 0), "role": "water", "label": f"{room:,.0f} W"}],
            },
        ]
        table.append(
            [
                basis,
                *(round(value, 0) for value in (sensible + latent, sensible, latent, row["E_iu_fan [W]"], room)),
                round(row["E_tot [W]"], 0),
            ]
        )
    return {
        "x": {"name": "Heat", "unit": "W", "domain": [0, 6000], "ticks": [0, 2000, 4000, 6000]},
        "left": 164,
        "right": 96,
        "keys": [
            {"label": "Sensible heat", "role": "water", "mark": "fill"},
            {"label": "Latent heat", "role": "context", "mark": "fill"},
        ],
        "marks": [{"at": 4000}],
        "rows": rows,
        "table": {
            "title": "The heat balance of each request",
            "columns": [
                "Basis",
                "Coil heat [W]",
                "Sensible [W]",
                "Latent [W]",
                "Indoor fan [W]",
                "Out of the room air [W]",
                "Electricity [W]",
            ],
            "digits": [None, 0, 0, 0, 0, 0, 0],
            "rows": table,
        },
    }
