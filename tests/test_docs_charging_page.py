"""The charging page's own figures: the charge it runs, where it ends, and the verdicts of its chart and tables.

``docs/source/concepts/shared/condensing-limit-charging.rst`` opens with a charge of the R32 boiler and what ends it.
The measured cases in its folds are read by ``tests/test_docs_limits_operating_page.py``; this file reads the visible
page: the example and its hour against ``"stop"``, the charging limit by outdoor temperature, the R290 charge a cold
hour breaks, the chart of source temperatures, and the per-degree table of the dry outdoor coil.
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path

import numpy as np
import pytest
from scripts.data.figures import charge_path, charge_verdicts

import tmhp
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import table as _table
from tests._docs_figures import value as _value
from tests.test_docs_air_ashpb_page import (  # noqa: F401 (_quiet is the fixture that silences the models)
    COILS,
    COUNTS,
    _boiler,
    _boiler_warned,
    _cell,
    _is_unit,
    _quiet,
    _read,
)
from tests.test_docs_limits_operating_page import _air_table, _cells, unfolded
from tests.test_docs_limits_operating_page import _degrees as _ranges
from tmhp.compressor_envelope import condensing_tank_cutout, condensing_tank_reach

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "source" / "concepts" / "shared" / "condensing-limit-charging.rst"
FIGURES = ROOT / "docs" / "source" / "_static" / "data" / "figures"
#: The two units of the dry-coil table.
R32_CHARGE = dict(
    ref="R32", hp_capacity=15000.0, T_tank_w_lower_bound=60.0, T_tank_w_upper_bound=62.0, outdoor_wet_coil=False
)
R290_CHARGE = dict(
    ref="R290", hp_capacity=15000.0, T_tank_w_lower_bound=70.0, T_tank_w_upper_bound=72.0, outdoor_wet_coil=False
)


@pytest.fixture(scope="module")
def page() -> str:
    return unfolded(PAGE.read_text(encoding="utf-8"))


def _figure(name: str) -> dict:
    return json.loads((FIGURES / f"{name}.json").read_text(encoding="utf-8"))


def _whole_steps(dt: float) -> int:
    """The steps of ``dt`` seconds in an hour; a step that does not divide the hour is refused."""
    steps = 3600.0 / dt
    assert dt > 0.0 and steps == round(steps), dt
    return round(steps)


def _hour(model, dt: float, T_init: float, T0: float) -> dict:
    n = _whole_steps(dt)
    df = model.analyze_dynamic(n * dt, dt, T_init, np.zeros(n), np.full(n, T0))
    out = {
        "T_max": float(df["T_tank_w [°C]"].max()),
        "T_end": float(df["T_tank_w [°C]"].iloc[-1]),
        "run_s": float((df["runtime_fraction [-]"] * dt).sum()),
        "heat_kWh": float(df["Q_ref_tank [W]"].sum() * dt / 3.6e6),
        "electricity_kWh": float(df["E_tot [W]"].sum() * dt / 3.6e6),
        "withheld": set(df["reduced_duty_withheld"].dropna()) if "reduced_duty_withheld" in df else set(),
    }
    if "reduced_duty_fraction [-]" in df:
        out["limit_s"] = float((df["reduced_duty_fraction [-]"] * dt).sum())
        on = df[df["reduced_duty_fraction [-]"] > 0.0]
        # How the rows of the steps that ran on the limit are labelled.
        out["on_limit"] = set(zip(on["capacity_clamped"], on["capacity_binding"], strict=True))
    return out


def _stop_and_floor(model, T0: float) -> tuple[float, float]:
    """The tank temperature a charge on the limit ends at [°C] and the smallest duty there [W], as a step finds them."""
    model._frost_terms_cache = None  # those of another outdoor state
    model.analyze_dynamic(60.0, 60.0, condensing_tank_cutout(model) - 0.1, np.zeros(1), np.full(1, T0))
    _, floor, reason = model._charge_stretch_cache
    assert reason is None, T0
    m, q_defrost = (1.0, 0.0) if model._frost_terms_cache is None else model._frost_terms_cache[1]
    return condensing_tank_reach(model) - (floor + q_defrost) / (m * model.K_tank_hx), floor


# ---------------------------------------------------------------------------
# The charge of the page
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def example() -> dict:
    """What the page's code defines and prints, and what the page shows it printing."""
    code, rest = (
        PAGE.read_text(encoding="utf-8").split(".. code-block:: python\n", 1)[1].split("\n.. code-block:: text", 1)
    )
    names: dict = {}
    out = io.StringIO()
    with pytest.warns(tmhp.OperatingLimitWarning) as caught, contextlib.redirect_stdout(out):
        exec("\n".join(line[3:] for line in code.splitlines()), names)
    names["messages"] = [str(warning.message) for warning in caught]
    names["printed"] = [line.split() for line in out.getvalue().splitlines()]
    names["on the page"] = [line.split() for line in rest.split("\n\n", 2)[1].splitlines()]
    return names


