"""Classify complete, version-specific evidence only, preserving the driver's failures."""

import json

import pandas as pd
import pytest

from .ci import check
from .compare import Verdict
from .receipt import build_receipt, default_run
from .scenarios import OUTPUTS_EXACT, OUTPUTS_REAL, SCENARIOS
from .test_openmodelica_driver import FMI3_REFUSED
from .test_simulink_driver import _discard_log, _status


@pytest.fixture
def evidence(tmp_path):
    """Write matching receipts and raw results, including cooling after the refused step."""
    artifact = tmp_path / "fmu" / "TmhpAshpbFmi3Slave.fmu"
    artifact.parent.mkdir()
    artifact.write_bytes(b"archive")

    def write(host, scenario):
        """Return the receipt path and contents for one known host limitation."""
        oms = host == "OMSimulator"
        record = build_receipt(
            host={
                "name": host,
                "version": "2.1.3~9-ge3a3aeb4-linux-notlm-debug" if oms else _status()["release"],
                "os": "linux",
                "arch": "x86_64",
            },
            path="fmi3-cs",
            scenario=scenario,
            levels=dict.fromkeys(["L0", "L1", "L2", "L3"], "blocked")
            if oms
            else {"L0": "pass", "L1": "pass", "L2": "pass", "L3": "fail"},
            run=default_run(),
            artifact=artifact,
            fmi_version="3.0",
            blocked_reason="OMSimulator refused the archive: error:   [NewComponent] upported FMI version:"
            if oms
            else None,
            verdict=None if oms else Verdict(True, (), dict.fromkeys(OUTPUTS_REAL, (0.0, 0.0))),
        )
        record["python_runtime"] = "3.12.16"
        record["tmhp"]["commit"] = "current"
        stem = f"{host.lower()}-fmi3-{scenario}"
        if oms:
            console = FMI3_REFUSED.replace("simulate.lua", f"{stem}.lua").replace(",Tmhp", ",fmu/Tmhp")
            header = "$ returncode 1\ntmhp-compat newModel status 0\ninfo:    2 errors\n"
            (tmp_path / f"{stem}.console.txt").write_text(header + console)
        else:
            (tmp_path / f"{stem}.log").write_text(_discard_log("fmi3"))
            (tmp_path / f"{stem}.status.json").write_text(json.dumps(_status()))
            table = pd.DataFrame({"time": range(0, 21601, 900), **dict.fromkeys((*OUTPUTS_REAL, *OUTPUTS_EXACT), 1)})
            table["failure_reason"] = "none"
            table["T_tank_w"] = 50.0
            table.loc[table.time > 11700, "T_tank_w"] = 49.9
            table.loc[table.time > 11700, "hp_is_on"] = 0
            table.to_csv(tmp_path / f"{stem}.csv", index=False)
        path = tmp_path / f"receipt-{stem}.json"
        path.write_text(json.dumps(record))
        return path, record

    return write


@pytest.mark.parametrize(
    "diagnostic",
    [
        "Log from FMU: [category:logStatusError, status:fmi3Error] doStep at t = 12600.0 s failed",
        "Log from FMU: [category:logStatusFatal, status:fmi3Fatal] simulation aborted",
        "ERROR: unexpected host failure",
        "fatal: simulation aborted",
    ],
)
@pytest.mark.parametrize("host", ["Simulink", "OMSimulator"])
def test_additional_diagnostics_fail_even_with_the_expected_refusal(tmp_path, evidence, host, diagnostic):
    """A second failure anywhere in either host's log invalidates the exception."""
    scenarios = list(SCENARIOS) if host == "OMSimulator" else ["S3"]
    for scenario in scenarios:
        evidence(host, scenario)
    log = tmp_path / ("omsimulator-fmi3-S3.console.txt" if host == "OMSimulator" else "simulink-fmi3-S3.log")
    log.write_text(log.read_text() + diagnostic + "\n")
    with pytest.raises(ValueError, match="unexpected"):
        check(tmp_path, host, [f"{s}:1" for s in scenarios], "current")


