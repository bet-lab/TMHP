"""Run one scenario through FMPy, the most common Python FMI importer, and leave a receipt.

``python -m tests.compat.hosts.fmpy.run --fmi fmi2|fmi3 --scenario ID --out DIR``

FMPy runs the FMU in a Python process with ``fmpy.simulate_fmu`` (co-simulation, the scenario's step as
output interval, the scenario's inputs and parameters). That process is a child of the driver: the child runs
and judges the scenario, writes the receipt and prints its verdict as its last line, and the driver then reads
how the child exited (:func:`supervise`). A SIGSEGV or SIGABRT after that line is the known crash at process
exit of issue #315: the verdict stands and the receipt notes the crash. Any other exit that does not match the
verdict fails the run. Levels: L0 is ``fmpy.validation.validate_fmu`` of the archive; L1 that FMPy recorded
outputs up to the stop time (in S3, up to the refusal L3 accepts) and that the child exited cleanly;
L2 the comparison with the same-commit reference (``python -m tests.compat check``), leaving out
``failure_reason``, a String output FMPy's recorder does not keep; L3, for S3, that the FMI call log shows
one accepted step at every communication point before the refusal time, the step at it discarded and none
after it, the run ending as FMPy ends it for the FMI version, and every recorded output read after the
refusal equal to its value at it. FMPy ends an FMI 2.0 run by asking ``fmi2Terminated`` (1) and recording
once more at the last successful time; with FMI 3.0 ``simulate_fmu`` raises on ``fmi3Discard``, and the
driver then records the outputs once more.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ... import __main__ as compat_cli
from ...compare import TIME_TOL
from ...scenarios import INPUTS, OUTPUTS_EXACT, OUTPUTS_REAL, SCENARIOS, Fmi, Scenario
from .._common import REPO_ROOT, build_fmu_for, call_argument, os_tag, refused_run_ok, write_blocked_receipt

#: Outputs FMPy's recorder does not keep (it records Real, Integer, Enumeration and Boolean variables only).
UNRECORDED = ("failure_reason",)
#: How the run ended: every step taken, a refusal FMPy honoured, or an error.
COMPLETED, DISCARDED = "completed", "discarded"
#: How long the child may take for one scenario [s].
CHILD_TIMEOUT_S = 1200

#: The child's last line: the FMU is released, the receipt written, and only the process exit is left.
_FINISHED = "FMPy scenario judged, exit code"
_CALL = re.compile(r"^(?P<function>fmi[23]\w+)\((?P<arguments>.*)\)(?: -> (?P<status>\w+))?\s*$")


def input_signals(scenario: Scenario) -> np.ndarray:
    """The scenario's inputs as the structured array ``simulate_fmu`` takes: ``time`` and one field per input."""
    table = scenario.inputs
    signals = np.zeros(len(table), dtype=[("time", np.float64), *((name, np.float64) for name in INPUTS)])
    signals["time"] = table["time"].to_numpy(dtype=float)
    for name in INPUTS:
        signals[name] = table[name].to_numpy(dtype=float)
    return signals


