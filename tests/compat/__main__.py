"""Command line of the compatibility protocol: ``python -m tests.compat {inputs,reference,check,summary}``.

``check`` exits 0 when the host's outputs pass numerical equivalence (L2) and 1 when they do not; it always
writes the receipt first, so a failing run still leaves its record.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from .compare import Failure, Verdict, compare, doubled_columns, read_host_csv
from .inputs_check import replay_problem
from .receipt import STATUSES, build_receipt, default_run, summary_markdown, validate_receipt
from .scenarios import INPUTS, OUTPUTS_EXACT, OUTPUTS_REAL, SCENARIOS, Fmi, Scenario, native_reference, write_inputs_csv


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m tests.compat", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    inputs = sub.add_parser("inputs", help="write a scenario's inputs CSV")
    inputs.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
    inputs.add_argument("--out", required=True, type=Path)

    reference = sub.add_parser("reference", help="write the same-commit reference outputs")
    reference.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
    reference.add_argument("--fmi", required=True, choices=("fmi2", "fmi3"))
    reference.add_argument("--out", required=True, type=Path)

    check = sub.add_parser("check", help="judge a host's outputs and write a receipt")
    check.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
    check.add_argument("--fmi", required=True, choices=("fmi2", "fmi3"))
    check.add_argument("--host-csv", required=True, type=Path)
    check.add_argument("--host", required=True)
    check.add_argument("--host-version", required=True)
    check.add_argument("--path", required=True)
    check.add_argument("--receipt", required=True, type=Path)
    check.add_argument("--artifact", type=Path)
    check.add_argument("--column-map", type=Path, help="JSON object: host column name -> standard name")
    check.add_argument(
        "--replay-inputs",
        type=Path,
        help="CSV (time and the four inputs) the host delivered; the reference replays it (input-replay oracle)",
    )
    for level in ("l0", "l1", "l3", "l4"):
        check.add_argument(f"--level-{level}", choices=STATUSES, help=f"status of {level.upper()} from the driver")
    check.add_argument("--blocked-reason")
    check.add_argument(
        "--allow-extra-times",
        action="store_true",
        help="let rows at times the reference does not have through (a host's row at the end of S3's refused "
        "step); the receipt records that they were allowed",
    )
    check.add_argument(
        "--unrecorded",
        action="append",
        default=[],
        choices=(*OUTPUTS_REAL, *OUTPUTS_EXACT),
        help="an output the host cannot record; left out of L2 and named in the receipt (repeatable)",
    )
    check.add_argument(
        "--note",
        action="append",
        default=[],
        help="what the driver observed beyond the levels, kept in the receipt (repeatable)",
    )
    check.add_argument("--run", default=None, help="CI run URL or who ran it and when (default: CI URL or local)")

    summary = sub.add_parser("summary", help="Markdown table of receipts")
    summary.add_argument("receipts", nargs="+", type=Path)
    summary.add_argument("--out", type=Path)
    return parser


def _write_table(table: pd.DataFrame, path: Path) -> None:
    """Write a table with the shortest round-trip text for every float."""
    table.to_csv(path, index=False, float_format=lambda v: repr(float(v)))


def _reference(scenario: Scenario, fmi: Fmi, replay: Path | None) -> tuple[pd.DataFrame | None, str | None]:
    """The reference to judge by, or the reason a ``replay`` table cannot drive it."""
    if replay is None:
        return native_reference(scenario, fmi), None
    try:
        replayed = pd.read_csv(replay, float_precision="round_trip")
        doubled = doubled_columns(replay)
    except (OSError, ValueError) as error:
        return None, f"{replay}: {error}"
    if doubled:  # pandas would keep the first and rename the rest, so which values ran is unknown
        return None, f"{replay}: more than one column named {', '.join(doubled)}"
    problem = replay_problem(replayed, scenario)
    if problem is not None:
        return None, f"{replay}: {problem}"
    try:
        return native_reference(scenario, fmi, inputs=replayed[["time", *INPUTS]].astype(float)), None
    except (RuntimeError, ValueError) as error:  # the model refused a step, or rejected an input value
        return None, f"{replay}: {error}"


def main(argv: Sequence[str] | None = None) -> int:
    """Run one subcommand; see the module docstring for the exit codes of ``check``."""
    args = _parser().parse_args(argv)
    if args.command == "inputs":
        write_inputs_csv(SCENARIOS[args.scenario], args.out)
        return 0
    if args.command == "reference":
        _write_table(native_reference(SCENARIOS[args.scenario], args.fmi), args.out)
        return 0
    if args.command == "summary":
        try:
            text = summary_markdown([json.loads(p.read_text()) for p in args.receipts])
        except ValueError as error:
            print(error, file=sys.stderr)
            return 2
        if args.out:
            args.out.write_text(text)
        else:
            sys.stdout.write(text)
        return 0

    args.receipt.unlink(missing_ok=True)  # a receipt from an earlier run must not outlive this check
    column_map = json.loads(args.column_map.read_text()) if args.column_map else None
    scenario = SCENARIOS[args.scenario]
    failures: list[Failure] = []
    candidate = None
    try:
        candidate = read_host_csv(args.host_csv, column_map)
    except (OSError, ValueError) as error:  # missing, empty, malformed or timeless table
        failures.append(Failure("unreadable", None, None, None, f"{args.host_csv}: {error}"))
    reference, problem = _reference(scenario, args.fmi, args.replay_inputs)
    if problem is not None:
        failures.append(Failure("invalid_replay", None, None, None, problem))
    if reference is None or candidate is None:
        verdict = Verdict(False, tuple(failures), {})
    else:
        verdict = compare(
            reference,
            candidate,
            real_columns=[c for c in OUTPUTS_REAL if c not in args.unrecorded],
            exact_columns=[c for c in OUTPUTS_EXACT if c not in args.unrecorded],
            allow_extra_times=args.allow_extra_times,
        )
    levels = {"L2": "pass" if verdict.passed else "fail"}
    for level in ("l0", "l1", "l3", "l4"):
        status = getattr(args, f"level_{level}")
        if status is not None:
            levels[level.upper()] = status
    receipt = build_receipt(
        host={"name": args.host, "version": args.host_version},
        path=args.path,
        scenario=args.scenario,
        levels=levels,
        run=args.run or default_run(),
        artifact=args.artifact,
        fmi_version={"fmi2": "2.0", "fmi3": "3.0"}[args.fmi],
        verdict=verdict,
        blocked_reason=args.blocked_reason,
        unrecorded_outputs=args.unrecorded,
        notes=args.note,
        extra_times_allowed=args.allow_extra_times,
    )
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n")  # standard JSON only
    for problem in validate_receipt(receipt):
        print(f"receipt problem: {problem}", file=sys.stderr)
    for failure in verdict.failures:
        print(
            f"{failure.kind}: column={failure.column} time={failure.time} "
            f"reference={failure.reference} host={failure.candidate}"
        )
    print(f"{args.host} {args.path} {args.scenario}: L2 {levels['L2']}")
    return 0 if verdict.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
