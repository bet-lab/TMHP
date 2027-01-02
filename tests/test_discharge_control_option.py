"""The optional discharge-temperature control: what ``x_suction_min`` below 1 changes in every model (issue #357).

By default (``x_suction_min=1``) the suction is dry at the given superheat and a request the discharge limit refuses
runs at a smaller duty or is off (``tests/test_dry_suction.py``). Below 1 the control holds ``T_dis_max`` instead: it
lowers the superheat first, then wets the suction down to that quality. Each family has one condition for each stage
here, all with R32; a lower ``T_dis_max`` is given where the discharge gas stays below the default 150 degC or another
limit would bind first.
"""

from __future__ import annotations

import math
import warnings
from typing import Any

import numpy as np
import pytest

import tmhp

from .invariants._checks import check_steady
from .invariants._families import FAMILIES, SteadyCase, is_reported_running

QUALITY, CONTROL, SUPERHEAT = "quality_ref_cmp_in [-]", "discharge_control", "dT_ref_superheat [K]"

#: (stage, point, constructor arguments): the request is met with the control and not without it.
CASES: dict[str, tuple[tuple[str, SteadyCase, dict[str, Any]], ...]] = {
    "ASHPB": (
        ("superheat", SteadyCase(-15.0, 45.0, 9000.0), {"T_dis_max": 142.0}),
        ("wet", SteadyCase(-15.0, 55.0, 9000.0), {}),
    ),
    "GSHPB": (
        ("superheat", SteadyCase(0.0, 50.0, 5000.0), {"T_dis_max": 120.0}),
        ("wet", SteadyCase(0.0, 50.0, 8000.0), {"T_dis_max": 116.0}),
    ),
    "WSHPB": (
        ("superheat", SteadyCase(5.0, 55.0, 5000.0), {"T_dis_max": 120.0}),
        ("wet", SteadyCase(10.0, 55.0, 8000.0), {"T_dis_max": 110.0}),
    ),
    "ASHP-heat": (
        ("superheat", SteadyCase(-20.0, 27.0, 3000.0), {"T_dis_max": 138.0}),
        ("wet", SteadyCase(-25.0, 27.0, 3000.0), {}),
    ),
    "ASHP-cool": (
        ("superheat", SteadyCase(27.0, 40.0, 5000.0), {"T_dis_max": 97.0}),
        ("wet", SteadyCase(27.0, 46.0, 5000.0), {"T_dis_max": 100.0}),
    ),
    "GSHP-heat": (
        ("superheat", SteadyCase(5.0, 27.0, 6000.0), {"T_dis_max": 112.0}),
        ("wet", SteadyCase(2.0, 30.0, 6000.0), {"T_dis_max": 120.0}),
    ),
    "GSHP-cool": (
        ("superheat", SteadyCase(27.0, 35.0, 3000.0), {"T_dis_max": 80.0}),
        ("wet", SteadyCase(27.0, 30.0, 6000.0), {"T_dis_max": 80.0}),
    ),
}
STEADY = [(key, *case) for key, cases in CASES.items() for case in cases]
#: The values of the argument that leave the control off.
OFF = ({}, {"x_suction_min": 1.0}, {"x_suction_min": "auto"}, {"x_suction_min": None})


@pytest.mark.parametrize(("key", "stage", "case", "kwargs"), STEADY)
def test_the_option_meets_a_request_the_default_does_not(
    key: str, stage: str, case: SteadyCase, kwargs: dict[str, Any]
) -> None:
    family = FAMILIES[key]
    model, dry = family.run("R32", case, **kwargs)
    # Default: the discharge limit leaves the request short or the unit off, and no row is marked as controlled.
    assert dry["capacity_binding"] == "discharge_temperature" or dry["failure_reason"] == "discharge_temp_above_max"
    assert dry[CONTROL] is False
    if is_reported_running(dry):
        assert dry[QUALITY] == 1.0
        assert abs(dry[family.q_demand_key]) < 0.99 * case.load_W
    else:
        assert math.isnan(dry[QUALITY])
    # The option: the request is met on the limit, and the row says how.
    model, held = family.run("R32", case, x_suction_min=0.9, **kwargs)
    assert is_reported_running(held) and held[CONTROL] is True
    assert abs(held[family.q_demand_key]) == pytest.approx(case.load_W, rel=1e-3)
    assert held["T_ref_cmp_out [°C]"] == pytest.approx(model.T_dis_max, abs=0.05)
    if stage == "superheat":
        assert held[QUALITY] == 1.0 and 0.0 < held[SUPERHEAT] < model.dT_superheat
    else:
        assert model.x_suction_min <= held[QUALITY] < 1.0 and held[SUPERHEAT] == 0.0
    # Heat balance, envelope and the suction state the row reports.
    assert check_steady(family, held, case, model.hp_capacity, model) == []


