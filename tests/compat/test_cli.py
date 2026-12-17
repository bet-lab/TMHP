"""The ``python -m tests.compat`` entry point every host driver calls, run as a real subprocess."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

import pandas as pd
import pytest

pytest.importorskip("pythonfmu")

from .receipt import validate_receipt

REPO_ROOT = Path(__file__).resolve().parents[2]


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-W", "ignore", "-m", "tests.compat", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _check(host_csv: Path, receipt: Path) -> subprocess.CompletedProcess[str]:
    return _cli(
        "check",
        "--scenario",
        "S2-3600",
        "--fmi",
        "fmi2",
        "--host-csv",
        str(host_csv),
        "--host",
        "copy",
        "--host-version",
        "0",
        "--path",
        "fmi2-cs",
        "--receipt",
        str(receipt),
    )


def test_cli_check_passes_on_reference_copy(tmp_path):
    """The reference written by the CLI, handed back as a host's output, passes L2 with exit code 0."""
    reference = tmp_path / "reference.csv"
    made = _cli("reference", "--scenario", "S2-3600", "--fmi", "fmi2", "--out", str(reference))
    assert made.returncode == 0, made.stderr
    receipt_path = tmp_path / "receipt.json"
    checked = _check(reference, receipt_path)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    receipt = json.loads(receipt_path.read_text())
    assert receipt["levels"]["L2"] == "pass"
    assert validate_receipt(receipt) == []


def test_cli_check_fails_on_perturbed_copy(tmp_path):
    """One electricity value off by a relative 1e-6 fails L2 with exit code 1 and says where."""
    reference = tmp_path / "reference.csv"
    assert _cli("reference", "--scenario", "S2-3600", "--fmi", "fmi2", "--out", str(reference)).returncode == 0
    table = pd.read_csv(reference, float_precision="round_trip")
    row = int((table["E_tot"] > 0).idxmax())
    table.loc[row, "E_tot"] *= 1 + 1e-6
    host = tmp_path / "host.csv"
    table.to_csv(host, index=False)
    receipt_path = tmp_path / "receipt.json"
    checked = _check(host, receipt_path)
    assert checked.returncode == 1
    receipt = json.loads(receipt_path.read_text())
    assert receipt["levels"]["L2"] == "fail"
    assert receipt["verdict"]["failures"][0]["column"] == "E_tot"
    assert "E_tot" in checked.stdout


@pytest.mark.parametrize("text", ["", "E_tot\n1.0\n", 'time,E_tot\n0,"1\n', "time, time,E_tot\n0,0,1\n"])
def test_cli_check_writes_a_failed_receipt_for_an_unreadable_csv(tmp_path, text):
    """An empty, timeless, broken or doubly named CSV fails L2 in a fresh receipt; an earlier passing one does not survive."""
    host = tmp_path / "host.csv"
    host.write_text(text)
    receipt_path = tmp_path / "receipt.json"
    receipt_path.write_text(json.dumps({"levels": {"L2": "pass"}}))
    checked = _check(host, receipt_path)
    assert checked.returncode == 1, checked.stdout + checked.stderr
    receipt = json.loads(receipt_path.read_text())
    assert receipt["levels"]["L2"] == "fail"
    assert receipt["verdict"]["failures"][0]["kind"] == "unreadable"
    assert validate_receipt(receipt) == []


def _strict_json(text: str) -> dict[str, object]:
    """Parse ``text`` as standard JSON, where ``NaN`` and ``Infinity`` are not values."""

    def refuse(constant: str) -> NoReturn:
        raise ValueError(f"{constant} is not JSON")

    parsed: dict[str, object] = json.loads(text, parse_constant=refuse)
    return parsed


