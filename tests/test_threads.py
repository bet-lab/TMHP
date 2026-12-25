"""Models under threads: one solve at a time per model, and nothing of the process changed by a solve.

A solve keeps part of its state on the model. Two threads inside one model
gave coefficients of performance up to 23 % off without an error, and left
the model's superheat setting changed. A solve also replaced ``sys.stdout``
and the warning filters for a while, for every thread of the process, and
threads that overlapped left them replaced.
"""

from __future__ import annotations

import contextlib
import copy
import inspect
import pickle
import sys
import threading
import warnings
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pytest

import tmhp
from tmhp._model_lock import model_lock
from tmhp._opt_utils import quiet_floating_point
from tmhp.subsystems import SolarThermalCollector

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
        return issubclass(cls, _SPACE)  # the boilers read the run's time step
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


def test_two_threads_in_one_heat_pump_get_the_sequential_results() -> None:
    outdoor = [-12.0, -9.0, -7.0, -5.0, -3.0, -1.0, 1.0, 3.0]

    def solve(model: tmhp.AirSourceHeatPump, T0: float) -> dict:
        return model.analyze_steady(-3000.0, T0, 20.0)

    expected = [solve(tmhp.AirSourceHeatPump(), T0) for T0 in outdoor]
    shared = tmhp.AirSourceHeatPump()
    settings = (shared.dT_superheat, shared._x_suction)
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(lambda T0: solve(shared, T0), outdoor))
    pd.testing.assert_frame_equal(pd.DataFrame(rows), pd.DataFrame(expected), check_exact=True)
    assert (shared.dT_superheat, shared._x_suction) == settings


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
    assert air.analyze_steady(65.0, -20.0, 20000.0)["capacity_clamped"] == "max"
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
