"""The searches of the wet indoor coil use each other's operating points (#205).

With ``RH_room`` a cooling condition of ``AirSourceHeatPump`` is searched two ways: the operating
point of a request and the largest deliverable duty (``max_capacity``). On a unit with a fan held
at one flow each samples the duty its own way and could miss a point the other had found:

- a request a little above what the unit delivers flat out reads, at its least-lift point, as
  refused by the fans' smallest airflows, as a request too small for the coil does; the flat-out
  state tells the two apart (a request too small has no operating point and is off, #278);
- the ceiling was 0 W where the low-load search had found a duty that runs, and a request above it
  was answered with the unit off;
- the flat-out ceiling was under a duty the ordinary search delivers in full;
- a dynamic step was answered from the step before it.

A point one search has verified is now a candidate of the other, and a row is that of its step
solved alone, whatever came before.

The ceiling is such a point for the request that asks for it. A request equal to what
``max_capacity`` reported -- or under it by less than the search of the ceiling tells apart -- was
answered with the unit off, or a little short, where the search of the request did not arrive at
the point the ceiling search had verified (section 6).
"""

from __future__ import annotations

import inspect
import math
import warnings
from pathlib import Path

import pandas as pd
import pytest

from tests._docs_figures import sentence, value
from tests.test_ashp_wet_coil_limits import no_room_humidity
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


def _held(capacity: float, *fans: str, **kwargs) -> AirSourceHeatPump:
    """A default unit of ``capacity`` with each named fan held at its largest flow."""
    base = _build(hp_capacity=capacity, **kwargs)
    flows = {"iu": base.dV_iu_fan_a_max, "ou": base.dV_ou_fan_a_max}
    limits = {f"dV_{fan}_fan_a_{end}": flows[fan] for fan in fans for end in ("min", "max")}
    return _build(hp_capacity=capacity, **limits, **kwargs)


def _steady(model: AirSourceHeatPump, load: float, T0: float, T_a_room: float, **kwargs) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return model.analyze_steady(load, T0, T_a_room, verbose=False, **kwargs)


def _dynamic(model: AirSourceHeatPump, loads, T0: float, T_a_room: float, RH_room: float) -> pd.DataFrame:
    steps = len(loads)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return model.analyze_dynamic(
            steps * 3600,
            3600,
            list(loads),
            [T0] * steps,
            [T_a_room] * steps,
            RH_room_schedule=[RH_room] * steps,
        )


def _rows_by_load(frame: pd.DataFrame, loads) -> dict[float, pd.Series]:
    """The rows of a run by their load, without the time columns."""
    rows = frame.drop(columns=["time [s]", "time [h]"])
    return {float(load): rows.iloc[step] for step, load in enumerate(loads)}


def _assert_same_row(row: pd.Series, reference: pd.Series) -> None:
    """Every value of ``row`` is that of ``reference``, to the last bit (NaN where it is NaN).

    The two are matched by column name: the order of a frame's columns is that of the first row
    that carried each, which is not what a row is.
    """
    assert set(row.index) == set(reference.index)
    for key in reference.index:
        got, expected = row[key], reference[key]
        missing = [value is None or (isinstance(value, float) and math.isnan(value)) for value in (got, expected)]
        assert missing[0] == missing[1], key
        if not missing[0]:
            assert got == expected, key


def _noting_calls(monkeypatch, unit: AirSourceHeatPump, *names: str) -> list[str]:
    """The names of those methods of ``unit`` that get called from here on, in order.

    Each is replaced by one that notes the call and goes on as before. A test that forbids a
    search asserts on the list after the solve: the solve makes some of its searches where an
    exception is caught, so a replacement that raises says nothing.
    """
    calls: list[str] = []
    for name in names:
        original = getattr(unit, name, None)
        if original is None:
            continue  # a search the model does not have is not made

        def noting(*args, _name=name, _original=original, **kwargs):
            calls.append(_name)
            return _original(*args, **kwargs)

        monkeypatch.setattr(unit, name, noting)
    return calls


# ---------------------------------------------------------------------------
# 1. A request the fans refuse: too small for the coil, or above the flat-out ceiling
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def small_both_held():
    return _held(2500.0, "iu", "ou")


@pytest.fixture(scope="module")
def both_held():
    return _held(4000.0, "iu", "ou")


