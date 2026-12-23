"""The air through the evaporating coil of the default ASHP on a psychrometric chart: cooling a room and heating it."""

from __future__ import annotations

from typing import Any

from scripts.data._common import rounded
from tmhp import AirSourceHeatPump
from tmhp.defrost import saturation_humidity_ratio

HUMIDITIES = (0.3, 0.5, 0.8)
#: The evaporating coil of each mode: the option, its keys, the air it draws and the names of its states.
#: Cooling takes 4 kW out of a 27 °C room, heating gives 4 kW to a 20 °C room at 7 °C outdoors.
COILS: tuple[dict[str, Any], ...] = (
    {
        "option": "Indoor, cooling",
        "coil": "iu",
        "entering": "Room air",
        "leaving": "Leaving air",
        "temperatures": [6, 30],
        "at": 23,
        "ratios": [4, 20],
    },
    {
        "option": "Outdoor, heating",
        "coil": "ou",
        "entering": "Outdoor air",
        "leaving": "Leaving air",
        "temperatures": [-3, 9],
        "at": 5,
        "ratios": [1, 7],
    },
)


def solve(ashp: AirSourceHeatPump, coil: str, humidity: float) -> dict[str, Any]:
    """The states of the air [°C, g/kg] and the heat the coil takes up [W] at one humidity of the entering air."""
    if coil == "iu":
        row = ashp.analyze_steady(4000, 35.0, 27.0, RH_room=humidity)
    else:
        row = ashp.analyze_steady(-4000, 7.0, 20.0, RH_out=humidity)
    if row["failure_reason"] != "none" or row["Q_unmet [W]"]:
        raise RuntimeError(f"{coil} at {humidity:.0%}: {row['failure_reason']}")
    entering, leaving = (1000 * row[f"w_{coil}_a_{side} [kg/kg]"] for side in ("in", "out"))
    surface = row["T_ref_evap_sat [°C]"]
    return {
        "entering": (row[f"T_{coil}_a_in [°C]"], entering),
        "coil": (surface, min(entering, 1000 * saturation_humidity_ratio(surface))),
        "leaving": (row[f"T_{coil}_a_mid [°C]"], leaving),
        "supply": row[f"T_{coil}_a_out [°C]"],
        "sensible": row[f"Q_{coil}_sensible [W]"],
        "latent": row[f"Q_{coil}_latent [W]"],
    }


def build() -> dict[str, Any]:
    ashp = AirSourceHeatPump()
    axes, panels, series, notes, rows = [], [], [], [], []
    for i, coil in enumerate(COILS):
        low, high = coil["temperatures"]
        axis = {"name": "Air temperature", "unit": "°C", "digits": 1, "domain": [low, high], "at": coil["at"]}
        axes.append({**axis, "when": [i, None]})
        panels.append(
            {
                "name": "Water in the air",
                "unit": "g/kg",
                "digits": 1,
                "height": 270,
                "domain": coil["ratios"],
                "when": [i, None],
            }
        )
        saturated = [
            (T, w)
            for T in (low + 0.5 * step for step in range(2 * (high - low) + 1))
            if (w := 1000 * saturation_humidity_ratio(T)) <= coil["ratios"][1]
        ]
        series.append(
            {
                "name": "Saturated air",
                "role": "context",
                "panel": i,
                "when": [i, None],
                "x": rounded((T for T, _ in saturated), 1),
                "y": rounded((w for _, w in saturated), 2),
            }
        )
        for j, humidity in enumerate(HUMIDITIES):
            state = solve(ashp, coil["coil"], humidity)
            points = [state["coil"], state["leaving"], state["entering"]]
            places, ratios = rounded((T for T, _ in points), 2), rounded((w for _, w in points), 2)
            shared = {"panel": i, "when": [i, j], "x": places, "y": ratios}
            series.append(
                {"name": "Air through the coil", "role": "ink", "dashed": [places[:2]], **shared},
            )
            series.append(
                {
                    "name": "States",
                    "role": "ink",
                    "draw": "dots",
                    "labels": ["Coil", coil["leaving"], coil["entering"]],
                    "sides": ["left", "below", "above"],
                    "text": ["Coil", coil["leaving"], coil["entering"]],
                    **shared,
                }
            )
            heat = f"{state['sensible'] + state['latent']:,.0f} W from the air: {state['sensible']:,.0f} W sensible"
            dry = "and no latent heat; the coil stays dry."
            latent = f"and {state['latent']:,.0f} W latent." if state["latent"] else dry
            notes.append({"text": f"{heat} {latent}", "when": [i, j]})
            rows.append(
                [
                    coil["option"],
                    f"{humidity:.0%}".replace("%", " %"),
                    state["coil"][0],
                    *state["entering"],
                    *state["leaving"],
                    state["supply"],
                    round(state["sensible"], 0),
                    round(state["latent"], 0),
                ]
            )
    return {
        "x": axes,
        "choices": [
            {"name": "Coil", "options": [coil["option"] for coil in COILS]},
            {
                "name": "Humidity of the entering air",
                "options": [f"{100 * value:.0f} %" for value in HUMIDITIES],
                "at": 1,
            },
        ],
        "notes": notes,
        "panels": panels,
        "series": series,
        "table": {
            "title": "The states and the heat of each case",
            "columns": [
                "Coil",
                "Humidity",
                "Coil [°C]",
                "Entering [°C]",
                "Entering [g/kg]",
                "Leaving [°C]",
                "Leaving [g/kg]",
                "After the fan [°C]",
                "Sensible [W]",
                "Latent [W]",
            ],
            "digits": [None, None, 1, 1, 1, 1, 1, 1, 0, 0],
            "rows": [[round(value, 2) if isinstance(value, float) else value for value in row] for row in rows],
        },
    }
