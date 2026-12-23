"""How hot each refrigerant may condense by default, and the tank temperature a boiler reaches at that limit."""

from __future__ import annotations

import warnings
from typing import Any

import tmhp
from tmhp.compressor_envelope import CONDENSING_TEMP_MAX_C, condensing_tank_cutout, default_condensing_temp_max

#: Where the bars start [°C]; the axis shows the upper part of the range only.
START_C = 40
#: Second names of a refrigerant already in the list.
ALIASES = {"IsoButane"}


def build() -> dict[str, Any]:
    rows = []
    with warnings.catch_warnings():
        # A boiler says when its cut-out caps the default set points; that is what the chart shows.
        warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)
        for refrigerant in sorted(set(CONDENSING_TEMP_MAX_C) - ALIASES):
            boiler = tmhp.AirSourceHeatPumpBoiler(ref=refrigerant)
            rows.append((refrigerant, default_condensing_temp_max(refrigerant), condensing_tank_cutout(boiler)))
        low, high = tmhp.AirSourceHeatPumpBoiler().T_tank_w_setpoints_requested
    # Two cut-outs that read the same stand in the order of the names: which is higher in the last bit depends on the
    # processor.
    rows.sort(key=lambda row: (row[1], round(row[2], 1), row[0]))
    return {
        "x": {"name": "Temperature", "unit": "°C", "domain": [START_C, 100], "ticks": [40, 50, 60, 70, 80, 90, 100]},
        "left": 92,
        "right": 62,
        "bands": [{"from": low, "to": high, "label": f"ASHPB set points, {low:.0f}–{high:.0f} °C"}],
        "keys": [
            {"role": "heat", "mark": "fill", "label": "Condensing temperature, up to the limit"},
            {"role": "ink", "mark": "dot", "label": "Tank cut-out at the nameplate duty"},
        ],
        "rows": [
            {
                "name": refrigerant,
                "text": f"{limit:.0f} °C",
                "segments": [{"from": START_C, "to": limit, "role": "heat"}],
                "marks": [{"at": round(cutout, 1), "kind": "dot", "role": "ink"}],
            }
            for refrigerant, limit, cutout in rows
        ],
        "table": {
            "title": "Condensing limits and tank cut-outs",
            "columns": ["Refrigerant", "T_cond_max [°C]", "Tank cut-out [°C]"],
            "digits": [None, 0, 1],
            "rows": [[refrigerant, limit, round(cutout, 1)] for refrigerant, limit, cutout in rows],
        },
    }