def test_the_page_prints_what_its_code_prints(page: str, example: dict) -> None:
    assert example["printed"] == example["on the page"]
    # One warning, at the end of the run: it is the summary the page announces.
    (message,) = example["messages"]
    steps, count = _read(page, "it counts {} of the {} steps as run below the request")
    assert f"it ran below the requested duty on {steps} of {count} steps" in message


def test_the_limit_as_a_duty(page: str) -> None:
    reach, slope, cutout = _read(
        page,
        "The R32 unit of the chart has a ``T_reach`` of {} °C and gives up {} kW for each kelvin the tank warms past "
        "{} °C.",
    )
    model = _boiler(ref="R32")
    _quotes(reach, condensing_tank_reach(model), "T_reach of R32")
    _quotes(slope, model.K_tank_hx / 1000.0, "duty per kelvin")
    _quotes(cutout, condensing_tank_cutout(model), "cut-out of R32")
    capacity, ref, lower, upper, start, default, default_cutout = _read(
        page,
        "One charge of the {} kW {w} ASHPB: set points of {} and {} °C, no draw, from {} °C. The dot is its end. R32 "
        "because its cut-out lies inside the usual tank temperatures; that of the default {w} unit is {} °C, and lower "
        "set points never meet the limit.",
    )
    assert dict(ref=ref, T_tank_w_lower_bound=_value(lower), T_tank_w_upper_bound=_value(upper)) == charge_path.BOILER
    assert (charge_path.START_C, model.hp_capacity) == (_value(start), 1000.0 * _value(capacity))
    plain = _boiler()
    assert plain.ref == default
    _quotes(default_cutout, condensing_tank_cutout(plain), "cut-out of the default unit")


def test_the_path_of_the_charge(page: str) -> None:
    """The ends the chart was written with, against its alt text and the table of charging limits."""
    rows = {row[0]: row[1:] for row in _figure("charge-path")["table"]["rows"]}
    T0, nameplate, cutout, end, floor = _read(
        page,
        "At {} °C outdoor the duty stays at {} kW up to the cut-out at {} °C, then falls along the condensing limit and "
        "ends at {} °C, where it meets the smallest continuous duty of {} kW.",
    )
    stop, reduced, smallest = rows[_value(T0)]
    _quotes(cutout, stop, "the end of the plain stop")
    _quotes(end, reduced, "the end at reduced duty")
    _quotes(floor, smallest, "the smallest duty")
    assert _boiler(ref="R32").hp_capacity == 1000.0 * _value(nameplate)
    # Withheld in the coldest air: the end of the plain stop. At 7 degC the set point ends the charge.
    assert rows[-3][1] == pytest.approx(rows[-3][0], abs=1e-2) and rows[-3][2] is None
    assert rows[7][1] == pytest.approx(charge_path.BOILER["T_tank_w_upper_bound"], abs=0.01)
    table = _table(page, "Charging limit of the 15 kW R32 ASHPB")
    _quotes(table["35 °C"][1].removesuffix(" °C"), rows[35][1], "the charging limit at 35 degC")


HOUR = {
    "Set points": None,
    "Warmest tank": ("{} °C", "T_max"),
    "Heat to the tank": ("{} kWh", "heat_kWh"),
    "Electricity": ("{} kWh", "electricity_kWh"),
    "Heat over electricity": ("{}", "ratio"),
}


