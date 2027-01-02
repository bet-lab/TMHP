"""Sentences of the model pages that said something the code does not do, as the pages now say it.

Each test reads its sentence off the page (:mod:`tests._docs_figures`) and checks what it says on the model:

* the make-up of ``prevent_simultaneous_flow`` (``concepts/shared/tank.rst``);
* the fans' power at their rated flow and the fans' largest airflow (``ashp.rst``, ``gshp.rst``,
  ``getting-started/minimal-input.rst``; the ASHPB fan is in ``tests/test_docs_air_ashpb_page.py``);
* the outdoor humidity a call without one uses (``concepts/shared/frost.rst``);
* the constant ground-loop flow and where the loop pump's heat goes (``concepts/shared/ground-flow.rst``);
* the rise of the boilers' tank circulation at the rating point (``validation/defaults.rst``);
* the default indoor airflow, how far the refrigerant stands from the room air at it, and the ceiling of the default
  ASHP (``validation/defaults.rst``);
* the heat and the input of the GSHP across the indoor approaches at the highest speed (``gshp.rst``);
* where the water-source boiler's reduced-duty cap is evaluated, and what it is where the reduced duty is withheld
  there (``wshpb.rst``);
* the reduced-duty line and stop on a frosting outdoor coil (``condensing-limit-charging.rst``, ``frost.rst``);
* the duty searches, which need not reach the largest duty that runs (``results/failure-reasons.rst``,
  ``results/operating-limits.rst``, ``concepts/shared/discharge-limit.rst``, ``ashp.rst``).
"""

from __future__ import annotations

import contextlib
import inspect
import io
import re
import warnings
from pathlib import Path

import numpy as np
import pytest

import tmhp
from tests._docs_figures import flat, quotes, sentence, value
from tests.test_docs_limits_operating_page import (
    _FROST_LINE_CASE,
    _STRETCH_STEP,
    _line_terms,
    _r32_steps,
    _stop_of,
    _stretch_cycles,
)
from tmhp._opt_utils import OBJ_CAPACITY_LIMITED, OBJ_INFEASIBLE
from tmhp.compressor_envelope import (
    _REDUCTION_LADDER,
    _REDUCTION_REL_TOL,
    condensing_tank_cutout,
    condensing_tank_reach,
    smallest_duty_on_condensing_limit,
    steady_smallest_duty,
)
from tmhp.constants import c_w
from tmhp.defrost import RH_OUT_DEFAULT, humidity_ratio
from tmhp.ground_source_heat_pump import _IndoorSearch
from tmhp.hx_fan import calc_fan_power_from_dV_fan
from tmhp.source_fluid import GROUND_LOOP_FLUID_DEFAULT
from tmhp.standard_conditions import en14511_water_rise

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"


def _page(*parts: str) -> str:
    return (DOCS.joinpath(*parts)).read_text()


def _once(page: str, text: str) -> None:
    """``text`` is on the page exactly once (whitespace-insensitive)."""
    count = flat(page).count(flat(text))
    assert count == 1, f"on the page {count} times, not once: {text!r}"


def _quiet(build, *args, **kwargs):
    with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("ignore")
        return build(*args, **kwargs)


# ---------------------------------------------------------------------------
# The tank: prevent_simultaneous_flow
# ---------------------------------------------------------------------------

PSF = (
    "``prevent_simultaneous_flow=True`` acts on a tank kept full instead: a step that draws takes no make-up, and a "
    "step without a draw refills at ``dV_tank_w_in_refill`` until the tank is full, so the level varies; with "
    "``tank_always_full=False`` it changes nothing."
)


def _tank_rows(draw: float = 2e-4, **kwargs) -> tuple[tmhp.AirSourceHeatPumpBoiler, object]:
    """Eight 60 s steps of a boiler with a draw in the third and fourth (the compressor stays off: tank at 50 °C)."""
    model = _quiet(tmhp.AirSourceHeatPumpBoiler, **kwargs)
    draw = np.array([0.0, 0.0, draw, draw, 0.0, 0.0, 0.0, 0.0])
    rows = _quiet(model.analyze_dynamic, len(draw) * 60, 60, 50.0, draw, np.full(len(draw), 7.0))
    return model, rows


def test_prevent_simultaneous_flow_acts_on_a_tank_kept_full() -> None:
    _once(_page("concepts", "shared", "tank.rst"), PSF)
    refill = 1e-4  # 0.1 L/s: smaller than the drawn volume over a step, so the refill takes more than one step
    model, rows = _tank_rows(tank_always_full=True, prevent_simultaneous_flow=True, dV_tank_w_in_refill=refill)
    assert model.tank_always_full and model.prevent_simultaneous_flow
    drawing = rows["dV_tank_w_out [m3/s]"] > 0.0
    assert drawing.tolist() == [False, False, True, True, False, False, False, False]
    # A step that draws takes no make-up, and the level falls.
    assert (rows.loc[drawing, "dV_tank_w_in [m3/s]"] == 0.0).all()
    assert rows["tank_level [-]"][3] < rows["tank_level [-]"][2] < 1.0
    # A step without a draw refills at dV_tank_w_in_refill until the tank is full, then takes nothing.
    level = rows["tank_level [-]"].to_numpy()
    inflow = rows["dV_tank_w_in [m3/s]"].to_numpy()
    assert inflow[4] == pytest.approx(refill) and level[4] < 1.0
    full = int(np.argmax(level[4:] >= 1.0 - 1e-12)) + 4
    assert full > 4 and level[full] == pytest.approx(1.0)
    assert np.all(inflow[4:full] == pytest.approx(refill)) and 0.0 < inflow[full] <= refill
    assert np.all(inflow[full + 1 :] == 0.0)
    # Without the option the tank kept full stays full: the make-up replaces the draw in the same step.
    _, kept = _tank_rows(tank_always_full=True, dV_tank_w_in_refill=refill)
    # (a tank whose level cannot vary reports no level)
    assert "tank_level [-]" not in kept.columns
    assert np.allclose(kept["dV_tank_w_in [m3/s]"], kept["dV_tank_w_out [m3/s]"])
    # With tank_always_full=False it changes nothing: the refill valve, opened at a level of 0.95 by the first draw,
    # refills during the second draw too, with the option as without it.
    variable = dict(tank_always_full=False, dV_tank_w_in_refill=refill, tank_level_lower_bound=0.95)
    _, varying = _tank_rows(prevent_simultaneous_flow=True, **variable)
    _, plain = _tank_rows(**variable)
    assert varying["tank_level [-]"].lt(0.95).any()
    both = (varying["dV_tank_w_in [m3/s]"] > 0.0) & (varying["dV_tank_w_out [m3/s]"] > 0.0)
    assert both.any()  # make-up while drawing
    for key in ("tank_level [-]", "dV_tank_w_in [m3/s]", "dV_tank_w_out [m3/s]", "T_tank_w [°C]"):
        assert np.array_equal(varying[key].to_numpy(), plain[key].to_numpy(), equal_nan=True), key


# ---------------------------------------------------------------------------
# Fans: the power at the rated flow, the largest airflow
# ---------------------------------------------------------------------------

ASHP_FAN = (
    "Each fan's rated power is stated at its rated flow, which is also its largest flow unless "
    "``dV_*_fan_a_max`` is given. The default fan curve draws {} of the rated power at the rated flow and less below "
    "it."
)
GSHP_FAN = (
    "The indoor fan's rated power ``E_iu_fan_rated`` is that airflow times ``dP_iu_fan_rated`` over "
    "``eta_iu_fan_rated`` ({} Pa and {}) unless the rated power is given itself, from a catalogue fan power, as "
    "``E_iu_fan_rated`` (the two ways together are refused). At that airflow the default fan curve draws {} of it."
)
ASHPB_FAN_AT_RATED = "At the rated flow the default curve draws {} of it."
ASHP_INDOOR_LARGEST = "The rated airflow is also the fan's largest airflow unless ``dV_iu_fan_a_max`` is given."
OUTDOOR_LARGEST = (
    "An airflow is also the fan's largest one unless you give a larger (``dV_ou_fan_a_max``, ``dV_iu_fan_a_max``; "
    "ASHPB: ``dV_fan_a_max``); the fan modulates down to {} % of it."
)


def _drawn(dV: float, params: dict, curve: dict, rated: float) -> float:
    return calc_fan_power_from_dV_fan(dV, params, curve) / rated


def _constant_fans_at_rated(cls, **fans) -> object:
    """``cls`` with each named fan held at its rated flow (``min == max == rated``)."""
    default = _quiet(cls)
    kwargs = {}
    for fan in fans:
        rated = getattr(default, f"dV_{fan}_a_rated")
        kwargs.update({f"dV_{fan}_a_rated": rated, f"dV_{fan}_a_min": rated, f"dV_{fan}_a_max": rated})
    return _quiet(cls, **kwargs)


