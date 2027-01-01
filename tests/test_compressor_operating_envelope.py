"""Compressor operating envelope: discharge temperature, speed and pressure-ratio limits.

See :mod:`tmhp.compressor_envelope`. The #96 / #104 rediagnosis found
points the models used to report as normal operation; the scenarios here are
pinned again on the 2026-11-21 compressor maps of the ``earlier_defaults``
marker (#222): dry discharge 197 degC (GSHPB R32 B-5/W60 8 kW), 197 degC (ASHPB
R32 A-15/W60 15 kW) and 173.8 degC (ASHPB R32 A-7/W60 15 kW), and the
low-speed / high-pressure-ratio corner. By default the suction is dry at the given
superheat (#357): a point above the limit runs at a smaller duty or is off. The
tests of the optional discharge-temperature control give ``x_suction_min`` below 1
(:data:`_CONTROL`, :data:`_NARROW_CONTROL`).
"""

from __future__ import annotations

import math
import warnings

import numpy as np
import pandas as pd
import pytest

import tmhp
from tmhp.compressor_efficiency import DOMAIN, CompressorMapScale
from tmhp.compressor_envelope import (
    BINDING_DISCHARGE,
    BINDING_HEAT_EXCHANGER,
    BINDING_PRESSURE_RATIO,
    DISCHARGE_TEMP_ABOVE_MAX,
    DISCHARGE_TOL_K,
    PR_CYCLE_MAX_SINGLE_STAGE,
    RATED_SPEED_SEARCH_MAX,
    RPS_MAX_ABSOLUTE,
    X_SUCTION_DRY,
    default_discharge_temp_max,
    default_rps_max,
    discharge_temp_exceeded,
    raise_duty_within_envelope,
    resolve_discharge_temp_max,
    resolve_x_suction_min,
)

pytestmark = [
    pytest.mark.filterwarnings("ignore::RuntimeWarning"),
    pytest.mark.earlier_defaults,  # scenarios pinned on the earlier default machine: tests/conftest.py
]

FAMILIES = (
    tmhp.AirSourceHeatPump,
    tmhp.GroundSourceHeatPump,
    tmhp.AirSourceHeatPumpBoiler,
    tmhp.GroundSourceHeatPumpBoiler,
    tmhp.WaterSourceHeatPumpBoiler,
)


def _quiet(function, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return function(*args, **kwargs)


def _running(r: dict) -> bool:
    return bool(r.get("hp_is_on")) and r.get("converged") is True and r.get("failure_reason") == "none"


def _off(r: dict, reason: str) -> None:
    assert r["failure_reason"] == reason
    assert not r["hp_is_on"]
    assert r["Q_ref_tank [W]"] == 0.0 and r["E_cmp [W]"] == 0.0


# ---------------------------------------------------------------------------
# limits and their resolution
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ref", "limit"),
    [("R32", 150.0), ("HEOS::R32", 150.0), ("R410A", 135.0), ("R290", 135.0), ("R134a", 135.0), ("R1234yf", 135.0)],
)
def test_default_discharge_limit_by_refrigerant(ref, limit):
    assert default_discharge_temp_max(ref) == limit
    assert resolve_discharge_temp_max("auto", ref) == limit


def test_discharge_limit_resolution():
    assert resolve_discharge_temp_max(None, "R32") is None
    assert resolve_discharge_temp_max(120, "R32") == 120.0
    with pytest.raises(ValueError, match="T_dis_max"):
        resolve_discharge_temp_max("off", "R32")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="finite"):
        resolve_discharge_temp_max(math.nan, "R32")


def test_suction_quality_floor_resolution():
    """``"auto"`` and ``None`` are the default of every refrigerant: a dry suction, the control off (#357)."""
    assert X_SUCTION_DRY == 1.0
    for value in ("auto", None, 1, 1.0):
        assert resolve_x_suction_min(value) == 1.0
    assert resolve_x_suction_min(0.8) == 0.8  # the caller's number takes precedence
    for value in ("off", 0.0, -0.1, 1.01, math.nan, math.inf):
        with pytest.raises(ValueError, match="x_suction_min"):
            resolve_x_suction_min(value)


def test_every_refrigerant_with_an_envelope_has_its_own_discharge_default():
    from tmhp.compressor_envelope import CONDENSING_TEMP_MAX_C, DISCHARGE_TEMP_MAX_C

    assert set(DISCHARGE_TEMP_MAX_C) == set(CONDENSING_TEMP_MAX_C)


def test_discharge_exceeded_counts_undefined_discharge():
    assert not discharge_temp_exceeded(150.0, 150.0)
    assert discharge_temp_exceeded(150.02, 150.0)  # tolerance DISCHARGE_TOL_K = 0.01 K
    assert discharge_temp_exceeded(math.nan, 150.0)  # no discharge state at all
    assert not discharge_temp_exceeded(math.nan, None)  # check off


@pytest.mark.current_defaults  # the present defaults of the envelope, the speed ceiling among them
@pytest.mark.parametrize("cls", FAMILIES)
def test_every_family_carries_the_envelope(cls):
    model = _quiet(cls, ref="R32")
    assert model.T_dis_max == 150.0
    assert model.PR_cycle_max == PR_CYCLE_MAX_SINGLE_STAGE == 11.0
    assert model.rps_max == pytest.approx(default_rps_max(model.rps_rated))
    assert _quiet(cls, ref="R32", T_dis_max=None).T_dis_max is None


# ---------------------------------------------------------------------------
# rps_max derived from the rated speed
# ---------------------------------------------------------------------------


def test_default_rps_max_rule():
    # The ceiling belongs to the compressor, not to the nameplate: every machine
    # rated at 80 rev/s or below gets the same 120 rev/s.
    assert default_rps_max(30.0) == RPS_MAX_ABSOLUTE == 120.0
    assert default_rps_max(70.0) == RPS_MAX_ABSOLUTE
    assert default_rps_max(80.0) == RPS_MAX_ABSOLUTE
    # A machine already rated fast keeps 1.5x headroom (catalogue max/rated <= 1.52).
    assert default_rps_max(90.0) == 135.0
    assert RATED_SPEED_SEARCH_MAX > RPS_MAX_ABSOLUTE


def test_rps_max_follows_the_rated_speed_after_it_is_solved():
    # The earlier ceiling (tests/conftest.py, ``earlier_rps_max``): twice the rated speed up to 120 rev/s.
    # Default R134a boiler is rated at ~90 rev/s: solved over the wide search
    # range, then given 1.5x headroom (the 120 rev/s bound would leave 1.33x).
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler)
    assert 80.0 < hp.rps_rated < RPS_MAX_ABSOLUTE
    assert hp.rps_max == pytest.approx(1.5 * hp.rps_rated)
    small = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=15000.0)
    assert small.rps_max == pytest.approx(2.0 * small.rps_rated)