def simulate(fmu: Path, scenario: Scenario, calls: list[str]) -> tuple[pd.DataFrame | None, str]:
    """Run ``scenario`` in FMPy; the recorded outputs (``None`` if none) and how the run ended.

    ``calls`` collects FMPy's FMI call log. After a refusal the outputs are recorded once more, so the last
    row holds what the FMU reports after it. The driver extracts the archive and instantiates the FMU itself,
    so both are released however the run ends (``simulate_fmu`` releases them only when it returns).
    """
    import fmpy
    from fmpy.fmi1 import FMICallException
    from fmpy.model_description import read_model_description
    from fmpy.simulation import instantiate_fmu

    held: dict[str, Any] = {}

    def keep(time: float, recorder: Any) -> bool:
        held["recorder"] = recorder
        return True

    def recorded() -> pd.DataFrame | None:
        recorder = held.get("recorder")
        if recorder is None or not recorder.rows:
            return None
        try:
            return pd.DataFrame(recorder.result())
        except Exception:  # noqa: BLE001 - the rows are evidence only; the run's verdict is already an error
            return None

    unzipdir: str | None = None
    instance: Any = None
    try:
        unzipdir = tempfile.mkdtemp(prefix="tmhp-fmpy-")  # made here, so a failed extraction leaves nothing
        fmpy.extract(str(fmu), unzipdir=unzipdir)
        description = read_model_description(unzipdir)
        instance = instantiate_fmu(unzipdir, description, "CoSimulation", fmi_call_logger=calls.append)
        try:
            fmpy.simulate_fmu(
                unzipdir,
                model_description=description,
                fmu_instance=instance,
                start_time=0.0,
                stop_time=scenario.stop_s,
                output_interval=scenario.step_s,
                input=input_signals(scenario),
                output=[*OUTPUTS_REAL, *OUTPUTS_EXACT],
                start_values=dict(scenario.parameters),
                step_finished=keep,
            )
        except FMICallException as error:  # FMI 3.0: simulate_fmu raises on fmi3Discard (status 2)
            if (error.function, error.status) != ("fmi3DoStep", 2):
                return recorded(), f"error: {error}"
            recorder = held.get("recorder")
            if recorder is None or not recorder.rows:
                return None, DISCARDED
            recorder.sample(recorder.rows[-1][0], force=True)  # what the FMU reports after the refusal
            return recorded(), DISCARDED
        # FMI 2.0 ends a refused run normally: FMPy asked fmi2Terminated and stopped at the last successful time
        return recorded(), DISCARDED if any(line.endswith("-> DISCARD") for line in calls) else COMPLETED
    except Exception as error:  # noqa: BLE001 - FMPy raises plain exceptions for load and platform errors
        return recorded(), f"error: {error}"
    finally:
        if instance is not None:
            try:
                instance.freeInstance()
            except Exception as error:  # noqa: BLE001 - a failed release must not cost the receipt
                calls.append(f"# freeInstance raised: {error}")
        if unzipdir is not None:
            shutil.rmtree(unzipdir, ignore_errors=True)


def _steps(fmi: Fmi, calls: Sequence[str]) -> list[tuple[str | None, str | None]]:
    """``(arguments, status)`` of every DoStep line, ``(None, None)`` for one that does not parse."""
    found = (_CALL.match(line.strip()) for line in calls if line.startswith(f"{fmi}DoStep("))
    return [(m["arguments"], m["status"]) if m else (None, None) for m in found]


def _calls(lines: Sequence[str]) -> list[tuple[str, str, str | None]]:
    found = (_CALL.match(line.strip()) for line in lines)
    return [(m["function"], m["arguments"], m["status"]) for m in found if m]


def l3_status(fmi: Fmi, scenario: Scenario, *, ended: str, calls: Sequence[str], table: pd.DataFrame | None) -> str:
    """``n/a`` without a refusal in the scenario; else whether FMPy saw it at the right time and ended right.

    Pass needs, in the call log, the scenario's whole run up to the refusal (``hosts._common.refused_run_ok``:
    one accepted step of ``step_s`` at every communication point before the refusal time, the step at it
    discarded, none after it) and, for FMI 2.0, an ``fmi2Terminated`` query (``kind=3``) answered 1 after
    it; the run ended on the discard; and in ``table`` every recorded output, the last two rows at the refusal
    time, and the outputs of the last row (read after the refusal) equal to those of the row before (read at it).
    """
    if scenario.reject_at_s is None:
        return "n/a"
    if ended != DISCARDED or table is None or len(table) < 2:
        return "fail"
    ok = refused_run_ok(scenario, _steps(fmi, calls), accepted="OK", refused="DISCARD")
    if fmi == "fmi2":
        parsed = _calls(calls)
        steps = [k for k, (function, _, _) in enumerate(parsed) if function == "fmi2DoStep"]
        ok = ok and any(
            function == "fmi2GetBooleanStatus"
            and call_argument(args, "kind") == "3"
            and call_argument(args, "value") == "1"
            and status == "OK"
            for function, args, status in parsed[steps[-1] + 1 :]
        )
    outputs = [name for name in (*OUTPUTS_REAL, *OUTPUTS_EXACT) if name not in UNRECORDED]
    if not set(outputs) <= set(table.columns):
        return "fail"
    times = table["time"].to_numpy(dtype=float)
    at_refusal = all(abs(t - scenario.reject_at_s) <= TIME_TOL for t in times[-2:])
    unchanged = bool((table.iloc[-1][outputs] == table.iloc[-2][outputs]).all())
    return "pass" if ok and at_refusal and unchanged else "fail"


