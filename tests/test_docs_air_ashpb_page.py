"""The ASHPB theory page and the failure-reason page quote the default boilers: these tests keep the figures the model's.

``docs/source/concepts/models/ashpb.rst`` quotes, from bare or nearly bare
``AirSourceHeatPumpBoiler`` models: the charge on the condensing limit and
what withholds it, the least floor delivery and the turned-down coil just
above it, the discharge limit at a large lift, the discharge control at the
A-7/W55 and A-15/W55 rating rows, and the tank heat exchanger.
``docs/source/concepts/failure-reason-semantics.rst`` quotes the same
discharge cases and the speed-ceiling point of an 8 kW boiler. Each figure is
read off the page and compared with what the model returns
(:mod:`tests._docs_figures`).
"""

from __future__ import annotations

import re
import warnings
from pathlib import Path

import numpy as np
import pytest

import tmhp
import tmhp.compressor_envelope as envelope
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import sentence as _sentence
from tests._docs_figures import table as _table
from tests._docs_figures import value as _value
from tmhp.compressor_envelope import (
    condensing_tank_cutout,
    condensing_tank_reach,
    smallest_duty_on_condensing_limit,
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


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _boiler(**kwargs) -> tmhp.AirSourceHeatPumpBoiler:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return tmhp.AirSourceHeatPumpBoiler(**kwargs)


@pytest.fixture(scope="module")
def page() -> str:
    return (DOCS / "concepts" / "models" / "ashpb.rst").read_text()


@pytest.fixture(scope="module")
def reasons_page() -> str:
    return (DOCS / "concepts" / "failure-reason-semantics.rst").read_text()


def _hour(model, dt: float, T_init: float, T0: float) -> dict:
    n = int(round(3600.0 / dt))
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
    return out


# ---------------------------------------------------------------------------
# Charging past the cut-out at reduced duty
# ---------------------------------------------------------------------------


def test_the_hour_of_the_two_options(page: str) -> None:
    """The table "R32, 15 kW, set points 60-62 degC, 15 degC outdoor, one hour from 50 degC", 60 s steps."""
    rows = _table(page, "R32, 15 kW, set points 60–62 °C, 15 °C outdoor, one hour from 50 °C without a")
    runs = {
        control: _hour(_boiler(**R32_CHARGE, condensing_limit_control=control), 60.0, 50.0, 15.0)
        for control in ("stop", "reduce_duty")
    }
    for column, (control, run) in enumerate(runs.items()):
        highest = next(cells for label, cells in rows.items() if label.startswith("highest tank temperature"))
        _quotes(highest[column].removesuffix(" °C"), run["T_max"], f"ashpb.rst, highest tank temperature, {control}")
        end = next(cells for label, cells in rows.items() if label.startswith("tank at the end of the hour"))
        _quotes(end[column].removesuffix(" °C"), run["T_end"], f"ashpb.rst, tank at the end of the hour, {control}")
        run_time = re.match(r"(\d+) s", rows["compressor run time"][column])
        assert run_time, rows["compressor run time"]
        _quotes(run_time.group(1), run["run_s"], f"ashpb.rst, compressor run time, {control}")
        heat, electricity, cop = re.match(
            r"([\d.]+) / ([\d.]+) kWh \(COP ([\d.]+)\)", rows["heat / electricity"][column]
        ).groups()
        _quotes(heat, run["heat_kWh"], f"ashpb.rst, heat of the hour, {control}")
        _quotes(electricity, run["electricity_kWh"], f"ashpb.rst, electricity of the hour, {control}")
        _quotes(cop, run["heat_kWh"] / run["electricity_kWh"], f"ashpb.rst, COP of the hour, {control}")
    on_limit = re.search(r"\((\d+) s on the limit\)", rows["compressor run time"][1])
    assert on_limit
    _quotes(on_limit.group(1), runs["reduce_duty"]["limit_s"], "ashpb.rst, run time on the limit")


def test_where_the_stretch_ends_by_outdoor_temperature(page: str) -> None:
    """Dry coil: 63.30 degC at 7 degC, 62.28 degC at 35 degC; the wet coil ends it lower at -7 / 15 / 35 degC."""
    ends = {}
    for wet in (False, True):
        model = _boiler(**{**R32_CHARGE, "outdoor_wet_coil": wet}, condensing_limit_control="reduce_duty")
        reach, k_hx = condensing_tank_reach(model), model.K_tank_hx
        for T0 in (-7.0, 7.0, 15.0, 35.0):
            floor = smallest_duty_on_condensing_limit(model, model._frost_free_steady_floor(T0))
            ends[wet, T0] = reach - floor / k_hx
    mild, warm = _sentence(
        page, "is met at a colder tank ({} °C at 7 °C outdoor, {} °C at 35 °C for the machine above)"
    )
    _quotes(mild, ends[False, 7.0], "ashpb.rst, end of the stretch at 7 degC")
    _quotes(warm, ends[False, 35.0], "ashpb.rst, end of the stretch at 35 degC")
    figures = _sentence(
        page,
        "at 84 % outdoor humidity the stretch ends {} / {} / {} K lower: {} / {} / {} °C at −7 / 15 / 35 °C outdoor.",
    )
    for i, T0 in enumerate((-7.0, 15.0, 35.0)):
        _quotes(figures[i], ends[False, T0] - ends[True, T0], f"ashpb.rst, wet coil lower at {T0} degC")
        _quotes(figures[3 + i], ends[True, T0], f"ashpb.rst, wet coil end of the stretch at {T0} degC")


ONE_START = (
    "(the R32 unit with set points of {}–{} °C, from {} °C at {} °C outdoor, with a draw of {} L/min of {} °C mixed "
    "water, ``dV_mix_w_out`` 1e-5 m³/s: the stop is {} °C, and the run has one start with {} s, {} s and {} s steps; "
    "without the draw the tank cools only to {} °C in an hour and the compressor does not start)"
)


def _hour_of_steps(kwargs: dict, T_start: float, T0: float, draw: float, dt: float) -> tuple[int, float]:
    """Starts and the last tank temperature of one hour of ``step`` calls."""
    model = _boiler(**kwargs)
    state, starts = model.make_initial_state(T_start), 0
    mains, surroundings = model.T_sup_w, model.T_sur_K - 273.15  # the defaults
    steps = 3600.0 / dt
    assert dt > 0.0 and steps == round(steps), dt  # whole steps fill the hour
    for i in range(int(steps)):
        inputs = dict(n=i, current_time_s=i * dt, T0=T0, dV_mix_w_out=draw, T_sup_w=mains, T_sur=surroundings)
        state, row = model.step(state, inputs, dt)
        starts += row["hp_starts [-]"]
    return starts, row["T_tank_w [°C]"]


@pytest.mark.parametrize("step", range(3))
def test_the_tank_that_cools_to_the_stop_starts_once_with_the_draw(page: str, step: int) -> None:
    """The R32 unit of the section (15 kW, dry coil), at the set points, start and outdoor air the page gives."""
    lower, upper, start, T0, draw_lpm, T_mix, stop, *steps, _ = _sentence(page, ONE_START)
    draw = _value(draw_lpm) / 60000.0  # L/min to m3/s
    assert draw == pytest.approx(1e-5, rel=1e-12)
    kwargs = R32_CHARGE | dict(
        T_tank_w_lower_bound=_value(lower), T_tank_w_upper_bound=_value(upper), condensing_limit_control="reduce_duty"
    )
    assert _value(T_mix) == _boiler(**kwargs).T_mix_w_out
    assert _value(start) > _value(stop)  # the tank starts above the stop of its step
    dt = _value(steps[step])
    starts, T_end = _hour_of_steps(kwargs, _value(start), _value(T0), draw, dt)
    assert starts == 1, dt
    _quotes(stop, T_end, f"ashpb.rst, the stop the tank is held at, {dt:g} s steps")


def test_without_the_draw_the_tank_does_not_reach_the_stop(page: str) -> None:
    lower, upper, start, T0, _, _, stop, _, dt, _, without = _sentence(page, ONE_START)
    kwargs = R32_CHARGE | dict(
        T_tank_w_lower_bound=_value(lower), T_tank_w_upper_bound=_value(upper), condensing_limit_control="reduce_duty"
    )
    starts, T_end = _hour_of_steps(kwargs, _value(start), _value(T0), 0.0, _value(dt))
    assert starts == 0
    _quotes(without, T_end, "ashpb.rst, the tank without the draw")
    assert T_end > _value(stop)


#: The table of reduced-duty verdicts: the caption, and the verdict each row label names.
VERDICT_TABLE = "Reduced-duty charging of the 15 kW units with the dry coil, by outdoor temperature"
VERDICT_ROWS = {
    "qualifies": ("qualifies", None),
    'withheld, ``"condensing_temperature"``': ("withheld", "condensing_temperature"),
    'withheld, ``"compressor"``': ("withheld", "compressor"),
    'withheld, ``"pressure_ratio"``': ("withheld", "pressure_ratio"),
    'withheld, ``"outdoor_coil"``': ("withheld", "outdoor_coil"),
    'no run (``"pr_above_max"``)': ("no run", "pr_above_max"),
}


def _whole(cell: str) -> int:
    """A whole degree as the page writes it; ``2.9`` is refused, not truncated."""
    figure = _value(cell)
    assert figure == round(figure), cell
    return int(round(figure))


def _degrees(cell: str) -> list[list[int]]:
    """The runs of whole degrees of a cell such as ``6 to 45 °C, −12 to −1 °C`` or ``2 °C``."""
    runs = []
    for part in cell.removesuffix(" °C").split(" °C, "):
        ends = [_whole(x) for x in part.split(" to ")]
        assert len(ends) in (1, 2) and ends == sorted(ends), cell
        runs.append(list(range(ends[0], ends[-1] + 1)))
    return runs


def _unit_of(header: str) -> dict:
    """The boiler of a column header such as ``R290, set points 70–72 °C`` (the caption: 15 kW, the dry coil)."""
    ref, lower, upper = re.fullmatch(r"(R\d+), set points (\d+)–(\d+) °C", header).groups()
    return dict(
        ref=ref,
        hp_capacity=15000.0,
        outdoor_wet_coil=False,
        T_tank_w_lower_bound=float(lower),
        T_tank_w_upper_bound=float(upper),
        condensing_limit_control="reduce_duty",
    )


def _verdict(model, T0: float) -> tuple[str, str | None]:
    """Three 60 s steps from just below the envelope stop: what the outdoor state does to the charge."""
    df = model.analyze_dynamic(180.0, 60.0, condensing_tank_cutout(model) - 0.1, np.zeros(3), np.full(3, T0))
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
    rows = _table(page, VERDICT_TABLE)
    assert set(rows) - {"Verdict"} == set(VERDICT_ROWS)
    lo, hi = (_whole(x) for x in _sentence(page, "The table gives the verdict of each whole degree from {} to {} °C"))
    for column, header in enumerate(rows["Verdict"]):
        degrees = [T for label in VERDICT_ROWS for run in _degrees(rows[label][column]) for T in run]
        assert sorted(degrees) == list(range(lo, hi + 1)), header


@pytest.mark.parametrize("label", list(VERDICT_ROWS))
@pytest.mark.parametrize("column", range(2))
def test_what_withholds_reduced_duty_charging_by_outdoor_temperature(page: str, column: int, label: str) -> None:
    """Each run of degrees of a cell, at both its ends."""
    rows = _table(page, VERDICT_TABLE)
    model = _boiler(**_unit_of(rows["Verdict"][column]))
    for run in _degrees(rows[label][column]):
        for T0 in {run[0], run[-1]}:
            assert _verdict(model, float(T0)) == VERDICT_ROWS[label], (rows["Verdict"][column], T0)


def test_the_warm_withheld_degrees_are_the_frost_correction(page: str) -> None:
    rows = _table(page, VERDICT_TABLE)
    lo, hi = (_whole(x) for x in _sentence(page, "Between {} and {} °C it is the frost correction that withholds"))
    warm = [
        T
        for label in ('withheld, ``"condensing_temperature"``', 'withheld, ``"compressor"``')
        for column in range(2)
        for run in _degrees(rows[label][column])
        for T in run
    ]
    assert (min(warm), max(warm)) == (lo, hi)
    frost_free_lo, frost_free_hi = (
        _whole(x)
        for x in _sentence(page, "with ``defrost=None`` both units qualify at every whole degree from {} to {} °C")
    )
    # The frost-free range is a real range and covers every degree the frost correction withholds.
    assert frost_free_lo < frost_free_hi and set(warm) <= set(range(frost_free_lo, frost_free_hi + 1))
    for header in rows["Verdict"]:
        model = _boiler(**_unit_of(header), defrost=None)
        for T0 in range(frost_free_lo, frost_free_hi + 1):
            assert _verdict(model, float(T0)) == ("qualifies", None), (header, T0)


def test_a_lower_speed_ceiling_withholds_with_the_compressor(page: str) -> None:
    lo, hi = (
        _whole(x) for x in _sentence(page, '(the R290 unit with ``rps_max=100``: ``"compressor"`` from {} to {} °C)')
    )
    model = _boiler(**_unit_of("R290, set points 70–72 °C"), rps_max=100.0)
    assert _verdict(model, float(lo)) == _verdict(model, float(hi)) == ("withheld", "compressor")
    assert _verdict(model, float(lo - 1))[1] != "compressor" and _verdict(model, float(hi + 1)) == ("qualifies", None)


@pytest.mark.parametrize("dt", [60.0, 600.0, 3600.0])
def test_the_withheld_hour_of_the_r32_unit_at_minus_15(page: str, dt: float) -> None:
    T_max, heat, electricity = _sentence(
        page,
        "R32, 15 kW, −15 °C outdoor, set points 60–62 °C, one hour from 57.5 °C: {} °C, {} kWh of heat and {} kWh of "
        'electricity with 60 s, 600 s and 3600 s steps alike, the rows of ``"stop"`` with '
        '``reduced_duty_withheld == "outdoor_coil"``',
    )
    run = _hour(_boiler(**R32_CHARGE, condensing_limit_control="reduce_duty"), dt, 57.5, -15.0)
    assert run["withheld"] == {"outdoor_coil"} and run["limit_s"] == 0.0
    _quotes(T_max, run["T_max"], f"ashpb.rst, -15 degC hour, highest tank, {dt} s")
    _quotes(heat, run["heat_kWh"], f"ashpb.rst, -15 degC hour, heat, {dt} s")
    _quotes(electricity, run["electricity_kWh"], f"ashpb.rst, -15 degC hour, electricity, {dt} s")


def test_the_break_of_the_r290_charge_between_minus_12_and_minus_13(page: str) -> None:
    figures = _sentence(
        page,
        "one hour from 60 °C, reaches {} °C with {} kWh at {} °C but stops at {} °C with {} kWh at {} °C "
        '(``reduced_duty_withheld == "pressure_ratio"``)',
    )
    for (T_cell, heat_cell, T0_cell), withheld in ((figures[0:3], set()), (figures[3:6], {"pressure_ratio"})):
        run = _hour(_boiler(**R290_CHARGE, condensing_limit_control="reduce_duty"), 60.0, 60.0, _value(T0_cell))
        assert run["withheld"] == withheld, T0_cell
        _quotes(T_cell, run["T_max"], f"ashpb.rst, R290 hour at {T0_cell} degC, highest tank")
        _quotes(heat_cell, run["heat_kWh"], f"ashpb.rst, R290 hour at {T0_cell} degC, heat")


# ---------------------------------------------------------------------------
# Steady state below the minimum capacity
# ---------------------------------------------------------------------------


def test_just_above_the_least_floor_delivery_the_coil_is_turned_down(page: str) -> None:
    T0, RH, tank, floor, low, low_cop, low_flow, high_cop, high, high_flow = _sentence(
        page,
        "The default 15 kW unit (R290) at {} °C outdoor air and {} % relative humidity against a {} °C tank: the "
        "least floor delivery is {} kW, and {} kW runs at a COP of {} with the outdoor fan at {} m³/s, against {} at "
        "{} kW with the fan at {} m³/s.",
    )
    model = _boiler()
    assert model.ref == "R290" and model.hp_capacity == 15000.0
    conditions = dict(T_tank_w=_value(tank), T0=_value(T0), RH_out=_value(RH) / 100.0)
    off = model.analyze_steady(Q_ref_tank=1000.0, **conditions)
    assert off["failure_reason"] == "compressor_min_speed"
    _quotes(floor, off["Q_min [W]"] / 1000.0, "ashpb.rst, least floor delivery at 7 degC / 45 degC")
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


@pytest.fixture(scope="module")
def low_end() -> dict:
    """The default R32 15 kW unit against a 55 degC tank at -24 degC: where the discharge limit refuses from below."""
    model = _boiler(ref="R32")
    conditions = dict(T_tank_w=55.0, T0=-24.0)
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
            T0: {
                q: model.analyze_steady(Q_ref_tank=q, T_tank_w=55.0, T0=T0)["failure_reason"]
                for q in (500.0, 1000.0, 1500.0, 2000.0, 3000.0, 4500.0, 6000.0)
            }
            for T0 in (-24.8, -25.0)
        }
    return dict(model=model, refused=refused, least=least, top=top, colder=colder)


