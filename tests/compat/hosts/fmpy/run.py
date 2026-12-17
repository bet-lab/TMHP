"""Run one scenario through FMPy, the most common Python FMI importer, and leave a receipt.

``python -m tests.compat.hosts.fmpy.run --fmi fmi2|fmi3 --scenario ID --out DIR``

FMPy runs the FMU in this Python process with ``fmpy.simulate_fmu`` (co-simulation, the scenario's step as
output interval, the scenario's inputs and parameters). Levels: L0 is ``fmpy.validation.validate_fmu`` of the
archive; L1 that FMPy recorded outputs up to the stop time (in S3, up to the refusal L3 accepts);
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
import re
import shutil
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
from .._common import build_fmu_for, call_argument, os_tag, refused_run_ok, write_blocked_receipt

#: Outputs FMPy's recorder does not keep (it records Real, Integer, Enumeration and Boolean variables only).
UNRECORDED = ("failure_reason",)
#: How the run ended: every step taken, a refusal FMPy honoured, or an error.
COMPLETED, DISCARDED = "completed", "discarded"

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


def main(argv: Sequence[str] | None = None) -> int:
    """Run the scenario and write ``DIR/receipt-fmpy-<os>-<fmi>-<scenario>.json``; 0 when every level passes."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fmi", required=True, choices=("fmi2", "fmi3"))
    parser.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    scenario = SCENARIOS[args.scenario]
    out: Path = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    stem = f"fmpy-{os_tag()}-{args.fmi}-{scenario.id}"
    output = out / f"{stem}.csv"
    receipt = out / f"receipt-{stem}.json"
    call_log = out / f"{stem}.fmi.log"
    for stale in (receipt, output, call_log):  # an earlier run's files must not be judged
        stale.unlink(missing_ok=True)
    fmu = build_fmu_for(args.fmi, out / "fmu")
    path = f"{args.fmi}-cs"
    try:
        import fmpy
        from fmpy.validation import validate_fmu
    except ImportError as error:  # FMPy is not installed in this environment
        write_blocked_receipt(
            receipt,
            host={"name": "FMPy", "version": "unknown"},
            path=path,
            scenario=scenario,
            fmi=args.fmi,
            reason=f"FMPy did not import: {error}",
            artifact=fmu,
        )
        print(f"FMPy {args.fmi} {scenario.id}: blocked ({error})", file=sys.stderr)
        return 1
    version = str(fmpy.__version__)
    problems = validate_fmu(str(fmu))
    l0 = "pass" if not problems else "fail"

    calls: list[str] = []
    table, ended = simulate(fmu, scenario, calls)
    call_log.write_text("\n".join([f"$ ended {ended}", *(f"validate: {p}" for p in problems), *calls]) + "\n")
    if table is not None:
        table.to_csv(output, index=False, float_format=lambda v: repr(float(v)))
    l3 = l3_status(args.fmi, scenario, ended=ended, calls=calls, table=table)
    l1 = l1_status(scenario, ended=ended, table=table, l3=l3)
    print(f"FMPy {version} {args.fmi} {scenario.id}: ended={ended} L0={l0} L1={l1} L3={l3}")
    check = [
        "check",
        "--scenario",
        scenario.id,
        "--fmi",
        args.fmi,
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
