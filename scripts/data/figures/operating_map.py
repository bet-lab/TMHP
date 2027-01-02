"""Where each machine runs: the duties it delivers over the source temperature, their COP, and what ends the range.

``_static/js/widgets/operating-map.js`` draws the files. Each machine has one of its own, written by a module such as
``operating_map_ashpb.py``::

    from typing import Any

    from scripts.data.figures import operating_map

    INPUTS = ("scripts/data/figures/operating_map.py",)


    def build() -> dict[str, Any]:
        return operating_map.one_machine("ASHPB")

Its page places ``.. chart:: operating-map`` with ``:data: operating-map-ashpb``. The file of this module is the map
of all five. It names their files in ``maps`` and has no grid of its own, so that every answer is solved, and loaded
by a browser, once. ``operating_map_ratings.py`` names them too and puts the rating points of the standards on them.

How a map is computed
---------------------
A reader sets the source temperature to a whole degree and the request to a step, and reads what ``analyze_steady``
returns there. Every request that is met is solved. One that leaves the machine off, or is reduced, is not when those
around it came to the same: off for one reason, or held at one duty by one limit.

The edges lie between two steps. The lower one is closed by bisection between a request the machine refuses and one
it meets. The upper one is the largest duty that a request above it is reduced to. A machine can meet more than that:
then this edge is closed by bisection as well. The two columns at 5 and 5.01 °C outdoors are the two sides of the
step where the frost correction begins (``tmhp.defrost.T_OUT_MAX_DEFROST_C``).
"""

from __future__ import annotations

import copy
import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import tmhp
from tmhp import operating_limits
from tmhp.defrost import T_OUT_MAX_DEFROST_C

#: The files of the five machines, in the order of the switch between them.
MAPS = [f"operating-map-{name}" for name in ("ashp", "gshp", "ashpb", "gshpb", "wshpb")]
#: An edge of the running range is found to this share of its duty.
CLOSE_DUTY = 0.008
#: Two reduced duties closer than this share are the same: the solver leaves a part in a million between two requests
#: that one limit holds, and the search for a reduced duty, where it comes to different ones, a part in ten thousand.
SAME_DUTY = 1e-5
#: The limits whose reduced duty is searched for from the request down. The search ends a little elsewhere for each
#: request, so two that came to the same say nothing of those between them: all of them are solved.
SEARCHED = {"cycle"}
#: Steps of the request between two that are solved in any case, whatever the ones around them come to.
COARSE = 10
#: Limits between the six colours of the COP.
COP_BANDS = [2, 3, 4, 5, 6]

#: What holds the delivered duty (``capacity_binding``): a label for the edge, and the words of the reading.
LIMITS = {
    "compressor": ("Highest speed", "the highest compressor speed"),
    "discharge_temperature": ("Discharge temperature", "the discharge temperature limit"),
    "condensing_temperature": ("Condensing limit", "the condensing temperature limit"),
    "pressure_ratio": ("Pressure ratio", "the pressure ratio limit"),
    "source_fluid_freezing": ("Freezing limit", "the freezing limit of the loop liquid"),
    "source_heat_exchanger": ("Source heat exchanger", "the source heat exchanger"),
    "outdoor_coil": ("Outdoor coil", "the outdoor coil"),
    "cycle": ("Coil limit", "a coil at its largest airflow and approach"),
}
#: Why a machine is off (``failure_reason``), in the words of the reading.
REASONS = {
    "compressor_min_speed": "the lowest compressor speed delivers more",
    "discharge_temp_above_max": "the discharge temperature would pass its limit",
    "condensing_temp_above_max": "the condensing temperature would pass its limit",
    "pr_above_max": "the pressure ratio would pass its limit",
    "source_fluid_freezing": "the loop liquid would come too close to freezing",
    "hx_not_converged": "a heat exchanger cannot carry the duty",
    "cycle_invalid": "no refrigerant cycle closes",
}
#: The table under a map.
EDGES = {
    "title": "The edges of the map",
    "columns": ["Machine", "Source [°C]", "Smallest duty [kW]", "Largest duty [kW]", "Held by", "COP at nameplate"],
    "digits": [None, 0, None, None, None, 2],
}

Solve = Callable[[float, float], dict[str, Any]]
Cases = dict[str, tuple[Solve, tuple[float, ...]]]