@pytest.mark.current_defaults  # the present speed ceiling: 120 rev/s whatever the rated speed
def test_explicit_rps_max_and_rated_speed_are_kept():
    hp = _quiet(tmhp.WaterSourceHeatPumpBoiler, rps_max=130.0)
    assert hp.rps_max == 130.0
    # A given rated speed is kept; the ceiling does not follow it (default_rps_max).
    fixed = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=15000.0, rps_rated=40.0)
    assert fixed.rps_rated == 40.0
    assert fixed.rps_max == RPS_MAX_ABSOLUTE


def test_speed_ceiling_caps_air_to_air_capacity_in_the_cold():
    """A request for 150 % of nameplate at -25 degC is cut back to what the speed ceiling delivers."""
    hp = _quiet(tmhp.AirSourceHeatPump, ref="R32", hp_capacity=4000.0)
    r = _quiet(hp.analyze_steady, Q_r_iu=-6000.0, T0=-25.0, T_a_room=20.0, verbose=False)
    assert _running(r)
    assert r["capacity_clamped"] == "max"
    assert r["cmp_rpm [rpm]"] / 60.0 <= hp.rps_max + 1e-6
    # Well short of the request. With the 120 rev/s ceiling (not twice the rated
    # speed) the machine holds about its nameplate there, as cold-climate inverter
    # units do down to their rated low temperature; it no longer falls below it.
    assert abs(r["Q_ref_iu [W]"]) < 0.75 * 6000.0


# ---------------------------------------------------------------------------
# discharge temperature: reproduction inputs
# ---------------------------------------------------------------------------


# The discharge-limit reproductions below were found on a GSHPB with the former
# capacity-independent heat exchangers (500 W/K, 24 L/min, 200 W pump: a 16 K
# condensing approach at 8 kW). The defaults now scale with capacity, so that
# machine is spelled out. Its rating point (W55) condenses at 71 degC, above
# the R410A / R32 condensing limit: the limit is off for it.
_GSHPB_UNDERSIZED_HX = dict(UA_tank_hx=500.0, UA_ground=500.0, ground_flow_ref_lpm=24.0, E_pmp=200.0, T_cond_max=None)
# The R32 15 kW water heater of the discharge-control tests charges a tank to
# 65 degC at 70 degC condensing, above the R32 condensing limit (65 degC): the
# limit is off where the discharge control is what is tested.
_R32_15KW = dict(ref="R32", hp_capacity=15000.0, T_cond_max=None)
# The optional control, with a suction down to x 0.9. On the 2026-11-21 maps that
# holds 150 degC on these R32 machines up to their pressure-ratio and speed ceilings
# (the wettest suction needed is x 0.91, at PR 11 at A-15/W65), so a discharge
# limit the control cannot hold is not reached there. The tests of a control
# that runs out use a compressor that takes suction no wetter than x 0.97 (#222).
_CONTROL = dict(x_suction_min=0.9)
_NARROW_CONTROL = dict(x_suction_min=0.97)


def test_gshpb_r32_b_minus5_w60_discharge_197C_is_not_an_operating_point():
    """197 degC at the request and above 150 degC down to the minimum speed: no duty runs."""
    hp = _quiet(tmhp.GroundSourceHeatPumpBoiler, ref="R32", hp_capacity=8000.0, **_GSHPB_UNDERSIZED_HX)
    _off(_quiet(hp.analyze_steady, T_tank_w=60.0, T_source=-5.0, Q_ref_tank=8000.0), DISCHARGE_TEMP_ABOVE_MAX)


@pytest.mark.parametrize("T0", [-15.0, -7.0])
def test_ashpb_r32_at_w60_in_the_cold_is_refused(T0):
    """197 degC (A-15) and 173.8 degC (A-7) at 15 kW, and every smaller duty above 150 degC
    (161.7 degC at the minimum speed at A-7): the unit is off with the reason."""
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=15000.0, defrost=False)
    _off(_quiet(hp.analyze_steady, T_tank_w=60.0, T0=T0, Q_ref_tank=15000.0), DISCHARGE_TEMP_ABOVE_MAX)


def test_ashpb_r32_rating_point_a7_w55_still_runs():
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=15000.0)
    r = _quiet(hp.analyze_steady, T_tank_w=55.0, T0=7.0, Q_ref_tank=15000.0)
    assert _running(r)
    assert r["capacity_clamped"] is None
    assert r["T_ref_cmp_out [°C]"] <= hp.T_dis_max + DISCHARGE_TOL_K


def test_switching_the_check_off_restores_the_unbounded_answer():
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=15000.0, T_dis_max=None, defrost=False)
    r = _quiet(hp.analyze_steady, T_tank_w=60.0, T0=-7.0, Q_ref_tank=15000.0)
    assert _running(r)
    assert r["T_ref_cmp_out [°C]"] > 170.0


# ---------------------------------------------------------------------------
# discharge temperature: a smaller duty inside the limit is the capacity ceiling
# ---------------------------------------------------------------------------


# The R410A machine below discharges 138 degC at B-5/W55, above its 135 degC limit.
_R410A_HOT = dict(ref="R410A", hp_capacity=8000.0, **_GSHPB_UNDERSIZED_HX)


def test_boiler_request_above_the_limit_returns_the_largest_duty_inside_it():
    hp = _quiet(tmhp.GroundSourceHeatPumpBoiler, **_R410A_HOT)
    r = _quiet(hp.analyze_steady, T_tank_w=55.0, T_source=-5.0, Q_ref_tank=8000.0)
    assert _running(r)
    assert r["capacity_clamped"] == "max"
    assert r["capacity_binding"] == BINDING_DISCHARGE
    assert r["Q_request [W]"] == 8000.0
    assert r["Q_ref_tank [W]"] < 8000.0
    assert r["Q_max [W]"] == pytest.approx(r["Q_ref_tank [W]"])
    assert r["T_ref_cmp_out [°C]"] <= hp.T_dis_max + DISCHARGE_TOL_K
    # A slightly larger duty is outside the limit (bisection to 1 % of the request).
    above = _quiet(hp.analyze_steady, T_tank_w=55.0, T_source=-5.0, Q_ref_tank=r["Q_ref_tank [W]"] + 0.02 * 8000.0)
    assert above["capacity_binding"] == BINDING_DISCHARGE


def test_boiler_dataframe_return_keeps_the_envelope_keys():
    hp = _quiet(tmhp.GroundSourceHeatPumpBoiler, **_R410A_HOT)
    df = _quiet(hp.analyze_steady, T_tank_w=55.0, T_source=-5.0, Q_ref_tank=8000.0, return_dict=False)
    assert isinstance(df, pd.DataFrame) and len(df) == 1
    assert df["capacity_binding"].iat[0] == BINDING_DISCHARGE
    assert "efficiency_extrapolated" in df.columns


