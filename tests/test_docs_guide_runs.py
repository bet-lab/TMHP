"""The short how-to guides show the result of the code they print: chart, caption and text follow that run."""

from __future__ import annotations

import csv
import json
import re
from typing import Any

import pytest
from scripts.data._common import run_page

from ._docs_figures import flat, quotes, sentence
from .test_docs_examples import REPO_ROOT

DOCS = REPO_ROOT / "docs/source"


def _page(name: str) -> str:
    return (DOCS / f"tutorials/{name}.rst").read_text(encoding="utf-8")


def _alt(page: str, chart: str) -> str:
    return flat(re.search(rf":data: {chart}\n(?:   :name:.*\n)?   :alt: (.+)\n", page).group(1))


def _chart(name: str) -> dict[str, Any]:
    return json.loads((DOCS / f"_static/data/figures/{name}.json").read_text(encoding="utf-8"))


def test_the_day_of_the_two_room_units_is_the_one_drawn_and_described() -> None:
    page = _page("heat-and-cool-a-room")
    names = run_page("tutorials/heat-and-cool-a-room.rst")
    air, ground = names["air"], names["ground"]
    drawn = [series["values"] for series in _chart("room-day")["panels"][0]["series"]]
    for values, run in zip(drawn, (air, ground), strict=True):
        assert values == pytest.approx(run["E_tot [W]"].tolist(), abs=0.06)
    for figure, run in zip(
        sentence(page, "Over the day the GSHP uses {} kWh and the ASHP {} kWh."), (ground, air), strict=True
    ):
        quotes(figure, run["E_tot [W]"].sum() / 1000, "electricity of the day")
    power, loop = "E_tot [W]", "T_bhe_f_out [°C]"
    figures = sentence(
        _alt(page, "room-day"),
        "The ASHP takes {} W while heating and {} W while cooling. The GSHP takes {} W in the first hour of heating "
        "and {} W in the sixth, as its loop cools from {} to {} °C.",
    )
    model = [air[power][0], air[power][13], ground[power][0], ground[power][5], ground[loop][0], ground[loop][5]]
    for figure, number in zip(figures, model, strict=True):
        quotes(figure, number, "caption of the day")
    # What the text says about the shape: a steady ASHP, a GSHP that loses its lead by the sixth hour of heating.
    assert air[power][:6].max() - air[power][:6].min() < 1 and air[power][13:18].max() - air[power][13:18].min() < 1
    assert ground[power][0] < air[power][0] and ground[power][5] > air[power][5]
    assert ground[loop][:6].is_monotonic_decreasing and ground[loop][6:13].is_monotonic_increasing
    assert ground[loop][13:18].is_monotonic_increasing


def test_the_hour_of_the_two_loop_boilers_is_the_one_described() -> None:
    page = _page("hot-water-from-a-loop")
    names = run_page("tutorials/hot-water-from-a-loop.rst")
    ground, water = names["borehole"], names["water"]
    kwh = [run["E_tot [W]"].sum() * names["dt_s"] / 3.6e6 for run in (ground, water)]
    (each,) = sentence(page, "Each boiler uses {} kWh and meets the draw.")
    for total in kwh:
        quotes(each, total, "electricity of the hour")
    first, last, near = sentence(
        _alt(page, "loop-hour"),
        "The loop liquid from the borehole falls from {} to {} °C, that from the water coil stays near {} °C.",
    )
    loop, running = "T_bhe_f_out [°C]", ground["runtime_fraction [-]"] > 0
    assert running.sum() == 4
    quotes(first, ground[loop].iloc[0], "first step")
    quotes(last, ground[loop].iloc[3], "last step that runs")
    assert water[loop][running].tolist() == pytest.approx([float(near)] * 4, abs=0.06)
    (below, source) = sentence(page, "the coil settles {} K below its {} °C water")
    assert float(source) - water[loop][running].mean() == pytest.approx(float(below), abs=0.05)
    for run in (ground, water):  # "by about a fifth": the full steps
        assert 1.15 < run["E_tot [W]"].iloc[3] / run["E_tot [W]"].iloc[0] < 1.25
        assert run["Q_ref_tank [W]"].iloc[:3].tolist() == pytest.approx([8000.0] * 3)
        assert run["T_tank_w [°C]"].iloc[3] == pytest.approx(65.0, abs=0.01)


def test_the_day_with_and_without_the_collector_is_the_one_described() -> None:
    page = _page("solar-preheat")
    names = run_page("tutorials/solar-preheat.rst")
    solar, base = names["df"], names["base"]
    hours = names["dt_s"] / 3600
    without, with_it, peak = sentence(
        _alt(page, "solar-preheat-day"),
        "rises to {} kWh without the collector and to {} kWh with it, all of the difference at the noon draw. "
        "Without flow the collector reaches {} °C.",
    )
    quotes(without, base["E_cmp [W]"].sum() * hours / 1000, "without the collector")
    quotes(with_it, solar["E_cmp [W]"].sum() * hours / 1000, "with the collector")
    quotes(peak, solar["T_stc_stag [°C]"].max(), "collector without flow")
    (again,) = sentence(page, "the lower plot above: {} °C here")
    assert again == peak
    drawing = names["dhw"] > 0
    heat, low, high, mains = sentence(
        page, "the collector gives {} kW and the water enters the tank at {}–{} °C instead of {} °C."
    )
    gain = (solar["Q_stc_w_out [W]"] - solar["Q_stc_w_in [W]"])[drawing] / 1000
    assert gain.tolist() == pytest.approx([float(heat)] * drawing.sum(), abs=0.06)
    inlet = solar["T_tank_w_in [°C]"][drawing]
    quotes(low, inlet.min(), "coldest preheated water")
    quotes(high, inlet.max(), "warmest preheated water")
    assert set(base["T_tank_w_in [°C]"][drawing]) == {float(mains)}
    before = slice(0, 144)
    assert solar["E_cmp [W]"][before].tolist() == pytest.approx(base["E_cmp [W]"][before].tolist())


