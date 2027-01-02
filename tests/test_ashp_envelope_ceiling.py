"""Capacity ceiling of the air-to-air model at its envelope.

Two defects of the default 4 kW unit, each a result no machine gives:

* at -25 degC outdoor / 24 degC room a 1.2 kW request ran, and every request
  from 2 kW up switched the unit off with ``pr_above_max`` -- the feasible
  approaches there are a strip about a kelvin wide, which neither the search
  nor the ceiling's grid entered;
* a capacity-limited R290 or R134a unit ran its outdoor fan at 17-18 % of its
  airflow: capacity-limited candidates were ranked by delivered heat, and an
  adiabatic compressor turns its losses into heat, so starving the coil
  (pressure ratio up to the edge of the efficiency map, isentropic efficiency
  down) scored higher.

The ceiling is now the unit running flat out -- compressor at ``rps_max``,
both fans at their largest airflow -- or, where that is outside the envelope,
the indoor coil's own limit if that runs, else the duty a ladder of smaller
duties and a bisection find whose least-lift point is an operating point (with
a wet coil in cooling, also between refused rungs; not a search of every
duty).
"""

from __future__ import annotations

import warnings

import pytest

from tmhp import AirSourceHeatPump
from tmhp.compressor_efficiency import map_f_loss
from tmhp.compressor_envelope import (
    BINDING_DISCHARGE,
    BINDING_PRESSURE_RATIO,
    DISCHARGE_TOL_K,
)

from ._compressor_double import CompressorDouble, build

pytestmark = pytest.mark.earlier_defaults  # scenarios pinned on the earlier default machine: tests/conftest.py

COLD = dict(T0=-25.0, T_a_room=24.0)
#: A discharge limit the R32 unit meets at :data:`COLD` between 1.4 kW (122 degC) and its speed ceiling (3.1 kW,
#: 133 degC) [degC]. Its default, 150 degC, is out of its reach there.
T_DIS_MAX_COLD = 125.0


def _solve(model: AirSourceHeatPump, Q_r_iu: float, T0: float, T_a_room: float, RH_room: float | None = None) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return model.analyze_steady(
            Q_r_iu=Q_r_iu, T0=T0, T_a_room=T_a_room, RH_room=RH_room, verbose=False, postprocess=False
        )


@pytest.fixture(scope="module")
def r32() -> AirSourceHeatPump:
    """The default unit, frost-free so that airflows and duties are those of the cycle."""
    return AirSourceHeatPump(ref="R32", defrost=None)


@pytest.fixture(scope="module")
def r32_held() -> AirSourceHeatPump:
    """The same unit with the discharge limit it meets in the cold."""
    return AirSourceHeatPump(ref="R32", defrost=None, T_dis_max=T_DIS_MAX_COLD)


@pytest.fixture(scope="module")
def r32_cold_ceiling(r32_held) -> dict:
    return r32_held.max_capacity(**COLD, mode="heating")


# ── a request above a duty that runs is not switched off ──────────────────


def test_a_request_above_a_duty_that_runs_is_served_at_a_ceiling(r32_held, r32_cold_ceiling):
    """-25 degC / 24 degC: 1.4 kW ran and 2.3 kW and more were ``pr_above_max``.

    With the suction dry at every duty (#357) and a discharge limit of 125 degC the ceiling there is that limit.
    """
    low = _solve(r32_held, -1400.0, **COLD)
    assert low["failure_reason"] == "none" and low["capacity_clamped"] is None
    for request in (4000.0, 6000.0):
        out = _solve(r32_held, -request, **COLD)
        assert out["hp_is_on"] and out["failure_reason"] == "none"
        assert out["capacity_clamped"] == "max" and out["capacity_binding"] == BINDING_DISCHARGE
        # The ceiling belongs to the machine and the weather, not to the request.
        assert out["Q_ref_iu [W]"] == pytest.approx(r32_cold_ceiling["Q_max [W]"], rel=1e-9)
        assert out["Q_max [W]"] == pytest.approx(out["Q_ref_iu [W]"], rel=1e-12)
        assert out["Q_unmet [W]"] == pytest.approx(request - out["Q_ref_iu [W]"], rel=1e-9)
        assert out["pr_cmp [-]"] <= r32_held.PR_cycle_max
        assert out["T_ref_cmp_out [°C]"] <= r32_held.T_dis_max + DISCHARGE_TOL_K
    assert low["Q_ref_iu [W]"] < r32_cold_ceiling["Q_max [W]"] < 4000.0


