"""The ASHPB theory page and the failure-reason page quote the default boilers: these tests keep the figures the model's.

``docs/source/concepts/models/ashpb.rst`` quotes, from bare or nearly bare
``AirSourceHeatPumpBoiler`` models: the charge on the condensing limit and
what withholds it, the least floor delivery and the turned-down coil just
above it, the discharge limit at a large lift, the discharge control at the
A-7/W55 and A-15/W55 rating rows, and the tank heat exchanger.
``docs/source/results/failure-reasons.rst`` quotes the same
discharge cases and the speed-ceiling point of an 8 kW boiler. Each figure is
read off the page and compared with what the model returns
(:mod:`tests._docs_figures`), and so is the machine and the condition a
sentence names: its refrigerant, capacity, set points, coil, outdoor air and
step.
"""

from __future__ import annotations

import inspect
import re
import warnings
from pathlib import Path

import numpy as np
import pytest

import tmhp
import tmhp.compressor_envelope as envelope
import tmhp.hx_fan
from tests._docs_figures import NUMBER
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import table as _table
from tests._docs_figures import value as _value
from tmhp.compressor_envelope import (
    CONDENSING_LIMIT_CONTROLS,
    X_SUCTION_MIN,
    X_SUCTION_MIN_DEFAULT,
    condensing_tank_cutout,
    condensing_tank_reach,
)
from tmhp.constants import c_w
from tmhp.hx_fan import SINGLE_ZONE_VAV_COEFFICIENTS
from tmhp.standard_conditions import AIR_TO_WATER

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"
#: The unit of the reduced-duty section: its figures are those of the dry outdoor coil.
R32_CHARGE = dict(
    ref="R32", hp_capacity=15000.0, T_tank_w_lower_bound=60.0, T_tank_w_upper_bound=62.0, outdoor_wet_coil=False
)
R290_CHARGE = dict(
    ref="R290", hp_capacity=15000.0, T_tank_w_lower_bound=70.0, T_tank_w_upper_bound=72.0, outdoor_wet_coil=False
)
#: The coil a page names, and the count it writes as a word.
COILS = {"dry": False, "wet": True}
COUNTS = {"one": 1, "two": 2, "three": 3, "four": 4}

#: A figure that is not the tail of a longer one, and a whole word (a refrigerant, a coil, a name).
FIGURE = r"(?<![\d.,−-])" + NUMBER
WORD = r"(?<![\w-])([A-Za-z][\w-]*)(?![\w-])"


def _pattern(template: str) -> str:
    parts = re.split(r"(\{w?\})", _flat(template))
    return "".join(FIGURE if part == "{}" else WORD if part == "{w}" else re.escape(part) for part in parts)


def _read(text: str, template: str) -> list[str]:
    """The figures at the ``{}`` and the words at the ``{w}`` of ``template``, which ``text`` has exactly once."""
    found = re.findall(_pattern(template), _flat(text))
    assert len(found) == 1, f"on the page {len(found)} times, not once: {template!r}"
    return [found[0]] if isinstance(found[0], str) else list(found[0])


def _cell(cell: str, template: str) -> list[str]:
    """The figures and words of a table cell that is ``template`` and nothing else."""
    match = re.fullmatch(_pattern(template), _flat(cell).strip())
    assert match, f"{cell!r} is not {template!r}"
    return list(match.groups())


def _is_unit(unit: dict, ref: str, capacity: str, lower: str | None = None, upper: str | None = None, coil=None):
    """The machine a sentence names, as the page writes it, is ``unit``."""
    quoted = dict(ref=ref, hp_capacity=1000.0 * _value(capacity))
    if lower is not None:
        quoted |= dict(T_tank_w_lower_bound=_value(lower), T_tank_w_upper_bound=_value(upper))
    if coil is not None:
        quoted["outdoor_wet_coil"] = COILS[coil]
    assert quoted == {key: unit[key] for key in quoted}, (quoted, unit)


def _default(model) -> dict:
    return dict(ref=model.ref, hp_capacity=model.hp_capacity)


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _boiler(**kwargs) -> tmhp.AirSourceHeatPumpBoiler:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return tmhp.AirSourceHeatPumpBoiler(**kwargs)