def test_the_discharge_limit_refuses_from_below_at_a_large_lift(page: str, reasons_page: str, low_end: dict) -> None:
    model, refused, least, top = (low_end[k] for k in ("model", "refused", "least", "top"))
    assert refused["failure_reason"] == "discharge_temp_above_max" and refused["Q_ref_tank [W]"] == 0.0
    assert least["failure_reason"] == "none" and least["discharge_control"]
    rps = least["cmp_rpm [rpm]"] / 60.0
    assert model.rps_min < rps  # refused before the speed floor is reached
    assert top["capacity_clamped"] == "max" and top["capacity_binding"] == "pressure_ratio"
    q_least, q_rps, x, T_dis, q_top = _sentence(
        page,
        "R32 against a 55 °C tank at −24 °C outdoors runs down to about {} kW ({} rev/s, suction quality {} at the {} "
        "°C limit) and no further; the pressure-ratio ceiling caps it at about {} kW.",
    )
    x_frs, q_least_frs, q_rps_frs, q_top_frs = _sentence(
        reasons_page,
        "the same boiler against a 55 °C tank at −24 °C holds the limit at suction quality {} down to about {} kW ({} "
        "rev/s) and not below, and the pressure ratio caps it at about {} kW.",
    )
    for where, (q_cell, rps_cell, x_cell, top_cell) in {
        "ashpb.rst": (q_least, q_rps, x, q_top),
        "failure-reason-semantics.rst": (q_least_frs, q_rps_frs, x_frs, q_top_frs),
    }.items():
        _quotes(q_cell, least["Q_ref_tank [W]"] / 1000.0, f"{where}, least duty at -24 degC")
        _quotes(rps_cell, rps, f"{where}, speed of the least duty at -24 degC")
        _quotes(x_cell, least["x_ref_cmp_in [-]"], f"{where}, suction quality of the least duty at -24 degC")
        _quotes(top_cell, top["Q_ref_tank [W]"] / 1000.0, f"{where}, pressure-ratio ceiling at -24 degC")
    _quotes(T_dis, least["T_ref_cmp_out [°C]"], "ashpb.rst, discharge of the least duty")
    assert _value(T_dis) == model.T_dis_max


