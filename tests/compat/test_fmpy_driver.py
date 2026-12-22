"""The FMPy host driver: the inputs it hands FMPy and how it reads a refused step from FMPy's call log."""

from __future__ import annotations

import io
import json
import signal
import sys
from pathlib import Path

import pandas as pd
import pytest

from .hosts.fmpy.run import COMPLETED, DISCARDED, input_signals, l1_status, l3_status
from .receipt import validate_receipt
from .scenarios import INPUTS, SCENARIOS

#: FMPy 0.3.29 call-log lines of S3, in the form of the Linux and Windows runs (FMI 2.0 and FMI 3.0).
_STEP = {
    "fmi2": "fmi2DoStep(c=0xc4340c0, currentCommunicationPoint={t!r}, communicationStepSize=900.0, "
    "noSetFMUStatePriorToCurrentPoint=1) -> {status}",
    "fmi3": "fmi3DoStep(instance=0x40b830f0, currentCommunicationPoint={t!r}, communicationStepSize=900.0, "
    "noSetFMUStatePriorToCurrentPoint=True, eventHandlingNeeded=False, terminateSimulation=False, "
    "earlyReturn=False, lastSuccessfulTime={last!r}) -> {status}",
}
#: What FMPy calls after the refused step of an FMI 2.0 run: it asks fmi2Terminated, then the last good time.
FMI2_AFTER = [
    "fmi2GetBooleanStatus(c=0xc4340c0, kind=3, value=1) -> OK",
    "fmi2GetRealStatus(c=0xc4340c0, kind=2, value=10800.0) -> OK",
]


def _history(fmi: str) -> list[str]:
    """The accepted S3 steps at 0, 900, … 9900 s."""
    return [_STEP[fmi].format(t=k * 900.0, last=(k + 1) * 900.0, status="OK") for k in range(12)]


def _run_log(fmi: str, history: list[str] | None = None, refused_at: float = 10800.0) -> list[str]:
    """A whole S3 call log: the accepted steps, the refused one, and what FMPy calls after it."""
    refusal = _STEP[fmi].format(t=refused_at, last=10800.0, status="DISCARD")
    return [*(_history(fmi) if history is None else history), refusal, *(FMI2_AFTER if fmi == "fmi2" else [])]


def _table(last_t_tank: float = 64.09) -> pd.DataFrame:
    """Rows at 9900 s and twice at 10800 s (at the refusal, then read after it), as FMPy records S3."""
    return pd.DataFrame(
        {
            "time": [9900.0, 10800.0, 10800.0],
            "E_cmp": [0.0, 0.0, 0.0],
            "E_tot": [0.0, 0.0, 0.0],
            "Q_ref_tank": [0.0, 0.0, 0.0],
            "cop_sys": [0.0, 0.0, 0.0],
            "T_tank_w": [64.17, 64.09, last_t_tank],
            "hp_is_on": [False, False, False],
            "converged": [True, True, True],
        }
    )


def test_input_signals_hold_each_step_on_the_scenarios_grid():
    """FMPy gets one row per communication point and every input, as the scenario defines them."""
    scenario = SCENARIOS["S2-3600"]
    signals = input_signals(scenario)
    assert signals.dtype.names == ("time", *INPUTS)
    assert signals["time"].tolist() == scenario.inputs["time"].tolist()
    for name in INPUTS:
        assert signals[name].tolist() == scenario.inputs[name].tolist()


@pytest.mark.parametrize("fmi", ["fmi2", "fmi3"])
def test_l3_reads_the_refusal_from_the_call_log(fmi):
    """L3 passes on the log of a whole run; a refusal at another time, or a run that did not end on it, fails."""
    s3 = SCENARIOS["S3"]
    assert l3_status(fmi, s3, ended=DISCARDED, calls=_run_log(fmi), table=_table()) == "pass"
    assert l3_status(fmi, s3, ended=DISCARDED, calls=_run_log(fmi, refused_at=10800.01), table=_table()) == "fail"
    assert l3_status(fmi, s3, ended=COMPLETED, calls=_run_log(fmi), table=_table()) == "fail"
    assert l3_status(fmi, s3, ended="error: fmi3DoStep failed", calls=_run_log(fmi), table=_table()) == "fail"
    assert l3_status(fmi, s3, ended=DISCARDED, calls=[], table=_table()) == "fail"
    assert l3_status(fmi, SCENARIOS["S1"], ended=COMPLETED, calls=[], table=None) == "n/a"