@dataclass(frozen=True)
class Machine:
    """One family in the map: its axes, its switch, and the case each option of the switch stands for."""

    model: Any
    name: str
    title: str
    source: str
    top_kW: float
    #: The step of the requested duty in the reading [kW].
    step_kW: float
    nameplate_W: float
    switch: str
    cases: Cases
    #: The option shown first, and the source temperature the reading starts at in each.
    at: int
    start: tuple[float, ...]
    #: Source temperatures of the table.
    rows: tuple[float, ...]


def degrees(first: int, last: int, *also: float) -> tuple[float, ...]:
    """Every whole degree from ``first`` to ``last``, and the temperatures in ``also``."""
    return tuple(sorted({*range(first, last + 1), *also}))


def outdoors(warmest: int) -> tuple[float, ...]:
    """The outdoor temperatures of a unit that heats, with both sides of the step where the frost correction begins."""
    return degrees(-25, warmest, T_OUT_MAX_DEFROST_C, T_OUT_MAX_DEFROST_C + 0.01)


TANKS_C = (30, 40, 50, 65)


def _tanks(model: Any, source: str, temperatures: tuple[float, ...]) -> Cases:
    def at(tank: float) -> Solve:
        return lambda x, duty: model.analyze_steady(**{"T_tank_w": tank, source: x, "Q_ref_tank": duty})

    return {f"{tank} °C": (at(float(tank)), temperatures) for tank in TANKS_C}


def _rooms(ask: Callable[..., dict[str, Any]], heating: tuple[float, ...], cooling: tuple[float, ...]) -> Cases:
    return {
        "Heating, room 20 °C": (lambda x, duty: ask(-duty, x, 20.0), heating),
        "Cooling, room 27 °C": (lambda x, duty: ask(duty, x, 27.0), cooling),
    }


def at_brine(gshp: tmhp.GroundSourceHeatPump, brine: float) -> tmhp.GroundSourceHeatPump:
    """A copy of ``gshp`` with the liquid leaving its borefield at ``brine`` °C, as ``operating_range`` sets it."""
    machine = copy.copy(gshp)
    machine.T_bhe_f_out, machine.T_bhe_f_out_K = brine, brine + 273.15
    return machine


def at_the_condenser(ashpb: tmhp.AirSourceHeatPumpBoiler, water: tuple[float, float]) -> Solve:
    """An ASHPB with water of this temperature [°C] and flow [kg/s] entering its condenser."""
    entering, flow = water
    return lambda x, duty: ashpb.analyze_steady(T_tank_w=entering, T0=x, Q_ref_tank=duty, m_dot_w=flow)


def machines() -> list[Machine]:
    """The five default machines with the temperatures they are asked about."""
    ashp, gshp = tmhp.AirSourceHeatPump(), tmhp.GroundSourceHeatPump()
    ashpb, gshpb = tmhp.AirSourceHeatPumpBoiler(), tmhp.GroundSourceHeatPumpBoiler()
    wshpb = tmhp.WaterSourceHeatPumpBoiler()

    def on_brine(duty: float, brine: float, room: float) -> dict[str, Any]:
        return at_brine(gshp, brine).analyze_steady(duty, brine, room)

    return [
        Machine(
            model=ashp,
            name="ASHP",
            title="ASHP (air-to-air)",
            source="Outdoor air",
            # Above the largest duty, 8.9 kW in cooling at 15 °C, so that the edge has room for its labels.
            top_kW=11,
            step_kW=0.1,
            nameplate_W=ashp.hp_capacity,
            switch="Mode",
            cases=_rooms(ashp.analyze_steady, outdoors(20), degrees(15, 50)),
            at=0,
            start=(-7, 35),
            rows=(-15, -5, 10, 25, 35, 45),
        ),
        Machine(
            model=gshp,
            name="GSHP",
            title="GSHP",
            source="Liquid from the borefield",
            top_kW=9,
            step_kW=0.1,
            nameplate_W=gshp.hp_capacity,
            switch="Mode",
            cases=_rooms(on_brine, degrees(-10, 20), degrees(5, 45)),
            at=0,
            start=(0, 25),
            rows=(-5, 0, 10, 25, 35),
        ),
        Machine(
            model=ashpb,
            name="ASHPB",
            title="ASHPB (air-to-water)",
            source="Outdoor air",
            top_kW=40,
            step_kW=0.5,
            nameplate_W=ashpb.hp_capacity,
            switch="Tank water",
            cases=_tanks(ashpb, "T0", outdoors(35)),
            at=2,
            start=(-7,) * 4,
            rows=(-15, -5, 10, 20, 35),
        ),
        Machine(
            model=gshpb,
            name="GSHPB",
            title="GSHPB",
            source="Loop liquid entering",
            top_kW=24,
            step_kW=0.5,
            nameplate_W=gshpb.hp_capacity,
            switch="Tank water",
            cases=_tanks(gshpb, "T_source", degrees(-10, 25)),
            at=2,
            start=(0,) * 4,
            rows=(-5, 0, 10, 20),
        ),
        Machine(
            model=wshpb,
            name="WSHPB",
            title="WSHPB",
            source="Loop liquid entering",
            top_kW=24,
            step_kW=0.5,
            nameplate_W=wshpb.hp_capacity,
            switch="Tank water",
            cases=_tanks(wshpb, "T_source", degrees(2, 30)),
            at=2,
            start=(10,) * 4,
            rows=(5, 10, 20, 30),
        ),
    ]