def test_the_fan_curves_draw_less_than_the_rated_power_at_the_rated_flow() -> None:
    (ashp_cell,) = sentence(_page("concepts", "models", "ashp.rst"), ASHP_FAN)
    dP, eta, gshp_cell = sentence(_page("concepts", "models", "gshp.rst"), GSHP_FAN)
    # The pages tell the figure from the rated power itself: what the fix was about.
    assert value(ashp_cell) < 1.0 and value(gshp_cell) < 1.0
    ashp = _quiet(tmhp.AirSourceHeatPump)
    for rated_flow, params, curve, rated, name in (
        (ashp.dV_iu_fan_a_rated, ashp.fan_params_iu, ashp.vsd_coeffs_iu, ashp.E_iu_fan_rated, "ASHP indoor"),
        (ashp.dV_ou_fan_a_rated, ashp.fan_params_ou, ashp.vsd_coeffs_ou, ashp.E_ou_fan_rated, "ASHP outdoor"),
    ):
        at_rated = _drawn(rated_flow, params, curve, rated)
        quotes(ashp_cell, at_rated, f"{name} fan power at the rated flow over the rated power")
        assert at_rated != 1.0
        assert _drawn(0.5 * rated_flow, params, curve, rated) < at_rated  # "less below it"
    gshp = _quiet(tmhp.GroundSourceHeatPump)
    at_rated = _drawn(gshp.dV_iu_fan_a_rated, gshp.fan_params_iu, gshp.vsd_coeffs_iu, gshp.E_iu_fan_rated)
    quotes(gshp_cell, at_rated, "GSHP indoor fan power at the rated airflow over E_iu_fan_rated")
    assert at_rated != 1.0
    # GSHP's rated power: that airflow times dP over eta, or given itself; not both.
    assert (value(dP), value(eta)) == (gshp.dP_iu_fan_rated, gshp.eta_iu_fan_rated) == (60.0, 0.6)
    assert gshp.E_iu_fan_rated == pytest.approx(gshp.dV_iu_fan_a_rated * value(dP) / value(eta), rel=1e-12)
    given = _quiet(tmhp.GroundSourceHeatPump, E_iu_fan_rated=123.0)
    assert given.E_iu_fan_rated == 123.0
    with pytest.raises(ValueError):
        _quiet(tmhp.GroundSourceHeatPump, E_iu_fan_rated=123.0, dP_iu_fan_rated=80.0)
    # What a running unit draws: fans held at the rated flow report that share of the rated power in the row.
    ashp = _constant_fans_at_rated(tmhp.AirSourceHeatPump, iu_fan=1, ou_fan=1)
    row = _quiet(ashp.analyze_steady, -2000.0, 7.0, 20.0, verbose=False, postprocess=False)
    assert row["failure_reason"] == "none"
    quotes(ashp_cell, row["E_iu_fan [W]"] / ashp.E_iu_fan_rated, "ASHP indoor fan of a run at the rated flow")
    quotes(ashp_cell, row["E_ou_fan [W]"] / ashp.E_ou_fan_rated, "ASHP outdoor fan of a run at the rated flow")
    gshp = _constant_fans_at_rated(tmhp.GroundSourceHeatPump, iu_fan=1)
    row = _quiet(gshp.analyze_steady, -3000.0, 0.0, 20.0)
    assert row["failure_reason"] == "none"
    quotes(gshp_cell, row["E_iu_fan [W]"] / gshp.E_iu_fan_rated, "GSHP indoor fan of a run at the rated airflow")
    (ashpb_cell,) = sentence(_page("concepts", "models", "ashpb.rst"), ASHPB_FAN_AT_RATED)
    ashpb = _constant_fans_at_rated(tmhp.AirSourceHeatPumpBoiler, fan=1)
    row = _quiet(ashpb.analyze_steady, 50.0, 7.0, 6000.0)
    assert row["failure_reason"] == "none"
    quotes(ashpb_cell, row["E_ou_fan [W]"] / ashpb.E_fan_rated, "ASHPB outdoor fan of a run at the rated flow")


def test_the_rated_airflow_is_the_largest_unless_a_largest_one_is_given() -> None:
    sentence(_page("concepts", "models", "ashp.rst"), ASHP_FAN)
    _once(_page("concepts", "models", "ashp.rst"), ASHP_INDOOR_LARGEST)
    (floor,) = sentence(_page("getting-started", "minimal-input.rst"), OUTDOOR_LARGEST)
    ashp = _quiet(tmhp.AirSourceHeatPump)
    ashpb = _quiet(tmhp.AirSourceHeatPumpBoiler)
    # By default the largest airflow is the rated one.
    assert ashp.dV_iu_fan_a_max == ashp.dV_iu_fan_a_rated
    assert ashp.dV_ou_fan_a_max == ashp.dV_ou_fan_a_rated
    assert ashpb.dV_fan_a_max == ashpb.dV_fan_a_rated
    # "the fan modulates down to 15 % of it"
    assert ashp.dV_ou_fan_a_min == pytest.approx(value(floor) / 100.0 * ashp.dV_ou_fan_a_rated)
    assert ashpb.dV_fan_a_min == pytest.approx(value(floor) / 100.0 * ashpb.dV_fan_a_rated)
    # A larger one given is taken as given with the default fan curve.
    larger = _quiet(
        tmhp.AirSourceHeatPump,
        dV_iu_fan_a_max=1.2 * ashp.dV_iu_fan_a_rated,
        dV_ou_fan_a_max=1.3 * ashp.dV_ou_fan_a_rated,
    )
    assert larger.dV_iu_fan_a_rated == ashp.dV_iu_fan_a_rated
    assert larger.dV_iu_fan_a_max == pytest.approx(1.2 * ashp.dV_iu_fan_a_rated)
    assert larger.dV_ou_fan_a_max == pytest.approx(1.3 * ashp.dV_ou_fan_a_rated)
    boiler = _quiet(tmhp.AirSourceHeatPumpBoiler, dV_fan_a_max=1.2 * ashpb.dV_fan_a_rated)
    assert boiler.dV_fan_a_max == pytest.approx(1.2 * ashpb.dV_fan_a_rated)
    # So is a smaller one: the largest airflow is then below the rated one.
    smaller = _quiet(
        tmhp.AirSourceHeatPump,
        dV_iu_fan_a_max=0.8 * ashp.dV_iu_fan_a_rated,
        dV_ou_fan_a_max=0.8 * ashp.dV_ou_fan_a_rated,
    )
    assert smaller.dV_iu_fan_a_max == pytest.approx(0.8 * ashp.dV_iu_fan_a_rated)
    assert smaller.dV_ou_fan_a_max == pytest.approx(0.8 * ashp.dV_ou_fan_a_rated)
    assert smaller.dV_iu_fan_a_max < smaller.dV_iu_fan_a_rated and smaller.dV_ou_fan_a_max < smaller.dV_ou_fan_a_rated


# ---------------------------------------------------------------------------
# The outdoor humidity of a call that gives none (frost page, checked on the ASHP)
# ---------------------------------------------------------------------------

HUMIDITY = (
    "Without it the model uses the ``RH_out`` of its :class:`tmhp.DefrostModel`, {} % by default, the humidity of the "
    "EN 14511 rating condition A2 (dry bulb {} °C, wet bulb {} °C)."
)


def test_a_call_without_a_humidity_uses_the_defrost_models() -> None:
    from CoolProp.HumidAirProp import HAPropsSI

    percent, dry, wet = sentence(_page("concepts", "shared", "frost.rst"), HUMIDITY)
    assert value(percent) / 100.0 == RH_OUT_DEFAULT == tmhp.DefrostModel().RH_out
    # A2 of EN 14511: dry bulb 2 °C, wet bulb 1 °C at sea level is the 84 %.
    rh_a2 = HAPropsSI("R", "T", value(dry) + 273.15, "B", value(wet) + 273.15, "P", 101325.0)
    quotes(percent, 100.0 * rh_a2, "relative humidity of A2")
    assert (value(dry), value(wet)) == (2.0, 1.0)
    point = dict(Q_r_iu=-2000.0, T0=2.0, T_a_room=20.0)
    for model, rh in (
        (_quiet(tmhp.AirSourceHeatPump), RH_OUT_DEFAULT),
        (_quiet(tmhp.AirSourceHeatPump, defrost=tmhp.DefrostModel(RH_out=0.6)), 0.6),
    ):
        row = _quiet(model.analyze_steady, **point, verbose=False, postprocess=False)
        assert row["w_ou_a_in [kg/kg]"] == pytest.approx(humidity_ratio(point["T0"], rh), rel=1e-12)
        # A run without RH_out_schedule too.
        rows = _quiet(model.analyze_dynamic, 7200, 3600, np.full(2, -2000.0), np.full(2, 2.0), np.full(2, 20.0))
        assert np.allclose(rows["w_ou_a_in [kg/kg]"], humidity_ratio(2.0, rh), rtol=1e-12)
    # The frost page is shared by both air-source models: the boiler reads the same default.
    for model, rh in (
        (_quiet(tmhp.AirSourceHeatPumpBoiler), RH_OUT_DEFAULT),
        (_quiet(tmhp.AirSourceHeatPumpBoiler, defrost=tmhp.DefrostModel(RH_out=0.6)), 0.6),
    ):
        row = _quiet(model.analyze_steady, T_tank_w=45.0, T0=2.0, Q_ref_tank=8000.0)
        assert row["w_ou_a_in [kg/kg]"] == pytest.approx(humidity_ratio(2.0, rh), rel=1e-12)