def _boiler_warned(**kwargs) -> tuple[tmhp.AirSourceHeatPumpBoiler, bool]:
    """The boiler, and whether its constructor warned of an operating limit (a capped band)."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        model = tmhp.AirSourceHeatPumpBoiler(**kwargs)
    return model, any(issubclass(w.category, tmhp.OperatingLimitWarning) for w in caught)


@pytest.fixture(scope="module")
def page() -> str:
    return (DOCS / "concepts" / "models" / "ashpb.rst").read_text()


@pytest.fixture(scope="module")
def reasons_page() -> str:
    return (DOCS / "results" / "failure-reasons.rst").read_text()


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


# ---------------------------------------------------------------------------
# Charging past the cut-out at reduced duty
# ---------------------------------------------------------------------------

#: The section's coil, the hour table's unit and condition, and the step of its runs.
SECTION_COIL = "(The figures of this section are those of the {w} outdoor coil, ``outdoor_wet_coil={w}``."
HOUR = (
    "A row of such a run has ``reduced_duty_fraction [-]`` (the part of the step run on the limit), and a step that "
    'ran there reports ``capacity_clamped == "{w}"`` and ``capacity_binding == "{w}"``, as the steady solve does. '
    "{w}, {} kW, set points {}–{} °C, {} °C outdoor, one hour from {} °C without a draw:"
)
#: The labels of the hour table's rows, in their order; the third gives the step.
HOUR_ROWS = (
    "``condensing_limit_control``",
    "thermostat band",
    "highest tank temperature of the hour (where the charge ends; {} s steps)",
    "tank at the end of the hour (the tank cools after the charge)",
    "compressor run time",
    "heat / electricity",
)
#: How the thermostat band row says whether the band was capped.
BANDS = {"capped, warning": True, "as asked": False}


def test_the_section_is_that_of_the_dry_coil(page: str) -> None:
    coil, flag = _read(page, SECTION_COIL)
    assert flag == str(COILS[coil])
    assert COILS[coil] == R32_CHARGE["outdoor_wet_coil"] == R290_CHARGE["outdoor_wet_coil"]


def test_the_hour_of_the_two_options(page: str) -> None:
    clamped, binding, ref, capacity, lower, upper, T0, T_start = _read(page, HOUR)
    _is_unit(R32_CHARGE, ref, capacity, lower, upper)
    rows = _table(page, "as the steady solve does.")
    labels = list(rows)
    (dt,) = _cell(labels[2], HOUR_ROWS[2])
    assert labels == [HOUR_ROWS[0], HOUR_ROWS[1], labels[2], *HOUR_ROWS[3:]], labels
    header, band, highest, end, run_time, energy = rows.values()
    controls = [_cell(cell, '``"{w}"``')[0] for cell in header]
    assert sorted(controls) == sorted(CONDENSING_LIMIT_CONTROLS), controls  # each option once
    runs = {}
    for column, control in enumerate(controls):
        model, warned = _boiler_warned(**R32_CHARGE, condensing_limit_control=control)
        quoted_band = re.fullmatch(FIGURE + "–" + FIGURE + r" °C \((capped, warning|as asked)\)", band[column])
        assert quoted_band, band[column]
        band_lo, band_hi, note = quoted_band.groups()
        _quotes(band_lo, model.T_tank_w_lower_bound, f"ashpb.rst, lower set point, {control}")
        _quotes(band_hi, model.T_tank_w_upper_bound, f"ashpb.rst, upper set point, {control}")
        capped = (model.T_tank_w_lower_bound, model.T_tank_w_upper_bound) != (_value(lower), _value(upper))
        assert BANDS[note] == capped == warned, (control, note)
        run = runs[control] = _hour(model, _value(dt), _value(T_start), _value(T0))
        (T_max,) = _cell(highest[column], "{} °C")
        (T_end,) = _cell(end[column], "{} °C")
        _quotes(T_max, run["T_max"], f"ashpb.rst, highest tank temperature, {control}")
        _quotes(T_end, run["T_end"], f"ashpb.rst, tank at the end of the hour, {control}")
        assert run["T_end"] < run["T_max"], control  # the tank cools after the charge
        # A run with time on the limit says how much; a run without it says nothing of the limit.
        on_the_limit = run.get("limit_s", 0.0) > 0.0
        seconds, *on_limit = _cell(run_time[column], "{} s ({} s on the limit)" if on_the_limit else "{} s")
        _quotes(seconds, run["run_s"], f"ashpb.rst, compressor run time, {control}")
        if on_limit:
            _quotes(on_limit[0], run["limit_s"], f"ashpb.rst, run time on the limit, {control}")
        heat, electricity, cop = _cell(energy[column], "{} / {} kWh (COP {})")
        _quotes(heat, run["heat_kWh"], f"ashpb.rst, heat of the hour, {control}")
        _quotes(electricity, run["electricity_kWh"], f"ashpb.rst, electricity of the hour, {control}")
        _quotes(cop, run["heat_kWh"] / run["electricity_kWh"], f"ashpb.rst, COP of the hour, {control}")
    reduced = runs["reduce_duty"]
    assert reduced["limit_s"] > 0.0
    # The steps that ran on the limit are labelled as the steady solve labels a tank past the cut-out.
    assert reduced["on_limit"] == {(clamped, binding)}
    model = _boiler(**R32_CHARGE, condensing_limit_control="reduce_duty")
    past = 0.5 * (condensing_tank_cutout(model) + model.T_tank_w_upper_bound)
    steady = model.analyze_steady(T_tank_w=past, T0=_value(T0), Q_ref_tank=model.hp_capacity)
    assert (steady["capacity_clamped"], steady["capacity_binding"]) == (clamped, binding)


STRETCH = (
    "The smallest continuous duty depends on the outdoor air: warmer air gives the compressor denser suction gas, so "
    "more duty at its lowest speed, and the limit is met at a colder tank ({} °C at {} °C outdoor, {} °C at {} °C for "
    "the machine above)."
)
WET_STRETCH = (
    "With the default {w} coil (:ref:`ashpb-wet-outdoor-coil`) at {} % outdoor humidity the stretch ends {} / {} / {} "
    "K lower: {} / {} / {} °C at {} / {} / {} °C outdoor.)"
)

CONTROL_ENDS = "on the limit ({} / {} / {} °C at {} / {} / {} °C outdoor) or at the set point."


def _stop_and_floor(model, T0: float) -> tuple[float, float]:
    """The tank temperature a charge on the limit ends at [°C] and the smallest duty there [W], as a step finds them."""
    model._frost_terms_cache = None  # those of another outdoor state
    model.analyze_dynamic(60.0, 60.0, condensing_tank_cutout(model) - 0.1, np.zeros(1), np.full(1, T0))
    _, floor, reason = model._charge_stretch_cache
    assert reason is None, T0
    m, q_defrost = (1.0, 0.0) if model._frost_terms_cache is None else model._frost_terms_cache[1]
    return condensing_tank_reach(model) - (floor + q_defrost) / (m * model.K_tank_hx), floor


def test_where_the_stretch_ends_by_outdoor_temperature(page: str) -> None:
    """Dry coil: 63.30 degC at 7 degC, 62.28 degC at 35 degC; the wet coil ends it lower at -7 / 15 / 35 degC.

    On a frosting coil the stop is that of the line with frost, as a step finds it.
    """
    stretch = _read(page, STRETCH)
    coil, humidity, *figures = _read(page, WET_STRETCH)
    # Each outdoor temperature once, with its figures, in the page's order.
    dry_cases = list(zip(stretch[1::2], stretch[0::2], strict=True))  # (outdoor, end of the stretch)
    wet_cases = list(zip(figures[6:], figures[:3], figures[3:6], strict=True))  # (outdoor, how much lower, end)
    *control_ends, a, b, c = _read(page, CONTROL_ENDS)
    control_cases = list(zip((a, b, c), control_ends, strict=True))  # (outdoor, end) of the dry coil
    for cases in (dry_cases, wet_cases, control_cases):
        outdoor = [_value(case[0]) for case in cases]
        assert len(set(outdoor)) == len(outdoor), outdoor
    assert _boiler().outdoor_wet_coil == COILS[coil]  # the default
    ends, floors = {}, {}
    for wet in (False, True):
        model = _boiler(**{**R32_CHARGE, "outdoor_wet_coil": wet}, condensing_limit_control="reduce_duty")
        assert _value(humidity) / 100.0 == model.defrost.RH_out  # the humidity the floor is solved at
        for T0 in {_value(case[0]) for case in [*dry_cases, *wet_cases, *control_cases]}:
            ends[wet, T0], floors[wet, T0] = _stop_and_floor(model, T0)
    for T0, end in [*dry_cases, *control_cases]:
        _quotes(end, ends[False, _value(T0)], f"ashpb.rst, end of the stretch at {T0} degC")
    # Warmer air: more duty at the lowest speed, and the limit met at a colder tank.
    (cold, _), (warm, _) = sorted(dry_cases, key=lambda case: _value(case[0]))
    assert floors[False, _value(warm)] > floors[False, _value(cold)]
    assert ends[False, _value(warm)] < ends[False, _value(cold)]
    for T0, lower_by, end in wet_cases:
        _quotes(lower_by, ends[False, _value(T0)] - ends[True, _value(T0)], f"ashpb.rst, wet coil lower at {T0} degC")
        _quotes(end, ends[True, _value(T0)], f"ashpb.rst, wet coil end of the stretch at {T0} degC")


ONE_START = (
    "A tank that is above the stop of its step (warmer air has lowered the stop, or the run starts there) cools to it "
    "first and is held from then on, as one start (the {w} unit with set points of {}–{} °C, capped with a warning "
    "to {}–{} °C at the rating point's {} °C outdoor air, from {} °C at {} °C outdoor, with a draw of {} L/min of {} "
    "°C mixed water, ``dV_mix_w_out`` 1e-5 m³/s: the stop is {} °C, and the run has one start with {} s, {} s and {} "
    "s steps; without the draw the tank cools only to "
    "{} °C in an hour and the compressor does not start)"
)


def _one_start(page: str) -> dict:
    """The case of the page, checked against the unit it names: the capped band, the start, the steps."""
    ref, asked_lo, asked_hi, lo, hi, reference, start, T0, draw_lpm, T_mix, stop, *steps, without = _read(
        page, ONE_START
    )
    assert ref == R32_CHARGE["ref"]
    kwargs = R32_CHARGE | dict(
        T_tank_w_lower_bound=_value(asked_lo),
        T_tank_w_upper_bound=_value(asked_hi),
        condensing_limit_control="reduce_duty",
    )
    model, warned = _boiler_warned(**kwargs)
    assert warned and model.T_tank_w_setpoints_requested == (_value(asked_lo), _value(asked_hi))
    _quotes(lo, model.T_tank_w_lower_bound, "ashpb.rst, one start, capped lower set point")
    _quotes(hi, model.T_tank_w_upper_bound, "ashpb.rst, one start, capped upper set point")
    assert _value(reference) == model.charge_limit_reference_C
    assert [_value(step) for step in steps] == [60.0, 600.0, 3600.0]
    # The tank starts below the lower set point, so the thermostat calls, and above the stop of its step.
    assert _value(stop) < _value(start) < model.T_tank_w_lower_bound
    draw = _value(draw_lpm) / 60000.0  # L/min to m3/s
    assert draw == pytest.approx(1e-5, rel=1e-12)
    assert _value(T_mix) == model.T_mix_w_out
    return dict(kwargs=kwargs, start=_value(start), T0=_value(T0), draw=draw, stop=stop, steps=steps, without=without)


def _hour_of_steps(kwargs: dict, T_start: float, T0: float, draw: float, dt: float) -> tuple[int, float]:
    """Starts and the last tank temperature of one hour of ``step`` calls."""
    model = _boiler(**kwargs)
    state, starts = model.make_initial_state(T_start), 0
    mains, surroundings = model.T_sup_w, model.T_sur_K - 273.15  # the defaults
    for i in range(_whole_steps(dt)):
        inputs = dict(n=i, current_time_s=i * dt, T0=T0, dV_mix_w_out=draw, T_sup_w=mains, T_sur=surroundings)
        state, row = model.step(state, inputs, dt)
        starts += row["hp_starts [-]"]
    return starts, row["T_tank_w [°C]"]


@pytest.mark.parametrize("step", range(3))
def test_the_tank_that_cools_to_the_stop_starts_once_with_the_draw(page: str, step: int) -> None:
    case = _one_start(page)
    dt = _value(case["steps"][step])
    starts, T_end = _hour_of_steps(case["kwargs"], case["start"], case["T0"], case["draw"], dt)
    assert starts == 1, dt
    _quotes(case["stop"], T_end, f"ashpb.rst, the stop the tank is held at, {dt:g} s steps")


def test_without_the_draw_the_tank_does_not_reach_the_stop(page: str) -> None:
    case = _one_start(page)
    starts, T_end = _hour_of_steps(case["kwargs"], case["start"], case["T0"], 0.0, _value(case["steps"][1]))
    assert starts == 0
    _quotes(case["without"], T_end, "ashpb.rst, the tank without the draw")
    assert T_end > _value(case["stop"])


#: The table of reduced-duty verdicts: its caption and the paragraph before it, and the verdict each row names.
VERDICT_CAPTION = ".. list-table:: Reduced-duty charging of the {} kW units with the {w} coil, by outdoor temperature"
VERDICT_INTRO = (
    "The table gives the verdict of each whole degree from {} to {} °C outdoor for {w} {} kW units with the {w} coil "
    "(frost and defrost on, as by default); temperatures outside that range are not covered."
)
VERDICT_ROWS = {
    "qualifies": ("qualifies", None),
    'withheld, ``"condensing_temperature"``': ("withheld", "condensing_temperature"),
    'withheld, ``"compressor"``': ("withheld", "compressor"),
    'withheld, ``"pressure_ratio"``': ("withheld", "pressure_ratio"),
    'withheld, ``"outdoor_coil"``': ("withheld", "outdoor_coil"),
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
    """The runs of whole degrees of a cell such as ``6 to 45 °C, −12 to −1 °C`` or ``2 °C``."""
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
        assert len(withheld) == 1 and not failures, T0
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
    "Between {} and {} °C it is the frost correction that withholds it: the condensing limit binds the frost-free "
    "cycle, and with ``defrost=False`` both units qualify at every whole degree from {} to {} °C."
)


def test_the_warm_withheld_degrees_are_the_frost_correction(page: str) -> None:
    rows, units, _ = _verdict_table(page)
    lo, hi, frost_free_lo, frost_free_hi = (_whole(x) for x in _read(page, FROST_WITHHOLDS))
    warm = [
        T
        for label in ('withheld, ``"condensing_temperature"``', 'withheld, ``"compressor"``')
        for column in range(2)
        for run in _degrees(rows[label][column])
        for T in run
    ]
    assert (min(warm), max(warm)) == (lo, hi)
    # The frost-free range is a real range and covers every degree the frost correction withholds.
    assert frost_free_lo < frost_free_hi and set(warm) <= set(range(frost_free_lo, frost_free_hi + 1))
    for unit in units:
        model = _boiler(**unit, defrost=False)
        for T0 in range(frost_free_lo, frost_free_hi + 1):
            df = _verdict_run(model, float(T0))
            assert _verdict(model, float(T0), df) == ("qualifies", None), (unit["ref"], T0)
            # The frost-free cycle charges on the condensing limit.
            on = df[df["reduced_duty_fraction [-]"] > 0.0]
            assert set(on["capacity_binding"]) == {"condensing_temperature"}, (unit["ref"], T0)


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


LOWER_LIMITS = (
    'A low discharge-temperature limit withholds the charging too (``"{w}"``), and so does the compressor\'s speed '
    'ceiling where that is lower than the default {} rev/s (the {w} unit with ``rps_max={}``: ``"{w}"`` from {} to '
    "{} °C)."
)


def test_a_lower_speed_ceiling_withholds_with_the_compressor(page: str) -> None:
    _, units, _ = _verdict_table(page)
    _, default_rps, ref, rps, label, lo, hi = _read(page, LOWER_LIMITS)
    (unit,) = [unit for unit in units if unit["ref"] == ref]
    assert _boiler(**unit).rps_max == _value(default_rps) > _value(rps)  # the default, and a lower ceiling
    model = _boiler(**unit, rps_max=_value(rps))
    assert model.rps_max == _value(rps)
    lo, hi = _whole(lo), _whole(hi)
    assert _verdict(model, float(lo)) == _verdict(model, float(hi)) == ("withheld", label)
    assert _verdict(model, float(lo - 1))[1] != label and _verdict(model, float(hi + 1)) == ("qualifies", None)


def test_a_low_discharge_limit_withholds_the_charging(page: str) -> None:
    """The R32 unit qualifies at -10 degC (the table) but not with a discharge limit of 120 degC."""
    label, *_ = _read(page, LOWER_LIMITS)
    rows, units, _ = _verdict_table(page)
    (unit,) = [unit for unit in units if unit["ref"] == "R32"]
    qualifies = [T for run in _degrees(rows["qualifies"][units.index(unit)]) for T in run]
    assert -10 in qualifies
    assert _verdict(_boiler(**unit, T_dis_max=120.0), -10.0) == ("withheld", label)


WITHHELD_HOUR = (
    "°C). {w}, {} kW, {} °C outdoor, set points {}–{} °C, one hour from {} °C: {} °C, {} kWh of heat and {} kWh of "
    'electricity with {} s, {} s and {} s steps alike, the rows of ``"stop"`` with ``reduced_duty_withheld == "{w}"`` '
    "(:ref:`Charging at the condensing limit <reduced-duty-charging>` has the rule, the table of source states and "
    "the other cases)."
)


@pytest.mark.parametrize("step", range(3))
def test_the_withheld_hour_of_the_r32_unit_at_minus_15(page: str, step: int) -> None:
    ref, capacity, T0, lower, upper, start, T_max, heat, electricity, *steps, withheld = _read(page, WITHHELD_HOUR)
    _is_unit(R32_CHARGE, ref, capacity, lower, upper)
    assert [_value(dt) for dt in steps] == [60.0, 600.0, 3600.0]
    dt = _value(steps[step])
    model = _boiler(**R32_CHARGE, condensing_limit_control="reduce_duty")
    run = _hour(model, dt, _value(start), _value(T0))
    assert run["withheld"] == {withheld} and run["limit_s"] == 0.0
    # The rows of "stop": the charge ends at the envelope stop.
    _quotes(T_max, condensing_tank_cutout(model), "ashpb.rst, withheld hour, the envelope stop")
    _quotes(T_max, run["T_max"], f"ashpb.rst, withheld hour, highest tank, {dt} s")
    _quotes(heat, run["heat_kWh"], f"ashpb.rst, withheld hour, heat, {dt} s")
    _quotes(electricity, run["electricity_kWh"], f"ashpb.rst, withheld hour, electricity, {dt} s")


BREAK = (
    "breaks the charge. The {} kW {w} unit with the {w} coil and set points of {}–{} °C, one hour from {} °C, reaches "
    "{} °C "
    'with {} kWh at {} °C but stops at {} °C with {} kWh at {} °C (``reduced_duty_withheld == "{w}"``).'
)


def test_the_break_of_the_r290_charge_between_minus_12_and_minus_13(page: str) -> None:
    capacity, ref, coil, lower, upper, start, *figures, withheld = _read(page, BREAK)
    _is_unit(R290_CHARGE, ref, capacity, lower, upper, coil)
    for (T_cell, heat_cell, T0_cell), reasons in ((figures[0:3], set()), (figures[3:6], {withheld})):
        model = _boiler(**R290_CHARGE, condensing_limit_control="reduce_duty")
        run = _hour(model, 60.0, _value(start), _value(T0_cell))
        assert run["withheld"] == reasons, T0_cell
        _quotes(T_cell, run["T_max"], f"ashpb.rst, R290 hour at {T0_cell} degC, highest tank")
        _quotes(heat_cell, run["heat_kWh"], f"ashpb.rst, R290 hour at {T0_cell} degC, heat")


# ---------------------------------------------------------------------------
# Steady state below the minimum capacity
# ---------------------------------------------------------------------------


def test_just_above_the_least_floor_delivery_the_coil_is_turned_down(page: str) -> None:
    capacity, ref, T0, RH, tank, floor, low, low_cop, low_flow, high_cop, high, high_flow = _read(
        page,
        "The default {} kW unit ({w}) at {} °C outdoor air and {} % relative humidity against a {} °C tank: the "
        "least floor delivery is {} kW, and {} kW runs at a COP of {} with the outdoor fan at {} m³/s, against {} at "
        "{} kW with the fan at {} m³/s.",
    )
    model = _boiler()
    _is_unit(_default(model), ref, capacity)
    conditions = dict(T_tank_w=_value(tank), T0=_value(T0), RH_out=_value(RH) / 100.0)
    off = model.analyze_steady(Q_ref_tank=1000.0, **conditions)
    assert off["failure_reason"] == "compressor_min_speed"
    _quotes(floor, off["Q_min [W]"] / 1000.0, "ashpb.rst, least floor delivery")
    assert low != high
    rows = {}
    for cell in (low, high):
        row = model.analyze_steady(Q_ref_tank=1000.0 * _value(cell), **conditions)
        assert row["failure_reason"] == "none" and row["capacity_clamped"] is None, cell
        rows[cell] = row
    # The smaller request runs on the speed floor with the coil turned down, at a lower COP.
    assert rows[low]["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_min, abs=1e-6)
    assert rows[low]["dV_ou_a [m3/s]"] < rows[high]["dV_ou_a [m3/s]"]
    _quotes(low_cop, rows[low]["cop_sys [-]"], "ashpb.rst, COP just above the floor")
    _quotes(low_flow, rows[low]["dV_ou_a [m3/s]"], "ashpb.rst, outdoor airflow just above the floor")
    _quotes(high_cop, rows[high]["cop_sys [-]"], "ashpb.rst, COP of the larger request")
    _quotes(high_flow, rows[high]["dV_ou_a [m3/s]"], "ashpb.rst, outdoor airflow of the larger request")


#: The ASHPB page's case of the discharge limit at a large lift, and where no duty runs.
LOW_END = (
    "The default {} kW unit with {w} against a {} °C tank at {} °C outdoors runs down to about {} kW ({} rev/s, "
    "suction quality {} at the {} °C limit) and no further; the pressure-ratio ceiling caps it at about {} kW. A request "
    'refused from below has no operating point and is off with ``failure_reason == "{w}"``; no larger duty is run in '
    "its place."
)
NO_DUTY = (
    "Where the limits that refuse the duty from above (the pressure ratio, the outdoor coil, the condensing "
    "temperature, the discharge temperature itself at a larger lift) meet the one from below, no duty runs, and each "
    "request is off with the reason of the limit that refused it. "
    'The same unit at {} °C: requests of {} and {} kW are off with ``"discharge_temp_above_max"``, and requests '
    'from {} kW with ``"pr_above_max"``; at {} °C every request from {} to {} kW is off with ``"pr_above_max"``.'
)
#: The failure-reason page: the W55 rows of a default boiler, then the same boiler at a large lift.
FRS_W55 = (
    "With the default maps the default {} kW {w} boiler runs at pressure ratios {} and {} in the A−7/W55 and "
    "A−15/W55 rows of ``operating_range()`` (the EN 14511 water boundary: water entering at {} °C and leaving at {} °C "
    "at the nameplate duty), and without the control (``T_dis_max=None``) it discharges at {} and {} °C there; the "
    "control holds {} °C with a suction quality of {} and {}."
)
FRS_LOW_END = (
    "with a suction quality of {} and {}. At low speed the efficiency falls and the discharge runs hotter: the same "
    "boiler against a {} °C tank at {} °C holds the limit at suction quality {} down to about {} kW ({} rev/s) and "
    "not below, and the pressure ratio caps it at about {} kW. At {} °C no duty runs: requests of {} and {} kW are "
    "refused for the discharge temperature and those from {} kW for the pressure ratio."
)
#: The requests tried where no duty runs [W].
COLD_REQUESTS = (500.0, 1000.0, 1500.0, 2000.0, 3000.0, 4500.0, 6000.0)


@pytest.fixture(scope="module")
def low_end(page: str) -> dict:
    """The unit, tank and outdoor air of the ASHPB page's case: where the discharge limit refuses from below."""
    capacity, ref, tank, T0, *figures = _read(page, LOW_END)
    no_duty = _read(page, NO_DUTY)
    meet, cold = no_duty[0], no_duty[4]  # the outdoor air of each case
    assert _value(meet) != _value(cold) != _value(T0)
    model = _boiler(ref=ref)
    _is_unit(_default(model), ref, capacity)
    conditions = dict(T_tank_w=_value(tank), T0=_value(T0))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        below, above = 1500.0, 1800.0
        assert not model.analyze_steady(Q_ref_tank=below, **conditions)["hp_is_on"]
        assert model.analyze_steady(Q_ref_tank=above, **conditions)["hp_is_on"]
        while above - below > 2.0:
            middle = 0.5 * (below + above)
            if model.analyze_steady(Q_ref_tank=middle, **conditions)["hp_is_on"]:
                above = middle
            else:
                below = middle
        refused = model.analyze_steady(Q_ref_tank=below, **conditions)
        least = model.analyze_steady(Q_ref_tank=above, **conditions)
        top = model.analyze_steady(Q_ref_tank=6000.0, **conditions)
        colder = {
            _value(outdoor): {
                q: model.analyze_steady(Q_ref_tank=q, T_tank_w=_value(tank), T0=_value(outdoor))["failure_reason"]
                for q in COLD_REQUESTS
            }
            for outdoor in (meet, cold)
        }
    return dict(
        model=model, conditions=conditions, refused=refused, least=least, top=top, colder=colder, figures=figures
    )


