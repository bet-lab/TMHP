"""ASHPB below the minimum speed: the operating point is the cheapest way to meet the request (#96).

On the compressor's speed floor every outdoor approach is the same compressor
speed with a different fan flow, and each delivers a different amount of heat,
all above the request. The search used to credit the surplus only while the
tank was more than 0.5 K below its upper set point. Against a full tank it
ranked the floor candidates on total power, which there is nearly flat in the
approach and has two minima -- R290 at 45 degC air and a 65 degC tank: 8.7 K
and 16.1 K, 3 W apart, system COP 5.1 and 4.3 -- and it returned the starved
coil at 16.1 K. Half a kelvin of tank temperature, or a search range that
stopped short of the second minimum, moved the reported COP by a fifth.

Since #278 no candidate that delivers more than the request is an operating
point of it, and none is run: the floor candidates rank after every operating
point of the request, and among themselves by the heat they deliver. Among the
operating points of a request the ranking is the specific energy (``E_tot``
wherever the request is met), whatever the tank temperature: a request that
the most efficient floor approach delivers runs there, at the smallest approach
the superheat admits (#373), not at the starved coil. A request that no operating point delivers is the unit off
(``tmhp.min_capacity``), and the floor candidate the search ended on -- the
undecorated solve, ``analyze_steady.__wrapped__`` -- is the one that delivers
least, whose heat is that row's ``Q_min [W]``.
"""

from __future__ import annotations

import math
import warnings

import pytest

from tmhp import AirSourceHeatPumpBoiler
from tmhp.dynamic_context import unphysical_cycle_detail

_FLOW_STATE = {
    "dV_mix_w_out [m3/s]": 0.0,
    "dV_tank_w_out [m3/s]": 0.0,
    "dV_tank_w_in [m3/s]": 0.0,
    "dV_mix_sup_w_in [m3/s]": 0.0,
}
#: R290, 45 degC air, tank at its upper set point, a request below the speed floor.
_POINT = {"T_tank_w": 65.0, "T0": 45.0, "Q_ref_tank": 3000.0}


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


@pytest.fixture(scope="module")
def model() -> AirSourceHeatPumpBoiler:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return AirSourceHeatPumpBoiler(ref="R290")


def _running(model: AirSourceHeatPumpBoiler, **point: float) -> dict:
    """The floor machine as it runs: the undecorated solve of the request."""
    return AirSourceHeatPumpBoiler.analyze_steady.__wrapped__(model, **point)


@pytest.fixture(scope="module")
def floor_scan(model) -> list[dict]:
    """Operating points on the speed floor over the outdoor approach, every 0.2 K from the 5.5 K the superheat needs.

    With the outdoor air's humidity, as ``analyze_steady`` solves them (the wet outdoor coil, #279).
    """
    rows = []
    w_ou_a_in = model._outdoor_humidity_ratio(_POINT["T0"], None)
    for k in range(73):
        perf = model._calc_state(
            5.5 + 0.2 * k,
            _POINT["T_tank_w"],
            _POINT["Q_ref_tank"],
            _POINT["T0"],
            flow_state=_FLOW_STATE,
            w_ou_a_in=w_ou_a_in,
        )
        if perf is None or not perf.get("converged", False) or unphysical_cycle_detail(perf, model.hp_capacity):
            continue
        assert perf["capacity_clamped"] == "min"
        rows.append(perf)
    assert len(rows) >= 8  # the band is about 1.7 K wide here with the wet outdoor coil
    return rows


def _approach(result: dict) -> float:
    return result["T0 [°C]"] - result["T_ref_evap_sat [°C]"]


def test_the_search_ends_on_the_floor_candidate_that_delivers_least(model, floor_scan):
    result = _running(model, **_POINT)
    assert result["failure_reason"] == "none" and result["capacity_clamped"] == "min"
    assert result["Q_ref_tank [W]"] > _POINT["Q_ref_tank"]  # every floor candidate delivers more
    least = min(row["Q_ref_tank [W]"] for row in floor_scan)
    assert result["Q_ref_tank [W]"] <= least * (1.0 + 1e-6)