@pytest.mark.parametrize("fmi", ["fmi2", "fmi3"])
def test_l3_needs_every_step_up_to_the_refusal(fmi):
    """The refusal alone, a missing or garbled step, or a step of another size before it fails L3."""
    s3 = SCENARIOS["S3"]
    history = _history(fmi)
    for broken in (
        [],
        history[:5] + history[6:],
        [*history[:5], f"{fmi}DoStep(currentCommunicationPoint=4500.0, comm", *history[6:]],
        [line.replace("communicationStepSize=900.0", "communicationStepSize=1.0") for line in history],
        [line.replace("communicationStepSize=900.0", "communicationStepSize=nan") for line in history],
    ):
        assert l3_status(fmi, s3, ended=DISCARDED, calls=_run_log(fmi, broken), table=_table()) == "fail"
    assert l3_status(fmi, s3, ended=DISCARDED, calls=_run_log(fmi, refused_at=float("nan")), table=_table()) == "fail"


@pytest.mark.parametrize("fmi", ["fmi2", "fmi3"])
def test_l3_fails_when_the_refused_step_changed_an_output(fmi):
    """The outputs read after the refusal must equal those at it: a discarded step leaves the FMU as it was."""
    s3 = SCENARIOS["S3"]
    assert l3_status(fmi, s3, ended=DISCARDED, calls=_run_log(fmi), table=_table(last_t_tank=64.0)) == "fail"


@pytest.mark.parametrize("fmi", ["fmi2", "fmi3"])
def test_l3_needs_every_recorded_output(fmi):
    """A table without an output FMPy records cannot show the refused step left it unchanged."""
    s3 = SCENARIOS["S3"]
    assert l3_status(fmi, s3, ended=DISCARDED, calls=_run_log(fmi), table=_table().drop(columns="cop_sys")) == "fail"
    assert l3_status(fmi, s3, ended=DISCARDED, calls=_run_log(fmi), table=_table()[["time"]]) == "fail"


@pytest.mark.parametrize("fmi", ["fmi2", "fmi3"])
def test_l3_fails_when_a_step_follows_the_refusal_or_an_earlier_one_was_refused(fmi):
    """The refused step is the last one, and every step before it was accepted."""
    s3 = SCENARIOS["S3"]
    later = _STEP[fmi].format(t=11700.0, last=12600.0, status="OK")
    assert l3_status(fmi, s3, ended=DISCARDED, calls=[*_run_log(fmi), later], table=_table()) == "fail"
    history = _history(fmi)
    history[2] = history[2].replace("-> OK", "-> DISCARD")
    assert l3_status(fmi, s3, ended=DISCARDED, calls=_run_log(fmi, history), table=_table()) == "fail"


def test_l3_fmi2_needs_fmpy_to_see_the_run_terminated():
    """FMI 2.0 ends the run through ``fmi2Terminated`` = 1, which FMPy asks right after the discard."""
    s3 = SCENARIOS["S3"]
    not_terminated = [line.replace("kind=3, value=1", "kind=3, value=0") for line in _run_log("fmi2")]
    assert l3_status("fmi2", s3, ended=DISCARDED, calls=not_terminated, table=_table()) == "fail"
    assert l3_status("fmi2", s3, ended=DISCARDED, calls=_run_log("fmi2")[:-2], table=_table()) == "fail"


def test_l1_needs_the_run_to_reach_the_stop_time():
    """A run FMPy ended normally before the stop time (an FMU asking to terminate) fails L1."""
    s1 = SCENARIOS["S1"]
    whole = pd.DataFrame({"time": [0.0, s1.stop_s - s1.step_s, s1.stop_s]})
    assert l1_status(s1, ended=COMPLETED, table=whole, l3="n/a") == "pass"
    assert l1_status(s1, ended=COMPLETED, table=whole.iloc[:2], l3="n/a") == "fail"
    assert l1_status(s1, ended=COMPLETED, table=None, l3="n/a") == "fail"
    assert l1_status(s1, ended="error: fmi2DoStep failed", table=whole, l3="n/a") == "fail"
    s3 = SCENARIOS["S3"]
    assert l1_status(s3, ended=DISCARDED, table=_table(), l3="pass") == "pass"
    assert l1_status(s3, ended=DISCARDED, table=_table(), l3="fail") == "fail"


