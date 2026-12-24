"""The numbers of the ground response, bore field and ground response check pages are the library's.

Pages: ``docs/source/concepts/shared/ground-response.rst``, ``bore-fields.rst`` and
``docs/source/validation/ground-response.rst``. Their charts are computed by modules of ``scripts/data/figures``;
``tests/test_docs_figures.py`` keeps their files current. Here the sentences and tables of the pages are read and
compared with those files or with the library.
"""

from __future__ import annotations

import json
import math
import re
import warnings
from pathlib import Path

import numpy as np
import pytest
from scipy.integrate import quad
from scripts.data.figures import ground_cycling, ground_fields, ground_response_checks, ground_step_response

from tests._borehole_oracle import cycled_loop_outlet
from tests._docs_figures import flat, quotes, sentence, states, table, value
from tmhp import GroundSourceHeatPump, GroundSourceHeatPumpBoiler
from tmhp.borefield import FieldGroundResponse
from tmhp.borehole import BoreholePipe, calc_local_borehole_thermal_resistance
from tmhp.borehole_capacity import (
    RHOC_GROUT_DEFAULT,
    RHOC_PIPE_DEFAULT,
    EquivalentCylinderBorehole,
    _transit_section,
    enable_borehole_dynamics,
)
from tmhp.ground_coupling import AggregateGFunctionCoupler, reset_ground_coupler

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
    on, off, steady, dynamic = sentence(
        page,
        "In heating with {} minutes on and {} minutes off the steady model drops the fluid to about {} °C at every start; "
        "the dynamic model keeps it near {} °C.",
    )
    assert f"{on} min on, {off} min off" == ground_cycling.RUN_NAMES[0]
    quotes(steady, short[1][0], "fluid in heating, steady borehole")
    quotes(dynamic, short[1][1], "fluid in heating, dynamic borehole")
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


# ---------------------------------------------------------------------------
# The dynamic borehole and how long the difference lasts
# ---------------------------------------------------------------------------

LOAD = ground_step_response.LINE_LOAD
MONTH = 30 * 86400.0


@pytest.fixture(scope="module")
def default() -> ground_step_response.Borehole:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ground_step_response.Borehole()


def _drops(borehole: ground_step_response.Borehole, place: str, seconds: float) -> dict[str, float]:
    drops = borehole.drops(np.array([seconds]))
    return {model: float(drop[0]) for (at, model), drop in drops.items() if at == place}


def test_the_step_response_is_the_default_machines(page: str, default: ground_step_response.Borehole) -> None:
    text = flat(page)
    model, section = default.model, default.g.section
    assert 0.75 * model.hp_capacity / model.total_borehole_length == LOAD
    assert "a constant extraction of 30 W per metre starts, the rated load of the default 8 kW GSHPB" in text
    assert "Half the loop flow is 15 L/min" in text and ground_step_response.HALF_FLOW_LPM == 15.0
    assert model.ground_flow_ref_lpm / 2 == pytest.approx(15.0, abs=0.5)
    rock = ground_step_response.ROCK
    assert (rock["r_b"], rock["k_s"], rock["c_s"] * rock["rho_s"]) == (0.055, 3.0, 2.2e6)
    assert "has a radius of 55 mm in rock with 3.0 W/(m·K) and 2.2 MJ/(m³·K)" in text
    (jump,) = sentence(page, "about {} K for the default machine at its rated load, at every start and stop")
    quotes(jump, LOAD * model.R_b, "steady jump of the mean fluid")
    (transit,) = sentence(page, "after {} minutes at the default flow")
    quotes(transit, default.g.transit_time / 60, "transit time")
    (stored,) = sentence(page, "the default borehole holds {} kJ/(m·K), twice the heat of the soil it replaces")
    quotes(stored, section.borehole_heat_capacity / 1000, "heat capacity of the borehole")
    assert section.capacity_ratio == pytest.approx(2.0, abs=0.2)
    gaps = sentence(page, "is {} K above the steady one after an hour, {} K after six hours and {} K after a day.")
    (month,) = sentence(page, "after 30 days only {} K is left")
    steady, dynamic, lumped = ground_step_response.MODELS
    for cell, seconds in zip((*gaps, month), (3600.0, 21600.0, 86400.0, MONTH), strict=True):
        drops = _drops(default, "Mean fluid", seconds)
        quotes(cell, drops[steady] - drops[dynamic], f"mean fluid after {seconds:g} s")
    first = _drops(default, "Fluid entering the heat pump", 60.0)
    assert first[lumped] < -0.5 and first[dynamic] == pytest.approx(0.0, abs=1e-4)
    alt = sentence(
        page,
        "by {} K at once. The dynamic borehole holds it for {} minutes and reaches the steady one after about a day.",
    )
    for cell, number in zip(alt, (first[steady], default.g.transit_time / 60), strict=True):
        quotes(cell, number, "alt text")
    (share,) = sentence(page, "falls from 100 % to {} % after a day")
    quotes(share, float(default.own_share(np.array([86400.0]))[0]), "heat from the borehole after a day")