def test_air_to_air_ceiling_names_the_discharge_limit():
    # The indoor airflow is pinned: with the 400 cfm/ton default the condensing
    # temperature is higher and no duty at all stays below this 80 degC limit.
    hp = _quiet(
        tmhp.AirSourceHeatPump,
        ref="R32",
        hp_capacity=4000.0,
        T_dis_max=80.0,
        dV_iu_fan_a_rated=0.8,
    )
    r = _quiet(hp.analyze_steady, Q_r_iu=-3000.0, T0=-7.0, T_a_room=20.0, verbose=False)
    assert _running(r)
    assert r["capacity_clamped"] == "max"
    assert r["capacity_binding"] == BINDING_DISCHARGE
    assert abs(r["Q_ref_iu [W]"]) < 3000.0
    # The ceiling is closed onto the limit, which every check reads with DISCHARGE_TOL_K.
    assert r["T_ref_cmp_out [°C]"] <= 80.0 + DISCHARGE_TOL_K


def test_air_to_air_without_any_duty_inside_the_limit_is_off():
    # Frost-free: with frost the cycle is solved at a larger duty, and the
    # failure reason would be read from a probe at that duty (on the earlier
    # map it gave ``hx_not_converged``). 35 degC no duty reaches.
    hp = _quiet(tmhp.AirSourceHeatPump, ref="R32", hp_capacity=4000.0, T_dis_max=35.0, defrost=None)
    r = _quiet(hp.analyze_steady, Q_r_iu=-3000.0, T0=-7.0, T_a_room=20.0, verbose=False)
    assert r["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX
    assert r["E_cmp [W]"] == 0.0


def test_gshp_reports_the_discharge_limit():
    hp = _quiet(tmhp.GroundSourceHeatPump, ref="R32", T_dis_max=40.0)
    r = _quiet(hp.analyze_steady, Q_r_iu=-3000.0, T0=0.0, T_a_room=20.0)
    assert r["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX
    assert r["E_cmp [W]"] == 0.0


# ---------------------------------------------------------------------------
# low speed, high pressure ratio
# ---------------------------------------------------------------------------


def test_low_speed_high_pressure_ratio_corner_is_outside_the_envelope():
    """A large lift towards the 15 rev/s floor: the efficiency falls and the discharge runs hot.

    B-5/W72 R134a: on the 2026-11-21 maps eta_is at PR 10 is 0.56 at 15 rev/s
    and 0.63 at 45 rev/s, so the corner (111.9 degC at 18 rev/s) runs
    about 5 K hotter than the duties above it (106.6 degC at 53 rev/s), all far
    below the R134a default of 135 degC. The scenario therefore takes a 108 degC
    limit, which the corner is above. (Into a 75 degC tank, the point of before
    the fixed superheat, #373, no duty is within PR 11.) The request has no operating point and is the unit off for that limit; no
    larger duty is run in its place (tmhp.min_capacity, #278). A larger duty,
    well above the speed floor, runs inside the envelope (the smallest one is
    what the boilers' tank control searches for).
    """
    case = dict(T_tank_w=72.0, T_source=-5.0, Q_ref_tank=1000.0, T0=10.0)
    hp = _quiet(tmhp.GroundSourceHeatPumpBoiler, ref="R134a", hp_capacity=8000.0, T_dis_max=108.0)
    refused = _quiet(hp.analyze_steady.__wrapped__, hp, **case)  # the request's own solve
    assert refused["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX
    assert not refused["hp_is_on"]
    r = _quiet(hp.analyze_steady, **case)
    assert r["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX and r["capacity_clamped"] is None
    assert r["Q_ref_tank [W]"] == 0.0 and math.isnan(r["Q_min [W]"])
    smallest = _quiet(
        raise_duty_within_envelope,
        hp,
        refused,
        lambda q: _quiet(hp.analyze_steady, **{**case, "Q_ref_tank": q}),
        1000.0,
    )
    assert smallest["failure_reason"] == "none" and smallest["Q_ref_tank [W]"] > 1000.0
    floor = _quiet(hp.analyze_steady, **{**case, "Q_ref_tank": 1.01 * smallest["Q_ref_tank [W]"]})
    assert floor["failure_reason"] == "none"
    assert floor["cmp_rpm [rpm]"] / 60.0 > hp.rps_min + 1.0
    assert floor["T_ref_cmp_out [°C]"] <= hp.T_dis_max + 0.01


# ---------------------------------------------------------------------------
# reporting
# ---------------------------------------------------------------------------


@pytest.mark.current_defaults  # the flag belongs to the library's default models (tests/conftest.py)
def test_efficiency_extrapolated_is_reported_by_every_family():
    cases = [
        (_quiet(tmhp.AirSourceHeatPump, ref="R32"), dict(Q_r_iu=-3000.0, T0=7.0, T_a_room=20.0)),
        (_quiet(tmhp.GroundSourceHeatPump, ref="R32"), dict(Q_r_iu=-3000.0, T0=0.0, T_a_room=20.0)),
        (
            _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=15000.0),
            dict(T_tank_w=35.0, T0=7.0, Q_ref_tank=15000.0),
        ),
        (_quiet(tmhp.GroundSourceHeatPumpBoiler, ref="R410A"), dict(T_tank_w=40.0, T_source=10.0, Q_ref_tank=4000.0)),
        (_quiet(tmhp.WaterSourceHeatPumpBoiler, ref="R410A"), dict(T_tank_w=40.0, T_source=10.0, Q_ref_tank=4000.0)),
    ]
    flags = []
    for hp, case in cases:
        r = _quiet(hp.analyze_steady, **case)
        assert _running(r), r.get("failure_reason")
        assert isinstance(r["efficiency_extrapolated"], bool)
        # The flag says whether the point lies outside the speed range of the default maps' data.
        rps = r["cmp_rpm [rpm]"] / 60.0
        pr = r["P_ref_cmp_out [Pa]"] / r["P_ref_cmp_in [Pa]"]
        assert r["efficiency_extrapolated"] is not DOMAIN.contains(pr, rps, rtol=1e-6)
        flags.append(r["efficiency_extrapolated"])
    assert True in flags and False in flags  # both sides of the hull are among the five points


def test_a_scaled_eta_ov_is_flagged_at_its_scaled_coordinates():
    """With the eta_ov peak moved 80 rev/s down, a point inside the measured speeds reads eta_ov above them."""
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=15000.0)
    r = _quiet(hp.analyze_steady, T_tank_w=50.0, T0=2.0, Q_ref_tank=10000.0)
    assert _running(r) and r["efficiency_extrapolated"] is False
    rps = r["cmp_rpm [rpm]"] / 60.0
    moved = _quiet(
        tmhp.AirSourceHeatPumpBoiler,
        ref="R32",
        hp_capacity=15000.0,
        rps_rated=hp.rps_rated,
        compressor_scale=CompressorMapScale(delta_N=-80.0),
    )
    m = _quiet(moved.analyze_steady, T_tank_w=50.0, T0=2.0, Q_ref_tank=10000.0)
    assert _running(m)
    m_rps = m["cmp_rpm [rpm]"] / 60.0
    pr = m["P_ref_cmp_out [Pa]"] / m["P_ref_cmp_in [Pa]"]
    assert DOMAIN.contains(pr, m_rps)  # inside the measured speeds at the point itself
    assert moved.compressor_scale.eta_ov_coordinates(pr, m_rps)[1] == pytest.approx(m_rps + 80.0)
    assert m_rps + 80.0 > DOMAIN.rps_range[1], m_rps  # eta_ov is read above them
    assert m["efficiency_extrapolated"] is True
    assert rps > 0.0


def test_air_to_air_search_finds_the_narrow_band_left_by_the_discharge_limit():
    """Daikin RXM42A at -15/27 degC, 2.39 kW (adopted catalogue point 67).

    The approaches that carry the duty lie in a 2 x 2.5 K band between the
    coil's airflow limit and T_dis_max; the first 8 x 8 lattice misses it and
    the finer fallback lattice finds the same point as without the limit.
    """
    kwargs = dict(ref="R32", hp_capacity=4200.0, dT_approach_bounds=(1.0, 30.0), dV_iu_fan_a_rated=0.2233)
    with_limit = _quiet(tmhp.AirSourceHeatPump, **kwargs)
    without = _quiet(tmhp.AirSourceHeatPump, **kwargs, T_dis_max=None)
    case = dict(Q_r_iu=-2390.0, T0=-15.0, T_a_room=27.0, verbose=False)
    r = _quiet(with_limit.analyze_steady, **case)
    free = _quiet(without.analyze_steady, **case)
    assert _running(r) and _running(free)
    assert free["T_ref_cmp_out [°C]"] < with_limit.T_dis_max
    assert r["E_tot [W]"] == pytest.approx(free["E_tot [W]"], rel=1e-3)


# ---------------------------------------------------------------------------
# the discharge-temperature check: dry suction at the given superheat
# ---------------------------------------------------------------------------


def _balance(r: dict, q_cond: str, q_evap: str) -> float:
    work = r["m_dot_ref [kg/s]"] * (r["h_ref_cmp_out [J/kg]"] - r["h_ref_cmp_in [J/kg]"])
    return abs(r[q_cond] - r[q_evap] - work) / r[q_cond]


def test_a_hot_point_keeps_its_superheat_and_runs_at_a_smaller_duty():
    """A-3/W55 R32 15 kW: 151.9 degC at 5 K superheat. With the control off the superheat
    is not lowered to hold 150 degC; a smaller duty is run."""
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=15000.0, defrost=False)
    r = _quiet(hp.analyze_steady, T_tank_w=55.0, T0=-3.0, Q_ref_tank=15000.0)
    assert _running(r)
    assert r["capacity_clamped"] == "max" and r["capacity_binding"] == BINDING_DISCHARGE
    assert 0.0 < r["Q_ref_tank [W]"] < 15000.0
    assert r["dT_ref_superheat [K]"] == pytest.approx(hp.dT_superheat)
    assert r["quality_ref_cmp_in [-]"] == 1.0 and r["discharge_control"] is False
    assert r["T_ref_cmp_out [°C]"] <= hp.T_dis_max + DISCHARGE_TOL_K
    assert _balance(r, "Q_ref_tank [W]", "Q_ref_ou [W]") < 1e-9


_NO_FLOW = {
    "dV_mix_w_out [m3/s]": 0.0,
    "dV_tank_w_out [m3/s]": 0.0,
    "dV_tank_w_in [m3/s]": 0.0,
    "dV_mix_sup_w_in [m3/s]": 0.0,
    "alp": 0.0,
}


def _count_cycle_evaluations(monkeypatch) -> list:
    """Count the full cycle evaluations of the ASHPB (one outdoor-coil solve each)."""
    import tmhp.air_source_heat_pump_boiler as ashpb

    calls: list = []
    coil = ashpb.calc_HX_perf_for_target_heat

    def counted(*args, **kwargs):
        calls.append(kwargs.get("T_ref_evap_sat_K"))
        return coil(*args, **kwargs)

    monkeypatch.setattr(ashpb, "calc_HX_perf_for_target_heat", counted)
    return calls


def test_the_check_costs_no_cycle_evaluation(monkeypatch):
    """A candidate above the limit is evaluated once, at the given superheat: with the
    control off no further cycle is solved to move the suction state."""
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, **_R32_15KW)
    calls = _count_cycle_evaluations(monkeypatch)
    state = hp._calc_state(8.0, 65.0, 15000.0, 2.0, flow_state=_NO_FLOW)
    assert len(calls) == 1
    assert state["T_ref_cmp_out [°C]"] > hp.T_dis_max + DISCHARGE_TOL_K
    assert state["dT_ref_superheat [K]"] == pytest.approx(hp.dT_superheat)
    assert state["quality_ref_cmp_in [-]"] == 1.0 and state["discharge_control"] is False


