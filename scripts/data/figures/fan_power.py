"""What a fan draws at part of its rated airflow, with the default curve and with the generic ASHRAE curve."""

from __future__ import annotations

from typing import Any

import numpy as np

from scripts.data._common import rounded
from tmhp.hx_fan import ASHRAE_VSD_COEFFICIENTS, SINGLE_ZONE_VAV_COEFFICIENTS, calc_fan_operating_point

CURVES = {"Default curve": SINGLE_ZONE_VAV_COEFFICIENTS, "ASHRAE curve": ASHRAE_VSD_COEFFICIENTS}
#: Rated airflow [m³/s] and power [W] of the fan; the curves are read as shares of them.
FAN = {"fan_ref_flow_rate": 1.0, "fan_ref_power": 100.0}


def _share(flow: float, curve: dict[str, Any]) -> float:
    """Power over the rated power [%] at a flow over the rated flow."""
    return float(calc_fan_operating_point(flow, FAN, curve)["power_W"])


def build() -> dict[str, Any]:
    flows = np.linspace(0.15, 1.0, 35)
    return {
        "x": {"name": "Airflow over the rated airflow", "unit": "%", "digits": 0, "domain": [0, 100]},
        "panels": [{"name": "Power over the rated power", "unit": "%", "digits": 0, "zero": True, "height": 210}],
        "series": [
            {
                "name": name,
                "role": role,
                "x": rounded(100 * flows, 1),
                "y": rounded([_share(flow, curve) for flow in flows], 2),
            }
            for (name, curve), role in zip(CURVES.items(), ("ink", "context"), strict=True)
        ],
        "table": {
            "title": "Fan power at part flow",
            "columns": ["Airflow [%]", "Default curve [%]", "ASHRAE curve [%]"],
            "digits": [0, 1, 1],
            "rows": [
                [100 * flow, *(round(_share(flow, curve), 1) for curve in CURVES.values())]
                for flow in (0.15, 0.25, 0.5, 0.75, 1.0)
            ],
        },
    }
