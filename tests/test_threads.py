"""Models under threads: one solve at a time per model, and nothing of the process changed by a solve.

A solve keeps part of its state on the model. Two threads inside one model
gave coefficients of performance more than 20 % off without an error, and left
the model's superheat setting changed. A solve also replaced ``sys.stdout``
and the warning filters for a while, for every thread of the process, and
threads that overlapped left them replaced.
"""

from __future__ import annotations

import contextlib
import copy
import dataclasses
import inspect
import os
import pickle
import signal
import sys
import threading
import time
import warnings
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import numpy as np
import pandas as pd
import pytest

import tmhp
from tmhp._model_lock import model_lock
from tmhp._opt_utils import quiet_floating_point
from tmhp.dynamic_context import TANK_BOILING_WARNING
from tmhp.gshp_empirical import GroundSourceHeatPumpEmpirical
from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem, SolarThermalCollector

pytestmark = pytest.mark.filterwarnings("ignore::tmhp.OperatingLimitWarning")

MODELS = [
    cls
    for cls in (getattr(tmhp, name) for name in tmhp.__all__)
    if inspect.isclass(cls) and hasattr(cls, "analyze_dynamic")
]
_SPACE = (tmhp.AirSourceHeatPump, tmhp.GroundSourceHeatPump)


def _read_only(cls: type, name: str) -> bool:
    """Whether the method changes nothing on the model and reads nothing a solve changes."""
    if name == "make_initial_state":
        return cls is not tmhp.ASHPB_PV_ESS  # that one resets the battery
    if name == "postprocess_exergy":
        return issubclass(cls, _SPACE)  # the boilers ask their subsystems, which a run changes
    if name == "step":
        return issubclass(cls, tmhp.GroundSourceHeatPumpBoiler)  # refuses every call
    return False


class _Probe:
    """Stands in for a model's lock and records that it was taken."""

    entered = False

    def __enter__(self) -> None:
        self.entered = True

    def __exit__(self, *exc_info: object) -> None:
        pass


@pytest.mark.parametrize("cls", MODELS, ids=lambda cls: cls.__name__)
def test_every_public_method_that_changes_a_model_takes_its_lock(cls: type) -> None:
    names = [name for name, _ in inspect.getmembers(cls, inspect.isfunction) if not name.startswith("_")]
    names.remove("plot_compressor_map")  # draws the map the constructor made
    assert {"analyze_steady", "analyze_dynamic", "operating_range"} <= set(names)
    for name in names:
        model = object.__new__(cls)
        model._solve_lock = probe = _Probe()
        with contextlib.suppress(Exception):  # no arguments: the call fails, after the lock if it takes one
            getattr(model, name)()
        assert probe.entered != _read_only(cls, name), f"{cls.__name__}.{name}"


@pytest.mark.parametrize("cls", MODELS, ids=lambda cls: cls.__name__)
def test_wrapped_of_a_public_method_is_the_undecorated_one(cls: type) -> None:
    for name, method in inspect.getmembers(cls, inspect.isfunction):
        if not name.startswith("_"):
            assert not hasattr(getattr(method, "__wrapped__", method), "__wrapped__"), f"{cls.__name__}.{name}"


def test_a_step_of_the_empirical_heat_pump_takes_its_lock() -> None:
    model = object.__new__(GroundSourceHeatPumpEmpirical)
    model._solve_lock = probe = _Probe()
    with contextlib.suppress(Exception):
        model.system_update()
    assert probe.entered


def test_a_warning_of_a_step_points_at_the_line_that_asked_for_it() -> None:
    """The lock's wrapper is one more frame inside the package."""
    boiler = tmhp.AirSourceHeatPumpBoiler()
    state = dataclasses.replace(boiler.make_initial_state(95.0), T_tank_w_K=376.0)
    inputs = {"n": 0, "current_time_s": 0, "T0": 15, "dV_mix_w_out": 0, "T_sup_w": 10, "T_sur": 20}
    with pytest.warns(RuntimeWarning) as told:
        boiler.step(state, inputs, 60)
    assert [warning.filename for warning in told if str(warning.message) == TANK_BOILING_WARNING] == [__file__]


@pytest.mark.parametrize("cooled", [{}, {"x_suction_min": 0.9, "T_dis_max": 76.0}], ids=["dry", "cooled suction"])
def test_two_threads_in_one_heat_pump_get_the_sequential_results(cooled: dict[str, float]) -> None:
    """The control of the discharge temperature sets the suction on the model while it looks for the state it needs."""
    outdoor = [-12.0, -9.0, -7.0, -5.0, -3.0, -1.0, 1.0, 3.0]

    def solve(model: tmhp.AirSourceHeatPump, T0: float) -> dict:
        return model.analyze_steady(-3000.0, T0, 20.0)

    expected = [solve(tmhp.AirSourceHeatPump(**cooled), T0) for T0 in outdoor]
    assert all(row["discharge_control"] == bool(cooled) for row in expected)
    shared = tmhp.AirSourceHeatPump(**cooled)
    settings = (shared.dT_superheat, shared._superheat_held, shared._x_suction)
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(lambda T0: solve(shared, T0), outdoor))
    pd.testing.assert_frame_equal(pd.DataFrame(rows), pd.DataFrame(expected), check_exact=True)
    assert (shared.dT_superheat, shared._superheat_held, shared._x_suction) == settings