def test_steady_solve_evaluates_each_outdoor_approach_once(monkeypatch):
    """The operating point the search found is reported from the search, not solved again."""
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, **_R32_15KW)
    approaches: list[float] = []
    calc_state = hp._calc_state

    def counted(*args, **kwargs):
        approaches.append(float(kwargs["dT_ref_ou"] if "dT_ref_ou" in kwargs else args[0]))
        return calc_state(*args, **kwargs)

    monkeypatch.setattr(hp, "_calc_state", counted)
    r = _quiet(hp.analyze_steady, T_tank_w=55.0, T0=7.0, Q_ref_tank=15000.0)
    assert _running(r)
    assert len(approaches) == len(set(approaches))


@pytest.mark.parametrize("cls", FAMILIES)
def test_control_arguments_on_every_family(cls):
    assert _quiet(cls, ref="R32").x_suction_min == 1.0
    assert _quiet(cls, ref="R32", x_suction_min="auto").x_suction_min == 1.0
    assert _quiet(cls, ref="R32", x_suction_min=None).x_suction_min == 1.0
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        assert cls(ref="R32", x_suction_min=0.85).x_suction_min == 0.85
    with pytest.raises(ValueError, match="x_suction_min"):
        _quiet(cls, ref="R32", x_suction_min=0.0)
    with pytest.raises(ValueError, match="x_suction_min"):
        _quiet(cls, ref="R32", x_suction_min="off")
    with pytest.raises(ValueError, match="T_dis_max"):
        _quiet(cls, ref="R32", T_dis_max="off")


def test_steady_results_report_the_suction_state():
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=15000.0)
    dry = _quiet(hp.analyze_steady, T_tank_w=35.0, T0=7.0, Q_ref_tank=15000.0)
    # Superheat as solved: the set value.
    assert dry["dT_ref_superheat [K]"] == hp.dT_superheat
    assert dry["discharge_control"] is False and dry["quality_ref_cmp_in [-]"] == 1.0
    off = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=15000.0, T_dis_max=None)
    r = _quiet(off.analyze_steady, T_tank_w=35.0, T0=7.0, Q_ref_tank=15000.0)
    assert r["dT_ref_superheat [K]"] == pytest.approx(dry["dT_ref_superheat [K]"])
    assert r["discharge_control"] is False and r["quality_ref_cmp_in [-]"] == 1.0