def test_the_grout_is_worth_a_fifth_of_a_kelvin(page: str) -> None:
    low, high, load, change = sentence(
        page, "between {} and {} the mean fluid temperature after one hour at {} W/m changes by {} K"
    )
    fluid = []
    for capacity in (low, high):
        model = GroundSourceHeatPumpBoiler(t_max_s=86400.0)
        enable_borehole_dynamics(model, rhoc_g=value(capacity) * 1e6)
        fluid.append(value(load) * float(model._gfunc_interp.fluid(3600.0)))
    quotes(change, fluid[0] - fluid[1], "grout heat capacity")
    pipe, grout = sentence(page, "HDPE ({} MJ/(m³·K)) and a set, saturated grout ({} MJ/(m³·K))")
    states(pipe, RHOC_PIPE_DEFAULT / 1e6, "pipe wall")
    states(grout, RHOC_GROUT_DEFAULT / 1e6, "grout")


def test_the_effective_resistance_and_the_hand_over(page: str) -> None:
    at_default, at_half = sentence(
        page, "At the default flow :math:`R_b^*` is {} % above :math:`R_b`; at half of it {} %."
    )
    for cell, kwargs in ((at_default, {}), (at_half, {"ground_flow_ref_lpm": ground_step_response.HALF_FLOW_LPM})):
        model = GroundSourceHeatPumpBoiler(**kwargs)
        local, _ = calc_local_borehole_thermal_resistance(
            m_flow_pipe=model.dV_b_f_m3s * model.source_fluid.rho,
            cp_f=model.source_fluid.cp,
            **model._ground_settings["geometry"],
        )
        quotes(cell, 100 * (model.R_b / local - 1), "effective above local resistance")
    percent, low, high = sentence(
        page, "within {} % of :math:`R_b^*` at eight transit times for {} to {} L/min per borehole"
    )
    for lpm in (value(low), 10.0, value(high)):
        both = ground_step_response.Borehole(ground_flow_ref_lpm=lpm)
        at = 8 * both.g.transit_time * 0.999
        gap = abs(float(both.g.fluid(at)) - float(both.lumped.fluid(at)))
        assert gap <= value(percent) / 100 * both.model.R_b, lpm


# ---------------------------------------------------------------------------
# Limits, and validation/ground-response.rst
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def checks() -> str:
    return (ROOT / "docs" / "source" / "validation" / "ground-response.rst").read_text()


def _loop(default: ground_step_response.Borehole) -> tuple[EquivalentCylinderBorehole, float, float]:
    """The section, depth and capacity rate of the loop the oracle marches."""
    depth = default.model.H_b
    m_cp = depth / (2 * default.g.half_loop)
    section = _transit_section(default.g.section, depth, m_cp)
    assert section is not None
    return section, depth, m_cp


