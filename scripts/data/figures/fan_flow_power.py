"""Electricity of the default ASHP over the airflow of one fan, with the airflow the model chooses."""

from __future__ import annotations

from typing import Any

from scripts.data._common import rounded
from tmhp import AirSourceHeatPump

FANS = (("Outdoor fan", "ou"), ("Indoor fan", "iu"))
DUTIES = (2000.0, 4000.0)
#: The airflow of the fan that is held, as a share of its largest [%].
SHARES = (20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100)


def solve(ashp: AirSourceHeatPump, duty: float) -> dict[str, float] | None:
    """Cooling of a 27 °C room at 35 °C outdoors; None where the unit does not carry the duty."""
    row = ashp.analyze_steady(duty, 35.0, 27.0, verbose=False)
    if row["failure_reason"] != "none" or row["Q_unmet [W]"]:
        return None
    return {name: row[f"{name} [W]"] for name in ("E_cmp", "E_ou_fan", "E_iu_fan", "E_tot")} | {
        fan: 100 * row[f"dV_{fan}_a [m3/s]"] / getattr(ashp, f"dV_{fan}_fan_a_max") for _, fan in FANS
    }


def build() -> dict[str, Any]:
    free = AirSourceHeatPump()
    chosen = [solve(free, duty) for duty in DUTIES]
    panels, series, rows = [], [], []
    for i, (fan_name, fan) in enumerate(FANS):
        largest = getattr(free, f"dV_{fan}_fan_a_max")
        held = {
            share: AirSourceHeatPump(
                **{f"dV_{fan}_fan_a_min": share / 100 * largest, f"dV_{fan}_fan_a_max": share / 100 * largest}
            )
            for share in SHARES
        }
        for j, duty in enumerate(DUTIES):
            best = chosen[j]
            assert best is not None
            place = round(best[fan], 1)
            points: dict[float, dict[str, float]] = {place: best}
            for share, ashp in held.items():
                if abs(share - place) > 1 and (row := solve(ashp, duty)) is not None:
                    points[share] = row
            shares = sorted(points)
            total = rounded((points[share]["E_tot"] for share in shares), 1)
            compressor = rounded((points[share]["E_cmp"] for share in shares), 1)
            panel, when = len(panels), [i, j]
            panels.append({"name": "Electricity", "unit": "W", "digits": 0, "height": 250, "when": when})
            shared = {"panel": panel, "when": when, "x": shares}
            series.append({"name": "Compressor and both fans", "role": "ink", "y": total, "base": compressor, **shared})
            # The cursor stops at every airflow of the axis, also below the smallest that carries the duty.
            refused = [share for share in SHARES if share < shares[0]]
            every = {"x": [*refused, *shares], "y": [*(None for _ in refused), *compressor]}
            series.append({"name": "Compressor", "role": "context", **shared, **every})
            series.append(
                {
                    **{"name": "The model's choice", "role": "ink", "draw": "dots", "panel": panel, "when": when},
                    **{"x": [place], "y": [round(best["E_tot"], 1)], "text": ["The model's choice"]},
                    **{"labels": ["Model’s choice"], "sides": ["above"]},
                }
            )
            for share in shares:
                row = points[share]
                if share == place or share in (30, 50, 70, 100):
                    rows.append(
                        [fan_name, f"{duty / 1000:.0f} kW", share, *(round(row[key], 1) for key in list(row)[:4])]
                    )
    return {
        "x": {"name": "Airflow", "unit": "% of largest", "digits": 0, "domain": [20, 100]},
        "at": 60,
        "right": 48,
        "choices": [
            {"name": "Fan", "options": [name for name, _ in FANS]},
            {"name": "Cooling duty", "options": [f"{duty / 1000:.0f} kW" for duty in DUTIES]},
        ],
        "panels": panels,
        "series": series,
        "table": {
            "title": "Electricity at some airflows",
            "columns": [
                "Fan",
                "Duty",
                "Airflow [% of largest]",
                "Compressor [W]",
                "Outdoor fan [W]",
                "Indoor fan [W]",
                "Total [W]",
            ],
            "digits": [None, None, 0, 0, 1, 1, 0],
            "rows": rows,
        },
    }
