"""The four part-load points of EN 14825: the model against the certified air-to-water units, and the heat it delivers."""

from __future__ import annotations

from typing import Any

import pandas as pd

from scripts.data._common import REPO_ROOT, rounded

CERTIFIED = "validation/data/keymark_en14825_summary.csv"
MODEL = "validation/data/part_load_figure/trajectory.csv"
INPUTS = (CERTIFIED, MODEL)


def build() -> dict[str, Any]:
    certified = pd.read_csv(REPO_ROOT / CERTIFIED)
    certified = certified[certified.application == "low"].set_index("point")
    model = pd.read_csv(REPO_ROOT / MODEL).set_index("point")
    outdoor = certified.t_outdoor_C.tolist()
    points = list(certified.index)

    def line(name: str, role: str, panel: int, values: pd.Series, **more: Any) -> dict[str, Any]:
        return {"name": name, "role": role, "panel": panel, "x": outdoor, "y": rounded(values, 3), **more}

    return {
        "x": {"name": "Outdoor air", "unit": "°C", "digits": 0, "domain": [-8, 13], "ticks": outdoor},
        "at": -7,
        "marks": [
            {"at": place, "label": point, "panel": 0, "left": point == "D"}
            for point, place in zip(points, outdoor, strict=True)
        ],
        "panels": [
            {"name": "COP", "digits": 2, "height": 240, "domain": [2, 9.5], "ticks": [2, 4, 6, 8]},
            {"name": "Heat", "unit": "kW", "digits": 2, "height": 130, "domain": [0, 6], "ticks": [0, 2, 4, 6]},
        ],
        "series": [
            line("Certified, 90th percentile", "context", 0, certified.cop_p90, base=rounded(certified.cop_p10, 3)),
            line("Certified, median", "context", 0, certified.cop_median, dash=True),
            line("TMHP", "ink", 0, model.cop.loc[points]),
            line("Asked for", "context", 1, model.q_required_W.loc[points] / 1000, dash=True),
            line("Delivered", "ink", 1, model.q_delivered_W.loc[points] / 1000),
        ],
        "table": {
            "title": "The four points",
            "columns": [
                "Point",
                "Outdoor air [°C]",
                "Leaving water [°C]",
                "Load [%]",
                "10th",
                "25th",
                "Median",
                "75th",
                "90th",
                "TMHP",
                "Asked for [kW]",
                "Delivered [kW]",
            ],
            "digits": [0, 0, 0, 0, 2, 2, 2, 2, 2, 2, 2, 2],
            "rows": [
                [
                    point,
                    *rounded([k.t_outdoor_C, m.lwt_C, 100 * k.plr], 1),
                    *rounded([k.cop_p10, k.cop_p25, k.cop_median, k.cop_p75, k.cop_p90, m.cop], 3),
                    *rounded([m.q_required_W / 1000, m.q_delivered_W / 1000], 3),
                ]
                for point in points
                for k, m in [(certified.loc[point], model.loc[point])]
            ],
        },
    }
