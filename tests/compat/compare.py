"""The one comparator every host is judged by: align on time, then compare reals within a tolerance and the rest exactly.

Rules (spec §5.4):

* Times align when they differ by at most :data:`TIME_TOL` seconds. Every reference time must be present,
  except the reference's first row (the outputs right after initialization), which some hosts do not write;
  it is compared when present. Candidate rows at other times fail unless ``allow_extra_times``. When a host
  writes several rows at one time (event iterations), the last one counts.
* A real value passes when ``|c - r| <= atol + rtol·|r|``. A non-finite candidate value fails as such.
* Booleans and strings must be equal after :func:`normalize_exact`, which reads the spellings hosts use and
  ignores the spaces around a value.
* Each column reports its first failure only, so one systematic error gives one line.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

DEFAULT_RTOL = 1e-9
DEFAULT_ATOL = 1e-9
#: Two times closer than this are one communication point [s].
TIME_TOL = 1e-6

FailureKind = Literal[
    "unreadable", "invalid_replay", "missing_column", "missing_times", "extra_times", "non_finite", "mismatch"
]


@dataclass(frozen=True)
class Failure:
    """One reason a candidate table fails.

    For ``missing_times`` and ``extra_times``, ``time`` is the first such time and ``reference`` or
    ``candidate`` holds how many there are; for the value kinds they hold the two values at ``time``. An
    ``unreadable`` failure (the host's table could not be read at all) and an ``invalid_replay`` failure (the
    inputs to replay are off the scenario's grid, incomplete, or refused by the model) carry the reason in
    ``candidate``.
    """

    kind: FailureKind
    column: str | None
    time: float | None
    reference: object
    candidate: object


@dataclass(frozen=True)
class Verdict:
    """The comparison result. ``max_error[col]`` is ``(max |c - r|, max |c - r| / max(|r|, atol/rtol))``."""

    passed: bool
    failures: tuple[Failure, ...]
    max_error: Mapping[str, tuple[float, float]]


_TRUE = {"1", "1.0", "true"}
_FALSE = {"0", "0.0", "false"}


def normalize_exact(value: object) -> bool | str:
    """Read a Boolean however a host spells it (``1``/``0``, ``true``/``false`` in any case); else the text.

    Surrounding spaces never count, as in the headers: a CSV written with ``", "`` separators gives
    ``" none"`` for the string ``none``.
    """
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, float, np.integer, np.floating)) and value in (0, 1):
        return bool(value)
    text = str(value)
    folded = text.strip().lower()
    if folded in _TRUE:
        return True
    if folded in _FALSE:
        return False
    return text.strip()


def doubled_columns(path: Path, column_map: Mapping[str, str] | None = None) -> list[str]:
    """The names that head more than one column of the CSV at ``path``, after stripping and ``column_map``.

    pandas renames a repeated header (``time``, ``time.1``), so the header row is read here as data, by the
    same parser (blank lines skipped, no field limit), and an empty cell gets pandas' name ``Unnamed: i``.
    """
    first = pd.read_csv(path, header=None, nrows=1, dtype=str, keep_default_na=False)
    cells = [str(cell) for cell in first.iloc[0]] if len(first) else []
    rename = dict(column_map or {})
    names = [(cell or f"Unnamed: {i}").strip() for i, cell in enumerate(cells)]
    names = [rename.get(name, name) for name in names]
    return sorted({name for name in names if names.count(name) > 1})


def read_host_csv(path: Path, column_map: Mapping[str, str] | None = None) -> pd.DataFrame:
    """Read a host's result CSV with exact float parsing and the standard column names.

    Text cells stay text (``none`` is not turned into a missing value), and ``column_map`` renames host
    columns (``{"fmu.E_tot": "E_tot"}``). A table without a ``time`` column, with two columns of one name
    (as written, after stripping and renaming; see :func:`doubled_columns`), or with a time that is not a
    finite number raises ``ValueError``; the times come back as floats.
    """
    table = pd.read_csv(path, float_precision="round_trip", keep_default_na=False)
    table.columns = [str(c).strip() for c in table.columns]
    if column_map:
        table = table.rename(columns=dict(column_map))
    doubled = sorted(
        set(doubled_columns(path, column_map)) | {str(c) for c in table.columns[table.columns.duplicated()]}
    )
    if doubled:
        raise ValueError(f"{path}: more than one column named {', '.join(doubled)}")
    if "time" not in table.columns:
        raise ValueError(f"{path}: no time column (columns: {list(table.columns)})")
    times = pd.to_numeric(table["time"], errors="coerce").to_numpy(dtype=float)
    if not np.isfinite(times).all():
        raise ValueError(
            f"{path}: a time is not a finite number ({table['time'].iloc[int(np.argmin(np.isfinite(times)))]!r})"
        )
    return table.assign(time=times)


def _align(reference_times: np.ndarray, candidate_times: np.ndarray) -> np.ndarray:
    """For each reference time, the index of the last candidate row within TIME_TOL, or -1."""
    order = np.argsort(candidate_times, kind="stable")
    ordered = candidate_times[order]
    matched = np.full(len(reference_times), -1)
    for i, t in enumerate(reference_times):
        lo = np.searchsorted(ordered, t - TIME_TOL, side="left")
        hi = np.searchsorted(ordered, t + TIME_TOL, side="right")
        if hi > lo:
            matched[i] = int(order[lo:hi].max())
    return matched


def compare(
    reference: pd.DataFrame,
    candidate: pd.DataFrame,
    *,
    real_columns: Sequence[str],
    exact_columns: Sequence[str],
    rtol: float = DEFAULT_RTOL,
    atol: float = DEFAULT_ATOL,
    allow_extra_times: bool = False,
) -> Verdict:
    """Judge ``candidate`` against ``reference`` by the rules in the module docstring."""
    failures: list[Failure] = []
    max_error: dict[str, tuple[float, float]] = {}

    missing_columns = [c for c in ("time", *real_columns, *exact_columns) if c not in candidate.columns]
    failures += [Failure("missing_column", c, None, None, None) for c in missing_columns]
    if "time" in missing_columns:
        return Verdict(False, tuple(failures), max_error)

    reference_times = reference["time"].to_numpy(dtype=float)
    candidate_times = pd.to_numeric(candidate["time"], errors="coerce").to_numpy(dtype=float)
    matched = _align(reference_times, candidate_times)
    missing = [t for i, t in enumerate(reference_times) if matched[i] < 0 and i > 0]
    if missing:
        failures.append(Failure("missing_times", None, float(missing[0]), len(missing), None))
    near_reference = np.isin(_align(candidate_times, reference_times), np.arange(len(reference_times)))
    extra = candidate_times[~near_reference]
    if len(extra) and not allow_extra_times:
        failures.append(Failure("extra_times", None, float(np.min(extra)), None, len(extra)))

    present = matched >= 0
    times = reference_times[present]
    rows = candidate.iloc[matched[present]]
    floor = atol / rtol if rtol > 0 else 1.0
    for name in real_columns:
        if name in missing_columns:
            continue
        r = reference[name].to_numpy(dtype=float)[present]
        c = pd.to_numeric(rows[name], errors="coerce").to_numpy(dtype=float)
        finite = np.isfinite(c)
        if not finite.all():
            k = int(np.argmin(finite))
            failures.append(Failure("non_finite", name, float(times[k]), float(r[k]), rows[name].iloc[k]))
            continue
        error = np.abs(c - r)
        bad = error > atol + rtol * np.abs(r)
        if bad.any():
            k = int(np.argmax(bad))
            failures.append(Failure("mismatch", name, float(times[k]), float(r[k]), float(c[k])))
        if len(error):
            max_error[name] = (float(error.max()), float((error / np.maximum(np.abs(r), floor)).max()))
    for name in exact_columns:
        if name in missing_columns:
            continue
        r_exact = [normalize_exact(v) for v in reference[name].to_numpy()[present]]
        c_exact = [normalize_exact(v) for v in rows[name].to_numpy()]
        for k, (a, b) in enumerate(zip(r_exact, c_exact, strict=True)):
            if a != b or type(a) is not type(b):
                failures.append(Failure("mismatch", name, float(times[k]), a, b))
                break
    return Verdict(not failures, tuple(failures), max_error)


__all__ = [
    "DEFAULT_ATOL",
    "DEFAULT_RTOL",
    "TIME_TOL",
    "Failure",
    "Verdict",
    "compare",
    "doubled_columns",
    "normalize_exact",
    "read_host_csv",
]
