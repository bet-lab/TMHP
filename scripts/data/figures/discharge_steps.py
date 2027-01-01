"""How an ASHPB holds its discharge temperature as the tank warms: a smaller duty, or first a cooled suction."""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from itertools import groupby
from typing import Any

import tmhp
from scripts.data._common import rounded

#: The hottest discharge gas first.
REFRIGERANTS = ("R717", "R32", "R290")
OUTDOOR_C = (0.0, -15.0)
#: The lowest suction quality, ``x_suction_min``: dry, the default, and a unit that cools its suction.
SUCTION = {"Dry (default)": 1.0, "Cooled, down to 0.9": 0.9}
REQUEST_W = 15_000.0
#: The tank warms from the first to the last temperature [°C].
TANK_C = (14.0, 68.0)
STRIDE_K = 3.0
#: Where one step follows another is found to this width [K].
EDGE_K = 0.1
#: Steps that hold over less than this are left out [K]. Just above the condensing limit, the search of a cooled suction
#: gives a state at the speed ceiling for 0.2 K, in which the unit delivers less than with a dry one. The page says so.
SLIVER_K = 0.5
#: The curve without the limit is drawn up to here, below the numbers of the steps [°C].
TOP_C = 240.0
#: What holds the smaller duty, by the result key ``capacity_binding``.
LIMITS = {
    "discharge_temperature": "the discharge limit",
    "condensing_temperature": "the condensing limit of {condensing:g} °C",
    "pressure_ratio": "the pressure-ratio limit of {ratio:g}",
    "compressor": "the speed ceiling of {speed:g} rev/s",
    "outdoor_coil": "the outdoor coil",
}


@dataclass(frozen=True)
class Point:
    """One tank temperature: the state of the compressor, and the steps taken there.

    ``cooling`` is how far the suction is cooled: 0 not at all, 1 less superheat, 2 wet. A smaller duty is a step of
    its own, because another limit can hold it whatever the suction is.
    """

    tank: float
    runs: bool
    cooling: int
    discharge: float
    superheat: float
    quality: float
    kW: float
    held: str | None

    @property
    def state(self) -> tuple[bool, int, bool]:
        """What changes from one step to the next."""
        return self.runs, self.cooling, self.held is not None

    def taken(self, step: int) -> bool:
        """Whether step 1 (less superheat), 2 (wet suction) or 3 (a smaller duty) is taken here."""
        return self.held is not None if step == 3 else self.cooling >= step


def solve(model: tmhp.AirSourceHeatPumpBoiler, outdoor: float, tank: float) -> Point:
    row = model.analyze_steady(T_tank_w=tank, T0=outdoor, Q_ref_tank=REQUEST_W)
    kW = float(row["Q_ref_tank [W]"]) / 1000
    if not row["hp_is_on"] or row["failure_reason"] != "none":
        return Point(tank, False, 0, *[float("nan")] * 3, 0.0, None)
    quality = float(row["quality_ref_cmp_in [-]"])
    held = str(row["capacity_binding"]) if row["capacity_clamped"] == "max" else None
    cooling = 2 if quality < 1 else 1 if row["discharge_control"] else 0
    gas, superheat = float(row["T_ref_cmp_out [°C]"]), float(row["dT_ref_superheat [K]"])
    return Point(tank, True, cooling, gas, superheat, quality, kW, held)


def warm(model: tmhp.AirSourceHeatPumpBoiler, outdoor: float) -> list[Point]:
    """The tank from cold to warm, with a point on either side of every change of step."""
    count = round((TANK_C[1] - TANK_C[0]) / STRIDE_K)
    coarse = [solve(model, outdoor, TANK_C[0] + i * STRIDE_K) for i in range(count + 1)]
    points = [coarse[0]]
    for upper in coarse[1:]:
        lower = points[-1]
        while lower.state != upper.state:
            a, b = lower, upper
            while b.tank - a.tank > EDGE_K:
                middle = solve(model, outdoor, (a.tank + b.tank) / 2)
                a, b = (middle, b) if middle.state == lower.state else (a, middle)
            points += [a, b] if a is not lower else [b]
            lower = b
        points.append(upper)
    points = sorted({point.tank: point for point in points}.values(), key=lambda point: point.tank)
    off = next((i for i, point in enumerate(points) if not point.runs), len(points))
    return without_slivers(points[:off])


def without_slivers(points: list[Point]) -> list[Point]:
    """The points without the steps between two others that hold over less than ``SLIVER_K``."""
    steps = [list(step) for _, step in groupby(points, key=lambda point: point.state)]
    wide = [step for step in steps[1:-1] if step[-1].tank - step[0].tank >= SLIVER_K]
    return [point for step in (*steps[:1], *wide, *steps[1:][-1:]) for point in step]


def note(model: tmhp.AirSourceHeatPumpBoiler, points: list[Point]) -> str:
    """Where the duty leaves the request, and the limits that hold it down, in the order they do."""
    cool = max(point.discharge for point in points) < model.T_dis_max - 0.1
    gas = "The discharge gas stays below its limit, so the suction is not cooled. " if cool else ""
    reduced = [point for point in points if point.held]
    start = "From the start" if reduced[0] is points[0] else f"From {reduced[0].tank:.0f} °C on"
    values = {"condensing": model.T_cond_max, "ratio": model.PR_cycle_max, "speed": model.rps_max}
    names = [LIMITS[name].format(**values) for name in dict.fromkeys(str(point.held) for point in reduced)]
    return f"{gas}{start}, the duty is held down by " + ", then by ".join(names) + "."


