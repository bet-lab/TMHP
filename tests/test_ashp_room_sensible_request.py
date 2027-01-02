"""A request on the room's net sensible heat: ``request_basis="sensible"`` of ``AirSourceHeatPump`` (#219).

``analyze_steady`` and ``analyze_dynamic`` take the request as the
refrigerant-side heat of the indoor coil (``request_basis="total"``, the
default). A building simulation hands over the zone's sensible load, which
differs from the coil's heat by the latent heat of a wet coil and, in both
modes, by the indoor fan's heat. With ``request_basis="sensible"`` the
model finds the coil duty at which ``Q_room_sensible [W]`` -- as the row
reports it, averaged over frost and defrost -- equals the request:

- the row is the total-basis row of that duty, key for key; only
  ``Q_request [W]`` and ``Q_unmet [W]`` are in the requested basis, and
  ``request_basis`` says which it is;
- the match is to 1e-6 of the request where three solves reach it (a dry coil
  or heating, fans that modulate), and to 1e-4 otherwise (a row that
  condenses water, a fan held at one flow);
- above what the unit delivers flat out the row is the ceiling's and the rest
  is unmet, in the basis; ``max_capacity`` reports that ceiling as
  ``Q_room_sensible_at_Q_max [W]``;
- a row does not depend on what was solved before it;
- the row says how many total-basis solves the search took
  (``request_solves [-]``, on a row of this basis only), twelve at most;
- a default run does not hand the option to ``analyze_steady``: a subclass
  that overrides it with the signature it had before runs as it did.

No test here looks at how the search calls the total-basis solve: the row is
checked through the public round trip (a coil request for the ``Q_ref_iu [W]``
it reports repeats it) and the cost through the count the row carries.
"""

from __future__ import annotations

import math
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests import _docs_figures
from tmhp import AirSourceHeatPump
from tmhp.heat_exchanger import T_TRIPLE_WATER_K
from tmhp.operating_limits import OperatingLimitWarning

PAGE = Path(__file__).resolve().parents[1] / "docs" / "source" / "concepts" / "models" / "ashp.rst"
#: Match of ``Q_room_sensible [W]`` with the request, relative: a dry coil and heating.
DRY_TOL = 1e-6
#: The same on a row whose coil condenses water.
WET_TOL = 1e-4
#: Keys that are in the requested basis, or name it: the only ones a row may
#: differ in from the total-basis row of the same coil duty.
BASIS_KEYS = frozenset({"Q_request [W]", "Q_unmet [W]", "request_basis"})
#: The most total-basis solves one request may take (the search's budget).
MAX_SOLVES = 12
#: The count of those solves: on a row asked on the room's net sensible heat, and on no other.
SOLVES_KEY = "request_solves [-]"
#: Keys of ``max_capacity`` that are the same in either basis.
CEILING_KEYS = frozenset(
    {
        "Q_max [W]",
        "dT_ref_evap [K]",
        "dT_ref_cond [K]",
        "E_tot [W]",
        "cop_sys [-]",
        "binding",
        "mode",
        "T0 [°C]",
        "T_a_room [°C]",
        "Q_max_frost_free [W]",
        "defrost_fraction [-]",
        "T_frost_coil [°C]",
        "T_ref_evap_sat [°C]",
        "SHR_iu [-]",
        "RH_room [-]",
        "RH_room_source",
    }
)


@pytest.fixture(scope="module")
def hp() -> AirSourceHeatPump:
    return AirSourceHeatPump()


def _solve(model: AirSourceHeatPump, Q: float, T0: float, T_a_room: float, **kwargs) -> dict:
    """``analyze_steady`` without the operating-limit warning (the rows are the same)."""
    kwargs.setdefault("verbose", False)
    row = model.analyze_steady(Q, T0, T_a_room, **kwargs)
    assert isinstance(row, dict)
    return row


def _same_value(a: object, b: object) -> bool:
    """The same value to the last bit (NaN equal to NaN; a frame's ``np.float64`` or ``np.int64`` equal to the row's)."""
    if isinstance(a, bool | np.bool_) or isinstance(b, bool | np.bool_):
        return isinstance(a, bool | np.bool_) and isinstance(b, bool | np.bool_) and bool(a) == bool(b)
    if isinstance(a, int | np.integer) and isinstance(b, int | np.integer):
        return int(a) == int(b)
    if isinstance(a, float | np.floating) and isinstance(b, float | np.floating):
        return (math.isnan(a) and math.isnan(b)) or float(a) == float(b)
    return type(a) is type(b) and a == b


def _differing_keys(a: dict, b: dict, *, skip: frozenset[str] = BASIS_KEYS) -> list[str]:
    """Keys of both rows whose values are not the same object value, bit for bit (NaN equal to NaN).

    The rows have the same keys in the same order, but for the count of solves
    where one of them is a total-basis row.
    """
    shared = [key for key in a if key in b]
    assert shared == [key for key in b if key in a], "the two rows do not have their keys in the same order"
    assert set(a) ^ set(b) <= {SOLVES_KEY}, "the two rows differ in more keys than the count of solves"
    return [key for key in shared if key not in skip and not _same_value(a[key], b[key])]


def _tolerance(row: dict) -> float:
    # A frosting row scatters like a wet one: its frost follows the evaporating temperature of the
    # operating point (#280), which moves with the approach within the search's refinement.
    scatters = float(row["Q_iu_latent [W]"]) > 0.0 or float(row.get("defrost_fraction [-]", 0.0)) > 0.0
    return WET_TOL if scatters else DRY_TOL


# ---------------------------------------------------------------------------
# 1. The argument
# ---------------------------------------------------------------------------


def test_the_default_basis_is_the_coil_and_every_row_names_its_basis(hp: AirSourceHeatPump) -> None:
    default = _solve(hp, 4000.0, 35.0, 27.0, RH_room=0.5)
    named = _solve(hp, 4000.0, 35.0, 27.0, RH_room=0.5, request_basis="total")
    assert default["request_basis"] == "total"
    assert _differing_keys(default, named, skip=frozenset()) == []
    # The total basis, as before: the request is the coil's total heat.
    assert default["Q_request [W]"] == 4000.0
    assert default["Q_ref_iu [W]"] == pytest.approx(4000.0, rel=1e-9)
    assert default["Q_unmet [W]"] == 0.0
    off = _solve(hp, 0.0, 35.0, 27.0)
    assert off["request_basis"] == "total"


def test_the_number_of_solves_is_on_a_room_sensible_row_and_on_no_other(hp: AirSourceHeatPump) -> None:
    coil = _solve(hp, 4000.0, 35.0, 27.0, RH_room=0.5)
    assert SOLVES_KEY not in coil
    room = _solve(hp, 4000.0, 35.0, 27.0, RH_room=0.5, request_basis="sensible")
    # The total-basis row's keys, in their order, and the count after them.
    assert list(room) == [*coil, SOLVES_KEY]
    assert type(room[SOLVES_KEY]) is int
    assert 2 <= room[SOLVES_KEY] <= MAX_SOLVES
    # One solve where the first trial is the answer: a request above the ceiling.
    assert _solve(hp, 9000.0, 35.0, 27.0, RH_room=0.5, request_basis="sensible")[SOLVES_KEY] == 1
    # A zero request is not searched.
    off = _solve(hp, 0.0, 35.0, 27.0, RH_room=0.5, request_basis="sensible")
    assert type(off[SOLVES_KEY]) is int
    assert off[SOLVES_KEY] == 0
    frame = hp.analyze_steady(
        4000.0, 35.0, 27.0, RH_room=0.0, request_basis="sensible", return_dict=False, verbose=False
    )
    assert isinstance(frame, pd.DataFrame)
    assert frame[SOLVES_KEY].iloc[0] == 3


