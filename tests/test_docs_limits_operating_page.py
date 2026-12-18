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
suction control, and an off row at the speed floor.
"""

from __future__ import annotations

import contextlib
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
from tmhp.compressor_envelope import RPS_MAX_ABSOLUTE, condensing_tank_cutout, default_rps_max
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
