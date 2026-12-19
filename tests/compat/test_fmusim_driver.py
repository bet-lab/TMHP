"""The fmusim host driver: the command line it builds and how it reads a refused step from fmusim's log."""

from __future__ import annotations

from pathlib import Path

import pytest

from .hosts.fmusim.run import fmusim_command, l3_status
from .scenarios import SCENARIOS

#: fmusim 0.18.0 lines for a refused step at 1800 s, from the P1 spike (run 50004750407).
FMI2_REFUSED = """\
[FMI] fmi2DoStep(currentCommunicationPoint=1800.0, communicationStepSize=900.0, noSetFMUStatePriorToCurrentPoint=0) -> fmi2Discard
[FMI] fmi2GetRealStatus(s=fmi2LastSuccessfulTime, value=1800.0) -> fmi2OK
[FMI] fmi2GetBooleanStatus(s=fmi2Terminated, value=1) -> fmi2OK
"""
FMI3_REFUSED = (
    "[FMI] fmi3DoStep(currentCommunicationPoint=1800.0, communicationStepSize=900.0, "
    "noSetFMUStatePriorToCurrentPoint=true, eventHandlingNeeded=false, terminateSimulation=false, "
    "earlyReturn=false, lastSuccessfulTime=1800.0) -> fmi3Discard\n"
)


def test_fmusim_command_uses_scenario_grid():
    """fmusim runs co-simulation on the scenario's grid with every parameter set explicitly, and no FMU logging."""
    command = fmusim_command(
        Path("fmusim"), Path("TmhpAshpbSlave.fmu"), SCENARIOS["S1"], Path("in.csv"), Path("out/S1.csv")
    )
    joined = " ".join(command)
    assert command[:2] == ["fmusim", "simulate"]
    assert "--interface-type cs" in joined
    assert "--start-time 0 " in joined
    assert "--stop-time 172800 " in joined
    assert "--output-interval 900 " in joined
    for setting in ("ref=R1234yf", "hp_capacity=12000", "T_tank_w_init=50", "T_sur=15"):
        assert f"--start-value {setting}" in joined
    assert "--log-fmi-calls" in command
    assert "--logging-on" not in command  # fmusim 0.18.0 crashes on an FMI 2 log message (spike P1)
    assert command[-1] == "TmhpAshpbSlave.fmu"


def _at(log: str, time: str) -> str:
    return log.replace("1800.0", time)


REFUSED = {"fmi2": FMI2_REFUSED, "fmi3": FMI3_REFUSED}


def _history(fmi: str, until: float = 10800.0) -> list[str]:
    """fmusim's lines for the accepted S3 steps at 0, 900, … before ``until``."""
    accepted = REFUSED[fmi].splitlines()[0].replace(f"{fmi}Discard", f"{fmi}OK")
    return [_at(accepted, repr(k * 900.0)) for k in range(round(until / 900.0))]


def _run_log(fmi: str, refused_at: str = "10800.0", history: list[str] | None = None) -> str:
    """A whole S3 call log: the accepted steps, then the refusal at ``refused_at`` and what follows it."""
    lines = _history(fmi) if history is None else history
    return "\n".join(lines) + "\n" + _at(REFUSED[fmi], refused_at)


def test_l3_reads_refusal_from_fmi_call_log():
    """L3 passes when the refused step is the scenario's and the importer ended the run as FMI prescribes."""
    s3 = SCENARIOS["S3"]
    assert l3_status("fmi2", s3, returncode=0, fmi_log=_run_log("fmi2")) == "pass"
    assert l3_status("fmi3", s3, returncode=1, fmi_log=_run_log("fmi3")) == "pass"
    assert l3_status("fmi2", s3, returncode=0, fmi_log=FMI2_REFUSED) == "fail"  # refused at the wrong time
    assert l3_status("fmi2", s3, returncode=0, fmi_log="") == "fail"  # never refused
    assert l3_status("fmi2", s3, returncode=-11, fmi_log=_run_log("fmi2")) == "fail"  # host crashed
    assert l3_status("fmi2", SCENARIOS["S1"], returncode=0, fmi_log="") == "n/a"