class _Instance:
    def __init__(self) -> None:
        self.freed = 0

    def freeInstance(self) -> None:  # noqa: N802 - FMPy's name
        self.freed += 1


class _Recorder:
    rows = [(10800.0,)]

    def sample(self, time: float, force: bool = False) -> None:
        raise RuntimeError("getter failed after the refusal")

    def result(self):
        import numpy as np

        return np.array([(10800.0,)], dtype=[("time", np.float64)])


def _fake_fmpy(monkeypatch, simulate_fmu, failure: str) -> tuple[_Instance, list[Path]]:
    import tempfile

    import fmpy
    import fmpy.model_description
    import fmpy.simulation

    made: list[Path] = []
    instance = _Instance()

    def extract(filename, unzipdir=None):
        if unzipdir is None:  # as FMPy does: the directory is made before the archive is opened
            unzipdir = tempfile.mkdtemp()
        if failure == "extract":
            raise OSError("the archive is damaged")
        made.append(Path(unzipdir))
        return unzipdir

    monkeypatch.setattr(fmpy, "extract", extract)
    monkeypatch.setattr(fmpy.model_description, "read_model_description", lambda path: object())
    monkeypatch.setattr(fmpy.simulation, "instantiate_fmu", lambda *args, **kwargs: instance)
    monkeypatch.setattr(fmpy, "simulate_fmu", simulate_fmu)
    return instance, made


@pytest.mark.parametrize("failure", ["extract", "load", "sample after the refusal"])
def test_simulate_releases_the_fmu_however_fmpy_fails(tmp_path, monkeypatch, failure):
    """An error from FMPy, or from recording after an FMI 3.0 refusal, frees the instance it made once, removes
    the extraction directory, and comes back as an error rather than an exception."""
    import tempfile

    from fmpy.fmi1 import FMICallException

    from .hosts.fmpy import run

    def simulate_fmu(filename, **kwargs):
        if failure == "load":
            raise RuntimeError("the FMU's library did not load")
        kwargs["step_finished"](10800.0, _Recorder())
        raise FMICallException("fmi3DoStep", 2)

    instance, made = _fake_fmpy(monkeypatch, simulate_fmu, failure)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    table, ended = run.simulate(tmp_path / "x.fmu", SCENARIOS["S3"], [])
    assert ended.startswith("error: ")
    assert instance.freed == (0 if failure == "extract" else 1)
    assert list(tmp_path.iterdir()) == []  # the extraction directory is gone, even when extraction failed


def _fake_fmu(tmp_path: Path, monkeypatch) -> Path:
    from .hosts.fmpy import run

    fmu = tmp_path / "TmhpAshpbSlave.fmu"
    fmu.write_bytes(b"not an archive")
    monkeypatch.setattr(run, "build_fmu_for", lambda fmi, dest: fmu)
    return fmu


def test_driver_blocks_when_fmpy_is_not_installed(tmp_path, monkeypatch):
    """Without FMPy in the environment the host never ran: blocked receipts, and the run fails."""
    from .hosts.fmpy import run

    _fake_fmu(tmp_path, monkeypatch)
    monkeypatch.setitem(sys.modules, "fmpy", None)
    out = tmp_path / "out"
    assert run.run_scenario("fmi2", SCENARIOS["S1"], out) == 1
    receipt = json.loads((out / f"receipt-fmpy-{run.os_tag()}-fmi2-S1.json").read_text())
    assert validate_receipt(receipt) == []
    assert receipt["levels"] == {"L0": "blocked", "L1": "blocked", "L2": "blocked", "L3": "blocked", "L4": "n/a"}
    assert "FMPy did not import" in receipt["blocked_reason"]


