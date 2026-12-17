"""The fmusim host driver: the command line it builds and how it reads a refused step from fmusim's log."""

from __future__ import annotations

from pathlib import Path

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
    for setting in ("ref=R32", "hp_capacity=15000", "T_tank_w_init=55", "T_sur=20"):
        assert f"--start-value {setting}" in joined
    assert "--log-fmi-calls" in command
    assert "--logging-on" not in command  # fmusim 0.18.0 crashes on an FMI 2 log message (spike P1)
    assert command[-1] == "TmhpAshpbSlave.fmu"


def test_l3_reads_refusal_from_fmi_call_log():
    """L3 passes when the refused step is the scenario's and the importer ended the run as FMI prescribes."""
    s3 = SCENARIOS["S3"]
    at_s3 = {k: v.replace("1800.0", "10800.0") for k, v in {"fmi2": FMI2_REFUSED, "fmi3": FMI3_REFUSED}.items()}
    assert l3_status("fmi2", s3, returncode=0, fmi_log=at_s3["fmi2"]) == "pass"
    assert l3_status("fmi3", s3, returncode=1, fmi_log=at_s3["fmi3"]) == "pass"
    assert l3_status("fmi2", s3, returncode=0, fmi_log=FMI2_REFUSED) == "fail"  # refused at the wrong time
    assert l3_status("fmi2", s3, returncode=0, fmi_log="") == "fail"  # never refused
    assert l3_status("fmi2", s3, returncode=-11, fmi_log=at_s3["fmi2"]) == "fail"  # host crashed
    assert l3_status("fmi2", SCENARIOS["S1"], returncode=0, fmi_log="") == "n/a"