@pytest.mark.parametrize("basis", ["room_sensible", "coil", "Total", "room", "", None, 1])
def test_an_unknown_basis_raises(hp: AirSourceHeatPump, basis: object) -> None:
    with pytest.raises(ValueError, match="request_basis"):
        hp.analyze_steady(4000.0, 35.0, 27.0, request_basis=basis)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="request_basis"):
        hp.analyze_dynamic(3600, 3600, [4000.0], [35.0], [27.0], request_basis=basis)  # type: ignore[arg-type]


def test_a_zero_request_is_the_unit_off_in_either_basis(hp: AirSourceHeatPump) -> None:
    coil = _solve(hp, 0.0, 35.0, 27.0, RH_room=0.5)
    room = _solve(hp, 0.0, 35.0, 27.0, RH_room=0.5, request_basis="sensible")
    assert room["request_basis"] == "sensible"
    assert room["hp_is_on"] is False
    assert room["Q_request [W]"] == 0.0
    assert room["Q_unmet [W]"] == 0.0
    assert room["Q_room_sensible [W]"] == 0.0
    assert _differing_keys(coil, room) == []


def test_a_frame_is_returned_on_request(hp: AirSourceHeatPump) -> None:
    frame = hp.analyze_steady(4000.0, 35.0, request_basis="sensible", return_dict=False, verbose=False)
    assert isinstance(frame, pd.DataFrame)
    assert len(frame) == 1
    assert frame["request_basis"].iloc[0] == "sensible"
    # ``T_a_room`` left out: the constructor's room (27 degC).
    assert frame["T_a_room [°C]"].iloc[0] == 27.0
    # ``RH_room`` left out: the default room humidity, and a coil that condenses water.
    assert frame["RH_room_source"].iloc[0] == "default" and frame["Q_iu_latent [W]"].iloc[0] > 0.0
    assert frame["Q_room_sensible [W]"].iloc[0] == pytest.approx(4000.0, rel=WET_TOL)


# ---------------------------------------------------------------------------
# 2. The net sensible heat equals the request
# ---------------------------------------------------------------------------

#: (request [W], T0, T_a_room, extra arguments, what the row has to be).
MET_CASES = {
    "cooling, dry coil": (4000.0, 35.0, 27.0, {"RH_room": 0.0}, "continuous"),
    "cooling, humid room, coil above the dew point (RH 0.3)": (4000.0, 35.0, 27.0, {"RH_room": 0.3}, "continuous"),
    "cooling, default room humidity": (4000.0, 35.0, 27.0, {}, "wet"),
    "cooling, wet coil (RH 0.5)": (4000.0, 35.0, 27.0, {"RH_room": 0.5}, "wet"),
    "cooling, wet coil (RH 0.8)": (2500.0, 35.0, 27.0, {"RH_room": 0.8}, "wet"),
    "heating, no frost": (-4000.0, 7.0, 20.0, {}, "continuous"),
    "heating, frost": (-3000.0, 0.0, 20.0, {"RH_out": 0.85}, "frost"),
}

#: Requests below what the unit runs at continuously (tmhp.min_capacity): (request [W], T0, T_a_room, extra).
BELOW_CASES = {
    "cooling, low load": (300.0, 30.0, 26.0, {}),
    "cooling, wet coil, low load": (400.0, 30.0, 27.0, {"RH_room": 0.8}),
    "heating, low load": (-300.0, 7.0, 20.0, {}),
    "heating, frost, low load": (-300.0, 0.0, 20.0, {"RH_out": 0.85}),
}


@pytest.mark.parametrize("case", list(MET_CASES), ids=list(MET_CASES))
def test_the_net_sensible_heat_equals_the_request(hp: AirSourceHeatPump, case: str) -> None:
    request, T0, T_a_room, extra, kind = MET_CASES[case]
    row = _solve(hp, request, T0, T_a_room, request_basis="sensible", **extra)

    assert row["request_basis"] == "sensible"
    assert row["hp_is_on"] is True
    assert row["failure_reason"] == "none"
    assert row["Q_request [W]"] == request
    assert row["Q_unmet [W]"] == 0.0
    assert row["Q_room_sensible [W]"] == pytest.approx(abs(request), rel=_tolerance(row))

    # The other keys keep their meaning: the coil's heat is the coil's, and
    # the net sensible heat is the coil's sensible heat with the fan's.
    fan = row["E_iu_fan [W]"]
    if request > 0:
        assert row["Q_ref_iu [W]"] > request
        assert row["Q_room_sensible [W]"] == pytest.approx(row["Q_iu_sensible [W]"] - fan, rel=1e-12)
    else:
        assert row["Q_ref_iu [W]"] < abs(request)
        assert row["Q_room_sensible [W]"] == pytest.approx(row["Q_iu_sensible [W]"] + fan, rel=1e-12)

    # The case is the one its name says.
    assert (row["Q_iu_latent [W]"] > 0.0) == ("wet" in kind)
    assert row["capacity_clamped"] is None
    assert (row["defrost_fraction [-]"] > 0.0) == ("frost" in kind)


@pytest.mark.parametrize("case", list(BELOW_CASES), ids=list(BELOW_CASES))
def test_a_request_below_the_range_is_the_off_row_with_all_of_it_unmet(hp: AirSourceHeatPump, case: str) -> None:
    """Below the smallest continuous duty the unit does not run, on the sensible basis as on the coil one.

    The search tries the coil duty of the request, finds it below the bottom of
    the range, tries the bottom itself (``Q_min [W]`` of that trial), and
    stops where the net sensible heat there is already above the request.
    """
    request, T0, T_a_room, extra = BELOW_CASES[case]
    row = _solve(hp, request, T0, T_a_room, request_basis="sensible", **extra)
    assert row["request_basis"] == "sensible"
    assert row["hp_is_on"] is False
    assert row["failure_reason"] == "compressor_min_speed" and row["capacity_clamped"] == "min"
    assert row["Q_request [W]"] == request
    assert row["Q_unmet [W]"] == pytest.approx(abs(request), rel=1e-12)
    assert row["Q_ref_iu [W]"] == 0.0 and row["E_tot [W]"] == 0.0
    assert row["Q_min [W]"] > abs(request)
    assert row[SOLVES_KEY] <= 3
    # The bottom of the range on the coil basis runs, and gives more net sensible heat than asked.
    floor = _solve(hp, math.copysign(1.001 * row["Q_min [W]"], request), T0, T_a_room, **extra)
    assert floor["failure_reason"] == "none" and floor["Q_room_sensible [W]"] > abs(request)