def test_low_load_request_has_no_operating_point_while_the_unit_runs_flat_out(small_both_held):
    # Both fans at one flow, on the pressure-ratio floor: no duty near 2.5 kW runs, while the
    # unit runs flat out at 8.2 kW (`max_capacity`, and a 10 kW request ends there). 2.5 kW has no
    # operating point: the unit off for the coil, and no larger duty run in its place (#278).
    mild = dict(T0=2.0, T_a_room=35.0, RH_room=0.58)
    ceiling = small_both_held.max_capacity(2.0, 35.0, mode="cooling", RH_room=0.58)
    # 9612.94 on the ln PR maps of ossorio-r290-te-2026-11-21 (#247). The outdoor air was at 8 degC
    # and the room at 90 % (9634.24 W) before the rating-point LMTD defaults (#311): with their
    # smaller coils the ceiling there is the cycle's (8.91 kW), and the unit runs flat out with no
    # smaller duty of its own only near the humidity where nothing runs, as at 2 degC and 58 % here
    # (60 %, 8282.94 W, before the ten-constant maps, #442; nothing runs there now).
    assert ceiling["binding"] == "compressor" and ceiling["Q_max [W]"] == pytest.approx(8241.24, rel=1e-4)
    above = _steady(small_both_held, 10000.0, **mild)
    assert above["capacity_clamped"] == "max" and above["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-9)
    row = _steady(small_both_held, 2500.0, **mild)
    assert row["failure_reason"] == "hx_not_converged" and row["capacity_clamped"] is None
    assert row["Q_ref_iu [W]"] == 0.0 and row["Q_unmet [W]"] == pytest.approx(2500.0, rel=1e-12)


def test_ceiling_point_is_used_only_when_it_reproduces_as_a_request(small_both_held, monkeypatch):
    # A ceiling whose approaches do not deliver its duty is no operating point: a request a hair
    # under it, which the flat-out state would meet, is refused as before.
    # The condition of the test above (8 degC and 90 % before #311, 60 % before #442).
    ceiling = small_both_held.max_capacity(2.0, 35.0, mode="cooling", RH_room=0.58)
    request = ceiling["Q_max [W]"] * (1.0 - 1e-5)
    assert _steady(small_both_held, request, 2.0, 35.0, RH_room=0.58)["failure_reason"] == "none"
    wrong = dict(ceiling) | {"dT_ref_evap [K]": ceiling["dT_ref_evap [K]"] + 2.0}
    monkeypatch.setattr(small_both_held, "_solve_max_capacity", lambda *args, **kwargs: dict(wrong))
    row = _steady(small_both_held, request, 2.0, 35.0, RH_room=0.58)
    assert row["failure_reason"] == "hx_not_converged" and row["Q_ref_iu [W]"] == 0.0


def test_request_just_above_the_flat_out_ceiling_runs_at_it(both_held):
    # 12 kW is 1 % above what the unit delivers flat out (11.88 kW). The least-lift point of that
    # request ends where the fans' smallest airflows refuse it, so it was taken for refused from
    # below and answered with the unit off, while 13 kW ran at the ceiling.
    cold = dict(T0=0.0, T_a_room=35.0, RH_room=0.5)
    ceiling = both_held.max_capacity(0.0, 35.0, mode="cooling", RH_room=0.5)
    # 11869.94 on the ln PR maps of ossorio-r290-te-2026-11-21 (#247); 11895.41 before the
    # rating-point LMTD defaults (#311); 11770.75 before the ten-constant maps (#442)
    assert ceiling["binding"] == "compressor" and ceiling["Q_max [W]"] == pytest.approx(11879.48, rel=1e-4)
    for request in (12000.0, 13000.0):
        row = _steady(both_held, request, **cold)
        assert row["failure_reason"] == "none" and row["capacity_clamped"] == "max"
        assert row["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-9)
        assert row["Q_unmet [W]"] == pytest.approx(request - ceiling["Q_max [W]"], rel=1e-9)


def test_request_refused_from_below_asks_only_for_the_flat_out_state(both_held, monkeypatch):
    # -10 degC outdoor: the request is refused by the fans' smallest airflows. One solve of the
    # flat-out state says it is not above the ceiling; the low-load point is not searched for.
    searched = _noting_calls(monkeypatch, both_held, "_low_load_point", "_solve_max_capacity")
    row = _steady(both_held, 12000.0, -10.0, 21.0, RH_room=0.5)
    assert row["failure_reason"] == "hx_not_converged" and row["Q_ref_iu [W]"] == 0.0
    assert row["Q_unmet [W]"] == 12000.0
    assert searched == ["_solve_max_capacity"]


def test_a_forbidden_search_is_noticed_where_the_solve_catches_exceptions(both_held, monkeypatch):
    # The check of the test above, checked: 12 kW at 0 degC is answered from the flat-out ceiling
    # (`_solve_max_capacity`), asked for where the solve catches whatever is raised.
    searched = _noting_calls(monkeypatch, both_held, "_low_load_point", "_solve_max_capacity")
    row = _steady(both_held, 12000.0, 0.0, 35.0, RH_room=0.5)
    assert row["failure_reason"] == "none" and row["capacity_clamped"] == "max"
    assert searched == ["_solve_max_capacity"]


def test_requests_below_the_narrow_window_a_held_unit_runs_in_are_off(both_held):
    # 8 degC outdoor, saturated 35 degC room: the unit runs continuously in a window of duties
    # of about 13.90 to 13.92 kW only (14.31 to 14.34 kW before the rating-point LMTD defaults,
    # #311, with 14.05 and 14.32 kW asked for; 13.72 to 13.75 kW before the ten-constant maps, #442).
    # Below it no duty has an operating point (#278).
    room = dict(T0=8.0, T_a_room=35.0, RH_room=1.0)
    for request in (13300.0, 13880.0):
        row = _steady(both_held, request, **room)
        assert row["failure_reason"] == "hx_not_converged" and row["capacity_clamped"] is None
        assert row["Q_ref_iu [W]"] == 0.0 and row["Q_unmet [W]"] == pytest.approx(request, rel=1e-12)
    inside = _steady(both_held, 13912.0, **room)
    assert inside["failure_reason"] == "none" and inside["capacity_clamped"] is None
    assert inside["Q_ref_iu [W]"] == pytest.approx(13912.0, rel=1e-9)


def test_the_window_the_model_page_gives_for_a_held_unit():
    # The ends of the window at the default superheat, to 0.01 kW.
    held = _held(4000.0, "iu", "ou", dT_superheat=DEFAULT_SUPERHEAT_K)
    room = dict(T0=8.0, T_a_room=35.0, RH_room=1.0)
    least, most = sentence(
        PAGE.read_text(encoding="utf-8"),
        "the 4 kW unit at 8 °C outdoor and a saturated 35 °C room runs between {} and {} kW only.",
    )
    for end, inward in ((1000.0 * value(least), 6.0), (1000.0 * value(most), -6.0)):
        assert _steady(held, end + inward, **room)["Q_ref_iu [W]"] == pytest.approx(end + inward, rel=1e-9)
        beyond = _steady(held, end - inward, **room)
        assert beyond["failure_reason"] != "none" or beyond["capacity_clamped"] == "max"


# ---------------------------------------------------------------------------
# 2. The ceiling search takes the duty the low-load search found
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("outdoor", "humidity", "top"),
    # 14343.75, 14048.22 and 14142.44 before the rating-point LMTD defaults (#311);
    # 13746.20, 13276.88 and 13500.00 before the ten-constant maps (#442)
    [(8.0, 1.0, 13921.87), (10.0, 1.0, 13507.04), (8.0, 0.97, 13675.28)],
)
def test_ceiling_of_both_fans_held_is_found_where_small_requests_have_no_point(both_held, outdoor, humidity, top):
    # 0 W and "infeasible" were reported for the ceiling while the unit ran from 13.7 to 14.3 kW
    # (13.3 to 13.9 kW now), and a 15 kW request was answered with the unit off. 4 kW is below that range: no operating
    # point, the unit off.
    room = dict(T0=outdoor, T_a_room=35.0, RH_room=humidity)
    low = _steady(both_held, 4000.0, **room)
    assert low["failure_reason"] == "hx_not_converged" and low["Q_ref_iu [W]"] == 0.0
    ceiling = both_held.max_capacity(outdoor, 35.0, mode="cooling", RH_room=humidity)
    assert ceiling["binding"] == "cycle"
    assert ceiling["Q_max [W]"] == pytest.approx(top, rel=1.5e-3)
    above = _steady(both_held, 15000.0, **room)
    assert above["failure_reason"] == "none" and above["capacity_clamped"] == "max"
    assert above["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=2e-3)
    assert above["Q_unmet [W]"] == pytest.approx(15000.0 - above["Q_ref_iu [W]"], rel=1e-9)


def test_ceiling_search_asks_for_the_low_load_point_only_where_it_found_no_duty(both_held, monkeypatch):
    asked = _noting_calls(monkeypatch, both_held, "_low_load_point")
    # A ceiling the search finds on its own (15 degC outdoor: the band 11.8 to 13.2 kW; 12.2 to
    # 13.7 kW before the rating-point LMTD defaults, #311).
    found = both_held.max_capacity(15.0, 35.0, mode="cooling", RH_room=1.0)
    assert found["Q_max [W]"] > 0.0 and asked == []
    # One it does not.
    seeded = both_held.max_capacity(8.0, 35.0, mode="cooling", RH_room=1.0)
    assert seeded["Q_max [W]"] > 0.0 and asked == ["_low_load_point"]


def test_ceiling_from_the_low_load_point_is_the_same_whatever_was_solved_before(both_held):
    # The ceiling of this condition is searched upwards from its low-load point (the test above).
    first = _held(4000.0, "iu", "ou").max_capacity(8.0, 35.0, mode="cooling", RH_room=1.0)
    _steady(both_held, 13880.0, 8.0, 35.0, RH_room=1.0)
    both_held.max_capacity(10.0, 35.0, mode="cooling", RH_room=1.0)
    again = both_held.max_capacity(8.0, 35.0, mode="cooling", RH_room=1.0)
    assert again == first
    # 14343.75 before the rating-point LMTD defaults (#311); 13746.20 before the ten-constant maps (#442)
    assert first["binding"] == "cycle" and first["Q_max [W]"] == pytest.approx(13921.87, rel=5e-3)
    # That duty runs as a request of its own, in continuous operation.
    row = _steady(both_held, first["Q_max [W]"], 8.0, 35.0, RH_room=1.0)
    assert row["failure_reason"] == "none" and row["Q_ref_iu [W]"] == pytest.approx(first["Q_max [W]"], rel=1e-9)
    # Nothing is kept between calls.
    assert getattr(both_held, "_wet_points", None) is None


# ---------------------------------------------------------------------------
# 3. The flat-out ceiling is not under a duty the ordinary search delivers
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def large_indoor_held():
    return _held(10000.0, "iu")


def test_flat_out_ceiling_of_a_held_indoor_fan_is_what_a_request_is_delivered_up_to(large_indoor_held):
    # On the pressure-ratio floor the outdoor approach of the least-lift point ends on its lower
    # bound, where the cycle is solved with 0.5 K of subcooling; at a wider one the same speed
    # delivers 1.3 % more. 34,994.80 W was the ceiling while 35,379.74 W was delivered in full; the
    # two are 35,051.84 and 35,494.10 W on the ten-constant maps (#442).
    cold = dict(T0=-10.0, T_a_room=35.0, RH_room=1.0)
    ceiling = large_indoor_held.max_capacity(-10.0, 35.0, mode="cooling", RH_room=1.0)
    assert ceiling["binding"] == "compressor"
    # 35430.67 on the ln PR maps of ossorio-r290-te-2026-11-21 (#247); 35527.26 before the
    # rating-point LMTD defaults (#311); 35459.82 before the ten-constant maps (#442)
    assert ceiling["Q_max [W]"] == pytest.approx(35494.10, rel=1e-4)
    inside = _steady(large_indoor_held, 35379.74, **cold)
    assert inside["failure_reason"] == "none" and inside["capacity_clamped"] is None
    assert (
        inside["Q_ref_iu [W]"] == pytest.approx(35379.74, rel=1e-9) and inside["Q_ref_iu [W]"] <= ceiling["Q_max [W]"]
    )
    above = _steady(large_indoor_held, 36000.0, **cold)
    assert above["failure_reason"] == "none" and above["capacity_clamped"] == "max"
    assert above["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-9)
    assert above["cmp_rpm [rpm]"] / 60.0 == pytest.approx(large_indoor_held.rps_max, rel=1e-9)


def test_flat_out_ceiling_off_the_pressure_ratio_floor_is_the_least_lift_point(large_indoor_held, monkeypatch):
    # 35/27 degC: the condensing temperature is the approach asked for, and nothing is searched.
    searched = _noting_calls(monkeypatch, large_indoor_held, "_searched_point")
    ceiling = large_indoor_held.max_capacity(35.0, 27.0, mode="cooling", RH_room=0.5)
    # 18078.55 on the ln PR maps of ossorio-r290-te-2026-11-21 (#247); 18062.69 before the
    # rating-point LMTD defaults (#311); 17985.22 before the ten-constant maps (#442)
    assert ceiling["binding"] == "compressor" and ceiling["Q_max [W]"] == pytest.approx(18154.74, rel=1e-4)
    assert searched == []


def test_dry_ceiling_of_a_held_indoor_fan_is_unchanged(large_indoor_held, monkeypatch):
    # With room air without water vapour the ceiling is the dry search's: the indoor coil at its
    # widest approach (14.01 kW; 14.09 kW before the rating-point LMTD defaults, #311), with none of
    # the wet coil's searches.
    searched = _noting_calls(
        monkeypatch, large_indoor_held, "_searched_point", "_low_load_point", "_flat_out_point_on_the_floor"
    )
    ceiling = large_indoor_held.max_capacity(-10.0, 35.0, mode="cooling", RH_room=0.0)
    assert ceiling["binding"] == "cycle" and ceiling["Q_max [W]"] == pytest.approx(14014.78, rel=1e-6)
    assert getattr(large_indoor_held, "_wet_points", None) is None
    assert searched == []


def test_searches_the_two_tests_above_watch_are_the_ones_a_wet_ceiling_on_the_floor_makes(
    large_indoor_held, monkeypatch
):
    # A watched name the model does not have is passed over (`_noting_calls`), so that the tests
    # read on a tree without it; this is the check that the names are the model's: the wet ceiling
    # of -10 degC, on the pressure-ratio floor, asks for the flat-out state and searches it.
    searched = _noting_calls(monkeypatch, large_indoor_held, "_searched_point", "_flat_out_point_on_the_floor")
    ceiling = large_indoor_held.max_capacity(-10.0, 35.0, mode="cooling", RH_room=1.0)
    assert ceiling["binding"] == "compressor"
    assert searched[0] == "_flat_out_point_on_the_floor" and "_searched_point" in searched


# ---------------------------------------------------------------------------
# 4. A dynamic row is that of its step solved alone
# ---------------------------------------------------------------------------


def test_dynamic_rows_of_both_fans_held_do_not_depend_on_the_steps_before(both_held):
    # A row of a step is that of the step solved alone, whatever came before it.
    room = (8.0, 35.0, 1.0)
    # 14320 W ran before the rating-point LMTD defaults (#311) and 13740 W before the ten-constant maps
    # (#442); the window is now 13.90 to 13.92 kW.
    loads = (4000.0, 13880.0, 13912.0)
    after_a_smaller_load = _rows_by_load(_dynamic(both_held, loads, *room), loads)
    reverse = loads[::-1]
    reversed_rows = _rows_by_load(_dynamic(both_held, reverse, *room), reverse)
    pair = loads[1:]
    without_the_smaller = _rows_by_load(_dynamic(both_held, pair, *room), pair)
    for load in loads:
        alone = _rows_by_load(_dynamic(both_held, [load], *room), [load])[load]
        if load < 13902.0:
            assert alone["failure_reason"] == "hx_not_converged" and alone["Q_ref_iu [W]"] == 0.0
            assert alone["Q_unmet [W]"] == pytest.approx(load, rel=1e-12)
        else:
            assert alone["failure_reason"] == "none" and alone["Q_ref_iu [W]"] == pytest.approx(load, rel=1e-9)
        _assert_same_row(after_a_smaller_load[load], alone)
        _assert_same_row(reversed_rows[load], alone)
        if load in without_the_smaller:
            _assert_same_row(without_the_smaller[load], alone)


def test_dynamic_rows_of_the_default_unit_do_not_depend_on_the_steps_before():
    unit = _build()
    # The room was at 80 % (1,500 and 1,600 W) before the ten-constant maps (#442): there the speed floor now
    # refuses the small loads before the fans do.
    room = (10.0, 27.0, 0.9)
    loads = (200.0, 1550.0, 1650.0)
    as_given = _rows_by_load(_dynamic(unit, loads, *room), loads)
    reverse = loads[::-1]
    reversed_rows = _rows_by_load(_dynamic(unit, reverse, *room), reverse)
    for load in loads:
        alone = _rows_by_load(_dynamic(unit, [load], *room), [load])[load]
        # Below about 1.61 kW the fans' smallest airflows refuse every duty: the unit off.
        expected = "hx_not_converged" if load < 1610.0 else "none"
        assert alone["failure_reason"] == expected
        _assert_same_row(as_given[load], alone)
        _assert_same_row(reversed_rows[load], alone)
        steady = _steady(unit, load, room[0], room[1], RH_room=room[2])
        for key in ("Q_ref_iu [W]", "Q_min [W]", "E_tot [W]", "Q_unmet [W]", "cop_sys [-]"):
            assert alone[key] == steady[key] or (math.isnan(alone[key]) and math.isnan(steady[key])), key


def test_dynamic_run_searches_each_request_of_a_wet_condition_once():
    unit = _build()
    searches = []
    original = unit._optimize_operation

    def counted(Q_r_iu, T0, T_a_room, **kwargs):
        searches.append(abs(Q_r_iu))
        return original(Q_r_iu=Q_r_iu, T0=T0, T_a_room=T_a_room, **kwargs)

    unit._optimize_operation = counted
    try:
        frame = _dynamic(unit, (200.0, 300.0, 400.0), 10.0, 27.0, 0.9)
    finally:
        del unit._optimize_operation
    assert (frame["failure_reason"] == "hx_not_converged").all()
    # No duty but the request is searched: each step adds its own request only.
    assert searches == [200.0, 300.0, 400.0]


# ---------------------------------------------------------------------------
# 5. What the model page says of a coil above the dew point
# ---------------------------------------------------------------------------


def test_coil_above_the_dew_point_is_the_dry_coil_equation_but_not_the_dry_searches():
    # Quoted on the model page: in humid room air a request the fans' smallest airflows refuse is
    # off for the coil, also where no water condenses, and a little more runs dry; with room air
    # without water vapour, which is solved as the dry coil, it is answered with "cycle_invalid".
    # The smallest duty that runs is about 1138 W (1150 to 1160 W, -1.5 degC at 1160 W, before the
    # rating-point LMTD defaults, #311).
    unit = _build(dT_superheat=DEFAULT_SUPERHEAT_K)
    dry = _steady(unit, 1130.0, 0.0, 27.0, RH_room=0.0)
    assert dry["Q_ref_iu [W]"] == 0.0 and dry["failure_reason"] == "cycle_invalid"
    humid = _steady(unit, 1130.0, 0.0, 27.0, RH_room=0.02)
    assert humid["failure_reason"] == "hx_not_converged" and humid["capacity_clamped"] is None
    assert humid["Q_ref_iu [W]"] == 0.0 and humid["Q_unmet [W]"] == pytest.approx(1130.0, rel=1e-12)
    runs = _steady(unit, 1140.0, 0.0, 27.0, RH_room=0.02)
    assert runs["failure_reason"] == "none" and runs["Q_iu_latent [W]"] == 0.0
    assert runs["T_ref_evap_sat [°C]"] == pytest.approx(-1.1, abs=0.1)


# ---------------------------------------------------------------------------
# 6. A request at the ceiling of its condition runs at it
# ---------------------------------------------------------------------------

#: Relative width a searched ceiling is known to (the default ``rel_tol`` of ``max_capacity``).
CEILING_REL_TOL = 1e-3


def _assert_ceiling_row(row: dict, request: float, ceiling: dict) -> None:
    """``row`` is the unit at the ceiling ``max_capacity`` reported, with nothing unmet under it.

    ``Q_max [W]`` of the row is the reported ceiling itself; the delivered heat and the input are
    those of the state re-solved at the ceiling's approaches, the same to rounding.
    """
    assert row["failure_reason"] == "none" and row["converged"] and row["hp_is_on"]
    assert row["capacity_clamped"] == "max" and row["capacity_binding"] == ceiling["binding"]
    assert row["Q_max [W]"] == ceiling["Q_max [W]"]
    assert row["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-12)
    assert row["E_tot [W]"] == pytest.approx(ceiling["E_tot [W]"], rel=1e-12)
    assert row["Q_request [W]"] == request
    unmet = request - ceiling["Q_max [W]"]
    assert row["Q_unmet [W]"] == (pytest.approx(unmet, rel=1e-9) if unmet > 1e-9 * request else 0.0)


@pytest.fixture(scope="module")
def hot_day():
    """Default 10 kW unit at 46 degC outdoor, room 27 degC at 42 %: the ceiling is the condensing-temperature limit.

    The room was at 30 % (ceiling 13771.58 W) on the ln PR maps of ossorio-r290-te-2026-11-21
    (#247). On the PR maps the search of a request at that ceiling, or a hair under it, delivers it
    by itself, so the rule of section 6 was not exercised there; at 25 % it again was not delivered
    (ceiling 13572.93 W). With the heat of sublimation below 0.01 degC (#279) the search delivers it
    at 25 % (13571.74 W), and at 24 % it again does not (13528.23 W). With the rating-point LMTD
    defaults (#311) the search delivers it at 24 % (13370.40 W), and at 25 % it again does not (13419.21 W).
    With the ten-constant maps (#442) the search delivers it at 20 to 36 %, and at 42 % it again does not.
    """
    unit = _build(hp_capacity=10000.0)
    ceiling = unit.max_capacity(46.0, 27.0, mode="cooling", RH_room=0.42)
    assert ceiling["binding"] == "condensing_temperature"
    assert ceiling["Q_max [W]"] == pytest.approx(14462.81, rel=1e-6)
    return unit, ceiling


@pytest.mark.parametrize("under", [1e-3, 1e-4])
def test_request_the_search_delivers_under_the_ceiling_is_delivered_as_before(hot_day, under):
    unit, ceiling = hot_day
    request = ceiling["Q_max [W]"] * (1.0 - under)
    row = _steady(unit, request, 46.0, 27.0, RH_room=0.42)
    assert row["failure_reason"] == "none" and row["capacity_clamped"] is None
    assert row["Q_ref_iu [W]"] == pytest.approx(request, rel=1e-12) and row["Q_unmet [W]"] == 0.0


@pytest.mark.parametrize("under", [1e-5, 1e-6, 1e-7, "one float step", 0.0])
def test_request_at_the_ceiling_or_a_hair_under_it_runs_at_the_ceiling(hot_day, under):
    # 0 W and "condensing_temp_above_max" were the answer to all five: the search of the request
    # starts from its least-lift point solved loosely, which a request this close to the limit
    # reads as beyond it, and the ceiling was taken only for a request strictly above it.
    unit, ceiling = hot_day
    top = ceiling["Q_max [W]"]
    request = math.nextafter(top, 0.0) if under == "one float step" else top * (1.0 - under)
    row = _steady(unit, request, 46.0, 27.0, RH_room=0.42)
    _assert_ceiling_row(row, request, ceiling)
    assert row["Q_unmet [W]"] == 0.0
    # Over the request by no more than the search of the ceiling tells apart (to rounding at the ceiling itself).
    assert -1e-12 * top <= row["Q_ref_iu [W]"] - request <= CEILING_REL_TOL * top


@pytest.mark.parametrize("over", ["one float step", 1.05])
def test_request_above_the_ceiling_runs_at_it_as_before(hot_day, over):
    unit, ceiling = hot_day
    top = ceiling["Q_max [W]"]
    request = math.nextafter(top, math.inf) if over == "one float step" else top * over
    _assert_ceiling_row(_steady(unit, request, 46.0, 27.0, RH_room=0.42), request, ceiling)


def test_request_at_the_ceiling_the_search_delivers_is_an_ordinary_row():
    # Default 2 kW unit at 46 degC outdoor, room 27 degC at 55 %: the search of the request arrives
    # at the ceiling duty by itself, and the row is not relabelled -- the ceiling's state is taken
    # only for a request the search does not deliver. Delivered, and nothing unmet, either way.
    unit = _build(hp_capacity=2000.0)
    ceiling = unit.max_capacity(46.0, 27.0, mode="cooling", RH_room=0.55)
    top = ceiling["Q_max [W]"]
    # 4049.239 on the ln PR maps of ossorio-r290-te-2026-11-21 (#247); 4054.201 with the latent heat of
    # condensation below 0.01 degC, where the coil takes frost out with the heat of sublimation now (#279);
    # 4054.598 before the rating-point LMTD defaults (#311); 3638.649 before the ten-constant maps (#442)
    assert ceiling["binding"] == "condensing_temperature" and top == pytest.approx(3729.0984, rel=1e-6)
    row = _steady(unit, top, 46.0, 27.0, RH_room=0.55)
    assert row["failure_reason"] == "none" and row["capacity_clamped"] is None
    assert row["Q_ref_iu [W]"] == pytest.approx(top, rel=1e-12) and row["Q_unmet [W]"] == 0.0


def test_ceiling_row_is_the_same_from_under_at_and_above_the_ceiling(hot_day):
    unit, ceiling = hot_day
    top = ceiling["Q_max [W]"]
    above = _steady(unit, 1.05 * top, 46.0, 27.0, RH_room=0.42)
    for request in (top * (1.0 - 1e-5), top):
        row = _steady(unit, request, 46.0, 27.0, RH_room=0.42)
        assert set(row) == set(above)
        differing = {key for key in row if not (row[key] == above[key] or (row[key] != row[key]))}
        assert differing == {"Q_request [W]", "Q_unmet [W]"}


def test_request_at_a_flat_out_ceiling_is_delivered_the_ceiling():
    # Default 2 kW unit at 20/20 degC, 30 %: the ceiling is the unit flat out. A request for it was
    # delivered 0.32 W short (3,743.17 of 3,743.49 W, with that reported unmet) -- the flat-out
    # state of the search's loosely solved starting point -- while one float step more got all of it.
    unit = _build(hp_capacity=2000.0)
    ceiling = unit.max_capacity(20.0, 20.0, mode="cooling", RH_room=0.3)
    top = ceiling["Q_max [W]"]
    # 3743.486 on the ln PR maps of ossorio-r290-te-2026-11-21 (#247); 3743.071 with the latent heat
    # of condensation below 0.01 degC, where the coil takes frost out with the heat of sublimation now (#279);
    # 3756.673 before the rating-point LMTD defaults (#311); 3693.151 before the ten-constant maps (#442)
    assert ceiling["binding"] == "compressor" and top == pytest.approx(3748.7934, rel=1e-6)
    for request in (top * (1.0 - 1e-5), math.nextafter(top, 0.0), top, math.nextafter(top, math.inf)):
        row = _steady(unit, request, 20.0, 20.0, RH_room=0.3)
        _assert_ceiling_row(row, request, ceiling)
        assert row["Q_unmet [W]"] == 0.0
        assert row["cmp_rpm [rpm]"] / 60.0 == pytest.approx(unit.rps_max, rel=1e-9)


@pytest.mark.parametrize(
    ("capacity", "outdoor", "humidity", "top"),
    [
        # 9612.94 on the ln PR maps of ossorio-r290-te-2026-11-21 (#247); 8 degC and 90 % (9634.24 W)
        # before the rating-point LMTD defaults (#311), 2 degC and 60 % (8282.94 W) before the
        # ten-constant maps (#442), see the first test of section 1.
        (2500.0, 2.0, 0.58, 8241.239),
        # The room was at 50 % (11869.94 W) on the ln PR maps of ossorio-r290-te-2026-11-21 (#247).
        # On the PR maps the least-lift point of a request a hair under that ceiling reads as flat
        # out rather than refused from below, so it runs at the ceiling instead of being refused;
        # at 52 % it is refused from below again (12056.94 W). With the rating-point LMTD defaults
        # (#311) the search delivers a request 1e-5 under the ceiling by itself at 40 to 65 %; at
        # 68 % the flat-out state is again the bottom of the range (13175.68 W). With the ten-constant
        # maps (#442) it is at 61 to 64 %, and nothing runs at 65 % and above.
        (4000.0, 0.0, 0.64, 12963.668),
    ],
)
def test_request_at_the_flat_out_ceiling_of_both_fans_held_runs_at_it(capacity, outdoor, humidity, top):
    # Both fans at one flow, on the pressure-ratio floor: the request is refused from below and no
    # larger duty runs, so the flat-out state the ceiling search starts with is taken. It was taken
    # for a request under it (then met by on/off cycling at it, removed in #278) and for one above it (the unit
    # runs there) --
    # and the request equal to it was answered with the unit off, "hx_not_converged".
    unit = _held(capacity, "iu", "ou")
    room = dict(T0=outdoor, T_a_room=35.0, RH_room=humidity)
    ceiling = unit.max_capacity(outdoor, 35.0, mode="cooling", RH_room=humidity)
    exact = ceiling["Q_max [W]"]
    assert ceiling["binding"] == "compressor" and exact == pytest.approx(top, rel=1e-6)
    for request in (exact, math.nextafter(exact, math.inf)):
        row = _steady(unit, request, **room)
        _assert_ceiling_row(row, request, ceiling)
        assert row["Q_unmet [W]"] == 0.0
    # Under it, by one float step or by 1e-5: that state is the bottom of the range, and a request
    # within MIN_CAPACITY_RTOL (1e-4) of it is met there in full -- a little more than was asked.
    for request in (math.nextafter(exact, 0.0), exact * (1.0 - 1e-5)):
        row = _steady(unit, request, **room)
        assert row["failure_reason"] == "none" and row["capacity_clamped"] is None
        assert row["Q_ref_iu [W]"] == pytest.approx(exact, rel=1e-12) and row["Q_unmet [W]"] == 0.0


def test_dry_request_at_its_ceiling_does_not_take_the_wet_rule(monkeypatch):
    # With room air without water vapour a request at the ceiling is answered by the dry coil's own
    # rule, not the wet coil's band under the ceiling (issue #205): the ceiling is taken for a request
    # not under it, the one equal to it included (#311: a search under it could refuse that request
    # for the limit that sets the ceiling), so no duty under it is searched for.
    unit = _build(hp_capacity=2000.0)
    ceiling = unit.max_capacity(20.0, 20.0, mode="cooling", RH_room=0.0)
    top = ceiling["Q_max [W]"]
    assert ceiling["binding"] == "compressor"
    searched = []
    original = unit._largest_deliverable_duty

    def noting(sign, q_top, *args, **kwargs):
        searched.append(q_top)
        return original(sign, q_top, *args, **kwargs)

    monkeypatch.setattr(unit, "_largest_deliverable_duty", noting)
    row = _steady(unit, top, 20.0, 20.0, RH_room=0.0)
    assert searched == []
    assert row["failure_reason"] == "none"
    assert row["Q_unmet [W]"] == 0.0
    # Every number of the row is that of the coil solved with no room humidity at all.
    other = _build(hp_capacity=2000.0)
    with no_room_humidity(monkeypatch, other):
        reference = _steady(other, top, 20.0, 20.0)
    assert list(row) == list(reference)
    humidity_keys = {"RH_room [-]", "RH_room_source", "w_iu_a_in [kg/kg]", "w_iu_a_out [kg/kg]"}
    compared = [key for key in reference if key not in humidity_keys]
    assert sum(reference[key] == reference[key] for key in compared) > 100
    for key in compared:
        if reference[key] != reference[key]:
            assert row[key] != row[key], key  # NaN in both
        else:
            assert row[key] == reference[key], key


def test_dynamic_rows_at_and_around_the_ceiling_do_not_depend_on_the_steps_before(hot_day):
    # The ceiling, a hair under it, a request the search delivers and one above the ceiling, in
    # both orders and each alone: every row is that of its step solved alone, and the steady row.
    unit, ceiling = hot_day
    top = ceiling["Q_max [W]"]
    room = (46.0, 27.0, 0.42)
    loads = (5000.0, top * (1.0 - 1e-5), top, top * (1.0 - 1e-3), 1.05 * top)
    as_given = _rows_by_load(_dynamic(unit, loads, *room), loads)
    reverse = loads[::-1]
    reversed_rows = _rows_by_load(_dynamic(unit, reverse, *room), reverse)
    for load in loads:
        alone = _rows_by_load(_dynamic(unit, [load], *room), [load])[load]
        _assert_same_row(as_given[load], alone)
        _assert_same_row(reversed_rows[load], alone)
        steady = pd.Series(_steady(unit, load, room[0], room[1], RH_room=room[2]), dtype=object)
        _assert_same_row(alone, steady)
    for load in loads[1:3]:
        assert as_given[load]["capacity_clamped"] == "max" and as_given[load]["Q_max [W]"] == top
        assert as_given[load]["Q_ref_iu [W]"] == pytest.approx(top, rel=1e-12) and as_given[load]["Q_unmet [W]"] == 0.0
