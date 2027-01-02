"""COP bias and mean absolute error of each group of units, from the committed parity results."""

from __future__ import annotations

from typing import Any

from scripts.data.figures.parity_ashp import DAIKIN, FUJITSU, committed
from scripts.data.figures.parity_ashpb import GROUPS, UNITS, group

INPUTS = (
    *(f"validation/results/{slug}.csv" for slug in UNITS + DAIKIN + FUJITSU),
    "scripts/data/figures/parity_ashp.py",
    "scripts/data/figures/parity_ashpb.py",
)


def build() -> dict[str, Any]:
    ashpb, daikin, fujitsu = committed(UNITS), committed(DAIKIN), committed(FUJITSU)
    groups = [
        ("ASHPB", ashpb),
        ("No injection", group(ashpb, GROUPS[1])),
        ("Injection", group(ashpb, GROUPS[2])),
        ("ASHP, Daikin", daikin),
        ("Daikin, cooling", daikin[daikin["mode"] == "cooling"]),
        ("Daikin, heating", daikin[daikin["mode"] == "heating"]),
        ("ASHP, Fujitsu", fujitsu),
    ]
    rows, table = [], []
    for name, points in groups:
        bias, error = float(points.bias.mean()), float(points.bias.abs().mean())
        role = "context" if points is fujitsu else "ink"
        rows.append(
            {
                "name": name,
                "text": f"{bias:+.1f} %, {error:.1f} %".replace("-", "−"),
                "segments": [{"from": round(min(bias, 0), 2), "to": round(max(bias, 0), 2), "role": role}],
                "marks": [{"at": round(error, 2), "kind": "open", "role": role}],
            }
        )
        table.append(
            [
                name,
                points.slug.nunique(),
                len(points),
                round(bias, 3),
                round(error, 3),
                round(float(points.bias.abs().max()), 1),
            ]
        )
    return {
        "x": {"name": "COP error", "unit": "%", "domain": [-20, 30], "ticks": [-20, -10, 0, 10, 20, 30]},
        "marks": [{"at": 0}],
        "left": 140,
        "right": 122,
        "keys": [
            {"mark": "fill", "role": "ink", "label": "Bias"},
            {"mark": "open", "role": "ink", "label": "Mean absolute error"},
            {"mark": "fill", "role": "context", "label": "Not scored"},
        ],
        "rows": rows,
        "table": {
            "title": "Bias, mean and largest absolute error",
            "columns": ["Group", "Units", "Points", "Bias [%]", "Mean absolute error [%]", "Largest error [%]"],
            "digits": [0, 0, 0, 1, 1, 1],
            "rows": table,
        },
    }
