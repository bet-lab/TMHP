"""The short how-to guides show the result of the code they print: chart, caption and text follow that run."""

from __future__ import annotations

import csv
import json
import re
from itertools import product
from typing import Any

import pytest
from scripts.data._common import run_page

import tmhp

from ._docs_figures import flat, quotes, sentence, table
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
    # What the text says about the shape: a steady ASHP, a GSHP that takes more in heating, ever more as its loop cools,
    # and less in cooling.
    assert air[power][:6].max() - air[power][:6].min() < 1 and air[power][13:18].max() - air[power][13:18].min() < 1
    assert ground[power][0] > air[power][0] and ground[power][:6].is_monotonic_increasing
    assert (ground[power][13:18] < air[power][13:18]).all()
    # "Their compressors run below 30 rev/s": outside the data of the maps for both units, by speed.
    for unit, duty, outdoor, room in (
        (unit, *state)
        for unit in (tmhp.AirSourceHeatPump(), tmhp.GroundSourceHeatPump(Ts=16.0))
        for state in ((-2000, 7.0, 20.0), (2000, 32.0, 26.0))
    ):
        row = unit.analyze_steady(Q_r_iu=duty, T0=outdoor, T_a_room=room)
        assert row["cmp_rpm [rpm]"] / 60 < 30 and row["efficiency_extrapolated"]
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
    """The mean and the mean absolute deviations of the three units drawn are those of the committed summary."""
    from scripts.data.figures.calibration_points import UNITS

    page = _page("calibrate-compressor")
    with (REPO_ROOT / "validation/results/calibration/summary.csv").open(encoding="utf-8", newline="") as file:
        summary = {row["slug"]: row for row in csv.DictReader(file)}
    rows = [summary[unit] for unit, _ in UNITS]
    assert [row["refrigerant"] for row in rows] == ["R32", "R410A", "R290"]
    assert len(summary) - len(rows) == 7 and "has these and seven other units" in flat(page)
    bias = sentence(
        _alt(page, "calibration-points"),
        "The mean deviation goes from {} to {} % for the R32 unit, from {} to {} % for the R410A unit and from {} to {} "
        "% for the R290 unit.",
    )
    spread = sentence(
        page,
        "the mean absolute deviation of the R32 unit goes from {} to {} %, of the R410A unit from {} to {} % and of the "
        "R290 unit from {} to {} %.",
    )
    for figures, column in ((bias, "bias"), (spread, "mape")):
        model = [float(row[f"{kind}_{column}_pct"]) for row in rows for kind in ("default", "cal")]
        for figure, number in zip(figures, model, strict=True):
            quotes(figure, number, column)
    # The drawn points are the ones those means are taken over.
    drawn = _chart("calibration-points")["series"]
    for row, before, after in zip(rows, drawn[::2], drawn[1::2], strict=True):
        for points, kind in ((before, "default"), (after, "cal")):
            assert len(points["y"]) == int(row["fitted"])
            assert sum(points["y"]) / len(points["y"]) == pytest.approx(float(row[f"{kind}_bias_pct"]), abs=0.06)
    seconds = [float(row["seconds"]) for row in summary.values() if row["rows"] == "15"]
    assert "A catalogue of 15 rows takes a few seconds." in flat(page) and 1.0 < sum(seconds) / len(seconds) < 6.0


def _calibration_example(outdoor: float, k_ov: float) -> dict[str, Any]:
    """The unit of the guide's example at 45 °C water, its published capacity and a factor ``k_ov``: one full cycle."""
    from validation.parity.run import _build_model
    from validation.parity.spec import load_all

    from tmhp import CompressorMapScale
    from tmhp.standard_conditions import en14511_condenser_water

    (catalog,) = load_all("panasonic_wh_mxc09j3e8")
    (point,) = (p for p in catalog.points if (p.t_source_C, p.t_sink_C) == (outdoor, 45))
    capacity = point.q_kW * 1000.0
    water, flow = en14511_condenser_water(45.0, capacity)
    model = _build_model(catalog, {"compressor_scale": CompressorMapScale(k_ov=k_ov)})
    return model.analyze_steady(T_tank_w=water, T0=outdoor, Q_ref_tank=capacity, m_dot_w=flow, return_dict=True)