def test_the_discharge_limit_refuses_from_below_at_a_large_lift(page: str, reasons_page: str, low_end: dict) -> None:
    model, refused, least, top = (low_end[k] for k in ("model", "refused", "least", "top"))
    q_least, q_rps, x, T_dis, q_top, reason = low_end["figures"]
    # Refused from below: off, with no larger duty run in its place.
    assert refused["failure_reason"] == reason and not refused["hp_is_on"] and refused["Q_ref_tank [W]"] == 0.0
    assert least["failure_reason"] == "none" and least["discharge_control"]
    rps = least["cmp_rpm [rpm]"] / 60.0
    assert model.rps_min < rps  # refused before the speed floor is reached
    assert top["capacity_clamped"] == "max" and top["capacity_binding"] == "pressure_ratio"
    # The failure-reason page: the same boiler as its W55 rows, at the same tank and outdoor air.
    frs_capacity, frs_ref, *_ = _read(reasons_page, FRS_W55)
    _is_unit(_default(model), frs_ref, frs_capacity)
    _, _, tank_frs, T0_frs, x_frs, q_least_frs, q_rps_frs, q_top_frs, *_ = _read(reasons_page, FRS_LOW_END)
    assert dict(T_tank_w=_value(tank_frs), T0=_value(T0_frs)) == low_end["conditions"]
    for where, (q_cell, rps_cell, x_cell, top_cell) in {
        "ashpb.rst": (q_least, q_rps, x, q_top),
        "failure-reasons.rst": (q_least_frs, q_rps_frs, x_frs, q_top_frs),
    }.items():
        _quotes(q_cell, least["Q_ref_tank [W]"] / 1000.0, f"{where}, least duty at the large lift")
        _quotes(rps_cell, rps, f"{where}, speed of the least duty at the large lift")
        _quotes(x_cell, least["x_ref_cmp_in [-]"], f"{where}, suction quality of the least duty at the large lift")
        _quotes(top_cell, top["Q_ref_tank [W]"] / 1000.0, f"{where}, pressure-ratio ceiling at the large lift")
    _quotes(T_dis, least["T_ref_cmp_out [°C]"], "ashpb.rst, discharge of the least duty")
    assert _value(T_dis) == model.T_dis_max