def l1_status(scenario: Scenario, *, ended: str, table: pd.DataFrame | None, l3: str) -> str:
    """Pass when FMPy recorded outputs up to the stop time, or ended on a refusal that L3 found honoured.

    A run that returns normally before the stop time (an FMU asking to terminate) has not run the scenario.
    """
    if table is None or table.empty:
        return "fail"
    if ended == COMPLETED:
        return "pass" if abs(float(table["time"].iloc[-1]) - scenario.stop_s) <= TIME_TOL else "fail"
    return "pass" if ended == DISCARDED and l3 == "pass" else "fail"


def finished_code(output: str) -> int | None:
    """The exit code the child announced in its last line, or ``None`` if it did not get that far."""
    lines = output.strip().splitlines()
    match = re.fullmatch(rf"{re.escape(_FINISHED)} ([01])", lines[-1].strip()) if lines else None
    return None if match is None else int(match[1])


def exit_crash_note(output: str, returncode: int) -> str | None:
    """The receipt note for the child dying at exit after it had judged the scenario, else ``None``.

    About three in 200 CI jobs died so on Linux, with glibc reporting ``corrupted double-linked list`` after
    the last line. The rule is the OMSimulator driver's (``hosts.openmodelica.run.exit_crash_note``): only
    SIGSEGV or SIGABRT, and only when everything before the exit was done, which :data:`_FINISHED` says here.
    """
    if returncode not in (-signal.SIGSEGV, -signal.SIGABRT) or finished_code(output) is None:
        return None
    return (
        f"the FMPy process exited with {signal.Signals(-returncode).name} after the FMU was released and the "
        "receipt written: the known heap corruption at process exit with a PythonFMU FMU loaded; "
        "see https://github.com/bet-lab/TMHP/issues/315"
    )


def _amend_receipt(receipt: Path, note: str, *, failed: bool) -> None:
    """Add ``note`` to the child's receipt, and with ``failed`` turn a passed L1 into a failure."""
    record = json.loads(receipt.read_text())
    record["notes"].append(note)
    if failed and record["levels"]["L1"] == "pass":
        record["levels"]["L1"] = "fail"
    receipt.write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")


def _receipt_path(out: Path, fmi: Fmi, scenario: Scenario) -> Path:
    return out / f"receipt-fmpy-{os_tag()}-{fmi}-{scenario.id}.json"


def _repeat(output: str) -> None:
    """Print the child's output, with what this console's encoding does not have as escapes."""
    encoding = sys.stdout.encoding or "utf-8"
    print(output.encode(encoding, "backslashreplace").decode(encoding), end="", flush=True)


