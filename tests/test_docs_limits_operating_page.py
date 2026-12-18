"""The operating-limits page quotes the default machines and the committed results: keep those figures current.

``docs/source/developer/reference-operating-limits.rst`` gives the ground-loop
reference flows, the speed ceiling's rule with the rated speeds of the
default machines, the tank cut-outs the thermostat band is capped at, and a
few operating points held by the pressure-ratio ceiling or the
discharge-temperature control. Each figure is read off the page here and
compared with what the model (or ``validation/results``) gives: a quoted
figure passes if it is a rounding of the value (:mod:`tests._docs_figures`).
The page also opens with a table of every ``capacity_binding`` value, which
must list exactly the values of :data:`tmhp.operating_limits.LIMITS`, and
with what the request, the delivered heat and the binding mean on the rows
that differ: a sensible-basis request, the discharge limit without the
suction control, and an off row at the speed floor. Under reduced-duty
charging it lists measured withheld cases and tables the verdict per whole
degree of the source; those runs are repeated here (the tables at the degrees
on both sides of each edge), with what qualifying adds over ``"stop"``.
"""

from __future__ import annotations

import contextlib
import functools
import inspect
import io
import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import tmhp
from tests._docs_figures import NUMBER, value
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import sentence as _sentence
from tests._docs_figures import table as _table
from tmhp.compressor_efficiency import InvalidCompressorEfficiency, check_efficiencies
from tmhp.compressor_envelope import (
    BINDING_PRESSURE_RATIO,
    RPS_MAX_ABSOLUTE,
    condensing_tank_cutout,
    default_rps_max,
)
from tmhp.dynamic_context import DUTY_MATCH_RTOL
from tmhp.operating_limits import LIMITS

ROOT = Path(__file__).resolve().parents[1]
PAGE_PATH = ROOT / "docs" / "source" / "developer" / "reference-operating-limits.rst"
RESULTS = ROOT / "validation" / "results"