@dataclass(frozen=True)
class Point:
    """What one request came to; duties in kW."""

    request: float
    runs: bool
    duty: float
    cop: float
    speed: float
    #: The limit that holds the duty below the request, or None when the request is met.
    held: str | None
    reason: str
    #: The least duty at the lowest speed, which an off row at the speed floor names.
    least: float

    @property
    def state(self) -> str:
        """``"met"``, ``"held"`` below the request, or the reason the machine is off."""
        return self.reason if not self.runs else "held" if self.held else "met"

    def same(self, other: Point) -> bool:
        """Whether two requests came to the same: off for one reason, or held at one duty by one limit."""
        if self.state == "met" or (self.state, self.held) != (other.state, other.held):
            return False
        return abs(self.duty - other.duty) <= SAME_DUTY * self.duty


def ask(solve: Solve, source: float, request: float) -> Point:
    """Solve one request [kW]."""
    row = solve(float(source), request * 1000)
    reason = str(row["failure_reason"])
    runs = bool(row["hp_is_on"]) and reason == "none"
    duty = abs(float(row.get("Q_ref_tank [W]", row.get("Q_ref_iu [W]", 0.0)))) / 1000 if runs else 0.0
    short = runs and duty < request * (1 - operating_limits.SHORTFALL_REL_TOL)
    return Point(
        request=request,
        runs=runs,
        duty=duty,
        cop=float(row["cop_sys [-]"]),
        speed=float(row["cmp_rpm [rpm]"]) / 60,
        held=str(row["capacity_binding"]) if short else None,
        reason=reason,
        least=float(row.get("Q_min [W]") or math.nan) / 1000,
    )