def _mid_speed_dip(pressure_ratio: float, rps: float) -> float:
    """Overall efficiency lowest at mid speed: (0.35 at 35 rev/s, 0.55 at 15, 0.76 at 63) times 1 - f_loss.

    With the map's f_loss the discharge enthalpy is h_1 + (h_2s - h_1) / (0.35 + ...): the compressor this
    case was built with (until #274 an isentropic efficiency 0.35 + 0.2 ((N - 35) / 20)^2 beside the maps).
    """
    return (0.35 + 0.2 * ((rps - 35.0) / 20.0) ** 2) * (1.0 - map_f_loss(pressure_ratio, rps))


def test_a_duty_the_envelope_refuses_below_the_ceiling_runs_at_a_smaller_duty_the_search_finds(r32):
    """The envelope is not monotone in the duty: at mid speed the discharge runs hotter than flat out.

    2.0 kW has no operating point here although 3.0 kW has one. The unit runs
    at the smaller duty its search finds, as the water-heating models do, and
    names the limit. The search is a ladder and a bisection, not a search of
    every duty: here it lands no lower than 835 W, a duty that runs as asked,
    to the 0.1 % the search resolves.

    The shape is constructed: the compressor maps of 2026-11-21 do not
    produce it (#222), so the compressor is given (:func:`_mid_speed_dip`), and the outdoor fan is held at its largest
    airflow (a fan free to slow reaches full speed at a colder evaporator at
    any of these duties). The evaporating temperature stays at the outdoor air
    less the 3.5 K the 3 K superheat needs (#373), so the duty fixes the compressor
    speed: the discharge reaches the 150 degC limit at about 839 W and stays
    above it up to between 2.9 and 3.0 kW.
    """
    hp = build(
        AirSourceHeatPump,
        CompressorDouble(eta_ov=_mid_speed_dip),
        ref="R32",
        defrost=None,
        dV_ou_fan_a_min=r32.dV_ou_fan_a_max,
    )
    ceiling = hp.max_capacity(**COLD, mode="heating")
    assert ceiling["binding"] == "compressor"
    request = 2000.0
    assert request < ceiling["Q_max [W]"]
    out = _solve(hp, -request, **COLD)
    assert out["hp_is_on"] and out["failure_reason"] == "none"
    assert out["capacity_clamped"] == "max" and out["capacity_binding"] == BINDING_DISCHARGE
    assert out["Q_ref_iu [W]"] < request
    # 835 W still runs as asked, so the delivered duty is not below it (the duty search resolves 0.1 %).
    feasible = _solve(hp, -835.0, **COLD)
    assert feasible["failure_reason"] == "none" and feasible["capacity_clamped"] is None
    assert out["Q_ref_iu [W]"] >= (1.0 - 1e-3) * feasible["Q_ref_iu [W]"]
    assert out["T_ref_cmp_out [°C]"] <= hp.T_dis_max + DISCHARGE_TOL_K
    assert out["cmp_rpm [rpm]"] < 0.9 * hp.rps_max * 60.0
    # A larger duty below the ceiling runs as asked, at a higher speed.
    larger = _solve(hp, -3000.0, **COLD)
    assert larger["failure_reason"] == "none" and larger["capacity_clamped"] is None
    assert larger["cmp_rpm [rpm]"] > out["cmp_rpm [rpm]"]


def test_no_request_is_refused_above_one_that_runs(r32):
    """Along a ladder of requests the unit never goes from running to off."""
    for T_a_room in (18.0, 24.0):
        running = [
            bool(_solve(r32, -q, T0=-25.0, T_a_room=T_a_room)["hp_is_on"])
            for q in (800.0, 1400.0, 2300.0, 3200.0, 4600.0)
        ]
        assert running[0]
        assert all(later or not earlier for earlier, later in zip(running, running[1:], strict=False)), running


# ── flat out means both fans at their largest airflow ─────────────────────


@pytest.mark.parametrize(
    "ref,T0,T_a_room",
    [("R290", -15.0, 18.0), ("R134a", -7.0, 18.0), ("R410A", -15.0, 20.0)],
)
def test_a_flat_out_unit_does_not_starve_its_outdoor_coil(ref, T0, T_a_room):
    """Outdoor airflow 17-33 % of its largest, pressure ratio at the edge of the efficiency map."""
    hp = AirSourceHeatPump(ref=ref, defrost=None)
    out = _solve(hp, -6000.0, T0=T0, T_a_room=T_a_room)
    assert out["capacity_clamped"] == "max" and out["capacity_binding"] == "compressor"
    assert out["cmp_rpm [rpm]"] == pytest.approx(hp.rps_max * 60.0, rel=1e-6)
    assert out["dV_ou_a [m3/s]"] == pytest.approx(hp.dV_ou_fan_a_max, rel=1e-5)
    assert out["dV_iu_a [m3/s]"] == pytest.approx(hp.dV_iu_fan_a_max, rel=1e-5)
    # The ceiling continues the duties just inside it: no jump in the COP.
    below = _solve(hp, -0.98 * out["Q_ref_iu [W]"], T0=T0, T_a_room=T_a_room)
    assert below["capacity_clamped"] is None
    assert below["cop_sys [-]"] == pytest.approx(out["cop_sys [-]"], rel=0.05)