@pytest.fixture(scope="module")
def page() -> str:
    return PAGE_PATH.read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _build(cls, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return cls(**kwargs)


def _steady(model, **point) -> dict:
    with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("ignore")
        return model.analyze_steady(return_dict=True, **point)


# ---------------------------------------------------------------------------
# Reading capacity_binding
# ---------------------------------------------------------------------------


def test_the_page_opens_with_the_capacity_binding_table(page: str) -> None:
    """The first section is the user-facing one; the developer naming rules follow it."""
    headings = re.findall(r"^(\S.*)\n-{3,}$", page, flags=re.MULTILINE)
    assert headings[:2] == ["Reading ``capacity_binding``", "Developer reference: naming rules"], headings[:3]


def test_the_capacity_binding_table_lists_every_binding(page: str) -> None:
    rows = _table(page, "Reading ``capacity_binding``")
    listed = [label.strip("`").strip('"') for label in rows if label != "``capacity_binding``"]
    expected = [limit.binding for limit in LIMITS if limit.binding is not None]
    assert sorted(listed) == sorted(expected)
    assert len(listed) == len(set(listed))
    # The constructor input that sets each envelope limit is named in its row.
    for binding, name in (
        ("discharge_temperature", "T_dis_max"),
        ("condensing_temperature", "T_cond_max"),
        ("pressure_ratio", "PR_cycle_max"),
        ("compressor", "rps_max"),
    ):
        assert name in " ".join(rows[f'``"{binding}"``']), binding


def _groups(text: str, pattern: str) -> tuple[str, ...]:
    """The groups of ``pattern``, which has to match the (flattened) text exactly once."""
    found = re.findall(pattern, _flat(text))
    assert len(found) == 1, f"{len(found)} matches of {pattern!r}"
    return found[0] if isinstance(found[0], tuple) else (found[0],)


_KEY = r"``([^`]+)``"


def _models_whose_steady_call_takes(parameter: str) -> set[str]:
    """Public model classes whose ``analyze_steady`` has ``parameter``."""
    return {
        name
        for name in tmhp.__all__
        if inspect.isclass(obj := getattr(tmhp, name))
        and hasattr(obj, "analyze_steady")
        and parameter in inspect.signature(obj.analyze_steady).parameters
    }


def _heating_beyond_the_ceiling(model) -> tuple[float, dict]:
    request = -5.0 * model.hp_capacity
    with contextlib.redirect_stdout(io.StringIO()):
        return request, model.analyze_steady(request, 0.0, 20.0)


def test_the_request_and_the_delivered_duty_are_compared_as_the_page_says(page: str) -> None:
    """``Q_max [W]`` is a magnitude and ``Q_request [W]`` signed; a sensible-basis request is room-side heat."""
    clamped, delivered, requested = _groups(
        page,
        rf"A running result with ``capacity_clamped == \"(\w+)\"`` delivered less than it was asked for: {_KEY} "
        rf"is the duty delivered and {_KEY} the duty requested\.",
    )
    magnitude, signed_key, family_a, family_b, compared, signed = _groups(
        page,
        rf"{_KEY} is a magnitude, while {_KEY} keeps the sign of the request, negative for heating in "
        rf"{_KEY} and {_KEY}, so compare {_KEY} with ``abs\(([^`]+)\)``",
    )
    assert magnitude == compared == delivered and signed_key == signed == requested
    # The two families are exactly the models asked with a signed heat request (Q_r_iu).
    assert {family_a, family_b} == _models_whose_steady_call_takes("Q_r_iu") and family_a != family_b
    for family in (family_a, family_b):
        model = _build(getattr(tmhp, family))
        request, row = _heating_beyond_the_ceiling(model)
        assert row["capacity_clamped"] == clamped, family
        assert row[requested] == request < 0.0, family  # the request, signed
        assert 0.0 < row[delivered] < abs(request), family  # the delivered duty, a magnitude
        assert row[delivered] == pytest.approx(row["Q_ref_iu [W]"], rel=1e-9), family
        assert row["Q_unmet [W]"] == pytest.approx(abs(row[requested]) - row[delivered], rel=1e-9), family

    sensible_model, basis, request_key_s, coil, signed_s, room, unmet = _groups(
        page,
        rf"One case differs: an {_KEY} asked with ``request_basis=\"(\w+)\"`` takes {_KEY} as the room's net "
        rf"sensible heat, while {_KEY} stays the refrigerant-side heat of the indoor coil\. Compare "
        rf"``abs\(([^`]+)\)`` with {_KEY}, the net sensible heat the room gave up or received; {_KEY} is the "
        r"shortfall on that basis\.",
    )
    # The model named is the only one that takes a request basis.
    assert _models_whose_steady_call_takes("request_basis") == {sensible_model}
    assert request_key_s == signed_s == requested and coil == delivered
    model = _build(getattr(tmhp, sensible_model))
    for sign, outdoor, indoor in ((1.0, 35.0, 27.0), (-1.0, 0.0, 20.0)):  # cooling and heating
        request = sign * 5.0 * model.hp_capacity
        row = model.analyze_steady(request, outdoor, indoor, request_basis=basis, verbose=False)
        assert row["capacity_clamped"] == clamped and row["request_basis"] == basis
        assert row[requested] == request
        assert row[coil] == pytest.approx(row["Q_ref_iu [W]"], rel=1e-9)  # coil heat ...
        assert abs(row[coil] - row[room]) > 1.0  # ... not what the room received
        assert row[unmet] == pytest.approx(abs(row[requested]) - row[room], rel=1e-9)


def test_the_discharge_limit_with_and_without_the_suction_control(page: str) -> None:
    """With the control on the superheat is spent first; with it off the limit binds at the (capped) set one."""
    start = page.index('* - ``"discharge_temperature"``')
    row_text = page[start : page.index("* - ", start + 1)]
    zero, floor, off_name, superheat, hx_min, lowest = _groups(
        row_text,
        r"With the suction control on \(the default\), the suction superheat is then already at "
        rf"{NUMBER} K and the suction wetted down to {_KEY}; with ``(\w+)=None`` the control is off and the "
        rf"limit is reached at the set superheat {_KEY}, capped at the evaporator approach minus {_KEY} and "
        rf"never below {NUMBER} K\.",
    )
    assert off_name == floor
    assert getattr(_build(tmhp.AirSourceHeatPumpBoiler, ref="R32"), floor) is not None  # on by default

    # Control on, with a floor the point needs to go past: 0 K and the floor.
    on = _build(tmhp.AirSourceHeatPumpBoiler, ref="R32", **{floor: 0.95})
    held = _steady(on, Q_ref_tank=15000.0, T_tank_w=55.0, T0=-15.0)
    assert held["capacity_clamped"] == "max" and held["capacity_binding"] == "discharge_temperature"
    assert held["discharge_control"]
    assert held["dT_ref_superheat [K]"] == pytest.approx(value(zero), abs=1e-9)
    assert held["x_ref_cmp_in [-]"] == pytest.approx(getattr(on, floor), abs=1e-3)

    # Control off: the set superheat; the approach minus dT_hx_min where that
    # is less; the page's floor where that difference is below it.
    cases = (
        ("set", {superheat: 5.0}, 0.0),
        ("capped", {superheat: 10.0}, 0.0),
        ("floor", {hx_min: 10.0}, -5.0),
    )
    for case, settings, outdoor in cases:
        off = _build(tmhp.AirSourceHeatPumpBoiler, ref="R32", **{floor: None, **settings})
        row = _steady(off, Q_ref_tank=15000.0, T_tank_w=55.0, T0=outdoor)
        assert row["capacity_clamped"] == "max" and row["capacity_binding"] == "discharge_temperature", case
        assert not row["discharge_control"] and row["x_ref_cmp_in [-]"] == 1.0, case
        set_value = getattr(off, superheat)
        cap = row["T_ou_a_in [°C]"] - row["T_ref_evap_sat [°C]"] - getattr(off, hx_min)
        actual = row["dT_ref_superheat [K]"]
        assert actual == pytest.approx(max(value(lowest), min(set_value, cap)), abs=1e-9), case
        which = "set" if actual == pytest.approx(set_value) else "floor" if cap < value(lowest) else "capped"
        assert which == case, (case, actual, set_value, cap)


def test_an_off_row_at_the_floor_names_the_limit_that_set_the_least_duty(page: str, r32_boiler) -> None:
    from tmhp.min_capacity import mark_below_min_capacity

    clamped, least, floor_binding, speed, other = _groups(
        page,
        r"carries ``capacity_clamped == \"(\w+)\"``: the least duty the unit delivers is more than the request, "
        rf"and {_KEY} is that least duty\. Its ``capacity_binding`` names the limit that set the least duty: "
        rf"``\"(\w+)\"`` when it is the compressor at {_KEY}, another value of the table, such as ``\"(\w+)\"``, "
        "when that limit held the bottom of the range.",
    )
    point = dict(T_tank_w=60.0, T0=-20.0)
    below = _steady(r32_boiler, Q_ref_tank=1500.0, **point)
    assert below["failure_reason"] == "compressor_min_speed" and not below["hp_is_on"]
    assert below["capacity_clamped"] == clamped and below["capacity_binding"] == floor_binding
    assert below[least] > 1500.0
    # Just above that least duty the unit runs, at the speed floor the page names.
    running = _steady(r32_boiler, Q_ref_tank=1.0001 * below[least], **point)
    assert running["hp_is_on"] and running["failure_reason"] == "none"
    assert running["cmp_rpm [rpm]"] / 60.0 == pytest.approx(getattr(r32_boiler, speed), rel=1e-6)
    # Another limit that held the bottom is carried over.
    assert other != floor_binding and other in {limit.binding for limit in LIMITS}
    assert mark_below_min_capacity({}, 1000.0)["capacity_binding"] == floor_binding
    row = mark_below_min_capacity({}, 1000.0, other)
    assert row["capacity_binding"] == other and row["capacity_clamped"] == clamped


# ---------------------------------------------------------------------------
# Ground loop
# ---------------------------------------------------------------------------


def test_default_ground_reference_flows(page: str) -> None:
    gshp, gshpb = _build(tmhp.GroundSourceHeatPump), _build(tmhp.GroundSourceHeatPumpBoiler)
    gshp_water = _build(tmhp.GroundSourceHeatPump, source_fluid="water")
    gshpb_water = _build(tmhp.GroundSourceHeatPumpBoiler, source_fluid="water")
    assert gshp.source_fluid.name == gshpb.source_fluid.name == "MEG-25%"
    assert 'loop liquid, 25 % ethylene glycol (``source_fluid="MEG-25%"``)' in _flat(page)
    flow, cap, flow_b, cap_b, water, water_b = _sentence(
        page,
        "that is {} L/min for the default {} kW GSHP and {} L/min for the default {} kW GSHPB ({} and {} L/min "
        "with water)",
    )
    _quotes(flow, gshp.ground_flow_ref_lpm, "GSHP reference flow")
    _quotes(cap, gshp.hp_capacity / 1000.0, "GSHP capacity")
    _quotes(flow_b, gshpb.ground_flow_ref_lpm, "GSHPB reference flow")
    _quotes(cap_b, gshpb.hp_capacity / 1000.0, "GSHPB capacity")
    _quotes(water, gshp_water.ground_flow_ref_lpm, "GSHP reference flow with water")
    _quotes(water_b, gshpb_water.ground_flow_ref_lpm, "GSHPB reference flow with water")
    low, high = _sentence(page, "The default ratio interval is {}–{} of that reference.")
    for model in (gshp, gshpb):
        _quotes(low, model.ground_flow_min_lpm / model.ground_flow_ref_lpm, "lowest ratio")
        _quotes(high, model.ground_flow_max_lpm / model.ground_flow_ref_lpm, "highest ratio")


# ---------------------------------------------------------------------------
# Speed ceiling
# ---------------------------------------------------------------------------


def test_speed_ceiling_rule_quotes_the_catalogues_and_the_default_machines(page: str) -> None:
    frames = [pd.read_csv(p) for p in sorted(RESULTS.glob("*.csv")) if p.name != "summary.csv"]
    points = pd.concat(frames, ignore_index=True)
    adopted = points[points.status == "adopted"]
    top = adopted.loc[adopted.n_star.idxmax()]
    ratio, source, sink, rps = _sentence(
        page,
        f"catalogues run at up to {{}} × their rated speed ({top.unit} at {{}} °C outdoor and {{}} °C leaving "
        "water, {} rev/s)",
    )
    _quotes(ratio, top.n_star, "largest speed over rated speed")
    _quotes(source, top.t_source_C, "outdoor temperature")
    _quotes(sink, top.t_sink_C, "leaving water temperature")
    _quotes(rps, top.rps, "speed")

    defaults = [
        _build(cls)
        for cls in (
            tmhp.AirSourceHeatPump,
            tmhp.AirSourceHeatPumpBoiler,
            tmhp.GroundSourceHeatPump,
            tmhp.GroundSourceHeatPumpBoiler,
            tmhp.WaterSourceHeatPumpBoiler,
        )
    ]
    # The rule as the page writes it is default_rps_max's: the floor, the
    # multiplier, and the rated speed above which the multiplier takes over.
    floor, multiplier = _sentence(page, "``None``: ``max({}, {} × rps_rated)``")
    threshold, kept = _sentence(page, "A machine rated above {} rev/s keeps {} × its rated speed")
    assert kept == multiplier
    assert default_rps_max(0.0) == value(floor)
    assert default_rps_max(1000.0) == pytest.approx(1000.0 * value(multiplier))
    assert default_rps_max(value(threshold)) == value(floor)
    assert default_rps_max(value(threshold) + 1e-6) > value(floor)
    # "No default machine is rated that high ... every default machine has rps_max = 120 rev/s."
    assert all(m.rps_rated <= value(threshold) for m in defaults)
    assert all(m.rps_max == default_rps_max(m.rps_rated) == RPS_MAX_ABSOLUTE for m in defaults)
    fastest = max(defaults, key=lambda m: m.rps_rated)
    assert isinstance(fastest, tmhp.GroundSourceHeatPumpBoiler) and fastest.ref == "R290"
    r134a = _build(tmhp.GroundSourceHeatPumpBoiler, ref="R134a")
    r290_rps, r134a_rps = _sentence(page, "at {} rev/s with its default R290 and {} rev/s with R134a")
    _quotes(r290_rps, fastest.rps_rated, "GSHPB rated speed, R290")
    _quotes(r134a_rps, r134a.rps_rated, "GSHPB rated speed, R134a")
    assert r134a.rps_max == RPS_MAX_ABSOLUTE
    assert f"``rps_max`` = {RPS_MAX_ABSOLUTE:g} rev/s" in _flat(page)


# ---------------------------------------------------------------------------
# Thermostat band and the cut-out
# ---------------------------------------------------------------------------


def test_cut_outs_and_the_capped_band(page: str) -> None:
    r410a, r32, r290 = _sentence(
        page, "with the default tank heat exchanger {} °C for R410A, {} °C for R32 and {} °C for R290"
    )
    for cell, ref in ((r410a, "R410A"), (r32, "R32"), (r290, "R290")):
        machines = [
            _build(tmhp.AirSourceHeatPumpBoiler, ref=ref, hp_capacity=8000.0),
            _build(tmhp.AirSourceHeatPumpBoiler, ref=ref),
            _build(tmhp.GroundSourceHeatPumpBoiler, ref=ref),
            _build(tmhp.WaterSourceHeatPumpBoiler, ref=ref),
        ]
        for model in machines:  # "the same at every capacity and in all three boiler families"
            _quotes(cell, condensing_tank_cutout(model), f"{type(model).__name__} {ref} cut-out")
    ashpb = _build(tmhp.AirSourceHeatPumpBoiler, ref="R410A")
    asked_low, asked_high, low, high = _sentence(page, "the ASHPB's {}–{} °C becomes {}–{} °C with R410A")
    assert ashpb.T_tank_w_setpoints_requested == (float(asked_low), float(asked_high))
    _quotes(low, ashpb.T_tank_w_lower_bound, "capped lower set point")
    _quotes(high, ashpb.T_tank_w_upper_bound, "capped upper set point")
    (untouched,) = _sentence(page, "nothing warns -- {} °C with R290 or R134a")
    for ref in ("R290", "R134a"):
        kept = _build(tmhp.AirSourceHeatPumpBoiler, ref=ref)
        assert kept.T_tank_w_setpoints_requested[1] == value(untouched) == kept.T_tank_w_upper_bound, ref
        assert condensing_tank_cutout(kept) > value(untouched), ref


def test_one_hour_charge_to_the_cut_out(page: str) -> None:
    capacity, volume, start, outdoor, heat, stop = _sentence(
        page,
        "the {} kW R410A air-source boiler with its default {} L tank, one hour from {} °C at {} °C outdoor, "
        "delivers {} kWh of heat and stops at {} °C with 60 s and with 600 s steps alike",
    )
    for dt in (60.0, 600.0):
        n = int(3600.0 / dt)
        model = _build(tmhp.AirSourceHeatPumpBoiler, ref="R410A", hp_capacity=float(capacity) * 1000.0)
        _quotes(volume, model.V_tank_full * 1000.0, "default tank volume")
        with contextlib.redirect_stderr(io.StringIO()):
            df = model.analyze_dynamic(n * dt, dt, float(start), np.zeros(n), np.full(n, float(outdoor)))
        assert (df["failure_reason"] == "none").all() and df["capacity_binding"].isna().all()
        _quotes(heat, float(df["Q_ref_tank [W]"].sum() * dt) / 3.6e6, f"heat delivered, {dt:g} s steps")
        _quotes(stop, float(df["T_tank_w [°C]"].max()), f"tank temperature at the stop, {dt:g} s steps")


# ---------------------------------------------------------------------------
# Reduced-duty charging withheld: the measured cases and the per-degree table
# ---------------------------------------------------------------------------

_N = NUMBER


def _reduce_duty_run(cls, kwargs, T_init, T0, horizon, dt, T_source=None):
    """A ``"reduce_duty"`` run: the model, its rows, and the cycle the stretch check solved at the knee."""
    model = _build(cls, **kwargs, condensing_limit_control="reduce_duty")
    asked = []
    inner = model._solve_cycle_at

    def spy(ctx, T_tank_w, Q_delivered=None):
        out = inner(ctx, T_tank_w, Q_delivered)
        asked.append((T_tank_w, Q_delivered, out))
        return out

    model._solve_cycle_at = spy
    n = int(round(horizon / dt))
    schedule = {} if T_source is None else {"T_source_w_schedule": np.full(n, T_source)}
    with (
        warnings.catch_warnings(),
        contextlib.redirect_stdout(io.StringIO()),
        contextlib.redirect_stderr(io.StringIO()),
    ):
        warnings.simplefilter("ignore")
        df = model.analyze_dynamic(n * dt, dt, T_init, np.zeros(n), np.full(n, T0), **schedule)
    # The first cycle asked for a duty of its own is the stretch check's at the knee.
    knee = next(((T, q, out) for T, q, out in asked if q is not None), None)
    return model, df, knee


def _kwh(df, column, dt) -> float:
    return float(df[column].sum() * dt) / 3.6e6


def _the_list(page: str) -> str:
    start = page.index("Measured (R32,")
    return page[start : page.index("The check samples three points.", start)]


def _the_list_header(text: str) -> tuple[str, str]:
    """The machine of the measured list: R32, its capacity, the default wet outdoor coil, and the start."""
    capacity, start = _groups(
        text, rf"Measured \(R32, {_N} kW, the default wet outdoor coil, one hour from {_N} °C\)\."
    )
    assert _build(tmhp.AirSourceHeatPumpBoiler, ref="R32").outdoor_wet_coil is True
    return capacity, start


def _step_sizes(text: str) -> list[float]:
    sizes = _groups(text, rf"the same to the last digit shown with {_N} s, {_N} s and {_N} s steps;")
    return [value(size) for size in sizes]


def test_the_outdoor_coil_case_of_the_list(page: str) -> None:
    """R32 at −15 °C: the outdoor coil holds the knee, and the hour is the one of ``"stop"`` with the same band."""
    text = _the_list(page)
    capacity, start = _the_list_header(text)
    (
        outdoor,
        low,
        high,
        knee_T,
        knee_kW,
        of_kW,
        label,
        run_low,
        run_high,
        tank,
        heat,
        electricity,
    ) = _groups(
        text,
        rf"- outdoor {_N} °C, set points {_N}–{_N} °C\. At the knee \({_N} °C\) the outdoor coil, at the fan's "
        rf"largest airflow, lets the cycle deliver {_N} of the {_N} kW the condensing limit would leave, so "
        r"``reduced_duty_withheld == \"(\w+)\"``\. The compressor runs to the nameplate cut-out and holds the "
        rf"tank there, {_N} to {_N} s of run time in the hour: {_N} °C, {_N} kWh of heat and {_N} kWh of "
        "electricity",
    )
    kwargs = dict(
        ref="R32",
        hp_capacity=value(capacity) * 1000.0,
        T_tank_w_lower_bound=value(low),
        T_tank_w_upper_bound=value(high),
    )
    run_times = []
    for dt in _step_sizes(text):
        model, df, (T, asked, cycle) = _reduce_duty_run(
            tmhp.AirSourceHeatPumpBoiler, kwargs, value(start), value(outdoor), 3600.0, dt
        )
        assert set(df["reduced_duty_withheld"].dropna()) == {label} and (df["reduced_duty_fraction [-]"] == 0).all()
        _quotes(knee_T, T, "knee")
        _quotes(of_kW, asked / 1000.0, "the condensing limit's duty at the knee")
        assert asked == pytest.approx(model.hp_capacity, rel=1e-12) and cycle["capacity_binding"] == label
        _quotes(knee_kW, cycle["Q_ref_tank [W]"] / 1000.0, "duty the cycle delivers at the knee")
        _quotes(tank, float(df["T_tank_w [°C]"].max()), f"tank, {dt:g} s steps")
        _quotes(heat, _kwh(df, "Q_ref_tank [W]", dt), f"heat, {dt:g} s steps")
        _quotes(electricity, _kwh(df, "E_tot [W]", dt), f"electricity, {dt:g} s steps")
        run_times.append(float(df["runtime_fraction [-]"].sum() * dt))
        # The rows are those of a "stop" model given the same band.
        stop = _build(tmhp.AirSourceHeatPumpBoiler, **kwargs)
        # "stop" caps the set points at the cut-out when it is built; the band is set afterwards.
        assert stop.T_tank_w_upper_bound == pytest.approx(condensing_tank_cutout(stop))
        assert stop.T_tank_w_upper_bound < value(high)
        stop.T_tank_w_lower_bound, stop.T_tank_w_upper_bound = model.T_tank_w_lower_bound, model.T_tank_w_upper_bound
        n = int(round(3600.0 / dt))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            reference = stop.analyze_dynamic(3600.0, dt, value(start), np.zeros(n), np.full(n, value(outdoor)))
        pd.testing.assert_frame_equal(df[list(reference.columns)], reference, check_dtype=False, check_exact=True)
    _quotes(run_low, min(run_times), "shortest run time in the hour")
    _quotes(run_high, max(run_times), "longest run time in the hour")


_OTHER_ITEMS = {
    "pressure ratio": (
        rf"- outdoor {_N} °C, set points {_N}–{_N} °C: at the knee \({_N} °C\) the pressure ratio is at its "
        rf"ceiling ``(\w+)`` of {_N} and the cycle delivers {_N} kW \(``\"(\w+)\"``\); {_N} °C, {_N} kWh and "
        rf"{_N} kWh at the three step sizes;"
    ),
    "discharge limit": (
        rf"- outdoor {_N} °C with ``T_dis_max = {_N} °C``, set points {_N}–{_N} °C: the discharge limit holds the "
        rf"cycle at the knee at {_N} kW \(``\"(\w+)\"``\); {_N} °C, {_N} kWh and {_N} kWh at the three step sizes;"
    ),
    "speed ceiling": (
        rf"- outdoor {_N} °C with a compressor ceiling of {_N} rev/s \(``rps_max={_N}``\), set points {_N}–{_N} °C: "
        rf"at its ceiling the compressor delivers {_N} kW at the knee \(``\"(\w+)\"``\); {_N} °C, {_N} kWh and "
        rf"{_N} kWh at the three step sizes;"
    ),
}


@pytest.mark.parametrize("item", list(_OTHER_ITEMS))
def test_the_other_air_source_cases_of_the_list(page: str, item: str) -> None:
    text = _the_list(page)
    capacity, start = _the_list_header(text)
    found = _groups(text, _OTHER_ITEMS[item])
    kwargs = dict(ref="R32", hp_capacity=value(capacity) * 1000.0)
    knee_T = ceiling = None
    if item == "pressure ratio":
        outdoor, low, high, knee_T, ceiling_name, ceiling, knee_kW, label, tank, heat, electricity = found
    elif item == "discharge limit":
        outdoor, limit, low, high, knee_kW, label, tank, heat, electricity = found
        kwargs["T_dis_max"] = value(limit)
    else:
        outdoor, speed, speed_again, low, high, knee_kW, label, tank, heat, electricity = found
        assert speed == speed_again
        kwargs["rps_max"] = value(speed)
    kwargs.update(T_tank_w_lower_bound=value(low), T_tank_w_upper_bound=value(high))
    for dt in _step_sizes(text):
        model, df, (T, asked, cycle) = _reduce_duty_run(
            tmhp.AirSourceHeatPumpBoiler, kwargs, value(start), value(outdoor), 3600.0, dt
        )
        assert set(df["reduced_duty_withheld"].dropna()) == {label} and (df["reduced_duty_fraction [-]"] == 0).all()
        assert asked == pytest.approx(model.hp_capacity, rel=1e-12)
        if item == "speed ceiling":  # held at the speed ceiling: no other limit named
            assert cycle.get("capacity_binding") is None
            assert cycle["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_max)
        else:
            assert cycle["capacity_binding"] == label
        if knee_T is not None:
            _quotes(knee_T, T, "knee")
            assert getattr(model, ceiling_name) == value(ceiling)
        _quotes(knee_kW, cycle["Q_ref_tank [W]"] / 1000.0, "duty the cycle delivers at the knee")
        _quotes(tank, float(df["T_tank_w [°C]"].max()), f"tank, {dt:g} s steps")
        _quotes(heat, _kwh(df, "Q_ref_tank [W]", dt), f"heat, {dt:g} s steps")
        _quotes(electricity, _kwh(df, "E_tot [W]", dt), f"electricity, {dt:g} s steps")


def test_the_water_source_case_of_the_list(page: str) -> None:
    text = _the_list(page)
    (source, low, high, kept_low, kept_high, start, knee_kW, of_kW, label, cut_out, short, colder, label_colder) = (
        _groups(
            text,
            rf"- the water-source boiler with source water at {_N} °C and ``T_dis_max = None``, set points "
            rf"{_N}–{_N} °C \(kept as {_N}–{_N} °C, the charging limit at the reference source\), ten minutes from "
            rf"{_N} °C: the source water's freezing limit leaves {_N} of {_N} kW at the knee \(``\"(\w+)\"``\), and "
            rf"the compressor stays off above the cut-out of {_N} °C in {_N} s steps and in one step alike\. With "
            rf"source water at {_N} °C no cycle runs at the knee, and the key carries the cycle's "
            r"``failure_reason``, also ``\"(\w+)\"``\.",
        )
    )
    kwargs = dict(T_dis_max=None, T_tank_w_lower_bound=value(low), T_tank_w_upper_bound=value(high))
    for dt in (value(short), 600.0):  # ten minutes
        model, df, (T, asked, cycle) = _reduce_duty_run(
            tmhp.WaterSourceHeatPumpBoiler, kwargs, value(start), 7.0, 600.0, dt, value(source)
        )
        _quotes(kept_low, model.T_tank_w_lower_bound, "kept lower set point")
        _quotes(kept_high, model.T_tank_w_upper_bound, "kept upper set point")
        _quotes(cut_out, condensing_tank_cutout(model), "cut-out")
        _quotes(of_kW, model.hp_capacity / 1000.0, "nameplate")
        assert asked == pytest.approx(model.hp_capacity, rel=1e-12) and cycle["capacity_binding"] == label
        _quotes(knee_kW, cycle["Q_ref_tank [W]"] / 1000.0, "duty left by the freezing limit")
        assert set(df["reduced_duty_withheld"].dropna()) == {label}
        assert (df["Q_ref_tank [W]"] == 0.0).all()  # off above the cut-out throughout
    _, df, (_, _, cycle) = _reduce_duty_run(
        tmhp.WaterSourceHeatPumpBoiler, kwargs, value(start), 7.0, 600.0, 600.0, value(colder)
    )
    assert not cycle.get("hp_is_on", False) and cycle["failure_reason"] == label_colder
    assert set(df["reduced_duty_withheld"].dropna()) == {label_colder}


@functools.cache
def _verdict(
    ref: str, T0: float, rps_max: float | None = None, frost: bool = True, wet: bool = True
) -> tuple[str | None, dict]:
    """What withholds reduced-duty charging at one outdoor temperature (``None``: it qualifies), and the knee cycle.

    One 600 s step from 0.5 K below the cut-out, set points 2 and 4 K above
    it: the stretch is checked on that step, and the model keeps the verdict
    of the outdoor state (``_charge_stretch_cache``: the state, ``Q_min``, the
    reason). The default wet coil unless ``wet`` is false, at the frost model's humidity.
    """
    extra: dict = {} if rps_max is None else {"rps_max": rps_max}
    if not frost:
        extra["defrost"] = False
    if not wet:
        extra["outdoor_wet_coil"] = False
    cut = condensing_tank_cutout(_build(tmhp.AirSourceHeatPumpBoiler, ref=ref, **extra))
    kwargs = dict(ref=ref, T_tank_w_lower_bound=cut + 2.0, T_tank_w_upper_bound=cut + 4.0, **extra)
    model, _, (_, asked, cycle) = _reduce_duty_run(tmhp.AirSourceHeatPumpBoiler, kwargs, cut - 0.5, T0, 600.0, 600.0)
    assert model.outdoor_wet_coil is wet and (model.defrost is not None) is frost
    assert asked == pytest.approx(model.hp_capacity, rel=1e-12)
    assert model._charge_stretch_cache is not None, (ref, T0)
    Q_min, reason = model._charge_stretch_cache[1:]
    assert (Q_min is None) is (reason is not None), (ref, T0)
    return reason, cycle


@functools.cache
def _water_verdict(T_source: float) -> tuple[str | None, dict]:
    """The same for the default water-source boiler, at one source water temperature."""
    cut = condensing_tank_cutout(_build(tmhp.WaterSourceHeatPumpBoiler))
    kwargs = dict(T_tank_w_lower_bound=cut + 2.0, T_tank_w_upper_bound=cut + 4.0)
    model, _, (_, asked, cycle) = _reduce_duty_run(
        tmhp.WaterSourceHeatPumpBoiler, kwargs, cut - 0.5, 7.0, 600.0, 600.0, T_source
    )
    assert asked == pytest.approx(model.hp_capacity, rel=1e-12)
    return model._charge_stretch_cache[2], cycle


def _ground_verdict(Ts: float) -> str | None:
    """The same for the default ground-source boiler, in its first step against undisturbed ground at ``Ts``."""
    cut = condensing_tank_cutout(_build(tmhp.GroundSourceHeatPumpBoiler, Ts=Ts))
    model = _build(
        tmhp.GroundSourceHeatPumpBoiler,
        Ts=Ts,
        condensing_limit_control="reduce_duty",
        T_tank_w_lower_bound=cut + 2.0,
        T_tank_w_upper_bound=cut + 4.0,
    )
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        model.analyze_dynamic(600.0, 600.0, cut - 0.5, np.zeros(1), np.full(1, 7.0))
    assert model._charge_stretch_cache is not None, Ts
    return model._charge_stretch_cache[2]


def _cells(page: str, marker: str) -> list[list[str]]:
    """Rows of the ``list-table`` titled ``marker``, each a list of its cells with their continuation lines."""
    start = page.index(marker)
    rows: list[list[str]] = []
    for line in page[start:].splitlines()[1:]:
        stripped = line.strip()
        if stripped.startswith("* - "):
            rows.append([stripped[4:]])
        elif stripped.startswith("- ") and rows:
            rows[-1].append(stripped[2:])
        elif stripped and line.startswith(" ") and rows:
            rows[-1][-1] += " " + stripped
        elif stripped and not line.startswith(" "):
            break  # the text after the table
    return rows


def _degrees(cell: str) -> list[tuple[float, float]]:
    """The ranges ``a to b °C`` of a cell, coldest end first."""
    found = re.findall(rf"{_N} to {_N} °C", cell)
    assert found, cell
    ranges = [(value(a), value(b)) for a, b in found]
    assert all(a < b for a, b in ranges), cell
    return ranges


def _tiled(ranges: list[tuple[float, float]], low: float, high: float) -> None:
    """The ranges cover every whole degree from ``low`` to ``high`` once."""
    ranges = sorted(ranges)
    assert ranges[0][0] == low and ranges[-1][1] == high, ranges
    for (_, b), (c, _) in zip(ranges, ranges[1:], strict=False):
        assert c == b + 1.0, ranges


_AIR_TABLE = ".. list-table:: The 15 kW air-source units"


def _air_table(page: str) -> tuple[float, float, dict[str, dict[str | None, list[tuple[float, float]]]]]:
    """The air-source table: its outdoor range, and per refrigerant the ranges of each verdict (``None``: qualifies)."""
    low, high = _groups(page[page.index(_AIR_TABLE) :].splitlines()[0], rf"outdoor air from {_N} to {_N} °C")
    header, *rows = _cells(page, _AIR_TABLE)
    assert header[0] == "verdict"
    verdicts: dict[str, dict[str | None, list[tuple[float, float]]]] = {ref: {} for ref in header[1:]}
    for label, *cells in rows:
        found = re.fullmatch(r'withheld, ``"(\w+)"``.*', label)
        assert found or label == "qualifies", label
        for ref, cell in zip(header[1:], cells, strict=True):
            verdicts[ref][found.group(1) if found else None] = _degrees(cell)
    return value(low), value(high), verdicts


@pytest.mark.parametrize("ref", ["R290", "R32"])
def test_the_per_degree_table_of_the_air_source_boilers(page: str, ref: str) -> None:
    """Every whole degree has one verdict, and the degrees on both sides of each edge have the verdict given."""
    text = _flat(page)
    assert "the air-source units have the default wet outdoor coil and frost correction at the default outdoor " in text
    (humidity,) = _sentence(page, "frost correction at the default outdoor humidity of {} %")
    model = _build(tmhp.AirSourceHeatPumpBoiler, ref=ref)
    assert model.outdoor_wet_coil is True and model.defrost is not None
    _quotes(humidity, model.defrost.RH_out * 100.0, "default outdoor humidity")
    assert model.hp_capacity == 15000.0 and "The 15 kW air-source units" in _AIR_TABLE
    low, high, verdicts = _air_table(page)
    _tiled([r for ranges in verdicts[ref].values() for r in ranges], low, high)
    for verdict, ranges in verdicts[ref].items():
        for a, b in ranges:
            for T0 in (a, b):
                assert _verdict(ref, T0)[0] == verdict, (ref, T0)
    # "With the dry outdoor coil ... the edges are others": the coldest qualifying degree is not one there.
    coldest = min(a for a, _ in verdicts[ref][None])
    assert "With the dry outdoor coil (``outdoor_wet_coil=False``) the edges are others" in text
    assert _verdict(ref, coldest, wet=False)[0] is not None


def test_what_withholds_it_in_the_air_source_table(page: str) -> None:
    """The paragraph after the table: which cycle withholds each band, and the duty it leaves at the knee."""
    text = _flat(page)
    _, _, verdicts = _air_table(page)
    # Frost: the knee cycle reaches the condensing limit short of the nameplate duty.
    between_low, between_high, short_low, short_high, nameplate, rtol = _groups(
        text,
        rf"Between {_N} and {_N} °C it is the frost correction that withholds the charging: at the knee the cycle "
        rf"reaches the condensing limit at {_N} to {_N} of the {_N} kW, more than {_N} % short of the nameplate duty",
    )
    assert value(rtol) / 100.0 == DUTY_MATCH_RTOL
    delivered = []
    for ref in ("R290", "R32"):
        ((a, b),) = verdicts[ref]["condensing_temperature"]
        assert value(between_low) <= a and b <= value(between_high)
        for T0 in (a, b):
            _, cycle = _verdict(ref, T0)
            assert cycle["capacity_binding"] == "condensing_temperature"
            assert cycle["Q_ref_tank [W]"] < (1.0 - DUTY_MATCH_RTOL) * value(nameplate) * 1000.0
            delivered.append(cycle["Q_ref_tank [W]"] / 1000.0)
    assert min(verdicts[ref]["condensing_temperature"][0][0] for ref in ("R290", "R32")) == value(between_low)
    _quotes(short_low, min(delivered), "least knee duty on the condensing limit with frost")
    _quotes(short_high, max(delivered), "largest knee duty on the condensing limit with frost")
    frost_low, frost_high = _groups(
        text, rf"With ``defrost=False`` both units qualify at every whole degree from {_N} to {_N} °C\."
    )
    for ref in ("R290", "R32"):
        for T0 in np.arange(value(frost_low), value(frost_high) + 0.5):
            assert _verdict(ref, float(T0), frost=False)[0] is None, (ref, T0)
    # Colder: the outdoor coil, then the pressure ratio, at the warmest degree of each band.
    coil_kW_290, coil_at_290, coil_kW_32, coil_at_32 = _groups(
        text,
        rf"holds the knee cycle below the nameplate duty \({_N} kW for R290 at {_N} °C, {_N} kW for R32 at {_N} °C\)",
    )
    ratio_kW_290, ratio_at_290, ratio_kW_32, ratio_at_32 = _groups(
        text, rf"the pressure ratio at its ceiling does \({_N} kW for R290 at {_N} °C, {_N} kW for R32 at {_N} °C\)\."
    )
    for ref, label, kW, at in (
        ("R290", "outdoor_coil", coil_kW_290, coil_at_290),
        ("R32", "outdoor_coil", coil_kW_32, coil_at_32),
        ("R290", "pressure_ratio", ratio_kW_290, ratio_at_290),
        ("R32", "pressure_ratio", ratio_kW_32, ratio_at_32),
    ):
        ((_, warmest),) = verdicts[ref][label]
        assert value(at) == warmest, (ref, label)
        withheld, cycle = _verdict(ref, warmest)
        assert withheld == label and cycle["capacity_binding"] == label
        _quotes(kW, cycle["Q_ref_tank [W]"] / 1000.0, f"{ref} knee duty at {warmest:g} °C")
    # Colder still: no cycle at the knee; the rows of a run there.
    (no_cycle,) = _groups(
        text,
        r"Colder than that no cycle runs at the knee, and the verdict is that cycle's ``failure_reason``, "
        r'``"(\w+)"``\.',
    )
    for ref in ("R290", "R32"):
        ((_, warmest),) = verdicts[ref][no_cycle]
        withheld, cycle = _verdict(ref, warmest)
        assert withheld == no_cycle and not cycle.get("hp_is_on", False) and cycle["failure_reason"] == no_cycle
    outdoor, low, high, start, stopped = _groups(
        text,
        rf"\(the R32 unit at {_N} °C, set points {_N}–{_N} °C, one hour from {_N} °C: stopped at {_N} °C\), so "
        r"those rows carry that ``failure_reason`` and no ``reduced_duty_withheld``",
    )
    ((coldest, warmest),) = verdicts["R32"][no_cycle]
    assert coldest <= value(outdoor) <= warmest
    kwargs = dict(ref="R32", T_tank_w_lower_bound=value(low), T_tank_w_upper_bound=value(high))
    model, df, _ = _reduce_duty_run(tmhp.AirSourceHeatPumpBoiler, kwargs, value(start), value(outdoor), 3600.0, 60.0)
    _quotes(stopped, float(df["T_tank_w [°C]"].max()), "tank where the pressure ratio stops the compressor")
    assert float(df["T_tank_w [°C]"].max()) < condensing_tank_cutout(model)
    assert no_cycle in set(df["failure_reason"]) and df["reduced_duty_withheld"].isna().all()
    assert (df["hp_stop_reason"].dropna() != "condensing_limit").all()
    above = condensing_tank_cutout(model) + 0.5  # "a tank above the cut-out ... while the call stands"
    assert above < model.T_tank_w_upper_bound
    _, df, _ = _reduce_duty_run(tmhp.AirSourceHeatPumpBoiler, kwargs, above, value(outdoor), 600.0, 600.0)
    assert (df["Q_ref_tank [W]"] == 0.0).all() and set(df["reduced_duty_withheld"].dropna()) == {no_cycle}
    assert f'has ``reduced_duty_withheld == "{no_cycle}"``' in text


def test_the_source_boiler_table(page: str) -> None:
    """The 8 kW water- and ground-source boilers: verdicts on both sides of each edge, and the knee duties."""
    header, water, ground = _cells(page, ".. list-table:: The 8 kW R290 source boilers")
    assert header == ["machine (source, range)", "qualifies", "withheld"]
    for cls in (tmhp.WaterSourceHeatPumpBoiler, tmhp.GroundSourceHeatPumpBoiler):
        model = _build(cls)
        assert model.ref == "R290" and model.hp_capacity == 8000.0, cls.__name__
    # Water source.
    ((low, high),) = _degrees(_groups(water[0], r"water-source \(source water, (.+)\)")[0])
    ((qualifies_low, qualifies_high),) = _degrees(water[1])
    withheld_low, withheld_high, label, knee_kW, of_kW, at, colder_kW, colder_at, no_cycle_at = _groups(
        water[2],
        rf"{_N} to {_N} °C \(``\"(\w+)\"``: {_N} of {_N} kW at the knee at {_N} °C, {_N} kW at {_N} °C, no cycle at "
        rf"{_N} °C\)",
    )
    ranges = {None: (qualifies_low, qualifies_high), label: (value(withheld_low), value(withheld_high))}
    _tiled(list(ranges.values()), low, high)
    for verdict, (a, b) in ranges.items():
        for T in (a, b):
            assert _water_verdict(T)[0] == verdict, T
    assert value(at) == value(withheld_high)
    _quotes(of_kW, 8.0, "nameplate")
    for kW, T in ((knee_kW, at), (colder_kW, colder_at)):
        cycle = _water_verdict(value(T))[1]
        assert cycle["capacity_binding"] == label
        _quotes(kW, cycle["Q_ref_tank [W]"] / 1000.0, f"knee duty with source water at {T} °C")
    cycle = _water_verdict(value(no_cycle_at))[1]
    assert not cycle.get("hp_is_on", False) and cycle["failure_reason"] == label
    # Ground source.
    ((low, high),) = _degrees(_groups(ground[0], r"ground-source \(undisturbed ground, (.+)\)")[0])
    assert _degrees(ground[1]) == [(low, high)] and ground[2] == "none"
    for Ts in (low, high):
        assert _ground_verdict(Ts) is None, Ts


def _one_hour(cls, control: str, low: float, high: float, source: float, dt: float, **extra):
    """One hour from 50 °C of a model built with ``control`` and these set points: the model and its rows."""
    if cls is tmhp.GroundSourceHeatPumpBoiler:
        extra["Ts"] = source
    model = _build(cls, condensing_limit_control=control, T_tank_w_lower_bound=low, T_tank_w_upper_bound=high, **extra)
    n = int(round(3600.0 / dt))
    schedule = {"T_source_w_schedule": np.full(n, source)} if cls is tmhp.WaterSourceHeatPumpBoiler else {}
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        df = model.analyze_dynamic(3600.0, dt, 50.0, np.zeros(n), np.full(n, source), **schedule)
    return model, df


def _against_stop(cls, low: float, high: float, source: float, dt: float, **extra):
    """The rows of ``"reduce_duty"`` and of ``"stop"``, both built with the same set points."""
    reduce_model, reduce_rows = _one_hour(cls, "reduce_duty", low, high, source, dt, **extra)
    stop_model, stop_rows = _one_hour(cls, "stop", low, high, source, dt, **extra)
    # "which it caps at the cut-out"
    assert stop_model.T_tank_w_upper_bound == pytest.approx(condensing_tank_cutout(stop_model))
    assert stop_model.T_tank_w_upper_bound < high
    assert (reduce_model.T_tank_w_lower_bound, reduce_model.T_tank_w_upper_bound) == (low, high)
    return reduce_rows, stop_rows


def _what_qualifying_adds(page: str) -> dict[str, str]:
    """The figures of the paragraph on what qualifying adds, by name."""
    names = ("start", "dt", "low32", "high32", "low290", "high290", "source", "warmer", "more15", "more8")
    found = _groups(
        _flat(page),
        rf"What qualifying adds, against a ``\"stop\"`` model built with the same set points \(which it caps at the "
        rf"cut-out\), one hour from {_N} °C with {_N} s steps, set points {_N}–{_N} °C for R32 and {_N}–{_N} °C "
        rf"for R290: with outdoor air, source water or undisturbed ground at {_N} °C the hour ends {_N} K warmer "
        rf"and delivers {_N} kWh more \(15 kW units\) or {_N} kWh more \(8 kW units\)\.",
    )
    figures = dict(zip(names, found, strict=True))
    assert value(figures["start"]) == 50.0  # _one_hour starts there
    return figures


def _band(figures: dict[str, str], ref: str) -> tuple[float, float]:
    suffix = {"R32": "32", "R290": "290"}[ref]
    return value(figures["low" + suffix]), value(figures["high" + suffix])


_QUALIFYING = {
    "ASHPB R32": (tmhp.AirSourceHeatPumpBoiler, {"ref": "R32"}, 15000.0),
    "ASHPB R290": (tmhp.AirSourceHeatPumpBoiler, {"ref": "R290"}, 15000.0),
    "WSHPB R290": (tmhp.WaterSourceHeatPumpBoiler, {}, 8000.0),
    "GSHPB R290": (tmhp.GroundSourceHeatPumpBoiler, {}, 8000.0),
}


@pytest.mark.parametrize("machine", list(_QUALIFYING))
def test_what_qualifying_adds(page: str, machine: str) -> None:
    figures = _what_qualifying_adds(page)
    cls, extra, capacity = _QUALIFYING[machine]
    model = _build(cls, **extra)
    assert model.hp_capacity == capacity and machine.endswith(model.ref)
    more = figures["more15"] if capacity == 15000.0 else figures["more8"]
    step = value(figures["dt"])
    red, stop = _against_stop(cls, *_band(figures, model.ref), value(figures["source"]), step, **extra)
    assert (red["reduced_duty_fraction [-]"] > 0).any() and red["reduced_duty_withheld"].isna().all()
    warmer = float(red["T_tank_w [°C]"].iloc[-1] - stop["T_tank_w [°C]"].iloc[-1])
    _quotes(figures["warmer"], warmer, f"{machine}: warmer at the end of the hour")
    _quotes(more, _kwh(red, "Q_ref_tank [W]", step) - _kwh(stop, "Q_ref_tank [W]", step), f"{machine}: more heat")


def test_what_qualifying_adds_in_warm_air(page: str) -> None:
    """Where the stretch ends below the upper set point."""
    figures = _what_qualifying_adds(page)
    outdoor, stops_at, warmer, more = _groups(
        _flat(page),
        rf"the R32 unit at {_N} °C outdoor stops at {_N} °C and ends the hour {_N} K warmer with {_N} kWh more\.",
    )
    step, band = value(figures["dt"]), _band(figures, "R32")
    red, stop = _against_stop(tmhp.AirSourceHeatPumpBoiler, *band, value(outdoor), step, ref="R32")
    assert (red["reduced_duty_fraction [-]"] > 0).any() and red["reduced_duty_withheld"].isna().all()
    _quotes(stops_at, float(red["T_tank_w [°C]"].max()), "end of the stretch in warm air")
    assert float(red["T_tank_w [°C]"].max()) < band[1] - 0.5
    _quotes(warmer, float(red["T_tank_w [°C]"].iloc[-1] - stop["T_tank_w [°C]"].iloc[-1]), "warmer, warm air")
    _quotes(more, _kwh(red, "Q_ref_tank [W]", step) - _kwh(stop, "Q_ref_tank [W]", step), "more heat, warm air")


#: Withheld source states: the machine, its source temperature, and what the page's sentence says of it --
#: ``"least"`` / ``"most"`` (the cut-out acted: the ends of the range of extra heat), ``"between"`` (inside it),
#: ``"same"`` (it did not).
_WITHHELD = [
    ("ASHPB R32", 3.0, "between"),  # condensing_temperature (frost)
    ("ASHPB R32", -15.0, "between"),  # outdoor_coil
    ("ASHPB R290", -14.0, "most"),  # outdoor_coil
    ("ASHPB R290", -16.0, "between"),  # pressure_ratio
    ("WSHPB R290", 5.0, "between"),  # source_fluid_freezing
    ("WSHPB R290", 4.0, "least"),
    ("ASHPB R32", -23.0, "same"),  # pr_above_max: stopped below the cut-out
    ("ASHPB R290", -21.0, "same"),
    ("WSHPB R290", None, "same"),  # the source water the page names: no cycle at all
]


@pytest.mark.parametrize(("machine", "source", "role"), _WITHHELD)
def test_what_a_withheld_state_differs_by(page: str, machine: str, source: float | None, role: str) -> None:
    figures = _what_qualifying_adds(page)
    least, most, no_cycle, colder_water, bound = _groups(
        _flat(page),
        rf"the compressor holds the tank there instead of letting it cool: {_N} to {_N} kWh more\. Where it does not "
        rf"\(``\"(\w+)\"``, and source water at {_N} °C\), the two runs differ by less than {_N} kWh in heat and in "
        r"electricity\.",
    )
    cls, extra, _ = _QUALIFYING[machine]
    if source is None:
        source = value(colder_water)
    step = value(figures["dt"])
    red, stop = _against_stop(cls, *_band(figures, _build(cls, **extra).ref), source, step, **extra)
    assert (red["reduced_duty_fraction [-]"] == 0).all()
    withheld = set(red["reduced_duty_withheld"].dropna())
    heat = _kwh(red, "Q_ref_tank [W]", step) - _kwh(stop, "Q_ref_tank [W]", step)
    if role == "same":  # the cut-out did not act
        assert not withheld
        assert no_cycle in set(red["failure_reason"]) or source == value(colder_water)
        assert abs(heat) < value(bound)
        assert abs(_kwh(red, "E_tot [W]", step) - _kwh(stop, "E_tot [W]", step)) < value(bound)
        return
    assert len(withheld) == 1 and no_cycle not in withheld, withheld
    assert value(least) - 0.006 <= heat <= value(most) + 0.006
    if role != "between":
        _quotes({"least": least, "most": most}[role], heat, f"{machine} at {source:g} °C: extra heat")


def test_the_knee_speed_and_the_lower_speed_ceilings(page: str) -> None:
    text = _flat(page)
    top, top_at = _groups(text, rf"the knee cycle runs at {_N} rev/s at most \(R290 at {_N} °C\)")
    _, _, verdicts = _air_table(page)
    # The ends of every qualifying range: R290's coldest one runs fastest.
    for ref in ("R290", "R32"):
        for a, b in verdicts[ref][None]:
            for T0 in (a, b):
                assert _verdict(ref, T0)[1]["cmp_rpm [rpm]"] / 60.0 <= value(top) + 0.06, (ref, T0)
    assert value(top_at) == min(a for a, _ in verdicts["R290"][None])
    _quotes(top, _verdict("R290", value(top_at))[1]["cmp_rpm [rpm]"] / 60.0, "fastest knee cycle")
    found = _groups(
        text,
        rf"the 15 kW R290 unit with {_N} rev/s is withheld as ``\"compressor\"`` from {_N} to {_N} °C \({_N} kW at "
        rf"the knee at {_N} °C\), with {_N} rev/s from {_N} to {_N} °C \({_N} kW at {_N} °C\); in colder air the "
        r"outdoor coil and then the pressure ratio hold it\.",
    )
    ((_, ratio_warmest),) = verdicts["R290"][BINDING_PRESSURE_RATIO]
    for ceiling, coldest, warmest, kW, at in (found[:5], found[5:]):
        rps = value(ceiling)
        assert value(at) == value(warmest)
        assert _verdict("R290", value(warmest) + 1.0, rps)[0] is None
        for T0 in (value(warmest), value(coldest)):
            withheld, cycle = _verdict("R290", T0, rps)
            assert withheld == "compressor" and cycle["cmp_rpm [rpm]"] / 60.0 == pytest.approx(rps), (rps, T0)
        _quotes(kW, _verdict("R290", value(warmest), rps)[1]["Q_ref_tank [W]"] / 1000.0, f"knee duty at {rps:g} rev/s")
        assert _verdict("R290", value(coldest) - 1.0, rps)[0] == "outdoor_coil"
        assert _verdict("R290", ratio_warmest, rps)[0] == BINDING_PRESSURE_RATIO


# ---------------------------------------------------------------------------
# Operating points held by a limit
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def r32_boiler():
    return _build(tmhp.AirSourceHeatPumpBoiler, ref="R32")


def test_pressure_ratio_ceiling_and_the_running_range_at_a_minus_20(page: str, r32_boiler) -> None:
    assert r32_boiler.hp_capacity == 15000.0
    point = dict(T_tank_w=60.0, T0=-20.0)
    full = _steady(r32_boiler, Q_ref_tank=r32_boiler.hp_capacity, **point)
    assert full["capacity_clamped"] == "max" and full["capacity_binding"] == "pressure_ratio"
    (held,) = _sentence(page, "against a 60 °C tank, is held at {} kW by it.")
    _quotes(held, full["Q_ref_tank [W]"] / 1000.0, "duty held by the pressure ratio")
    low, high = _sentence(
        page,
        "60 °C tank runs from about {} kW, where its speed floor sets the least duty, to {} kW, where the "
        "pressure-ratio ceiling holds it",
    )
    _quotes(high, full["Q_ref_tank [W]"] / 1000.0, "top of the running range")
    below = _steady(r32_boiler, Q_ref_tank=1500.0, **point)
    assert below["failure_reason"] == "compressor_min_speed" and not below["hp_is_on"]
    assert below["capacity_binding"] == "compressor"  # the speed floor sets the least duty
    _quotes(low, below["Q_min [W]"] / 1000.0, "least duty at the speed floor")
    above = _steady(r32_boiler, Q_ref_tank=1.05 * below["Q_min [W]"], **point)
    assert above["hp_is_on"] and above["failure_reason"] == "none"


def test_r1234yf_request_below_the_ladder_rung(page: str) -> None:
    model = _build(tmhp.AirSourceHeatPumpBoiler, ref="R1234yf")
    row = _steady(model, Q_ref_tank=model.hp_capacity, T_tank_w=65.0, T0=-15.0)
    assert row["capacity_clamped"] == "max" and row["capacity_binding"] == "pressure_ratio"
    request, delivered = _sentence(
        page, "R1234yf at A−15 against a 65 °C tank: a {} kW request runs at {} kW, below the 25 % rung"
    )
    _quotes(request, model.hp_capacity / 1000.0, "request")
    _quotes(delivered, row["Q_ref_tank [W]"] / 1000.0, "duty delivered")
    assert row["Q_ref_tank [W]"] < 0.25 * model.hp_capacity


def test_suction_qualities_of_the_full_duty_points(page: str, r32_boiler) -> None:
    qualities = _sentence(page, "with suction qualities of {}, {} and {}. A penalty")
    for cell, (outdoor, tank) in zip(qualities, ((-7.0, 55.0), (-10.0, 55.0), (-15.0, 50.0)), strict=True):
        row = _steady(r32_boiler, Q_ref_tank=r32_boiler.hp_capacity, T_tank_w=tank, T0=outdoor)
        assert row["capacity_clamped"] is None and row["discharge_control"], (outdoor, tank)
        assert row["Q_ref_tank [W]"] == pytest.approx(r32_boiler.hp_capacity, rel=1e-9)
        _quotes(cell, row["x_ref_cmp_in [-]"], f"suction quality at A{outdoor:g}, {tank:g} °C tank")


# ---------------------------------------------------------------------------
# Statements the code contradicts
# ---------------------------------------------------------------------------


def test_no_clipping_of_the_overall_efficiency(page: str) -> None:
    """``eta_ov`` above one is infeasible, not set to one; the page says only that."""
    with pytest.raises(InvalidCompressorEfficiency):
        check_efficiencies(1.0, 1.01, 0.1)
    text = _flat(page)
    assert "Values above one are set to one" not in text
    assert "nothing is clipped" in text


def test_no_stale_statements(page: str) -> None:
    text = _flat(page)
    assert "no shell heat loss" not in text and "``Q_cmp_loss = f_loss E_cmp``" in text
    assert "references/fan_model" not in text  # an untracked folder
    assert "the current paper, these are" not in text