@pytest.mark.parametrize("fmi", ["fmi2", "fmi3"])
def test_l3_needs_every_step_up_to_the_refusal(fmi):
    """The refusal alone, a missing or garbled step, or a step of another size before it fails L3."""
    s3 = SCENARIOS["S3"]
    returncode = {"fmi2": 0, "fmi3": 1}[fmi]
    assert l3_status(fmi, s3, returncode=returncode, fmi_log=_at(REFUSED[fmi], "10800.0")) == "fail"
    history = _history(fmi)
    assert l3_status(fmi, s3, returncode=returncode, fmi_log=_run_log(fmi, history=history[:5] + history[6:])) == "fail"
    garbled = [*history[:5], f"[FMI] {fmi}DoStep(currentCommunicationPoint=4500.0, comm", *history[6:]]
    assert l3_status(fmi, s3, returncode=returncode, fmi_log=_run_log(fmi, history=garbled)) == "fail"
    for size in ("1.0", "nan"):
        resized = [line.replace("communicationStepSize=900.0", f"communicationStepSize={size}") for line in history]
        assert l3_status(fmi, s3, returncode=returncode, fmi_log=_run_log(fmi, history=resized)) == "fail"
    assert l3_status(fmi, s3, returncode=returncode, fmi_log=_run_log(fmi, refused_at="nan")) == "fail"


def test_l3_reads_the_communication_point_as_a_number():
    """A refusal at 10800.01 s is not the scenario's refusal at 10800 s, though its text starts the same."""
    s3 = SCENARIOS["S3"]
    assert l3_status("fmi2", s3, returncode=0, fmi_log=_run_log("fmi2", "10800.01")) == "fail"
    assert l3_status("fmi3", s3, returncode=1, fmi_log=_run_log("fmi3", "10800.01")) == "fail"
    assert l3_status("fmi2", s3, returncode=0, fmi_log=_run_log("fmi2", "1.08e4")) == "pass"


def test_l3_fmi2_needs_a_successful_terminated_query_after_the_discard():
    """FMI 2 ends the run by asking ``fmi2Terminated`` after the discard and getting 1 with ``fmi2OK``."""
    s3 = SCENARIOS["S3"]
    history = _history("fmi2")
    discard, last_time, terminated = _at(FMI2_REFUSED, "10800.0").splitlines()

    def log(*lines: str) -> str:
        return "\n".join([*history, *lines])

    assert l3_status("fmi2", s3, returncode=0, fmi_log=log(discard, last_time, terminated)) == "pass"
    assert l3_status("fmi2", s3, returncode=0, fmi_log=log(terminated, discard, last_time)) == "fail"
    errored = terminated.replace("-> fmi2OK", "-> fmi2Error")
    assert l3_status("fmi2", s3, returncode=0, fmi_log=log(discard, last_time, errored)) == "fail"
    not_terminated = terminated.replace("value=1", "value=0")
    assert l3_status("fmi2", s3, returncode=0, fmi_log=log(discard, last_time, not_terminated)) == "fail"


def test_l3_fails_when_the_importer_steps_past_the_refusal():
    """The refused step is the last one: an importer that keeps stepping has not honoured the refusal."""
    s3 = SCENARIOS["S3"]
    later_fmi2 = _at(FMI2_REFUSED, "11700.0").splitlines()[0].replace("fmi2Discard", "fmi2OK")
    later_fmi3 = _at(FMI3_REFUSED, "11700.0").replace("fmi3Discard", "fmi3OK")
    assert l3_status("fmi2", s3, returncode=0, fmi_log=_run_log("fmi2") + later_fmi2) == "fail"
    assert l3_status("fmi3", s3, returncode=1, fmi_log=_run_log("fmi3") + later_fmi3) == "fail"


def test_l3_fails_when_an_earlier_step_was_refused():
    """A discard before the scenario's refusal time means the FMU refused a step it should have taken."""
    s3 = SCENARIOS["S3"]
    history = _history("fmi3")
    history[2] = history[2].replace("fmi3OK", "fmi3Discard")  # the step at 1800 s
    assert l3_status("fmi3", s3, returncode=1, fmi_log=_run_log("fmi3", history=history)) == "fail"


