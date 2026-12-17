"""Run one scenario through fmusim, the Modelica Association's reference FMI importer, and leave a receipt.

``python -m tests.compat.hosts.fmusim.run --fmusim PATH --fmi fmi2|fmi3 --scenario ID --out DIR``

Levels: L0 is ``fmusim validate`` of the archive; L1 that fmusim ran the FMU and wrote outputs; L2 the
comparison with the same-commit reference (``python -m tests.compat check``); L3, for the scenario that
must be refused (S3), that the FMI call log shows the refusal at the scenario's time and the run ending as
the FMI version prescribes: FMI 2 queries ``fmi2Terminated`` and stops cleanly, FMI 3 stops with an error
naming ``fmi3Discard``.

A host that never ran (fmusim missing because its download failed, or answering ``--version`` with no
version) leaves receipts with L0–L3 ``blocked``, the reason and the end of each ``--setup-log``, and exits 1.

fmusim runs without ``--logging-on``: with it, fmusim 0.18.0 crashes when the FMI 2 FMU logs the refused
step (both Linux and Windows); the FMI call log (``--log-fmi-calls``) carries what L3 needs.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from ... import __main__ as compat_cli
from ...compare import TIME_TOL
from ...receipt import build_receipt, default_run
from ...scenarios import SCENARIOS, Fmi, Scenario, write_inputs_csv
from .._common import (
    VERSION_TIMEOUT_S,
    Probe,
    build_fmu_for,
    did_not_start,
    number_text,
    os_tag,
    place_python_dlls,
    python_env,
    with_setup_logs,
    write_blocked_receipt,
)


def fmi_log_path(output_csv: Path) -> Path:
    """Where fmusim writes its FMI call log for ``output_csv``."""
    return output_csv.with_suffix(".fmi.log")


def fmusim_command(fmusim: Path, fmu: Path, scenario: Scenario, inputs_csv: Path, output_csv: Path) -> list[str]:
    """The fmusim command line: co-simulation on the scenario's grid with every parameter set explicitly."""
    command = [
        str(fmusim),
        "simulate",
        "--interface-type",
        "cs",
        "--start-time",
        "0",
        "--stop-time",
        number_text(scenario.stop_s),
        "--output-interval",
        number_text(scenario.step_s),
        "--log-fmi-calls",
        "--log-file",
        str(fmi_log_path(output_csv)),
        "--input-file",
        str(inputs_csv),
        "--output-file",
        str(output_csv),
    ]
    for name, value in scenario.parameters.items():
        command += ["--start-value", f"{name}={number_text(value)}"]
    command.append(str(fmu))
    return command


def host_env(base: Mapping[str, str]) -> dict[str, str]:
    """The environment fmusim needs to load the FMU's embedded Python (see ``hosts._common``)."""
    return python_env(base)


_CALL = re.compile(r"^\[FMI\] (?P<function>fmi[23]\w+)\((?P<arguments>.*)\)(?: -> (?P<status>\w+))?\s*$")


def _calls(fmi_log: str) -> list[tuple[str, str, str | None]]:
    """``(function, arguments, status)`` of every FMI call in the log, in order."""
    found = (_CALL.match(line.strip()) for line in fmi_log.splitlines())
    return [(m["function"], m["arguments"], m["status"]) for m in found if m]


def _argument(arguments: str, name: str) -> str | None:
    match = re.search(rf"(?:^|, ){name}=([^,]*)", arguments)
    return None if match is None else match.group(1).strip()


def _point(arguments: str) -> float | None:
    """The ``currentCommunicationPoint`` of a DoStep call as a number, or ``None`` if absent or not a number."""
    text = _argument(arguments, "currentCommunicationPoint")
    try:
        return None if text is None else float(text)
    except ValueError:
        return None


def l3_status(fmi: Fmi, scenario: Scenario, *, returncode: int, fmi_log: str) -> str:
    """``n/a`` without a refusal in the scenario; else whether fmusim saw it at the right time and ended right.

    Pass needs, in the call log: every earlier step accepted, at increasing times before the scenario's
    refusal time; the step at that time discarded; and no step after it; then, for FMI 2, an ``fmi2Terminated`` query after the discard answered
    1 with ``fmi2OK`` and exit code 0, and for FMI 3 exit code 1 (fmusim stops on ``fmi3Discard``).
    """
    if scenario.reject_at_s is None:
        return "n/a"
    calls = _calls(fmi_log)
    steps = [(k, args, status) for k, (function, args, status) in enumerate(calls) if function == f"{fmi}DoStep"]
    if not steps:
        return "fail"
    last, _, status = steps[-1]
    points = [_point(arguments) for _, arguments, _ in steps]
    refused_at = points[-1]
    before = [t for t in points[:-1] if t is not None]
    in_order = (
        len(before) == len(points) - 1
        and all(t < scenario.reject_at_s - TIME_TOL for t in before)
        and all(a < b for a, b in zip(before, before[1:], strict=False))
    )
    ok = (
        refused_at is not None
        and abs(refused_at - scenario.reject_at_s) <= TIME_TOL
        and status == f"{fmi}Discard"
        and all(accepted == f"{fmi}OK" for _, _, accepted in steps[:-1])
        and in_order
    )
    if fmi == "fmi2":
        terminated = any(
            function == "fmi2GetBooleanStatus"
            and _argument(args, "s") == "fmi2Terminated"
            and _argument(args, "value") == "1"
            and query == "fmi2OK"
            for function, args, query in calls[last + 1 :]
        )
        ok = ok and terminated and returncode == 0
    else:
        ok = ok and returncode == 1
    return "pass" if ok else "fail"