def test_a_stopped_pump_moves_the_outlet_less(page: str, default: ground_step_response.Borehole) -> None:
    mean, first, kelvin, load = sentence(
        page,
        "after six hours of 10 min on / 20 min off, the mean over a run is {} % of :math:`R_b^*` smaller, and {} % "
        "smaller ({} K at {} W/m) in the first minute after a restart",
    )
    loop = _loop(default)
    outlets = {}
    for stop in (False, True):
        times, outlets[stop], on = cycled_loop_outlet(*loop, 600.0, 1200.0, 12, stop_pump=stop)
    less = (outlets[False] - outlets[True]) / default.model.R_b
    last = times > 11 * 1800.0
    minute = less[last & (times <= 11 * 1800.0 + 60.0)].mean()
    quotes(mean, 100 * less[last & on].mean(), "mean of the last run")
    quotes(first, 100 * minute, "first minute of the last run")
    quotes(kelvin, value(load) * default.model.R_b * minute, "first minute [K]")


def _run_window_errors(default: ground_step_response.Borehole, dt: float, share: float, steps: int) -> list[float]:
    """Largest error of the mean outlet rise while running, as a fraction of R_b*: over the run, with the step
    average, with the steady model, and that of the first run."""
    g, resistance = default.g, default.model.R_b
    axial = 240 if dt == 60.0 else 120
    ends, rise, _ = cycled_loop_outlet(*_loop(default), share * dt, (1 - share) * dt, steps, n_axial=axial)
    starts = np.arange(steps) * dt
    truth = np.array([rise[(ends > at + 1e-9) & (ends <= at + share * dt + 1e-9)].mean() for at in starts])
    constant = resistance - g.half_loop
    dynamic, steady = AggregateGFunctionCoupler(g), AggregateGFunctionCoupler(g.field)
    for coupler in (dynamic, steady):
        reset_ground_coupler(coupler, steps, starts, dt)
    rises = np.empty((3, steps))
    for i in range(steps):
        rises[0, i] = dynamic.preview_wall_temperature_rise(i, starts, 1.0, window_s=share * dt)
        rises[1, i] = dynamic.preview_wall_temperature_rise(i, starts, share)
        rises[2, i] = steady.preview_wall_temperature_rise(i, starts, share)
        for coupler in (dynamic, steady):
            coupler.wall_temperature_rise(i, starts, share)
    errors = np.abs(rises + constant - truth) / resistance
    return [*errors.max(axis=1), errors[0, 0]]


def test_the_error_of_a_run_inside_a_step(page: str, checks: str, default: ground_step_response.Borehole) -> None:
    rows = table(checks, "Largest error of the mean outlet rise while running")
    worst = 0.0
    for label, cells in list(rows.items())[1:]:
        found = re.fullmatch(r"(\d+) s, ([\d.]+)", label)
        assert found, label
        steps = {"60": 120, "600": 36, "3600": 8}[found[1]]
        errors = _run_window_errors(default, float(found[1]), float(found[2]), steps)
        for cell, error in zip(cells, errors, strict=True):
            quotes(cell, error, f"run window, {label}")
        worst = max(worst, errors[0])
    fraction, kelvin, load = sentence(page, "is off by up to {} :math:`R_b^*` per unit load ({} K at {} W/m)")
    quotes(fraction, worst, "largest error of a later step")
    quotes(kelvin, worst * default.model.R_b * value(load), "largest error of a later step [K]")


def test_the_model_agrees_with_the_independent_solutions(checks: str) -> None:
    within, loop = sentence(
        checks, "within {} K for the wall and the mean fluid and within {} K for the fluid entering the heat pump"
    )
    unit, percent = sentence(checks, "The difference stays below {} m·K/W, {} % of :math:`R_b^*`")
    gaps: dict[str, float] = {}
    for label, (_, _, difference) in rows_of("ground-response-checks").items():
        place = label.split(",")[0]
        gaps[place] = max(gaps.get(place, 0.0), abs(difference))
    wall, mean, entering = (gaps[place] for place in ground_response_checks.PLACES)
    assert max(wall, mean) <= value(within) and entering <= value(loop)
    assert mean / ground_response_checks.LINE_LOAD <= value(unit)
    quotes(percent, 100 * mean / ground_response_checks.LINE_LOAD / GroundSourceHeatPumpBoiler().R_b, "mean fluid")


