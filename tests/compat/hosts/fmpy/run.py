"""Run one scenario through FMPy, the most common Python FMI importer, and leave a receipt.

``python -m tests.compat.hosts.fmpy.run --fmi fmi2|fmi3 --scenario ID --out DIR``

FMPy runs the FMU in this Python process with ``fmpy.simulate_fmu`` (co-simulation, the scenario's step as
output interval, the scenario's inputs and parameters). Levels: L0 is ``fmpy.validation.validate_fmu`` of the
archive; L1 that FMPy ran the scenario to its end and recorded outputs (in S3, to the refusal it honoured);
L2 the comparison with the same-commit reference (``python -m tests.compat check``), leaving out
``failure_reason``, a String output FMPy's recorder does not keep; L3, for S3, that the FMI call log shows
every step before the refusal time accepted, the step at it discarded and none after it, the run ending as
FMPy ends it for the FMI version, and the outputs read after the refusal equal to those at it. FMPy ends an
FMI 2.0 run by asking ``fmi2Terminated`` (1) and recording once more at the last successful time; with
FMI 3.0 ``simulate_fmu`` raises on ``fmi3Discard``, and the driver then records the outputs once more.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ... import __main__ as compat_cli
from ...compare import TIME_TOL
from ...scenarios import INPUTS, OUTPUTS_EXACT, OUTPUTS_REAL, SCENARIOS, Fmi, Scenario
from .._common import build_fmu_for, os_tag, write_blocked_receipt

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
    row holds what the FMU reports after it.
    """
    import fmpy
    from fmpy.fmi1 import FMICallException

    held: dict[str, Any] = {}

    def keep(time: float, recorder: Any) -> bool:
        held["recorder"] = recorder
        return True

    ended = COMPLETED
    try:
        result = fmpy.simulate_fmu(
            str(fmu),
            fmi_type="CoSimulation",
            start_time=0.0,
            stop_time=scenario.stop_s,
            output_interval=scenario.step_s,
            input=input_signals(scenario),
            output=[*OUTPUTS_REAL, *OUTPUTS_EXACT],
            start_values=dict(scenario.parameters),
            fmi_call_logger=calls.append,
            step_finished=keep,
        )
        if any(line.endswith("-> DISCARD") for line in calls):
            ended = DISCARDED  # FMI 2.0: FMPy asked fmi2Terminated and stopped at the last successful time
    except FMICallException as error:  # FMI 3.0: simulate_fmu raises on fmi3Discard (status 2)
        recorder = held.get("recorder")
        discarded = (error.function, error.status) == ("fmi3DoStep", 2)
        if recorder is None or not recorder.rows:
            return None, DISCARDED if discarded else f"error: {error}"
        if not discarded:
            return pd.DataFrame(recorder.result()), f"error: {error}"
        ended = DISCARDED
        recorder.sample(recorder.rows[-1][0], force=True)  # what the FMU reports after the refusal
        result = recorder.result()
        recorder.fmu.freeInstance()
    except Exception as error:  # noqa: BLE001 - FMPy raises plain exceptions for load and platform errors
        return None, f"error: {error}"
    return pd.DataFrame({name: result[name] for name in result.dtype.names}), ended


def _calls(lines: Sequence[str]) -> list[tuple[str, str, str | None]]:
    found = (_CALL.match(line.strip()) for line in lines)
    return [(m["function"], m["arguments"], m["status"]) for m in found if m]


def _argument(arguments: str, name: str) -> str | None:
    match = re.search(rf"(?:^|, ){name}=([^,]*)", arguments)
    return None if match is None else match.group(1).strip()


def l3_status(fmi: Fmi, scenario: Scenario, *, ended: str, calls: Sequence[str], table: pd.DataFrame | None) -> str:
    """``n/a`` without a refusal in the scenario; else whether FMPy saw it at the right time and ended right.

    Pass needs, in the call log, every earlier step accepted at increasing times before the refusal time, the
    step at that time discarded and no step after it; for FMI 2.0 an ``fmi2Terminated`` query (``kind=3``)
    answered 1 after it; the run ended on the discard; and in ``table`` the last time at the refusal time with
    the outputs of its last row (read after the refusal) equal to those of the row before (read at it).
    """
    if scenario.reject_at_s is None:
        return "n/a"
    if ended != DISCARDED or table is None or len(table) < 2:
        return "fail"
    parsed = _calls(calls)
    steps = [(k, args, status) for k, (function, args, status) in enumerate(parsed) if function == f"{fmi}DoStep"]
    if not steps:
        return "fail"
    points = []
    for _, arguments, _ in steps:
        text = _argument(arguments, "currentCommunicationPoint")
        try:
            points.append(float(text) if text is not None else None)
        except ValueError:
            points.append(None)
    before = [t for t in points[:-1] if t is not None]
    ok = (
        points[-1] is not None
        and abs(points[-1] - scenario.reject_at_s) <= TIME_TOL
        and steps[-1][2] == "DISCARD"
        and all(status == "OK" for _, _, status in steps[:-1])
        and len(before) == len(points) - 1
        and all(t < scenario.reject_at_s - TIME_TOL for t in before)
        and all(a < b for a, b in zip(before, before[1:], strict=False))
    )
    if fmi == "fmi2":
        last = steps[-1][0]
        ok = ok and any(
            function == "fmi2GetBooleanStatus"
            and _argument(args, "kind") == "3"
            and _argument(args, "value") == "1"
            and status == "OK"
            for function, args, status in parsed[last + 1 :]
        )
    times = table["time"].to_numpy(dtype=float)
    recorded = [name for name in (*OUTPUTS_REAL, *OUTPUTS_EXACT) if name in table.columns]
    at_refusal = abs(times[-1] - scenario.reject_at_s) <= TIME_TOL and abs(times[-2] - scenario.reject_at_s) <= TIME_TOL
    unchanged = bool((table.iloc[-1][recorded] == table.iloc[-2][recorded]).all())
    return "pass" if ok and at_refusal and unchanged else "fail"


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
    produced = table is not None and not table.empty
    # L1: the run reached the stop time, or ended on a refusal that L3 found honoured.
    l1 = "pass" if produced and (ended == COMPLETED or (ended == DISCARDED and l3 == "pass")) else "fail"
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