# ---------------------------------------------------------------------------
# Ground loop: the constant flow and the pump's heat
# ---------------------------------------------------------------------------

CONSTANT_FLOW = (
    '``ground_flow_control="constant"`` runs the loop at ``ground_flow_constant_lpm`` (by default '
    "``ground_flow_ref_lpm``) of the loop liquid ``source_fluid``, {} % ethylene glycol by default."
)
PUMP_HEAT = "Constant pump efficiency is assumed; pump electrical input heats the loop liquid, as in the default model."
#: A running point of each ground-source family: heating water at 50 °C, heating a 20 °C room at 3 kW.
_GROUND_RUNS = (
    (tmhp.GroundSourceHeatPumpBoiler, lambda model: _quiet(model.analyze_steady, 50.0, 10.0, model.hp_capacity)),
    (tmhp.GroundSourceHeatPump, lambda model: _quiet(model.analyze_steady, -3000.0, 0.0, 20.0)),
)


def test_the_constant_flow_is_the_constant_flow_of_the_loop_liquid() -> None:
    (percent,) = sentence(_page("concepts", "shared", "ground-flow.rst"), CONSTANT_FLOW)
    assert f"MEG-{percent}%" == GROUND_LOOP_FLUID_DEFAULT  # MEG: ethylene glycol
    for cls in (tmhp.GroundSourceHeatPump, tmhp.GroundSourceHeatPumpBoiler):
        model = _quiet(cls)
        assert model.ground_flow_control == "constant"
        assert model.source_fluid.name == GROUND_LOOP_FLUID_DEFAULT
        assert model.ground_flow_constant_lpm == model.ground_flow_ref_lpm
    for cls, run in _GROUND_RUNS:
        default = _quiet(cls)
        for model in (default, _quiet(cls, ground_flow_constant_lpm=0.8 * default.ground_flow_ref_lpm)):
            row = run(model)
            assert row["failure_reason"] == "none" and row["ground_flow_control"] == "constant"
            assert row["dV_bhe_f [m3/s]"] == pytest.approx(model.ground_flow_constant_lpm / 60000.0, rel=1e-9)
        assert model.ground_flow_constant_lpm != model.ground_flow_ref_lpm


def test_the_pump_heat_goes_into_the_loop_liquid() -> None:
    _once(_page("concepts", "shared", "ground-flow.rst"), PUMP_HEAT)
    for cls, run in _GROUND_RUNS:
        for model in (_quiet(cls), _quiet(cls, hydraulic_pump=True)):
            row = run(model)
            assert row["failure_reason"] == "none" and row["E_pmp [W]"] > 0.0
            # The ground gives the evaporator's heat less the pump's: the pump heat is in the loop liquid.
            assert row["Q_bhe [W]"] == pytest.approx(row["Q_ref_ground [W]"] - row["E_pmp [W]"], rel=1e-12)
        assert row["E_pmp [W]"] != model.E_pmp  # the hydraulic pump's power, from the pressure loss


# ---------------------------------------------------------------------------
# Boilers: the rise of the tank circulation
# ---------------------------------------------------------------------------

RISE = (
    "The pump carries the nameplate duty at a rise ``dT_w_rated`` of {} K, the rise of the EN 14511 30/35 °C rating, "
    "whatever the rating condition."
)


def test_the_circulation_rise_does_not_follow_the_rating_condition() -> None:
    page = _page("validation", "defaults.rst")
    (rise,) = sentence(page, RISE)
    assert value(rise) == en14511_water_rise(35.0) < en14511_water_rise(55.0)
    for cls in (tmhp.AirSourceHeatPumpBoiler, tmhp.GroundSourceHeatPumpBoiler, tmhp.WaterSourceHeatPumpBoiler):
        assert inspect.signature(cls).parameters["dT_w_rated"].default == value(rise)
    model = _quiet(tmhp.AirSourceHeatPumpBoiler)
    rated = model.rated_condition
    assert "A7/W55" in rated.standard and rated.source.T_in_C == 7.0
    assert model.m_dot_w_rated == pytest.approx(model.hp_capacity / (c_w * value(rise)), rel=1e-12)
    # The rating point's water enters at the leaving 55 °C less 5 K, not less the standard's 8 K.
    assert rated.load.T_in_C == pytest.approx(55.0 - value(rise))


# ---------------------------------------------------------------------------
# ASHP: the default indoor airflow, the approach it takes and the ceiling
# ---------------------------------------------------------------------------

INDOOR_AIR = (
    "Among units rated in cooling, the larger a wall-mounted one, the less air the default law gives it per kilowatt "
    "of nameplate: {} m³/h at {} kW, {} at {} kW and {} at {} kW. A floor-standing one has {} at any size."
)
INDOOR_APPROACH = (
    "from the room air at nameplate capacity: {} K at {} kW, {} K at {} kW and {} K at {} kW, and {} to {} K for the "
    "floor-standing units (a wall-mounted {} kW unit condenses at {} °C in a {} °C room and evaporates at {} °C in a "
    "{} °C one). An ASHP of that size evaporates at {} °C there at the default room humidity, where part of the duty is "
    "latent."
)
DEFAULT_UNIT_CEILING = (
    "the ceiling of the default {} kW unit is {} kW at {}/{} °C, where a coil is at the edge of the search, and {} kW "
    "at {}/{} °C ({} kW with the coil dry), where the compressor sets it."
)
#: Outdoor and room air [°C] at the rating points in heating and in cooling (ISO 5151 H1 and T1).
HEATING_POINT, COOLING_POINT = (7.0, 20.0), (35.0, 27.0)


def _nameplate_state(capacity_kW: float, RH_room: float | None = 0.0, **kwargs) -> tuple[float, float, float]:
    """Airflow [m³/h per kW] of a default ASHP, and its condensing and evaporating temperatures at nameplate, the
    latter with the dry coil the rated state is solved with, unless ``RH_room`` says otherwise."""
    model = _quiet(tmhp.AirSourceHeatPump, hp_capacity=1e3 * capacity_kW, **kwargs)
    heating, cooling = (
        _quiet(model.analyze_steady, sign * 1e3 * capacity_kW, T0, room, RH_room=RH_room)
        for sign, (T0, room) in ((-1.0, HEATING_POINT), (1.0, COOLING_POINT))
    )
    assert heating["failure_reason"] == cooling["failure_reason"] == "none"
    airflow = 3600.0 * model.dV_iu_fan_a_rated / capacity_kW
    return airflow, heating["T_ref_cond_sat_v [°C]"], cooling["T_ref_evap_sat [°C]"]


def test_the_default_indoor_airflow_and_the_approach_it_takes() -> None:
    page = _page("validation", "defaults.rst")
    *wall_air, floor_air = sentence(page, INDOOR_AIR)
    *wall, floor_low, floor_high, size, condensing, warm, evaporating, cool, humid = sentence(page, INDOOR_APPROACH)
    assert (value(warm), value(cool)) == (HEATING_POINT[1], COOLING_POINT[1])
    for airflow, at_air, approach, at_approach in zip(
        wall_air[::2], wall_air[1::2], wall[::2], wall[1::2], strict=True
    ):
        assert at_air == at_approach
        per_kW, T_cond, T_evap = _nameplate_state(value(at_air))
        quotes(airflow, per_kW, f"m³/h per kW, wall-mounted, {at_air} kW")
        quotes(approach, T_cond - value(warm), f"condensing above the room air, {at_air} kW")
        quotes(approach, value(cool) - T_evap, f"evaporating below the room air, {at_air} kW")
    floor = []
    for capacity in (1.5, 9.0, 50.0):
        per_kW, T_cond, T_evap = _nameplate_state(capacity, indoor_unit_type="floor_standing")
        quotes(floor_air, per_kW, f"m³/h per kW, floor-standing, {capacity} kW")
        floor += [T_cond - value(warm), value(cool) - T_evap]
    quotes(floor_low, min(floor), "nearest, floor-standing")
    quotes(floor_high, max(floor), "farthest, floor-standing")
    _, T_cond, T_evap = _nameplate_state(value(size))
    quotes(condensing, T_cond, f"condensing temperature, {size} kW")
    quotes(evaporating, T_evap, f"evaporating temperature, {size} kW")
    quotes(humid, _nameplate_state(value(size), RH_room=None)[2], f"evaporating at the default humidity, {size} kW")


