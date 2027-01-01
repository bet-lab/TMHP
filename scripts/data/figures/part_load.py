"""COP of an air-to-water unit against its load at fixed temperatures, from the top speed to the speed floor."""

from __future__ import annotations

import warnings
from typing import Any

from scripts.data._common import rounded
from scripts.validation import part_load_figure as study
from tmhp import AirSourceHeatPumpBoiler, OperatingLimitWarning

INPUTS = (
    "scripts/validation/part_load_figure.py",
    "validation/analysis/en14825_trend.py",
    "validation/floor.py",
)

OUTDOOR = (-15.0, -7.0, 2.0, 7.0, 12.0)
#: The leaving water is held at the first three temperatures, the entering water at the last.
WATER = (("Leaving 35 °C", 35.0), ("Leaving 45 °C", 45.0), ("Leaving 55 °C", 55.0), ("Entering 30 °C", 30.0))
#: Shares of the maximum heat that are asked for, closer together where the curves bend. The last lie below the floor.
SHARES = tuple(round(0.96 - 0.04 * i, 2) for i in range(15)) + tuple(round(0.38 - 0.02 * i, 2) for i in range(15))


def dashed(places: list[float], outside: list[bool]) -> list[list[float]]:
    """The stretches of a curve with an end outside the data of the compressor maps, as ``xy-chart`` dashes them."""
    found: list[list[float]] = []
    for i, (left, right) in enumerate(zip(places, places[1:], strict=False)):
        if not (outside[i] or outside[i + 1]):
            continue
        if found and found[-1][1] == left:
            found[-1][1] = right
        else:
            found.append([left, right])
    return found


def celsius(temperature: float) -> str:
    return f"{temperature:.0f} °C".replace("-", "−")


def axes(rated: str) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """The switch between the two meanings of a full load, the axis for each and the mark of the rated duty."""
    return (
        {"name": "Load as a share of", "options": ["Maximum heat", f"Rated {rated}"]},
        [
            {"name": "Heat, share of the maximum", "unit": "%", "digits": 0, "domain": [0, 100], "when": [None, 0]},
            {"name": f"Heat, share of the rated {rated}", "unit": "%", "digits": 0, "when": [None, 1]},
        ],
        [{"at": 100, "label": rated, "when": [None, 1]}],
    )


def runs(name: str, outdoor: float, water: float) -> bool:
    """Whether the unit has a duty at these temperatures: in cold air and against hot water its gas can be above the
    discharge limit at every one."""
    model = AirSourceHeatPumpBoiler(**study.MODEL_SETTINGS)
    if name.startswith("Entering"):
        row = model.analyze_steady(
            T_tank_w=water, T0=outdoor, Q_ref_tank=study.MAX_PROBE_W, m_dot_w=study.WATER_FLOW_KG_S
        )
    else:
        row, _ = study.solve_at_leaving_water(model, outdoor, water, study.MAX_PROBE_W, study.WATER_FLOW_KG_S)
    if row["failure_reason"] not in ("none", "discharge_temp_above_max"):
        raise RuntimeError(f"{name}, {outdoor} °C: {row['failure_reason']}")
    return row["failure_reason"] == "none"


def curves() -> dict[tuple[str, float], list[dict[str, Any]]]:
    """The points that run for every water and outdoor temperature the unit runs at, from the smallest load to the
    largest."""
    with warnings.catch_warnings():
        # The top of a curve is a request beyond the maximum, and the unit's default set point is above R32's limit.
        warnings.simplefilter("ignore", OperatingLimitWarning)
        found = {}
        for name, water in WATER:
            for outdoor in OUTDOOR:
                if not runs(name, outdoor, water):
                    continue
                rows = (
                    study.sweep_entering_water(SHARES, (outdoor, water))
                    if name.startswith("Entering")
                    else study.sweep_fixed_temperatures(((outdoor, water),), SHARES)
                )
                if others := {row["failure_reason"] for row in rows} - {"none", "compressor_min_speed"}:
                    raise RuntimeError(f"{name}, {outdoor} °C: {others}")
                # Where a limit holds the maximum below the rated duty there is no point of 9 kW: that row is the
                # maximum again, found less closely.
                running = [
                    row
                    for row in rows
                    if row["failure_reason"] == "none"
                    and not (row["is_nameplate"] and row["capacity_clamped"] == "max")
                ]
                found[name, outdoor] = sorted(running, key=lambda row: row["q_delivered_W"])
    return found


def build() -> dict[str, Any]:
    series: list[dict[str, Any]] = []
    rated: list[dict[str, Any]] = [
        {"name": "9 kW", "role": "context", "draw": "dots", "when": [i, 0], "x": [], "y": [], "text": []}
        for i in range(len(WATER))
    ]
    table = []
    for (name, outdoor), rows in curves().items():
        water = [option for option, _ in WATER].index(name)
        q_max = rows[0]["q_max_W"]
        cop = rounded((row["cop"] for row in rows), 3)
        for axis, full in enumerate((q_max, study.NOMINAL_W)):
            places = rounded((100 * row["q_delivered_W"] / full for row in rows), 1)
            series.append(
                {
                    "name": celsius(outdoor),
                    "role": f"step-{OUTDOOR.index(outdoor) + 1}",
                    "when": [water, axis],
                    "x": places,
                    "y": cop,
                    "dashed": dashed(places, [row["efficiency_extrapolated"] for row in rows]),
                    "open": "start",
                    "label": True,
                }
            )
        at_rated = next((row for row in rows if row["is_nameplate"]), None)
        if at_rated:
            rated[water]["x"].append(round(100 * at_rated["q_delivered_W"] / q_max, 1))
            rated[water]["y"].append(round(at_rated["cop"], 3))
            rated[water]["text"].append(f"9 kW at {celsius(outdoor)}, {at_rated['rps']:.0f} rev/s")
        peak = max(rows, key=lambda row: row["cop"])
        values = [
            rows[0]["q_delivered_W"] / 1000,
            q_max / 1000,
            rows[0]["cop"],
            peak["cop"],
            100 * peak["q_delivered_W"] / q_max,
            at_rated["cop"] if at_rated else float("nan"),
            rows[-1]["cop"],
        ]
        table.append([name, celsius(outdoor), *rounded(values, 3)])
    switch, places_of, marks = axes("9 kW")
    places_of[1]["domain"] = [0, 250]
    return {
        "x": places_of,
        "at": 60,
        "right": 58,
        "choices": [{"name": "Water", "options": [name for name, _ in WATER], "at": 1}, switch],
        "marks": marks,
        "panels": [{"name": "COP, outdoor air", "digits": 2, "height": 290, "domain": [1, 6]}],
        "series": series + rated,
        "table": {
            "title": "Smallest and largest heat, and the COP between them",
            "columns": [
                "Water",
                "Outdoor air",
                "Least heat [kW]",
                "Most heat [kW]",
                "COP, least heat",
                "Highest COP",
                "Highest COP at [% of most heat]",
                "COP, 9 kW",
                "COP, most heat",
            ],
            "digits": [0, 0, 2, 2, 2, 2, 0, 2, 2],
            "rows": table,
        },
    }