def test_the_example_of_the_issue(hp: AirSourceHeatPump) -> None:
    """Default 4 kW unit, 35 degC outdoor, room 27 degC at 50 %: 4 kW of sensible cooling."""
    coil = _solve(hp, 4000.0, 35.0, 27.0, RH_room=0.5)
    # Asked as the coil's heat, the room is 799 W short of 4 kW of sensible cooling (782 W, 3241 W and
    # 3218 W before the rating-point LMTD defaults, #311).
    assert coil["Q_ref_iu [W]"] == pytest.approx(4000.0, rel=1e-9)
    assert coil["Q_iu_sensible [W]"] == pytest.approx(3224.0, abs=1.0)
    assert coil["Q_room_sensible [W]"] == pytest.approx(3201.0, abs=1.0)

    room = _solve(hp, 4000.0, 35.0, 27.0, RH_room=0.5, request_basis="sensible")
    assert room["Q_room_sensible [W]"] == pytest.approx(4000.0, rel=WET_TOL)
    assert room["Q_request [W]"] == 4000.0
    assert room["Q_unmet [W]"] == 0.0
    assert room["capacity_clamped"] is None
    # What it takes: the coil duty, its sensible share, and the electricity
    # (the wet operating point is the optimiser's, hence the 0.1 %). Before the rating-point LMTD
    # defaults (#311): 5937.5 W, 0.6776, 1914.3 W and 1647.1 W; 1717.6 W of electricity before the
    # 5 K suction superheat (#357), 1724.1 W before the ten-constant maps (#442).
    assert room["Q_ref_iu [W]"] == pytest.approx(5972.3, rel=1e-3)
    assert room["SHR_iu [-]"] == pytest.approx(0.6736, rel=1e-3)
    assert room["Q_iu_latent [W]"] == pytest.approx(1949.2, rel=2e-3)
    assert room["E_tot [W]"] == pytest.approx(1552.04, rel=1e-3)
    assert room["E_tot [W]"] > 1.3 * coil["E_tot [W]"]

    # The dry coil: the fan's heat only.
    dry = _solve(hp, 4000.0, 35.0, 27.0, RH_room=0.0, request_basis="sensible")
    assert dry["Q_room_sensible [W]"] == pytest.approx(4000.0, rel=DRY_TOL)
    assert dry["Q_ref_iu [W]"] == pytest.approx(4000.0 + dry["E_iu_fan [W]"], rel=1e-6)
    assert dry["Q_ref_iu [W]"] == pytest.approx(4023.13, abs=0.01)
    # Heating: the fan's heat is part of what the room receives.
    heat = _solve(hp, -4000.0, 7.0, 20.0, request_basis="sensible")
    assert heat["Q_ref_iu [W]"] == pytest.approx(4000.0 - heat["E_iu_fan [W]"], rel=1e-6)
    assert heat["Q_ref_iu [W]"] == pytest.approx(3976.87, abs=0.01)


# ---------------------------------------------------------------------------
# 3. The row is the total-basis row of the duty found
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", list(MET_CASES), ids=list(MET_CASES))
def test_few_solves_find_the_duty(hp: AirSourceHeatPump, case: str) -> None:
    """The cost, as the row reports it: the total-basis solves the search took."""
    request, T0, T_a_room, extra, kind = MET_CASES[case]
    row = _solve(hp, request, T0, T_a_room, request_basis="sensible", **extra)
    # Three solves where the duty is smooth along the request (the request, a
    # first guess from it, one secant step), a few more with a wet coil, never
    # more than the budget.
    assert 2 <= row[SOLVES_KEY] <= (MAX_SOLVES if "wet" in kind else 4)


@pytest.mark.parametrize("case", list(MET_CASES), ids=list(MET_CASES))
def test_a_coil_request_for_the_duty_found_gives_the_same_row(hp: AirSourceHeatPump, case: str) -> None:
    """The coil duty the row reports is the duty that was solved, to rounding: asking for it repeats the row.

    This is what says the row is a total-basis row, whatever way the search
    reaches the solve. Measured on 2,646 requests of default units: every
    numeric key to 1e-12 (worst 8e-13), wet rows included.
    """
    request, T0, T_a_room, extra, _ = MET_CASES[case]
    room = _solve(hp, request, T0, T_a_room, request_basis="sensible", **extra)
    coil = _solve(hp, math.copysign(room["Q_ref_iu [W]"], request), T0, T_a_room, **extra)
    assert coil["request_basis"] == "total"
    assert [*coil, SOLVES_KEY] == list(room)
    for key, value in room.items():
        if key in BASIS_KEYS or key == SOLVES_KEY:
            continue
        if isinstance(value, float) and math.isfinite(value):
            assert coil[key] == pytest.approx(value, rel=1e-9, abs=1e-9), key
        else:
            assert _same_value(coil[key], value), key


# ---------------------------------------------------------------------------
# 4. The ceiling, and the lower end
# ---------------------------------------------------------------------------

#: (request [W], T0, T_a_room, extra arguments of ``analyze_steady``, the same for ``max_capacity``).
CEILING_CASES = {
    "cooling, dry coil": (9000.0, 35.0, 27.0, {"RH_room": 0.0}, {"RH_room": 0.0}),
    "cooling, default room humidity": (9000.0, 35.0, 27.0, {}, {}),
    "cooling, wet coil (RH 0.5)": (9000.0, 35.0, 27.0, {"RH_room": 0.5}, {"RH_room": 0.5}),
    # More sensible cooling than the wet coil has, less than its total heat.
    "cooling, wet coil, under the coil's total heat": (5500.0, 35.0, 27.0, {"RH_room": 0.5}, {"RH_room": 0.5}),
    "heating, frost": (-12000.0, -10.0, 20.0, {}, {}),
    "heating, no frost": (-12000.0, 7.0, 20.0, {}, {}),
}