def column(solve: Solve, source: float, machine: Machine) -> dict[str, Any]:
    """What one source temperature gives for every step of the request.

    ``runs`` has each stretch of requests that are met: its first and last step, its least and largest duty ``kW``,
    the COP and the speed at the least duty, at every step and at the largest duty, and the ``limit`` that holds the
    largest. ``held`` has each stretch that is reduced and what it comes to: a list has one entry for every step, or
    one alone where that is the same for all of them. ``off`` has each stretch that leaves the machine off: its first
    and last step and the reason.
    """
    steps = round(machine.top_kW / machine.step_kW)
    solved: dict[int, Point] = {}

    def answer(step: int) -> Point:
        if step not in solved:
            solved[step] = ask(solve, source, round(step * machine.step_kW, 3))
        return solved[step]

    def fill(low: int, high: int) -> None:
        """Solve two steps and, unless they came to the same, those between them."""
        same = answer(low).same(answer(high)) and answer(low).held not in SEARCHED
        if high - low > 1 and not same:
            middle = (low + high) // 2
            fill(low, middle)
            fill(middle, high)

    for low, high in itertools.pairwise([1, *range(COARSE, steps, COARSE), steps]):
        fill(low, high)
    answers: list[Point] = []
    for step in range(1, steps + 1):
        answers.append(solved.get(step) or answers[-1])
    stretches: list[list[Point]] = []
    for state, group in itertools.groupby(enumerate(answers, 1), key=lambda item: item[1].state):
        found = dict(group)
        points = [*found.values()]
        # The search for a reduced duty can end a little elsewhere for each request: then all of them are solved.
        differ = state == "held" and not all(points[0].same(point) for point in points)
        stretches.append([answer(step) for step in found] if differ else points)

    def edge(out: Point, inside: Point) -> Point:
        """The last request that is met on the way from ``inside``, which is, to ``out``, which is not."""
        while abs(inside.request - out.request) > CLOSE_DUTY * max(inside.request, out.request):
            # The least duty a refused row names is a good first guess of the edge, not the edge itself.
            guess = out.least * 1.002
            middle = guess if out.request < guess < inside.request else (out.request + inside.request) / 2
            point = ask(solve, source, middle)
            out, inside = (out, point) if point.state == "met" else (point, inside)
        return inside

    runs: list[dict[str, Any]] = []
    held: list[dict[str, Any]] = []
    off: list[list[Any]] = []
    last = 0
    for i, points in enumerate(stretches):
        first, last = last + 1, last + len(points)
        if points[0].state == "met":
            smallest = edge(stretches[i - 1][-1], points[0]) if i else points[0]
            above = stretches[i + 1] if i + 1 < len(stretches) else points[-1:]
            largest = max(above, key=lambda point: point.duty)
            limit = largest.held
            if largest.duty < points[-1].duty:
                largest = edge(above[0], points[-1])
            along = [smallest, *points, largest]
            runs.append(
                {
                    "steps": [first, last],
                    "kW": [round(smallest.duty, 3), round(largest.duty, 3)],
                    "cop": [round(point.cop, 2) for point in along],
                    "rps": [round(point.speed, 1) for point in along],
                    **({"limit": limit} if limit else {}),
                }
            )
        elif points[0].state == "held":
            each = points[:1] if all(points[0].same(point) for point in points) else points
            names = [str(point.held) for point in each]
            held.append(
                {
                    "steps": [first, last],
                    "kW": [round(point.duty, 3) for point in each],
                    "cop": [round(point.cop, 2) for point in each],
                    "rps": [round(point.speed, 1) for point in each],
                    "by": names if len(set(names)) > 1 else names[:1],
                }
            )
        else:
            off.append([first, last, points[0].reason])
    return {"at": round(float(source), 2), "runs": runs, "held": held, "off": off}


def columns(solve: Solve, temperatures: tuple[float, ...], machine: Machine) -> list[dict[str, Any]]:
    """The columns of one case of the switch."""
    return [column(solve, source, machine) for source in temperatures]


def table(machine: Machine, grid: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """The edges at a few source temperatures."""
    rows = []
    for option, (solve, _) in machine.cases.items():
        for here in grid[option]:
            if here["at"] not in machine.rows:
                continue
            runs = here["runs"]
            limit = runs[-1].get("limit") if runs else None
            named = ask(solve, here["at"], machine.nameplate_W / 1000)
            rows.append(
                [
                    f"{machine.name}, {option[0].lower()}{option[1:]}",
                    here["at"],
                    f"{runs[0]['kW'][0]:.1f}" if runs else "off",
                    ("" if limit else "over ") + f"{runs[-1]['kW'][1]:.1f}" if runs else "off",
                    LIMITS[limit][0] if limit else "–",
                    round(named.cop, 2) if named.runs else None,
                ]
            )
    return {**EDGES, "rows": rows}


def one_machine(name: str) -> dict[str, Any]:
    """The file of one machine: its map, and the words and the sections of what ends it."""
    with operating_limits.silenced():
        machine = next(machine for machine in machines() if machine.name == name)
        grid = {
            option: columns(solve, temperatures, machine) for option, (solve, temperatures) in machine.cases.items()
        }
        return {
            "bands": COP_BANDS,
            "limits": {
                name: {
                    "label": label,
                    "words": words,
                    "section": f"results/operating-limits.html#binding-{name.replace('_', '-')}",
                }
                for name, (label, words) in LIMITS.items()
            },
            "reasons": {
                name: {"words": words, "section": f"results/failure-reasons.html#reason-{name}"}
                for name, words in REASONS.items()
            },
            "machines": [
                {
                    "name": machine.name,
                    "title": machine.title,
                    "source": machine.source,
                    "top": machine.top_kW,
                    "step": machine.step_kW,
                    "nameplate": machine.nameplate_W / 1000,
                    "switch": machine.switch,
                    "at": machine.at,
                    "cases": [
                        {"name": option, "start": start, "columns": grid[option]}
                        for option, start in zip(machine.cases, machine.start, strict=True)
                    ],
                }
            ],
            "table": table(machine, grid),
        }


def build() -> dict[str, Any]:
    return {"maps": MAPS, "start": "ASHPB", "table": EDGES}
