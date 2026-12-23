"""Where each machine runs: the duties it delivers over the source temperature, their COP, and what ends the range.

``_static/js/widgets/operating-map.js`` draws the file. A page can place the whole map, one machine of it, or the
map with rating points on it. The second and the third are small files of their own that name this one, so that the
grid is computed here and nowhere else:

* One machine, without the switch between machines, is a module such as ``operating_map_ashpb.py``::

      from typing import Any

      from scripts.data.figures import operating_map

      INPUTS = ("scripts/data/figures/operating_map.py",)

      def build() -> dict[str, Any]:
          return operating_map.one_machine("ASHPB")

  Its page places ``.. chart:: operating-map`` with ``:data: operating-map-ashpb``. The module costs a few seconds
  for its table and its file is a few kilobytes: the grid stays in this file, which the browser loads once.
* The rating points are in ``operating_map_ratings.py``.

How the map is computed
-----------------------
At each source temperature a list of duties is solved with ``analyze_steady``, and more are solved where the COP or
the speed read on a straight line between two of them would be wrong in the digit the reading shows. The edges are
what the rows report. The lower edge is closed by bisection between a request the machine refuses and one it runs
at, and so is an off stretch between two running ones. The upper edge is the duty a reduced row delivers. A machine
can meet a little more than that: then the edge is closed by bisection between a request it meets and one it reduces,
and ``reduced`` has what a reduced request comes to. Where two neighbouring source temperatures end in different
limits, or the machine runs at only one of them, the boundary is searched to ``CLOSE_K``. The two columns at 5 and
5.01 °C outdoors are the two sides of the step where the frost correction begins
(``tmhp.defrost.T_OUT_MAX_DEFROST_C``).
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import tmhp
from tmhp import operating_limits
from tmhp.defrost import T_OUT_MAX_DEFROST_C

#: The boundary between two limits is found to this many kelvin, and an edge of the running range to this share.
CLOSE_K = 0.5
CLOSE_DUTY = 0.008
#: Requests solved in every column, as shares of the top of the duty axis.
SHARES = (0.02, 0.04, 0.08, 0.12, 0.18, 0.27, 0.4, 0.56, 0.76, 1.0)
#: How far a straight line between two solved points may miss the COP and the speed [rev/s]: half of the last digit
#: that the reading shows.
NEAR_COP = 0.05
NEAR_RPS = 0.5
#: A reduced row lies on the upper edge, unless a request for this share more than its duty is met in full.
SHORT_OF_EDGE = 0.02
#: Two duties closer than this [kW] count as the same. The file gives whole watts, and a last bit, which differs
#: between kinds of processor, must not decide which points it has.
SAME_KW = 5e-4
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
    nameplate_W: float
    switch: str
    cases: Cases
    #: The option shown first.
    at: int
    #: The step of the requested duty in the reading [kW], and the source temperature it starts at in each case.
    step_kW: float
    start: tuple[float, ...]
    #: Source temperatures of the table, out of those of the grid.
    rows: tuple[float, ...]


AIR_HEATING = (-25, -20, -15, -10, -5, 0, T_OUT_MAX_DEFROST_C, T_OUT_MAX_DEFROST_C + 0.01, 10, 15, 20)
BRINE_HEATING = (-10, -8, -7, -6, -5, -3, 0, 5, 10, 15, 20)
WATER = (2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 30)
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
            step_kW=0.1,
            start=(-7, 35),
            top_kW=9,
            nameplate_W=ashp.hp_capacity,
            switch="Mode",
            cases=_rooms(ashp.analyze_steady, AIR_HEATING, tuple(range(15, 51, 5))),
            at=0,
            rows=(-15, -5, 10, 25, 35, 45),
        ),
        Machine(
            model=gshp,
            name="GSHP",
            title="GSHP",
            source="Liquid from the borefield",
            step_kW=0.1,
            start=(0, 25),
            top_kW=9,
            nameplate_W=gshp.hp_capacity,
            switch="Mode",
            cases=_rooms(on_brine, BRINE_HEATING, tuple(range(5, 46, 5))),
            at=0,
            rows=(-5, 0, 10, 25, 35),
        ),
        Machine(
            model=ashpb,
            name="ASHPB",
            title="ASHPB (air-to-water)",
            source="Outdoor air",
            step_kW=0.5,
            start=(-7,) * 4,
            top_kW=40,
            nameplate_W=ashpb.hp_capacity,
            switch="Tank water",
            cases=_tanks(ashpb, "T0", (*AIR_HEATING, 25, 30, 35)),
            at=2,
            rows=(-15, -5, 10, 20, 35),
        ),
        Machine(
            model=gshpb,
            name="GSHPB",
            title="GSHPB",
            source="Loop liquid entering",
            step_kW=0.5,
            start=(0,) * 4,
            top_kW=24,
            nameplate_W=gshpb.hp_capacity,
            switch="Tank water",
            cases=_tanks(gshpb, "T_source", (*BRINE_HEATING, 25)),
            at=2,
            rows=(-5, 0, 10, 20),
        ),
        Machine(
            model=wshpb,
            name="WSHPB",
            title="WSHPB",
            source="Loop liquid entering",
            step_kW=0.5,
            start=(10,) * 4,
            top_kW=24,
            nameplate_W=wshpb.hp_capacity,
            switch="Tank water",
            cases=_tanks(wshpb, "T_source", WATER),
            at=2,
            rows=(5, 10, 20, 30),
        ),
    ]


@dataclass(frozen=True)
class Point:
    """What one request came to; duties in kW."""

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
    def met(self) -> bool:
        """Whether it delivers the whole request."""
        return self.runs and self.held is None


def ask(solve: Solve, source: float, request: float) -> Point:
    """Solve one request [kW]."""
    row = solve(float(source), request * 1000)
    reason = str(row["failure_reason"])
    runs = bool(row["hp_is_on"]) and reason == "none"
    duty = abs(float(row.get("Q_ref_tank [W]", row.get("Q_ref_iu [W]", 0.0)))) / 1000
    short = runs and duty < request * (1 - operating_limits.SHORTFALL_REL_TOL)
    return Point(
        runs=runs,
        duty=duty,
        cop=float(row["cop_sys [-]"]),
        speed=float(row["cmp_rpm [rpm]"]) / 60,
        held=str(row["capacity_binding"]) if short else None,
        reason=reason,
        least=float(row.get("Q_min [W]") or math.nan) / 1000,
    )


def column(solve: Solve, source: float, top: float) -> dict[str, Any]:
    """What one source temperature gives for every request up to ``top`` kW.

    ``runs`` lists the stretches it runs in, each with solved points of duty, COP and speed; ``off`` the stretches
    it stays off in with their reason; ``held`` what holds the largest duty; ``reduced`` what a request above that
    comes to, where it is less than the largest duty.
    """
    points = {share * top: ask(solve, source, share * top) for share in SHARES}

    def close_edge(out: float, inside: float, name: str) -> None:
        """Solve requests between one outside an edge and one inside it, where a point ``runs`` or is ``met``."""
        while abs(inside - out) > CLOSE_DUTY * max(inside, out):
            # The least duty a refused row names is a good first guess of the edge, not the edge itself.
            guess = points[out].least * 1.002
            middle = guess if out < guess < inside else (out + inside) / 2
            points[middle] = ask(solve, source, middle)
            out, inside = (out, middle) if getattr(points[middle], name) else (middle, inside)

    requests = sorted(points)
    for low, high in zip(requests, requests[1:], strict=False):
        if points[low].runs and not points[high].runs:
            close_edge(high, low, "runs")
        elif points[high].runs and not points[low].runs:
            close_edge(low, high, "runs")
    held = min((request for request in points if points[request].held), default=None)
    if held is not None:
        above = points[held].duty * (1 + SHORT_OF_EDGE)
        if above < held and (point := ask(solve, source, above)).met:
            points[above] = point
            close_edge(held, above, "met")

    def between(left: Point, right: Point) -> list[Point]:
        """The points to add between two, until a straight line from each to the next is near enough."""
        middle = ask(solve, source, (left.duty + right.duty) / 2)
        misses = [
            abs(middle.cop - (left.cop + right.cop) / 2) > NEAR_COP,
            abs(middle.speed - (left.speed + right.speed) / 2) > NEAR_RPS,
        ]
        inside = left.duty + SAME_KW < middle.duty < right.duty - SAME_KW
        if not any(misses) or not inside or right.duty - left.duty < CLOSE_DUTY * right.duty:
            return []
        return [*between(left, middle), middle, *between(middle, right)]

    stretches: list[list[Point]] = []
    off: list[list[Any]] = []
    ceiling: Point | None = None
    reduced: Point | None = None
    before = None
    for request in sorted(points):
        point = points[request]
        if not point.runs:
            if before is not None and not before.runs and before.reason == point.reason:
                off[-1][1] = round(request, 3)
            else:
                off.append([round(request, 3), round(request, 3), point.reason])
        elif point.held is None or ceiling is None:
            if before is None or not before.runs:
                stretches.append([])
            # Requests just below the least duty are all met with that duty.
            if not stretches[-1] or point.duty > stretches[-1][-1].duty + SAME_KW:
                stretches[-1].append(point)
            elif point.held and point.duty < stretches[-1][-1].duty * (1 - CLOSE_DUTY):
                reduced = point
            ceiling = point if point.held else ceiling
        before = point
    for i, stretch in enumerate(stretches):
        pairs = zip(stretch, stretch[1:], strict=False)
        stretches[i] = stretch[:1] + [point for left, right in pairs for point in (*between(left, right), right)]
    return {
        "at": round(float(source), 2),
        "runs": [
            {
                "kW": [round(point.duty, 3) for point in stretch],
                "cop": [round(point.cop, 2) for point in stretch],
                "rps": [round(point.speed, 1) for point in stretch],
            }
            for stretch in stretches
        ],
        "off": off,
        **({"held": ceiling.held} if ceiling else {}),
        **(
            {"reduced": {"kW": round(reduced.duty, 3), "cop": round(reduced.cop, 2), "rps": round(reduced.speed, 1)}}
            if reduced
            else {}
        ),
    }


def columns(solve: Solve, temperatures: tuple[float, ...], top: float) -> list[dict[str, Any]]:
    """The columns of one case, with the boundary between two limits closed to ``CLOSE_K``."""

    def kind(item: dict[str, Any]) -> tuple[bool, str | None]:
        return bool(item["runs"]), item.get("held")

    def between(left: dict[str, Any], right: dict[str, Any]) -> list[dict[str, Any]]:
        """The columns on both sides of each boundary between two others; those on the way there add nothing."""
        low, high = left, right
        while kind(low) != kind(high) and high["at"] - low["at"] > CLOSE_K:
            middle = column(solve, (low["at"] + high["at"]) / 2, top)
            low, high = (middle, high) if kind(middle) == kind(low) else (low, middle)
        sides = [low] * (low is not left) + [high] * (high is not right)
        # A third limit can stand between the two.
        return sides + (between(high, right) if kind(high) != kind(right) else [])

    found = [column(solve, source, top) for source in temperatures]
    result = found[:1]
    for left, right in zip(found, found[1:], strict=False):
        result += [*between(left, right), right]
    return result


def table(shown: list[Machine], grid: dict[tuple[str, str], list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """The edges at a few source temperatures, from the grid where it has been solved."""
    rows = []
    for machine in shown:
        for option, (solve, temperatures) in machine.cases.items():
            solved = {item["at"]: item for item in (grid or {}).get((machine.name, option), [])}
            for source in machine.rows:
                if source not in temperatures:
                    continue
                here = solved.get(source) or column(solve, source, machine.top_kW)
                runs, held = here["runs"], here.get("held")
                named = ask(solve, source, machine.nameplate_W / 1000)
                rows.append(
                    [
                        f"{machine.name}, {option[0].lower()}{option[1:]}",
                        source,
                        f"{runs[0]['kW'][0]:.1f}" if runs else "off",
                        ("" if held else "over ") + f"{runs[-1]['kW'][-1]:.1f}" if runs else "off",
                        LIMITS[held][0] if held else "–",
                        round(named.cop, 2) if named.runs else None,
                    ]
                )
    return {
        "title": "The edges of the map",
        "columns": ["Machine", "Source [°C]", "Smallest duty [kW]", "Largest duty [kW]", "Held by", "COP at nameplate"],
        "digits": [None, 0, None, None, None, 2],
        "rows": rows,
    }


def one_machine(name: str) -> dict[str, Any]:
    """The payload of a file that shows one machine of the map and has no switch between machines."""
    with operating_limits.silenced():
        return {"map": "operating-map", "machine": name, "table": table([m for m in machines() if m.name == name])}


def build() -> dict[str, Any]:
    with operating_limits.silenced():
        shown = machines()
        grid = {
            (machine.name, option): columns(solve, temperatures, machine.top_kW)
            for machine in shown
            for option, (solve, temperatures) in machine.cases.items()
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
            "start": "ASHPB",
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
                        {"name": option, "start": start, "columns": grid[machine.name, option]}
                        for option, start in zip(machine.cases, machine.start, strict=True)
                    ],
                }
                for machine in shown
            ],
            "table": table(shown, grid),
        }