def test_air_to_air_above_the_limit_runs_at_a_smaller_duty_with_a_closed_balance():
    hp = _quiet(tmhp.AirSourceHeatPump, ref="R32", hp_capacity=4000.0, T_dis_max=85.0)
    r = _quiet(hp.analyze_steady, Q_r_iu=-3000.0, T0=-7.0, T_a_room=20.0, verbose=False)
    assert _running(r)
    assert r["capacity_clamped"] == "max" and r["capacity_binding"] == BINDING_DISCHARGE
    assert r["T_ref_cmp_out [°C]"] <= 85.0 + DISCHARGE_TOL_K
    gas_work = r["E_cmp [W]"] - r["Q_cmp_loss [W]"]
    assert r["Q_ref_iu [W]"] == pytest.approx(r["Q_ref_ou [W]"] + gas_work, rel=1e-9)


# ---------------------------------------------------------------------------
# the optional discharge-temperature control (x_suction_min < 1): superheat, then wet suction
# ---------------------------------------------------------------------------


def test_gshpb_r32_b_minus5_w60_runs_at_a_smaller_duty_with_the_control():
    """197 degC dry at the request, and no duty runs with the control off (above)."""
    case = dict(T_tank_w=60.0, T_source=-5.0, Q_ref_tank=8000.0)
    hp = _quiet(
        tmhp.GroundSourceHeatPumpBoiler, ref="R32", hp_capacity=8000.0, **_NARROW_CONTROL, **_GSHPB_UNDERSIZED_HX
    )
    r = _quiet(hp.analyze_steady, **case)
    # Wet suction holds 150 degC only at a smaller duty: the request is the ceiling.
    assert _running(r) and r["discharge_control"] is True
    assert r["capacity_clamped"] == "max" and r["capacity_binding"] == BINDING_DISCHARGE
    assert r["Q_ref_tank [W]"] < 0.6 * 8000.0
    assert hp.x_suction_min - 1e-9 <= r["quality_ref_cmp_in [-]"] < 1.0
    assert r["T_ref_cmp_out [°C]"] <= 150.0 + DISCHARGE_TOL_K


def test_ashpb_r32_a_minus15_w60_is_refused_even_with_control():
    """197 degC dry at 15 kW (191 degC at the minimum speed): wet suction down to x 0.97
    leaves every duty above 150 degC (a 160 degC limit still refuses the point)."""
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=15000.0, defrost=False, **_NARROW_CONTROL)
    r = _quiet(hp.analyze_steady, T_tank_w=60.0, T0=-15.0, Q_ref_tank=15000.0)
    _off(r, DISCHARGE_TEMP_ABOVE_MAX)


def test_control_reduces_superheat_first():
    """A-3/W55 R32 15 kW: 151.9 degC dry at 5 K superheat; ~3.6 K holds 150 degC."""
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=15000.0, defrost=False, **_CONTROL)
    r = _quiet(hp.analyze_steady, T_tank_w=55.0, T0=-3.0, Q_ref_tank=15000.0)
    assert _running(r) and r["discharge_control"] is True
    assert r["quality_ref_cmp_in [-]"] == 1.0
    assert 0.0 < r["dT_ref_superheat [K]"] < hp.dT_superheat
    assert r["T_ref_cmp_out [°C]"] == pytest.approx(150.0, abs=0.05)
    assert r["Q_ref_tank [W]"] == pytest.approx(15000.0, rel=1e-6)


def test_control_then_uses_wet_suction_with_a_closed_cycle_balance():
    """A-7/W60 R32 15 kW: 173.8 degC dry; wet suction x ~0.97 holds 150 degC."""
    import CoolProp.CoolProp as CP

    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", hp_capacity=15000.0, defrost=False, **_CONTROL)
    r = _quiet(hp.analyze_steady, T_tank_w=60.0, T0=-7.0, Q_ref_tank=15000.0)
    assert _running(r) and r["discharge_control"] is True
    x = r["quality_ref_cmp_in [-]"]
    assert hp.x_suction_min <= x < 1.0
    assert r["dT_ref_superheat [K]"] == 0.0
    assert r["T_ref_cmp_out [°C]"] == pytest.approx(150.0, abs=0.05)
    P1 = r["P_ref_cmp_in [Pa]"]
    assert r["h_ref_cmp_in [J/kg]"] == pytest.approx(CP.PropsSI("H", "P", P1, "Q", x, "R32"), rel=1e-9)
    assert r["T_ref_cmp_in [°C]"] == pytest.approx(r["T_ref_evap_sat [°C]"], abs=1e-9)
    assert _balance(r, "Q_ref_tank [W]", "Q_ref_ou [W]") < 1e-9
    assert r["Q_ref_tank [W]"] == pytest.approx(15000.0, rel=1e-6)


@pytest.mark.parametrize(
    ("T_tank_w", "T0", "approach", "stage"),
    [(65.0, 2.0, 8.0, "wet"), (65.0, 7.0, 8.0, "superheat")],
)
def test_control_closes_on_the_limit_in_a_few_cycle_evaluations(monkeypatch, T_tank_w, T0, approach, stage):
    """The control at one candidate: the uncontrolled state plus at most three more.

    The suction state at the limit is predicted from the fluid properties; root
    finding on full cycle evaluations took eight to nine of them per candidate
    and left 1e-3 K of noise in the objective the outdoor search minimises.
    """
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, **_R32_15KW, **_CONTROL)
    calls = _count_cycle_evaluations(monkeypatch)
    state = hp._calc_state(approach, T_tank_w, 15000.0, T0, flow_state=_NO_FLOW)
    assert state["discharge_control"] is True
    assert state["T_ref_cmp_out [°C]"] == pytest.approx(hp.T_dis_max, abs=1e-4)
    assert (state["quality_ref_cmp_in [-]"] < 1.0) is (stage == "wet")
    assert len(calls) <= 4


def test_predicted_and_bracketed_control_agree(monkeypatch):
    """Both closures find the same suction state; the bracketing one is the fallback."""
    from tmhp import compressor_envelope as envelope

    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, **_R32_15KW, **_CONTROL)
    predicted = hp._calc_state(8.0, 65.0, 15000.0, 2.0, flow_state=_NO_FLOW)
    control = envelope._control
    # Without a fluid for the property estimate the bracketing closure runs.
    monkeypatch.setattr(envelope, "_control", lambda at, sh, T, x, ref, base: control(at, sh, T, x, None, base))
    bracketed = hp._calc_state(8.0, 65.0, 15000.0, 2.0, flow_state=_NO_FLOW)
    assert bracketed["discharge_control"] is True
    assert bracketed["T_ref_cmp_out [°C]"] <= hp.T_dis_max + DISCHARGE_TOL_K
    assert predicted["quality_ref_cmp_in [-]"] == pytest.approx(bracketed["quality_ref_cmp_in [-]"], abs=2e-5)
    assert predicted["E_tot [W]"] == pytest.approx(bracketed["E_tot [W]"], rel=1e-5)


