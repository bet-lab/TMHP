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
