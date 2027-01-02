"""A code error in the cycle path propagates; a point without a cycle still fails with its reason (#283).

The source boilers' evaporator-approach search reports a request the cycle
cannot meet as a failed :class:`tmhp.dynamic_context.CycleSolveOutcome`. It used
to do so by raising ``ValueError`` and catching ``Exception``, which also turned
a ``KeyError`` or ``TypeError`` from a bug into ``failure_reason`` -- a code
error reported as an infeasible operating point. These tests inject such an
error at the places the search and the cycle evaluation call into, and pin the
reasons of points that have no cycle.
"""

from __future__ import annotations

import warnings

import numpy as np
import pytest

import tmhp.ground_source_heat_pump_boiler as gshpb_module
import tmhp.water_source_heat_pump_boiler as wshpb_module
from tmhp import GroundSourceHeatPumpBoiler, WaterSourceHeatPumpBoiler
from tmhp import calc_util as cu

from ._compressor_double import CompressorDouble, build

FAMILIES = {
    "GSHPB": (GroundSourceHeatPumpBoiler, gshpb_module),
    "WSHPB": (WaterSourceHeatPumpBoiler, wshpb_module),
}

#: The flow state ``analyze_steady`` hands the search (no draw, no refill).
FLOW_STATE = {"dV_mix_w_out": 0.0, "dV_tank_w_out": 0.0, "dV_tank_w_in": 0.0, "dV_mix_sup_w_in": 0.0, "alp": 0.0}

#: A request the default 8 kW machines meet: 50 °C tank, 10 °C source, 6 kW.
T_TANK, T_SOURCE, Q_TANK, T0 = 50.0, 10.0, 6000.0, 10.0


class InjectedBug(KeyError):
    """The stand-in for a programming error; a ``KeyError`` is what a mistyped result key raises."""


