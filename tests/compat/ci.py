"""CI policy for two known FMI 3 host limitations. Drivers and receipts stay strict."""

import argparse
import hashlib
import json
import math
import os
import re
from pathlib import Path

from .compare import normalize_exact
from .hosts._common import FMU_NAMES
from .hosts.openmodelica.run import calls_ok
from .hosts.simulink.run import l0_status, l3_status, parameters_taken, read_result, read_status, written
from .receipt import default_run, validate_receipt
from .scenarios import INPUTS, OUTPUTS_EXACT, OUTPUTS_REAL, SCENARIOS

OMS_VERSION = "2.1.3~9-ge3a3aeb4-linux-notlm-debug"
SIM_VERSION = "26.2.0.3476561 (R2026b) Update 3"
REFUSAL = "error:   [NewComponent] upported FMI version:"
DISCARD = (
    "Log from FMU: [category:logStatusDiscard, status:fmi3Discard] doStep at t = 10800.0 s rejected: "
    "RH_out must be a fraction from 0 to 1.1, or the start value -1, but was 1.5. "
    "The FMU state and outputs are unchanged."
)
_OMS_SETUP = ("setCommandLineOption", "setTempDirectory", "newModel", "addSystem")
#: The levels each limitation shows, which the matrix of ``integrations/compatibility.rst`` repeats.
EXPECTED_LEVELS = {
    "OMSimulator": {"L0": "blocked", "L1": "blocked", "L2": "blocked", "L3": "blocked", "L4": "n/a"},
    "Simulink": {"L0": "pass", "L1": "pass", "L2": "pass", "L3": "fail", "L4": "n/a"},
}


def _continued_after_refusal(out: Path) -> bool:
    """Require the configured S3 run, with healthy outputs held only over the refused step."""
    scenario = SCENARIOS["S3"]
    status = read_status(out / "simulink-fmi3-S3.status.json")
    table = read_result(out / "simulink-fmi3-S3.csv")
    log = (out / "simulink-fmi3-S3.log").read_text()
    if not status or status.get("release") != SIM_VERSION or l0_status(status) != "pass":
        return False
    if status.get("simulated") is not True or not written(status) or not parameters_taken(scenario, status):
        return False
    if status.get("error_message") != "" or status.get("error_id") != "" or status.get("notes") != []:
        return False
    dialog = status.get("block_parameters")
    if not isinstance(dialog, list) or not all(name in dialog for name in scenario.parameters):
        return False
    if status["parameters"].keys() != scenario.parameters.keys():
        return False
    if [line.strip() for line in log.splitlines() if line.strip()] != [
        "# Debug Logging enabled for block tmhpCompat/FMU",
        DISCARD,
    ]:
        return False
    if table is None or set(table.columns) != {"time", *INPUTS, *OUTPUTS_REAL, *OUTPUTS_EXACT}:
        return False
    if scenario.reject_at_s is None or list(table.time) != [*scenario.inputs.time, scenario.stop_s]:
        return False
    # MATLAB logs full-precision doubles and holds the last input at stop_s, without taking another step.
    for name in INPUTS:
        expected = scenario.inputs[name]
        if table[name].dtype.kind not in "iuf" or list(table[name]) != [*expected, expected.iloc[-1]]:
            return False
    # L2 only compares rows up to the refusal. Later temperatures and on/off states may still change.
    for name in OUTPUTS_REAL:
        if table[name].dtype.kind not in "iuf" or not all(map(math.isfinite, table[name])):
            return False
    if not all(isinstance(normalize_exact(value), bool) for value in table["hp_is_on"]):
        return False
    if not all(normalize_exact(value) is True for value in table["converged"]):
        return False
    if not all(value == "none" for value in table["failure_reason"]):
        return False
    through_step = table[table.time <= scenario.reject_at_s + scenario.step_s]
    return l3_status(scenario, status, through_step, log, "fmi3") == "pass"


