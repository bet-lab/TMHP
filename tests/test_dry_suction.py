"""By default every model compresses a dry suction (issue #357).

With the default ``x_suction_min=1`` no state any model computes has a suction quality below 1: the cycle runs at the
given superheat, capped by the evaporator approach, and a discharge above ``T_dis_max`` is answered with a smaller duty
or the unit off. A spy on the one function every family computes its suction state with records the quality of every
cycle evaluated, the operating-point searches' candidates included, over steady points where the discharge limit binds
and over short dynamic runs. The spy sees the wet suction of the optional discharge-temperature control
(``x_suction_min=0.9``), and a mutation that wets the suction without reporting it is caught by the row check.
"""

from __future__ import annotations

import math
import sys
import warnings
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from CoolProp.CoolProp import PropsSI

import tmhp
from tmhp import refrigerant

from .invariants._checks import check_suction_quality
from .invariants._families import FAMILIES, SteadyCase, is_reported_running

#: Every module that computes a suction state: the five families and the refrigerant module itself (its
#: ``calc_ref_state`` serves the rating point).
MODULES = sorted(
    {
        sys.modules[cls.__module__]
        for cls in (
            tmhp.AirSourceHeatPump,
            tmhp.GroundSourceHeatPump,
            tmhp.AirSourceHeatPumpBoiler,
            tmhp.GroundSourceHeatPumpBoiler,
            tmhp.WaterSourceHeatPumpBoiler,
        )
    }
    | {refrigerant},
    key=lambda module: module.__name__,
)

#: Steady points per family: one inside the envelope and one where the discharge limit binds (R32; a lower
#: ``T_dis_max`` where the condensing limit or the source fluid would bind first at the default one).
CASES: dict[str, tuple[tuple[SteadyCase, dict[str, Any]], ...]] = {
    "ASHPB": ((SteadyCase(7.0, 45.0, 9000.0), {}), (SteadyCase(-15.0, 60.0, 9000.0), {})),
    "GSHPB": ((SteadyCase(10.0, 45.0, 8000.0), {}), (SteadyCase(0.0, 58.0, 8000.0), {})),
    "WSHPB": ((SteadyCase(10.0, 45.0, 8000.0), {}), (SteadyCase(10.0, 55.0, 8000.0), {"T_dis_max": 110.0})),
    "ASHP-heat": ((SteadyCase(7.0, 20.0, 3000.0), {}), (SteadyCase(-20.0, 27.0, 6000.0), {})),
    "ASHP-cool": ((SteadyCase(27.0, 35.0, 3000.0), {}), (SteadyCase(27.0, 46.0, 6000.0), {"T_dis_max": 110.0})),
    "GSHP-heat": ((SteadyCase(10.0, 20.0, 6000.0), {}), (SteadyCase(2.0, 30.0, 10000.0), {"T_dis_max": 130.0})),
}


def _quality(state: dict[str, Any], ref: str) -> float:
    """Suction vapour quality of a cycle state: 1 at and above the dew point, below it the two-phase quality."""
    P1, h1 = float(state["P_ref_cmp_in [Pa]"]), float(state["h_ref_cmp_in [J/kg]"])
    if not (math.isfinite(P1) and math.isfinite(h1)):
        return math.nan
    if h1 >= PropsSI("H", "P", P1, "Q", 1.0, ref) - 1.0:
        return 1.0
    return float(PropsSI("Q", "P", P1, "H", h1, ref))


def _wetted(state: dict[str, Any], h_isen: float, ref: str, x: float) -> tuple[dict[str, Any], float]:
    """The mutation: the same cycle with its suction moved into the dome at quality ``x``."""
    P1 = float(state["P_ref_cmp_in [Pa]"])
    h1, s1, rho1, T1 = (float(v) for v in PropsSI(["H", "S", "D", "T"], "P", P1, "Q", x, ref))
    wet = dict(state)
    wet.update(
        {
            "h_ref_cmp_in [J/kg]": h1,
            "s_ref_cmp_in [J/(kg·K)]": s1,
            "rho_ref_cmp_in [kg/m3]": rho1,
            "T_ref_cmp_in_K": T1,
            "T_ref_cmp_in [°C]": T1 - 273.15,
        }
    )
    return wet, float(PropsSI("H", "P", float(state["P_ref_cmp_out [Pa]"]), "S", s1, ref))