def test_a_request_the_most_efficient_floor_approach_delivers_runs_there(model, floor_scan):
    """The #96 point among operating points: the smallest approach, not the starved coil."""
    best = max(floor_scan, key=lambda row: row["cop_sys [-]"])
    request = 0.999 * best["Q_ref_tank [W]"]
    result = model.analyze_steady(T_tank_w=_POINT["T_tank_w"], T0=_POINT["T0"], Q_ref_tank=request)
    assert result["failure_reason"] == "none" and result["capacity_clamped"] is None
    assert result["cop_sys [-]"] == pytest.approx(best["cop_sys [-]"], rel=1e-3)
    # The approach the superheat needs, or next to it (28 % of the rated airflow), not the starved end.
    assert _approach(best) == pytest.approx(5.5, abs=1e-9)
    assert _approach(result) == pytest.approx(5.5, abs=0.1)
    assert result["dV_ou_a [m3/s]"] == pytest.approx(best["dV_ou_a [m3/s]"], rel=0.1)
    assert result["dV_ou_a [m3/s]"] > 1.5 * min(row["dV_ou_a [m3/s]"] for row in floor_scan)


def test_the_request_is_off_and_names_the_floor_machines_duty(model):
    result = model.analyze_steady(**_POINT)
    running = _running(model, **_POINT)
    assert result["failure_reason"] == "compressor_min_speed" and result["capacity_clamped"] == "min"
    assert result["Q_ref_tank [W]"] == 0.0 and result["E_tot [W]"] == 0.0
    assert result["Q_request [W]"] == _POINT["Q_ref_tank"]
    # The diagnostic is the heat of the floor candidate the search ended on, the least.
    assert result["Q_min [W]"] == pytest.approx(running["Q_ref_tank [W]"], rel=1e-9)
    # A request at that duty runs.
    floor = model.analyze_steady(T_tank_w=_POINT["T_tank_w"], T0=_POINT["T0"], Q_ref_tank=1.001 * result["Q_min [W]"])
    assert floor["failure_reason"] == "none"


def test_floor_row_does_not_jump_where_the_tank_runs_out_of_headroom(model):
    """0.2 K of tank temperature across ``upper bound - 0.5 K`` moved the approach by 10 K."""
    assert model.T_tank_w_upper_bound == 65.0
    below = _running(model, T_tank_w=64.4, T0=45.0, Q_ref_tank=3000.0)
    above = _running(model, T_tank_w=64.6, T0=45.0, Q_ref_tank=3000.0)
    assert below["capacity_clamped"] == above["capacity_clamped"] == "min"
    assert abs(_approach(above) - _approach(below)) < 0.2
    assert above["cop_sys [-]"] == pytest.approx(below["cop_sys [-]"], rel=0.01)
    q_below = model.analyze_steady(T_tank_w=64.4, T0=45.0, Q_ref_tank=3000.0)["Q_min [W]"]
    q_above = model.analyze_steady(T_tank_w=64.6, T0=45.0, Q_ref_tank=3000.0)["Q_min [W]"]
    assert q_above == pytest.approx(q_below, rel=0.01)


@pytest.mark.parametrize(
    "settings",
    [
        {"_OUTDOOR_GRID_POINTS": 7},
        {"_OUTDOOR_GRID_POINTS": 9, "_BAND_SCAN_INTERVALS": 8},
        {"_BAND_SCAN_INTERVALS": 2},
        {"_BAND_XATOL_K": 1e-3},
    ],
    ids=["grid7", "grid9-scan8", "scan2", "xatol"],
)
def test_floor_row_does_not_depend_on_where_the_search_starts(model, settings, monkeypatch):
    reference = _running(model, **_POINT)
    for name, value in settings.items():
        monkeypatch.setattr(AirSourceHeatPumpBoiler, name, value)
    moved = _running(model, **_POINT)
    assert moved["failure_reason"] == "none"
    # The optimum is flat: the approach is located to a few hundredths of a
    # kelvin, the cost to much better.
    assert _approach(moved) == pytest.approx(_approach(reference), abs=0.05)
    assert moved["cop_sys [-]"] == pytest.approx(reference["cop_sys [-]"], rel=1e-4)
    assert moved["E_tot [W]"] == pytest.approx(reference["E_tot [W]"], rel=1e-4)


def test_request_inside_the_modulating_range_is_ranked_on_total_power(model):
    """Where the compressor meets the request the cost is ``E_tot``, as before."""
    opt = model._optimize_operation(55.0, 9000.0, 7.0, flow_state=_FLOW_STATE)
    state = opt.solved[0]
    assert state["capacity_clamped"] is None
    assert math.isclose(opt.fun, state["E_tot [W]"], rel_tol=1e-9)