def test_driver_ignores_a_call_log_left_by_an_earlier_run(tmp_path, monkeypatch):
    """A stale call log and receipt in ``--out`` are removed before fmusim runs, so they cannot pass L3."""
    import json

    from .hosts.fmusim import run

    out = tmp_path / "out"
    out.mkdir()
    stem = f"fmusim-{run.os_tag()}-fmi3-S3"
    output = out / f"{stem}.csv"
    run.fmi_log_path(output).write_text(_run_log("fmi3"))  # a log that passes L3
    (out / f"receipt-{stem}.json").write_text("{}")
    fmu = tmp_path / "TmhpAshpbFmi3Slave.fmu"
    fmu.write_bytes(b"")

    def fake_run(command, env=None, timeout=None):
        import subprocess

        if command[1] == "simulate":  # writes outputs, exits 1 for a reason of its own, writes no call log
            Path(command[command.index("--output-file") + 1]).write_text("time,E_cmp\n0,0\n")
            return subprocess.CompletedProcess(command, 1, "", "unrelated failure")
        return subprocess.CompletedProcess(command, 0, "fmusim 0.18.0\n", "")

    monkeypatch.setattr(run, "build_fmu_for", lambda fmi, dest: fmu)
    monkeypatch.setattr(run, "_run", fake_run)
    code = run.main(["--fmusim", str(tmp_path / "fmusim"), "--fmi", "fmi3", "--scenario", "S3", "--out", str(out)])
    receipt = json.loads((out / f"receipt-{stem}.json").read_text())
    assert receipt["levels"]["L3"] == "fail"
    assert code == 1


def test_l3_fails_when_a_step_at_or_after_the_refusal_time_was_accepted():
    """Steps before the refusal advance strictly and end before it; an accepted step there is not a refusal."""
    s3 = SCENARIOS["S3"]
    for accepted_at in ("10800.0", "11700.0"):
        ok2 = _at(FMI2_REFUSED, accepted_at).splitlines()[0].replace("fmi2Discard", "fmi2OK")
        ok3 = _at(FMI3_REFUSED, accepted_at).replace("fmi3Discard", "fmi3OK").rstrip("\n")
        assert l3_status("fmi2", s3, returncode=0, fmi_log=_run_log("fmi2", history=[*_history("fmi2"), ok2])) == "fail"
        assert l3_status("fmi3", s3, returncode=1, fmi_log=_run_log("fmi3", history=[*_history("fmi3"), ok3])) == "fail"
    history = _history("fmi3")
    history[-2], history[-1] = history[-1], history[-2]  # 9900 s before 9000 s
    assert l3_status("fmi3", s3, returncode=1, fmi_log=_run_log("fmi3", history=history)) == "fail"


def test_driver_removes_an_earlier_receipt_before_anything_can_fail(tmp_path, monkeypatch):
    """A build that fails leaves no receipt from an earlier run to be summarized as this run's."""
    import pytest

    from .hosts.fmusim import run

    out = tmp_path / "out"
    out.mkdir()
    stem = f"fmusim-{run.os_tag()}-fmi2-S1"
    earlier = out / f"receipt-{stem}.json"
    earlier.write_text('{"levels": {"L2": "pass"}}')

    def broken_build(fmi, dest):
        raise RuntimeError("build failed")

    monkeypatch.setattr(run, "build_fmu_for", broken_build)
    with pytest.raises(RuntimeError):
        run.main(["--fmusim", str(tmp_path / "fmusim"), "--fmi", "fmi2", "--scenario", "S1", "--out", str(out)])
    assert not earlier.exists()


def test_driver_deletes_the_earlier_receipt_first(tmp_path, monkeypatch):
    """If deleting an earlier output fails (a file held open on Windows), the earlier receipt is gone already."""
    import pytest

    from .hosts.fmusim import run

    out = tmp_path / "out"
    out.mkdir()
    stem = f"fmusim-{run.os_tag()}-fmi2-S1"
    earlier = out / f"receipt-{stem}.json"
    earlier.write_text('{"levels": {"L2": "pass"}}')
    (out / f"{stem}.csv").write_text("time\n0\n")
    real_unlink = Path.unlink

    def held_open(self, missing_ok=False):
        if self.suffix == ".csv":
            raise PermissionError(f"{self} is open in another process")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", held_open)
    with pytest.raises(PermissionError):
        run.main(["--fmusim", str(tmp_path / "fmusim"), "--fmi", "fmi2", "--scenario", "S1", "--out", str(out)])
    assert not earlier.exists()


def _blocked_receipt(out: Path, stem: str) -> dict:
    import json

    from .receipt import validate_receipt

    receipt: dict = json.loads((out / f"receipt-{stem}.json").read_text())
    assert validate_receipt(receipt) == []
    assert receipt["levels"] == {"L0": "blocked", "L1": "blocked", "L2": "blocked", "L3": "blocked", "L4": "n/a"}
    return receipt