@pytest.mark.filterwarnings("ignore::tmhp.OperatingLimitWarning")
def test_the_calibration_guide_shows_the_energies_of_the_cycle() -> None:
    """What the guide says 1 kg of refrigerant takes and gives is the model's result at that operating point."""
    page = _page("calibrate-compressor")
    result = _calibration_example(7, 1.0)
    compressor, fan, heat = (
        result[key] / result["m_dot_ref [kg/s]"] / 1000.0 for key in ("E_cmp [W]", "E_ou_fan [W]", "Q_ref_tank [W]")
    )
    ideal = compressor * result["eta_ov [-]"]
    extra, reaches = compressor - ideal, 1.0 - result["f_loss [-]"]
    outdoor_air = (result["h_ref_cmp_in [J/kg]"] - result["h_ref_exp_in [J/kg]"]) / 1000.0
    expected = {
        "Isentropic compression": [ideal, ideal],
        "Additional electricity": [extra, extra],
        "Outdoor fan": [fan, fan],
        "**Electricity**": [compressor + fan, ideal + fan, extra],
        "Heat from the outdoor air": [outdoor_air, outdoor_air],
        "Compressor electricity that reaches the refrigerant": [reaches * compressor, reaches * ideal, reaches * extra],
        "**Heat to the water**": [heat, outdoor_air + reaches * ideal, reaches * extra],
    }
    shown = table(page, "Energy for 1 kg of refrigerant [kJ]")
    assert shown.pop("Quantity") == ["``k_ov`` = 1", "Any ``k_ov``"] and list(shown) == list(expected)
    for name, numbers in expected.items():
        now, any_k_ov = shown[name]
        cells = re.findall(r"\d+\.\d", now + " " + any_k_ov)
        for cell, number in zip(cells, numbers, strict=True):
            quotes(cell, number, name)
        grows = name in ("Additional electricity", "**Electricity**", "**Heat to the water**") or "reaches" in name
        assert ("``k_ov``" in any_k_ov) == grows, name
    # The two sums of the last column are the electricity and the heat of the first.
    assert outdoor_air + reaches * compressor == pytest.approx(heat, rel=1e-3)
    (share,) = sentence(page, "Of the compressor's electricity {} reaches the refrigerant")
    quotes(share, reaches, "1 - f_loss")
    ((heat_0, heat_1, power_0, power_1),) = re.findall(
        r"\\frac\{([\d.]+) \+ ([\d.]+)\\,k_\{ov\}\}\{([\d.]+) \+ ([\d.]+)\\,k_\{ov\}\}", page
    )
    assert shown["**Heat to the water**"][1] == f"**{heat_0} + {heat_1}** ``k_ov``"
    assert shown["**Electricity**"][1] == f"**{power_0} + {power_1}** ``k_ov``"

    # What the equation takes as fixed, in the full cycles at two values of k_ov.
    coldest, warmest, low, high, fastest, slowest = sentence(
        page,
        "the evaporating temperature rises from {} to {} °C between {} and {}, and the speed falls from {} to {} rev/s.",
    )
    for temperature, speed, k_ov in ((coldest, fastest, low), (warmest, slowest, high)):
        cycle = _calibration_example(7, float(k_ov))
        quotes(temperature, cycle["T_ref_evap_sat [°C]"], f"evaporating at {k_ov}")
        quotes(speed, cycle["cmp_rpm [rpm]"] / 60.0, f"speed at {k_ov}")

    # The efficiency of this cycle, in the words of "What the factor changes".
    efficiency, inverse, ratio, additional = sentence(
        page,
        "A compressor of overall efficiency {} takes 1/{} = {} times the electricity of an ideal, isentropic "
        "compression: that electricity and another {} of it.",
    )
    assert efficiency == inverse
    quotes(efficiency, result["eta_ov [-]"], "eta_ov")
    quotes(ratio, compressor / ideal, "1/eta_ov")
    quotes(additional, extra / ideal, "1/eta_ov - 1")
    factor, scaled, lowered = sentence(
        page, "With ``k_ov`` = {} the additional part is {} and the overall efficiency {}."
    )
    quotes(scaled, float(factor) * extra / ideal, "scaled part")
    quotes(lowered, 1.0 / (1.0 + float(factor) * extra / ideal), "scaled eta_ov")


@pytest.mark.filterwarnings("ignore::tmhp.OperatingLimitWarning")
def test_the_calibration_guide_describes_the_curves_it_draws() -> None:
    """The COPs and the gaps between curve and full cycle in the alt text are those drawn; the full cycle missing in
    the chart is the one the text names, and the unit delivers less than the catalogue there."""
    from scripts.data.figures.cop_by_k_ov import FULL

    page = _page("calibrate-compressor")
    first, k_first, last, k_last, near, warm_1, warm_2, far, cold = sentence(
        _alt(page, "cop-by-k-ov"),
        "At 7 °C it falls from {} at k_ov {} to {} at {}. The full cycles lie within {} % of the curves at {} and {} °C "
        "and within {} % at {} °C.",
    )
    rows = {(row[0], row[1]): row[2:] for row in _chart("cop-by-k-ov")["table"]["rows"]}
    assert "at three outdoor temperatures" in _alt(page, "cop-by-k-ov")
    assert {name for name, _ in rows} == {f"{outdoor} °C" for outdoor in (warm_1, warm_2, cold)}
    outdoor, *off = sentence(
        page,
        "At {} °C the point at {} is missing: the limit of the discharge gas holds the unit below its published "
        "capacity there.",
    )
    assert {(f"{outdoor} °C", float(k_ov)) for k_ov in off} == set(product({name for name, _ in rows}, FULL)) - set(
        rows
    )
    for k_ov in off:
        result = _calibration_example(float(outdoor.replace("−", "-")), float(k_ov))
        assert result["failure_reason"] == "none" and result["capacity_clamped"] == "max", k_ov
        assert result["capacity_binding"] == "discharge_temperature", k_ov
        assert result["Q_ref_tank [W]"] < 0.99 * result["Q_request [W]"], k_ov
    quotes(first, rows["7 °C", float(k_first)][0], "first COP")
    quotes(last, rows["7 °C", float(k_last)][0], "last COP")
    for key, (full, curve, off) in rows.items():
        assert off == pytest.approx(100.0 * (curve / full - 1.0), abs=0.05), key
        assert abs(off) < 0.01 or key[1] != 1.0, key  # the cycle the curve is computed from
    for bound, outdoors in ((near, (warm_1, warm_2)), (far, (cold,))):
        largest = max(abs(off) for (name, _), (_, _, off) in rows.items() if name[:-3] in outdoors)
        assert 0.9 * float(bound) < largest <= float(bound), outdoors


def test_the_calibration_guide_names_the_range_of_the_factor() -> None:
    """Both places that give the range of ``k_ov`` give the limits of the search."""
    from tmhp.compressor_calibration import K_OV_LIMITS

    page = _page("calibrate-compressor")
    for template in (
        "at each ``k_ov`` from {} to {} in steps of 0.001.",
        "a limit of its range, {} to {}, outside which",
    ):
        assert tuple(float(k_ov) for k_ov in sentence(page, template)) == K_OV_LIMITS, template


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