def test_two_threads_in_one_solar_boiler_get_the_sequential_runs() -> None:
    n = 6

    def model() -> tmhp.GSHPB_STC_ground:
        return tmhp.GSHPB_STC_ground(stc=SolarThermalCollector())

    def run(boiler: tmhp.GSHPB_STC_ground, T0: float) -> pd.DataFrame:
        return boiler.analyze_dynamic(
            n * 600, 600, 30.0, np.full(n, 1e-4), np.full(n, T0), np.zeros(n), np.full(n, 80.0)
        )

    outdoor = [0.0, 12.0]
    expected = [run(model(), T0) for T0 in outdoor]
    shared = model()
    with ThreadPoolExecutor(2) as pool:
        frames = list(pool.map(lambda T0: run(shared, T0), outdoor))
    for frame, reference in zip(frames, expected, strict=True):
        assert reference["hp_is_on"].any()
        pd.testing.assert_frame_equal(frame, reference, check_exact=True)


def test_threads_with_their_own_models_leave_the_process_as_it_was() -> None:
    filters, stdout = list(warnings.filters), sys.stdout

    def work(_: int) -> list[float]:
        boiler = tmhp.AirSourceHeatPumpBoiler()  # past its limits: duties are tried until one runs
        points = ((20000.0, -20.0), (16000.0, -25.0), (30000.0, -15.0))
        return [boiler.analyze_steady(65.0, T0, duty)["Q_ref_tank [W]"] for duty, T0 in points]

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(work, range(2))
    left_stdout, left_filters = sys.stdout, list(warnings.filters)
    sys.stdout = stdout
    assert first == second
    assert left_stdout is stdout
    assert left_filters == filters


