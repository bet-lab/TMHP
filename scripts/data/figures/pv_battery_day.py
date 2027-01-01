"""A clear day of an ASHPB with an array and a battery: where the array's power goes, and what serves the boiler."""

from __future__ import annotations

import warnings
from typing import Any

import numpy as np
import pandas as pd

import tmhp
from scripts.data._common import rounded
from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem

DT_S = 600
STEPS = 24 * 3600 // DT_S
JOULES = 3.6e6
A_PV_M2 = 10.0
#: The larger battery first; the other has the default size.
BATTERIES_KWH = (8.0, EnergyStorageSystem().C_ess_max / JOULES)

#: The name of a power in the chart, its result key, and its colour: that of the sun for what the array gives the boiler.
FROM_THE_ARRAY = (
    ("Output", "E_pv_out", "context"),
    ("To the boiler", "E_pv_to_inv", "heat"),
    ("To the battery", "E_ess_chg", "water"),
    ("Discarded", "E_dump", "power"),
)

#: The rows of the table: the energy and its result key.
ROWS = (
    ("Array output", "E_pv_out"),
    ("To the boiler", "E_pv_to_inv"),
    ("Into the battery", "E_ess_chg"),
    ("Discarded", "E_dump"),
    ("Loss of the charge controller", "Q_l_ctrl"),
    ("Load of the boiler", "E_tot"),
    ("From the inverter", "E_inv_out"),
    ("From the grid", "E_grid_import"),
)


def day() -> dict[str, np.ndarray]:
    """The inputs of the day: two draws, 1 to 15 °C outdoors, and a clear sky."""
    hour = np.arange(STEPS) * DT_S / 3600

    def draw(centre: float, width: float, peak_lpm: float) -> np.ndarray:
        return peak_lpm / 60_000 * np.exp(-0.5 * ((hour - centre) / width) ** 2)

    sun = np.clip(np.sin((hour - 6) * np.pi / 12), 0, 1)
    return {
        "dhw_usage_schedule": draw(7.0, 0.35, 12.0) + draw(20.0, 0.55, 8.0),
        "T0_schedule": 8.0 + 7.0 * np.sin((hour - 9) * np.pi / 12),
        "I_DN_schedule": 800.0 * sun,
        "I_dH_schedule": 150.0 * sun,
    }


def run(battery_kWh: float) -> pd.DataFrame:
    """The day with a battery of this size; the array is the same."""
    model = tmhp.ASHPB_PV_ESS(
        pv=PhotovoltaicSystem(A_pv=A_PV_M2), ess=EnergyStorageSystem(C_ess_max=battery_kWh * JOULES)
    )
    with warnings.catch_warnings():
        # The first and the last step of the sun lie partly below the horizon.
        warnings.simplefilter("ignore", UserWarning)
        return model.analyze_dynamic(STEPS * DT_S, DT_S, T_tank_w_init_C=64.0, **day())


def build() -> dict[str, Any]:
    names = [f"{size:g} kWh" for size in BATTERIES_KWH]
    array, load, charge, table = [], [], [], []
    for at, size in enumerate(BATTERIES_KWH):
        rows = run(size)
        to_inverter, given_back = rows["E_pv_to_inv [W]"], rows["E_ess_dis [W]"]
        eta = rows["E_inv_out [W]"].sum() / (to_inverter + given_back).sum()
        supply = (
            ("Load", rows["E_tot [W]"], "context"),
            ("Array", eta * to_inverter, "heat"),
            ("Battery", eta * given_back, "water"),
            ("Grid", rows["E_grid_import [W]"], "power"),
        )
        array += [
            {"name": name, "role": role, "values": rounded(rows[f"{key} [W]"] / 1000, 3), "when": [at]}
            for name, key, role in FROM_THE_ARRAY
        ]
        load += [
            {"name": name, "role": role, "values": rounded(values / 1000, 3), "when": [at]}
            for name, values, role in supply
        ]
        state = [EnergyStorageSystem().SOC_init, *rows["SOC_ess [-]"]]
        charge.append(
            {
                "name": "Charge",
                "role": "water",
                "values": rounded(np.array(state) * 100, 1),
                "ends": True,
                "when": [at],
            }
        )
        table += [[names[at], what, round(float(rows[f"{key} [W]"].sum()) * DT_S / JOULES, 2)] for what, key in ROWS]
    return {
        "time": {
            "name": "Hour of the day",
            "start": 0,
            "step": DT_S / 3600,
            "count": STEPS,
            "ticks": [0, 6, 12, 18, 24],
            "clock": True,
            "at": 12 * 6,
        },
        "choices": [{"name": "Battery", "options": names}],
        "panels": [
            {"name": "Power of the array", "unit": "kW", "digits": 2, "series": array},
            {"name": "Supply of the boiler", "unit": "kW", "digits": 2, "series": load},
            {
                "name": "State of charge",
                "unit": "%",
                "digits": 0,
                "domain": [0, 108],
                "ticks": [0, 50, 100],
                "limits": [{"value": 100 * EnergyStorageSystem().SOC_min, "label": "Floor"}],
                "series": charge,
            },
        ],
        "table": {
            "title": "The day’s energy",
            "columns": ["Battery", "Energy", "kWh"],
            "digits": [None, None, 2],
            "rows": table,
        },
    }