def test_the_hour_against_the_plain_stop(page: str, example: dict) -> None:
    rows = _table(page, 'The hour of the run, against the same boiler with ``"stop"``')
    header, *labels = rows
    assert labels == list(HOUR) and rows[header] == ['``"stop"``', '``"reduce_duty"``']
    asked = dict(ref=example["boiler"].ref, T_tank_w_lower_bound=60.0, T_tank_w_upper_bound=63.0)
    for column, control in enumerate(("stop", "reduce_duty")):
        model, warned = _boiler_warned(**asked, condensing_limit_control=control)
        note = "{}–{} °C, lowered with a warning" if warned else "{}–{} °C, as asked"
        lower, upper = _cell(rows["Set points"][column], note)
        _quotes(lower, model.T_tank_w_lower_bound, f"lower set point, {control}")
        _quotes(upper, model.T_tank_w_upper_bound, f"upper set point, {control}")
        run = _hour(model, 60.0, example["start_C"], example["outdoor_C"])
        run["ratio"] = run["heat_kWh"] / run["electricity_kWh"]
        for label, entry in HOUR.items():
            if entry:
                (cell,) = _cell(rows[label][column], entry[0])
                _quotes(cell, run[entry[1]], f"{label}, {control}")


def test_the_charging_limit_by_outdoor_temperature(page: str) -> None:
    rows = _table(page, "Charging limit of the 15 kW R32 ASHPB")
    assert rows.pop("Outdoor air") == ["Smallest duty", "Charging limit", "With the dry coil"]
    ends = []
    for label, (duty, wet, dry) in rows.items():
        (T0,) = _cell(label, "{} °C")
        for coil, cell in ((True, wet), (False, dry)):
            model = _boiler(ref="R32", outdoor_wet_coil=coil, condensing_limit_control="reduce_duty")
            end, floor = _stop_and_floor(model, _value(T0))
            _quotes(_cell(cell, "{} °C")[0], end, f"charging limit at {T0} degC, wet={coil}")
            if coil:
                _quotes(_cell(duty, "{} kW")[0], floor / 1000.0, f"smallest duty at {T0} degC")
                ends.append((floor, end))
    # Warmer air: more duty at the lowest speed, and the limit met at a colder tank.
    assert ends == sorted(ends) and [end for _, end in ends] == sorted((end for _, end in ends), reverse=True)
    reference, cap = _read(
        page,
        "the rating point's {} °C outdoor air for ASHPB, a source at ``Ts`` for GSHPB and WSHPB. An upper set point "
        "above {} °C is therefore lowered for this unit, with a warning, whatever the weather.",
    )
    model, warned = _boiler_warned(
        ref="R32", T_tank_w_lower_bound=60.0, T_tank_w_upper_bound=65.0, condensing_limit_control="reduce_duty"
    )
    assert warned and model.charge_limit_reference_C == _value(reference)
    _quotes(cap, model.T_tank_w_upper_bound, "the highest upper set point")


def test_a_cold_hour_breaks_the_r290_charge(page: str) -> None:
    capacity, ref, lower, upper, start, warm_end, warm, cold, cold_end = _read(
        page,
        "The default {} kW {w} unit with set points of {} and {} °C, one hour from {} °C, takes the tank to {} °C at {} "
        "°C outdoor. At {} °C it stops at {} °C, because the outdoor coil then holds the compressor.",
    )
    for T0, end, reasons in ((warm, warm_end, set()), (cold, cold_end, {"outdoor_coil"})):
        model = _boiler(
            T_tank_w_lower_bound=_value(lower),
            T_tank_w_upper_bound=_value(upper),
            condensing_limit_control="reduce_duty",
        )
        assert (model.ref, model.hp_capacity) == (ref, 1000.0 * _value(capacity))
        run = _hour(model, 60.0, _value(start), _value(T0))
        assert run["withheld"] == reasons, T0
        _quotes(end, run["T_max"], f"R290 hour at {T0} degC")