def test_the_ceiling_of_the_default_split_unit() -> None:
    capacity, heating, *warm, cooling, hot, room, dry = sentence(
        _page("validation", "defaults.rst"), DEFAULT_UNIT_CEILING
    )
    model = _quiet(tmhp.AirSourceHeatPump, hp_capacity=1e3 * value(capacity))
    for sign, ceiling, point, RH_room, binding in (
        (-1.0, heating, warm, None, "cycle"),
        (1.0, cooling, (hot, room), None, "compressor"),
        (1.0, dry, (hot, room), 0.0, "compressor"),
    ):
        row = _quiet(model.analyze_steady, sign * 4e3 * value(capacity), *map(value, point), RH_room=RH_room)
        assert (row["capacity_clamped"], row["capacity_binding"]) == ("max", binding)
        quotes(ceiling, abs(row["Q_ref_iu [W]"]) / 1e3, f"ceiling at {'/'.join(point)} °C, RH_room={RH_room} [kW]")


# ---------------------------------------------------------------------------
# GSHP: the heat at the highest speed across the indoor approaches
# ---------------------------------------------------------------------------

GSHP_CEILING = (
    "Heat within {} % of the largest counts as the same ceiling, and among those candidates the one of least total "
    "input is reported, normally with the fan in the upper part of its range. The tolerance matters in heating, where "
    "the delivered heat varies by about two percent at most across the approaches the fan can serve while the "
    "electrical input varies several times as much. In cooling the heat varies more than the input."
)


@pytest.mark.parametrize(
    ("capacity", "ref", "mode", "wall", "room"),
    [
        (4e3, "R32", "heating", 5.0, 20.0),
        (4e3, "R32", "heating", 2.0, 20.0),
        (1.5e3, "R32", "heating", 0.0, 24.0),
        (1.5e3, "R32", "heating", 0.0, 18.0),
        (1e3, "R1234yf", "heating", 0.0, 24.0),  # of eleven refrigerants and units of 1 to 30 kW, varies most
        (2.5e3, "R32", "cooling", 25.0, 27.0),
        (4e3, "R32", "cooling", 34.0, 27.0),
        (2.5e3, "R410A", "cooling", 25.0, 30.0),  # the heat varies 1.5 times as much as the input
        (1.5e3, "R134a", "cooling", 36.0, 22.0),
        (1.5e3, "R407C", "cooling", 40.0, 24.0),  # the least airflow
    ],
)
def test_the_ground_source_heat_at_the_highest_speed_over_the_airflows(
    capacity: float, ref: str, mode: str, wall: float, room: float
) -> None:
    (same,) = sentence(_page("concepts", "models", "gshp.rst"), GSHP_CEILING)
    model = _quiet(tmhp.GroundSourceHeatPump, hp_capacity=capacity, ref=ref)
    assert value(same) == pytest.approx(100.0 * model._CEILING_HEAT_RTOL)
    request = 3.0 * capacity * (-1.0 if mode == "heating" else 1.0)
    reported = _quiet(model.analyze_steady, request, wall, room, T_bhe_wall=wall)
    assert (reported["capacity_clamped"], reported["capacity_binding"]) == ("max", "compressor")
    middle = 0.5 * (model.dV_iu_fan_a_min + model.dV_iu_fan_a_max)
    assert middle < reported["dV_iu_a [m3/s]"] <= 1.0001 * model.dV_iu_fan_a_max
    search = _IndoorSearch(model, request, wall, room, 273.15 + wall)
    rows = [
        row
        for approach in np.linspace(model.indoor_approach_min_K, model.indoor_approach_max_K, 161)
        for objective, _, row in [_quiet(search.entry, float(approach))]
        if row is not None and OBJ_CAPACITY_LIMITED <= objective < OBJ_INFEASIBLE
    ]
    assert len(rows) >= 2 and all(row["capacity_clamped"] == "max" for row in rows)
    heat, power = (
        100.0 * (1.0 - min(abs(row[key]) for row in rows) / max(abs(row[key]) for row in rows))
        for key in ("Q_ref_iu [W]", "E_tot [W]")
    )
    if mode == "heating":
        assert heat < 2.5 and power > 3.5 * heat  # the input of R1234yf varies 3.6 times as much as its heat
        assert ref != "R1234yf" or heat > 1.5  # "about two percent"
    else:
        assert heat > 1.4 * power


# ---------------------------------------------------------------------------
# WSHPB: where the reduced-duty cap is evaluated
# ---------------------------------------------------------------------------

WSHPB_CAP = (
    "the constructor caps the set points at the end of that charge for one source temperature: that of ``Ts``, also when "
    "you pass a schedule."
)


WSHPB_COLD_CAP = (
    "With ``Ts`` at {} °C or colder the freezing limit of the loop water withholds the reduced duty, and the cap is the "
    "*cut-out*, the tank temperature at which the nameplate duty meets the condensing limit. That cap holds in the whole "
    "run, so for warmer water in ``T_source_w_schedule`` give a ``Ts`` typical of it."
)
WSHPB_COIL_APPROACH = (
    "The loop liquid is colder than the source water by the coil's approach. With ``Ts`` from {} to {} °C with R290, and "
    "from {} to {} °C with R32, the higher cap therefore stands although steps on water at ``Ts`` are withheld, and the "
    "tank is held at the cut-out."
)
#: The charging page says the same of the cap.
WITHHELD_CAP = (
    "Where the reduced duty is withheld at that reference (*Where it applies*), as for the WSHPB with ``Ts`` at {} °C or "
    'colder, the cap is the nameplate cut-out, and the unit charges as with ``"stop"`` on every source, warmer ones '
    "included."
)


def test_the_water_source_cap_is_the_cut_out_where_the_loop_liquid_at_Ts_withholds_the_charge() -> None:
    (coldest,) = sentence(_page("concepts", "models", "wshpb.rst"), WSHPB_COLD_CAP)
    assert sentence(_page("concepts", "shared", "condensing-limit-charging.rst"), WITHHELD_CAP) == [coldest]
    for ref, asked in (("R290", 72.0), ("R32", 65.0)):
        for Ts, capped in ((value(coldest) - 2.0, True), (value(coldest), True), (value(coldest) + 1.0, False)):
            model = _quiet(tmhp.WaterSourceHeatPumpBoiler, ref=ref, Ts=Ts, T_tank_w_upper_bound=asked)
            above = model.T_tank_w_upper_bound - condensing_tank_cutout(model)
            assert above == pytest.approx(0.0, abs=1e-9) if capped else above > 3.0, (ref, Ts)


def test_the_water_just_above_that_Ts_on_which_steps_are_withheld_below_the_higher_cap() -> None:
    """The figures are the coldest and the warmest such water. 0.05 K below the coldest the cap is the cut-out, and
    0.05 K above it the higher one; 0.05 K below the warmest the steps are withheld, and 0.05 K above it they charge
    on."""
    r290_from, r290_to, r32_from, r32_to = sentence(_page("concepts", "models", "wshpb.rst"), WSHPB_COIL_APPROACH)
    (cold,) = sentence(_page("concepts", "models", "wshpb.rst"), WSHPB_COLD_CAP)
    assert value(cold) < min(value(r290_from), value(r32_from))
    for coldest, ref, asked in ((r290_from, "R290", 72.0), (r32_from, "R32", 65.0)):
        for Ts, capped in ((value(coldest) - 0.05, True), (value(coldest) + 0.05, False)):
            model = _quiet(tmhp.WaterSourceHeatPumpBoiler, ref=ref, Ts=Ts, T_tank_w_upper_bound=asked)
            above = model.T_tank_w_upper_bound - condensing_tank_cutout(model)
            assert above == pytest.approx(0.0, abs=1e-9) if capped else above > 3.0, (ref, Ts)
    for warmest, ref, asked in ((r290_to, "R290", 72.0), (r32_to, "R32", 65.0)):
        for Ts, held in ((value(warmest) - 0.05, True), (value(warmest) + 0.05, False)):
            band = dict(T_tank_w_lower_bound=asked - 2.0, T_tank_w_upper_bound=asked)  # called from the start
            model = _quiet(tmhp.WaterSourceHeatPumpBoiler, ref=ref, Ts=Ts, **band)
            cut_out = condensing_tank_cutout(model)
            assert model.T_tank_w_upper_bound > cut_out + 3.0, (ref, Ts)
            n = 6
            df = _quiet(model.analyze_dynamic, n * 600.0, 600.0, cut_out - 1.0, np.zeros(n), np.full(n, 10.0))
            withheld = df["reduced_duty_withheld"].dropna()
            hottest = df["T_tank_w [°C]"].max()
            if held:
                assert set(withheld) == {"source_fluid_freezing"}, (ref, Ts)
                assert hottest == pytest.approx(cut_out, abs=0.01), (ref, Ts)
            else:
                assert withheld.empty and hottest > cut_out + 1.0, (ref, Ts)