def test_the_six_steps_of_the_configured_boiler_are_the_ones_described(capsys: pytest.CaptureFixture[str]) -> None:
    page = _page("configuration-results")
    names = run_page("tutorials/configuration-results.rst")
    frame, boiler = names["frame"], names["boiler"]
    (kwh,) = sentence(page, "The hour takes {} kWh.")
    quotes(kwh, frame["E_tot [W]"].sum() * names["dt"] / 3.6e6, "electricity of the hour")
    start, top, after, full, second = sentence(
        _alt(page, "configured-hour"),
        "The tank warms from {} to {} °C in two steps, falls to {} °C during the draw and stays there. The compressor "
        "delivers {} kW in the first step, {} kW on average in the second and nothing after that.",
    )
    assert float(start) == 50.0
    quotes(top, frame["T_tank_w [°C]"].iloc[1], "warmest")
    quotes(after, frame["T_tank_w [°C]"].iloc[3], "after the draw")
    quotes(full, frame["Q_ref_tank [W]"].iloc[0] / 1000, "first step")
    quotes(second, frame["Q_ref_tank [W]"].iloc[1] / 1000, "second step")
    assert frame["Q_ref_tank [W]"].iloc[2:].abs().sum() == 0
    assert frame["T_tank_w [°C]"].min() > boiler.T_tank_w_lower_bound == 55.0
    assert boiler.T_tank_w_upper_bound == 65.0
    run = names["run"]
    assert run.tank.heat_W.equals(frame["Q_ref_tank [W]"]) and run.performance.power_W.equals(frame["E_tot [W]"])


def test_the_calibration_guide_quotes_the_committed_calibrations() -> None:
    page = _page("calibrate-compressor")
    with (REPO_ROOT / "validation/results/calibration/summary.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    adopted = {row["unit"]: row for row in rows if row["adopted_stage"] != "default"}
    assert list(adopted) == ["WH-MXC09J3E8", "WH-UQ09HE8", "WH-UQ16HE8", "WH-WXG16ME8"]
    assert [row["refrigerant"] for row in adopted.values()] == ["R32", "R410A", "R410A", "R290"]
    assert len(rows) - len(adopted) == 6 and "the other six of the" in page
    bias = sentence(
        _alt(page, "calibration-points"),
        "The mean deviation goes from {} to {} % for the R32 unit, from {} to {} % for the 9 kW R410A unit, from {} to "
        "{} % for the 16 kW R410A unit and from {} to {} % for the R290 unit.",
    )
    spread = sentence(
        page,
        "the mean absolute deviation of the R32 unit goes from {} to {} %, of the 9 kW R410A unit from {} to {} %, of "
        "the 16 kW R410A unit from {} to {} % and of the R290 unit from {} to {} %.",
    )
    for figures, column in ((bias, "bias"), (spread, "mape")):
        model = [float(row[f"{kind}_{column}_pct"]) for row in adopted.values() for kind in ("default", "cal")]
        for figure, number in zip(figures, model, strict=True):
            quotes(figure, number, column)
    # The drawn points are the ones those means are taken over.
    drawn = _chart("calibration-points")["series"]
    for row, before, after in zip(adopted.values(), drawn[::2], drawn[1::2], strict=True):
        for points, kind in ((before, "default"), (after, "cal")):
            assert len(points["y"]) == int(row["fitted"])
            assert sum(points["y"]) / len(points["y"]) == pytest.approx(float(row[f"{kind}_bias_pct"]), abs=0.06)


def test_the_months_of_the_example_file_are_the_ones_drawn_and_described() -> None:
    from scripts.data.figures.annual_months import days

    page = _page("annual-electricity")
    run = days()  # the 15th of every month of the file the page writes
    assert len(run) == 12 * 24 and set(run.index.day) == {15} and run["days"].iloc[::24].sum() == 365
    # The example file asks for nothing the unit cannot give, so the reader's run is free of warnings.
    assert set(run["failure_reason"]) == {"none"} and run["Q_unmet [W]"].sum() == pytest.approx(0)
    request, kwh = run["Q_request [W]"], run["E_tot [W]"] * run["days"] / 1000
    drawn = {series["name"]: series["values"] for series in _chart("annual-months")["series"]}
    for name, mode in (("Heating", request < 0), ("Cooling", request > 0)):
        months = kwh[mode].groupby(kwh[mode].index.month).sum().reindex(range(1, 13), fill_value=0.0)
        assert drawn[name] == pytest.approx(months.tolist(), abs=0.06)
    january, april, july = sentence(
        _alt(page, "annual-months"),
        "Heating takes {} kWh in January, {} kWh in April and none from May to September. Cooling takes {} kWh in July.",
    )
    quotes(january, drawn["Heating"][0], "January")
    quotes(april, drawn["Heating"][3], "April")
    quotes(july, drawn["Cooling"][6], "July")
    assert drawn["Heating"][4:9] == [0.0] * 5
    ratio, mean = sentence(page, "give a heating COP of {}. The mean of ``cop_sys [-]`` over the heating hours is {}:")
    heating, cop = request < 0, run["cop_sys [-]"]
    quotes(ratio, (cop * kwh)[heating].sum() / kwh[heating].sum(), "COP over the year")
    quotes(mean, cop[heating].mean(), "mean of the hourly COP")
