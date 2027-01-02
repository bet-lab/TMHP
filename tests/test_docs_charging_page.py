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
from tests.test_docs_limits_operating_page import _air_table, _cells, _end_of_the_stretch, unfolded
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
        "failures": set(df["failure_reason"].dropna()) - {"none"},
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
    coldest = charge_path.OUTDOOR_C[0]
    assert rows[coldest][1] == pytest.approx(rows[coldest][0], abs=1e-2) and rows[coldest][2] is None
    assert rows[7][1] == pytest.approx(charge_path.BOILER["T_tank_w_upper_bound"], abs=0.01)
    # A charge that the limit ends is at the smallest duty there; one the plain stop ends, at the nameplate.
    ends = {tuple(s["when"]): s["y"][0] for s in _figure("charge-path")["series"] if s["name"] == "End of the charge"}
    for place, T0 in enumerate(charge_path.OUTDOOR_C):
        if T0 > 0:  # without frost
            assert ends[place, 0] == pytest.approx(_value(nameplate), abs=0.01), T0
        if T0 in (0, 15, 35):
            assert ends[place, 1] == pytest.approx(rows[T0][2], abs=0.01), T0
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
    asked = charge_path.BOILER
    band = ("T_tank_w_lower_bound", "T_tank_w_upper_bound")
    assert example["boiler"].ref == asked["ref"]
    assert [getattr(example["boiler"], name) for name in band] == [asked[name] for name in band]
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
    ends = {}
    for label, (duty, wet, dry) in rows.items():
        (T0,) = _cell(label, "{} °C")
        for coil, cell in ((True, wet), (False, dry)):
            model = _boiler(ref="R32", outdoor_wet_coil=coil, condensing_limit_control="reduce_duty")
            end, floor = _stop_and_floor(model, _value(T0))
            _quotes(_cell(cell, "{} °C")[0], end, f"charging limit at {T0} degC, wet={coil}")
            if coil:
                _quotes(_cell(duty, "{} kW")[0], floor / 1000.0, f"smallest duty at {T0} degC")
                ends[_value(T0)] = (floor, end)
    highest, colder, limit = _read(
        page,
        "The charging limit of this unit is highest at {} °C outdoor. In warmer air the lowest speed sets it: the suction "
        "gas is denser, so the compressor has more duty at that speed, and the limit is met at a colder tank. In air "
        "colder than {} °C the discharge gas reaches its limit of {} °C first, above the lowest speed, and the colder the "
        "air, the colder the tank at which it does.",
    )
    top = _value(highest)
    assert highest == colder and min(ends) < top < max(ends)
    found = {T0: _end_of_the_stretch(T0) for T0 in {*ends, top - 1.0, top + 1.0}}
    assert max(found, key=lambda T0: found[T0]["end"]) == top
    for T0, state in found.items():
        rps, model = state["cycle"]["cmp_rpm [rpm]"] / 60.0, state["model"]
        assert _value(limit) == model.T_dis_max
        discharge = state["cycle"]["T_ref_cmp_out [°C]"]
        if top <= T0:
            assert rps == pytest.approx(model.rps_min, abs=1e-3) and discharge < model.T_dis_max, T0
        else:
            assert rps > model.rps_min + 0.1 and model.T_dis_max - 0.1 < discharge <= model.T_dis_max + 0.01, T0
    # Warmer air: more duty at the lowest speed, and the limit met at a colder tank. Colder air: a colder tank too.
    warm = [found[T0] for T0 in sorted(found) if top <= T0]
    cold = [found[T0]["end"] for T0 in sorted(found) if top >= T0]
    assert [state["duty"] for state in warm] == sorted(state["duty"] for state in warm)
    assert [state["end"] for state in warm] == sorted((state["end"] for state in warm), reverse=True)
    assert cold == sorted(cold)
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