def test_driver_blocks_when_fmusim_is_missing(tmp_path, monkeypatch):
    """A download that failed leaves no fmusim: the receipts say ``blocked`` with the setup log's end, and the run fails."""
    from .hosts.fmusim import run

    out = tmp_path / "out"
    fmu = tmp_path / "TmhpAshpbSlave.fmu"
    fmu.write_bytes(b"")
    monkeypatch.setattr(run, "build_fmu_for", lambda fmi, dest: fmu)
    setup = tmp_path / "fetch.log"
    setup.write_text("curl: (22) The requested URL returned error: 404\n")
    missing = tmp_path / "never-fetched" / "fmusim"
    args = ["--fmusim", str(missing), "--fmi", "fmi2", "--scenario", "S1", "--out", str(out), "--setup-log", str(setup)]
    assert run.main(args) == 1
    receipt = _blocked_receipt(out, f"fmusim-{run.os_tag()}-fmi2-S1")
    assert "fmusim did not start" in receipt["blocked_reason"]
    assert "returned error: 404" in receipt["blocked_reason"]
    assert receipt["host"]["version"] == "unknown"


@pytest.mark.parametrize(("stdout", "returncode"), [("", 0), ("\n  \n", 0), ("fmusim 0.18.0\n", 1)])
def test_driver_blocks_when_fmusim_prints_no_version(tmp_path, monkeypatch, stdout, returncode):
    """``fmusim --version`` that prints nothing or fails is a host that did not run, not an ``IndexError``."""
    import subprocess

    from .hosts.fmusim import run

    out = tmp_path / "out"
    fmu = tmp_path / "TmhpAshpbSlave.fmu"
    fmu.write_bytes(b"")

    def fake_run(command, env=None, timeout=None):
        assert command[1] == "--version", "nothing but the version query may run on a host that did not start"
        return subprocess.CompletedProcess(command, returncode, stdout, "error while loading shared libraries")

    monkeypatch.setattr(run, "build_fmu_for", lambda fmi, dest: fmu)
    monkeypatch.setattr(run, "_run", fake_run)
    args = ["--fmusim", str(tmp_path / "fmusim"), "--fmi", "fmi3", "--scenario", "S3", "--out", str(out)]
    assert run.main(args) == 1
    receipt = _blocked_receipt(out, f"fmusim-{run.os_tag()}-fmi3-S3")
    assert f"exit code {returncode}" in receipt["blocked_reason"]
    assert "error while loading shared libraries" in receipt["blocked_reason"]


def test_fmusim_version_is_the_last_word_of_a_clean_answer():
    """The version is the last word ``fmusim --version`` prints, and only when it exits 0."""
    import subprocess

    from .hosts.fmusim.run import fmusim_version

    assert fmusim_version(subprocess.CompletedProcess([], 0, "fmusim 0.18.0\n", "")) == "0.18.0"
    assert fmusim_version(subprocess.CompletedProcess([], 0, "", "")) is None
    assert fmusim_version(subprocess.CompletedProcess([], 2, "fmusim 0.18.0\n", "")) is None


def test_driver_blocks_when_fmusim_hangs_on_its_version(tmp_path, monkeypatch):
    """A ``--version`` that never answers is bounded and gives a blocked receipt, not a job killed at its limit."""
    import subprocess

    from .hosts.fmusim import run

    out = tmp_path / "out"
    fmu = tmp_path / "TmhpAshpbSlave.fmu"
    fmu.write_bytes(b"")

    def hung(command, env=None, timeout=None):
        assert command[1] == "--version"
        assert timeout is not None and timeout <= 600, "the version query must not wait as long as a run"
        raise subprocess.TimeoutExpired(command, timeout, output=None, stderr=b"waiting for a licence")

    monkeypatch.setattr(run, "build_fmu_for", lambda fmi, dest: fmu)
    monkeypatch.setattr(run, "_run", hung)
    args = ["--fmusim", str(tmp_path / "fmusim"), "--fmi", "fmi2", "--scenario", "S1", "--out", str(out)]
    assert run.main(args) == 1
    reason = _blocked_receipt(out, f"fmusim-{run.os_tag()}-fmi2-S1")["blocked_reason"]
    assert "did not answer within" in reason
    assert "waiting for a licence" in reason
