"""The numbers and the runs of ``docs/source/concepts/shared/ground-response.rst`` are the library's.

The charts of the page are computed by modules of ``scripts/data/figures``; ``tests/test_docs_figures.py`` keeps their
files current. Here the sentences of the page are read off it and compared with those files or with the library.
"""

from __future__ import annotations

import json
import math
import warnings
from pathlib import Path

import pytest
from scripts.data.figures import ground_cycling

from tests._docs_figures import flat, quotes, sentence, states, value
from tmhp import GroundSourceHeatPump, GroundSourceHeatPumpBoiler

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "docs" / "source" / "concepts" / "shared"
FIGURES = ROOT / "docs" / "source" / "_static" / "data" / "figures"


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


@pytest.fixture(scope="module")
def page() -> str:
    return (SHARED / "ground-response.rst").read_text()


def rows_of(figure: str) -> dict[str, list[float]]:
    """The rows of a figure's table: first cell -> the values."""
    table = json.loads((FIGURES / f"{figure}.json").read_text())["table"]
    return {row[0]: row[1:] for row in table["rows"]}


# ---------------------------------------------------------------------------
# What changes in a run
# ---------------------------------------------------------------------------

MACHINES = (ground_cycling.HOT_WATER, *ground_cycling.ROOM_W)


def test_the_gain_of_the_dynamic_borehole_is_the_charts(page: str) -> None:
    rows = rows_of("ground-cycling")
    short, long = ([rows[f"{machine}, {name}"] for machine in MACHINES] for name in ground_cycling.RUN_NAMES)
    *kelvin, hot, heating, cooling = sentence(
        page,
        "is on average {} K warmer for hot water, {} K warmer in heating and {} K cooler in cooling, and the COP is "
        "{}, {} and {} % higher. With 1 h on",
    )
    for cell, row in zip(kelvin, short, strict=True):
        quotes(cell, abs(row[1] - row[0]), "fluid, 10 min on")
    assert short[0][1] > short[0][0] and short[1][1] > short[1][0] and short[2][1] < short[2][0]
    for cell, row in zip((hot, heating, cooling), short, strict=True):
        quotes(cell, row[4], "COP gain, 10 min on")
    for cell, row in zip(sentence(page, "2 h off the COP is {}, {} and {} % higher."), long, strict=True):
        quotes(cell, row[4], "COP gain, 1 h on")
    kelvin_day, gain_day = sentence(page, "from 17 to 22 h, gains {} K and {} %.")
    quotes(kelvin_day, rows[ground_cycling.DAY][1] - rows[ground_cycling.DAY][0], "fluid, day with draws")
    quotes(gain_day, rows[ground_cycling.DAY][4], "COP gain, day with draws")
    warmer, cooler = sentence(
        (ROOT / "docs/source/concepts/models/gshp.rst").read_text(),
        "with 10 min on / 20 min off the fluid entering the heat pump is {} K warmer in heating and {} K cooler in "
        "cooling than the steady borehole gives",
    )
    quotes(warmer, short[1][1] - short[1][0], "gshp.rst, heating")
    quotes(cooler, short[2][0] - short[2][1], "gshp.rst, cooling")


def test_the_page_states_the_inputs_of_the_runs(page: str) -> None:
    text = flat(page)
    assert "the last three of twelve hours of cycling" in text
    assert (ground_cycling.SHOWN, ground_cycling.HOURS, ground_cycling.DT_S) == (3, 12, 60)
    (kilowatt, litres, draw, cold, hot) = sentence(
        page,
        "Hot water is the {} kW GSHPB on a {} L tank with a draw of {} L/min, which keeps the tank between {} and {} °C.",
    )
    boiler = GroundSourceHeatPumpBoiler()
    states(kilowatt, boiler.hp_capacity / 1000, "duty of the boiler")
    states(draw, ground_cycling.TANK_LPM, "draw of the cycling runs")
    quotes(litres, math.pi * 0.35**2 * 1.3 * 1000, "volume of the tank of the cycling runs")
    room = sentence(
        page,
        "the {} kW GSHP at full load, with the room at {} °C and {} °C outdoors, or at {} °C and {} °C outdoors.",
    )
    (heat, warm, winter), (cool, summer_room, summer) = ground_cycling.ROOM_W.values()
    assert [value(cell) for cell in room] == [cool / 1000, warm, winter, summer_room, summer]
    assert -heat == cool == GroundSourceHeatPump().hp_capacity
    volume, lpm = sentence(page, "its {} L tank, with {} L/min drawn from 6 to 9 h and from 17 to 22 h")
    quotes(volume, boiler.V_tank_full * 1000, "volume of the default tank")
    states(lpm, ground_cycling.DAY_LPM, "draw of the day")

    # The runs are what the page and the chart say: full runs of the stated length, the tank in the stated band.
    frame = ground_cycling.hot_water(*ground_cycling.RUNS_MIN[0], None).tail(ground_cycling.SHOWN * 60)
    assert set(frame["runtime_fraction [-]"]) == {0.0, 1.0} and frame["runtime_fraction [-]"].sum() == 60
    tank = frame["T_tank_w [°C]"]
    assert value(cold) - 0.5 <= tank.min() and tank.max() <= value(hot) + 0.5
    fluid, cop = ground_cycling.means(frame)
    row = rows_of("ground-cycling")[f"{ground_cycling.HOT_WATER}, {ground_cycling.RUN_NAMES[0]}"]
    assert (fluid, cop) == pytest.approx((row[1], row[3]), abs=0.02)