def test_where_no_duty_runs_each_request_names_its_own_limit(page: str, reasons_page: str, low_end: dict) -> None:
    T_meet, small_a, small_b, larger, T_cold, cold_lo, cold_hi = _read(page, NO_DUTY)
    T_meet_frs, small_a_frs, small_b_frs, larger_frs = _read(reasons_page, FRS_LOW_END)[8:]
    assert [T_meet, small_a, small_b, larger] == [T_meet_frs, small_a_frs, small_b_frs, larger_frs]
    meet, cold = low_end["colder"][_value(T_meet)], low_end["colder"][_value(T_cold)]
    # Exactly the two small requests are refused for the discharge, every larger one for the pressure ratio.
    assert set(meet.values()) == {"discharge_temp_above_max", "pr_above_max"}, meet
    discharge = sorted(q for q, reason in meet.items() if reason == "discharge_temp_above_max")
    pressure = sorted(q for q, reason in meet.items() if reason == "pr_above_max")
    assert discharge == [1000.0 * _value(small_a), 1000.0 * _value(small_b)], meet
    assert pressure[0] == 1000.0 * _value(larger) and discharge[-1] < pressure[0], meet
    assert set(cold.values()) == {"pr_above_max"}
    assert min(cold) == 1000.0 * _value(cold_lo) and max(cold) == 1000.0 * _value(cold_hi)