def _oms_refusal(console: str, scenario: str) -> bool:
    """Only the four setup calls may complete before the FMI 3 schema refusal."""
    lines = [line.strip() for line in console.splitlines() if line.strip()]
    if len(lines) != 1 + len(_OMS_SETUP) + 6 or lines[0] != "$ returncode 1":
        return False
    if not calls_ok("\n".join(lines[1:-6]), _OMS_SETUP):
        return False
    version, schema, warnings, errors, refusal, failed = lines[-6:]
    return (
        re.fullmatch(
            r'warning: invalid "modeldescription\.xml" detected in file "fmu/TmhpAshpbFmi3Slave\.fmu" '
            r"at line: \d+ column: \d+, attribute 'fmiVersion' has value '3\.0' that does not match its #FIXED value '2\.0'",
            version,
        )
        is not None
        and schema == 'warning: "modeldescription.xml" does not conform to the FMI-2.0 standard schema'
        and warnings == "info:    2 warnings"
        and errors == "info:    2 errors"
        and refusal == REFUSAL
        and re.fullmatch(
            rf"error:   \[oms_RunFile\] omsimulator-fmi3-{re.escape(scenario)}\.lua:\d+: "
            r"oms_addSubModel\(m\.root\.fmu,fmu/TmhpAshpbFmi3Slave\.fmu\) failed",
            failed,
        )
        is not None
    )


def _known(out: Path, record: dict) -> bool:
    """Match the receipt and raw diagnostics to just the expected failure for this host."""
    levels = record["levels"]
    if record["notes"] != [] or record["unrecorded_outputs"] != []:
        return False
    if record["host"]["name"] == "OMSimulator":
        scenario = record["scenario"]
        console = (out / f"omsimulator-fmi3-{scenario}.console.txt").read_text()
        return (
            levels == EXPECTED_LEVELS["OMSimulator"]
            and record["blocked_reason"] == f"OMSimulator refused the archive: {REFUSAL}"
            and record["verdict"] is None
            and record["max_error"] == {}
            and _oms_refusal(console, scenario)
        )
    errors = record["max_error"]
    return (
        levels == EXPECTED_LEVELS["Simulink"]
        and record["blocked_reason"] is None
        and record["verdict"]["extra_times_allowed"] is False
        and set(errors) == set(OUTPUTS_REAL)
        and all(math.isfinite(pair[key]) and pair[key] >= 0 for pair in errors.values() for key in ("abs", "rel"))
        and _continued_after_refusal(out)
    )


def check(out: Path, host: str, statuses: list[str], commit: str) -> str:
    """Require an ordinary driver rejection and matching raw evidence for every expected scenario."""
    oms = host == "OMSimulator"
    scenarios = list(SCENARIOS) if oms else ["S3"]
    files = {s: out / f"receipt-{host.lower()}-fmi3-{s}.json" for s in scenarios}
    if set(files.values()) != set(out.glob("receipt-*.json")) or len(statuses) != len(files):
        raise ValueError(f"{host} FMI 3.0: incomplete or unexpected scenario set")
    fmu = FMU_NAMES["fmi3"]
    digest = hashlib.sha256((out / "fmu" / fmu).read_bytes()).hexdigest()
    version = OMS_VERSION if oms else SIM_VERSION
    for (scenario, path), status in zip(files.items(), statuses, strict=True):
        record = json.loads(path.read_text())
        if status == f"{scenario}:0":
            raise ValueError(f"{host} FMI 3.0 {scenario}: possible recovery! Review and retire the expectation.")
        if (
            status != f"{scenario}:1"
            or validate_receipt(record)
            or record["host"] != {"name": host, "version": version, "os": "linux", "arch": "x86_64"}
            or record["scenario"] != scenario
            or record["path"] != "fmi3-cs"
            or record["artifact"] != {"file": fmu, "sha256": digest, "fmiVersion": "3.0"}
            or record["tmhp"]["commit"] != commit
            or record["run"] != default_run()
            or not record["python_runtime"].startswith("3.12.")
            or not _known(out, record)
        ):
            raise ValueError(f"{host} FMI 3.0 {scenario}: unexpected driver status, receipt or raw result ({status})")
    reason = "FMI 3.0 unsupported, L0–L3 blocked" if oms else "L3 failed, ran on after rejection despite L0–L2 passing"
    return f"Expected limitation — {host} {version} {', '.join(scenarios)}: {reason}."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=("OMSimulator", "Simulink"))
    parser.add_argument("statuses", nargs="+")
    args = parser.parse_args()
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as summary:
        try:
            message = check(Path("compat-out"), args.host, args.statuses, os.environ["GITHUB_SHA"])
        except (ValueError, OSError, KeyError, TypeError) as error:
            print(f"**Compatibility policy failed** — {error}", file=summary)
            raise
        print(f"**{message}**", file=summary)
        print(f"::warning::{message}")