def test_where_no_duty_runs_each_request_names_its_own_limit(page: str, reasons_page: str, low_end: dict) -> None:
    T_meet, small_a, small_b, larger, T_cold, cold_lo, cold_hi = _sentence(
        page,
        'The same unit at {} °C: requests of {} and {} kW are off with ``"discharge_temp_above_max"``, and requests '
        'from {} kW with ``"pr_above_max"``; at {} °C every request from {} to {} kW is off with ``"pr_above_max"``.',
    )
    T_meet_frs, small_a_frs, small_b_frs, larger_frs = _sentence(
        reasons_page,
        "At {} °C no duty runs: requests of {} and {} kW are refused for the discharge temperature and those from {} "
        "kW for the pressure ratio.",
    )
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


def test_the_discharge_control_at_the_w55_rating_rows(page: str, reasons_page: str) -> None:
    conditions = [c for c in AIR_TO_WATER if c.name in ("A-7/W55", "A-15/W55")]
    model = _boiler(ref="R32")
    free = _boiler(ref="R32", T_dis_max=None)
    table = model.operating_range(conditions)
    assert list(table["condition"]) == ["A-7/W55", "A-15/W55"]
    controlled, uncontrolled = [], []
    for _, row in table.iterrows():
        assert row["runs"] and row["meets_request"]
        assert row["Q_delivered [W]"] == pytest.approx(model.hp_capacity, rel=1e-9)
        assert row["T_tank_w [°C]"] == 47.0 and row["T_load_side [°C]"] == 55.0
        controlled.append(model.analyze_steady(**row["inputs"]))
        uncontrolled.append(free.analyze_steady(**row["inputs"]))
    assert all(r["discharge_control"] and r["T_ref_cmp_out [°C]"] == pytest.approx(150.0, abs=0.01) for r in controlled)
    template = (
        "runs at pressure ratios {} and {} in the A−7/W55 and A−15/W55 rows of ``operating_range()`` (the EN 14511 "
        "water boundary: water entering at {} °C and leaving at {} °C at the nameplate duty), and without the control "
        "(``T_dis_max=None``) it discharges at {} and {} °C there"
    )
    ashpb = _sentence(page, template + ".")
    reasons = _sentence(reasons_page, template + "; the control holds {} °C with a suction quality of {} and {}.")
    quality = _sentence(page, "at those two rows with a suction quality of {} and {}.")
    for where, figures, x in (
        ("ashpb.rst", ashpb, quality),
        ("failure-reason-semantics.rst", reasons[:6], reasons[7:]),
    ):
        for i in range(2):
            _quotes(figures[i], controlled[i]["pr_cmp [-]"], f"{where}, pressure ratio of {table['condition'][i]}")
            _quotes(figures[4 + i], uncontrolled[i]["T_ref_cmp_out [°C]"], f"{where}, uncontrolled discharge, {i}")
            _quotes(x[i], controlled[i]["x_ref_cmp_in [-]"], f"{where}, suction quality, {i}")
        assert (_value(figures[2]), _value(figures[3])) == (47.0, 55.0)
    assert _value(reasons[6]) == model.T_dis_max