ASHPB_W55 = (
    "With {w} the default {} kW unit runs at pressure ratios {} and {} in the A−7/W55 and A−15/W55 rows of "
    "``operating_range()`` (the EN 14511 water boundary: water entering at {} °C and leaving at {} °C at the nameplate "
    "duty), and without the control (``T_dis_max=None``) it discharges at {} and {} °C there. The "
    "discharge-temperature control holds ``T_dis_max`` ({} °C) by lowering the suction superheat and then letting "
    "the suction go wet down to ``x_suction_min`` (by default {} for every refrigerant): at those two rows with a "
    "suction quality of {} and {}."
)


def test_the_discharge_control_at_the_w55_rating_rows(page: str, reasons_page: str) -> None:
    ref, capacity, *ashpb = _read(page, ASHPB_W55)
    frs_capacity, frs_ref, *reasons = _read(reasons_page, FRS_W55)
    model = _boiler(ref=ref)
    free = _boiler(ref=ref, T_dis_max=None)
    _is_unit(_default(model), ref, capacity)
    _is_unit(_default(model), frs_ref, frs_capacity)
    conditions = [c for c in AIR_TO_WATER if c.name in ("A-7/W55", "A-15/W55")]
    table = model.operating_range(conditions)
    assert list(table["condition"]) == ["A-7/W55", "A-15/W55"]
    controlled, uncontrolled = [], []
    for _, row in table.iterrows():
        assert row["runs"] and row["meets_request"]
        assert row["Q_delivered [W]"] == pytest.approx(model.hp_capacity, rel=1e-9)
        controlled.append(model.analyze_steady(**row["inputs"]))
        uncontrolled.append(free.analyze_steady(**row["inputs"]))
    assert all(
        r["discharge_control"] and r["T_ref_cmp_out [°C]"] == pytest.approx(model.T_dis_max, abs=0.01)
        for r in controlled
    )
    # ashpb.rst: ratios, water, uncontrolled discharge, T_dis_max, x_suction_min, qualities.
    # failure-reasons.rst: ratios, water, uncontrolled discharge, the temperature held, qualities.
    for where, figures, held, x in (
        ("ashpb.rst", ashpb[:6], ashpb[6], ashpb[8:]),
        ("failure-reasons.rst", reasons[:6], reasons[6], reasons[7:]),
    ):
        for i, (_, row) in enumerate(table.iterrows()):
            condition = row["condition"]
            _quotes(figures[i], controlled[i]["pr_cmp [-]"], f"{where}, pressure ratio of {condition}")
            _quotes(figures[4 + i], uncontrolled[i]["T_ref_cmp_out [°C]"], f"{where}, uncontrolled, {condition}")
            _quotes(x[i], controlled[i]["x_ref_cmp_in [-]"], f"{where}, suction quality, {condition}")
            assert (_value(figures[2]), _value(figures[3])) == (row["T_tank_w [°C]"], row["T_load_side [°C]"])
        assert _value(held) == model.T_dis_max, where
    # The lowest suction quality is the same default for every refrigerant.
    assert _value(ashpb[7]) == model.x_suction_min == X_SUCTION_MIN_DEFAULT
    assert set(X_SUCTION_MIN.values()) == {X_SUCTION_MIN_DEFAULT}