@pytest.mark.parametrize("case", list(CEILING_CASES), ids=list(CEILING_CASES))
def test_above_the_ceiling_the_row_is_the_ceilings_and_the_rest_is_unmet(hp: AirSourceHeatPump, case: str) -> None:
    request, T0, T_a_room, extra, ceiling_extra = CEILING_CASES[case]
    mode = "cooling" if request > 0 else "heating"
    row = _solve(hp, request, T0, T_a_room, request_basis="sensible", **extra)
    # The total-basis row of a request no unit of this size delivers: the ceiling's.
    flat_out = _solve(hp, math.copysign(50.0 * hp.hp_capacity, request), T0, T_a_room, **extra)
    ceiling = hp.max_capacity(T0, T_a_room, mode=mode, **ceiling_extra)

    assert flat_out["capacity_clamped"] == "max"
    assert _differing_keys(flat_out, row) == []
    assert row["capacity_clamped"] == "max"
    assert row["request_basis"] == "sensible"
    assert row["Q_request [W]"] == request
    # Unmet in the basis: what the room is short of, not what the coil is.
    assert 0.0 < row["Q_room_sensible [W]"] < abs(request)
    assert row["Q_unmet [W]"] == pytest.approx(abs(request) - row["Q_room_sensible [W]"], rel=1e-12)
    # The coil keys stay the coil's.
    assert row["Q_max [W]"] == pytest.approx(row["Q_ref_iu [W]"], rel=1e-12)
    assert row["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-9)

    # ``max_capacity`` reports the same ceiling in the basis, and keeps its keys.
    assert set(ceiling) == CEILING_KEYS | {"Q_room_sensible_at_Q_max [W]"}
    assert ceiling["Q_room_sensible_at_Q_max [W]"] == pytest.approx(row["Q_room_sensible [W]"], rel=1e-9)


@pytest.mark.parametrize("case", ["cooling, dry coil", "cooling, wet coil (RH 0.5)", "heating, frost"])
def test_requests_around_the_ceiling_in_the_basis(hp: AirSourceHeatPump, case: str) -> None:
    request, T0, T_a_room, extra, ceiling_extra = CEILING_CASES[case]
    sign = math.copysign(1.0, request)
    top = hp.max_capacity(T0, T_a_room, mode="cooling" if sign > 0 else "heating", **ceiling_extra)[
        "Q_room_sensible_at_Q_max [W]"
    ]
    assert top > 0.0

    under = _solve(hp, sign * 0.98 * top, T0, T_a_room, request_basis="sensible", **extra)
    assert under["Q_unmet [W]"] == 0.0
    assert under["Q_room_sensible [W]"] == pytest.approx(0.98 * top, rel=_tolerance(under))

    above = _solve(hp, sign * 1.02 * top, T0, T_a_room, request_basis="sensible", **extra)
    assert above["capacity_clamped"] == "max"
    assert above["Q_room_sensible [W]"] == pytest.approx(top, rel=1e-9)
    assert above["Q_unmet [W]"] == pytest.approx(0.02 * top, rel=1e-6)


def test_max_capacity_keeps_its_keys_where_the_unit_cannot_run() -> None:
    # Both fans held at one flow on the pressure-ratio floor: no wet duty runs
    # (docs/source/models/ashp.rst, "A fan held at one flow").
    base = AirSourceHeatPump(hp_capacity=2500.0)
    held = AirSourceHeatPump(
        hp_capacity=2500.0,
        dV_iu_fan_a_min=base.dV_iu_fan_a_max,
        dV_iu_fan_a_max=base.dV_iu_fan_a_max,
        dV_ou_fan_a_min=base.dV_ou_fan_a_max,
        dV_ou_fan_a_max=base.dV_ou_fan_a_max,
    )
    ceiling = held.max_capacity(25.0, 15.0, mode="cooling", RH_room=1.0)
    assert set(ceiling) == CEILING_KEYS | {"Q_room_sensible_at_Q_max [W]"}
    if ceiling["binding"] == "infeasible":
        assert ceiling["Q_max [W]"] == 0.0
        assert ceiling["Q_room_sensible_at_Q_max [W]"] == 0.0
    else:
        assert 0.0 < ceiling["Q_room_sensible_at_Q_max [W]"] <= ceiling["Q_max [W]"]


def test_a_request_the_unit_is_off_for_is_the_off_row_with_all_of_it_unmet() -> None:
    """A coil duty the model answers with the unit off is reported as that: nothing delivered."""
    # Outdoor air above the largest condensing temperature the compressor allows: no cooling duty runs.
    hot = AirSourceHeatPump(T_cond_max=50.0)
    coil = _solve(hot, 4000.0, 55.0, 27.0)
    assert coil["hp_is_on"] is False
    assert coil["failure_reason"] != "none"
    room = _solve(hot, 4000.0, 55.0, 27.0, request_basis="sensible")
    assert _differing_keys(coil, room) == []
    assert room["request_basis"] == "sensible"
    assert room["Q_room_sensible [W]"] == 0.0
    assert room["Q_request [W]"] == 4000.0
    assert room["Q_unmet [W]"] == 4000.0
    # The one trial that was refused is counted: a zero count is the zero request's alone.
    assert room["request_solves [-]"] == 1


def test_a_request_is_met_where_the_first_trial_heats_the_room() -> None:
    """An indoor fan whose heat exceeds the coil's sensible heat at the request: the search goes up, not home.

    Indoor fan held at its largest flow with a rated efficiency of 0.01
    (1,388 W of fan heat at full load), 35 degC outdoor, room 27 degC at
    90 %. The total-basis row of the request heats the room (measured: -87 W
    of net sensible heat at 300 W, -434 W at 1,500 W); a larger coil duty
    cools it. Before the fix the search ended on that first row and reported
    all of the request and more unmet. Every request here is below the
    smallest continuous duty as a coil duty (the unit off): the search tries
    the bottom of the range, which heats the room, and goes on up from there.
    """
    base = AirSourceHeatPump(hp_capacity=4000.0)
    weak_fan = AirSourceHeatPump(
        hp_capacity=4000.0,
        eta_iu_fan_rated=0.01,
        dV_iu_fan_a_min=base.dV_iu_fan_a_max,
        dV_iu_fan_a_max=base.dV_iu_fan_a_max,
    )
    conditions = dict(T0=35.0, T_a_room=27.0, RH_room=0.9)
    # 30 W: the duty that meets it is some 140 times the request.
    for unit, request in ((weak_fan, 30.0), (weak_fan, 300.0), (weak_fan, 1500.0)):
        off = _solve(unit, request, **conditions)
        assert off["failure_reason"] == "compressor_min_speed"
        first = _solve(unit, 1.001 * off["Q_min [W]"], **conditions)
        assert first["hp_is_on"] is True
        assert first["Q_room_sensible [W]"] < 0.0

        room = _solve(unit, request, request_basis="sensible", **conditions)
        assert room["hp_is_on"] is True
        assert room["Q_unmet [W]"] == 0.0
        assert room["Q_room_sensible [W]"] == pytest.approx(request, rel=_tolerance(room))
        assert room["Q_ref_iu [W]"] > request
        assert room[SOLVES_KEY] <= MAX_SOLVES
        # The row is the total-basis row of the duty it reports.
        again = _solve(unit, room["Q_ref_iu [W]"], **conditions)
        assert again["Q_room_sensible [W]"] == pytest.approx(room["Q_room_sensible [W]"], rel=WET_TOL)


def test_a_request_above_the_smallest_duty_in_a_wet_room_is_met() -> None:
    """Default fans: a first trial below the smallest continuous duty does not end the search.

    4 kW unit, 35/27 degC, room at 90 %: the coil duty of a 1,000 W request is
    below the bottom of the range (the unit off), and the bottom itself
    delivers less net sensible heat than the request: the search goes on up.
    """
    steady = AirSourceHeatPump(hp_capacity=4000.0)
    room = _solve(steady, 1000.0, 35.0, 27.0, RH_room=0.9, request_basis="sensible")
    assert room["Q_unmet [W]"] == 0.0
    assert room["Q_room_sensible [W]"] == pytest.approx(1000.0, rel=WET_TOL)
    assert room[SOLVES_KEY] <= MAX_SOLVES


def test_a_search_ending_at_the_ceiling_keeps_a_better_earlier_trial() -> None:
    """Every duty that runs heats the room: the answer is the best trial, not the last.

    Indoor fan held at its largest flow with a rated efficiency of 0.003, the
    other conditions as above. The coil duty of a 300 W request is below the
    smallest continuous duty (the unit off, no net sensible heat); every duty
    that runs heats the room, by 1,444 W even at the ceiling. The row
    reported is the first: the off row, with all of the request unmet.
    """
    base = AirSourceHeatPump(hp_capacity=4000.0)
    hopeless = AirSourceHeatPump(
        hp_capacity=4000.0,
        eta_iu_fan_rated=0.003,
        dV_iu_fan_a_min=base.dV_iu_fan_a_max,
        dV_iu_fan_a_max=base.dV_iu_fan_a_max,
    )
    conditions = dict(T0=35.0, T_a_room=27.0, RH_room=0.9)
    first = _solve(hopeless, 300.0, **conditions)
    room = _solve(hopeless, 300.0, request_basis="sensible", **conditions)
    assert room[SOLVES_KEY] > 1
    assert room["failure_reason"] == first["failure_reason"] == "compressor_min_speed"
    assert room["Q_room_sensible [W]"] == pytest.approx(first["Q_room_sensible [W]"], rel=1e-9)
    assert room["Q_unmet [W]"] == pytest.approx(300.0 - first["Q_room_sensible [W]"], rel=1e-9)
    ceiling = hopeless.max_capacity(mode="cooling", **conditions)
    assert ceiling["Q_room_sensible_at_Q_max [W]"] < room["Q_room_sensible [W]"]


#: (request [W], T0, T_a_room, RH_room) of the 2.5 kW unit: wet loads on the
#: pressure-ratio floor that the on/off cycling mean once met (a kink of the
#: net sensible heat lay there, where the running state of the cycling unit
#: stopped changing with the request). They are below the smallest continuous
#: duty: the unit off.
FLOOR_CASES = [(125.0, 20.0, 30.0, 0.5), (125.25, 20.0, 29.9, 0.5), (125.5, 20.0, 30.1, 0.495)]


@pytest.mark.parametrize("case", FLOOR_CASES, ids=[f"{q} W, {T0}/{Ta} degC, RH {RH}" for q, T0, Ta, RH in FLOOR_CASES])
def test_a_wet_load_below_the_floor_is_the_off_row(case: tuple[float, float, float, float]) -> None:
    request, T0, T_a_room, RH_room = case
    small = AirSourceHeatPump(hp_capacity=2500.0)
    row = _solve(small, request, request_basis="sensible", T0=T0, T_a_room=T_a_room, RH_room=RH_room)
    assert row["failure_reason"] == "compressor_min_speed"
    assert row["Q_unmet [W]"] == pytest.approx(request, rel=1e-12)
    assert row["Q_min [W]"] > request
    assert row[SOLVES_KEY] <= 3


def _fans_held(capacity: float, *, indoor: bool, outdoor: bool) -> AirSourceHeatPump:
    base = AirSourceHeatPump(hp_capacity=capacity)
    limits: dict[str, float] = {}
    if indoor:
        limits.update(dV_iu_fan_a_min=base.dV_iu_fan_a_max, dV_iu_fan_a_max=base.dV_iu_fan_a_max)
    if outdoor:
        limits.update(dV_ou_fan_a_min=base.dV_ou_fan_a_max, dV_ou_fan_a_max=base.dV_ou_fan_a_max)
    return AirSourceHeatPump(hp_capacity=capacity, **limits)


def test_a_fan_held_at_one_flow_is_matched_to_the_looser_tolerance() -> None:
    """A dry row of a unit with held fans scatters by about 1e-5 along the duty: met to 1e-4, nothing unmet."""
    held = _fans_held(4000.0, indoor=True, outdoor=True)
    row = _solve(held, 2000.0, 46.0, 27.0, RH_room=0.6, request_basis="sensible")
    assert row["Q_iu_latent [W]"] == 0.0
    assert row["Q_unmet [W]"] == 0.0
    assert row["Q_room_sensible [W]"] == pytest.approx(2000.0, rel=WET_TOL)
    assert row[SOLVES_KEY] <= 5


def test_a_request_no_duty_has_is_answered_from_below_with_the_rest_unmet() -> None:
    """Outdoor fan held: neighbouring coil duties run at different indoor airflows, with a gap in sensible heat."""
    held = _fans_held(4000.0, indoor=False, outdoor=True)
    conditions = dict(T0=30.0, T_a_room=35.0, RH_room=0.5)
    request = 2700.0
    row = _solve(held, request, request_basis="sensible", **conditions)

    assert row[SOLVES_KEY] <= MAX_SOLVES
    assert row["hp_is_on"] is True
    sensible = row["Q_room_sensible [W]"]
    if row["Q_unmet [W]"] == 0.0:
        # The inner search no longer jumps there (issue #234): the request is met.
        assert sensible == pytest.approx(request, rel=WET_TOL)
    else:
        # Never more than was asked while something is reported unmet.
        assert sensible < request
        assert row["Q_unmet [W]"] == pytest.approx(request - sensible, rel=1e-12)
        # The budget went into it, and the row is the total-basis row of the duty it reports.
        assert row[SOLVES_KEY] == MAX_SOLVES
        again = _solve(held, row["Q_ref_iu [W]"], **conditions)
        assert again["Q_room_sensible [W]"] == pytest.approx(sensible, rel=WET_TOL)
        # No duty there has the request: one per cent more coil heat, and the
        # room loses far more than was asked (the step the docstring gives, below).
        above = _solve(held, 1.01 * row["Q_ref_iu [W]"], **conditions)
        assert above["Q_room_sensible [W]"] > request + 100.0 * (request - sensible) * WET_TOL
        assert above["Q_room_sensible [W]"] - sensible > 0.1 * request


def test_the_ceilings_net_sensible_heat_is_that_of_the_largest_coil_duty_not_a_maximum() -> None:
    """``Q_room_sensible_at_Q_max [W]`` names a row, the ceiling's; a held fan can take more sensible heat under it."""
    held = _fans_held(4000.0, indoor=False, outdoor=True)
    conditions = dict(T0=15.0, T_a_room=35.0, RH_room=1.0)
    ceiling = held.max_capacity(15.0, 35.0, mode="cooling", RH_room=1.0)
    at_ceiling = ceiling["Q_room_sensible_at_Q_max [W]"]
    # The key is the net sensible heat of the row a request above the ceiling gets.
    flat_out = _solve(held, 50.0 * held.hp_capacity, **conditions)
    assert flat_out["capacity_clamped"] == "max"
    assert flat_out["Q_ref_iu [W]"] == pytest.approx(ceiling["Q_max [W]"], rel=1e-9)
    assert at_ceiling == pytest.approx(flat_out["Q_room_sensible [W]"], rel=1e-5)
    # The docstring gives this unit for its example.
    said, top, more, duty = _docs_figures.sentence(
        AirSourceHeatPump.max_capacity.__doc__ or "",
        "A unit with a fan held at one flow, too, can take more sensible heat at a smaller coil duty (4 kW unit, outdoor "
        "fan held, 15 degC outdoor, saturated 35 degC room: {} W at the {} kW ceiling, {} W at {} kW).",
    )
    _docs_figures.quotes(said, at_ceiling, "sensible heat at the ceiling")
    _docs_figures.quotes(top, ceiling["Q_max [W]"] / 1e3, "the ceiling")
    smaller = _solve(held, 1e3 * _docs_figures.value(duty), **conditions)
    _docs_figures.quotes(more, smaller["Q_room_sensible [W]"], "sensible heat at the smaller duty")
    assert smaller["Q_ref_iu [W]"] < ceiling["Q_max [W]"] and smaller["Q_room_sensible [W]"] > at_ceiling

    # A request a little above it: met at a smaller coil duty where one has it,
    # and the ceiling's row with the rest unmet otherwise.
    request = 1.0125 * at_ceiling
    row = _solve(held, request, request_basis="sensible", **conditions)
    if row["Q_unmet [W]"] == 0.0:
        assert row["Q_room_sensible [W]"] == pytest.approx(request, rel=WET_TOL)
        assert row["Q_room_sensible [W]"] > at_ceiling
        assert row["Q_ref_iu [W]"] < ceiling["Q_max [W]"]
    else:
        assert row["capacity_clamped"] == "max"
        assert row["Q_room_sensible [W]"] == pytest.approx(at_ceiling, rel=1e-5)
        assert row["Q_unmet [W]"] == pytest.approx(request - row["Q_room_sensible [W]"], rel=1e-12)


def test_the_ceiling_can_lie_past_the_duty_at_which_the_condensate_freezes() -> None:
    """A default unit: from an evaporating temperature of 0.01 degC on the condensate freezes, with more latent heat."""
    freezing, *figures, said, top, more, duty = _docs_figures.sentence(
        AirSourceHeatPump.max_capacity.__doc__ or "",
        "With a wet coil it can drop just below the ceiling, where the evaporating temperature reaches {} degC: the "
        "condensate freezes from there on and the latent share steps up ({} kW unit, {} degC outdoor, {} degC room at {} "
        "%: {} W at the {} kW ceiling, {} W at {} kW).",
    )
    assert _docs_figures.value(freezing) == pytest.approx(T_TRIPLE_WATER_K - 273.15, abs=1e-9)
    capacity, outdoor, room, humidity = map(_docs_figures.value, figures)
    unit = AirSourceHeatPump(hp_capacity=1e3 * capacity)
    conditions = dict(T0=outdoor, T_a_room=room, RH_room=humidity / 100.0)
    ceiling = unit.max_capacity(outdoor, room, mode="cooling", RH_room=humidity / 100.0)
    at_ceiling = _solve(unit, ceiling["Q_max [W]"], **conditions)
    smaller = _solve(unit, 1e3 * _docs_figures.value(duty), **conditions)
    _docs_figures.quotes(said, ceiling["Q_room_sensible_at_Q_max [W]"], "sensible heat at the ceiling")
    _docs_figures.quotes(top, ceiling["Q_max [W]"] / 1e3, "the ceiling")
    _docs_figures.quotes(more, smaller["Q_room_sensible [W]"], "sensible heat at the smaller duty")
    assert smaller["Q_room_sensible [W]"] > ceiling["Q_room_sensible_at_Q_max [W]"]
    assert at_ceiling["T_ref_evap_sat [°C]"] <= _docs_figures.value(freezing) < smaller["T_ref_evap_sat [°C]"]
    assert at_ceiling["SHR_iu [-]"] < smaller["SHR_iu [-]"] - 0.02
    # The page has it in words.
    _docs_figures.sentence(
        PAGE.read_text(encoding="utf-8"),
        "It belongs to the largest coil duty. With a wet coil a slightly smaller one can take a few percent more out of "
        "the room: at the largest duty the condensate may already freeze, and freezing raises the latent share.",
    )
    assert 0.95 < smaller["Q_ref_iu [W]"] / ceiling["Q_max [W]"] < 1.0
    assert 0.02 < smaller["Q_room_sensible [W]"] / ceiling["Q_room_sensible_at_Q_max [W]"] - 1.0 < 0.06
    # It need not drop: with less moisture in the room air the ceiling's is still the most.
    conditions = dict(T0=25.0, T_a_room=30.0, RH_room=0.15)
    ceiling = unit.max_capacity(25.0, 30.0, mode="cooling", RH_room=0.15)
    assert _solve(unit, ceiling["Q_max [W]"], **conditions)["T_ref_evap_sat [°C]"] <= _docs_figures.value(freezing)
    for share in (0.97, 0.98, 0.99, 0.996):
        smaller = _solve(unit, share * ceiling["Q_max [W]"], **conditions)
        assert smaller["Q_room_sensible [W]"] < ceiling["Q_room_sensible_at_Q_max [W]"], share
    # The usual case, at the rating condition of the default unit: the ceiling's is the most.
    unit = AirSourceHeatPump()
    ceiling = unit.max_capacity(35.0, 27.0, mode="cooling", RH_room=0.5)
    rising = [
        _solve(unit, share * ceiling["Q_max [W]"], 35.0, 27.0, RH_room=0.5)["Q_room_sensible [W]"]
        for share in (0.8, 0.9, 0.98)
    ]
    assert rising == sorted(rising) and rising[-1] < ceiling["Q_room_sensible_at_Q_max [W]"]


def test_the_docstring_gives_the_step_of_the_net_sensible_heat() -> None:
    """The outdoor fan held: between two neighbouring coil duties the indoor airflow changes, and the heat with it."""
    said = _docs_figures.sentence(
        AirSourceHeatPump.analyze_steady.__doc__ or "",
        "A unit with its outdoor fan held at one flow can pass from one indoor airflow to another between two "
        "neighbouring coil duties, and its net sensible heat with it (4 kW unit, 30 degC outdoor, room 35 degC at 50 %: "
        "{} W at a coil duty of {} W, {} W at {} W)",
    )
    assert said == _docs_figures.sentence(
        AirSourceHeatPump._solve_room_sensible.__doc__ or "",
        "a unit with its outdoor fan held at one flow whose operating point passes from one indoor airflow to another "
        "between two duties (4 kW unit, 30 degC outdoor, room 35 degC at 50 %: {} W of net sensible heat at a coil duty "
        "of {} W, {} W at {} W)",
    )
    held = _fans_held(4000.0, indoor=False, outdoor=True)
    for sensible, duty in (said[:2], said[2:]):
        row = _solve(held, _docs_figures.value(duty), 30.0, 35.0, RH_room=0.5)
        _docs_figures.quotes(sensible, row["Q_room_sensible [W]"], f"net sensible heat at a coil duty of {duty} W")


def test_the_docstring_gives_the_two_operating_points_of_one_duty() -> None:
    """The indoor fan held: which of the two the search ends on turns on the last digit of the duty."""
    outdoor, room, duty, *points = map(
        _docs_figures.value,
        _docs_figures.sentence(
            AirSourceHeatPump.analyze_steady.__doc__ or "",
            "(4 kW unit with the indoor fan held, {}/{} degC, {} W: {} W of input with {} W at the outdoor fan, or {} W "
            "with {} W)",
        ),
    )
    held = _fans_held(4000.0, indoor=True, outdoor=False)
    for near in (duty, math.nextafter(duty, 0.0), math.nextafter(duty, math.inf)):
        row = _solve(held, near, outdoor, room)
        found = (row["E_tot [W]"], row["E_ou_fan [W]"])
        assert any(found == pytest.approx(point, abs=0.1) for point in (points[:2], points[2:])), found


# ---------------------------------------------------------------------------
# 5. The warning is in the basis
# ---------------------------------------------------------------------------


def test_the_warning_of_a_short_row_is_in_the_requested_basis() -> None:
    model = AirSourceHeatPump()
    # 5.5 kW of sensible cooling: the wet coil's total heat at its ceiling is
    # 8.0 kW, its net sensible heat 4.9 kW.
    with pytest.warns(OperatingLimitWarning) as caught:
        row = model.analyze_steady(5500.0, 35.0, 27.0, RH_room=0.5, request_basis="sensible")
    assert isinstance(row, dict)
    assert len(caught) == 1
    text = str(caught[0].message)
    delivered = row["Q_room_sensible [W]"]
    assert f"delivers {delivered:.0f} W of the 5500 W of sensible cooling requested" in text
    assert f"({100.0 * delivered / 5500.0:.0f} %" in text
    assert "request_basis='sensible'" in text

    # The total basis: worded as before.
    model = AirSourceHeatPump()
    with pytest.warns(OperatingLimitWarning) as caught:
        row = model.analyze_steady(9000.0, 35.0, 27.0, RH_room=0.5)
    assert isinstance(row, dict)
    text = str(caught[0].message)
    assert f"delivers {row['Q_ref_iu [W]']:.0f} W of the 9000 W of cooling requested" in text
    assert "request_basis" not in text

    # A request that is met warns of nothing.
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        AirSourceHeatPump().analyze_steady(4000.0, 35.0, 27.0, RH_room=0.5, request_basis="sensible")


# ---------------------------------------------------------------------------
# 6. A dynamic run
# ---------------------------------------------------------------------------

#: A day of zone loads: (sensible load [W], T0, T_a_room, RH_room, RH_out).
#: The second step was 1.5 kW until the rating-point LMTD defaults (#311). Near the speed floor the net sensible
#: heat jumps along the coil duty as the wet coil's least-power point changes its indoor airflow, and a request
#: in such a gap is answered from below with the rest unmet (section 4); with the coils of #311, 1.5 kW is one,
#: and 1.37 kW, in a stretch the search meets in nine solves, is the step that runs and is met.
STEPS = [
    (4000.0, 35.0, 27.0, 0.5, 0.5),
    (1370.0, 30.0, 26.0, 0.6, 0.5),
    (300.0, 26.0, 26.0, 0.7, 0.6),
    (7000.0, 38.0, 27.0, 0.5, 0.4),
    (0.0, 20.0, 22.0, 0.5, 0.7),
    (-3000.0, 0.0, 20.0, float("nan"), 0.85),
    (-300.0, 7.0, 20.0, None, 0.8),
    (-9000.0, -10.0, 20.0, 0.4, 0.8),
    (2500.0, 33.0, 24.0, 0.3, 0.5),
]


def _run(model: AirSourceHeatPump, steps: list[tuple], **kwargs) -> pd.DataFrame:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", OperatingLimitWarning)
        return model.analyze_dynamic(
            3600 * len(steps),
            3600,
            [s[0] for s in steps],
            [s[1] for s in steps],
            [s[2] for s in steps],
            RH_out_schedule=[s[4] for s in steps],
            RH_room_schedule=[s[3] for s in steps],
            **kwargs,
        )


@pytest.fixture(scope="module")
def run(hp: AirSourceHeatPump) -> pd.DataFrame:
    return _run(hp, STEPS, request_basis="sensible")


def test_a_dynamic_run_meets_the_zone_loads_with_a_humidity_schedule(run: pd.DataFrame) -> None:
    assert list(run["request_basis"]) == ["sensible"] * len(STEPS)
    assert list(run["Q_request [W]"]) == [s[0] for s in STEPS]
    short = {3, 7}
    # No operating point (the speed floor delivers more): the unit off, the whole load unmet
    # (tmhp.min_capacity). 1.37 kW at 30/26 degC runs (1.5 kW was off while the most efficient floor
    # machine set the bottom of the range, before #278 dropped it).
    below = {2, 6}
    for n, (load, *_rest) in enumerate(STEPS):
        row = run.iloc[n]
        if load == 0.0:
            assert not row["hp_is_on"]
            assert row["Q_unmet [W]"] == 0.0
        elif n in below:
            assert not row["hp_is_on"] and row["failure_reason"] == "compressor_min_speed"
            assert row["Q_unmet [W]"] == pytest.approx(abs(load), rel=1e-12)
            assert row["Q_min [W]"] > abs(load)
        elif n in short:
            assert row["capacity_clamped"] == "max"
            assert row["Q_unmet [W]"] == pytest.approx(abs(load) - row["Q_room_sensible [W]"], rel=1e-12)
            assert row["Q_unmet [W]"] > 0.0
        else:
            assert row["Q_unmet [W]"] == 0.0
            assert row["Q_room_sensible [W]"] == pytest.approx(abs(load), rel=_tolerance(row.to_dict()))
    # The humidity schedule is read on the cooling steps: the first is a wet coil.
    assert run["Q_iu_latent [W]"].iloc[0] > 0.0
    assert run["RH_room [-]"].iloc[0] == 0.5
    assert math.isnan(run["RH_room [-]"].iloc[5])
    # Frost is met in the mean.
    assert run["capacity_clamped"].iloc[2] == "min"
    assert pd.isna(run["capacity_clamped"].iloc[0])
    assert run["defrost_fraction [-]"].iloc[5] > 0.0
    # The run's unmet energy is the rows', in the basis.
    summary = run.attrs["operating_limits"]
    assert summary["Q_unmet [kWh]"] == pytest.approx(run["Q_unmet [W]"].sum() / 1000.0, rel=1e-12)
    assert summary["Q_request [kWh]"] == pytest.approx(sum(abs(s[0]) for s in STEPS) / 1000.0, rel=1e-12)
    assert summary["limited_steps [-]"] == len(short)
    assert summary["off_steps [-]"] == len(below)
    assert set(summary["off_reasons"]) == {"compressor_min_speed"}


def test_the_default_dynamic_run_is_on_the_coil_basis(hp: AirSourceHeatPump) -> None:
    frame = _run(hp, STEPS[:2])
    assert list(frame["request_basis"]) == ["total", "total"]
    assert frame["Q_ref_iu [W]"].iloc[0] == pytest.approx(4000.0, rel=1e-9)
    # The count of solves is a column of a room-sensible run only.
    assert SOLVES_KEY not in frame.columns


def test_a_dynamic_run_reports_the_solves_of_every_step(run: pd.DataFrame) -> None:
    solves = run[SOLVES_KEY]
    assert pd.api.types.is_integer_dtype(solves)
    for n, (load, *_rest) in enumerate(STEPS):
        if load == 0.0:
            assert solves.iloc[n] == 0
        else:
            assert 1 <= solves.iloc[n] <= MAX_SOLVES
    # The two steps above the ceiling end on the first or the second solve.
    assert solves.iloc[3] <= 2
    assert solves.iloc[7] <= 2


class _EarlierSignature(AirSourceHeatPump):
    """A subclass written before the option: ``analyze_steady`` overridden with the signature it had then."""

    def analyze_steady(  # type: ignore[override]
        self,
        Q_r_iu: float,
        T0: float,
        T_a_room: float | None = None,
        *,
        return_dict: bool = True,
        postprocess: bool = True,
        verbose: bool = True,
        RH_out: float | None = None,
        RH_room: float | None = None,
    ) -> dict | pd.DataFrame:
        self.overridden_method_ran = True
        return super().analyze_steady(
            Q_r_iu,
            T0,
            T_a_room,
            return_dict=return_dict,
            postprocess=postprocess,
            verbose=verbose,
            RH_out=RH_out,
            RH_room=RH_room,
        )


@pytest.mark.parametrize("kwargs", [{}, {"request_basis": "total"}], ids=["default", "total"])
def test_a_coil_basis_run_does_not_hand_the_basis_to_analyze_steady(hp: AirSourceHeatPump, kwargs: dict) -> None:
    """A subclass that overrides ``analyze_steady`` without the option runs a total-basis schedule as before."""
    earlier = _EarlierSignature()
    frame = _run(earlier, STEPS, **kwargs)
    assert earlier.overridden_method_ran
    plain = _run(hp, STEPS)
    assert list(frame.columns) == list(plain.columns)
    assert list(frame["request_basis"]) == ["total"] * len(STEPS)
    for n in range(len(STEPS)):
        assert _row_differences(frame.iloc[n], plain.iloc[n]) == [], n
    assert frame.attrs["operating_limits"] == plain.attrs["operating_limits"]


def test_a_room_sensible_run_hands_the_basis_to_analyze_steady() -> None:
    """Such a subclass has to take the option to be asked on the room's sensible heat: Python's ``TypeError``."""
    with pytest.raises(TypeError, match="request_basis"):
        _run(_EarlierSignature(), STEPS[:1], request_basis="sensible")


def _row_differences(a: pd.Series, b: pd.Series) -> list[str]:
    skip = {"time [s]", "time [h]"}
    return [
        key
        for key in a.index
        if key not in skip and not (_same_value(a[key], b[key]) or (pd.isna(a[key]) and pd.isna(b[key])))
    ]


def test_a_dynamic_row_does_not_depend_on_the_steps_before(hp: AirSourceHeatPump, run: pd.DataFrame) -> None:
    """The same rows in reverse order, each step alone, and from a fresh model."""
    backwards = _run(hp, STEPS[::-1], request_basis="sensible")
    assert list(backwards.columns) == list(run.columns)
    for n in range(len(STEPS)):
        assert _row_differences(run.iloc[n], backwards.iloc[len(STEPS) - 1 - n]) == [], n
        alone = _run(AirSourceHeatPump(), [STEPS[n]], request_basis="sensible")
        assert _row_differences(run.iloc[n], alone.iloc[0]) == [], n


def test_a_dynamic_row_is_the_steady_row_of_its_step(hp: AirSourceHeatPump, run: pd.DataFrame) -> None:
    for n, (load, T0, T_a_room, RH_room, RH_out) in enumerate(STEPS):
        humid = load > 0 and RH_room is not None
        steady = _solve(
            hp,
            load,
            T0,
            T_a_room,
            RH_out=RH_out,
            RH_room=RH_room if humid else None,
            request_basis="sensible",
            postprocess=False,
        )
        row = run.iloc[n]
        for key, value in steady.items():
            assert _same_value(row[key], value) or (pd.isna(row[key]) and pd.isna(value)), (n, key)


@pytest.mark.earlier_defaults  # the dry discharge floor exists on the earlier default machine: tests/conftest.py
def test_a_request_under_the_dry_discharge_floor_is_off_alone_and_in_a_run() -> None:
    """Where the envelope refuses the duties (R717, -30 degC) such a request is the unit off.

    The discharge temperature refuses the request's own operating point: off with that reason,
    on either basis, alone and in a run; no larger duty is run in its place (#278). With the
    suction dry at its superheat (#357) the limit refuses every duty there, a larger one too
    (the optional discharge-temperature control runs 1 kW: tests/test_discharge_floor.py).
    """
    arctic = AirSourceHeatPump(ref="R717", defrost=None)
    coil = _solve(arctic, -200.0, -30.0, 22.0)
    assert coil["failure_reason"] == "discharge_temp_above_max" and coil["capacity_clamped"] is None

    loads = [-200.0, -300.0, -400.0]
    steady = [_solve(arctic, load, -30.0, 22.0, request_basis="sensible") for load in loads]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", OperatingLimitWarning)
        frame = arctic.analyze_dynamic(3 * 3600, 3600, loads, [-30.0] * 3, [22.0] * 3, request_basis="sensible")
    for n, load in enumerate(loads):
        for row in (steady[n], frame.iloc[n]):
            assert row["failure_reason"] == "discharge_temp_above_max"
            assert row["Q_unmet [W]"] == pytest.approx(abs(load), rel=1e-12)
            assert row["E_tot [W]"] == 0.0


def test_a_steady_row_does_not_depend_on_what_was_solved_before() -> None:
    conditions = [
        (4000.0, 35.0, 27.0, {"RH_room": 0.5}),
        (300.0, 30.0, 27.0, {"RH_room": 0.8}),
        (9000.0, 35.0, 27.0, {"RH_room": 0.5}),
        (-3000.0, 0.0, 20.0, {"RH_out": 0.85}),
        (4000.0, 35.0, 27.0, {}),
    ]
    model = AirSourceHeatPump()
    first = [_solve(model, q, T0, Tr, request_basis="sensible", **kw) for q, T0, Tr, kw in conditions]
    again = [_solve(model, q, T0, Tr, request_basis="sensible", **kw) for q, T0, Tr, kw in conditions[::-1]][::-1]
    alone = [_solve(AirSourceHeatPump(), q, T0, Tr, request_basis="sensible", **kw) for q, T0, Tr, kw in conditions]
    for a, b, c in zip(first, again, alone, strict=True):
        assert _differing_keys(a, b, skip=frozenset()) == []
        assert _differing_keys(a, c, skip=frozenset()) == []


def test_the_coil_basis_is_not_touched_by_a_room_sensible_solve_before_it() -> None:
    model = AirSourceHeatPump()
    before = _solve(model, 4000.0, 35.0, 27.0, RH_room=0.5)
    _solve(model, 4000.0, 35.0, 27.0, RH_room=0.5, request_basis="sensible")
    after = _solve(model, 4000.0, 35.0, 27.0, RH_room=0.5)
    assert _differing_keys(before, after, skip=frozenset()) == []
    assert np.isfinite(after["Q_room_sensible [W]"])


class _ScriptedRows(AirSourceHeatPump):
    """A unit whose total-basis rows follow a given net sensible heat along the coil duty (the search alone is tested)."""

    def __init__(self, sensible, ceiling: float, at_ceiling: float) -> None:
        super().__init__(hp_capacity=4000.0)
        self._sensible, self._ceiling, self._at_ceiling = sensible, ceiling, at_ceiling
        self.duties: list[float] = []

    def analyze_steady(self, Q_r_iu, T0, T_a_room, **kwargs):  # type: ignore[override]
        duty = abs(float(Q_r_iu))
        self.duties.append(duty)
        short = duty > self._ceiling
        return {
            "hp_is_on": True,
            "failure_reason": "none",
            "Q_ref_iu [W]": self._ceiling if short else duty,
            "Q_room_sensible [W]": self._at_ceiling if short else self._sensible(duty),
            "Q_iu_latent [W]": 0.0,
            "capacity_clamped": "max" if short else None,
            "Q_unmet [W]": duty - self._ceiling if short else 0.0,
        }


def test_a_plateau_under_the_request_inside_a_bracket_stays_in_the_bracket() -> None:
    """Two trials with the same net sensible heat under the request, a trial over it above them: the duty is between.

    Scripted rows, 800 W requested: 400 W flat below a coil duty of 1,500 W,
    rising 8 W per watt to 1,200 W at 1,600 W, then falling to 600 W at the
    ceiling of 2,000 W, at which a larger request is delivered short. The
    search brackets the request between 1,400 W (flat) and 1,600 W; a step
    up from the plateau past the bracket lands above the ceiling, whose
    short row would end the search 200 W short.
    """

    def sensible(duty: float) -> float:
        if duty < 1500.0:
            return 400.0
        if duty < 1600.0:
            return 400.0 + 8.0 * (duty - 1500.0)
        return 1200.0 - 1.5 * (duty - 1600.0)

    unit = _ScriptedRows(sensible, ceiling=2000.0, at_ceiling=sensible(2000.0))
    row, solves = unit._solve_room_sensible(
        800.0, 35.0, 27.0, postprocess=False, verbose=False, RH_out=None, RH_room=None
    )
    assert row["Q_unmet [W]"] == 0.0
    assert row["Q_room_sensible [W]"] == pytest.approx(800.0, rel=DRY_TOL)
    assert max(unit.duties) <= 2000.0
    assert solves <= MAX_SOLVES
