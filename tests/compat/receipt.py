"""Receipts (``tmhp-compat/1``): one JSON record per host run, and the Markdown table CI writes from them.

A receipt names the host, the integration path, the TMHP commit, the exact artifact (by SHA-256), the
scenario and the status of each level L0–L4 (spec §5.1, §5.6). The documentation's status table is edited
by hand from receipts, so a receipt has to be self-explanatory: a blocked level carries its reason, and a
failed comparison carries its failures.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .compare import Verdict
from .scenarios import OUTPUTS_EXACT, OUTPUTS_REAL

PROTOCOL = "tmhp-compat/1"
#: L0 static check, L1 load and run, L2 numerical equivalence, L3 contract behaviour, L4 coupled system.
LEVELS = ("L0", "L1", "L2", "L3", "L4")
STATUSES = ("pass", "fail", "blocked", "n/a")
REQUIRED_KEYS = (
    "protocol",
    "host",
    "path",
    "tmhp",
    "artifact",
    "python_runtime",
    "scenario",
    "levels",
    "max_error",
    "blocked_reason",
    "run",
)

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _commit() -> str:
    """The checked-out commit, else ``GITHUB_SHA``, else ``unknown``."""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=_REPO_ROOT, capture_output=True, text=True, check=True, timeout=30
        )
        return done.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return os.environ.get("GITHUB_SHA", "unknown")


def _pull_request_head() -> str | None:
    """The head commit of the pull request in a ``pull_request`` run on GitHub Actions, else ``None``.

    There the checkout is GitHub's merge of the head into the base, a commit nobody pushed, so the receipt
    keeps the head as well (read from the event payload, ``GITHUB_EVENT_PATH``).
    """
    if os.environ.get("GITHUB_EVENT_NAME") not in ("pull_request", "pull_request_target"):
        return None
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
        sha = event["pull_request"]["head"]["sha"]
    except (KeyError, OSError, TypeError, ValueError):
        return None
    return sha if isinstance(sha, str) else None


def _tmhp_version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("tmhp")
    except PackageNotFoundError:
        return "unknown"


def default_run() -> str:
    """The CI run URL when on GitHub Actions, else ``local``."""
    run_id = os.environ.get("GITHUB_RUN_ID")
    if run_id:
        server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
        return f"{server}/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/{run_id}"
    return "local"


def build_receipt(
    *,
    host: Mapping[str, str],
    path: str,
    scenario: str,
    levels: Mapping[str, str],
    run: str,
    artifact: Path | None = None,
    fmi_version: str | None = None,
    verdict: Verdict | None = None,
    blocked_reason: str | None = None,
    unrecorded_outputs: Sequence[str] = (),
    notes: Sequence[str] = (),
    extra_times_allowed: bool = False,
) -> dict[str, Any]:
    """Fill every key of spec §5.6. Levels not given are ``n/a``; ``host`` gains ``os`` and ``arch``.

    Besides the spec keys, ``tmhp.pull_request_head`` names the pull request's head commit in a
    ``pull_request`` run (``tmhp.commit`` is then GitHub's merge commit) and is ``None`` elsewhere;
    ``verdict`` records the comparison (``passed``, each failure, and ``extra_times_allowed``: whether rows
    at times the reference does not have were let through) or ``None`` when no comparison ran;
    ``unrecorded_outputs`` names the outputs the host cannot record (they were left out of the comparison);
    and ``notes`` keeps what the driver observed beyond the levels (a known host defect it excused, say).
    """
    return {
        "protocol": PROTOCOL,
        "host": {"os": platform.system().lower(), "arch": platform.machine().lower(), **host},
        "path": path,
        "tmhp": {"commit": _commit(), "version": _tmhp_version(), "pull_request_head": _pull_request_head()},
        "artifact": {
            "file": artifact.name if artifact else None,
            "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest() if artifact else None,
            "fmiVersion": fmi_version,
        },
        "python_runtime": platform.python_version(),
        "scenario": scenario,
        "levels": {level: levels.get(level, "n/a") for level in LEVELS},
        "max_error": {k: {"abs": v[0], "rel": v[1]} for k, v in (verdict.max_error if verdict else {}).items()},
        "blocked_reason": blocked_reason,
        "unrecorded_outputs": list(unrecorded_outputs),
        "notes": list(notes),
        "run": run,
        "verdict": None
        if verdict is None
        else {
            "passed": verdict.passed,
            "extra_times_allowed": extra_times_allowed,
            "failures": [
                {
                    "kind": f.kind,
                    "column": f.column,
                    "time": f.time,
                    "reference": None if f.reference is None else str(f.reference),
                    "candidate": None if f.candidate is None else str(f.candidate),
                }
                for f in verdict.failures
            ],
        },
    }


def validate_receipt(receipt: Mapping[str, Any]) -> list[str]:
    """The problems that make a receipt unusable; an empty list means it is valid."""
    problems = [f"missing key {key}" for key in REQUIRED_KEYS if key not in receipt]
    levels = receipt.get("levels", {})
    for level in LEVELS:
        status = levels.get(level)
        if status not in STATUSES:
            problems.append(f"{level} has status {status!r}, not one of {STATUSES}")
    if any(levels.get(level) == "blocked" for level in LEVELS) and not receipt.get("blocked_reason"):
        problems.append("a level is blocked but blocked_reason is empty")
    unknown = set(receipt.get("unrecorded_outputs") or ()) - set(OUTPUTS_REAL) - set(OUTPUTS_EXACT)
    if unknown:
        problems.append(f"unrecorded_outputs names no output: {sorted(unknown)}")
    notes = receipt.get("notes", [])
    if not isinstance(notes, list) or not all(isinstance(note, str) for note in notes):
        problems.append(f"notes is not a list of strings: {notes!r}")
    if receipt.get("protocol") != PROTOCOL:
        problems.append(f"protocol is {receipt.get('protocol')!r}, not {PROTOCOL!r}")
    verdict = receipt.get("verdict")
    if levels.get("L2") == "pass":
        if not isinstance(verdict, Mapping):
            problems.append("L2 is pass but the receipt has no verdict")
        elif verdict.get("passed") is not True or verdict.get("failures") != []:
            problems.append("L2 is pass but the verdict is not a clean pass")
    return problems


def summary_markdown(receipts: Sequence[Mapping[str, Any]]) -> str:
    """A Markdown table, one row per receipt: host, version, path, scenario, L0–L4, largest relative error.

    Under the table, one line per note and per blocked receipt (the first line of its ``blocked_reason``).
    Every receipt is validated first; an invalid one raises ``ValueError`` naming it and its problems.
    """
    invalid = [
        f"{r.get('host', {}).get('name')} {r.get('path')} {r.get('scenario')}: {'; '.join(problems)}"
        for r in receipts
        if (problems := validate_receipt(r))
    ]
    if invalid:
        raise ValueError("invalid receipts: " + " | ".join(invalid))
    lines = [
        "| host | version | path | scenario | " + " | ".join(LEVELS) + " | max rel err |",
        "|" + "---|" * (5 + len(LEVELS)),
    ]
    for r in receipts:
        rel = max((e["rel"] for e in r.get("max_error", {}).values()), default=None)
        cells = [
            r["host"].get("name", ""),
            r["host"].get("version", ""),
            r["path"],
            r["scenario"],
            *(r["levels"][level] for level in LEVELS),
            "" if rel is None else f"{rel:.1e}",
        ]
        lines.append("| " + " | ".join(str(c) for c in cells) + " |")
    notes = [
        f"- {r['host'].get('name', '')} {r['host'].get('version', '')} {r['path']} {r['scenario']}: {note}"
        for r in receipts
        for note in [
            *r.get("notes", []),
            *([f"blocked: {r['blocked_reason'].splitlines()[0]}"] if r.get("blocked_reason") else []),
        ]
    ]
    if notes:
        lines += ["", *notes]
    return "\n".join(lines) + "\n"