@pytest.mark.parametrize(
    ("original", "changed"),
    [
        ("2 errors", "3 errors"),
        ("newModel status 0", "newModel status 3"),
        (".lua:9:", ".lua:9: fatal:"),
    ],
)
def test_oms_rejects_contradictory_refusal_evidence(tmp_path, evidence, original, changed):
    """The two known errors cannot excuse a failed setup call or another reported failure."""
    for scenario in SCENARIOS:
        evidence("OMSimulator", scenario)
    log = tmp_path / "omsimulator-fmi3-S1.console.txt"
    log.write_text(log.read_text().replace(original, changed))
    with pytest.raises(ValueError, match="unexpected"):
        check(tmp_path, "OMSimulator", [f"{s}:1" for s in SCENARIOS], "current")


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("T_tank_w", "inf"),
        ("Q_ref_tank", "-inf"),
        ("E_tot", "NaN"),
        ("cop_sys", ""),
        ("E_cmp", "broken"),
        ("hp_is_on", "2"),
        ("converged", "0"),
        ("converged", "unknown"),
        ("failure_reason", "solver failed"),
        ("failure_reason", ""),
    ],
)
@pytest.mark.parametrize("time", [0, 12600, 21600])
def test_simulink_rejects_invalid_outputs_through_stop_time(tmp_path, evidence, column, value, time):
    """L2 ends at refusal, but invalid values on either side must still fail CI."""
    evidence("Simulink", "S3")
    csv = tmp_path / "simulink-fmi3-S3.csv"
    table = pd.read_csv(csv, dtype=str, keep_default_na=False)
    table.loc[table.time == str(time), column] = value
    table.to_csv(csv, index=False)
    with pytest.raises(ValueError, match="unexpected"):
        check(tmp_path, "Simulink", ["S3:1"], "current")


def test_oms_requires_all_four_refusals(tmp_path, evidence):
    statuses = [f"{s}:1" for s in SCENARIOS]
    for scenario in SCENARIOS:
        path, record = evidence("OMSimulator", scenario)
    assert "unsupported" in check(tmp_path, "OMSimulator", statuses, "current")
    with pytest.raises(ValueError, match="recovery"):
        check(tmp_path, "OMSimulator", ["S1:0", *statuses[1:]], "current")
    record["blocked_reason"] = "setup failed"
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="unexpected"):
        check(tmp_path, "OMSimulator", statuses, "current")
    path.rename(path.with_suffix(".missing"))
    with pytest.raises(ValueError, match="incomplete"):
        check(tmp_path, "OMSimulator", statuses, "current")


def test_simulink_rejects_unrelated_failures_and_recovery(tmp_path, evidence):
    path, record = evidence("Simulink", "S3")
    assert "ran on" in check(tmp_path, "Simulink", ["S3:1"], "current")
    for status in ["S3:0", "S3:139", "S1:1"]:
        with pytest.raises(ValueError):
            check(tmp_path, "Simulink", [status], "current")
    for field, value in [
        ("levels", {**record["levels"], "L2": "fail"}),
        ("levels", {**record["levels"], "L3": "pass"}),
        ("path", "fmi2-cs"),
        ("host", {**record["host"], "version": "R2026b Update 4"}),
        ("verdict", None),
        ("max_error", {}),
        ("scenario", "S1"),
        ("tmhp", {"commit": "stale"}),
    ]:
        path.write_text(json.dumps({**record, field: value}))
        with pytest.raises(ValueError, match="unexpected"):
            check(tmp_path, "Simulink", ["S3:1"], "current")


@pytest.mark.parametrize("change", ["no refusal", "outputs changed", "truncated"])
def test_l3_failure_alone_does_not_identify_the_simulink_limitation(tmp_path, evidence, change):
    evidence("Simulink", "S3")
    csv = tmp_path / "simulink-fmi3-S3.csv"
    table = pd.read_csv(csv)
    if change == "no refusal":
        (tmp_path / "simulink-fmi3-S3.log").write_text("")
    elif change == "outputs changed":
        table.loc[table.time == 11700, "E_tot"] = 2
    else:
        table = table.iloc[:-1]
    table.to_csv(csv, index=False)
    with pytest.raises(ValueError, match="unexpected"):
        check(tmp_path, "Simulink", ["S3:1"], "current")