def test_the_electricity_of_one_long_step(page: str) -> None:
    """Charges from 50 degC that run on the limit, in one step of an hour against 60 s steps."""
    start, long, least, most, short, more, hot, lower, upper = _read(
        page,
        "In the four charges from {} °C measured below, {} s steps give {} to {} % less electricity than {} s steps. "
        "The difference is larger in hot air with the dry coil: {} % for the R32 unit at {} °C outdoor with set points "
        "of {} and {} °C.",
    )
    r32 = dict(ref="R32", T_tank_w_lower_bound=60.0, T_tank_w_upper_bound=62.0, outdoor_wet_coil=False)
    r290 = dict(T_tank_w_lower_bound=70.0, T_tank_w_upper_bound=72.0)
    cases = [
        (tmhp.AirSourceHeatPumpBoiler, r32, 15.0),
        (tmhp.AirSourceHeatPumpBoiler, r290, 0.0),
        (tmhp.GroundSourceHeatPumpBoiler, r290, 7.0),
        (tmhp.WaterSourceHeatPumpBoiler, r290, 7.0),
        (
            tmhp.AirSourceHeatPumpBoiler,
            r32 | dict(T_tank_w_lower_bound=_value(lower), T_tank_w_upper_bound=_value(upper)),
            _value(hot),
        ),
    ]
    less = []
    for boiler_class, options, T0 in cases:
        spent = {}
        for dt in (_value(short), _value(long)):
            with contextlib.redirect_stdout(io.StringIO()):
                model = boiler_class(**options, condensing_limit_control="reduce_duty")
                hour = _hour(model, dt, _value(start), T0)
            assert hour["limit_s"] > 0.0, (boiler_class, T0, dt)
            spent[dt] = hour["electricity_kWh"]
        less.append(100.0 * (1.0 - spent[_value(long)] / spent[_value(short)]))
    *four, in_hot_air = less
    _quotes(least, min(four), "smallest difference")
    _quotes(most, max(four), "largest difference")
    assert in_hot_air > max(four)
    _quotes(more, in_hot_air, "difference in hot air")
    # The four, one by one, in the fold.
    fold = _read(
        page,
        "{} % (ASHPB R32 at 15 °C outdoor), {} % (ASHPB R290 with a frosting coil at 0 °C), {} % (GSHPB R290), {} % "
        "(WSHPB R290)",
    )
    for cell, number in zip(fold, four, strict=True):
        _quotes(cell, -number, "difference of one charge")


# ---------------------------------------------------------------------------
# The chart of source temperatures, against the tables
# ---------------------------------------------------------------------------


def _where_the_sides_differ(page: str) -> tuple[str, int]:
    """The row of the chart and the whole degree at which it names another limit than the table of the dry coil."""
    ref, degree = _read(
        page,
        "The chart above asks a tank just above the stop, this table one just below it. For the {w} unit the two differ "
        "at {} °C: below the stop its discharge temperature refuses every duty, above it the pressure ratio does.",
    )
    return f"ASHPB, {ref}, dry coil", _whole(degree)


def test_the_chart_says_what_the_per_degree_tables_say(page: str) -> None:
    drawn: dict[str, dict[int, str | None]] = {}
    for name, low, high, reason in _figure("charge-verdicts")["table"]["rows"]:
        drawn.setdefault(name, {}).update(dict.fromkeys(range(low, high + 1), None if reason == "applied" else reason))
    _, _, _, verdicts, _ = _air_table(page)
    tables = {f"ASHPB, {ref}": verdicts[ref] for ref in ("R290", "R32")}
    rows, _, _ = _verdict_table(page)
    for column, ref in enumerate(("R290", "R32")):
        dry_coil: dict[str | None, list[tuple[int, int]]] = {}
        for label, (_, reason) in VERDICT_ROWS.items():
            dry_coil.setdefault(reason, []).extend((run[0], run[-1]) for run in _degrees(rows[label][column]))
        tables[f"ASHPB, {ref}, dry coil"] = dry_coil
    _, (_, *sources) = _cells(page, "The 8 kW R290 WSHPB and GSHPB")
    applied = {label.split()[0]: _ranges(qualifies) for label, qualifies, _ in sources}
    for name, degrees in drawn.items():
        for degree, reason in degrees.items():
            if name in tables:
                (found,) = [v for v, ranges in tables[name].items() if any(a <= degree <= b for a, b in ranges)]
                if (name, degree) == _where_the_sides_differ(page):
                    assert (found, reason) == ("discharge_temp_above_max", "pr_above_max")
                else:
                    assert reason == found, (name, degree)
            else:
                qualifies = any(a <= degree <= b for a, b in applied[name.split(",")[0]])
                assert (reason is None) == qualifies, (name, degree)
    assert set(drawn) == {*tables, "WSHPB, R290", "GSHPB, R290"}