# ---------------------------------------------------------------------------
# Source and sink side
# ---------------------------------------------------------------------------


def test_the_outdoor_fan_curve_and_coil(page: str) -> None:
    model = _boiler()
    assert model.vsd_coeffs == SINGLE_ZONE_VAV_COEFFICIENTS
    text = _flat(page)
    (floor,) = _sentence(page, "with an electrical floor of {} % of the rated fan power")
    assert _value(floor) / 100.0 == SINGLE_ZONE_VAV_COEFFICIENTS["power_min_ratio"]
    (exponent,) = _sentence(page, "``n_ou`` {}), and its ε follows")
    assert _value(exponent) == model.n_ou
    assert "PNNL-26917" in text


def test_the_tank_heat_exchanger(page: str) -> None:
    model = _boiler()
    assert model.hp_capacity == 15000.0
    (specific_heat,) = _sentence(page, "Circulation flow through the plate [kg/s], ``c_w`` {} J/(kg·K)")
    assert _value(specific_heat) == c_w
    (flow,) = _sentence(page, "{} kg/s for the 15 kW default.")
    _quotes(flow, model.m_dot_w_rated, "ashpb.rst, rated circulation flow")
    (rise,) = _sentence(page, "``hp_capacity / (c_w · dT_w_rated)``, ``dT_w_rated`` {} K")
    assert _value(rise) == model.dT_w_rated
    assert model.m_dot_w_rated == pytest.approx(model.hp_capacity / (c_w * model.dT_w_rated))
    (approach,) = _sentence(page, "Leaving-end approach {} K [W/K]")
    _quotes(approach, model.hp_capacity / model.K_tank_hx - model.dT_w_rated, "ashpb.rst, leaving-end approach")
    (ua,) = _sentence(page, "of air-to-water units (:doc:`/validation/defaults`), {} W/K for the 15 kW default.")
    _quotes(ua, model.UA_tank_hx, "ashpb.rst, UA_tank_hx")
    k_hx, lift = _sentence(
        page, "{} W/K for the 15 kW default, so its nameplate duty condenses {} K above the tank water."
    )
    capacity_rate = model.m_dot_w_rated * c_w
    assert model.K_tank_hx == pytest.approx(capacity_rate * (1.0 - np.exp(-model.UA_tank_hx / capacity_rate)))
    _quotes(k_hx, model.K_tank_hx, "ashpb.rst, K_tank_hx")
    _quotes(lift, model.hp_capacity / model.K_tank_hx, "ashpb.rst, nameplate approach to the tank water")
    # The tank water is the water entering the plate, and a call can take another flow.
    rated = model.analyze_steady(T_tank_w=45.0, T0=7.0, Q_ref_tank=8000.0)
    slow = model.analyze_steady(T_tank_w=45.0, T0=7.0, Q_ref_tank=8000.0, m_dot_w=0.2)
    assert rated["T_tank_w [°C]"] == 45.0
    assert rated["dT_ref_tank [K]"] == pytest.approx(8000.0 / model.K_tank_hx, rel=1e-6)
    assert slow["C_w_tank [W/K]"] == pytest.approx(0.2 * c_w) and slow["dT_ref_tank [K]"] > rated["dT_ref_tank [K]"]
    # No circulation pump: the input is the compressor and the outdoor fan.
    assert rated["E_tot [W]"] == pytest.approx(rated["E_cmp [W]"] + rated["E_ou_fan [W]"], rel=1e-12)