def _first_order_multipole(pipe: BoreholePipe, r_b: float, k_s: float, R_fp: float) -> float:
    """The closed first-order multipole solution of two symmetric pipes (Hellström 1991; Javed and Spitler 2016)."""
    beta = 2 * math.pi * pipe.k_g * R_fp
    contrast = (pipe.k_g - k_s) / (pipe.k_g + k_s)
    t1, t2 = pipe.D_s / r_b, r_b / pipe.r_out
    t3, t4 = 1 / (2 * t1 * t2), t1**4
    numerator = t3**2 * (1 - 4 * contrast * t4 / (1 - t4)) ** 2
    correction = numerator / ((1 + beta) / (1 - beta) + t3**2 * (1 + 16 * contrast * t4 / (1 - t4) ** 2))
    return (beta + math.log(t2 / (2 * t1 * (1 - t4) ** contrast)) - correction) / (4 * math.pi * pipe.k_g)


def _finite_line(model: GroundSourceHeatPumpBoiler, seconds: float) -> float:
    """The mean over the depth of the finite line source with uniform heat (Claesson and Javed 2011)."""
    depth, buried, radius = model.H_b, model.D_b, model.r_b

    def ierf(x: float) -> float:
        return x * math.erf(x) - (1 - math.exp(-x * x)) / math.sqrt(math.pi)

    def integrand(s: float) -> float:
        image = ierf((2 * depth + 2 * buried) * s) + ierf(2 * buried * s)
        line = 2 * ierf(depth * s) + 2 * ierf((depth + 2 * buried) * s) - image
        return math.exp(-((radius * s) ** 2)) * line / (depth * s * s)

    low = 1 / math.sqrt(4 * model.alp_s * seconds)
    total, _ = quad(integrand, low, low + 60 / radius, limit=2000, points=[low * 2, low * 10, low * 100])
    return total / (4 * math.pi * model.k_s)


def test_the_steady_model_agrees_with_independent_solutions(
    checks: str, default: ground_step_response.Borehole
) -> None:
    first, tenth = sentence(
        checks,
        "agrees with the closed-form first-order multipole solution within {} % and with a multipole solution of "
        "order 10 within {} %",
    )
    model, fluid = default.model, default.model.source_fluid
    flow = model.dV_b_f_m3s * fluid.rho
    liquid = dict(rho_f=fluid.rho, mu_f=fluid.mu, cp_f=fluid.cp, k_f=fluid.k)
    order_2, order_10 = (
        BoreholePipe(J=order).local_resistance(r_b=model.r_b, k_s=model.k_s, m_flow_borehole=flow, **liquid)
        for order in (2, 10)
    )
    assert abs(order_2 / order_10 - 1) <= value(tenth) / 100
    pipe = BoreholePipe()
    closed = _first_order_multipole(pipe, model.r_b, model.k_s, pipe.fluid_to_pipe_resistance(flow, **liquid))
    assert abs(closed / order_2 - 1) <= value(first) / 100

    month, year = sentence(checks, "within {} % from one hour to 30 days. After a year the two are {} % apart")
    g = GroundSourceHeatPumpBoiler(borehole_dynamics=False)._gfunc_interp
    for seconds in (3600.0, 86400.0, MONTH):
        assert abs(float(g(seconds)) / _finite_line(model, seconds) - 1) <= value(month) / 100, seconds
    gap = abs(float(g(365 * 86400.0)) / _finite_line(model, 365 * 86400.0) - 1)
    quotes(year, 100 * gap, "g-function after a year")


# ---------------------------------------------------------------------------
# concepts/shared/bore-fields.rst
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def fields_page() -> str:
    return (SHARED / "bore-fields.rst").read_text()


