"""The host-agnostic comparator: what counts as the same output, whatever the host wrote."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from .compare import DEFAULT_ATOL, DEFAULT_RTOL, TIME_TOL, compare, normalize_exact, read_host_csv
from .scenarios import OUTPUTS_EXACT, OUTPUTS_REAL

REAL = list(OUTPUTS_REAL)
EXACT = list(OUTPUTS_EXACT)


def _table(rows: int = 6, step: float = 900.0, seed: int = 0) -> pd.DataFrame:
    """A reference-shaped table: t = 0 and five step ends, nonzero reals, mixed booleans."""
    rng = np.random.default_rng(seed)
    data: dict[str, object] = {"time": np.arange(rows) * step}
    for name in REAL:
        data[name] = rng.uniform(1.0, 3000.0, rows)
    data["hp_is_on"] = [bool(i % 2) for i in range(rows)]
    data["converged"] = [True] * rows
    data["failure_reason"] = ["none"] * rows
    return pd.DataFrame(data)


def _compare(reference: pd.DataFrame, candidate: pd.DataFrame, **kwargs: object):
    return compare(reference, candidate, real_columns=REAL, exact_columns=EXACT, **kwargs)  # type: ignore[arg-type]


def test_identical_tables_pass():
    """A host that writes the reference back passes with no failures."""
    reference = _table()
    verdict = _compare(reference, reference.copy())
    assert verdict.passed
    assert verdict.failures == ()
    assert verdict.max_error["E_tot"] == (0.0, 0.0)


def test_column_order_does_not_matter():
    """Hosts order their columns as they like."""
    reference = _table()
    assert _compare(reference, reference[reference.columns[::-1]]).passed


def test_initial_row_is_optional():
    """Some hosts record the initial outputs at t = 0 and some do not; both pass."""
    reference = _table()
    assert _compare(reference, reference.iloc[1:]).passed


def test_missing_step_row_fails():
    """A host that skips a step end is caught, with the first missing time."""
    reference = _table()
    verdict = _compare(reference, reference.drop(index=2))
    assert not verdict.passed
    (failure,) = verdict.failures
    assert failure.kind == "missing_times"
    assert failure.time == 1800.0


def test_extra_rows_fail_unless_allowed():
    """Rows between communication points fail unless the driver says the host writes them."""
    reference = _table()
    extra = pd.concat([reference, reference.iloc[[1]].assign(time=450.0)]).sort_values("time")
    verdict = _compare(reference, extra)
    assert [f.kind for f in verdict.failures] == ["extra_times"]
    assert verdict.failures[0].time == 450.0
    assert _compare(reference, extra, allow_extra_times=True).passed


def test_time_jitter_within_tolerance_aligns():
    """Accumulated round-off such as 899.9999995 is the same communication point; 1e-5 s off is not."""
    reference = _table()
    signs = np.where(np.arange(len(reference)) % 2 == 0, 1.0, -1.0)
    assert _compare(reference, reference.assign(time=reference["time"] + 5e-7 * signs)).passed
    shifted = _compare(reference, reference.assign(time=reference["time"] + 1e-5 * signs))
    assert [f.kind for f in shifted.failures][:1] == ["missing_times"]


def test_real_mismatch_reports_first_time_and_values():
    """A relative error of 1e-6 is a mismatch, reported with the column, time and both values."""
    reference = _table()
    candidate = reference.copy()
    candidate.loc[3, "E_tot"] *= 1 + 1e-6
    candidate.loc[4, "E_tot"] *= 1 + 1e-6
    verdict = _compare(reference, candidate)
    (failure,) = verdict.failures
    assert (failure.kind, failure.column, failure.time) == ("mismatch", "E_tot", 2700.0)
    assert failure.reference == reference.loc[3, "E_tot"]
    assert failure.candidate == candidate.loc[3, "E_tot"]
    assert verdict.max_error["E_tot"][1] == pytest.approx(1e-6, rel=1e-3)


def test_nan_candidate_is_non_finite():
    """NaN or an empty cell is not a value; it fails as non-finite, not as a mismatch."""
    reference = _table()
    candidate = reference.copy()
    candidate.loc[2, "cop_sys"] = np.nan
    verdict = _compare(reference, candidate)
    (failure,) = verdict.failures
    assert (failure.kind, failure.column, failure.time) == ("non_finite", "cop_sys", 1800.0)


def test_booleans_normalize_across_host_spellings():
    """0/1, true/false and True/False are the same Boolean output."""
    reference = _table()
    for on, off in ((1, 0), ("true", "false"), ("True", "False"), ("1", "0"), (1.0, 0.0)):
        candidate = reference.copy()
        candidate["hp_is_on"] = [on if v else off for v in reference["hp_is_on"]]
        candidate["converged"] = on
        assert _compare(reference, candidate).passed, (on, off)
    assert normalize_exact("TRUE") is True
    assert normalize_exact(np.False_) is False
    assert normalize_exact("none") == "none"
    flipped = reference.assign(hp_is_on=~reference["hp_is_on"])
    assert [f.kind for f in _compare(reference, flipped).failures] == ["mismatch"]


def test_failure_reason_with_comma_round_trips(tmp_path):
    """A reason holding a comma and quotes survives a CSV written by a host and read back."""
    reference = _table()
    reference.loc[2, "failure_reason"] = 'a, "b"'
    path = tmp_path / "host.csv"
    reference.to_csv(path, index=False)
    candidate = read_host_csv(path)
    assert candidate.loc[2, "failure_reason"] == 'a, "b"'
    assert _compare(reference, candidate).passed


def test_property_tolerance_boundary():
    """Within the tolerance always passes and ten times outside always fails, across magnitudes and signs.

    Each of 200 seeded tables has reals spread from 1e-3 to 1e4 in both signs, plus exact zeros: a
    perturbation of half the tolerance ``atol + rtol·|r|`` must pass, one exactly at ``atol`` on a zero
    reference must pass (the bound is inclusive), and ten times the tolerance must fail.
    """
    rng = np.random.default_rng(20261217)
    for _ in range(200):
        reference = _table(rows=8, seed=int(rng.integers(1 << 31)))
        for name in REAL:
            values = rng.choice([-1.0, 1.0], 8) * 10.0 ** rng.uniform(-3.0, 4.0, 8)
            values[0] = 0.0
            reference[name] = values
        tolerance = DEFAULT_ATOL + DEFAULT_RTOL * reference[REAL].abs()
        signs = rng.choice([-1.0, 1.0], tolerance.shape)
        inside = reference.copy()
        inside[REAL] = reference[REAL] + 0.5 * tolerance * signs
        inside.loc[0, REAL] = DEFAULT_ATOL
        assert _compare(reference, inside).passed
        outside = reference.copy()
        outside[REAL] = reference[REAL] + 10.0 * tolerance * signs
        assert {f.column for f in _compare(reference, outside).failures} == set(REAL)


def test_read_host_csv_renames_and_requires_time(tmp_path):
    """Host column names map onto the standard names, and a file without time is refused."""
    path = tmp_path / "host.csv"
    pd.DataFrame({"Time": [0.0, 900.0], "fmu.E_tot": [1.0, 2.0]}).to_csv(path, index=False)
    table = read_host_csv(path, {"Time": "time", "fmu.E_tot": "E_tot"})
    assert list(table.columns) == ["time", "E_tot"]
    assert table["E_tot"].tolist() == [1.0, 2.0]
    with pytest.raises(ValueError, match="time"):
        read_host_csv(path)
    assert TIME_TOL == 1e-6


def test_strings_ignore_the_spaces_around_them(tmp_path):
    """A CSV written with ``", "`` separators gives ``" none"``; like a header or a Boolean it reads as ``none``."""
    reference = _table()
    path = tmp_path / "host.csv"
    reference.to_csv(path, index=False, sep=",", float_format=lambda v: repr(float(v)))
    path.write_text(path.read_text().replace(",", ", "))
    candidate = read_host_csv(path)
    assert candidate["failure_reason"].iloc[0] == " none"
    assert _compare(reference, candidate).passed
    assert normalize_exact(" none ") == "none"
    assert normalize_exact(" a, b ") == "a, b"
    wrong = reference.assign(failure_reason=[" other"] * len(reference))
    assert [f.kind for f in _compare(reference, wrong).failures] == ["mismatch"]