def test_the_ceiling_is_the_least_lift_point_at_the_speed_ceiling(r32):
    ceiling = r32.max_capacity(T0=-15.0, T_a_room=20.0, mode="heating")
    assert ceiling["binding"] == "compressor"
    state = r32._calc_state(
        dT_ref_evap=ceiling["dT_ref_evap [K]"],
        dT_ref_cond=ceiling["dT_ref_cond [K]"],
        Q_r_iu=-1.0e6,
        T0=-15.0,
        T_a_room=20.0,
    )
    assert state["converged"] and state["capacity_clamped"] == "max"
    assert state["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-9)
    # A smaller approach on either coil needs more air than its fan moves.
    for de, dc in [(0.999, 1.0), (1.0, 0.999)]:
        tighter = r32._calc_state(
            dT_ref_evap=de * ceiling["dT_ref_evap [K]"],
            dT_ref_cond=dc * ceiling["dT_ref_cond [K]"],
            Q_r_iu=-1.0e6,
            T0=-15.0,
            T_a_room=20.0,
        )
        assert tighter is None or not tighter["converged"]


def test_a_request_just_below_the_ceiling_is_met_and_one_above_is_not(r32):
    for T0 in (-15.0, 7.0):
        ceiling = r32.max_capacity(T0=T0, T_a_room=20.0, mode="heating")["Q_max [W]"]
        below = _solve(r32, -0.999 * ceiling, T0=T0, T_a_room=20.0)
        assert below["capacity_clamped"] is None
        assert below["Q_ref_iu [W]"] == pytest.approx(0.999 * ceiling, rel=1e-9)
        above = _solve(r32, -1.001 * ceiling, T0=T0, T_a_room=20.0)
        assert above["capacity_clamped"] == "max"
        assert above["Q_ref_iu [W]"] == pytest.approx(ceiling, rel=1e-9)
        # No jump in the input across the ceiling.
        assert above["E_tot [W]"] == pytest.approx(below["E_tot [W]"], rel=5e-3)


# ── what stops the unit is named as the water-heating models name it ──────


def test_the_binding_names_the_envelope_limit():
    r32 = AirSourceHeatPump(ref="R32", defrost=None, T_dis_max=T_DIS_MAX_COLD)
    hot = _solve(r32, -6000.0, **COLD)
    assert hot["capacity_clamped"] == "max" and hot["capacity_binding"] == BINDING_DISCHARGE
    assert hot["T_ref_cmp_out [°C]"] == pytest.approx(r32.T_dis_max, abs=2 * DISCHARGE_TOL_K)
    assert hot["dT_ref_superheat [K]"] > 0.0
    assert hot["cmp_rpm [rpm]"] < r32.rps_max * 60.0

    lifted = AirSourceHeatPump(ref="R32", defrost=None, PR_cycle_max=5.0, T_dis_max=None)
    out = _solve(lifted, -6000.0, T0=-15.0, T_a_room=20.0)
    assert out["capacity_clamped"] == "max" and out["capacity_binding"] == BINDING_PRESSURE_RATIO
    assert out["pr_cmp [-]"] == pytest.approx(5.0, rel=2e-3) and out["pr_cmp [-]"] <= 5.0
    assert out["cmp_rpm [rpm]"] < lifted.rps_max * 60.0

    # The search box as the limit: one the indoor coil reaches before the compressor does.
    boxed = AirSourceHeatPump(defrost=None, dT_approach_bounds=(1.0, 20.0))
    mild = _solve(boxed, -6000.0, T0=7.0, T_a_room=20.0)
    assert mild["capacity_clamped"] == "max" and mild["capacity_binding"] == "cycle"


def test_a_condition_without_any_operating_point_names_the_limit_at_the_least_lift_point():
    """R717 at -25 degC / 20 degC was ``pr_above_max``, read off a probe at a 15 K + 15 K approach.

    On the compressor maps of 2026-11-21 (#222) that condition runs; at -30 degC / 24 degC no duty does.
    """
    ammonia = AirSourceHeatPump(ref="R717", defrost=None)
    ceiling = ammonia.max_capacity(T0=-30.0, T_a_room=24.0, mode="heating")
    assert ceiling["binding"] == "infeasible" and ceiling["Q_max [W]"] == 0.0
    out = _solve(ammonia, -2000.0, T0=-30.0, T_a_room=24.0)
    assert not out["hp_is_on"] and out["Q_ref_iu [W]"] == 0.0 and out["E_tot [W]"] == 0.0
    assert out["failure_reason"] == "discharge_temp_above_max"


# ── the least-power search enters a thin feasible set ─────────────────────


def test_the_search_is_not_left_on_the_flat_stretch_at_the_discharge_limit():
    """R410A, -25 degC / 20 degC: 1,131 W was returned at 2.25 kW where 929 W delivers the same heat.

    Under the discharge-temperature control the input hardly depends on the
    outdoor approach, and the refinement stopped there with the outdoor fan at
    a quarter of its airflow -- or not, from one duty to the next: 1,149 W at
    2,300 W and 958 W at 2,304 W.

    On the compressor maps of 2026-11-21 (#222) R410A discharges at 95 degC
    there, far from its limit; the scenario is R32 at -25 degC / 26 degC with
    a limit of 128 degC, where the least input runs at the limit across these
    duties, with 1.14 to 0.47 K of superheat. Without the control the unit
    delivers 1.9 kW there: with the 3 K superheat (#373) a larger duty
    discharges hotter.
    """
    hp = AirSourceHeatPump(ref="R32", defrost=None, x_suction_min=0.9, T_dis_max=128.0)
    dry = _solve(AirSourceHeatPump(ref="R32", defrost=None, T_dis_max=128.0), -2250.0, T0=-25.0, T_a_room=26.0)
    assert dry["capacity_binding"] == BINDING_DISCHARGE and dry["Q_ref_iu [W]"] < 1900.0
    power = []
    for duty in (2200.0, 2250.0, 2300.0, 2304.0):
        out = _solve(hp, -duty, T0=-25.0, T_a_room=26.0)
        assert out["capacity_clamped"] is None and out["Q_ref_iu [W]"] == pytest.approx(duty, rel=1e-9)
        assert out["T_ref_cmp_out [°C]"] == pytest.approx(hp.T_dis_max, abs=DISCHARGE_TOL_K)
        assert out["dV_ou_a [m3/s]"] > 0.57 * hp.dV_ou_fan_a_max
        assert 0.0 < out["dT_ref_superheat [K]"] < 1.15
        power.append(out["E_tot [W]"])
    assert power[1] < 940.0
    # More heat costs more, and 4 W more heat costs about 2 W.
    assert power[0] < power[1] < power[2] < power[3]
    assert power[3] - power[2] < 5.0


def test_ordinary_duties_are_where_they_were(r32):
    """The least-lift start is a second start: it replaces the result only for a material gain."""
    # Recorded on the ten-constant maps (#442; 383.0913 and 680.9552 W on the maps before).
    # Recorded on the default maps when the marker stopped holding the maps of 2026-11-21 (#274; 383.0346 and
    # 681.0331 W on those). Recorded on the compressor maps of 2026-11-21 (#222; 361.5508 and
    # 682.1121 W on the map the marker gave before). Re-baselined before that
    # when both coils took the density of the air they draw in (360.9873 and
    # 669.6156 W with 15 °C standard air): in cooling both coils move warm,
    # lighter air -- 6.5 % less mass outdoors at 35 °C, 4 % less indoors at
    # 27 °C -- so the lift and the input rose by 1.9 %.
    out = _solve(r32, -2000.0, T0=7.0, T_a_room=20.0)
    assert out["capacity_clamped"] is None
    assert out["E_tot [W]"] == pytest.approx(435.2577159, rel=1e-6)
    cooling = _solve(r32, 3000.0, T0=35.0, T_a_room=27.0, RH_room=0.0)  # the dry indoor coil
    assert cooling["capacity_clamped"] is None
    assert cooling["E_tot [W]"] == pytest.approx(753.6525603, rel=1e-5)


def test_cooling_ceiling_is_flat_out_too(r32):
    ceiling = r32.max_capacity(T0=40.0, T_a_room=24.0, mode="cooling")
    out = _solve(r32, 8000.0, T0=40.0, T_a_room=24.0)
    assert out["capacity_clamped"] == "max"
    assert out["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-9)
    assert ceiling["binding"] in {"compressor", "cycle"}