def supervise(command: Sequence[str], receipt: Path, *, timeout: float = CHILD_TIMEOUT_S) -> int:
    """Run the child ``command``, repeat its output, and return its verdict if its exit allows it, else 1.

    The verdict stands when the exit code is the one the child announced, and after the exit crash of issue
    #315 (:func:`exit_crash_note`). Everything else fails: another signal, a crash before the last line, an
    exit code the child did not announce, or no exit within ``timeout``. A receipt already written then gets
    a failed L1, so that it does not claim a clean run.
    """
    receipt.unlink(missing_ok=True)  # an earlier run's receipt must not be judged or amended
    try:
        done = subprocess.run(
            command,
            cwd=REPO_ROOT,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},  # the last line is read back as UTF-8
            stdout=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as error:
        partial = error.stdout or b""
        _repeat(partial if isinstance(partial, str) else partial.decode("utf-8", errors="replace"))
        problem = f"the FMPy process did not exit within {timeout:g} s"
    else:
        _repeat(done.stdout)
        announced = finished_code(done.stdout)
        if announced is not None and done.returncode == announced:
            return announced
        note = exit_crash_note(done.stdout, done.returncode)
        if announced is not None and note is not None and receipt.is_file():
            _amend_receipt(receipt, note, failed=False)
            print(f"note: {note}", file=sys.stderr)
            return announced
        problem = f"the FMPy process ended with return code {done.returncode}, " + (
            "before it had judged the scenario" if announced is None else f"after announcing exit code {announced}"
        )
    if receipt.is_file():
        _amend_receipt(receipt, problem, failed=True)
    print(problem, file=sys.stderr)
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    """Run the scenario and write ``DIR/receipt-fmpy-<os>-<fmi>-<scenario>.json``; 0 when every level passes."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fmi", required=True, choices=("fmi2", "fmi3"))
    parser.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)  # what supervise() starts
    args = parser.parse_args(argv)
    out: Path = args.out.resolve()
    scenario = SCENARIOS[args.scenario]
    if args.child:
        code = run_scenario(args.fmi, scenario, out)
        print(f"{_FINISHED} {code}", flush=True)
        return code
    command = [sys.executable, "-u", "-m", __spec__.name, "--child"]
    command += ["--fmi", args.fmi, "--scenario", scenario.id, "--out", str(out)]
    return supervise(command, _receipt_path(out, args.fmi, scenario))


def run_scenario(fmi: Fmi, scenario: Scenario, out: Path) -> int:
    """Run and judge the scenario in this process and write its receipt; 0 when every level passes."""
    out.mkdir(parents=True, exist_ok=True)
    stem = f"fmpy-{os_tag()}-{fmi}-{scenario.id}"
    output = out / f"{stem}.csv"
    receipt = _receipt_path(out, fmi, scenario)
    call_log = out / f"{stem}.fmi.log"
    for stale in (receipt, output, call_log):  # an earlier run's files must not be judged
        stale.unlink(missing_ok=True)
    fmu = build_fmu_for(fmi, out / "fmu")
    path = f"{fmi}-cs"
    try:
        import fmpy
        from fmpy.validation import validate_fmu
    except ImportError as error:  # FMPy is not installed in this environment
        write_blocked_receipt(
            receipt,
            host={"name": "FMPy", "version": "unknown"},
            path=path,
            scenario=scenario,
            fmi=fmi,
            reason=f"FMPy did not import: {error}",
            artifact=fmu,
        )
        print(f"FMPy {fmi} {scenario.id}: blocked ({error})", file=sys.stderr)
        return 1
    version = str(fmpy.__version__)
    problems = validate_fmu(str(fmu))
    l0 = "pass" if not problems else "fail"

    calls: list[str] = []
    table, ended = simulate(fmu, scenario, calls)
    call_log.write_text("\n".join([f"$ ended {ended}", *(f"validate: {p}" for p in problems), *calls]) + "\n")
    if table is not None:
        table.to_csv(output, index=False, float_format=lambda v: repr(float(v)))
    l3 = l3_status(fmi, scenario, ended=ended, calls=calls, table=table)
    l1 = l1_status(scenario, ended=ended, table=table, l3=l3)
    print(f"FMPy {version} {fmi} {scenario.id}: ended={ended} L0={l0} L1={l1} L3={l3}")
    check = [
        "check",
        "--scenario",
        scenario.id,
        "--fmi",
        fmi,
        "--host-csv",
        str(output),
        "--host",
        "FMPy",
        "--host-version",
        version,
        "--path",
        path,
        "--receipt",
        str(receipt),
        "--artifact",
        str(fmu),
        "--level-l0",
        l0,
        "--level-l1",
        l1,
    ]
    for name in UNRECORDED:
        check += ["--unrecorded", name]
    if l3 != "n/a":
        check += ["--level-l3", l3]
    compared = compat_cli.main(check)
    return 0 if compared == 0 and l0 == l1 == "pass" and l3 != "fail" else 1


if __name__ == "__main__":
    raise SystemExit(main())
