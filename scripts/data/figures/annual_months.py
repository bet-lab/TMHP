"""The year of *Calculate annual electricity and COP*: the 15th of each month, weighted with the days of the month."""

from __future__ import annotations

import contextlib
import io
import tempfile
from typing import Any

import pandas as pd

from scripts.data._common import rounded, run_page
from tmhp import AirSourceHeatPump

PAGES = ("tutorials/heat-and-cool-a-room.rst", "tutorials/annual-electricity.rst")
MONTHS = pd.date_range("2026-01-01", periods=12, freq="MS")


def days() -> pd.DataFrame:
    """The twelve days of the page's example file, run hour by hour; ``days`` is the weight of each hour."""
    # The page writes its file to the working directory.
    with (
        tempfile.TemporaryDirectory() as folder,
        contextlib.chdir(folder),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        names = run_page(PAGES[0], "def run_hours")
        run_page(PAGES[1], 'example.to_csv("hourly.csv")', names=names)
        hours = names["example"]
        chosen = hours[hours.index.day == 15]
        run = names["run_hours"](AirSourceHeatPump(), chosen)
    run.index = chosen.index
    return run.assign(days=run.index.days_in_month)


def build() -> dict[str, Any]:
    run = days()
    request, kwh = run["Q_request [W]"], run["E_tot [W]"] * run["days"] / 1000
    heat = run["cop_sys [-]"] * kwh

    def months(values: pd.Series, mode: pd.Series) -> list[float]:
        return values[mode].groupby(values[mode].index.month).sum().reindex(range(1, 13), fill_value=0.0).tolist()

    modes = {"Heating": request < 0, "Cooling": request > 0}
    bars = {name: months(kwh, mode) for name, mode in modes.items()}
    totals = [
        [name, round(heat[mode].sum(), 0), round(kwh[mode].sum(), 0), round(heat[mode].sum() / kwh[mode].sum(), 2)]
        for name, mode in modes.items()
    ]
    return {
        "x": {"name": "Month", "labels": MONTHS.strftime("%b").tolist(), "at": 0},
        "y": {"name": "Electricity", "unit": "kWh", "digits": 0},
        "stacked": True,
        "series": [
            {"name": "Heating", "role": "heat", "values": rounded(bars["Heating"], 1)},
            {"name": "Cooling", "role": "water", "values": rounded(bars["Cooling"], 1)},
        ],
        "table": {
            "title": "Totals of the year",
            "columns": ["Mode", "Heat to or from the room [kWh]", "Electricity [kWh]", "COP over the year"],
            "digits": [None, 0, 0, 2],
            "rows": totals,
        },
    }
