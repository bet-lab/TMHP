"""The wet indoor coil of ``AirSourceHeatPump`` on units whose fan flow limits are constrained (#205).

A fan held at one flow (equal smallest and largest flow) or with a high
smallest flow is what a building simulation that knows the indoor airflow
passes, and the same user passes the room humidity. With ``RH_room``:

- the capacity ceiling of a unit whose outdoor fan runs at one flow is the
  largest duty that runs, and a larger request runs at it;
- a request below the smallest duty a constant-speed fan leaves on the
  pressure-ratio floor has no operating point and is off for the coil
  (``"hx_not_converged"``); no larger duty is run in its place (#278);
- so is one where that smallest duty lies above twice the nameplate.
"""

from __future__ import annotations

import inspect
import math
import warnings
from pathlib import Path

import pytest

from tests._docs_figures import sentence, value
from tmhp import AirSourceHeatPump

#: The suction superheat these scenarios were found with [K]: the default before #357 (5 K now). The ceilings,
#: and the conditions at which a request does or does not reach them, are tuned to it.
SUPERHEAT_K = 3.0
#: The superheat of a unit built without one [K]: the unit the model page speaks of.
DEFAULT_SUPERHEAT_K = inspect.signature(AirSourceHeatPump).parameters["dT_superheat"].default
PAGE = Path(__file__).resolve().parents[1] / "docs" / "source" / "concepts" / "models" / "ashp.rst"


def _build(**kwargs) -> AirSourceHeatPump:
    kwargs.setdefault("dT_superheat", SUPERHEAT_K)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return AirSourceHeatPump(**kwargs)


@pytest.fixture(scope="module")
def default():
    return _build()


# ---------------------------------------------------------------------------
# 1. Outdoor fan held at one flow: the ceiling
# ---------------------------------------------------------------------------

MILD_HOT_ROOM = dict(T0=15.0, T_a_room=35.0, RH_room=1.0)


@pytest.fixture(scope="module")
def outdoor_held(default):
    flow = default.dV_ou_fan_a_max
    return _build(dV_ou_fan_a_min=flow, dV_ou_fan_a_max=flow)


@pytest.fixture(scope="module")
def outdoor_held_ceiling(outdoor_held):
    return outdoor_held.max_capacity(15.0, 35.0, mode="cooling", RH_room=1.0)


def test_ceiling_of_a_unit_with_its_outdoor_fan_held_is_the_largest_duty_that_runs(outdoor_held, outdoor_held_ceiling):
    # 0 W and "infeasible" were reported: at most duties the outdoor coil at its one flow carries
    # more than its duty where the pressure-ratio floor holds the condensing temperature, and the
    # ceiling search took none of them for a duty that runs.
    # (14.18 kW on the efficiency models before #223; 13.68 kW, with 13.66 kW run on request, before the
    # rating-point LMTD defaults of #311; 12.93 kW before the ten-constant maps, #442.)
    assert outdoor_held_ceiling["binding"] == "cycle"
    assert outdoor_held_ceiling["Q_max [W]"] == pytest.approx(13180.85, rel=1.5e-3)
    for duty in (4000.0, 12000.0, 13170.0):
        row = outdoor_held.analyze_steady(duty, **MILD_HOT_ROOM, verbose=False)
        assert row["failure_reason"] == "none" and row["capacity_clamped"] is None, duty
        assert row["Q_ref_iu [W]"] == pytest.approx(duty, rel=1e-9)
    # The largest duty that runs on request is not above the ceiling (to the ceiling's tolerance).
    assert outdoor_held_ceiling["Q_max [W]"] >= 13170.0 * (1.0 - 1e-3)


@pytest.mark.parametrize("request_W", [14000.0, 20000.0])
def test_request_above_the_ceiling_of_a_unit_with_its_outdoor_fan_held_runs_at_it(
    outdoor_held, outdoor_held_ceiling, request_W
):
    # The best capacity-limited candidate of the search was delivered, not the ceiling (13,773 W
    # under a ceiling of 14,181 W, on the efficiency models before #223).
    row = outdoor_held.analyze_steady(request_W, **MILD_HOT_ROOM, verbose=False)
    assert row["failure_reason"] == "none" and row["capacity_clamped"] == "max"
    assert row["capacity_binding"] == "cycle"
    assert row["Q_ref_iu [W]"] == pytest.approx(outdoor_held_ceiling["Q_max [W]"], rel=1e-9)
    assert row["Q_unmet [W]"] == pytest.approx(request_W - row["Q_ref_iu [W]"], rel=1e-9)