def test_the_water_source_cap_is_evaluated_with_the_loop_liquid_at_Ts() -> None:
    _once(_page("concepts", "models", "wshpb.rst"), WSHPB_CAP)
    assert "``analyze_steady(T_source=Ts)``" not in flat(_page("concepts", "models", "wshpb.rst"))
    caps = []
    for Ts in (6.0, 16.0):
        model = _quiet(
            tmhp.WaterSourceHeatPumpBoiler,
            Ts=Ts,
            condensing_limit_control="reduce_duty",
            T_tank_w_lower_bound=70.0,
            T_tank_w_upper_bound=74.0,
        )
        assert model.charge_limit_reference_C == model.Ts == Ts
        # analyze_steady's T_source is the loop liquid entering the heat pump.
        row = _quiet(model.analyze_steady, 60.0, Ts, model.hp_capacity)
        assert row["T_bhe_f_out [°C]"] == Ts
        # The cap: where the smallest continuous duty that analyze_steady finds at T_source=Ts meets the limit.
        floor = smallest_duty_on_condensing_limit(model, steady_smallest_duty(model, T_source=Ts))
        stop = condensing_tank_reach(model) - floor / model.K_tank_hx
        assert model.T_tank_w_setpoints_requested[1] > stop
        assert model.T_tank_w_upper_bound == pytest.approx(stop, abs=1e-9)
        caps.append(model.T_tank_w_upper_bound)
    assert caps[0] - caps[1] > 0.1  # a colder loop liquid gives a hotter cap


# ---------------------------------------------------------------------------
# ASHPB: reduced-duty charging on a frosting outdoor coil
# ---------------------------------------------------------------------------

#: The charging page: the two lines, and where the charge ends on each.
LINES_AND_ENDS = (
    'With the default frost correction (``DefrostModel(coil_temperature="evaporating")``) the line can lie below '
    "what ``analyze_steady`` delivers",
    "The charge ends at the hottest tank at which the compressor runs at the duty of the line of *The limit as a duty* "
    "(:func:`tmhp.compressor_envelope.smallest_duty_on_condensing_limit`). With ``Q_min`` for the duty there, that is "
    "``T_reach − Q_min / K_tank_hx`` without frost and ``T_reach − (Q_min + Q_defrost) / (m K_tank_hx)`` on a frosting "
    "coil's line.",
)
FROST_STATE = (
    "the line is straight only with one frost state. So the line holds one frost correction and one defrost heat "
    "over the whole stretch; the stretch's own cycles are solved with their own frost."
)
#: The charging page: the cap of ASHPB is the frost-free charging limit at the rating point's outdoor air.
LIMITS_CAP = (
    "the thermostat's cap is that limit at one stated reference: the rating point's outdoor air for ASHPB, without "
    "frost, the source at ``Ts`` for GSHPB and WSHPB"
)
#: Within this of ``T_cond_max`` a cycle is on the limit (the code's tolerance) [K].
_ON_LIMIT_K = 0.05


def test_the_reduced_duty_line_and_stop_with_and_without_frost() -> None:
    page = _page("concepts", "shared", "condensing-limit-charging.rst")
    for text in LINES_AND_ENDS:
        _once(page, text)
    # The frost state of the stretch is in the ASHPB's section of the frost page.
    frost = _page("concepts", "shared", "frost.rst")
    _once(frost, FROST_STATE)
    for text in (page, frost):
        assert "the frost of the cycle where it begins" not in flat(text)
    # Without frost (35 °C outdoor): the line K_tank_hx (T_reach - T), the stop T_reach - Q_min / K_tank_hx, and
    # analyze_steady delivers the line's duty at the middle of the stretch.
    warm, checked = _stretch_cycles(35.0)
    assert _line_terms(warm) == (1.0, 0.0)
    reach, K = condensing_tank_reach(warm), warm.K_tank_hx
    for T_C, asked, _ in checked:
        assert asked == pytest.approx(K * (reach - T_C), rel=1e-9)
    assert checked[2][0] == pytest.approx(_stop_of(warm)[0], abs=1e-9)
    T_mid, asked_mid, _ = checked[1]
    steady = _quiet(warm.analyze_steady, T_tank_w=T_mid, T0=35.0, Q_ref_tank=warm.hp_capacity)
    assert steady["Q_ref_tank [W]"] == pytest.approx(asked_mid, rel=2e-3)
    # On a frosting coil (R290, −3 °C): one m and one Q_defrost over the stretch, the stop with both, and the line
    # below the steady duty under the default frost correction.
    ref, capacity, T0 = _FROST_LINE_CASE
    frosting, checked = _stretch_cycles(T0, ref)
    assert frosting.hp_capacity == 1000.0 * capacity
    assert frosting.defrost.coil_temperature == tmhp.DefrostModel().coil_temperature == "evaporating"
    m, q_defrost = _line_terms(frosting)
    assert m < 1.0 and q_defrost > 0.0
    reach, K = condensing_tank_reach(frosting), frosting.K_tank_hx
    for T_C, asked, _ in checked:
        assert asked == pytest.approx(m * K * (reach - T_C) - q_defrost, rel=1e-9)
    floor = frosting._charge_stretch_cache[1]
    assert checked[2][0] == pytest.approx(reach - (floor + q_defrost) / (m * K), abs=1e-9)
    T_mid, asked_mid, _ = checked[1]
    steady = _quiet(frosting.analyze_steady, T_tank_w=T_mid, T0=T0, Q_ref_tank=frosting.hp_capacity)
    assert asked_mid < steady["Q_ref_tank [W]"]
    # The stretch's cycles, each with its own frost: at the limit or below it (below at the middle).
    for _, _, cycle in checked:
        assert cycle["T_ref_cond_sat_v [°C]"] < frosting.T_cond_max + _ON_LIMIT_K
    assert checked[1][2]["T_ref_cond_sat_v [°C]"] < frosting.T_cond_max - _ON_LIMIT_K
    # Without frost every cycle of the stretch is on the limit.
    for _, _, cycle in _stretch_cycles(35.0)[1]:
        assert abs(cycle["T_ref_cond_sat_v [°C]"] - warm.T_cond_max) < _ON_LIMIT_K
    # The cycles a frosting step runs on the limit carry their own frost, lighter than the line's.
    ran: list[dict] = []
    start, low, high = _STRETCH_STEP[ref]
    _r32_steps(low, high, T0, start, 1200.0, 1, 0.0, spy=lambda asked, cycle, T_C: ran.append(cycle), ref=ref)
    assert ran
    for cycle in ran:
        assert m < cycle["frost_capacity_factor [-]"] < 1.0
    # Without frost a step ends the charge at the stop T_reach − Q_min / K_tank_hx, with Q_min the smallest duty
    # analyze_steady finds the speed floor to deliver there (62.28 °C at 35 °C, below the 63.30 °C cap).
    floor_35 = smallest_duty_on_condensing_limit(warm, steady_smallest_duty(warm, T0=35.0))
    stop_35 = condensing_tank_reach(warm) - floor_35 / warm.K_tank_hx
    model, _, rows = _r32_steps(62.0, 65.0, 35.0, 61.0, 1200.0, 2, 0.0)
    assert stop_35 < model.T_tank_w_upper_bound
    assert rows[-1]["T_tank_w [°C]"] == pytest.approx(stop_35, abs=0.01)
    assert rows[-1]["hp_stop_reason"] == "condensing_limit"


