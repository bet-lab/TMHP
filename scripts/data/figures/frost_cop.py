"""COP of the two air-source machines over the outdoor temperature with and without frost, and their time in defrost."""

from __future__ import annotations

from typing import Any

from scripts.data._common import rounded
from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler

HUMIDITIES = (0.5, 0.7, 0.84, 0.95)
#: Frost adjusts a row up to 5 °C and not above it: the last two warm points stand on either side of that step.
TEMPERATURES = (
    -20.0,
    -18.0,
    -16.0,
    -14.0,
    -12.0,
    -10.0,
    -8.0,
    -6.0,
    -4.0,
    -2.0,
    0.0,
    2.0,
    4.0,
    5.0,
    5.01,
    7.0,
    9.0,
    12.0,
)
#: The temperatures of the table under the plot.
QUOTED = (-15.0, -7.0, 0.0, 2.0, 7.0)
MACHINES: tuple[tuple[str, type, dict[str, float]], ...] = (
    ("ASHP, 20 °C room", AirSourceHeatPump, {"Q_r_iu": -3000.0, "T_a_room": 20.0}),
    ("ASHPB, 45 °C tank", AirSourceHeatPumpBoiler, {"Q_ref_tank": 8000.0, "T_tank_w": 45.0}),
)


def solve(model: Any, inputs: dict[str, float]) -> tuple[float, float]:
    """The system COP and the share of time in defrost [%] of a row that meets its request."""
    row = model.analyze_steady(**inputs, return_dict=True)
    if row["failure_reason"] != "none" or row["capacity_clamped"] is not None:
        raise RuntimeError(f"{inputs}: {row['failure_reason']}, {row['capacity_clamped']}")
    return row["cop_sys [-]"], 100 * row["defrost_fraction [-]"]


def build() -> dict[str, Any]:
    series, rows = [], []
    for i, (name, machine, inputs) in enumerate(MACHINES):
        frosting, frost_free = machine(), machine(defrost=False)

        for j, humidity in enumerate(HUMIDITIES):
            with_frost = {
                T0: solve(frosting, {**inputs, "T0": T0, "RH_out": humidity}) for T0 in (*TEMPERATURES, *QUOTED)
            }
            without = {
                T0: solve(frost_free, {**inputs, "T0": T0, "RH_out": humidity})[0] for T0 in (*TEMPERATURES, *QUOTED)
            }
            shared: dict[str, Any] = {"when": [i, j], "x": list(TEMPERATURES)}
            cop = rounded((with_frost[T0][0] for T0 in TEMPERATURES), 2)
            free = rounded((without[T0] for T0 in TEMPERATURES), 2)
            series.append({"name": "Without frost", "role": "context", "y": free, "base": cop, **shared})
            series.append({"name": "With frost and defrost", "role": "ink", "y": cop, **shared})
            share = rounded((with_frost[T0][1] for T0 in TEMPERATURES), 2)
            series.append({"name": "Time in defrost", "role": "water", "panel": 1, "y": share, **shared})
            rows.extend(
                [
                    *(name.split(",")[0], f"{100 * humidity:.0f} %", T0),
                    *(round(without[T0], 2), round(with_frost[T0][0], 2), round(with_frost[T0][1], 1)),
                ]
                for T0 in QUOTED
            )
    return {
        "x": {"name": "Outdoor air", "unit": "°C", "digits": 0, "domain": [-20, 12], "at": 2},
        "choices": [
            {"name": "Machine", "options": [machine[0] for machine in MACHINES]},
            {"name": "Outdoor humidity", "options": [f"{100 * value:.0f} %" for value in HUMIDITIES], "at": 2},
        ],
        "panels": [
            {"name": "System COP", "unit": "", "digits": 2, "height": 230, "domain": [1.5, 6.5]},
            {"name": "Time in defrost", "unit": "%", "digits": 1, "height": 110, "domain": [0, 10]},
        ],
        "series": series,
        "table": {
            "title": "The curves at some outdoor temperatures",
            "columns": [
                *("Machine", "Humidity", "Outdoor air [°C]"),
                *("COP without frost", "COP with frost", "Time in defrost [%]"),
            ],
            "digits": [None, None, 0, 2, 2, 1],
            "rows": rows,
        },
    }