@pytest.mark.parametrize("bad", ["x", "inf", "nan"])
def test_cli_check_fails_a_table_whose_time_is_not_a_finite_number(tmp_path, bad):
    """A time cell that is not a finite number makes the table unreadable, in a receipt any JSON reader takes."""
    reference = tmp_path / "reference.csv"
    assert _cli("reference", "--scenario", "S2-3600", "--fmi", "fmi2", "--out", str(reference)).returncode == 0
    table = pd.read_csv(reference, float_precision="round_trip")
    table["time"] = table["time"].astype(object)
    table.loc[2, "time"] = bad
    host = tmp_path / "host.csv"
    table.to_csv(host, index=False)
    receipt_path = tmp_path / "receipt.json"
    checked = _check(host, receipt_path)
    assert checked.returncode == 1, checked.stdout + checked.stderr
    verdict = _strict_json(receipt_path.read_text())["verdict"]
    assert isinstance(verdict, dict)
    assert [f["kind"] for f in verdict["failures"]] == ["unreadable"]


@pytest.mark.parametrize("lead", ["", "\n"])
def test_cli_check_refuses_a_table_that_names_a_column_twice(tmp_path, lead):
    """A second ``E_tot`` column makes the table ambiguous: it is unreadable even though the first copy matches,
    also after a blank first line, which pandas skips."""
    reference = tmp_path / "reference.csv"
    assert _cli("reference", "--scenario", "S2-3600", "--fmi", "fmi2", "--out", str(reference)).returncode == 0
    header, *rows = reference.read_text().splitlines()
    host = tmp_path / "host.csv"
    host.write_text(lead + "\n".join([f"{header},E_tot", *(f"{row},0.0" for row in rows)]) + "\n")
    receipt_path = tmp_path / "receipt.json"
    checked = _check(host, receipt_path)
    assert checked.returncode == 1, checked.stdout + checked.stderr
    receipt = json.loads(receipt_path.read_text())
    assert [f["kind"] for f in receipt["verdict"]["failures"]] == ["unreadable"]


def test_cli_check_refuses_a_column_map_that_names_a_second_time_column(tmp_path):
    """A map that renames pandas' name for an empty header cell to ``time`` gives two time columns: unreadable."""
    host = tmp_path / "host.csv"
    host.write_text("time,,E_tot\n0,1,2\n")
    column_map = tmp_path / "map.json"
    column_map.write_text(json.dumps({"Unnamed: 1": "time"}))
    receipt_path = tmp_path / "receipt.json"
    checked = _cli(
        "check", "--scenario", "S2-3600", "--fmi", "fmi2", "--host-csv", str(host), "--host", "copy",
        "--host-version", "0", "--path", "fmi2-cs", "--receipt", str(receipt_path), "--column-map", str(column_map),
    )  # fmt: skip
    assert checked.returncode == 1, checked.stdout + checked.stderr
    receipt = json.loads(receipt_path.read_text())
    assert [f["kind"] for f in receipt["verdict"]["failures"]] == ["unreadable"]


def test_cli_check_reads_a_header_field_longer_than_the_csv_modules_limit(tmp_path):
    """An extra column whose name is longer than the csv module's field limit is read like any other."""
    reference = tmp_path / "reference.csv"
    assert _cli("reference", "--scenario", "S2-3600", "--fmi", "fmi2", "--out", str(reference)).returncode == 0
    header, *rows = reference.read_text().splitlines()
    host = tmp_path / "host.csv"
    host.write_text("\n".join([f"{header},{'x' * 131_073}", *(f"{row},0.0" for row in rows)]) + "\n")
    receipt_path = tmp_path / "receipt.json"
    checked = _check(host, receipt_path)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert json.loads(receipt_path.read_text())["levels"]["L2"] == "pass"


def test_cli_summary_exits_nonzero_on_an_invalid_receipt(tmp_path):
    """``summary`` refuses a receipt whose L2 pass has no verdict behind it."""
    reference = tmp_path / "reference.csv"
    assert _cli("reference", "--scenario", "S2-3600", "--fmi", "fmi2", "--out", str(reference)).returncode == 0
    receipt_path = tmp_path / "receipt.json"
    assert _check(reference, receipt_path).returncode == 0
    receipt = json.loads(receipt_path.read_text())
    receipt["verdict"] = None
    receipt_path.write_text(json.dumps(receipt))
    summarized = _cli("summary", str(receipt_path))
    assert summarized.returncode != 0
    assert "verdict" in summarized.stderr