def _quiet(fn, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return fn(*args, **kwargs)


def _model(family: str, **kwargs):
    cls, _module = FAMILIES[family]
    model = _quiet(cls, hp_capacity=8e3, **kwargs)
    model.T_bhe_f_out_K = cu.C2K(T_SOURCE)
    return model


def _search(model):
    return _quiet(model._optimize_operation, T_TANK, Q_TANK, T0, flow_state=dict(FLOW_STATE))


def _raise(exc: BaseException):
    def raiser(*_args, **_kwargs):
        raise exc

    return raiser


@pytest.mark.parametrize("family", list(FAMILIES))
def test_the_request_used_below_is_met(family):
    """The injections below break a search that succeeds without them."""
    outcome = _search(_model(family))
    assert outcome.success and outcome.failure_reason == "none"


@pytest.mark.parametrize("family", list(FAMILIES))
@pytest.mark.parametrize(
    ("target", "exc"),
    [
        ("envelope_violation", InjectedBug("Q_ref_tank [W]")),
        ("unphysical_cycle_detail", TypeError("unsupported operand type(s)")),
    ],
)
def test_an_error_in_the_solved_cycle_checks_propagates(monkeypatch, family, target, exc):
    """A bug in the checks of the solved cycle is raised, not reported as a failed outcome."""
    model = _model(family)
    monkeypatch.setattr(FAMILIES[family][1], target, _raise(exc))
    with pytest.raises(type(exc)):
        _search(model)


@pytest.mark.parametrize("family", list(FAMILIES))
@pytest.mark.parametrize("exc", [InjectedBug("h_ref_cmp_in [J/kg]"), AttributeError("no attribute 'ref'")])
def test_an_error_in_the_cycle_evaluation_propagates(monkeypatch, family, exc):
    """A bug in the cycle evaluation the search samples is raised, not ``optimizer_failed``."""
    model = _model(family)
    monkeypatch.setattr(model, "_calc_state", _raise(exc))
    with pytest.raises(type(exc)):
        _search(model)


@pytest.mark.parametrize("family", list(FAMILIES))
def test_an_error_inside_the_refrigerant_cycle_propagates(monkeypatch, family):
    """A bug inside one cycle evaluation is raised, not counted as an approach without a cycle."""
    model = _model(family)
    monkeypatch.setattr(FAMILIES[family][1], "check_pr_envelope", _raise(TypeError("'<' not supported")))
    with pytest.raises(TypeError):
        _search(model)


#: Points without an operating point and the reason bb4ebe30 gave them (the
#: search's outcome and the ``analyze_steady`` row agree): (constructor
#: arguments, (T_tank_w, T_source, Q_ref_tank)), reason.
INFEASIBLE = {
    # An undersized tank HX: the condensing temperature is above R410A's critical point.
    "no_cycle": ((dict(ref="R410A", UA_tank_hx=500.0, T_cond_max=None), (60.0, -5.0, 6000.0)), "cycle_invalid"),
    # The tank is above what any duty's condensing temperature allows.
    "hot_tank": ((dict(), (75.0, 10.0, 6000.0)), "condensing_temp_above_max"),
    # Seven times the capacity of the machine.
    "big_duty": ((dict(), (50.0, 10.0, 60000.0)), "cycle_invalid"),
}


@pytest.mark.parametrize("family", list(FAMILIES))
@pytest.mark.parametrize("case", list(INFEASIBLE))
def test_a_point_without_an_operating_point_keeps_its_reason(family, case):
    """Returning the failed outcome directly keeps the reason the raised ``ValueError`` carried."""
    (kwargs, (T_tank, T_source, Q)), reason = INFEASIBLE[case]
    model = _model(family, **kwargs)
    model.T_bhe_f_out_K = cu.C2K(T_source)
    outcome = _quiet(model._optimize_operation, T_tank, Q, T0, flow_state=dict(FLOW_STATE))
    assert not outcome.success and outcome.failure_reason == reason and outcome.detail is None
    assert outcome.x != outcome.x  # NaN
    row = _quiet(model.analyze_steady, T_tank_w=T_tank, T_source=T_source, Q_ref_tank=Q, T0=T0)
    assert row["failure_reason"] == reason and not row["hp_is_on"] and row["E_cmp [W]"] == 0.0


#: The reason bb4ebe30 gave a request whose compressor-speed solve fails
#: numerically at every approach. The ground-source cycle lets the failure out
#: of ``_calc_state`` and the search reports it; the water-source cycle counts
#: each such approach as one without a cycle.
SPEED_SOLVE_FAILURE_REASON = {"GSHPB": "optimizer_failed", "WSHPB": "cycle_invalid"}


@pytest.mark.parametrize("family", list(FAMILIES))
@pytest.mark.parametrize(
    "exc",
    [
        RuntimeError("brentq: failed to converge after 1 iterations"),
        FloatingPointError("invalid value encountered"),
        OverflowError("math range error"),
    ],
    ids=lambda exc: type(exc).__name__,
)
def test_a_numerical_failure_of_the_speed_solve_keeps_its_reason(monkeypatch, family, exc):
    """A root finder out of iterations or a floating-point error stays a failure reason, not an exception."""
    model = _model(family)
    monkeypatch.setattr(FAMILIES[family][1], "solve_compressor_speed", _raise(exc))
    row = _quiet(model.analyze_steady, T_tank_w=T_TANK, T_source=T_SOURCE, Q_ref_tank=Q_TANK, T0=T0)
    assert row["failure_reason"] == SPEED_SOLVE_FAILURE_REASON[family]
    assert not row["hp_is_on"] and row["Q_ref_tank [W]"] == 0.0


def _no_overall_efficiency_at_high_speed(pressure_ratio: float, rps: float) -> float:
    """0.6 up to ``600 / PR`` rev/s (170 rev/s at the point below) and no value above."""
    return 0.6 if pressure_ratio * rps <= 600.0 else float("nan")


def test_a_floating_point_error_at_one_water_source_candidate_rejects_only_that_candidate():
    """With floating-point errors raised, SciPy's bounded speed search fails at some candidates.

    Each is a rejected approach, as at bb4ebe30, and the search still delivers
    a reduced duty. The bounded search runs where the speed ceiling has no
    efficiency. The default maps have one at every speed of this machine (#442;
    the maps before had none at 360 rev/s), so the overall efficiency is
    constructed.
    """
    model = _quiet(
        build,
        WaterSourceHeatPumpBoiler,
        CompressorDouble(eta_ov=_no_overall_efficiency_at_high_speed),
        hp_capacity=8e3,
        rps_max=360.0,
    )
    point = dict(T_tank_w=T_TANK, T_source=T_SOURCE, Q_ref_tank=Q_TANK, T0=T0)
    with np.errstate(invalid="raise"):
        row = _quiet(model.analyze_steady, **point)
    assert row["failure_reason"] == "none" and row["hp_is_on"]
    assert row["Q_ref_tank [W]"] == pytest.approx(2294.22, abs=0.01)
    # 6 kW in full without the raised errors
    assert _quiet(model.analyze_steady, **point)["Q_ref_tank [W]"] == pytest.approx(Q_TANK, rel=1e-9)