def test_the_hold_below_the_upper_set_point_in_cool_air(page: str) -> None:
    """An upper set point kept from the reference air, in air where the charge ends below it: on and off in one call."""
    upper, T0, end, share, dt = _read(
        page,
        "With an upper set point of {} °C the unit of the table does so in air of {} °C, because the charge ends at {} °C: "
        "without a draw the compressor then runs for {} % of each {} s step, and the call for heat stands.",
    )
    model, warned = _boiler_warned(
        ref="R32", T_tank_w_lower_bound=60.0, T_tank_w_upper_bound=_value(upper), condensing_limit_control="reduce_duty"
    )
    assert not warned and model.T_tank_w_upper_bound == _value(upper)
    steps = 4 * _whole_steps(_value(dt))
    run = model.analyze_dynamic(steps * _value(dt), _value(dt), 50.0, np.zeros(steps), np.full(steps, _value(T0)))
    hold = run.iloc[steps // 4 :]  # the tank is at the end of the charge within the first hour
    _quotes(end, float(run["T_tank_w [°C]"].max()), "the end of the charge")
    assert float(hold["T_tank_w [°C]"].max() - hold["T_tank_w [°C]"].min()) < 0.005
    assert set(hold["hp_stop_reason"]) == {"condensing_limit"} and run["hp_starts [-]"].sum() == 1
    for fraction in (hold["runtime_fraction [-]"].min(), hold["runtime_fraction [-]"].max()):
        _quotes(share, 100.0 * fraction, "share of each step")


def test_a_cold_hour_breaks_the_r290_charge(page: str) -> None:
    capacity, ref, lower, upper, start, warm_end, warm, cold, cold_end = _read(
        page,
        "The default {} kW {w} unit with set points of {} and {} °C, one hour from {} °C, takes the tank to {} °C at {} "
        "°C outdoor. At {} °C it stops at {} °C, because the pressure ratio then holds the compressor.",
    )
    for T0, end, reasons in ((warm, warm_end, set()), (cold, cold_end, {"pressure_ratio"})):
        model = _boiler(
            T_tank_w_lower_bound=_value(lower),
            T_tank_w_upper_bound=_value(upper),
            condensing_limit_control="reduce_duty",
        )
        assert (model.ref, model.hp_capacity) == (ref, 1000.0 * _value(capacity))
        run = _hour(model, 60.0, _value(start), _value(T0))
        assert run["withheld"] == reasons, T0
        _quotes(end, run["T_max"], f"R290 hour at {T0} degC")


R32_COLD = (
    "**With R32 a cold spell takes the tank below the lower set point.** The set points stay at {} and {} °C, but from {} to "
    "{} °C outdoor the charge ends at {} °C, and in colder air the discharge limit stops it at a colder tank: at {} °C at "
    "{} °C and at {} °C at {} °C, in {} s steps from {} °C. At {} °C the unit does not start."
)


def test_the_r32_charge_in_cold_air(page: str) -> None:
    """At both ends of the range, and on the degree beyond them: warmer the charge goes on, colder it ends sooner."""
    lower, upper, coldest, warmest, end, end_a, T0_a, end_b, T0_b, dt, start, no_start = _read(page, R32_COLD)
    model = _boiler(ref="R32")
    _quotes(lower, model.T_tank_w_lower_bound, "lower set point of the R32 unit")
    _quotes(upper, model.T_tank_w_upper_bound, "upper set point of the R32 unit")
    cut_out = condensing_tank_cutout(model)
    assert model.T_tank_w_lower_bound > cut_out

    def hour(T0: float) -> dict:
        return _hour(_boiler(ref="R32"), _value(dt), _value(start), T0)

    for T0 in (_value(coldest), _value(warmest)):
        run = hour(T0)
        _quotes(end, run["T_max"], f"R32 hour at {T0:g} degC")
        assert run["T_max"] == pytest.approx(cut_out, abs=0.005) and run["withheld"], T0
    assert hour(_value(warmest) + 1.0)["T_max"] > cut_out + 2.0
    assert _value(T0_a) == _value(coldest) - 1.0
    for ends, T0 in ((end_a, T0_a), (end_b, T0_b)):
        run = hour(_value(T0))
        _quotes(ends, run["T_max"], f"R32 hour at {T0} degC")
        assert run["failures"] == {"discharge_temp_above_max"} and not run["withheld"], T0
    run = hour(_value(no_start))
    assert run["run_s"] == 0.0 == run["heat_kWh"] and run["failures"] == {"discharge_temp_above_max"}


def test_the_r32_charge_in_cold_air_with_the_dry_coil(page: str) -> None:
    """The hour of the charge at the edges of the table that three steps at the stop give."""
    rows, units, _ = _verdict_table(page)
    ((held, unit),) = [
        (cell, unit)
        for cell, unit in zip(rows['withheld, ``"discharge_temperature"``'], units, strict=True)
        if cell != "none"
    ]
    assert unit["ref"] == "R32"
    ((coldest, *_, warmest),) = _degrees(held)
    model = _boiler(**unit)
    cut_out = condensing_tank_cutout(model)
    for T0 in (coldest, warmest):
        run = _hour(_boiler(**unit), 60.0, 50.0, float(T0))
        assert run["T_max"] == pytest.approx(cut_out, abs=0.005) and run["withheld"] == {"discharge_temperature"}, T0
    assert _hour(_boiler(**unit), 60.0, 50.0, warmest + 1.0)["T_max"] > cut_out + 2.0
    # A degree colder the tank still gets to the stop, but the compressor cannot hold it there; the next ends sooner.
    for T0 in (coldest - 1.0, coldest - 2.0):
        colder = _hour(_boiler(**unit), 60.0, 50.0, T0)
        assert colder["failures"] == {"discharge_temp_above_max"}, T0
        assert (colder["T_max"] > cut_out - 0.005) == (coldest - 1.0 == T0) and colder["T_end"] < cut_out - 0.2, T0
    assert colder["T_max"] < cut_out - 0.5


def test_the_electricity_of_one_long_step(page: str) -> None:
    """Charges from 50 degC that run on the limit, in one step of an hour against 60 s steps."""
    start, long, least, most, short, more, hot, more_cold, cold, lower, upper = _read(
        page,
        "In the four charges from {} °C measured below, {} s steps give {} to {} % less electricity than {} s steps. "
        "The difference is larger with the dry coil in hot and in cold air: {} % for the R32 unit at {} °C outdoor and {} "
        "% at {} °C, with set points of {} and {} °C.",
    )
    r32 = dict(ref="R32", T_tank_w_lower_bound=60.0, T_tank_w_upper_bound=62.0, outdoor_wet_coil=False)
    r290 = dict(T_tank_w_lower_bound=70.0, T_tank_w_upper_bound=72.0)
    cases = [
        (tmhp.AirSourceHeatPumpBoiler, r32, 15.0),
        (tmhp.AirSourceHeatPumpBoiler, r290, 0.0),
        (tmhp.GroundSourceHeatPumpBoiler, r290, 7.0),
        (tmhp.WaterSourceHeatPumpBoiler, r290, 7.0),
        *(
            (
                tmhp.AirSourceHeatPumpBoiler,
                r32 | dict(T_tank_w_lower_bound=_value(lower), T_tank_w_upper_bound=_value(upper)),
                _value(outdoor),
            )
            for outdoor in (hot, cold)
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
    *four, in_hot_air, in_cold_air = less
    _quotes(least, min(four), "smallest difference")
    _quotes(most, max(four), "largest difference")
    assert min(in_hot_air, in_cold_air) > max(four)
    _quotes(more, in_hot_air, "difference in hot air")
    _quotes(more_cold, in_cold_air, "difference in cold air")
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


def test_the_chart_says_what_the_per_degree_tables_say(page: str) -> None:
    drawn: dict[str, dict[int, str | None]] = {}
    for name, low, high, reason in _figure("charge-verdicts")["table"]["rows"]:
        drawn.setdefault(name, {}).update(dict.fromkeys(range(low, high + 1), None if reason == "applied" else reason))
    _, _, _, verdicts, _ = _air_table(page)
    tables = {f"ASHPB, {ref}": verdicts[ref] for ref in ("R290", "R32")}
    # The dry coil's table charges from below the cut-out: where no cycle gets there it has the ``failure_reason``, the
    # chart, from above the cut-out, what withholds the charging. At the ends of its bars the model says the same.
    rows, _, _ = _verdict_table(page)
    not_reached: dict[str, set[int]] = {}
    for column, ref in enumerate(("R290", "R32")):
        dry_coil: dict[str | None, list[tuple[int, int]]] = {}
        for label, (kind, reason) in VERDICT_ROWS.items():
            runs = _degrees(rows[label][column])
            dry_coil.setdefault(reason, []).extend((run[0], run[-1]) for run in runs)
            if kind == "no run":
                not_reached.setdefault(f"ASHPB, {ref}, dry coil", set()).update(*runs)
        tables[f"ASHPB, {ref}, dry coil"] = dry_coil
    _, (_, *sources) = _cells(page, "The 8 kW R290 WSHPB and GSHPB")
    applied = {label.split()[0]: _ranges(qualifies) for label, qualifies, _ in sources}
    for name, degrees in drawn.items():
        for degree, reason in degrees.items():
            if name in tables:
                (found,) = [v for v, ranges in tables[name].items() if any(a <= degree <= b for a, b in ranges)]
                if degree in not_reached.get(name, ()):
                    assert found is not None, (name, degree)
                    if reason != degrees.get(degree - 1) or reason != degrees.get(degree + 1):
                        ask = charge_verdicts.machine(tmhp.AirSourceHeatPumpBoiler, **charge_verdicts.AIR_UNITS[name])
                        assert reason == ask(degree), (name, degree)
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
        "Where another limit acts first, the reduced duty is *withheld*: the charge goes no further than the cut-out, "
        "and where it gets there ``reduced_duty_withheld`` names the reason. At the default outdoor humidity this is so "
        "with the default R290 in outdoor air from {} °C down, and with R32 from {} °C down.",
    )
    applied: dict[str, list[list[int]]] = {}
    for name, low, high, reason in _figure("charge-verdicts")["table"]["rows"]:
        applied.setdefault(name, []).extend([[low, high]] if reason == "applied" else [])
    ((coldest, _),) = applied["ASHPB, R290"]
    assert _whole(cold) == coldest - 1
    ((lowest, _),) = applied["ASHPB, R32"]
    assert _whole(warm) == lowest - 1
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
        "{} °C up with R290 and from {} °C up with R32. With the dry coil it is the same with R290, and R32 charges on "
        "from {} °C up. The WSHPB does from {} °C source water up, the GSHPB at every ground temperature from {} °C. In "
        "colder air or water another limit withholds it.",
    )
    assert _whole(lowest) == min(row[1] for row in rows) and _whole(highest) == max(row[2] for row in rows)
    assert {"six": 6}[count] == len(applied)
    up, up_r32, up_dry, water, ground = map(_whole, said)
    end = _whole(highest)
    assert applied["ASHPB, R290"] == applied["ASHPB, R290, dry coil"] == [(up, end)]
    assert applied["ASHPB, R32"] == [(up_r32, end)] and applied["ASHPB, R32, dry coil"] == [(up_dry, end)]
    assert applied["WSHPB, R290"] == [(water, end)] and applied["GSHPB, R290"] == [(ground, end)]
    assert min(low for name, low, _, _ in rows if name == "GSHPB, R290") == ground
    # The bars: one that applies, up to the warmest degree, and one below it wherever another limit withholds it.
    for row in chart["rows"]:
        roles = [bar["role"] for bar in row["segments"]]
        assert roles == (["ink"] if row["name"] == "GSHPB, R290" else ["context", "ink"]), row["name"]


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
    'withheld, ``"discharge_temperature"``': ("withheld", "discharge_temperature"),
    'withheld, ``"pressure_ratio"``': ("withheld", "pressure_ratio"),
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


WITHHOLDS = (
    "The {w} unit's discharge limit holds the cycle below the nameplate duty from {} to {} °C, and no duty runs against "
    'it from {} to {} °C (``"discharge_temp_above_max"``). The frost correction, which raises the duty of the running '
    "cycle, moves that edge: with ``defrost=False`` the unit qualifies from {} °C up. The pressure-ratio ceiling leaves "
    'the {w} unit less than the nameplate duty from {} to {} °C (``"pressure_ratio"``).'
)


def test_what_the_page_says_withholds_the_charging(page: str) -> None:
    rows, units, _ = _verdict_table(page)
    discharge, *held, refused_lo, refused_hi, frost_free, ratio, ratio_lo, ratio_hi = _read(page, WITHHOLDS)
    column = {unit["ref"]: i for i, unit in enumerate(units)}

    def runs(label: str, ref: str) -> list[int]:
        return [T for run in _degrees(rows[label][column[ref]]) for T in run]

    for label, ref, lo, hi in (
        ('withheld, ``"discharge_temperature"``', discharge, *held),
        ('no run (``"discharge_temp_above_max"``)', discharge, refused_lo, refused_hi),
        ('withheld, ``"pressure_ratio"``', ratio, ratio_lo, ratio_hi),
    ):
        degrees = runs(label, ref)
        assert (min(degrees), max(degrees)) == (_whole(lo), _whole(hi)), label
    model, coldest = _boiler(**units[column[discharge]], defrost=False), _whole(frost_free)
    assert coldest < min(runs("qualifies", discharge))
    for T0 in range(coldest, min(runs("qualifies", discharge)) + 1):
        assert _verdict(model, float(T0)) == ("qualifies", None), T0
    assert _verdict(model, float(coldest - 1))[0] == "withheld"


def test_where_no_cycle_runs_the_tank_side_of_the_stop_decides_the_label(page: str) -> None:
    """Below the stop the rows carry the failure only; above it the standing call is withheld for that failure."""
    rows, units, _ = _verdict_table(page)
    reason = _read(
        page,
        "Colder still, no cycle runs at the envelope stop. A tank just below the stop then has rows with "
        '``failure_reason == "{w}"`` and no ``reduced_duty_withheld``; a tank above it, where the compressor stays '
        'off while the call stands, has ``reduced_duty_withheld == "{w}"``. (For the {w} unit at {} °C it is '
        '``"{w}"``: the check starts at a tank colder than the stop, where that limit refuses the cycle first.)',
    )
    assert reason[0] == reason[1] == VERDICT_ROWS['no run (``"pr_above_max"``)'][1]
    other_ref, other_T0, other_reason = reason[2], float(_whole(reason[3])), reason[4]
    assert other_reason != reason[1]
    met = set()
    for column, unit in enumerate(units):
        # The warmest degree with no run, and the next.
        warmest = float(_degrees(rows['no run (``"pr_above_max"``)'][column])[0][-1])
        model = _boiler(**unit)
        cutout = condensing_tank_cutout(model)
        for T0 in (warmest, warmest - 1.0):
            assert _verdict(model, T0) == ("no run", reason[0]), (unit["ref"], T0)
            df = model.analyze_dynamic(180.0, 60.0, cutout + 0.5, np.zeros(3), np.full(3, T0))
            assert df["Q_ref_tank [W]"].sum() == 0.0, (unit["ref"], T0)
            other = (unit["ref"], T0) == (other_ref, other_T0)
            assert set(df["reduced_duty_withheld"].dropna()) == {other_reason if other else reason[1]}, T0
            if other:
                met.add(T0)
    assert met == {other_T0}


def test_a_check_that_starts_below_the_stop_names_the_limit_it_meets_there(page: str) -> None:
    """The dry-coil R32 unit where no cycle runs at the stop and one runs, held, at the colder tank the check starts at."""
    *degrees, ref, key = _read(
        page,
        "At {} and {} °C the {w} unit's first cycle of the check still runs, held below the nameplate duty, and for a tank "
        'above the stop the key is ``"{w}"``.',
    )
    rows, units, _ = _verdict_table(page)
    (column,) = [i for i, unit in enumerate(units) if unit["ref"] == ref]
    model, (no_run,) = _boiler(**units[column]), _degrees(rows['no run (``"discharge_temp_above_max"``)'][column])
    cutout = condensing_tank_cutout(model)
    named = {}
    for T0 in no_run[-3:]:
        df = model.analyze_dynamic(180.0, 60.0, cutout + 0.5, np.zeros(3), np.full(3, float(T0)))
        assert df["Q_ref_tank [W]"].sum() == 0.0, T0
        (named[T0],) = set(df["reduced_duty_withheld"].dropna())
    assert [T0 for T0, value in named.items() if value == key] == [_whole(T0) for T0 in degrees] == no_run[-2:]