def test_the_set_points_are_capped_without_frost_at_the_rating_point() -> None:
    _once(_page("concepts", "shared", "condensing-limit-charging.rst"), LIMITS_CAP)
    # A machine rated at −7 °C outdoor air, where the coil frosts: the cap is the frost-free stop there. (R290: with
    # its suction dry at the set superheat, no R32 cycle runs at the knee at −7 °C since #357.)
    _, low, high = _STRETCH_STEP["R290"]
    model = _quiet(
        tmhp.AirSourceHeatPumpBoiler,
        ref="R290",
        outdoor_wet_coil=False,
        condensing_limit_control="reduce_duty",
        rated_condition={"source_T_C": -7.0},
        T_tank_w_lower_bound=low,
        T_tank_w_upper_bound=high,
    )
    assert model.charge_limit_reference_C == -7.0
    reach, K = condensing_tank_reach(model), model.K_tank_hx
    # The same machine without a frost model: its smallest duty at −7 °C gives the cap.
    dry = _quiet(
        tmhp.AirSourceHeatPumpBoiler,
        ref="R290",
        outdoor_wet_coil=False,
        defrost=None,
        rated_condition={"source_T_C": -7.0},
    )
    frost_free = smallest_duty_on_condensing_limit(dry, steady_smallest_duty(dry, T0=-7.0))
    assert model.T_tank_w_upper_bound == pytest.approx(reach - frost_free / K, abs=1e-6)
    # A frosting step at that outdoor air stops elsewhere: the second formula.
    frosting, checked = _stretch_cycles(-7.0, "R290")
    m, q_defrost = _line_terms(frosting)
    assert abs(checked[2][0] - model.T_tank_w_upper_bound) > 0.01
    assert checked[2][0] == pytest.approx(reach - (frosting._charge_stretch_cache[1] + q_defrost) / (m * K), abs=1e-9)


# ---------------------------------------------------------------------------
# Duty searches: they need not reach the largest duty that runs
# ---------------------------------------------------------------------------

SEARCH = (
    "A boiler closes its search to {} % of the request, ``AirSourceHeatPump`` to {} % and ``GroundSourceHeatPump`` to "
    "{} %."
)
SEARCH_METHOD = (
    "A boiler refused by a limit that tightens with the duty (the pressure ratio, the condensing temperature, an "
    "outdoor coil that absorbs too little at its largest airflow) tries its smallest duty first, and stops there when "
    "such a limit refuses it too. Where none of the duties it tries runs and two neighbouring ones are refused by "
    "opposite limits, the upper by one a smaller duty cures and the lower by one a larger duty cures, it bisects "
    "between them and goes on from the first duty that runs there."
)
OFF_STATE = (
    "When the search finds no smaller duty that runs, the result is the off state with the request's own "
    "``failure_reason``; a boiler whose smallest duty tried is refused by the discharge or the condensing temperature "
    "reports ``discharge_temp_above_max`` or ``condensing_temp_above_max`` instead, since that limit keeps the unit "
    "off whatever stopped the larger duties."
)
FAILURE_PAGE_SEARCH_PHRASES = (
    OFF_STATE,
    "A boiler reports it when its search of smaller duties finds none that runs: otherwise it runs at the duty the "
    'search finds (``capacity_clamped == "max"``).',
    "return the **duty the search finds**",
    "The limits are not monotone in the duty, so that duty need not be the largest one that runs.",
    "a request that fails for a reason a smaller duty does not cure: ``cycle_invalid`` in most cases, "
    "``t_cond_below_t_in`` and ``optimizer_failed``.",
)
COUPLED_FLOW = (
    "any request that a GSHP or GSHPB cannot meet in the coupled ground-flow mode or with a given ``ground_flow_lpm`` "
    "(:doc:`/concepts/shared/ground-flow`). Above the speed ceiling the row has "
    '``failure_reason == "compressor_max_speed"``, ``capacity_clamped == "max"`` and ``capacity_binding`` ``None``;'
)
NO_CYCLE_BY_THE_LADDER = (
    "A boiler request refused with ``condensing_temp_above_max`` ends exactly on the limit instead; one with no cycle "
    "at all ends just below it, within that {} %."
)
NO_CYCLE_ON_THE_DISCHARGE_PAGE = (
    "It is reduced onto the condensing limit only: the R32 boiler at A{} against a {} °C tank runs at {} W, condensing "
    "at {} °C, for requests of {} to {} kW, and a request of {} kW, which has no cycle, ends just below the limit, at "
    "{} W and {} °C."
)
CONSTANT_FAN = (
    "A request the coil cannot carry is answered as for a variable fan: the unit runs at a smaller duty when its "
    'search finds one that runs (``capacity_clamped == "max"``). ASHPB runs at the duty its search of smaller duties '
    'finds the coil to carry (``capacity_binding == "outdoor_coil"``); ASHP and GSHP whose indoor fan is the constant '
    'one run at the duty the indoor coil carries (``capacity_binding == "cycle"``). A coil that evaporates carries any '
    "smaller request: at the smallest approach the superheat admits it has area to spare (:ref:`fixed-superheat`). A "
    "coil that condenses does not, and a request below the least it carries at its one airflow has no operating point: "
    'the unit is off with ``failure_reason == "hx_not_converged"``.'
)
FANS_PAGE_SEARCH_PHRASES = (CONSTANT_FAN,)
#: The boilers' duty search, on the discharge-limit page (*Answering a point outside the envelope*).
DISCHARGE_PAGE_SEARCH_PHRASES = (
    "The search tries a limited number of duties, and the limits do not all tighten with the duty.",
    "The duty it finds is one that runs. It is not always the largest one.",
    "When nothing runs, the off state carries the request's own reason, or ``discharge_temp_above_max`` or "
    "``condensing_temp_above_max`` when that limit refuses the smallest duty tried.",
    "otherwise at the duty the same search finds, whose heat then sets the run time and the step-average rates",
    "A step for which the search finds no duty that runs is an off step with the reason.",
)
LADDER = (
    "It is retried at {}/{}/{}/{}/{} % and the boundary is bisected to {} % of the request; the duty this search finds"
)
ASHP_CEILING = (
    "The ceiling is then the indoor coil's own limit, the largest duty it carries at its largest airflow and widest "
    "approach, if that duty runs; otherwise it is the duty a search below that limit finds: a ladder of smaller duties "
    "finds one whose least-lift point is an operating point, and a bisection closes on the limit above it, to {} %. "
    "In cooling with a wet indoor coil it also tries duties between rungs that are refused, so it can find a ceiling "
    "where no rung runs. The search does not try every duty between its rungs, and the envelope need not be monotone "
    "in the duty (below)."
)
#: Promises of the largest duty the pages made before.
PROMISES = (
    "largest duty that runs**",
    "only if no smaller duty runs either",
    "When no smaller duty runs",
    "runs at the largest duty its source",
    "runs at the largest duty the coil carries",
    "is the largest duty whose least-lift point",
    "GSHP and ASHP fail with",
    "the ceiling is the duty a search below the flat-out duty finds",
)


def test_the_duty_searches_need_not_reach_the_largest_duty() -> None:
    failure = _page("results", "failure-reasons.rst")
    limits = _page("results", "operating-limits.rst")
    fans = _page("concepts", "shared", "fans.rst")
    discharge = _page("concepts", "shared", "discharge-limit.rst")
    ashp_page = _page("concepts", "models", "ashp.rst")
    boiler, air, ground = sentence(failure, SEARCH)
    _once(failure, SEARCH_METHOD)
    for text in FAILURE_PAGE_SEARCH_PHRASES:
        _once(failure, text)
    for text in FANS_PAGE_SEARCH_PHRASES:
        _once(fans, text)
    for text in DISCHARGE_PAGE_SEARCH_PHRASES:
        _once(discharge, text)
    for text in PROMISES:
        for page in (failure, limits, fans, discharge, ashp_page):
            assert text not in flat(page), text
    # The search tolerances and the boilers' ladder are the code's.
    assert value(boiler) / 100.0 == _REDUCTION_REL_TOL
    assert value(air) / 100.0 == tmhp.AirSourceHeatPump._REDUCTION_REL_TOL
    gshp_tol = inspect.signature(tmhp.GroundSourceHeatPump._capacity_limited_operating_point).parameters["rel_tol"]
    assert value(ground) / 100.0 == gshp_tol.default
    *rungs, bisected = sentence(discharge, LADDER)
    assert tuple(value(r) / 100.0 for r in rungs) == _REDUCTION_LADDER
    assert value(bisected) / 100.0 == _REDUCTION_REL_TOL
    (ceiling_tol,) = sentence(ashp_page, ASHP_CEILING)
    assert (
        value(ceiling_tol) / 100.0
        == inspect.signature(tmhp.AirSourceHeatPump.max_capacity).parameters["rel_tol"].default
    )
    assert all(0.0 < f < 1.0 for f in tmhp.AirSourceHeatPump._CEILING_LADDER)
    # A boiler whose search lands below the largest duty that runs: GSHPB with a 15 rev/s floor through 100 W/K
    # asked for 8 kW runs at the duty its search finds, below a smaller request that runs as asked.
    small = _quiet(tmhp.GroundSourceHeatPumpBoiler, UA_ground=100.0, rps_min=15.0)
    found = _quiet(small.analyze_steady, 35.0, 10.0, 8000.0)
    asked = _quiet(small.analyze_steady, 35.0, 10.0, 2625.0)
    assert found["failure_reason"] == "none" and found["capacity_clamped"] == "max"
    assert asked["failure_reason"] == "none" and asked["capacity_clamped"] is None
    assert found["Q_ref_tank [W]"] < asked["Q_ref_tank [W]"] == pytest.approx(2625.0)
    assert re.search(r"need not be the largest one that runs", flat(failure))
    # The bisection: the duty found is none of the ladder's rungs, and 1 % of the request above it is refused.
    assert all(abs(found["Q_ref_tank [W]"] - f * 8000.0) > 1.0 for f in _REDUCTION_LADDER)
    above = _quiet(_own_solve(small), small, 35.0, 10.0, found["Q_ref_tank [W]"] + value(boiler) / 100.0 * 8000.0)
    assert above["failure_reason"] != "none"