# ---------------------------------------------------------------------------
# Source and sink side
# ---------------------------------------------------------------------------


#: The fan paragraph, sentence by sentence: the curve, the coil's UA, and the rated fan power.
FAN = (
    "Fan electrical power follows the single-zone VAV part-load curve of PNNL-26917 (PRM Reference Manual, Table {}): "
    "a {w} in the ratio of the airflow to the rated airflow, with an electrical floor of {} % of the rated fan power. "
    "The coil's ``UA`` follows the airflow (``UA_ou_rated · (dV_ou_a / dV_fan_a_ref) ** n_ou``, ``n_ou`` {}), and its "
    "ε follows from that ``UA`` and the heat capacity rate of the airflow the operating-point search chooses. The "
    "rated fan power ``E_fan_rated`` is the rated flow times ``dP_fan_rated`` over ``eta_fan_rated`` ({} Pa and {}), "
    "or a catalogue fan power given as ``E_fan_rated`` itself (the two ways together are refused). At the rated flow "
    "the default curve draws {} of it."
)
#: The degree of a polynomial as the page names it.
DEGREES = {"quadratic": 2, "cubic": 3, "quartic": 4}


def test_the_outdoor_fan_curve_and_coil(page: str) -> None:
    model = _boiler()
    assert model.vsd_coeffs == SINGLE_ZONE_VAV_COEFFICIENTS
    source_table, shape, floor, exponent, pressure, efficiency, at_rated = _read(page, FAN)
    # The coefficients' source as hx_fan gives it, and the curve's degree (c1 + c2 x + ... + c5 x**4).
    assert f"PNNL-26917, PRM Reference Manual, Eq. (11) / Table {source_table}" in _flat(inspect.getsource(tmhp.hx_fan))
    terms = [SINGLE_ZONE_VAV_COEFFICIENTS[f"c{i}"] for i in range(1, 6)]
    assert max(i for i, c in enumerate(terms) if c != 0.0) == DEGREES[shape]
    assert _value(floor) / 100.0 == SINGLE_ZONE_VAV_COEFFICIENTS["power_min_ratio"]
    assert _value(exponent) == model.n_ou
    assert (_value(pressure), _value(efficiency)) == (model.dP_fan_rated, model.eta_fan_rated)
    assert model.E_fan_rated == pytest.approx(model.dV_fan_a_rated * model.dP_fan_rated / model.eta_fan_rated)
    # "At the rated flow the default curve draws 0.998 of it": the model's fan at its rated flow.
    drawn = tmhp.hx_fan.calc_fan_power_from_dV_fan(model.dV_fan_a_rated, model.fan_params, model.vsd_coeffs)
    _quotes(at_rated, drawn / model.E_fan_rated, "fan power at the rated flow over E_fan_rated")
    assert drawn != model.E_fan_rated and _value(at_rated) < 1.0
    # "the two ways together are refused"
    with pytest.raises(ValueError):
        tmhp.AirSourceHeatPumpBoiler(E_fan_rated=100.0, dP_fan_rated=model.dP_fan_rated)