def test_the_caption_of_the_chart_says_what_lies_beyond_it(page: str) -> None:
    *sizes, low, high = map(
        _value,
        _read(
            page,
            "Whether a charge goes on past the cut-out, at each whole degree of the source: the outdoor air of the {} kW "
            "ASHPB, at the default humidity, the source water of the {} kW WSHPB, the undisturbed ground of the {} kW "
            "GSHPB. In outdoor air from {} to {} °C it does with either refrigerant and either coil.",
        ),
    )
    boilers = (tmhp.AirSourceHeatPumpBoiler, tmhp.WaterSourceHeatPumpBoiler, tmhp.GroundSourceHeatPumpBoiler)
    assert sizes == [boiler().hp_capacity / 1e3 for boiler in boilers]
    assert low == charge_verdicts.AIR[-1]
    for name, options in charge_verdicts.AIR_UNITS.items():
        verdict = charge_verdicts.machine(tmhp.AirSourceHeatPumpBoiler, **options)
        assert {outdoor: verdict(outdoor) for outdoor in np.linspace(low, high, 6)} == dict.fromkeys(
            np.linspace(low, high, 6)
        ), name


def test_the_theory_page_names_the_air_that_withholds_reduced_duty() -> None:
    cold, warm = _read(
        PAGE.parents[1].joinpath("models", "ashpb.rst").read_text(encoding="utf-8"),
        "Where another limit or the frost correction acts first, the reduced duty is *withheld*: the charge goes no "
        "further than the cut-out, and where it gets there ``reduced_duty_withheld`` names the reason. At the default "
        "outdoor humidity this is so with the default R290 in outdoor air below about {} °C and for a few degrees just "
        "above freezing, and with R32 in all air up to {} °C.",
    )
    applied: dict[str, list[list[int]]] = {}
    for name, low, high, reason in _figure("charge-verdicts")["table"]["rows"]:
        applied.setdefault(name, []).extend([[low, high]] if reason == "applied" else [])
    (coldest, freezing), (above, _) = applied["ASHPB, R290"]
    assert _whole(cold) == coldest and freezing == 0 and 3 <= above <= 6
    ((lowest, _),) = applied["ASHPB, R32"]
    assert _whole(warm) == lowest - 1
    # Between the two whole degrees of the chart, the edge is at the lower one.
    verdict = charge_verdicts.machine(tmhp.AirSourceHeatPumpBoiler, ref="R32")
    with contextlib.redirect_stdout(io.StringIO()):
        assert verdict(_value(warm)) is not None and verdict(_value(warm) + 0.05) is None
    # From below the cut-out: the charge gets there in the mildest of that air, and not in the coldest.
    boiler = tmhp.AirSourceHeatPumpBoiler(
        ref="R32", condensing_limit_control="reduce_duty", T_tank_w_lower_bound=60.0, T_tank_w_upper_bound=62.0
    )
    cutout = condensing_tank_cutout(boiler)
    for outdoor, gets_there in ((_value(warm), True), (float(charge_verdicts.AIR[0]), False)):
        hour = _hour(boiler, 60.0, cutout - 2.0, outdoor)
        assert hour["T_max"] <= cutout + 0.01
        assert (hour["T_max"] >= cutout - 0.02, bool(hour["withheld"])) == (gets_there, gets_there), outdoor