def _run(
    command: Sequence[str], env: Mapping[str, str] | None = None, timeout: float = 3600
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(command),
        env=None if env is None else dict(env),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",  # fmusim on Windows writes the FMU's descriptions in the console code page
        check=False,
        timeout=timeout,
    )


def fmusim_version(probe: subprocess.CompletedProcess[str]) -> str | None:
    """The version ``fmusim --version`` printed (its last word), or ``None`` when it printed none or failed."""
    words = probe.stdout.split()
    return words[-1] if probe.returncode == 0 and words else None


def main(argv: Sequence[str] | None = None) -> int:
    """Run the scenario and write ``DIR/receipt-fmusim-<os>-<fmi>-<scenario>.json``; 0 when every level passes."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fmusim", required=True, type=Path)
    parser.add_argument("--fmi", required=True, choices=("fmi2", "fmi3"))
    parser.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--setup-log",
        action="append",
        default=[],
        type=Path,
        help="log of a step that installed fmusim; a blocked receipt quotes its end (repeatable)",
    )
    args = parser.parse_args(argv)

    scenario = SCENARIOS[args.scenario]
    out: Path = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    fmusim: Path = args.fmusim.resolve()
    stem = f"fmusim-{os_tag()}-{args.fmi}-{scenario.id}"
    output = out / f"{stem}.csv"
    receipt = out / f"receipt-{stem}.json"
    for stale in (receipt, output, fmi_log_path(output)):  # an earlier run's files must not be judged
        stale.unlink(missing_ok=True)
    fmu = build_fmu_for(args.fmi, out / "fmu")
    try:
        probe: Probe = _run([str(fmusim), "--version"], timeout=VERSION_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as error:  # not there (download failed), not runnable, or hung
        probe = error
    version = fmusim_version(probe) if isinstance(probe, subprocess.CompletedProcess) else None
    if version is None:
        reason = with_setup_logs(did_not_start("fmusim", probe), args.setup_log)
        write_blocked_receipt(
            receipt,
            host={"name": "fmusim", "version": "unknown"},
            path=f"{args.fmi}-cs",
            scenario=scenario,
            fmi=args.fmi,
            reason=reason,
            artifact=fmu,
        )
        print(f"fmusim {args.fmi} {scenario.id}: blocked\n{reason}", file=sys.stderr)
        return 1  # a host that did not run fails the job (spec §6)
    if os.name == "nt":
        place_python_dlls(fmusim.parent)
    validated = _run([str(fmusim), "validate", str(fmu)])
    l0 = "pass" if validated.returncode == 0 else "fail"

    inputs = out / f"in-{scenario.id}.csv"
    write_inputs_csv(scenario, inputs)
    done = _run(fmusim_command(fmusim, fmu, scenario, inputs, output), env=host_env(os.environ))
    (out / f"{stem}.console.txt").write_text(
        f"$ returncode {done.returncode}\n--- validate\n{validated.stdout}{validated.stderr}"
        f"--- stdout\n{done.stdout}\n--- stderr\n{done.stderr}\n",
        encoding="utf-8",
    )
    log = fmi_log_path(output)
    fmi_log = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    l3 = l3_status(args.fmi, scenario, returncode=done.returncode, fmi_log=fmi_log)
    produced = output.exists() and output.stat().st_size > 0
    l1 = "pass" if produced and (done.returncode == 0 or l3 == "pass") else "fail"
    print(f"fmusim {version} {args.fmi} {scenario.id}: rc={done.returncode} L0={l0} L1={l1} L3={l3}")
    if not produced:
        print(done.stderr[-4000:], file=sys.stderr)
        record = build_receipt(
            host={"name": "fmusim", "version": version},
            path=f"{args.fmi}-cs",
            scenario=scenario.id,
            levels={"L0": l0, "L1": "fail", "L2": "fail", "L3": "fail" if l3 == "fail" else l3},
            run=default_run(),
            artifact=fmu,
            fmi_version={"fmi2": "2.0", "fmi3": "3.0"}[args.fmi],
        )
        receipt.write_text(json.dumps(record, indent=2) + "\n")
        return 1
    check = [
        "check",
        "--scenario",
        scenario.id,
        "--fmi",
        args.fmi,
        "--host-csv",
        str(output),
        "--host",
        "fmusim",
        "--host-version",
        version,
        "--path",
        f"{args.fmi}-cs",
        "--receipt",
        str(receipt),
        "--artifact",
        str(fmu),
        "--level-l0",
        l0,
        "--level-l1",
        l1,
    ]
    if l3 != "n/a":
        check += ["--level-l3", l3]
    compared = compat_cli.main(check)
    return 0 if compared == 0 and l0 == l1 == "pass" and l3 != "fail" else 1


if __name__ == "__main__":
    raise SystemExit(main())