#: The tank heat-exchanger table whole: its header, and each row's argument, default and rule.
TANK_HX = (
    "* - Argument - Default - Rule "
    "* - ``m_dot_w_rated`` - ``hp_capacity / (c_w · dT_w_rated)``, ``dT_w_rated`` {} K - Circulation flow through the "
    "plate [kg/s], ``c_w`` {} J/(kg·K): {} kg/s for the {} kW default. ``analyze_steady(..., m_dot_w=...)`` solves one "
    "call at another flow. ``0`` selects a coil without circulating water, working against the tank temperature, "
    "whose ``UA_tank_hx`` you give. "
    "* - ``UA_tank_hx`` - Leaving-end approach {} K [W/K] - Plate condenser at the rated circulation flow: the "
    "conductance that reproduces the approach of the plate condensers of air-to-water units "
    "(:doc:`/validation/defaults`), {} W/K for the {} kW default. "
    "* - ``K_tank_hx`` (property) - ``C_w (1 − exp(−UA_tank_hx / C_w))``, ``C_w = m_dot_w_rated · c_w`` - Heat the "
    "plate carries per kelvin of condensing temperature above the entering tank water [W/K]; ``UA_tank_hx`` itself "
    "without circulating water. {} W/K for the {} kW default, so its nameplate duty condenses {} K above the tank "
    "water."
)


def test_the_tank_heat_exchanger(page: str) -> None:
    model = _boiler()
    rise, specific_heat, flow, flow_capacity, approach, ua, ua_capacity, k_hx, k_capacity, lift = _read(page, TANK_HX)
    for capacity in (flow_capacity, ua_capacity, k_capacity):
        assert 1000.0 * _value(capacity) == model.hp_capacity, capacity
    assert _value(specific_heat) == c_w
    assert _value(rise) == model.dT_w_rated
    assert model.m_dot_w_rated == pytest.approx(model.hp_capacity / (c_w * model.dT_w_rated))
    _quotes(flow, model.m_dot_w_rated, "ashpb.rst, rated circulation flow")
    _quotes(approach, model.hp_capacity / model.K_tank_hx - model.dT_w_rated, "ashpb.rst, leaving-end approach")
    _quotes(ua, model.UA_tank_hx, "ashpb.rst, UA_tank_hx")
    capacity_rate = model.m_dot_w_rated * c_w
    assert model.K_tank_hx == pytest.approx(capacity_rate * (1.0 - np.exp(-model.UA_tank_hx / capacity_rate)))
    _quotes(k_hx, model.K_tank_hx, "ashpb.rst, K_tank_hx")
    _quotes(lift, model.hp_capacity / model.K_tank_hx, "ashpb.rst, nameplate approach to the tank water")
    # Without circulating water the plate carries UA_tank_hx itself.
    assert _boiler(m_dot_w_rated=0.0, UA_tank_hx=2000.0).K_tank_hx == 2000.0
    # Where nothing frosts the cycle condenses the delivered heat.
    rated = model.analyze_steady(T_tank_w=45.0, T0=7.0, Q_ref_tank=8000.0)
    assert rated["T_tank_w [°C]"] == 45.0
    assert rated["Q_ref_tank_frost_free [W]"] == pytest.approx(8000.0, rel=1e-9)
    assert rated["dT_ref_tank [K]"] == pytest.approx(8000.0 / model.K_tank_hx, rel=1e-6)
    # No circulation pump: the input is the compressor and the outdoor fan.
    assert rated["E_tot [W]"] == pytest.approx(rated["E_cmp [W]"] + rated["E_ou_fan [W]"], rel=1e-12)