def test_the_chart_of_source_temperatures_is_described_with_its_ranges(page: str) -> None:
    chart = _figure("charge-verdicts")
    rows = chart["table"]["rows"]
    applied: dict[str, list[tuple[int, int]]] = {}
    for name, low, high, reason in rows:
        applied.setdefault(name, []).extend([(low, high)] if reason == "applied" else [])
    lowest, highest, count, *said = _read(
        page,
        "Source temperatures from {} to {} °C at which {w} boilers charge on at reduced duty. The default ASHPB does from "
        "{} °C up and from {} to {} °C with R290, and from {} °C up with R32. The frost correction withholds it between "
        "the two R290 ranges and at {} and {} °C with R32, other limits in colder air. With the dry coil the R290 gap is "
        "wider, and R32 charges on from {} °C up. The WSHPB does from {} °C source water up, the GSHPB at every ground "
        "temperature from {} °C.",
    )
    assert _whole(lowest) == min(row[1] for row in rows) and _whole(highest) == max(row[2] for row in rows)
    assert {"six": 6}[count] == len(applied)
    up, cold, mild, up_r32, *frosted, up_dry, water, ground = map(_whole, said)
    end = _whole(highest)
    assert applied["ASHPB, R290"] == [(cold, mild), (up, end)]
    assert applied["ASHPB, R32"] == [(up_r32, end)] and applied["ASHPB, R32, dry coil"] == [(up_dry, end)]
    assert applied["WSHPB, R290"] == [(water, end)] and applied["GSHPB, R290"] == [(ground, end)]
    assert min(low for name, low, _, _ in rows if name == "GSHPB, R290") == ground
    gap, dry = (upper[0] - lower[1] for lower, upper in (applied[f"ASHPB, R290{of}"] for of in ("", ", dry coil")))
    assert dry > gap > 1
    # The bars drawn as withheld by the frost correction: the same machine without one charges on there.
    withheld = {
        row["name"]: [
            degree
            for bar in row["segments"]
            if bar["role"] == "water"
            for degree in range(round(bar["from"] + 0.44), round(bar["to"] - 0.44) + 1)
        ]
        for row in chart["rows"]
    }
    assert withheld["ASHPB, R290"] == list(range(mild + 1, up)) and withheld["ASHPB, R32"] == frosted


# ---------------------------------------------------------------------------
# The dry outdoor coil, degree by degree
# ---------------------------------------------------------------------------


#: The table of reduced-duty verdicts: its caption and the paragraph before it, and the verdict each row names.
VERDICT_CAPTION = ".. list-table:: Reduced-duty charging of the {} kW units with the {w} coil, by outdoor temperature"
VERDICT_INTRO = (
    "The table gives the verdict of each whole degree from {} to {} °C outdoor for {w} {} kW units with the {w} coil "
    "(frost and defrost on, as by default); temperatures outside that range are not covered."
)
VERDICT_ROWS = {
    "qualifies": ("qualifies", None),
    'withheld, ``"condensing_temperature"``': ("withheld", "condensing_temperature"),
    'withheld, ``"condensing_temp_above_max"``': ("withheld", "condensing_temp_above_max"),
    'withheld, ``"discharge_temperature"``': ("withheld", "discharge_temperature"),
    'withheld, ``"discharge_temp_above_max"``': ("withheld", "discharge_temp_above_max"),
    'withheld, ``"pressure_ratio"``': ("withheld", "pressure_ratio"),
    'withheld, ``"outdoor_coil"``': ("withheld", "outdoor_coil"),
    'no run (``"discharge_temp_above_max"``)': ("no run", "discharge_temp_above_max"),
    'no run (``"pr_above_max"``)': ("no run", "pr_above_max"),
}
#: The units of the table's columns, in their order.
VERDICT_UNITS = (R290_CHARGE, R32_CHARGE)


def _verdict_table(page: str) -> tuple[dict, list[dict], list[int]]:
    """The rows, the unit of each column (checked against the caption, the paragraph and the header), the range."""
    capacity, coil = _read(page, VERDICT_CAPTION)
    rows = _table(
        page, f"Reduced-duty charging of the {capacity} kW units with the {coil} coil, by outdoor temperature"
    )
    lo, hi, count, intro_capacity, intro_coil = _read(page, VERDICT_INTRO)
    assert (intro_capacity, intro_coil) == (capacity, coil)
    assert list(rows) == ["Verdict", *VERDICT_ROWS], list(rows)  # the header, then the verdicts in their order
    assert COUNTS[count] == len(rows["Verdict"]) == len(VERDICT_UNITS)
    units = []
    for header, unit in zip(rows["Verdict"], VERDICT_UNITS, strict=True):
        ref, lower, upper = _cell(header, "{w}, set points {}–{} °C")
        _is_unit(unit, ref, capacity, lower, upper, coil)
        units.append(unit | dict(condensing_limit_control="reduce_duty"))
    return rows, units, list(range(_whole(lo), _whole(hi) + 1))


