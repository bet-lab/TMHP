"""Requests a little under the ceiling of the air-to-air model, in heating and in cooling without a room humidity.

The search of a request starts from its least-lift point solved more loosely than the ceiling is, and close under
the ceiling it can miss the request: 1e-6 under it the default 4 kW unit was off (``hx_not_converged``) in heating
at 2 degC outdoor, and short of the request where it runs flat out (#307, #234). A request the search misses within
the 0.1 % the ceiling is searched to runs at the ceiling.
"""

from __future__ import annotations

import warnings

import pytest

from tmhp import AirSourceHeatPump

from ._compressor_double import CompressorDouble, build
from .test_ashp_envelope_ceiling import _mid_speed_dip

#: Requests under the ceiling, relative to it.
UNDER = (1e-9, 1e-7, 1e-6, 1e-5, 1e-4, 1e-3)

#: (mode, nameplate [W], outdoor [degC], room [degC], limit that sets the ceiling).
CONDITIONS = [
    ("heating", 4000.0, -15.0, 20.0, "discharge_temperature"),
    ("heating", 4000.0, -7.0, 20.0, "compressor"),
    ("heating", 4000.0, 2.0, 20.0, "cycle"),
    ("heating", 4000.0, 5.0, 20.0, "cycle"),
    ("heating", 4000.0, 7.0, 20.0, "cycle"),
    ("cooling", 2000.0, 20.0, 20.0, "compressor"),
    ("cooling", 4000.0, 35.0, 27.0, "compressor"),
    ("cooling", 4000.0, 46.0, 27.0, "condensing_temperature"),
    ("cooling", 8000.0, 25.0, 27.0, "cycle"),
]


def _rows(mode: str, capacity: float, outdoor: float, room: float) -> tuple[dict, list[tuple[float, float, dict]]]:
    """The ceiling of a condition, and ``(under, request, row)`` of each request under it."""
    unit = AirSourceHeatPump(hp_capacity=capacity)
    ceiling = unit.max_capacity(outdoor, room, mode=mode)
    sign = -1.0 if mode == "heating" else 1.0
    rows = []
    for under in UNDER:
        request = ceiling["Q_max [W]"] * (1.0 - under)
        with warnings.catch_warnings():
            warnings.simplefilter("error")  # a request that is met is not reported
            rows.append((under, request, unit.analyze_steady(sign * request, outdoor, room, postprocess=False)))
    return ceiling, rows


@pytest.mark.parametrize(("mode", "capacity", "outdoor", "room", "binding"), CONDITIONS)
def test_request_a_little_under_the_ceiling_is_met(mode, capacity, outdoor, room, binding):
    ceiling, rows = _rows(mode, capacity, outdoor, room)
    top = ceiling["Q_max [W]"]
    assert ceiling["binding"] == binding
    for under, request, row in rows:
        delivered = row["Q_ref_iu [W]"]
        assert row["hp_is_on"] and row["converged"] and row["failure_reason"] == "none", under
        assert row["Q_unmet [W]"] == 0.0, under
        assert -1e-12 * request <= delivered - request <= AirSourceHeatPump._CEILING_REL_TOL * top, under
        if row["capacity_clamped"] is None:
            assert delivered == pytest.approx(request, rel=1e-12), under
        else:
            # The ceiling's own state, as for a request at the ceiling.
            assert (row["capacity_clamped"], row["capacity_binding"]) == ("max", binding), under
            assert row["Q_max [W]"] == pytest.approx(top, rel=1e-12), under
            assert delivered == pytest.approx(top, rel=1e-12), under
        # The gas takes up the compressor input less the shell loss.
        outdoor_heat, work = row["Q_ref_ou [W]"], row["E_cmp [W]"] - row["Q_cmp_loss [W]"]
        rejected, taken_up = (delivered, outdoor_heat) if mode == "heating" else (outdoor_heat, delivered)
        assert rejected - taken_up == pytest.approx(work, abs=1e-9 * delivered), under
    # A request the search delivers is not moved to the ceiling.
    for under, _, row in rows:
        if under >= 1e-4:
            assert row["capacity_clamped"] is None, under


