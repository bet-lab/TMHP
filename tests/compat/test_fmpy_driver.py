"""The FMPy host driver: the inputs it hands FMPy and how it reads a refused step from FMPy's call log."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from .hosts.fmpy.run import COMPLETED, DISCARDED, input_signals, l3_status
from .receipt import validate_receipt
from .scenarios import INPUTS, SCENARIOS

#: FMPy 0.3.29 call-log lines around the refusal of S3, from a run on Linux (FMI 2.0 and FMI 3.0).
FMI2_TAIL = """\
fmi2DoStep(c=0xc4340c0, currentCommunicationPoint=9900.0, communicationStepSize=900.0, noSetFMUStatePriorToCurrentPoint=1) -> OK
fmi2DoStep(c=0xc4340c0, currentCommunicationPoint=10800.0, communicationStepSize=900.0, noSetFMUStatePriorToCurrentPoint=1) -> DISCARD
fmi2GetBooleanStatus(c=0xc4340c0, kind=3, value=1) -> OK
fmi2GetRealStatus(c=0xc4340c0, kind=2, value=10800.0) -> OK
""".splitlines()
FMI3_TAIL = [
    "fmi3DoStep(instance=0x40b830f0, currentCommunicationPoint=9900.0, communicationStepSize=900.0, "
    "noSetFMUStatePriorToCurrentPoint=True, eventHandlingNeeded=False, terminateSimulation=False, earlyReturn=False, "
    "lastSuccessfulTime=10800.0) -> OK",
    "fmi3DoStep(instance=0x40b830f0, currentCommunicationPoint=10800.0, communicationStepSize=900.0, "
    "noSetFMUStatePriorToCurrentPoint=True, eventHandlingNeeded=False, terminateSimulation=False, earlyReturn=False, "
    "lastSuccessfulTime=10800.0) -> DISCARD",
]


def _table(last_t_tank: float = 64.09) -> pd.DataFrame:
    """Rows at 9900 s and twice at 10800 s (at the refusal, then read after it), as FMPy records S3."""
    return pd.DataFrame(
        {
            "time": [9900.0, 10800.0, 10800.0],
            "E_cmp": [0.0, 0.0, 0.0],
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


@pytest.mark.parametrize(("fmi", "tail"), [("fmi2", FMI2_TAIL), ("fmi3", FMI3_TAIL)])
def test_l3_reads_the_refusal_from_the_call_log(fmi, tail):
    """L3 passes on the logs of a real run; a refusal at another time, or a run that did not end on it, fails."""
    s3 = SCENARIOS["S3"]
    assert l3_status(fmi, s3, ended=DISCARDED, calls=tail, table=_table()) == "pass"
    moved = [
        line.replace("10800.0) -> DISCARD", "10800.01) -> DISCARD").replace("=10800.0, comm", "=10800.01, comm")
        for line in tail
    ]
    assert l3_status(fmi, s3, ended=DISCARDED, calls=moved, table=_table()) == "fail"
    assert l3_status(fmi, s3, ended=COMPLETED, calls=tail, table=_table()) == "fail"
    assert l3_status(fmi, s3, ended="error: fmi3DoStep failed", calls=tail, table=_table()) == "fail"
    assert l3_status(fmi, s3, ended=DISCARDED, calls=[], table=_table()) == "fail"
    assert l3_status(fmi, SCENARIOS["S1"], ended=COMPLETED, calls=[], table=None) == "n/a"


@pytest.mark.parametrize(("fmi", "tail"), [("fmi2", FMI2_TAIL), ("fmi3", FMI3_TAIL)])
def test_l3_fails_when_the_refused_step_changed_an_output(fmi, tail):
    """The outputs read after the refusal must equal those at it: a discarded step leaves the FMU as it was."""
    assert l3_status(fmi, SCENARIOS["S3"], ended=DISCARDED, calls=tail, table=_table(last_t_tank=64.0)) == "fail"


@pytest.mark.parametrize(("fmi", "tail"), [("fmi2", FMI2_TAIL), ("fmi3", FMI3_TAIL)])
def test_l3_fails_when_a_step_follows_the_refusal_or_an_earlier_one_was_refused(fmi, tail):
    """The refused step is the last one, and every step before it was accepted."""
    s3 = SCENARIOS["S3"]
    later = (
        tail[-1].replace("10800.0, comm", "11700.0, comm").replace("-> DISCARD", "-> OK")
        if fmi == "fmi3"
        else (tail[1].replace("10800.0, comm", "11700.0, comm").replace("-> DISCARD", "-> OK"))
    )
    assert l3_status(fmi, s3, ended=DISCARDED, calls=[*tail, later], table=_table()) == "fail"
    refused_early = [tail[0].replace("-> OK", "-> DISCARD"), *tail[1:]]
    assert l3_status(fmi, s3, ended=DISCARDED, calls=refused_early, table=_table()) == "fail"


def test_l3_fmi2_needs_fmpy_to_see_the_run_terminated():
    """FMI 2.0 ends the run through ``fmi2Terminated`` = 1, which FMPy asks right after the discard."""
    s3 = SCENARIOS["S3"]
    not_terminated = [line.replace("kind=3, value=1", "kind=3, value=0") for line in FMI2_TAIL]
    assert l3_status("fmi2", s3, ended=DISCARDED, calls=not_terminated, table=_table()) == "fail"
    assert l3_status("fmi2", s3, ended=DISCARDED, calls=FMI2_TAIL[:2], table=_table()) == "fail"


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
    assert run.main(["--fmi", "fmi2", "--scenario", "S1", "--out", str(out)]) == 1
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
    assert run.main(["--fmi", "fmi2", "--scenario", "S2-3600", "--out", str(out)]) == 0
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
    assert run.main(["--fmi", "fmi2", "--scenario", "S2-3600", "--out", str(out)]) == 1
    receipt = json.loads((out / f"receipt-fmpy-{run.os_tag()}-fmi2-S2-3600.json").read_text())
    assert receipt["levels"]["L1"] == "fail"
    assert receipt["levels"]["L2"] == "fail"