def test_driver_judges_a_faithful_run_and_removes_an_earlier_receipt(tmp_path, monkeypatch):
    """A run that reproduces the reference passes L0–L2, with ``failure_reason`` named as unrecorded."""
    import fmpy.validation

    from .hosts.fmpy import run
    from .scenarios import native_reference

    _fake_fmu(tmp_path, monkeypatch)
    monkeypatch.setattr(fmpy.validation, "validate_fmu", lambda filename: [])
    scenario = SCENARIOS["S2-3600"]
    reference = native_reference(scenario, "fmi2").drop(columns="failure_reason")
    monkeypatch.setattr(run, "simulate", lambda fmu, sc, calls: (reference, COMPLETED))
    out = tmp_path / "out"
    out.mkdir()
    stem = f"fmpy-{run.os_tag()}-fmi2-S2-3600"
    (out / f"receipt-{stem}.json").write_text('{"levels": {"L2": "fail"}}')
    assert run.run_scenario("fmi2", SCENARIOS["S2-3600"], out) == 0
    receipt = json.loads((out / f"receipt-{stem}.json").read_text())
    assert receipt["levels"]["L0"] == receipt["levels"]["L1"] == receipt["levels"]["L2"] == "pass"
    assert receipt["unrecorded_outputs"] == ["failure_reason"]
    assert receipt["host"]["name"] == "FMPy"


def test_driver_fails_l1_when_fmpy_stops_with_an_error(tmp_path, monkeypatch):
    """A run FMPy ended with an error before the stop time fails L1 and L2, even with the rows it recorded."""
    import fmpy.validation

    from .hosts.fmpy import run
    from .scenarios import native_reference

    _fake_fmu(tmp_path, monkeypatch)
    monkeypatch.setattr(fmpy.validation, "validate_fmu", lambda filename: [])
    partial = native_reference(SCENARIOS["S2-3600"], "fmi2").drop(columns="failure_reason").iloc[:3]
    monkeypatch.setattr(run, "simulate", lambda fmu, sc, calls: (partial, "error: fmi2DoStep failed with status 3"))
    out = tmp_path / "out"
    assert run.run_scenario("fmi2", SCENARIOS["S2-3600"], out) == 1
    receipt = json.loads((out / f"receipt-fmpy-{run.os_tag()}-fmi2-S2-3600.json").read_text())
    assert receipt["levels"]["L1"] == "fail"
    assert receipt["levels"]["L2"] == "fail"


# --- The driver's child process and its exit (#315) ----------------------------------------------------------

#: What a child does before it exits: the receipt of a passed run, then (``{last}``) its last line.
_CHILD = """
import json, os, pathlib, signal, sys, time
receipt = pathlib.Path(sys.argv[1])
print("FMPy 0.3.29 fmi2 S1: ended=completed L0=pass L1=pass L3=n/a")
receipt.write_text(json.dumps(dict(levels=dict(L0="pass", L1="pass", L2="pass"), notes=[])))
{last}
{end}
"""
_ANNOUNCE = 'print("FMPy scenario judged, exit code {code}", flush=True)'
_posix = pytest.mark.skipif(sys.platform == "win32", reason="a process ends by a signal on POSIX only")


def _supervised(tmp_path: Path, last: str, end: str, **kwargs) -> tuple[int, dict]:
    """``supervise`` on a stand-in child that ends as told: the driver's exit code and the receipt it leaves."""
    from .hosts.fmpy import run

    receipt = tmp_path / "receipt.json"
    code = _CHILD.format(last=last, end=end)
    result = run.supervise([sys.executable, "-u", "-c", code, str(receipt)], receipt, **kwargs)
    return result, json.loads(receipt.read_text())


@pytest.mark.parametrize("code", [0, 1])
def test_driver_returns_the_verdict_of_a_child_that_exits_cleanly(tmp_path, monkeypatch, code):
    monkeypatch.setenv("PYTHONIOENCODING", "utf-16-le")  # the driver sets the encoding it reads
    result, receipt = _supervised(tmp_path, _ANNOUNCE.format(code=code), f"sys.exit({code})")
    assert result == code
    assert receipt["notes"] == [] and receipt["levels"]["L1"] == "pass"


def test_driver_repeats_output_that_its_console_cannot_encode(monkeypatch):
    """A character outside the console's encoding must not stop the driver before it reads the verdict."""
    from .hosts.fmpy import run

    console = io.TextIOWrapper(io.BytesIO(), encoding="ascii")
    monkeypatch.setattr(sys, "stdout", console)
    run._repeat("heat 3 W/m\u00b2\n")
    assert console.buffer.getvalue().split() == [b"heat", b"3", b"W/m\\xb2"]