def test_a_prescribed_ground_flow_is_not_reduced() -> None:
    _once(_page("results", "failure-reasons.rst"), COUPLED_FLOW)
    gshp, gshpb = _quiet(tmhp.GroundSourceHeatPump), _quiet(tmhp.GroundSourceHeatPumpBoiler)
    rows = (
        _quiet(gshp.analyze_steady, -20000.0, 0.0, 20.0, T_bhe_wall=10.0, ground_flow_lpm=15.0),
        _quiet(gshpb.analyze_steady, 55.0, 10.0, 40000.0, ground_flow_lpm=30.0),
    )
    for row in rows:
        assert not row["hp_is_on"] and row["failure_reason"] == "compressor_max_speed"
        assert row["capacity_clamped"] == "max" and row["capacity_binding"] is None
        assert np.isnan(row["Q_max [W]"])
    # The same boiler with its own flow runs at the largest duty instead.
    running = _quiet(gshpb.analyze_steady, 55.0, 10.0, 40000.0)
    assert running["hp_is_on"] and running["capacity_binding"] == "compressor"


def test_a_request_with_no_cycle_closes_on_the_condensing_limit_from_below() -> None:
    (step,) = sentence(_page("results", "failure-reasons.rst"), NO_CYCLE_BY_THE_LADDER)
    assert value(step) / 100.0 == _REDUCTION_REL_TOL
    model = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32")
    own = _own_solve(model)
    for request, reason in ((15000.0, "condensing_temp_above_max"), (40000.0, "cycle_invalid")):
        assert _quiet(own, model, 60.0, 10.0, request)["failure_reason"] == reason
    on_limit = _quiet(model.analyze_steady, 60.0, 10.0, 15000.0)
    below = _quiet(model.analyze_steady, 60.0, 10.0, 40000.0)
    assert on_limit["T_ref_cond_sat_v [°C]"] == pytest.approx(model.T_cond_max, abs=0.01)
    assert below["capacity_binding"] == on_limit["capacity_binding"] == "condensing_temperature"
    short = on_limit["Q_ref_tank [W]"] - below["Q_ref_tank [W]"]
    assert 0.0 < short <= value(step) / 100.0 * 40000.0
    # The same two cases in the duty search of the theory page: such a request is reduced as well.
    page = _page("concepts", "shared", "discharge-limit.rst")
    assert "no cycle at all is not reduced" not in flat(page)
    outdoor, tank, duty, dew, least, most, beyond, ends, just_below = sentence(page, NO_CYCLE_ON_THE_DISCHARGE_PAGE)
    assert (value(outdoor), value(tank), value(beyond)) == (10.0, 60.0, 40.0)
    for request in (value(least), value(most)):
        row = _quiet(model.analyze_steady, 60.0, 10.0, 1000.0 * request)
        quotes(duty.replace(",", ""), row["Q_ref_tank [W]"], f"duty on the limit, {request:g} kW asked")
        quotes(dew, row["T_ref_cond_sat_v [°C]"], f"condensing temperature, {request:g} kW asked")
    quotes(ends.replace(",", ""), below["Q_ref_tank [W]"], "duty of the request without a cycle")
    quotes(just_below, below["T_ref_cond_sat_v [°C]"], "condensing temperature of the request without a cycle")


def _own_solve(model):
    """``analyze_steady`` without the duty reduction it is wrapped in (:mod:`tmhp.operating_limits`)."""
    return type(model).analyze_steady.__wrapped__


def test_a_boiler_search_between_rungs_refused_by_different_limits() -> None:
    # R290 with a discharge limit of 108 degC: with the suction dry at the set superheat (#357) no default unit has a
    # duty that runs between two rungs refused for different reasons.
    model = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R290", T_dis_max=108.0)

    def own(*args) -> dict:  # a duty's own solve, without the search
        return _quiet(_own_solve(model), model, *args)

    _once(_page("results", "failure-reasons.rst"), SEARCH_METHOD)
    # 51 °C tank, −25 °C outdoor, 15 kW asked: no rung runs; the rungs of 25 % and 10 % are refused, the upper by the
    # pressure ratio (a smaller duty cures it) and the lower by the discharge (a larger duty cures it).
    request = 15000.0
    assert all(own(51.0, -25.0, f * request)["failure_reason"] != "none" for f in _REDUCTION_LADDER)
    upper, lower = (own(51.0, -25.0, f * request) for f in _REDUCTION_LADDER[-2:])
    assert upper["failure_reason"] == "pr_above_max" and lower["failure_reason"] == "discharge_temp_above_max"
    # Between them the search finds a duty that runs, and goes on from it: 1 % of the request above is refused.
    found = _quiet(model.analyze_steady, 51.0, -25.0, request)
    assert found["failure_reason"] == "none" and found["capacity_clamped"] == "max"
    assert _REDUCTION_LADDER[-1] * request < found["Q_ref_tank [W]"] < _REDUCTION_LADDER[-2] * request
    first = 0.5 * sum(f * request for f in _REDUCTION_LADDER[-2:])
    assert own(51.0, -25.0, first)["failure_reason"] == "none" and found["Q_ref_tank [W]"] > first
    assert own(51.0, -25.0, found["Q_ref_tank [W]"] + _REDUCTION_REL_TOL * request)["failure_reason"] != "none"
    # Against a 55 °C tank the smallest rung meets the pressure ratio too: the search stops there, and the off state
    # keeps the request's own reason.
    assert own(55.0, -25.0, request)["failure_reason"] == "pr_above_max"
    assert own(55.0, -25.0, _REDUCTION_LADDER[-1] * request)["failure_reason"] == "pr_above_max"
    off, tried = _searched(model, 55.0, -25.0, request)
    assert off["failure_reason"] == "pr_above_max" and off["Q_ref_tank [W]"] == 0.0
    assert tried == [_REDUCTION_LADDER[-1] * request]
    # It does not try below the smallest rung: at 51 °C and −25 °C, 37.5 kW asked, the rung of 3.75 kW meets the
    # pressure ratio and the unit is off, though 2.625 kW runs.
    off, tried = _searched(model, 51.0, -25.0, 37500.0)
    assert off["failure_reason"] == "pr_above_max" and off["Q_ref_tank [W]"] == 0.0
    assert tried == [_REDUCTION_LADDER[-1] * 37500.0]
    assert own(51.0, -25.0, 2625.0)["failure_reason"] == "none"