def free(ref: str, outdoor: float) -> tuple[list[float], list[float]]:
    """The discharge temperature of the same machine without the limit, up to ``TOP_C``."""
    model = tmhp.AirSourceHeatPumpBoiler(ref=ref, T_dis_max=None)
    tanks, values = [], []
    tank = TANK_C[0]
    while tank <= TANK_C[1]:
        point = solve(model, outdoor, tank)
        if not point.runs or point.discharge > TOP_C:
            break
        tanks.append(tank)
        values.append(point.discharge)
        tank += STRIDE_K
    return tanks, values


def build() -> dict[str, Any]:
    warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)
    series: list[dict[str, Any]] = []
    bands: list[dict[str, Any]] = []
    marks: list[dict[str, Any]] = []
    limits: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    rows = []
    ways = ("Dry suction", "Cooled suction")
    for i, ref in enumerate(REFRIGERANTS):
        models = [tmhp.AirSourceHeatPumpBoiler(ref=ref, x_suction_min=floor) for floor in SUCTION.values()]
        limit = models[0].T_dis_max
        limits.append({"value": limit, "label": f"Limit, {limit:g} °C", "below": True, "when": [i, None, None]})
        for j, outdoor in enumerate(OUTDOOR_C):
            x, y = free(ref, outdoor)
            series.append(
                {
                    "name": "Without the limit",
                    "role": "context",
                    "dash": True,
                    "x": x,
                    "y": rounded(y, 1),
                    "when": [i, j, None],
                }
            )
            runs = [warm(model, outdoor) for model in models]
            for k, (model, points) in enumerate(zip(models, runs, strict=True)):
                when = [i, j, k]
                tanks = rounded([point.tank for point in points], 2)
                stopped = {"open": "end"} if points[-1].tank < TANK_C[1] else {}
                notes.append({"text": note(model, points), "when": when})
                for panel, (name, role, values, digits) in enumerate(
                    (
                        ("Discharge gas", "heat", [p.discharge for p in points], 1),
                        # A curve alone in its panel has the name of the panel, which the chart then writes once.
                        ("1 Suction superheat", "ink", [p.superheat for p in points], 2),
                        ("2 Suction quality", "ink", [p.quality for p in points], 3),
                        (ways[k], "ink", [p.kW for p in points], 2),
                    )
                ):
                    line = {
                        "name": name,
                        "role": role,
                        "panel": panel,
                        "x": tanks,
                        "y": rounded(values, digits),
                        "when": when,
                    }
                    series.append(line | stopped)
                other = runs[1 - k]
                series.append(
                    {
                        "name": ways[1 - k],
                        "role": "context",
                        "dash": True,
                        "panel": 3,
                        "x": rounded([point.tank for point in other], 2),
                        "y": rounded([point.kW for point in other], 2),
                        "when": when,
                    }
                )
                starts = {}
                for step in (1, 2, 3):
                    inside = [point.tank for point in points if point.taken(step)]
                    if inside:
                        starts[step] = inside[0]
                        if inside[0] > TANK_C[0]:
                            marks += [
                                {
                                    "at": round(inside[0], 2),
                                    "label": str(step) if panel == 0 else None,
                                    "panel": panel,
                                    "when": when,
                                }
                                for panel in range(4)
                            ]
                if stopped:
                    bands.append({"from": tanks[-1], "to": TANK_C[1], "label": "Off", "when": when})
                held = list(dict.fromkeys(point.held for point in points if point.held))
                rows.append(
                    [
                        ref,
                        f"{outdoor:g}".replace("-", "−"),
                        ("Dry", "Cooled")[k],
                        *(round(starts[step], 0) if step in starts else None for step in (1, 2, 3)),
                        ", then ".join(name.replace("_", " ") for name in held) or None,
                        round(points[-1].tank, 0) if stopped else None,
                    ]
                )
    return {
        "x": {"name": "Tank water", "unit": "°C", "digits": 0, "domain": list(TANK_C), "ticks": [20, 30, 40, 50, 60]},
        "at": 38,
        "choices": [
            {"name": "Refrigerant", "options": list(REFRIGERANTS), "at": 1},
            {"name": "Outdoor air", "options": ["0 °C", "−15 °C"], "at": 1},
            {"name": "Suction", "options": list(SUCTION)},
        ],
        "panels": [
            {
                "name": "Discharge temperature",
                "unit": "°C",
                "digits": 0,
                "domain": [40, 280],
                "ticks": [50, 100, 150, 200, 250],
                "height": 170,
                "limits": limits,
            },
            {"name": "1 Suction superheat", "unit": "K", "digits": 1, "domain": [0, 6], "ticks": [0, 5], "height": 80},
            {"name": "2 Suction quality", "digits": 2, "domain": [0.88, 1.01], "ticks": [0.9, 1], "height": 80},
            {
                "name": "3 Heat delivered",
                "unit": "kW",
                "digits": 1,
                "domain": [0, 17],
                "ticks": [0, 5, 10, 15],
                "height": 110,
            },
        ],
        "notes": notes,
        "bands": bands,
        "marks": marks,
        "series": series,
        "table": {
            "title": "Tank temperature at which each step starts [°C]",
            "columns": [
                "Refrigerant",
                "Outdoor air [°C]",
                "Suction",
                "1 Less superheat",
                "2 Wet suction",
                "3 Smaller duty",
                "What holds the smaller duty",
                "Off above",
            ],
            "digits": [None, None, None, 0, 0, 0, None, 0],
            "rows": rows,
        },
    }