def test_dry_ceiling_of_a_unit_with_its_outdoor_fan_held_is_unchanged(outdoor_held):
    dry = outdoor_held.max_capacity(15.0, 35.0, mode="cooling", RH_room=0.0)
    # 7275.037327591837 before the rating-point LMTD defaults (#311)
    assert dry["Q_max [W]"] == pytest.approx(7204.832967079962, rel=1e-12) and dry["binding"] == "cycle"


# ---------------------------------------------------------------------------
# 2. Indoor fan held at one flow: small requests have no operating point
# ---------------------------------------------------------------------------

MILD = dict(T0=15.0, T_a_room=27.0)


@pytest.fixture(scope="module")
def indoor_held(default):
    flow = default.dV_iu_fan_a_max
    return _build(dV_iu_fan_a_min=flow, dV_iu_fan_a_max=flow)


def test_a_wet_request_a_held_indoor_fan_cannot_carry_is_off(indoor_held):
    # 2,100 W was the request before the ten-constant maps (#442), on which the wet coil carries it.
    dry = indoor_held.analyze_steady(2000.0, **MILD, RH_room=0.0, verbose=False)
    assert dry["failure_reason"] == "none" and dry["capacity_clamped"] is None
    assert dry["Q_ref_iu [W]"] == pytest.approx(2000.0, rel=1e-9)

    # The wet coil at its one flow evaporates warm, and at the pressure-ratio floor above it the outdoor coil
    # rejects more than the cycle hands it even at its smallest airflow: no operating point, the unit off for
    # the coils.
    row = indoor_held.analyze_steady(2000.0, **MILD, RH_room=1.0, verbose=False)
    assert row["failure_reason"] == "hx_not_converged" and row["capacity_clamped"] is None
    assert row["Q_ref_iu [W]"] == 0.0 and row["Q_unmet [W]"] == pytest.approx(2000.0, rel=1e-12)
    assert math.isnan(row["Q_min [W]"])

    # From about 2,100 W the outdoor coil closes. The indoor coil could carry more than these duties at the
    # approach its superheat needs (3.5 K here) and runs there with area to spare (#373): 2,250 W was refused.
    for load in (2250.0, 2500.0):
        above = indoor_held.analyze_steady(load, **MILD, RH_room=1.0, verbose=False)
        assert above["failure_reason"] == "none" and above["capacity_clamped"] is None
        assert above["Q_ref_iu [W]"] == pytest.approx(load, rel=1e-9) and math.isnan(above["Q_min [W]"])
        assert MILD["T_a_room"] - above["T_ref_evap_sat [°C]"] == pytest.approx(SUPERHEAT_K + 0.5, abs=1e-9)
        assert above["dT_ref_superheat [K]"] == SUPERHEAT_K


@pytest.mark.parametrize("load", [200.0, 1200.0])
def test_small_wet_requests_of_a_held_indoor_fan_are_off(indoor_held, load):
    row = indoor_held.analyze_steady(load, **MILD, RH_room=1.0, verbose=False)
    assert row["failure_reason"] == "hx_not_converged" and row["capacity_clamped"] is None
    assert row["Q_ref_iu [W]"] == 0.0 and row["Q_unmet [W]"] == pytest.approx(load, rel=1e-12)


def test_dry_failure_reason_of_a_held_fan_is_unchanged(default):
    # The dry search of a constant-speed fan names no least-lift reason, as on main.
    indoor, outdoor = default.dV_iu_fan_a_max, default.dV_ou_fan_a_max
    held = _build(dV_iu_fan_a_min=indoor, dV_iu_fan_a_max=indoor, dV_ou_fan_a_min=outdoor, dV_ou_fan_a_max=outdoor)
    row = held.analyze_steady(200.0, 25.0, 27.0, RH_room=0.0, verbose=False)
    assert row["failure_reason"] == "hx_not_converged" and row["Q_ref_iu [W]"] == 0.0