def _searched(model, *args) -> tuple[dict, list[float]]:
    """``analyze_steady``'s row and the duties its search of smaller duties solved, in order."""
    import tmhp.compressor_envelope as envelope

    tried: list[float] = []
    inner = envelope._reduce_to_envelope

    def spy(solve, request, *rest, **kwargs):
        def traced(q):
            tried.append(q)
            return solve(q)

        return inner(traced, request, *rest, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(envelope, "_reduce_to_envelope", spy)
        row = _quiet(model.analyze_steady, *args)
    return row, tried


def test_the_off_state_reason_when_the_smallest_duty_condenses_above_the_limit() -> None:
    _once(_page("results", "failure-reasons.rst"), OFF_STATE)
    model = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32")
    # 65 °C tank, −12 °C outdoor, 15 kW asked: the request's own solve meets the pressure-ratio ceiling, and the
    # smallest duty tried condenses above the limit; the off state names the condensing limit.
    request = 15000.0
    assert _quiet(_own_solve(model), model, 65.0, -12.0, request)["failure_reason"] == "pr_above_max"
    smallest = _quiet(_own_solve(model), model, 65.0, -12.0, _REDUCTION_LADDER[-1] * request)
    assert smallest["failure_reason"] == "condensing_temp_above_max"
    row = _quiet(model.analyze_steady, 65.0, -12.0, request)
    assert row["failure_reason"] == "condensing_temp_above_max" and row["Q_ref_tank [W]"] == 0.0


def test_an_outdoor_coil_too_large_at_its_smallest_airflow_runs_with_area_to_spare() -> None:
    """The coil could take more than the cycle: it runs at the smallest approach, without a search of smaller duties."""
    flow = 10.0
    model = _quiet(
        tmhp.AirSourceHeatPumpBoiler,
        ref="R32",
        dV_fan_a_rated=flow,
        dV_fan_a_min=flow,
        dV_fan_a_max=flow,
        UA_ou_rated=30000.0,
        outdoor_wet_coil=False,
    )
    import tmhp.compressor_envelope as envelope

    searched: list[float] = []
    inner = envelope._reduce_to_envelope

    def spy(solve, request, *args, **kwargs):
        searched.append(request)
        return inner(solve, request, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(envelope, "_reduce_to_envelope", spy)
        row = _quiet(model.analyze_steady, 30.0, 15.0, 6000.0)
    assert row["failure_reason"] == "none" and row["Q_ref_tank [W]"] == pytest.approx(6000.0)
    approach = row["T_ou_a_in [°C]"] - row["T_ref_evap_sat [°C]"]
    assert approach == pytest.approx(model.dT_superheat + model.dT_hx_min, abs=1e-6)
    # The conductance reported is that of the area in use, a small part of the coil's.
    assert row["UA_ou [W/K]"] < 0.1 * model.UA_ou_rated
    assert searched == []  # no search of smaller duties


def test_a_constant_indoor_fan_runs_at_the_duty_its_coil_carries() -> None:
    _once(_page("concepts", "shared", "fans.rst"), CONSTANT_FAN)
    for cls, row_of in (
        (
            tmhp.AirSourceHeatPump,
            lambda m: _quiet(m.analyze_steady, 10000.0, 35.0, 27.0, verbose=False, postprocess=False),
        ),
        (tmhp.GroundSourceHeatPump, lambda m: _quiet(m.analyze_steady, 10000.0, 35.0, 27.0)),
    ):
        model = _quiet(cls, dV_iu_fan_a_rated=0.10, dV_iu_fan_a_min=0.10, dV_iu_fan_a_max=0.10)
        row = row_of(model)
        assert row["failure_reason"] == "none" and row["capacity_clamped"] == "max", cls.__name__
        assert row["capacity_binding"] == "cycle" and 0.0 < row["Q_ref_iu [W]"] < 10000.0, cls.__name__
    # ASHPB: an 8 kW machine with a 300 W/K coil held at 1.4 m³/s, asked for 9 kW.
    boiler = _quiet(
        tmhp.AirSourceHeatPumpBoiler,
        hp_capacity=8000.0,
        dV_fan_a_rated=1.4,
        dV_fan_a_min=1.4,
        dV_fan_a_max=1.4,
        UA_ou_rated=300.0,
        outdoor_wet_coil=False,
    )
    row = _quiet(boiler.analyze_steady, 40.0, 7.0, 9000.0)
    assert row["failure_reason"] == "none" and row["capacity_clamped"] == "max"
    assert row["capacity_binding"] == "outdoor_coil" and 0.0 < row["Q_ref_tank [W]"] < 9000.0
    # Less than the coil carries, evaporating: ASHP's indoor fan held at its rated flow, 2 kW of cooling for a
    # saturated 27 °C room. The unit runs as asked, at the smallest approach (ASHPB's outdoor coil: the test above).
    default = _quiet(tmhp.AirSourceHeatPump)
    held = _quiet(
        tmhp.AirSourceHeatPump, dV_iu_fan_a_min=default.dV_iu_fan_a_rated, dV_iu_fan_a_max=default.dV_iu_fan_a_rated
    )
    row = _quiet(held.analyze_steady, 2000.0, 15.0, 27.0, RH_room=1.0, verbose=False, postprocess=False)
    assert row["failure_reason"] == "none" and row["Q_ref_iu [W]"] == pytest.approx(2000.0)
    assert 27.0 - row["T_ref_evap_sat [°C]"] == pytest.approx(held.dT_superheat + held.dT_hx_min, abs=1e-6)
    # Condensing: GSHP's indoor fan held at 1.5 times its rated flow, 900 W of heating for a 20 °C room.
    flow = 1.5 * _quiet(tmhp.GroundSourceHeatPump).dV_iu_fan_a_rated
    held = _quiet(tmhp.GroundSourceHeatPump, dV_iu_fan_a_rated=flow, dV_iu_fan_a_min=flow, dV_iu_fan_a_max=flow)
    row = _quiet(held.analyze_steady, -900.0, 7.0, 20.0)
    assert row["failure_reason"] == "hx_not_converged" and row["Q_ref_iu [W]"] == 0.0
    assert row["capacity_clamped"] is None


def test_the_air_to_air_ceiling_is_the_indoor_coils_limit_or_a_search_below_it() -> None:
    (ceiling_tol,) = sentence(_page("concepts", "models", "ashp.rst"), ASHP_CEILING)
    # A constant 0.10 m³/s indoor fan: flat out is beyond the coil, and the coil's own limit runs.
    fixed = _quiet(tmhp.AirSourceHeatPump, dV_iu_fan_a_rated=0.10, dV_iu_fan_a_min=0.10, dV_iu_fan_a_max=0.10)
    ceiling = _quiet(fixed.max_capacity, 35.0, 27.0, mode="cooling")
    with fixed._solving_with_room_humidity(None, 27.0, cooling=True):
        assert ceiling["Q_max [W]"] == pytest.approx(fixed._indoor_coil_limit(27.0), rel=1e-9)
    assert ceiling["binding"] == "cycle"
    # R32 at 50 °C outdoor with the dry coil (the wet one is tried further, below): the coil's limit does not run,
    # and the ladder finds the duty below it.
    unit = _quiet(tmhp.AirSourceHeatPump, ref="R32", defrost=None)
    ceiling = _quiet(unit.max_capacity, 50.0, 27.0, mode="cooling", RH_room=0.0)
    assert 0.0 < ceiling["Q_max [W]"] < unit._indoor_coil_limit(27.0)
    assert ceiling["binding"] == "condensing_temperature"
    without = _quiet(tmhp.AirSourceHeatPump, ref="R32", defrost=None)
    without._CEILING_LADDER = ()
    assert _quiet(without.max_capacity, 50.0, 27.0, mode="cooling", RH_room=0.0)["Q_max [W]"] == 0.0
    assert value(ceiling_tol) / 100.0 == inspect.signature(unit.max_capacity).parameters["rel_tol"].default
    # To 0.1 %: a request 0.1 % above the ceiling does not run as asked.
    above = _quiet(
        unit.analyze_steady,
        ceiling["Q_max [W]"] * (1.0 + value(ceiling_tol) / 100.0),
        50.0,
        27.0,
        RH_room=0.0,
        verbose=False,
        postprocess=False,
    )
    assert above["capacity_clamped"] == "max"
    # Cooling a saturated 35 °C room at 15 °C outdoor with both fans held at their rated flow: every rung is refused,
    # and the search finds the ceiling between them.
    rated = _quiet(tmhp.AirSourceHeatPump)
    flows = {
        f"dV_{fan}_fan_a_{end}": getattr(rated, f"dV_{fan}_fan_a_rated")
        for fan in ("iu", "ou")
        for end in ("min", "max")
    }
    held = _quiet(tmhp.AirSourceHeatPump, **flows)
    trials: list[tuple[float, object]] = []
    inner = held._largest_airflow_point

    def spy(q, *args, **kwargs):
        out = inner(q, *args, **kwargs)
        trials.append((abs(q), out[2]))
        return out

    held._largest_airflow_point = spy
    wet = _quiet(held.max_capacity, 15.0, 35.0, mode="cooling", RH_room=1.0)
    # The top of the ladder: the wet coil's own limit, the largest duty tried below flat out.
    q_top = max(q for q, _ in trials if q < held._FLAT_OUT_FACTOR * held.hp_capacity)
    for fraction in held._CEILING_LADDER:
        tried = [reason for q, reason in trials if q == pytest.approx(fraction * q_top, rel=1e-9)]
        assert tried and all(reason is not None for reason in tried), fraction
    assert 0.0 < wet["Q_max [W]"] < q_top
    assert all(abs(wet["Q_max [W]"] - f * q_top) > 1.0 for f in held._CEILING_LADDER)