def test_control_out_of_reach_costs_two_cycle_evaluations(monkeypatch):
    """A-10/W65 R32: still above the limit at x_suction_min -- decided at once, not searched.

    The state returned is the control's last stage (the suction at
    ``x_suction_min``), the one closest to the envelope, not the uncontrolled one.
    At this approach the pressure ratio is 10.75, near the ceiling of 11 that
    bounds the dry discharge on the 2026-11-21 maps: 197.4 degC dry, 173.5 degC
    at x 0.97.
    """
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, **_R32_15KW, **_NARROW_CONTROL)
    calls = _count_cycle_evaluations(monkeypatch)
    state = hp._calc_state(7.0, 65.0, 15000.0, -10.0, flow_state=_NO_FLOW)
    assert state["T_ref_cmp_out [°C]"] > hp.T_dis_max + 20.0
    assert state["discharge_control"] is True and state["quality_ref_cmp_in [-]"] == pytest.approx(hp.x_suction_min)
    assert len(calls) == 2
    free = _quiet(tmhp.AirSourceHeatPumpBoiler, **_R32_15KW)
    dry = free._calc_state(7.0, 65.0, 15000.0, -10.0, flow_state=_NO_FLOW)
    assert dry["T_ref_cmp_out [°C]"] > state["T_ref_cmp_out [°C]"] + 20.0


def test_control_on_air_to_air_meets_the_duty_at_the_limit():
    hp = _quiet(tmhp.AirSourceHeatPump, ref="R32", hp_capacity=4000.0, T_dis_max=80.0, **_CONTROL)
    r = _quiet(hp.analyze_steady, Q_r_iu=-3000.0, T0=-7.0, T_a_room=20.0, verbose=False)
    assert _running(r) and r["discharge_control"] is True
    assert r["capacity_clamped"] is None
    assert r["T_ref_cmp_out [°C]"] <= 80.0 + DISCHARGE_TOL_K
    # The row is averaged over frost, so the state points are not its balance (#386).
    gas_work = r["E_cmp [W]"] - r["Q_cmp_loss [W]"]
    assert r["Q_ref_iu [W]"] == pytest.approx(r["Q_ref_ou [W]"] + gas_work, rel=1e-9)


def test_discharge_control_does_not_narrow_the_search_to_the_uncontrolled_coil_band():
    """A-10/W50 and A-7/W55 R32 15 kW run at the request with wet suction.

    Wet suction adds about 40 W to the evaporator duty, so the controlled
    cycle's coil band lies at a larger outdoor approach than the uncontrolled
    one. Read from the uncontrolled margins, the band missed the window the
    controlled cycle's coil carries the duty in, and the request was 'reduced'
    (on the earlier map A-6/W50 to 14.7 kW, A-3/W54 to 8.4 kW). On the
    2026-11-21 maps a modulating fan's band is wide enough that its scan still
    lands in the controlled window, so the outdoor fan here runs at constant
    speed (both flow limits 2.25 m3/s, the marker's largest airflow): the band
    is a single approach, where the uncontrolled cycle's coil margins are 37-40 W
    off zero. With the uncontrolled margins this machine is reduced to 8.2 kW
    and 7.0 kW (``outdoor_coil``).
    """
    hp = _quiet(
        tmhp.AirSourceHeatPumpBoiler,
        ref="R32",
        hp_capacity=15000.0,
        dV_fan_a_rated=2.25,
        dV_fan_a_min=2.25,
        **_CONTROL,
    )
    for T_tank_w, T0 in ((50.0, -10.0), (55.0, -7.0)):
        r = _steady_ashpb(hp, T_tank_w, T0, 15000.0)
        assert _running(r) and r["capacity_clamped"] is None
        assert r["Q_ref_tank [W]"] == pytest.approx(15000.0, rel=1e-6)
        assert r["discharge_control"] is True and hp.x_suction_min <= r["quality_ref_cmp_in [-]"] < 1.0
        assert r["T_ref_cmp_out [°C]"] <= hp.T_dis_max + DISCHARGE_TOL_K


# ---------------------------------------------------------------------------
# dynamic steps answer like analyze_steady: a smaller duty, then off
# ---------------------------------------------------------------------------


def _one_call(T0: float, n: int = 1, dt: int = 600, **options):
    """R32 15 kW water heater whose thermostat calls on the first step (tank at 58 degC).

    The tank passes 60 degC inside the step, where the nameplate duty condenses
    above the R32 condensing limit; these tests are about the discharge limit.
    """
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, **_R32_15KW, **options)
    df = _quiet(hp.analyze_dynamic, n * dt, dt, 58.0, np.zeros(n), np.full(n, float(T0)))
    return hp, df


@pytest.mark.parametrize("options", [{}, _CONTROL])
def test_dynamic_step_holds_the_discharge_limit_by_the_control_only_when_it_is_on(options):
    """A0: with the control the full duty runs, held at the limit by wet suction; without it the step runs short."""
    hp, df = _one_call(0.0, **options)
    row = df.iloc[0]
    assert bool(row["hp_is_on"]) and row["failure_reason"] == "none"
    assert row["T_ref_cmp_out [°C]"] <= hp.T_dis_max + DISCHARGE_TOL_K
    if options:
        assert bool(row["discharge_control"])
        assert hp.x_suction_min <= row["quality_ref_cmp_in [-]"] < 1.0
        assert pd.isna(row["capacity_binding"])  # the request itself fits
    else:
        assert not bool(row["discharge_control"])
        assert row["quality_ref_cmp_in [-]"] == 1.0
        assert row["capacity_binding"] == BINDING_DISCHARGE


@pytest.mark.parametrize(("T0", "options"), [(1.0, {}), (-9.0, _NARROW_CONTROL)])
def test_dynamic_step_runs_at_the_largest_duty_inside_the_limit(T0, options, monkeypatch):
    """The request does not fit at A1, nor at A-9 with a control that runs out at x 0.97;
    the step runs at the duty analyze_steady returns for the mean tank temperature of its run, and
    its step-average heat is that duty times the run time."""
    solved_at = []
    inner = tmhp.AirSourceHeatPumpBoiler._solve_cycle_at

    def spy(self, ctx, T_tank_w, *args, **kwargs):
        solved_at.append(float(T_tank_w))
        return inner(self, ctx, T_tank_w, *args, **kwargs)

    monkeypatch.setattr(tmhp.AirSourceHeatPumpBoiler, "_solve_cycle_at", spy)
    hp, df = _one_call(T0, **options)
    row = df.iloc[0]
    assert 58.0 < solved_at[-1] < 60.0  # the mean of the run, above the tank the step starts with
    steady = _quiet(hp.analyze_steady, T_tank_w=solved_at[-1], T0=T0, Q_ref_tank=15000.0)
    assert steady["capacity_binding"] == BINDING_DISCHARGE and 0.0 < steady["Q_ref_tank [W]"] < 15000.0
    assert bool(row["hp_is_on"]) and row["failure_reason"] == "none"
    assert row["capacity_binding"] == BINDING_DISCHARGE
    assert row["Q_request [W]"] == 15000.0
    assert row["Q_max [W]"] == pytest.approx(steady["Q_ref_tank [W]"], rel=1e-6)
    assert row["T_ref_cmp_out [°C]"] <= hp.T_dis_max + DISCHARGE_TOL_K
    assert 0.0 < row["runtime_fraction [-]"] <= 1.0
    assert row["Q_ref_tank [W]"] == pytest.approx(row["Q_max [W]"] * row["runtime_fraction [-]"], rel=1e-6)