@pytest.mark.parametrize("key", list(CASES))
def test_one_auto_and_none_all_leave_the_control_off(key: str) -> None:
    """The three spellings of "off" are the default, value for value, where the control would act."""
    _, case, kwargs = CASES[key][0]
    rows = [FAMILIES[key].run("R32", case, **kwargs, **off)[1] for off in OFF]
    for row in rows[1:]:
        assert row.keys() == rows[0].keys()
        for name, value in rows[0].items():
            same = row[name] == value or (isinstance(value, float) and math.isnan(value) and math.isnan(row[name]))
            assert same, (name, value, row[name])


def _dynamic(key: str, **options: Any) -> Any:
    """Three hourly steps of each model at a source cold enough for the discharge limit to bind."""
    n, dt = 3, 3600.0
    draw, cold = np.full(n, 2.0e-5), np.full(n, -15.0)
    if key == "ASHPB":
        model = tmhp.AirSourceHeatPumpBoiler(ref="R32", T_dis_max=140.0, **options)
        return model.analyze_dynamic(n * dt, dt, 50.0, draw, cold)
    if key == "GSHPB":
        model = tmhp.GroundSourceHeatPumpBoiler(ref="R32", t_max_s=86_400.0, T_dis_max=105.0, **options)
        return model.analyze_dynamic(n * dt, dt, 50.0, draw, np.full(n, 0.0))
    if key == "WSHPB":
        model = tmhp.WaterSourceHeatPumpBoiler(ref="R32", T_dis_max=112.0, **options)
        return model.analyze_dynamic(n * dt, dt, 50.0, draw, np.full(n, 0.0), T_source_w_schedule=np.full(n, 10.0))
    if key == "ASHP":
        model = tmhp.AirSourceHeatPump(ref="R32", **options)
        return model.analyze_dynamic(n * dt, dt, np.full(n, -4000.0), np.full(n, -20.0))
    model = tmhp.GroundSourceHeatPump(ref="R32", t_max_s=86_400.0, hp_capacity=8000.0, T_dis_max=80.0, **options)
    return model.analyze_dynamic(n * dt, dt, np.full(n, -8000.0), np.full(n, 0.0))


@pytest.mark.parametrize("key", ["ASHPB", "GSHPB", "WSHPB", "ASHP", "GSHP"])
def test_dynamic_rows_say_when_the_control_acts(key: str) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        dry, held = _dynamic(key), _dynamic(key, x_suction_min=0.9)
    assert set(dry.columns) == set(held.columns)
    on = dry[dry["hp_is_on"].astype(bool)]
    assert not dry[CONTROL].any()
    assert (on[QUALITY] == 1.0).all() and (on[SUPERHEAT] > 0.0).all()
    assert "discharge_temperature" in set(on["capacity_binding"])
    controlled = held[held[CONTROL].astype(bool)]
    assert len(controlled) > 0
    assert ((controlled[QUALITY] < 1.0) | (controlled[SUPERHEAT] < 5.0)).all()
    assert (controlled[QUALITY] >= 0.9).all()
    assert held["hp_is_on"].sum() >= dry["hp_is_on"].sum()


@pytest.mark.parametrize(
    ("cls", "schedules"),
    [
        (tmhp.AirSourceHeatPumpBoiler, {}),
        (tmhp.GroundSourceHeatPumpBoiler, {}),
        (tmhp.WaterSourceHeatPumpBoiler, {"T_source_w_schedule": np.full(2, 10.0)}),
    ],
)
def test_running_dynamic_rows_report_the_suction_state_without_a_discharge_limit(
    cls: type, schedules: dict[str, Any]
) -> None:
    """``T_dis_max=None`` switches the check off; the suction state is still a result of the row."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        frame = cls(ref="R32", T_dis_max=None).analyze_dynamic(
            7200.0, 3600.0, 45.0, np.full(2, 1.0e-4), np.full(2, 5.0), **schedules
        )
    on = frame[frame["hp_is_on"].astype(bool)]
    assert len(on) > 0
    assert (on[QUALITY] == 1.0).all() and (on[SUPERHEAT] > 0.0).all() and not frame[CONTROL].any()
