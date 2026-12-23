"""What the default ASHPB (air-to-water) becomes as its nominal capacity grows."""

from __future__ import annotations

from typing import Any

from scripts.data._common import rounded
from tmhp import AirSourceHeatPumpBoiler

CAPACITIES = [float(kw) for kw in range(3, 31)]
#: The capacity of the example on the page [kW].
EXAMPLE = 9.0


def build() -> dict[str, Any]:
    models = {kw: AirSourceHeatPumpBoiler(hp_capacity=1000 * kw) for kw in CAPACITIES}
    quantities = (
        ("Compressor displacement", "cm³/rev", 0, 200, lambda model: 1e6 * model.V_cmp_ref),
        ("Outdoor-coil conductance", "W/K", 0, 5000, lambda model: model.UA_ou_rated),
        ("Largest airflow", "m³/s", 2, 3, lambda model: model.dV_fan_a_max),
        ("Tank volume", "L", 0, 200, lambda model: 1000 * model.V_tank_full),
    )
    return {
        "x": {
            "name": "Nominal capacity",
            "unit": "kW",
            "digits": 0,
            "domain": [0, CAPACITIES[-1]],
            "ticks": [0, 10, 20, 30],
        },
        "at": EXAMPLE,
        "columns": 2,
        "panels": [
            {"name": name, "unit": unit, "digits": digits, "domain": [0, highest], "height": 110}
            for name, unit, digits, highest, _ in quantities
        ],
        "series": [
            {
                "name": name,
                "role": "ink" if panel < 3 else "context",
                "panel": panel,
                "x": CAPACITIES,
                "y": rounded([read(models[kw]) for kw in CAPACITIES], 3),
            }
            for panel, (name, _, _, _, read) in enumerate(quantities)
        ],
        "marks": [
            {"at": EXAMPLE, "panel": panel, **({} if panel else {"label": "Example"})}
            for panel in range(len(quantities))
        ],
        "table": {
            "title": "Sizes in numbers",
            "columns": ["Capacity [kW]", *(f"{name} [{unit}]" for name, unit, *_ in quantities)],
            "digits": [0, *(digits for _, _, digits, *_ in quantities)],
            "rows": [
                [kw, *(round(read(models[kw]), digits + 1) for _, _, digits, _, read in quantities)]
                for kw in (3.0, 6.0, 9.0, 15.0, 30.0)
            ],
        },
    }