def test_dynamic_step_is_off_with_the_reason_when_no_duty_fits():
    """A-12: no duty fits; the called step is off, names the limit and adds no heat."""
    hp, df = _one_call(-12.0)
    row = df.iloc[0]
    assert not bool(row["hp_is_on"])
    assert row["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX
    assert row["Q_ref_tank [W]"] == 0.0 and row["E_cmp [W]"] == 0.0 and row["runtime_fraction [-]"] == 0.0
    assert row["T_tank_w [°C]"] < 58.0  # standing loss only


# ---------------------------------------------------------------------------
# a request no limit lets through runs at the largest duty that fits (any limit)
# ---------------------------------------------------------------------------


def _steady_ashpb(hp, T_tank_w, T0, Q):
    return _quiet(hp.analyze_steady, T_tank_w=T_tank_w, T0=T0, Q_ref_tank=Q)


def _reduced(r: dict, request: float, binding: str) -> None:
    assert _running(r), (r.get("failure_reason"), r.get("failure_detail"))
    assert r["capacity_clamped"] == "max" and r["capacity_binding"] == binding
    assert r["Q_request [W]"] == request
    assert 0.0 < r["Q_ref_tank [W]"] < request
    assert r["Q_max [W]"] == pytest.approx(r["Q_ref_tank [W]"])


@pytest.fixture(scope="module")
def r134a_15kw():
    # The frost-free cycle: these tests pin envelope limits at the cycle's own
    # duty (frost solves it at a larger one, tests/test_ashpb_defrost.py).
    return _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R134a", hp_capacity=15000.0, defrost=False)


def test_request_the_outdoor_coil_cannot_carry_runs_at_the_duty_it_can():
    """A-12/W52 R134a 15 kW: 8 kW ran, 15 kW used to be off (``hx_not_converged``).

    The failed result had no ``hp_is_on`` key at all (#96 A-2). The coil,
    half the marker's, needs a larger approach than the pressure-ratio ceiling
    leaves it: the point returned sits on the ceiling, and one percent of the
    request above it the coil is short at full airflow at every approach the
    cycle reaches.
    """
    hp = _quiet(
        tmhp.AirSourceHeatPumpBoiler, ref="R134a", hp_capacity=15000.0, defrost=False, LMTD_ou_rated=15.0
    )  # 1000 W/K
    r = _steady_ashpb(hp, 52.0, -12.0, 15000.0)
    _reduced(r, 15000.0, BINDING_PRESSURE_RATIO)
    assert r["Q_ref_tank [W]"] > 8000.0
    assert r["T_ref_cmp_out [°C]"] <= hp.T_dis_max + DISCHARGE_TOL_K
    assert r["pr_cmp [-]"] == pytest.approx(hp.PR_cycle_max, rel=1e-3)
    # The undecorated solve is what the duty reduction tries: it reports the
    # refusal in its row and does not warn (tmhp.operating_limits).
    with warnings.catch_warnings():
        warnings.simplefilter("error", tmhp.OperatingLimitWarning)
        above = tmhp.AirSourceHeatPumpBoiler.analyze_steady.__wrapped__(
            hp, T_tank_w=52.0, T0=-12.0, Q_ref_tank=r["Q_ref_tank [W]"] + 0.0101 * 15000.0
        )
    _off(above, "hx_not_converged")
    assert above["failure_detail"] == "outdoor_coil_short_at_max_airflow"


def test_request_above_the_pressure_ratio_ceiling_runs_on_the_ceiling(r134a_15kw):
    """A-25/W35 R134a: 12 kW has no approach inside PR 11; the unit runs where the ratio is 11.

    At the 5.5 K approach the superheat needs (#373) that is 2.2 kW; into a 40 degC tank no duty runs.
    """
    r = _steady_ashpb(r134a_15kw, 35.0, -25.0, 12000.0)
    _reduced(r, 12000.0, BINDING_PRESSURE_RATIO)
    assert r["pr_cmp [-]"] == pytest.approx(r134a_15kw.PR_cycle_max, rel=1e-3)
    assert r["pr_cmp [-]"] <= r134a_15kw.PR_cycle_max * (1 + 1e-9)
    _off(_steady_ashpb(r134a_15kw, 40.0, -25.0, 12000.0), "pr_above_max")


def test_pressure_ratio_above_the_ceiling_at_every_duty_is_decided_in_two_solves(r134a_15kw, monkeypatch):
    """A-25/W60: even a tenth of the request is above PR 11, so nothing in between runs."""
    solves = []
    search = r134a_15kw._optimize_operation

    def counted(*args, **kwargs):
        solves.append(kwargs.get("Q_ref_tank", args[1] if len(args) > 1 else None))
        return search(*args, **kwargs)

    monkeypatch.setattr(r134a_15kw, "_optimize_operation", counted)
    r = _steady_ashpb(r134a_15kw, 60.0, -25.0, 15000.0)
    _off(r, "pr_above_max")
    assert solves == [15000.0, pytest.approx(1500.0)]


def test_condensing_above_the_critical_point_is_not_reduced_onto_it():
    """W75 R32: 15 kW needs a 5 K condenser approach, 80 degC against a 78.1 degC critical
    point. Without a condensing limit 7.5 kW (77.5 degC) solves, but the largest such duty
    would sit on the critical point itself: the request stays a failure."""
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, **_R32_15KW)
    assert _running(_steady_ashpb(hp, 75.0, 15.0, 7500.0))
    _off(_steady_ashpb(hp, 75.0, 15.0, 15000.0), "cycle_invalid")


def _oversized_coil():
    """R32 15 kW whose outdoor fan does not turn below 9 m3/s: there the coil carries several times any duty."""
    return _quiet(tmhp.AirSourceHeatPumpBoiler, ref="R32", dV_fan_a_rated=10.0, dV_fan_a_min=9.0, LMTD_ou_rated=0.5)


def test_coil_with_area_to_spare_at_minimum_airflow_runs():
    """#373: it was ``hx_not_converged`` at every duty. The coil runs at the 5.5 K approach the superheat needs."""
    hp = _oversized_coil()
    below = _steady_ashpb(hp, 30.0, 15.0, 3000.0)
    _off(below, "compressor_min_speed")
    r = _steady_ashpb(hp, 30.0, 15.0, 1.02 * below["Q_min [W]"])
    assert _running(r) and r["capacity_clamped"] is None
    assert 15.0 - r["T_ref_evap_sat [°C]"] == pytest.approx(5.5, abs=1e-9)
    assert r["dV_ou_a [m3/s]"] == pytest.approx(9.0) and r["dT_ref_superheat [K]"] == hp.dT_superheat
    assert _balance(r, "Q_ref_tank [W]", "Q_ref_ou [W]") < 1e-9