# ---------------------------------------------------------------------------
# failure-reason-semantics.rst: the point at the speed ceiling
# ---------------------------------------------------------------------------


def test_every_request_above_the_speed_ceiling_point_reports_the_compressor(
    reasons_page: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    delivered, rps = _sentence(
        reasons_page,
        "(an 8 kW R290 ASHPB against a 55 °C tank at −12 °C outdoor air delivers {} W at ``rps_max`` ({} rev/s) for "
        'a request of 12, 20 or 40 kW alike, and reports ``"compressor"`` for all three, although the 40 kW request '
        "was first refused by the pressure-ratio ceiling);",
    )
    model = _boiler(hp_capacity=8000.0, ref="R290")
    first_refusal = {}
    reduction = envelope.duty_reduction_binding

    def spy(result, bindings=None):
        first_refusal.setdefault(request, result.get("failure_reason"))
        return reduction(result, bindings)

    monkeypatch.setattr(envelope, "duty_reduction_binding", spy)
    for request in (12000.0, 20000.0, 40000.0):
        row = model.analyze_steady(T_tank_w=55.0, T0=-12.0, Q_ref_tank=request)
        assert row["capacity_clamped"] == "max" and row["capacity_binding"] == "compressor", request
        _quotes(delivered, row["Q_ref_tank [W]"], f"failure-reason-semantics.rst, delivered at {request} W")
        assert row["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_max) and _value(rps) == model.rps_max
    assert first_refusal == {12000.0: "none", 20000.0: "none", 40000.0: "pr_above_max"}
