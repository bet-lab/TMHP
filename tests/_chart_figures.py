"""The figures of a chart's description, looked up in the data the chart draws.

A description (``:alt:``) is text, so nothing changes it when the data move. :meth:`Drawn.absent` reads its figures with
their units and returns those the chart does not have. A figure meets only a number of its own quantity (a power
stands in W or kW, a time in minutes, hours or days) that rounds to it; a temperature, and a figure written with a
sign, only one of that sign. The numbers it can meet are

* those a reader finds as a number: in the table and the labels, and the limits, marks and bands;
* the ends, the lowest and the highest point of a line, as a height and as a place, and every bar;
* the height of a line at a place that a mark or a band names, or the figure next to it in the same clause (no comma
  between them). "4.5 kW at −15 °C" meets only this one where the chart has a line of that kind;
* the place of such a pair, where the line has the height there and no longer a tenth of the place to either side. A
  level line has its height at every place and says nothing of one;
* the energy under a power over time.

The other points of a line do not count, nor what the drawing is made of (tick marks, axis ends) or what a point
tells the pointer: with every point of a dense chart, any figure finds a number near it. A wrong figure passes where it
is another number of the chart. :meth:`Drawn.absent` does not read which panel, curve or switch the sentence means.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from itertools import pairwise
from typing import Any, NamedTuple

#: Unit as written -> the quantity and the size of one of it.
UNITS = {
    "W": ("W", 1.0), "kW": ("W", 1e3), "kWh": ("kWh", 1.0), "°C": ("°C", 1.0), "K": ("K", 1.0), "%": ("%", 1.0),
    "s": ("h", 1 / 3600), "second": ("h", 1 / 3600), "seconds": ("h", 1 / 3600), "min": ("h", 1 / 60), "minute": ("h", 1 / 60), "minutes": ("h", 1 / 60),
    "h": ("h", 1.0), "hour": ("h", 1.0), "hours": ("h", 1.0), "day": ("h", 24.0), "days": ("h", 24.0), "week": ("h", 168.0), "weeks": ("h", 168.0),
    "year": ("h", 8760.0), "years": ("h", 8760.0), "g/kg": ("g/kg", 1.0), "g/s": ("g/s", 1.0),
    "L": ("L", 1.0), "L/min": ("L/min", 1.0), "W/K": ("W/K", 1.0), "W/m": ("W/m", 1.0), "m·K/W": ("m·K/W", 1.0),
    "W/(m·K)": ("W/(m·K)", 1.0), "mPa·s": ("mPa·s", 1.0), "rev/s": ("rev/s", 1.0), "cm³": ("cm³", 1.0), "cm³/rev": ("cm³", 1.0), "m³/s": ("m³/s", 1.0), "m²": ("m²", 1.0),
    "m": ("m", 1.0),
}  # fmt: skip
Unit = tuple[str, float]
_UNIT = "|".join(re.escape(unit) for unit in sorted(UNITS, key=len, reverse=True))
#: A number that is not part of a name (R290, A7/W55), a clock time among them, and the unit after it.
_FIGURE = re.compile(
    r"(?<![\w.])(?:(?P<hour>\d\d?):(?P<minute>\d\d)|(?P<sign>[+−-]?)(?P<number>\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?))"
    rf"(?![\d.]*\w)(?:[ \u00a0-]?(?P<unit>{_UNIT})(?![\w/³²·]))?"
)
#: Between the figures of a list or a range, which take the unit of the last one: "40, 45 and 57 L/min".
_LIST = re.compile(r",? (?:and|to|or|against) |, ")
#: Between two figures of different clauses: "from 50 to 58 °C at once, the second starts at 21:42".
_APART = re.compile(r"[,;:]")
_HOVER = ("text", "says", "section", "words", "inputs", "role", "kind", "mark")


class Figure(NamedTuple):
    text: str
    number: float
    #: Half a unit of the last digit shown.
    half: float
    signed: bool
    unit: Unit
    start: int
    end: int

    def meets(self, number: float, unit: Unit) -> bool:
        """Whether ``number`` rounds to the figure."""
        value = number * unit[1] / self.unit[1]
        value = value if self.signed or unit[0] == "°C" else abs(value)
        return unit[0] == self.unit[0] and abs(value - self.number) <= self.half * 1.000001


class Line(NamedTuple):
    """The points of a line of the chart that are drawn: a place, a height."""

    points: list[tuple[float, float]]
    x: Unit
    y: Unit
    #: The width of a step [in ``x``] of a run whose values are means over their steps.
    step: float = 0.0

    def heights(self, place: float) -> list[float]:
        """The height at a place, or both where the line steps (the points of a step are 0.01 apart)."""
        reach = 1e-9 if self.step else 0.02
        there = [height for at, height in self.points if at - reach <= place <= at + self.step + reach]
        if not there and not self.step:
            for (left, low), (right, high) in zip(self.points, self.points[1:], strict=False):
                if left < place < right:
                    there.append(low + (high - low) * (place - left) / (right - left))
        return there

    def has(self, height: Figure, place: Figure, move: float = 0.0) -> bool:
        """Whether the line has the height at the place, or ``move`` from it."""
        at = (place.number + move) * place.unit[1] / self.x[1]
        return any(height.meets(one, self.y) for one in self.heights(at))


def unit_of(written: str | None) -> Unit:
    """The unit of an axis or a column: "% of largest" is a share like "%", "× the default" a number without a unit."""
    written = (written or "").strip()
    written = "" if written.startswith("×") else written
    return UNITS.get(written) or UNITS.get(written.split(" ")[0]) or (written, 1.0)


def figures(text: str) -> list[Figure]:
    """The figures of a text with their units; a list or a range has the unit of its last member."""
    found: list[Figure] = []
    for match in _FIGURE.finditer(text):
        if match["hour"]:
            clock = int(match["hour"]) + int(match["minute"]) / 60
            found.append(Figure(match.group(), clock, 0.05, False, UNITS["h"], match.start(), match.end()))
            continue
        number = float(match["number"].replace(",", "")) * (-1.0 if match["sign"] in ("−", "-") else 1.0)
        half = 0.5 * 10.0 ** -len(match["number"].partition(".")[2])
        unit = unit_of(match["unit"])
        found.append(Figure(match.group(), number, half, bool(match["sign"]), unit, match.start(), match.end()))
        for index in range(len(found) - 2, -1, -1):
            between = text[found[index].end : found[index + 1].start]
            if not unit[0] or found[index].unit[0] or not _LIST.fullmatch(between):
                break
            found[index] = found[index]._replace(unit=unit)
    return found


def _x_unit(data: dict[str, Any]) -> Unit:
    if "time" in data:
        return unit_of(data["time"].get("unit", "h"))
    axis = data.get("x", {})
    axis = axis[0] if isinstance(axis, list) else axis
    return unit_of("s" if axis.get("duration") else axis.get("unit"))


def lines(data: dict[str, Any]) -> list[Line]:
    """Every line of a chart: curves, runs over time, bars, and the smallest and the largest duty of a map."""
    found = []

    def add(places: Iterable[float], heights: Iterable[float | None], x: Unit, y: Unit, step: float = 0.0) -> None:
        points = [(at, height) for at, height in zip(places, heights, strict=False) if height is not None]
        if points:
            found.append(Line(points, x, y, step))

    x = _x_unit(data)
    for one in data.get("series", []):
        if "x" in one and one.get("draw") != "dots":
            for key in ("y", "base"):
                add(one["x"], one.get(key, []), x, unit_of(data["panels"][one.get("panel", 0)].get("unit")))
    if time := data.get("time"):
        places = [time.get("start", 0) + time["step"] * index for index in range(time["count"] + 1)]
        for panel in data["panels"]:
            for one in panel["series"]:
                add(places, one["values"], x, unit_of(panel.get("unit")), 0.0 if one.get("ends") else time["step"])
    for machine in data.get("machines", []):
        for case in machine["cases"]:
            runs = [(column["at"], column["runs"]) for column in case.get("columns", []) if column["runs"]]
            places = [at for at, _ in runs]
            add(places, [of[0]["kW"][0] for _, of in runs], UNITS["°C"], UNITS["kW"])
            add(places, [of[-1]["kW"][-1] for _, of in runs], UNITS["°C"], UNITS["kW"])
    return found


def _texts(node: Any) -> Iterator[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            if key not in _HOVER:
                yield from _texts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _texts(value)
    elif isinstance(node, str):
        yield node


def _numbers(data: dict[str, Any]) -> list[tuple[float, Unit]]:
    """The numbers of a chart that a figure can meet whatever its sentence names."""
    found: list[tuple[float, Unit]] = []

    def add(values: Iterable[Any], unit: Unit) -> None:
        found.extend((float(one), unit) for one in values if isinstance(one, int | float) and not isinstance(one, bool))

    items = [item for row in data.get("rows", []) for item in (*row.get("segments", []), *row.get("marks", []))]
    if "machines" not in data:  # the bands of a map are of its colours
        items += [*data.get("marks", []), *data.get("events", []), *data.get("bands", [])]
    named = [item[key] for item in items for key in ("at", "from", "to") if item.get(key) is not None]
    add(named, _x_unit(data))
    for line in lines(data):
        lowest, highest = (choose(line.points, key=lambda point: point[1]) for choose in (min, max))
        for place, height in (line.points[0], line.points[-1], lowest, highest):
            add([place], line.x)
            add([height], line.y)
        add([height for place in named for height in line.heights(place)], line.y)
        if (line.x[0], line.y[0]) == ("h", "W"):
            add([sum(height for _, height in line.points) * line.step * line.x[1] * line.y[1] / 1e3], UNITS["kWh"])
    if "y" in data:
        add([value for one in data["series"] for value in one["values"]], unit_of(data["y"].get("unit")))
    for panel in data.get("panels", []):
        add([limit["value"] for limit in panel.get("limits", [])], unit_of(panel.get("unit")))
    add([machine.get("nameplate") for machine in data.get("machines", [])], UNITS["kW"])
    table = data.get("table", {})
    for row in table.get("rows", []):
        for column, cell in zip(table["columns"], row, strict=True):
            unit = unit_of("".join(re.findall(r"\[([^\]]+)\]$", column) or re.findall(r"\[([^\]]+)\]$", str(row[0]))))
            add([one.number for one in figures(cell)] if isinstance(cell, str) else [cell], unit)
    found.extend((one.number, one.unit) for text in _texts(data) for one in figures(text))
    return found


class Drawn:
    """What the charts of some data files show."""

    def __init__(self, files: list[dict[str, Any]]) -> None:
        self.numbers = [number for data in files for number in _numbers(data)]
        self.lines = [line for data in files for line in lines(data)]

    def _has(self, figure: Figure) -> bool:
        return any(figure.meets(*number) for number in self.numbers)

    def absent(self, description: str) -> list[str]:
        """The figures of ``description`` that the charts do not have."""
        missing = []
        for sentence in re.split(r"(?<=\.) (?=[A-Z])", description):
            said = figures(sentence)
            met = {one for one in said if self._has(one)}
            known = set(met)
            for pair in pairwise(said):
                if _APART.search(sentence[pair[0].end : pair[1].start]):
                    continue
                for height, place in (pair, pair[::-1]):
                    if self._at(height, place) and (place in known or self._only_at(height, place)):
                        met |= {height, place}
            for one, place in pairwise(said):
                if sentence[one.end : place.start] == " at " and self._at(one, place) is False:
                    met.discard(one)
            for index, one in enumerate(said):  # "R717 at 70, R134a at 80 and R600a at 100 °C"
                unit = next((after.unit for after in said[index:] if after.unit[0]), one.unit)
                if one not in met and (one.unit[0] or not self._has(one._replace(unit=unit))):
                    missing.append(one.text)
        return missing

    def _over(self, height: Figure, place: Figure) -> list[Line]:
        """The lines of such heights over such places."""
        return [line for line in self.lines if (line.x[0], line.y[0]) == (place.unit[0], height.unit[0])]

    def _at(self, height: Figure, place: Figure) -> bool | None:
        """Whether a line has the height at the place; ``None`` without a line of such heights over such places."""
        of_kind = self._over(height, place)
        return any(line.has(height, place) for line in of_kind) if of_kind else None

    def _only_at(self, height: Figure, place: Figure) -> bool:
        """Whether a line has the height at the place, and not a tenth of the place (one of its last digit, where that
        is more) to either side."""
        move = max(0.1 * abs(place.number), 2 * place.half)
        return any(
            line.has(height, place) and not line.has(height, place, -move) and not line.has(height, place, move)
            for line in self._over(height, place)
        )