#: The approach to the tank water: what it is, and the default unit's example at two flows.
TANK_APPROACH = (
    "``T_tank_w`` is the temperature of the water entering the plate; the refrigerant condenses above it by "
    "``dT_ref_tank [K]``, the heat the cycle condenses over the plate's conductance at the call's circulation flow. "
    "That heat is the frost-free cycle's, ``Q_ref_tank_frost_free [W]``, which is ``Q_ref_tank`` where nothing "
    "frosts; the conductance is ``K_tank_hx`` at ``m_dot_w_rated`` and is recomputed for a call that gives "
    "``m_dot_w``. The default unit delivering {} kW to a {} °C tank at {} °C and {} % outdoor air condenses {} W, {} "
    "K above the tank water over {} W/K ({} kW alone would give {} K); with ``m_dot_w={}`` kg/s it condenses {} W "
    "over {} W/K, {} K above."
)


def test_the_tank_approach_is_the_frost_free_heat_over_the_conductance_of_the_call(page: str) -> None:
    (request, tank, T0, RH, heat, approach, k_hx, request_again, alone, flow, slow_heat, slow_k, slow_approach) = _read(
        page, TANK_APPROACH
    )
    assert request_again == request
    model = _boiler()
    point = dict(T_tank_w=_value(tank), T0=_value(T0), Q_ref_tank=1000.0 * _value(request), RH_out=_value(RH) / 100.0)
    rated = model.analyze_steady(**point)
    slow = model.analyze_steady(**point, m_dot_w=_value(flow))
    for row in (rated, slow):
        assert row["failure_reason"] == "none" and row["Q_ref_tank [W]"] == pytest.approx(point["Q_ref_tank"])
    # The rated flow: the frost-free heat over K_tank_hx, not the delivered heat.
    assert rated["Q_ref_tank_frost_free [W]"] > rated["Q_ref_tank [W]"]
    assert rated["dT_ref_tank [K]"] == pytest.approx(rated["Q_ref_tank_frost_free [W]"] / model.K_tank_hx, rel=1e-9)
    _quotes(heat, rated["Q_ref_tank_frost_free [W]"], "ashpb.rst, frost-free heat at the rated flow")
    _quotes(k_hx, model.K_tank_hx, "ashpb.rst, conductance at the rated flow")
    _quotes(approach, rated["dT_ref_tank [K]"], "ashpb.rst, approach at the rated flow")
    _quotes(alone, point["Q_ref_tank"] / model.K_tank_hx, "ashpb.rst, the delivered heat over K_tank_hx")
    # Another flow: the conductance of that flow.
    capacity_rate = _value(flow) * c_w
    k_slow = capacity_rate * (1.0 - np.exp(-model.UA_tank_hx / capacity_rate))
    assert slow["C_w_tank [W/K]"] == pytest.approx(capacity_rate)
    assert slow["dT_ref_tank [K]"] == pytest.approx(slow["Q_ref_tank_frost_free [W]"] / k_slow, rel=1e-9)
    _quotes(slow_heat, slow["Q_ref_tank_frost_free [W]"], "ashpb.rst, frost-free heat at the other flow")
    _quotes(slow_k, k_slow, "ashpb.rst, conductance at the other flow")
    _quotes(slow_approach, slow["dT_ref_tank [K]"], "ashpb.rst, approach at the other flow")


# ---------------------------------------------------------------------------
# failure-reasons.rst: the point at the speed ceiling
# ---------------------------------------------------------------------------

SPEED_CEILING = (
    "An {} kW ASHPB with {w} against a {} °C tank at {} °C outdoor air. It delivers {} W at ``rps_max`` ({} rev/s) for "
    'a request of {}, {} or {} kW alike, with ``capacity_binding == "{w}"``.'
)
REFUSED_FIRST = (
    '``"{w}"``: the point runs at the speed ceiling ``rps_max``. In the case above the {} kW request was first refused '
    'by the pressure-ratio ceiling, and the row still reports ``"{w}"``.'
)


def test_every_request_above_the_speed_ceiling_point_reports_the_compressor(
    reasons_page: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    capacity, ref, tank, T0, delivered, rps, *requests, binding = _read(reasons_page, SPEED_CEILING)
    item, refused_first, reported = _read(reasons_page, REFUSED_FIRST)
    requests = [1000.0 * _value(cell) for cell in requests]
    assert len(set(requests)) == 3 and item == reported == binding  # the list item is the value reported
    model = _boiler(hp_capacity=1000.0 * _value(capacity), ref=ref)
    assert _value(rps) == model.rps_max
    first_refusal = {}
    reduction = envelope.duty_reduction_binding

    def spy(result, bindings=None):
        first_refusal.setdefault(request, result.get("failure_reason"))
        return reduction(result, bindings)

    monkeypatch.setattr(envelope, "duty_reduction_binding", spy)
    for request in requests:
        row = model.analyze_steady(T_tank_w=_value(tank), T0=_value(T0), Q_ref_tank=request)
        assert row["capacity_clamped"] == "max" and row["capacity_binding"] == binding, request
        _quotes(delivered, row["Q_ref_tank [W]"], f"failure-reasons.rst, delivered at {request} W")
        assert row["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_max)
    # The one request the page names was first refused by the pressure-ratio ceiling; the others were not refused.
    refused = 1000.0 * _value(refused_first)
    assert first_refusal == {q: "pr_above_max" if q == refused else "none" for q in requests}
