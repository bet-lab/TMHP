"""Three hours of a machine that cycles, with the steady and with the dynamic borehole."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

import tmhp
from scripts.data._common import rounded

DT_S = 60
HOURS, SHOWN = 12, 3  # cycling from a rested borehole; the chart and the means are the last hours
RUNS_MIN = ((10, 20), (60, 120))  # compressor on, off
RUN_NAMES = ("10 min on, 20 min off", "1 h on, 2 h off")
MODELS = {"steady": False, "dynamic": None}  # the ``borehole_dynamics`` argument
OUTDOOR_C, SUMMER_C = 5.0, 32.0
TANK_START_C, TANK_LPM = 50.0, 1.4  # hot water at 40 °C, the heat the compressor delivers on average
HOT_WATER = "Hot water"
ROOM_W = {"Heating": (-4000.0, 20.0, OUTDOOR_C), "Cooling": (4000.0, 26.0, SUMMER_C)}  # duty, room, outdoor air
DAY = "Hot water, draws at 6–9 h and 17–22 h"
DAY_DT_S, DAY_LPM, DAY_START_C = 600, 4.0, 55.0


def hot_water(on: int, off: int, dynamics: bool | None) -> pd.DataFrame:
    """The default boiler on a 500 L tank, allowed to run for ``on`` of every ``on + off`` minutes."""
    period = (on + off) / 60
    starts = np.arange(round(24 / period)) * period
    boiler = tmhp.GroundSourceHeatPumpBoiler(
        borehole_dynamics=dynamics, hp_on_schedule=[(start, start + on / 60) for start in starts], r0=0.35, H=1.3
    )
    steps = HOURS * 3600 // DT_S
    draw = np.full(steps, TANK_LPM / 60_000)
    return boiler.analyze_dynamic(steps * DT_S, DT_S, TANK_START_C, draw, np.full(steps, OUTDOOR_C))


def room(load: float, room_C: float, outdoor_C: float, on: int, off: int, dynamics: bool | None) -> pd.DataFrame:
    """The default ground-source heat pump at its full 4 kW for ``on`` of every ``on + off`` minutes."""
    steps = HOURS * 3600 // DT_S
    minute = np.arange(steps) * DT_S / 60
    schedule = np.where(minute % (on + off) < on, load, 0.0)
    return tmhp.GroundSourceHeatPump(borehole_dynamics=dynamics).analyze_dynamic(
        steps * DT_S, DT_S, schedule, np.full(steps, outdoor_C), np.full(steps, room_C)
    )


def day(dynamics: bool | None) -> pd.DataFrame:
    """The second day of the default boiler and tank with a morning and an evening draw, on its thermostat."""
    steps = 2 * 86_400 // DAY_DT_S
    hour = np.arange(steps) * DAY_DT_S / 3600 % 24
    draw = np.where(((hour >= 6) & (hour < 9)) | ((hour >= 17) & (hour < 22)), DAY_LPM / 60_000, 0.0)
    frame = tmhp.GroundSourceHeatPumpBoiler(borehole_dynamics=dynamics).analyze_dynamic(
        steps * DAY_DT_S, DAY_DT_S, DAY_START_C, draw, np.full(steps, OUTDOOR_C)
    )
    return frame.iloc[steps // 2 :]


def means(frame: pd.DataFrame) -> tuple[float, float]:
    """The fluid entering the running heat pump [°C], averaged over its running time, and the COP over the time."""
    boiler = "Q_ref_tank [W]" in frame
    share = frame["runtime_fraction [-]"] if boiler else (frame["E_cmp [W]"] > 0).astype(float)
    fluid = frame["T_bhe_f_out_running [°C]" if boiler else "T_bhe_f_out [°C]"].where(share > 0)
    heat = frame["Q_ref_tank [W]" if boiler else "Q_ref_iu [W]"].abs()
    return float((fluid * share).sum() / share.sum()), float(heat.sum() / frame["E_tot [W]"].sum())


def runs() -> dict[tuple[str, int], dict[str, pd.DataFrame]]:
    """The last hours of every case: (machine, place in RUNS_MIN) -> borehole model -> rows."""
    last = slice(-SHOWN * 3600 // DT_S, None)
    cases: dict[tuple[str, int], dict[str, pd.DataFrame]] = {}
    for index, rhythm in enumerate(RUNS_MIN):
        cases[HOT_WATER, index] = {name: hot_water(*rhythm, use).iloc[last] for name, use in MODELS.items()}
    for machine, inputs in ROOM_W.items():
        for index, rhythm in enumerate(RUNS_MIN):
            cases[machine, index] = {name: room(*inputs, *rhythm, use).iloc[last] for name, use in MODELS.items()}
    return cases


def build() -> dict[str, Any]:
    cases = runs()
    machines = [HOT_WATER, *ROOM_W]
    ground = float(tmhp.GroundSourceHeatPumpBoiler().Ts)
    look = {"steady": ("Steady borehole", "context"), "dynamic": ("Dynamic borehole", "ink")}

    def panel(place: int, name: str, unit: str, column: str, step: float, running: bool) -> dict[str, Any]:
        """One plot of one machine: a column of both borehole models, for each rhythm of the compressor."""
        series, values = [], []
        for index in range(len(RUNS_MIN)):
            for model, frame in cases[machines[place], index].items():
                shown = frame[column].where(frame["E_cmp [W]"] > 0) if running else frame[column]
                values += [value for value in shown if math.isfinite(value)]
                one = {"name": look[model][0], "role": look[model][1], "values": rounded(shown, 3 if running else 2)}
                series.append({**one, "when": [None, index], **({"missing": "off"} if running else {})})
        first, last = math.ceil(min(values) / step), math.floor(max(values) / step)
        ticks = [round(tick * step, 1) for tick in range(first, last + 1)] if running else None
        return {
            "name": name,
            "unit": unit,
            "digits": 2 if running else 1,
            "zero": False,
            **(
                {"ticks": ticks}
                if ticks
                else {"domain": [math.floor(min([*values, ground]) - 1), math.ceil(max([*values, ground]) + 0.5)]}
            ),
            "when": [place, None],
            "series": series,
        }

    panels = []
    for place, machine in enumerate(machines):
        fluid = panel(place, "Fluid entering the heat pump", "°C", "T_bhe_f_out [°C]", 2, running=False)
        limit = {"value": ground, "label": "Undisturbed ground", "below": machine == "Cooling"}
        cop = panel(place, "COP while running", "", "cop_sys [-]", 0.5 if machine == "Cooling" else 0.2, running=True)
        panels += [{**fluid, "limits": [limit]}, cop]

    rows: list[list[Any]] = []
    pairs = {f"{machine}, {RUN_NAMES[index]}": pair for (machine, index), pair in cases.items()}
    pairs[DAY] = {name: day(use) for name, use in MODELS.items()}
    for name, pair in pairs.items():
        (cold, low), (warm, high) = means(pair["steady"]), means(pair["dynamic"])
        rows.append([name, *rounded([cold, warm, low, high, 100 * (high / low - 1)], 2)])
    return {
        "choices": [{"name": "Machine", "options": machines}, {"name": "Compressor", "options": list(RUN_NAMES)}],
        "time": {
            "name": "Time",
            "start": 0,
            "step": DT_S / 60,
            "count": SHOWN * 3600 // DT_S,
            "unit": "min",
            "ticks": [0, 30, 60, 90, 120, 150, 180],
            "at": 7,
        },
        "bands": [
            {"from": start, "to": start + on, "when": [None, index]}
            for index, (on, off) in enumerate(RUNS_MIN)
            for start in range(0, SHOWN * 60, on + off)
        ],
        "panels": panels,
        "table": {
            "title": "Means of each case",
            "columns": ["Case", "Steady [°C]", "Dynamic [°C]", "COP, steady", "COP, dynamic", "COP gain [%]"],
            "digits": [None, 1, 1, 2, 2, 1],
            "rows": rows,
        },
    }
