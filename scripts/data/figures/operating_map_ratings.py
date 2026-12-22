"""The standard rating points of each default machine on the operating map (``operating_range()``).

The map under the points is ``operating_map.py``'s where the machine is asked the same way there. The water of an
ASHPB rated at W55 enters at 47 °C with the flow that gives the 8 K rise of EN 14511 at the nameplate duty, which is
no tank temperature of that map: those columns are solved here.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from scripts.data.figures import operating_map
from scripts.data.figures.operating_map import AIR_HEATING, LIMITS, Machine
from tmhp import operating_limits
from tmhp.standard_conditions import en14511_condenser_water

INPUTS = ("scripts/data/figures/operating_map.py",)


def _speed(machine: Machine, row: pd.Series) -> float:
    """The compressor speed of a rating point [rev/s], which the table does not carry."""
    model = machine.model
    if machine.name == "GSHP":
        model = operating_map.at_brine(model, float(row["T_source_side [°C]"]))
    return float(model.analyze_steady(**row["inputs"])["cmp_rpm [rpm]"]) / 60


def _point(machine: Machine, row: pd.Series) -> dict[str, Any]:
    delivered = float(row["Q_delivered [W]"]) / 1000
    if row["meets_request"]:
        status, says = "meets", "runs and delivers the nameplate duty."
    elif row["runs"]:
        status, says = "short", f"runs short of the nameplate duty, held by {LIMITS[row['capacity_binding']][1]}."
    else:
        status, says = "off", f"off: {row['limit']}"
    return {
        "name": row["condition"].replace("-", "−"),
        "at": float(row["T_source_side [°C]"]),
        "kW": round(abs(float(row["Q_request [W]"])) / 1000, 3),
        "delivered": round(delivered, 3),
        "status": status,
        "cop": round(float(row["cop_sys [-]"]), 2),
        "rps": round(_speed(machine, row), 1),
        "says": says,
    }


def _case(machine: Machine, rows: pd.DataFrame, name: str, group: Any) -> dict[str, Any]:
    points = [_point(machine, row) for _, row in rows.iterrows()]
    case: dict[str, Any] = {"name": name, "points": points, "start": points[0]["at"]}
    if group == ("ASHPB", 55.0):
        water = en14511_condenser_water(55.0, machine.nameplate_W)
        solve, temperatures = operating_map.at_the_condenser(machine.model, water), (*AIR_HEATING, 25, 30, 35)
        return {**case, "columns": operating_map.columns(solve, temperatures, machine.top_kW)}
    return {**case, "from": name if machine.switch == "Mode" else f"{rows['T_tank_w [°C]'].iloc[0]:.0f} °C"}


def build() -> dict[str, Any]:
    with operating_limits.silenced():
        shown, rows = [], []
        for machine in operating_map.machines():
            table = machine.model.operating_range()
            if machine.switch == "Mode":
                names = {"heating": "Heating, room 20 °C", "cooling": "Cooling, room 27 °C"}
                groups = [(names[mode], mode, part) for mode, part in table.groupby("mode", sort=False)]
                switch = "Mode"
            else:
                groups = [(f"{leaving:.0f} °C", leaving, part) for leaving, part in table.groupby("T_load_side [°C]")]
                switch = "Water leaving the machine"
            shown.append(
                {
                    "name": machine.name,
                    "switch": switch,
                    "at": 0,
                    "cases": [_case(machine, part, name, (machine.name, key)) for name, key, part in groups],
                }
            )
            for _, row in table.iterrows():
                rows.append(
                    [
                        machine.name,
                        row["condition"].replace("-", "−"),
                        round(abs(float(row["Q_request [W]"])) / 1000, 1),
                        "yes" if row["meets_request"] else "short" if row["runs"] else "off",
                        round(float(row["cop_sys [-]"]), 2),
                    ]
                )
        return {
            "map": "operating-map",
            "machines": shown,
            "table": {
                "title": "The rating points of the default machines",
                "columns": ["Machine", "Condition", "Request [kW]", "Delivers it", "System COP"],
                "digits": [None, None, 1, None, 2],
                "rows": rows,
            },
        }