# ---------------------------------------------------------------------------
# 3. High smallest flows: nothing runs below twice the nameplate
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def high_minimum(default):
    # Both smallest flows at 65 % of the largest.
    return _build(dV_iu_fan_a_min=0.65 * default.dV_iu_fan_a_max, dV_ou_fan_a_min=0.65 * default.dV_ou_fan_a_max)


def test_wet_requests_below_what_high_smallest_flows_allow_are_off(high_minimum):
    dry = high_minimum.analyze_steady(4000.0, **MILD_HOT_ROOM | {"RH_room": 0.0}, verbose=False)
    assert dry["failure_reason"] == "none" and dry["Q_ref_iu [W]"] == pytest.approx(4000.0, rel=1e-9)

    # Every duty up to about 8.2 kW is refused by the fans' smallest flows (8.4 kW before the
    # rating-point LMTD defaults of #311, 8.1 kW before the ten-constant maps, #442).
    for load in (4000.0, 8000.0):
        row = high_minimum.analyze_steady(load, **MILD_HOT_ROOM, verbose=False)
        assert row["failure_reason"] == "hx_not_converged" and row["capacity_clamped"] is None
        assert row["Q_ref_iu [W]"] == 0.0 and row["Q_unmet [W]"] == pytest.approx(load, rel=1e-12)

    above = high_minimum.analyze_steady(8750.0, **MILD_HOT_ROOM, verbose=False)
    assert above["failure_reason"] == "none" and above["capacity_clamped"] is None
    assert above["Q_ref_iu [W]"] == pytest.approx(8750.0, rel=1e-9)
    ceiling = high_minimum.max_capacity(15.0, 35.0, mode="cooling", RH_room=1.0)
    assert ceiling["binding"] == "cycle" and ceiling["Q_max [W]"] > 8750.0


def test_the_least_heat_the_model_page_gives_for_high_smallest_flows(default):
    (cell,) = sentence(
        PAGE.read_text(encoding="utf-8"),
        "with both at 65 % of the largest, nothing below about {} kW runs at 15 °C outdoor and a saturated 35 °C room.",
    )
    unit = _build(
        dT_superheat=DEFAULT_SUPERHEAT_K,
        dV_iu_fan_a_min=0.65 * default.dV_iu_fan_a_max,
        dV_ou_fan_a_min=0.65 * default.dV_ou_fan_a_max,
    )
    above, below = (
        unit.analyze_steady(1000.0 * value(cell) + step, **MILD_HOT_ROOM, verbose=False) for step in (60.0, -60.0)
    )
    assert above["failure_reason"] == "none" and above["capacity_clamped"] is None
    assert below["failure_reason"] == "hx_not_converged" and below["Q_ref_iu [W]"] == 0.0


# ---------------------------------------------------------------------------
# 4. The ceiling where the duties that run are a band no rung of the search falls in
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def both_held(default):
    indoor, outdoor = default.dV_iu_fan_a_max, default.dV_ou_fan_a_max
    return _build(dV_iu_fan_a_min=indoor, dV_iu_fan_a_max=indoor, dV_ou_fan_a_min=outdoor, dV_ou_fan_a_max=outdoor)