@pytest.mark.parametrize(
    ("ref", "options", "T_tank_w", "T0", "Q", "reason"),
    [
        ("R32", {}, 60.0, -15.0, 15000.0, "discharge_temp_above_max"),
        ("R134a", {}, 60.0, -25.0, 15000.0, "pr_above_max"),
        # No cycle at the request (80 degC, above the critical point), and a tenth
        # of it still condenses above the limit: that is the reason reported.
        ("R32", {}, 75.0, 15.0, 15000.0, "condensing_temp_above_max"),
    ],
)
def test_every_failure_is_the_same_off_state_row(ref, options, T_tank_w, T0, Q, reason):
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, ref=ref, hp_capacity=15000.0, defrost=False, **options)
    r = _steady_ashpb(hp, T_tank_w, T0, Q)
    _off(r, reason)
    assert r["converged"] is False
    for key in ("Q_ref_ou [W]", "E_ou_fan [W]", "E_tot [W]", "m_dot_ref [kg/s]", "cmp_rpm [rpm]"):
        assert r[key] == 0.0, key
    assert math.isnan(r["cop_ref [-]"]) and math.isnan(r["cop_sys [-]"])
    assert r["capacity_clamped"] is None and r["capacity_binding"] is None


@pytest.mark.parametrize(("T_tank_w", "T0"), [(55.0, -16.0), (50.0, -20.0)])
def test_the_off_reason_is_the_limit_that_refuses_the_smallest_duty(T_tank_w, T0):
    """R32 at a large lift: the outdoor coil is short at 15 kW and the discharge temperature refuses every smaller
    duty, so every request at the point is off for the discharge temperature."""
    hp = _quiet(tmhp.AirSourceHeatPumpBoiler, **_R32_15KW)
    unlimited = _quiet(tmhp.AirSourceHeatPumpBoiler, T_dis_max=None, **_R32_15KW)
    # Without the discharge limit the unit runs, short of 15 kW.
    assert 0.0 < _steady_ashpb(unlimited, T_tank_w, T0, 15000.0)["Q_ref_tank [W]"] < 14900.0
    for request in (15000.0, 9000.0, 3000.0):
        r = _steady_ashpb(hp, T_tank_w, T0, request)
        _off(r, "discharge_temp_above_max")
        assert r["failure_detail"] is None  # the outdoor coil's detail goes with its reason
        assert r["E_tot [W]"] == 0.0 and r["Q_request [W]"] == request


@pytest.mark.current_defaults
@pytest.mark.parametrize("request_W", [700.0, 1600.0, 4000.0, 5600.0])
def test_a_ground_source_unit_the_discharge_limit_keeps_off_names_the_limit(request_W):
    """R290 with a limit of 50 degC: at the small indoor approaches the coil is short of the duty, and at the larger
    ones the discharge is too hot. Lifting the limit gives the request another answer, so the reason is the limit."""
    machine = dict(ref="R290", hp_capacity=4000.0, N_1=2, N_2=1, H_b=100.0)
    point = dict(Q_r_iu=-request_W, T0=-10.0, T_a_room=28.0, T_bhe_wall=3.0, return_dict=True)
    hp = _quiet(tmhp.GroundSourceHeatPump, T_dis_max=50.0, **machine)
    r = _quiet(hp.analyze_steady, **point)
    assert r["failure_reason"] == DISCHARGE_TEMP_ABOVE_MAX and not r["hp_is_on"]
    assert r["Q_ref_iu [W]"] == 0.0 and r["E_tot [W]"] == 0.0
    assert hp.T_dis_max == 50.0
    unlimited = _quiet(tmhp.GroundSourceHeatPump, T_dis_max=None, **machine)
    assert _quiet(unlimited.analyze_steady, **point)["failure_reason"] != DISCHARGE_TEMP_ABOVE_MAX


def test_dynamic_step_reduces_like_the_steady_solve_for_another_limit(r134a_15kw, monkeypatch):
    """A-10, tank at 58 degC: the step's cycle is the one analyze_steady returns for the
    tank temperature the step solves at -- the same reduced duty and the same binding."""
    solved_at: list[float] = []
    solve = r134a_15kw._solve_cycle_at

    def recorded(ctx, T_tank_w):
        solved_at.append(T_tank_w)
        return solve(ctx, T_tank_w)

    monkeypatch.setattr(r134a_15kw, "_solve_cycle_at", recorded)
    df = _quiet(r134a_15kw.analyze_dynamic, 60, 60, 58.0, np.zeros(1), np.full(1, -10.0))
    row = df.iloc[0]
    steady = _steady_ashpb(r134a_15kw, solved_at[-1], -10.0, 15000.0)
    assert bool(row["hp_is_on"]) and row["failure_reason"] == "none"
    assert row["capacity_binding"] == steady["capacity_binding"] == BINDING_PRESSURE_RATIO
    assert row["Q_request [W]"] == 15000.0
    assert row["Q_max [W]"] == pytest.approx(steady["Q_ref_tank [W]"], rel=1e-6)


def test_called_step_runs_a_coil_with_area_to_spare_like_the_steady_solve(monkeypatch):
    """A step whose coil could carry more than the duty at minimum airflow runs, at the steady solve's cycle."""
    hp = _oversized_coil()
    solved_at: list[float] = []
    solve = hp._solve_cycle_at
    monkeypatch.setattr(hp, "_solve_cycle_at", lambda ctx, T: solved_at.append(T) or solve(ctx, T))
    df = _quiet(hp.analyze_dynamic, 60, 60, 30.0, np.zeros(1), np.full(1, 15.0))
    row = df.iloc[0]
    steady = _steady_ashpb(hp, solved_at[-1], 15.0, hp.hp_capacity)
    assert bool(row["hp_is_on"]) and row["failure_reason"] == "none" and row["runtime_fraction [-]"] == 1.0
    assert row["Q_ref_tank [W]"] == pytest.approx(steady["Q_ref_tank [W]"], rel=1e-6)
    assert row["T_ref_evap_sat [°C]"] == steady["T_ref_evap_sat [°C]"] == pytest.approx(9.5, abs=1e-9)


def test_ground_source_boiler_reduces_onto_its_source_heat_exchanger():
    """The shared reduction serves the other boilers unchanged: B20/W30 R290 at 1.5 x nameplate.

    With the source heat exchanger and flow the machine used to default to at
    every capacity (the capacity-scaled defaults carry 1.5 x nameplate here).
    """
    hp = _quiet(tmhp.GroundSourceHeatPumpBoiler, ref="R290", **_GSHPB_UNDERSIZED_HX)
    r = _quiet(hp.analyze_steady, T_tank_w=30.0, T_source=20.0, Q_ref_tank=1.5 * hp.hp_capacity)
    assert _running(r) and r["capacity_clamped"] == "max"
    assert r["capacity_binding"] == BINDING_HEAT_EXCHANGER
    assert hp.hp_capacity < r["Q_ref_tank [W]"] < 1.5 * hp.hp_capacity