def _whole(cell: str) -> int:
    """A whole degree as the page writes it; ``2.9`` is refused, not truncated."""
    figure = _value(cell)
    assert figure == round(figure), cell
    return round(figure)


def _degrees(cell: str) -> list[list[int]]:
    """The runs of whole degrees of a cell such as ``6 to 45 °C, −12 to −1 °C`` or ``2 °C``; ``none`` has no runs."""
    if cell == "none":
        return []
    runs = []
    for part in cell.removesuffix(" °C").split(" °C, "):
        ends = [_whole(x) for x in part.split(" to ")]
        assert len(ends) in (1, 2) and ends == sorted(ends), cell
        runs.append(list(range(ends[0], ends[-1] + 1)))
    return runs


def _verdict_run(model, T0: float):
    """Three 60 s steps from just below the envelope stop."""
    return model.analyze_dynamic(180.0, 60.0, condensing_tank_cutout(model) - 0.1, np.zeros(3), np.full(3, T0))


def _verdict(model, T0: float, df=None) -> tuple[str, str | None]:
    """What the outdoor state does to the charge, from the three steps of :func:`_verdict_run`."""
    df = _verdict_run(model, T0) if df is None else df
    withheld = set(df["reduced_duty_withheld"].dropna())
    failures = set(df["failure_reason"].dropna()) - {"none"}
    if df["reduced_duty_fraction [-]"].sum() > 0.0:
        assert not withheld and not failures, T0
        return ("qualifies", None)
    if withheld:
        # A step that runs to the stop and is withheld, then off for the same reason above it (R32 at -7 degC).
        assert len(withheld) == 1 and failures <= withheld, T0
        return ("withheld", withheld.pop())
    assert len(failures) == 1 and df["Q_ref_tank [W]"].sum() == 0.0 and df["reduced_duty_withheld"].isna().all(), T0
    return ("no run", failures.pop())


def test_the_verdict_table_covers_each_degree_of_its_range_once(page: str) -> None:
    rows, units, covered = _verdict_table(page)
    for column, unit in enumerate(units):
        degrees = [T for label in VERDICT_ROWS for run in _degrees(rows[label][column]) for T in run]
        assert sorted(degrees) == covered, unit["ref"]


@pytest.mark.parametrize("label", list(VERDICT_ROWS))
@pytest.mark.parametrize("column", range(2))
def test_what_withholds_reduced_duty_charging_by_outdoor_temperature(page: str, column: int, label: str) -> None:
    """Each run of degrees of a cell, at both its ends."""
    rows, units, _ = _verdict_table(page)
    model = _boiler(**units[column])
    assert model.defrost is not None  # frost and defrost on, as by default
    for run in _degrees(rows[label][column]):
        for T0 in {run[0], run[-1]}:
            assert _verdict(model, float(T0)) == VERDICT_ROWS[label], (units[column]["ref"], T0)


FROST_WITHHOLDS = (
    "Between {} and {} °C it is the frost correction that withholds the {w} unit: the condensing limit binds the "
    "frost-free cycle, and with ``defrost=False`` it qualifies at every whole degree from {} to {} °C."
)
DISCHARGE_WITHHOLDS = (
    "The {w} unit qualifies at every whole degree from {} °C up, with the frost correction or without "
    "(``defrost=False``), and at none below: with the suction dry at its set superheat, its discharge limit holds the "
    "cycle below the nameplate duty from {} to {} °C, and no duty runs against it from {} to {} °C "
    '(``"discharge_temp_above_max"``).'
)


def _of(rows: dict, column: int, *labels: str) -> list[int]:
    return [T for label in labels for run in _degrees(rows[label][column]) for T in run]


