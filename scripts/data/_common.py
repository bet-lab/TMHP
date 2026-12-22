"""Helpers shared by the build-time data generators.

These scripts run once per ``make html`` (wired in docs/Makefile) and
write JSON files into ``docs/source/_static/data/`` for the frontend to
consume. We keep this module small — paths, atomic write, the code a page
prints — and let the specific generators own their domain logic.
"""

from __future__ import annotations

import contextlib
import io
import json
import math
import textwrap
from collections.abc import Iterable
from pathlib import Path
from typing import Any

# Repo root = three levels above this file (scripts/data/_common.py).
REPO_ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = REPO_ROOT / "docs" / "source"
DATA_DIR = DOCS_DIR / "_static" / "data"


def write_json(relative_path: str, payload: Any, *, compact: bool = False) -> Path:
    """Write ``payload`` as JSON under ``DATA_DIR`` and return the full path.

    ``compact`` puts each top-level entry on a line of its own, so that a long series is one line of a diff
    and not one per number. Atomic via os.replace so a half-written file never lands in-tree.
    """
    target = DATA_DIR / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    if compact:
        # A NaN would be a bare word no browser parses; allow_nan=False makes a generator write null instead.
        entries = [
            f"{json.dumps(key)}: "
            + json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False, sort_keys=False)
            for key, value in payload.items()
        ]
        text = "{\n" + ",\n".join(entries) + "\n}\n"
    else:
        text = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=False)
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(target)
    return target


def rounded(values: Iterable[float], digits: int) -> list[float | None]:
    """``values`` to ``digits`` decimals, with None where there is no number."""
    return [round(float(value), digits) + 0.0 if math.isfinite(value) else None for value in values]


def page_code(page: str) -> list[str]:
    """The Python code blocks of a document, in order; ``page`` is relative to ``docs/source``."""

    def indent(line: str) -> int:
        return len(line) - len(line.lstrip())

    lines = (DOCS_DIR / page).read_text(encoding="utf-8").splitlines()
    blocks: list[str] = []
    index = 0
    while index < len(lines):
        opening = lines[index]
        index += 1
        if opening.strip() != ".. code-block:: python":
            continue
        while index < len(lines) and lines[index].strip().startswith(":"):
            index += 1
        start = index
        while index < len(lines) and (not lines[index].strip() or indent(lines[index]) > indent(opening)):
            index += 1
        blocks.append(textwrap.dedent("\n".join(lines[start:index])).strip())
    return blocks


def run_page(page: str, *markers: str, names: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run the code blocks of a page that contain ``markers``, or all of them, and return what they define.

    Each marker has to pick out one block, so that a figure cannot quietly follow another example than the
    one its page prints. ``names`` carries definitions from an earlier call on.
    """
    names = {} if names is None else names
    blocks = page_code(page)
    chosen = blocks
    if markers:
        chosen = []
        for marker in markers:
            matches = [block for block in blocks if marker in block]
            if len(matches) != 1:
                raise ValueError(f"{page}: {len(matches)} code blocks contain {marker!r}; it has to be one")
            chosen += matches
    # What the page prints is for its reader, not for the log of a build.
    with contextlib.redirect_stdout(io.StringIO()):
        for block in chosen:
            exec(compile(block, f"<{page}>", "exec"), names)
    return names