def test_ceiling_of_a_unit_with_both_fans_held_is_the_top_of_its_band(both_held):
    # With both fans at one airflow the coils balance in a band of duties only: below it they
    # carry more than the duty (the pressure ratio is on its floor), above it the outdoor coil
    # is at its widest approach. 0 W and "infeasible" were reported for the ceiling.
    ceiling = both_held.max_capacity(15.0, 35.0, mode="cooling", RH_room=1.0)
    assert ceiling["binding"] == "cycle"
    # 13676.88 before the rating-point LMTD defaults (#311); 12925.57 before the ten-constant maps (#442)
    assert ceiling["Q_max [W]"] == pytest.approx(13179.97, rel=1.5e-3)
    below = both_held.analyze_steady(4000.0, **MILD_HOT_ROOM, verbose=False)
    assert below["failure_reason"] == "hx_not_converged" and below["capacity_clamped"] is None
    assert below["Q_ref_iu [W]"] == 0.0 and below["Q_unmet [W]"] == pytest.approx(4000.0, rel=1e-12)
    inside = both_held.analyze_steady(12500.0, **MILD_HOT_ROOM, verbose=False)
    assert inside["failure_reason"] == "none" and inside["Q_ref_iu [W]"] == pytest.approx(12500.0, rel=1e-9)
    above = both_held.analyze_steady(20000.0, **MILD_HOT_ROOM, verbose=False)
    assert above["failure_reason"] == "none" and above["capacity_clamped"] == "max"
    assert above["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-9)


def test_ceiling_of_fans_with_a_narrow_range_is_found_where_small_requests_have_no_point():
    # Fans that modulate by a few percent: the least-lift point of no duty runs here, and the
    # ceiling was 0 W while 9.9 kW ran on request (10.16 kW flat out then; 9.85 kW on the
    # efficiency map of #223; 9.87 kW on the PR maps of #247).
    stiff = _build(
        dV_ou_fan_a_min=0.55,
        dV_ou_fan_a_max=0.6,
        dV_ou_fan_a_rated=0.6,
        dV_iu_fan_a_min=0.19,
        dV_iu_fan_a_max=0.2,
        dV_iu_fan_a_rated=0.2,
    )
    ceiling = stiff.max_capacity(-5.0, 21.0, mode="cooling", RH_room=1.0)
    # 9846.2 on the ln PR maps of ossorio-r290-te-2026-11-21 (#247); 9873.0 before the rating-point
    # LMTD defaults (#311); 9920.26 before the ten-constant maps (#442)
    assert ceiling["binding"] == "compressor" and ceiling["Q_max [W]"] == pytest.approx(10050.75, rel=2e-3)
    row = stiff.analyze_steady(200.0, -5.0, 21.0, RH_room=1.0, verbose=False)
    assert row["failure_reason"] == "hx_not_converged" and row["Q_ref_iu [W]"] == 0.0
    above = stiff.analyze_steady(20000.0, -5.0, 21.0, RH_room=1.0, verbose=False)
    assert above["failure_reason"] == "none" and above["capacity_clamped"] == "max"
    assert above["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-9)


# ---------------------------------------------------------------------------
# 5. The dry model's lower end quoted on the model page
# ---------------------------------------------------------------------------


def test_dry_lower_end_quoted_on_the_model_page():
    # docs/source/concepts/models/ashp.rst, "Room air that holds any water vapour gets this treatment". Outdoor 0 degC.
    # The dry coil runs from about 1,138 W (from between 1,150 and 1,160 W before the rating-point
    # LMTD defaults of #311, when 1,150 W was the refused request here); 1,130 W is the one the page
    # quotes.
    default = _build(dT_superheat=DEFAULT_SUPERHEAT_K)
    runs = default.analyze_steady(1200.0, 0.0, 27.0, RH_room=0.0, verbose=False)
    assert runs["failure_reason"] == "none" and runs["capacity_clamped"] is None
    assert runs["Q_ref_iu [W]"] == pytest.approx(1200.0, rel=1e-9)
    refused = default.analyze_steady(1130.0, 0.0, 27.0, RH_room=0.0, verbose=False)
    assert refused["failure_reason"] == "cycle_invalid" and refused["Q_ref_iu [W]"] == 0.0
    wet = default.analyze_steady(1130.0, 0.0, 27.0, RH_room=0.2, verbose=False)
    assert wet["failure_reason"] == "hx_not_converged" and wet["Q_ref_iu [W]"] == 0.0
    assert default.analyze_steady(1300.0, 0.0, 27.0, RH_room=0.2, verbose=False)["failure_reason"] == "none"


# ---------------------------------------------------------------------------
# 6. A duty the ordinary search ends short of is not the ceiling
# ---------------------------------------------------------------------------


def _searched_trial(model, runs: tuple[tuple[float, float], ...], floor: float):
    """A trial of the wet ceiling search for a unit whose least-lift point no duty has.

    The duties inside one of the bands ``runs`` run; below ``floor`` the fans' smallest airflows
    refuse the duty; anywhere else the ordinary search ends with the compressor flat out, short of it.
    """
    calls: list[float] = []

    def trial(q, start=None):
        calls.append(q)
        if any(low <= q <= high for low, high in runs):
            return (q / 2000.0, q / 1000.0), {"Q_ref_iu [W]": q}, None
        if q < floor:
            return (1.0, 1.0), None, model._MIN_AIRFLOW
        return (20.0, 10.0), None, model._SEARCH_FLAT_OUT

    return trial, calls


def test_a_duty_the_search_ends_short_of_names_no_limit(default):
    assert default._SEARCH_FLAT_OUT not in default._LIMIT_REASONS
    # The binding of a ceiling found under such a duty is the compressor's.
    assert default._binding_of(default._SEARCH_FLAT_OUT) == "compressor"


def test_wet_ceiling_search_looks_above_a_duty_the_search_ended_short_of(default):
    # Two bands run: 14 to 18.2 kW and 22.2 to 23.4 kW. The rungs at 80 % and 60 % of the top
    # (25.3 and 19 kW) end short of the duty; taken for limits of the machine they put the
    # ceiling at 18.2 kW, under 5 kW that run.
    trial, _ = _searched_trial(default, runs=((14_000.0, 18_236.0), (22_163.0, 23_400.0)), floor=14_000.0)
    x, state, reason = default._largest_deliverable_wet_duty(trial, 31_661.0, 1e-3)
    assert state["Q_ref_iu [W]"] == pytest.approx(23_400.0, rel=1.5e-3) and state["Q_ref_iu [W]"] <= 23_400.0
    assert default._binding_of(reason) == "compressor"


def test_wet_ceiling_search_finds_a_band_between_a_rung_refused_from_below_and_one_ended_short(default):
    # One band, between the rungs at 60 % and 80 % of the top, and no rung in it: 0 W was the
    # answer when the rung at 80 % counted as a limit of the machine and nothing ran under it.
    trial, _ = _searched_trial(default, runs=((22_163.0, 23_400.0),), floor=22_163.0)
    x, state, reason = default._largest_deliverable_wet_duty(trial, 31_661.0, 1e-3)
    assert x is not None and state is not None
    assert state["Q_ref_iu [W]"] == pytest.approx(23_400.0, rel=1.5e-3) and state["Q_ref_iu [W]"] <= 23_400.0
    assert default._binding_of(reason) == "compressor"


def test_ceiling_of_a_stiff_outdoor_fan_is_above_every_duty_that_runs_on_request():
    # A 10 kW unit whose outdoor fan runs at no less than 90 % of its largest flow, outdoor -10 degC,
    # saturated 21 degC room: 18.0 to 20.1 kW end with the compressor flat out at the widest indoor
    # approach (17.4 to 20 kW before the ten-constant maps, #442), and 22.5 kW runs at a narrower
    # one. The top of the lower band was reported for the ceiling (18.24 kW on the efficiency models before #223, with 18.5 to 21 kW flat out).
    base = _build(hp_capacity=10000.0)
    stiff = _build(hp_capacity=10000.0, dV_ou_fan_a_min=0.9 * base.dV_ou_fan_a_max)
    room = dict(T0=-10.0, T_a_room=21.0, RH_room=1.0)
    running = stiff.analyze_steady(22500.0, **room, verbose=False)
    assert running["failure_reason"] == "none" and running["capacity_clamped"] is None
    assert running["Q_ref_iu [W]"] == pytest.approx(22500.0, rel=1e-9)
    ceiling = stiff.max_capacity(-10.0, 21.0, mode="cooling", RH_room=1.0)
    assert ceiling["binding"] == "compressor" and ceiling["Q_max [W]"] >= 22500.0
    above = stiff.analyze_steady(30000.0, **room, verbose=False)
    assert above["failure_reason"] == "none" and above["capacity_clamped"] == "max"
    # The ceiling to the 0.1 % it is searched to. The row's own search of the ceiling and the one of
    # max_capacity both land on 23,848 W (23,853 W with rel_tol=1e-5; 23,523 and 23,527 W before the
    # ten-constant maps, #442). Before the rating-point LMTD defaults (#311) the row's landed 0.04 % above (23,225 against 23,216 W) since the
    # coil takes frost out below 0.01 degC with the heat of sublimation (#279); before that, both
    # were 23,209 W.
    assert above["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-3)
    assert above["Q_ref_iu [W]"] >= 22500.0


def test_wet_ceiling_search_looks_between_two_rungs_that_give_no_side(default):
    # The band of the stiff outdoor fan without the lower one: 22.2 to 23.4 kW run, the search
    # ends short of every duty above the band and of 18.5 to 22.2 kW under it, and the fans'
    # smallest airflows refuse what is below. The rungs at 80 % and 60 % of the top (25.3 and
    # 19 kW) both end short -- neither says on which side the band is -- and the rung at 45 % is
    # refused from below: bisecting between those two only, the band above them was never tried.
    trial, calls = _searched_trial(default, runs=((22_163.0, 23_400.0),), floor=18_500.0)
    x, state, reason = default._largest_deliverable_wet_duty(trial, 31_661.0, 1e-3)
    assert x is not None and state is not None
    assert state["Q_ref_iu [W]"] == pytest.approx(23_400.0, rel=1.5e-3) and state["Q_ref_iu [W]"] <= 23_400.0
    assert default._binding_of(reason) == "compressor"


def test_wet_ceiling_search_ends_where_everything_is_refused_from_below(default):
    # Nothing runs and every duty is refused by the fans' smallest airflows: no duty under the
    # top can run, and the search does not go looking between the rungs.
    trial, calls = _searched_trial(default, runs=(), floor=1.0e9)
    x, state, reason = default._largest_deliverable_wet_duty(trial, 31_661.0, 1e-3)
    assert x is None and state is None and reason == default._MIN_AIRFLOW
    assert len(set(calls)) == 1 + len(default._CEILING_LADDER)


def test_wet_ceiling_search_looks_above_a_bisection_step_that_ended_short(default):
    # The rung at 60 % of the top (19 kW) is refused from below and the one at 80 % (25.3 kW) ends
    # short: the band is bisected for between them. The first middle (22.2 kW) ends short as
    # well -- which does not say the band is under it -- and 22.6 to 23.5 kW run above it.
    trial, _ = _searched_trial(default, runs=((22_600.0, 23_500.0),), floor=20_000.0)
    x, state, reason = default._largest_deliverable_wet_duty(trial, 31_661.0, 1e-3)
    assert x is not None and state is not None
    assert state["Q_ref_iu [W]"] == pytest.approx(23_500.0, rel=1.5e-3) and state["Q_ref_iu [W]"] <= 23_500.0
    assert default._binding_of(reason) == "compressor"


# ---------------------------------------------------------------------------
# 7. Two bands of running duties: the ceiling is the top of the upper one
# ---------------------------------------------------------------------------


def test_wet_ceiling_search_starts_from_what_the_refused_top_delivered(default):
    # Two bands, the upper one narrow: 14 to 18.2 kW and 22.2 to 22.4 kW. No rung, middle or probe
    # of the search falls in the upper band, and 18.2 kW was the ceiling. The search that ends
    # short of the top says what it delivered there, flat out: the top of the upper band.
    bands = ((14_000.0, 18_236.0), (22_163.0, 22_400.0))
    trial, calls = _searched_trial(default, runs=bands, floor=14_000.0)

    def lead(q):
        below = [high for _, high in bands if high < q]
        return max(below) if below else None

    without = default._largest_deliverable_wet_duty(trial, 31_661.0, 1e-3)
    assert without[1]["Q_ref_iu [W]"] == pytest.approx(18_236.0, rel=1.5e-3)
    x, state, reason = default._largest_deliverable_wet_duty(trial, 31_661.0, 1e-3, lead)
    assert state["Q_ref_iu [W]"] == pytest.approx(22_400.0, rel=1.5e-3) and state["Q_ref_iu [W]"] <= 22_400.0
    assert default._binding_of(reason) == "compressor"


@pytest.mark.parametrize(
    ("smallest", "capacity", "outdoor", "room", "inside", "top"),
    [
        # The top of the lower band was reported while the upper one ran on request: 12.82 kW
        # against 15.4 to 16.4 kW on the efficiency models before #223. The bands are now 9.0 to
        # 12.6 kW and 13.9 to 17.3 kW (9.1 to 12.2 and 14.3 to 16.2 kW, top 16151.5 W, on the ln PR
        # maps of ossorio-r290-te-2026-11-21, #247; 9.2 to 12.2 and 14.4 to 16.4 kW, top 16358.6 W,
        # before the rating-point LMTD defaults of #311; 8.9 to 12.2 and 14.0 to 17.0 kW, top
        # 17033.0 W, before the ten-constant maps, #442).
        (0.85, 7000.0, -10.0, 21.0, 15800.0, 17263.34),
        # 23.26 kW against 28.4 kW then. The bands are now 18.1 to 23.0 kW and 26.4 to 29.4 kW
        # (17.9 to 22.2 and 26.7 to 28.2 kW, top 28225.8 W, on the ln PR maps of
        # ossorio-r290-te-2026-11-21, #247; 18.0 to 22.2 and 26.7 to 28.6 kW, top 28608.8 W, before
        # the rating-point LMTD defaults of #311; 17.8 to 22.2 and 26.4 to 29.1 kW, top 29071.1 W,
        # before the ten-constant maps, #442).
        (0.90, 12000.0, -10.0, 23.0, 27600.0, 29359.81),
    ],
)
def test_ceiling_of_a_stiff_outdoor_fan_is_the_top_of_its_upper_band(smallest, capacity, outdoor, room, inside, top):
    # An outdoor fan that runs at no less than 85 or 90 % of its largest flow, in cold weather with
    # a saturated room: the duties that run are two bands, and between them the compressor is flat
    # out at the widest indoor approach.
    base = _build(hp_capacity=capacity)
    stiff = _build(hp_capacity=capacity, dV_ou_fan_a_min=smallest * base.dV_ou_fan_a_max)
    running = stiff.analyze_steady(inside, outdoor, room, RH_room=1.0, verbose=False)
    assert running["failure_reason"] == "none" and running["capacity_clamped"] is None
    assert running["Q_ref_iu [W]"] == pytest.approx(inside, rel=1e-9)
    ceiling = stiff.max_capacity(outdoor, room, mode="cooling", RH_room=1.0)
    assert ceiling["binding"] == "compressor"
    assert ceiling["Q_max [W]"] == pytest.approx(top, rel=3e-3) and ceiling["Q_max [W]"] >= inside
    above = stiff.analyze_steady(1.5 * top, outdoor, room, RH_room=1.0, verbose=False)
    assert above["failure_reason"] == "none" and above["capacity_clamped"] == "max"
    # The top of a band is bisected to 0.1 %, so duties within that of the reported ceiling still
    # run when asked for (first case, on the ln PR maps before #247: 16,157.39 W in full against a
    # reported 16,151.51 W, on macOS and Linux alike). Which of them a request far above ends on is
    # the reported ceiling to the last digits on macOS and 16,157.39 W on Linux (3.6e-4 apart): the
    # same search tolerance.
    assert above["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-3)


def test_what_the_refused_top_delivered_does_not_replace_the_ladder(default):
    # The search of the top can end flat out in the lower band while a rung of the ladder runs in
    # the upper one (25.3 kW, 80 % of the top): the duty it delivered is one more duty to try, not
    # where the search starts.
    bands = ((14_000.0, 18_236.0), (25_000.0, 25_500.0))
    trial, _ = _searched_trial(default, runs=bands, floor=14_000.0)
    x, state, reason = default._largest_deliverable_wet_duty(trial, 31_661.0, 1e-3, lambda q: 18_236.0)
    assert state["Q_ref_iu [W]"] == pytest.approx(25_500.0, rel=1.5e-3) and state["Q_ref_iu [W]"] <= 25_500.0
    without = default._largest_deliverable_wet_duty(trial, 31_661.0, 1e-3)
    assert state["Q_ref_iu [W]"] >= without[1]["Q_ref_iu [W]"]


def test_what_the_refused_top_delivered_is_tried_where_no_duty_was_found(default):
    # One narrow band that no rung, gap probe or bisection step falls in: the lead finds it.
    bands = ((22_163.0, 22_400.0),)
    trial, _ = _searched_trial(default, runs=bands, floor=1_000.0)
    assert default._largest_deliverable_wet_duty(trial, 31_661.0, 1e-3)[1] is None
    x, state, reason = default._largest_deliverable_wet_duty(trial, 31_661.0, 1e-3, lambda q: 22_400.0)
    assert state is not None and state["Q_ref_iu [W]"] == pytest.approx(22_400.0, rel=1.5e-3)