def test_the_warm_withheld_degrees_of_r290_are_the_frost_correction(page: str) -> None:
    rows, units, _ = _verdict_table(page)
    lo, hi, ref, frost_free_lo, frost_free_hi = _read(page, FROST_WITHHOLDS)
    column = [unit["ref"] for unit in units].index(ref)
    warm = _of(rows, column, 'withheld, ``"condensing_temperature"``')
    assert (min(warm), max(warm)) == (_whole(lo), _whole(hi))
    # The frost-free range is a real range and covers every degree the frost correction withholds.
    frost_free = range(_whole(frost_free_lo), _whole(frost_free_hi) + 1)
    assert len(frost_free) > 1 and set(warm) <= set(frost_free)
    model = _boiler(**units[column], defrost=False)
    for T0 in frost_free:
        df = _verdict_run(model, float(T0))
        assert _verdict(model, float(T0), df) == ("qualifies", None), T0
        # The frost-free cycle charges on the condensing limit.
        on = df[df["reduced_duty_fraction [-]"] > 0.0]
        assert set(on["capacity_binding"]) == {"condensing_temperature"}, T0


def test_the_discharge_limit_withholds_the_r32_unit_in_cold_air(page: str) -> None:
    rows, units, _ = _verdict_table(page)
    ref, warmest, held_lo, held_hi, refused_lo, refused_hi = _read(page, DISCHARGE_WITHHOLDS)
    column = [unit["ref"] for unit in units].index(ref)
    assert min(_of(rows, column, "qualifies")) == _whole(warmest)
    held = _of(rows, column, 'withheld, ``"discharge_temperature"``')
    assert (min(held), max(held)) == (_whole(held_lo), _whole(held_hi))
    refused = _of(rows, column, 'no run (``"discharge_temp_above_max"``)', 'withheld, ``"discharge_temp_above_max"``')
    assert (min(refused), max(refused)) == (_whole(refused_lo), _whole(refused_hi))
    # The coldest degree that qualifies is the same without the frost correction.
    model = _boiler(**units[column], defrost=False)
    assert _verdict(model, float(_whole(warmest))) == ("qualifies", None)
    assert _verdict(model, float(_whole(warmest) - 1))[0] == "withheld"


def test_the_side_of_the_stop_decides_the_limit_where_the_chart_and_the_table_differ(page: str) -> None:
    name, degree = _where_the_sides_differ(page)
    (unit,) = [unit for unit in _verdict_table(page)[1] if f"ASHPB, {unit['ref']}, dry coil" == name]
    model = _boiler(**unit)
    stop = condensing_tank_cutout(model)
    below, above = (
        model.analyze_dynamic(60.0, 60.0, stop + offset, np.zeros(1), np.full(1, float(degree)))
        for offset in (-0.1, 0.5)
    )
    assert below["failure_reason"].tolist() == ["discharge_temp_above_max"]
    assert above["reduced_duty_withheld"].tolist() == ["pr_above_max"]


def test_where_no_cycle_runs_the_tank_side_of_the_stop_decides_the_label(page: str) -> None:
    """Below the stop the rows carry the failure only; above it the standing call is withheld for that failure."""
    rows, units, _ = _verdict_table(page)
    reason = _read(
        page,
        "Colder still, no cycle runs at the envelope stop. A tank just below the stop then has rows with "
        '``failure_reason == "{w}"`` and no ``reduced_duty_withheld``; a tank above it, where the compressor stays '
        'off while the call stands, has ``reduced_duty_withheld == "{w}"``.',
    )
    assert reason[0] == reason[1] == VERDICT_ROWS['no run (``"pr_above_max"``)'][1]
    for column, unit in enumerate(units):
        T0 = float(_degrees(rows['no run (``"pr_above_max"``)'][column])[0][-1])  # the warmest degree with no run
        model = _boiler(**unit)
        assert _verdict(model, T0) == ("no run", reason[0]), (unit["ref"], T0)
        cutout = condensing_tank_cutout(model)
        df = model.analyze_dynamic(180.0, 60.0, cutout + 0.5, np.zeros(3), np.full(3, T0))
        assert df["Q_ref_tank [W]"].sum() == 0.0, (unit["ref"], T0)
        assert set(df["reduced_duty_withheld"].dropna()) == {reason[1]}, (unit["ref"], T0)