@_posix
@pytest.mark.parametrize("name", ["SIGSEGV", "SIGABRT"])
@pytest.mark.parametrize("code", [0, 1])
def test_driver_keeps_the_verdict_when_the_child_dies_at_exit(tmp_path, name, code):
    """SIGSEGV or SIGABRT after the last line is the known exit crash: the verdict stands, pass or fail."""
    result, receipt = _supervised(tmp_path, _ANNOUNCE.format(code=code), f"os.kill(os.getpid(), signal.{name})")
    assert result == code
    assert receipt["levels"]["L1"] == "pass"
    assert len(receipt["notes"]) == 1 and name in receipt["notes"][0] and "issues/315" in receipt["notes"][0]


@pytest.mark.parametrize(
    ("last", "end"),
    [
        pytest.param("", "os.kill(os.getpid(), signal.SIGABRT)", marks=_posix, id="crash-before-the-last-line"),
        pytest.param(
            _ANNOUNCE.format(code=0) + "; print('more')",
            "os.kill(os.getpid(), signal.SIGABRT)",
            marks=_posix,
            id="last-line-not-last",
        ),
        pytest.param(_ANNOUNCE.format(code=0), "os.kill(os.getpid(), signal.SIGKILL)", marks=_posix, id="sigkill"),
        pytest.param(_ANNOUNCE.format(code=0), "os.kill(os.getpid(), signal.SIGTERM)", marks=_posix, id="sigterm"),
        pytest.param(_ANNOUNCE.format(code=0), "sys.exit(3)", id="another-exit-code"),
        pytest.param(_ANNOUNCE.format(code=0), "sys.exit(1)", id="exit-1-after-announcing-0"),
        pytest.param("", "sys.exit(0)", id="exit-0-without-a-verdict"),
    ],
)
def test_driver_fails_any_other_end_of_the_child(tmp_path, last, end):
    """Only the exit crash is excused; otherwise the run fails and its receipt does not claim a clean L1."""
    result, receipt = _supervised(tmp_path, last, end)
    assert result == 1
    assert receipt["levels"]["L1"] == "fail"
    assert len(receipt["notes"]) == 1 and "issues/315" not in receipt["notes"][0]


def test_driver_fails_a_child_that_does_not_exit(tmp_path):
    result, receipt = _supervised(tmp_path, _ANNOUNCE.format(code=0), "time.sleep(60)", timeout=3)
    assert result == 1
    assert receipt["levels"]["L1"] == "fail" and "did not exit within 3 s" in receipt["notes"][0]


def test_driver_does_not_judge_an_earlier_receipt(tmp_path):
    """A child that dies before writing its receipt leaves none, also when an earlier run had left one."""
    from .hosts.fmpy import run

    receipt = tmp_path / "receipt.json"
    receipt.write_text('{"levels": {"L1": "pass"}, "notes": []}')
    assert run.supervise([sys.executable, "-c", "import sys; sys.exit(1)"], receipt) == 1
    assert not receipt.exists()


def test_driver_runs_the_scenario_in_a_child_and_reads_its_last_line(tmp_path, monkeypatch, capsys):
    """``main`` starts itself with ``--child``; the child prints the line :func:`supervise` waits for."""
    from .hosts.fmpy import run

    started = {}

    def supervise(command, receipt):
        started.update(command=command, receipt=receipt)
        return 0

    monkeypatch.setattr(run, "supervise", supervise)
    arguments = ["--fmi", "fmi3", "--scenario", "S3", "--out", str(tmp_path)]
    assert run.main(arguments) == 0
    assert started["command"][:4] == [sys.executable, "-u", "-m", "tests.compat.hosts.fmpy.run"]
    assert started["receipt"] == tmp_path.resolve() / f"receipt-fmpy-{run.os_tag()}-fmi3-S3.json"
    monkeypatch.setattr(run, "run_scenario", lambda fmi, scenario, out: 1)
    assert run.main(started["command"][4:]) == 1
    output = capsys.readouterr().out
    assert run.finished_code(output) == 1
    assert run.finished_code("") is None and run.finished_code(output + "Traceback\n") is None
    if sys.platform != "win32":
        assert run.exit_crash_note(output, -signal.SIGABRT) is not None