#: (mode, nameplate [W], the fan held at its largest flow, outdoor [degC], room [degC], room humidity).
SENSIBLE_CONDITIONS = [
    ("cooling", 2000.0, None, 20.0, 20.0, None),
    ("cooling", 4000.0, None, 35.0, 27.0, None),
    ("cooling", 4000.0, None, 35.0, 27.0, 0.1),  # too dry to condense
    ("cooling", 4000.0, None, 35.0, 27.0, 0.5),
    ("cooling", 4000.0, "iu", 8.0, 35.0, None),  # two duties at one operating point that is not the ceiling's row
    ("cooling", 4000.0, "ou", 10.0, 35.0, 0.8),  # the trials at the ceiling ask the coil for more
    ("heating", 4000.0, None, 2.0, 20.0, None),
    ("heating", 4000.0, None, -7.0, 20.0, None),
]


@pytest.mark.parametrize(("mode", "capacity", "held", "outdoor", "room", "humidity"), SENSIBLE_CONDITIONS)
def test_room_heat_a_little_under_that_of_the_ceiling_is_met(mode, capacity, held, outdoor, room, humidity):
    """On the room's net sensible heat too: coil duties just under the ceiling can all give one operating point."""
    unit = AirSourceHeatPump(hp_capacity=capacity)
    if held:
        flow = getattr(unit, f"dV_{held}_fan_a_max")
        unit = AirSourceHeatPump(hp_capacity=capacity, **{f"dV_{held}_fan_a_min": flow, f"dV_{held}_fan_a_max": flow})
    most = unit.max_capacity(outdoor, room, mode=mode, RH_room=humidity)["Q_room_sensible_at_Q_max [W]"]
    sign = -1.0 if mode == "heating" else 1.0
    for under in UNDER:
        request = most * (1.0 - under)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            row = unit.analyze_steady(
                sign * request, outdoor, room, RH_room=humidity, request_basis="sensible", postprocess=False
            )
        assert row["hp_is_on"] and row["failure_reason"] == "none" and row["Q_unmet [W]"] == 0.0, under
        # The search matches a request to 1e-4 at the loosest.
        assert -1e-4 * request <= row["Q_room_sensible [W]"] - request <= 1e-3 * most, under


def test_room_heat_a_little_under_the_least_is_still_off():
    """Only the ceiling answers a request below it: under the bottom of the range the unit stays off."""
    unit = AirSourceHeatPump()
    least = unit.analyze_steady(200.0, 35.0, 27.0, postprocess=False)["Q_min [W]"]
    bottom = unit.analyze_steady(least * (1.0 + 1e-6), 35.0, 27.0, postprocess=False)["Q_room_sensible [W]"]
    request = bottom * (1.0 - 5e-5)
    row = unit.analyze_steady(request, 35.0, 27.0, request_basis="sensible", postprocess=False)
    assert row["failure_reason"] == "compressor_min_speed" and row["capacity_clamped"] == "min"
    assert row["Q_unmet [W]"] == pytest.approx(request)


def test_room_heat_a_little_under_a_limit_below_the_ceiling_is_not_answered_with_that_limit():
    """A row short of its coil duty can sit at a limit in the middle of the range, where the 0.1 % does not apply.

    The discharge of this compressor runs hottest at mid speed: a quarter of the ceiling is refused and the unit runs
    at a smaller duty, marked ``"max"`` as the ceiling is. Requests around there have no duty of their own either, and
    what is missing is reported.
    """
    flow = AirSourceHeatPump(ref="R32", defrost=None).dV_ou_fan_a_max
    unit = build(
        AirSourceHeatPump, CompressorDouble(eta_ov=_mid_speed_dip), ref="R32", defrost=None, dV_ou_fan_a_min=flow
    )
    duty = 0.25 * unit.max_capacity(-25.0, 24.5, mode="heating")["Q_max [W]"]
    limit = unit.analyze_steady(-duty, -25.0, 24.5, postprocess=False, verbose=False)
    assert limit["capacity_clamped"] == "max" and 0.0 < limit["Q_ref_iu [W]"] < 0.99 * duty
    for under in (1e-9, 1e-5, 2e-4):
        request = limit["Q_room_sensible [W]"] * (1.0 - under)
        row = unit.analyze_steady(-request, -25.0, 24.5, request_basis="sensible", postprocess=False, verbose=False)
        assert row["hp_is_on"] and row["failure_reason"] == "none", under
        assert row["Q_room_sensible [W]"] + row["Q_unmet [W]"] == pytest.approx(request, rel=1e-4), under