def _square(side: int) -> FieldGroundResponse:
    return ground_fields.response(ground_fields.rectangle(side, side), side * side)


def test_the_resistance_of_each_pipe(fields_page: str) -> None:
    pipes = {
        "``single_u``": BoreholePipe(),
        "``double_u_parallel``": BoreholePipe(kind="double_u_parallel", D_s=0.04),
        "``double_u_series``": BoreholePipe(kind="double_u_series", D_s=0.04),
        "``coaxial``": BoreholePipe.coaxial(),
    }
    single = ground_fields.rectangle(1, 1)
    for name, pipe in pipes.items():
        ((local, effective),) = re.findall(rf"- {re.escape(name)}[^\n]*\n\s+- ([\d.]+)\n\s+- ([\d.]+)\n", fields_page)
        field = ground_fields.response(single, 1, pipe=pipe)
        flow = ground_fields.FLOW_LPM / 60
        quotes(local, pipe.local_resistance(r_b=0.08, k_s=2.0, m_flow_borehole=flow), f"{name}, local")
        quotes(effective, field.R_b, f"{name}, effective")


def test_what_the_layout_changes(fields_page: str) -> None:
    rows = rows_of("ground-fields")
    (factor,) = sentence(fields_page, "after 30 years {} times as far in a 5 × 5 field")
    quotes(factor, rows["5 × 5"][3] / rows["1 borehole"][3], "5 × 5 against one borehole")
    one_month, field_month = (float(_square(side).g(MONTH)) for side in (1, 5))
    assert field_month == pytest.approx(one_month, rel=0.03), "one curve for about a month"
    one, all_ = sentence(fields_page, "the drop is {} K for one borehole and {} K for 5 × 5.")
    quotes(one, rows["1 borehole"][3], "alt text, one borehole")
    quotes(all_, rows["5 × 5"][3], "alt text, 5 × 5")
    (apart,) = sentence(fields_page, "For the 2 × 2 field the two differ by {} % after 30 years.")
    quotes(apart, 100 * (rows["2 × 2, one inlet temperature"][3] / rows["2 × 2"][3] - 1), "MIFT against UBWT")
    shared, laminar, turbulent, total = sentence(
        fields_page,
        "four boreholes sharing the {} L/min of one run laminar and have a resistance of {} instead of {} m·K/W at "
        "{} L/min",
    )
    quarter = ground_fields.response(ground_fields.rectangle(2, 2), 1)
    states(shared, ground_fields.FLOW_LPM, "flow of one borehole")
    states(total, 4 * ground_fields.FLOW_LPM, "flow of four boreholes")
    quotes(laminar, quarter.R_b, "four boreholes on the flow of one")
    quotes(turbulent, rows["2 × 2"][4], "four boreholes on their own flow")


def test_the_load_shares_of_the_drawing(fields_page: str) -> None:
    years = [30 * ground_fields.YEAR]
    nine = _square(3).borehole_load_shares(years)[:, 0]
    layouts = ground_fields.layouts()
    depths = layouts["150, 200 and 100 m deep"].borehole_load_shares(years)[:, 0]
    series = layouts["Two in series"].borehole_load_shares(years)[:, 0]
    corner, edge, centre = sentence(
        fields_page, "a corner borehole carries {} %, an edge one {} % and the centre one {} %"
    )
    unequal = sentence(fields_page, "they carry {}, {} and {} %")
    first, second = sentence(fields_page, "the first carries {} % and the second {} %")
    said = [corner, edge, centre, *unequal, first, second]
    for cell, share in zip(said, [nine[0], nine[1], nine[4], *depths, *series], strict=True):
        quotes(cell, 100 * share, "load share")
    for name in ("field-load-shares", "field-load-shares-narrow"):
        drawing = (ROOT / "docs" / "source" / "_drawings" / f"{name}.svg").read_text()
        printed = re.findall(r">([\d.]+)</text>", drawing)
        assert sorted(printed) == sorted([corner] * 4 + [edge] * 4 + [centre, *unequal, first, second]), name