def test_no_solve_enters_catch_warnings_or_redirects_stdout(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same, without waiting for two threads to overlap."""
    callers: list[str] = []

    def watch(owner: object, name: str) -> None:
        original = getattr(owner, name)

        def recording(*args: object, **kwargs: object) -> object:
            module = sys._getframe(1).f_globals.get("__name__", "")
            if module.partition(".")[0] == "tmhp":
                callers.append(f"{module}: {name}")
            return original(*args, **kwargs)

        monkeypatch.setattr(owner, name, recording)

    watch(warnings, "catch_warnings")
    watch(contextlib, "redirect_stdout")
    air = tmhp.AirSourceHeatPumpBoiler()
    assert air.analyze_steady(65.0, -10.0, 20000.0)["capacity_clamped"] == "max"
    ground = tmhp.GroundSourceHeatPumpBoiler()  # its constructor builds the borehole's dynamic response
    assert ground.analyze_steady(65.0, -6.0, 15000.0, -6.0)["capacity_binding"] == "source_fluid_freezing"
    ground.analyze_dynamic(1200, 600, 40.0, np.zeros(2), np.zeros(2))  # solves the tank balance
    assert callers == []


def test_a_model_that_has_solved_still_pickles_and_copies() -> None:
    model = tmhp.AirSourceHeatPump()
    expected = model.analyze_steady(-3000.0, 2.0, 20.0)
    with model_lock(model):
        for duplicate in (pickle.loads(pickle.dumps(model)), copy.deepcopy(model)):
            assert model_lock(duplicate) is not model_lock(model)
            row: list[dict] = []
            worker = threading.Thread(
                target=lambda m=duplicate, out=row: out.append(m.analyze_steady(-3000.0, 2.0, 20.0)), daemon=True
            )
            worker.start()  # another thread: the lock held here must not be the duplicate's
            worker.join(60.0)
            pd.testing.assert_frame_equal(pd.DataFrame(row), pd.DataFrame([expected]), check_exact=True)
        # A shallow copy shares the original's coupler and subsystems, and so its lock.
        assert model_lock(copy.copy(model)) is model_lock(model)


@pytest.mark.parametrize("duplicate", [copy.copy, copy.deepcopy, lambda model: pickle.loads(pickle.dumps(model))])
def test_a_copy_waits_for_the_solve_of_another_thread(duplicate: Callable[[Any], Any]) -> None:
    model = tmhp.AirSourceHeatPump()
    setting, copies = model.dT_superheat, []
    worker = threading.Thread(target=lambda: copies.append(duplicate(model)), daemon=True)
    with model_lock(model):
        model.dT_superheat = 0.0  # as the discharge control does during a solve
        worker.start()
        worker.join(0.2)
        assert worker.is_alive()
        model.dT_superheat = setting
    worker.join(60.0)
    assert copies[0].dT_superheat == setting


def test_a_solve_after_the_state_was_taken_does_not_change_it() -> None:
    """The pickler reads the state after the lock is free, when another thread may solve again."""
    model = tmhp.AirSourceHeatPump()
    setting, state = model.dT_superheat, model.__getstate__()
    model.dT_superheat = 0.0
    assert state["dT_superheat"] == setting


@pytest.mark.parametrize("duplicate", [copy.deepcopy, lambda models: pickle.loads(pickle.dumps(models))])
def test_models_copied_together_share_what_they_shared(duplicate: Callable[[Any], Any]) -> None:
    battery = EnergyStorageSystem()
    first, second = (tmhp.ASHPB_PV_ESS(pv=PhotovoltaicSystem(), ess=battery) for _ in range(2))
    first.partner, second.partner = second, first
    a, b, held = duplicate([first, second, battery])
    assert a._ess is held is b._ess
    assert held is not battery
    assert (a.partner, b.partner) == (b, a)


class _Tagged(tmhp.AirSourceHeatPump):
    __slots__ = ("tag",)


class _WithoutCache(tmhp.AirSourceHeatPump):
    def __getstate__(self) -> dict[str, Any]:
        return super().__getstate__() | {"cache": None}


@pytest.mark.parametrize("duplicate", [copy.copy, copy.deepcopy, lambda model: pickle.loads(pickle.dumps(model))])
def test_a_subclass_is_copied_with_its_slots_and_by_its_own_state(duplicate: Callable[[Any], Any]) -> None:
    tagged, cached = _Tagged(), _WithoutCache()
    tagged.tag, cached.cache = "roof", [1]
    assert duplicate(tagged).tag == "roof"
    assert duplicate(cached).cache is None


def test_a_shallow_copy_made_before_the_first_solve_shares_the_lock() -> None:
    model = tmhp.AirSourceHeatPump()
    assert model_lock(copy.copy(model)) is model_lock(model)


def _short_run(model: Any) -> pd.DataFrame:
    if isinstance(model, _SPACE):
        return model.analyze_dynamic(1200, 600, np.full(2, -3000.0), np.full(2, 2.0))
    return model.analyze_dynamic(1200, 600, 40.0, np.full(2, 1e-4), np.full(2, 2.0))


@pytest.mark.parametrize(
    "cls",
    [
        tmhp.AirSourceHeatPump,
        tmhp.AirSourceHeatPumpBoiler,
        tmhp.GroundSourceHeatPump,
        tmhp.GroundSourceHeatPumpBoiler,
        tmhp.WaterSourceHeatPumpBoiler,
    ],
    ids=lambda cls: cls.__name__,
)
def test_a_model_that_has_run_still_pickles(cls: type) -> None:
    model = cls()
    frame = _short_run(model)
    pd.testing.assert_frame_equal(_short_run(pickle.loads(pickle.dumps(model))), frame, check_exact=True)


@pytest.mark.skipif(not hasattr(os, "fork"), reason="no fork on this system")
@pytest.mark.filterwarnings("ignore:.*multi-threaded.*fork:DeprecationWarning")
def test_a_forked_process_refuses_a_model_that_another_thread_was_solving() -> None:
    solved, idle = tmhp.AirSourceHeatPump(), tmhp.AirSourceHeatPump()
    model_lock(idle)
    held, done = threading.Event(), threading.Event()

    def solve() -> None:
        with model_lock(solved):
            held.set()
            done.wait(60.0)

    worker = threading.Thread(target=solve, daemon=True)
    worker.start()
    held.wait(60.0)
    child = os.fork()
    if child == 0:  # only the locks: a solve after a fork could meet a lock of a numerical library
        status = 1
        try:
            with model_lock(idle):
                pass
            with model_lock(solved):
                pass
        except RuntimeError as refusal:
            status = 0 if "when the process was forked" in str(refusal) else 2
        finally:
            os._exit(status)
    done.set()
    deadline = time.monotonic() + 30.0
    while (ended := os.waitpid(child, os.WNOHANG))[0] == 0 and time.monotonic() < deadline:
        time.sleep(0.01)
    if ended[0] == 0:
        os.kill(child, signal.SIGKILL)
        os.waitpid(child, 0)
        pytest.fail("the child waits for a lock that nobody will release")
    assert os.waitstatus_to_exitcode(ended[1]) == 0
    worker.join(60.0)
    with model_lock(solved):  # the parent's lock is as it was
        pass


def test_trial_solves_hide_floating_point_warnings_but_not_errors_asked_for() -> None:
    zero = np.zeros(1)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with quiet_floating_point():
            assert np.isnan(zero / zero).all()
        with pytest.raises(RuntimeWarning):
            zero / zero
    with np.errstate(invalid="raise"), quiet_floating_point(), pytest.raises(FloatingPointError):
        zero / zero
