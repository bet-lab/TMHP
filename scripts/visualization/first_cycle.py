"""The seven states of the quick start on a pressure-enthalpy diagram, as line drawings for the ``drawing`` directive.

The points are those of the example the page prints (``getting-started/first-point.inc``), to scale, with the pressure
on a logarithmic axis. ``uv run python -m scripts.visualization.first_cycle`` writes both files, the second for a phone.
"""

from __future__ import annotations

import math
from pathlib import Path

import CoolProp.CoolProp as CP
from scripts.data._common import DOCS_DIR, run_page

#: The rows of the page's table, in the order in which the refrigerant passes them, with the state each prints.
ROWS = {
    "Suction": "cmp_in",
    "Discharge": "cmp_out",
    "Cond. vap": "cond_sat_v",
    "Cond. liq": "cond_sat_l",
    "Valve in": "exp_in",
    "Valve out": "exp_out",
    "Evap. vap": "evap_sat",
}
#: For the wide and the narrow drawing: width, the enthalpies at both ends of the axis [kJ/kg], the radius of a point,
#: and where each word stands from its point or from the middle of its side of the cycle: right, down, anchor.
SIZES = {
    "first-cycle": (
        640,
        (296, 736),
        4.0,
        {
            "Suction": (11, 9, "start"),
            "Discharge": (10, 5, "start"),
            "Cond. vap": (12, -11, "start"),
            "Cond. liq": (2, -11, "end"),
            "Valve in": (-10, 5, "end"),
            "Valve out": (0, 21, "middle"),
            "Evap. vap": (-21, 21, "end"),
            "Compressor": (14, 6, "start"),
            "Condenser": (0, 19, "middle"),
            "Expansion valve": (12, 5, "start"),
            "Evaporator": (0, -10, "middle"),
        },
    ),
    "first-cycle-narrow": (
        350,
        (254, 742),
        3.5,
        {
            "Suction": (8, 17, "start"),
            "Discharge": (44, -11, "end"),
            "Cond. vap": (-2, -11, "end"),
            "Cond. liq": (0, -11, "end"),
            "Valve in": (-9, 5, "end"),
            "Valve out": (0, 20, "middle"),
            "Evap. vap": (-17, 20, "end"),
            "Compressor": (-2, 27, "start"),
            "Condenser": (0, 18, "middle"),
            "Expansion valve": (10, 5, "start"),
            "Evaporator": (0, -9, "middle"),
        },
    ),
}
TOP, BOTTOM, HEIGHT = 24, 236, 262
PRESSURES = (3.0e5, 4.9e6)  # Pa, at the two ends of the axis


def smooth(points: list[tuple[float, float]]) -> str:
    """A path through the points (Catmull-Rom), as cubic segments."""
    path = "M{:.1f} {:.1f}".format(*points[0])
    padded = [points[0], *points, points[-1]]
    for before, here, there, after in zip(padded, padded[1:], padded[2:], padded[3:], strict=False):
        ends = [(here[i] + (there[i] - before[i]) / 6, there[i] - (after[i] - here[i]) / 6) for i in (0, 1)]
        curve = (ends[0][0], ends[1][0], ends[0][1], ends[1][1], *there)
        path += "C" + " ".join(f"{value:.1f}" for value in curve)
    return path


def arrow(start: tuple[float, float], end: tuple[float, float]) -> str:
    """The head of an arrow at the middle of a side."""
    length = math.dist(start, end)
    x, y = (end[0] - start[0]) / length, (end[1] - start[1]) / length
    middle = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
    corners = [(6.5, 0.0), (-5.5, 5.5), (-5.5, -5.5)]
    return "M" + "L".join(f"{middle[0] + a * x - b * y:.1f} {middle[1] + a * y + b * x:.1f}" for a, b in corners) + "Z"


def draw() -> dict[str, str]:
    """The two drawings, by the name of their file."""
    names = run_page("getting-started/first-point.inc")
    result, fluid = names["result"], names["model"].ref
    states = {row: (result[f"h_ref_{key} [J/kg]"] / 1000, result[f"P_ref_{key} [Pa]"]) for row, key in ROWS.items()}
    critical = CP.PropsSI("Tcrit", fluid)
    temperatures = [250 + i * (critical - 0.35 - 250) / 46 for i in range(47)]
    dome = [
        (CP.PropsSI("H", "T", t, "Q", quality, fluid) / 1000, CP.PropsSI("P", "T", t, "Q", quality, fluid))
        for quality, line in ((0, temperatures), (1, temperatures[::-1]))
        for t in line
    ]
    drawings = {}
    for name, (width, (low, high), radius, words) in SIZES.items():
        left, right = 8, width - 8

        def place(state: tuple[float, float]) -> tuple[float, float]:
            share = math.log(state[1] / PRESSURES[0]) / math.log(PRESSURES[1] / PRESSURES[0])  # noqa: B023
            return (
                left + (state[0] - low) / (high - low) * (right - left),  # noqa: B023
                BOTTOM - share * (BOTTOM - TOP),
            )

        at = {row: place(state) for row, state in states.items()}
        curve = [point for point in map(place, dome) if point[0] >= left and point[1] <= BOTTOM]
        cycle = "M" + "L".join("{:.1f} {:.1f}".format(*at[row]) for row in ROWS) + "Z"
        sides = {
            "Compressor": ("Suction", "Discharge"),
            "Condenser": ("Cond. vap", "Cond. liq"),
            "Expansion valve": ("Valve in", "Valve out"),
            "Evaporator": ("Valve out", "Evap. vap"),
        }

        def word(text: str, point: tuple[float, float], kind: str) -> str:
            dx, dy, anchor = words[text]  # noqa: B023
            side = "" if anchor == "start" else f' text-anchor="{anchor}"'
            return f'  <text class="{kind}" x="{point[0] + dx:.1f}" y="{point[1] + dy:.1f}"{side}>{text}</text>'

        lines = [
            "<!-- Written by scripts/visualization/first_cycle.py from getting-started/first-point.inc -->",
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {HEIGHT}">',
            f'  <path class="dw-line" d="M{left} {TOP}V{BOTTOM}H{right}"/>',
            f'  <text class="dw-small" x="{left}" y="14">Pressure</text>',
            f'  <text class="dw-small" x="{right}" y="256" text-anchor="end">Specific enthalpy</text>',
            f'  <path class="dw-line dw-dash" d="{smooth(curve)}"/>',
            f'  <path class="dw-flow is-ink" d="{cycle}"/>',
        ]
        for side, (start, end) in sides.items():
            middle = ((at[start][0] + at[end][0]) / 2, (at[start][1] + at[end][1]) / 2)
            lines += [
                f'  <path class="dw-head is-ink" d="{arrow(at[start], at[end])}"/>',
                word(side, middle, "dw-small"),
            ]
        for row, (x, y) in at.items():
            lines += [
                f'  <circle class="dw-point is-ink" cx="{x:.1f}" cy="{y:.1f}" r="{radius:g}"/>',
                word(row, (x, y), "dw-text"),
            ]
        drawings[name] = "\n".join([*lines, "</svg>", ""])
    return drawings


if __name__ == "__main__":
    for stem, text in draw().items():
        path: Path = DOCS_DIR / "_drawings" / f"{stem}.svg"
        path.write_text(text, encoding="utf-8")
        print(f"wrote {path.relative_to(DOCS_DIR.parents[1])}")