def _spy(monkeypatch: pytest.MonkeyPatch, wet_quality: float | None = None) -> list[float]:
    """Record the suction quality of every cycle state computed from here on (wetted first when asked)."""
    seen: list[float] = []
    original = refrigerant.calc_ref_state_without_discharge

    def spy(*args: Any, **kwargs: Any) -> tuple[dict[str, Any], float]:
        state, h_isen = original(*args, **kwargs)
        ref = kwargs["refrigerant"] if "refrigerant" in kwargs else args[2]
        if wet_quality is not None:
            state, h_isen = _wetted(state, h_isen, ref, wet_quality)
        seen.append(_quality(state, ref))
        return state, h_isen

    for module in MODULES:
        monkeypatch.setattr(module, "calc_ref_state_without_discharge", spy)
    return seen


def _assert_dry(seen: list[float]) -> None:
    qualities = [x for x in seen if math.isfinite(x)]
    assert qualities, "no cycle state was computed"
    assert min(qualities) >= 1.0, f"{sum(x < 1.0 for x in qualities)} wet suction states, lowest x = {min(qualities)}"


def _dynamic(key: str) -> Callable[[], Any]:
    n, dt = 3, 3600.0
    hot = np.full(n, -15.0)

    def ashpb() -> Any:
        model = tmhp.AirSourceHeatPumpBoiler(ref="R32")
        return model.analyze_dynamic(n * dt, dt, 55.0, np.full(n, 1.0e-4), hot)

    def gshpb() -> Any:
        model = tmhp.GroundSourceHeatPumpBoiler(ref="R32", t_max_s=86_400.0)
        return model.analyze_dynamic(n * dt, dt, 55.0, np.full(n, 1.0e-4), np.full(n, 0.0))

    def wshpb() -> Any:
        model = tmhp.WaterSourceHeatPumpBoiler(ref="R32")
        return model.analyze_dynamic(
            n * dt, dt, 55.0, np.full(n, 1.0e-4), np.full(n, 0.0), T_source_w_schedule=np.full(n, 10.0)
        )

    def ashp() -> Any:
        model = tmhp.AirSourceHeatPump(ref="R32")
        return model.analyze_dynamic(n * dt, dt, np.full(n, -3500.0), hot)

    def gshp() -> Any:
        model = tmhp.GroundSourceHeatPump(ref="R32", t_max_s=86_400.0, hp_capacity=8000.0)
        return model.analyze_dynamic(n * dt, dt, np.full(n, -6000.0), np.full(n, 0.0))

    return {"ASHPB": ashpb, "GSHPB": gshpb, "WSHPB": wshpb, "ASHP": ashp, "GSHP": gshp}[key]


@pytest.mark.parametrize("key", list(CASES))
def test_no_steady_solve_computes_a_wet_suction(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    family = FAMILIES[key]
    seen = _spy(monkeypatch)
    bindings = []
    for case, kwargs in CASES[key]:
        model, result = family.run("R32", case, **kwargs)
        if is_reported_running(result):
            assert check_suction_quality(model, result) == []
        bindings.append(result.get("capacity_binding") or result.get("failure_reason"))
    assert bindings[-1] in ("discharge_temperature", "discharge_temp_above_max"), bindings
    _assert_dry(seen)


@pytest.mark.parametrize("key", ["ASHPB", "GSHPB", "WSHPB", "ASHP", "GSHP"])
def test_no_dynamic_run_computes_a_wet_suction(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _spy(monkeypatch)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        frame = _dynamic(key)()
    assert len(frame) == 3
    _assert_dry(seen)


@pytest.mark.parametrize("key", list(CASES))
def test_the_spy_sees_the_wet_suction_of_the_option(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The same points with ``x_suction_min=0.9``: wet states are computed, none below that quality."""
    seen = _spy(monkeypatch)
    case, kwargs = CASES[key][-1]
    model, result = FAMILIES[key].run("R32", case, x_suction_min=0.9, **kwargs)
    qualities = [x for x in seen if math.isfinite(x)]
    assert 0.9 - 1e-9 <= min(qualities) < 1.0
    if is_reported_running(result):
        assert check_suction_quality(model, result) == []


def test_a_suction_wetted_to_quality_0_9_is_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    """A wet suction the row does not report: the spy and the row check both see it."""
    seen = _spy(monkeypatch, wet_quality=0.9)
    model, result = FAMILIES["ASHPB"].run("R32", CASES["ASHPB"][0][0])
    assert seen and min(seen) == pytest.approx(0.9)
    with pytest.raises(AssertionError, match="wet suction states"):
        _assert_dry(seen)
    assert is_reported_running(result), result.get("failure_reason")
    assert [v.split(":", 1)[0] for v in check_suction_quality(model, result)] == ["suction_wet"]
