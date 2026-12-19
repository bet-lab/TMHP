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
    return _cli(*_check_args(host_csv, receipt))


def _check_args(host_csv: Path, receipt: Path) -> tuple[str, ...]:
    return (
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


def test_cli_check_leaves_out_an_output_the_host_cannot_record(tmp_path):
    """``--unrecorded failure_reason`` compares the rest and names the omission in the receipt."""
    reference = tmp_path / "reference.csv"
    assert _cli("reference", "--scenario", "S2-3600", "--fmi", "fmi2", "--out", str(reference)).returncode == 0
    host = tmp_path / "host.csv"
    pd.read_csv(reference, keep_default_na=False).drop(columns=["failure_reason"]).to_csv(host, index=False)
    receipt_path = tmp_path / "receipt.json"
    assert _check(host, receipt_path).returncode == 1  # without the option the column is missing
    checked = _cli(*_check_args(host, receipt_path), "--unrecorded", "failure_reason")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    receipt = json.loads(receipt_path.read_text())
    assert receipt["levels"]["L2"] == "pass"
    assert receipt["unrecorded_outputs"] == ["failure_reason"]


def test_cli_check_replays_the_inputs_the_host_delivered(tmp_path):
    """With ``--replay-inputs`` the reference is driven by the host's inputs, not the scenario's."""
    from .scenarios import SCENARIOS, native_reference

    scenario = SCENARIOS["S2-3600"]
    delivered = scenario.inputs.assign(T0=scenario.inputs["T0"] - 3.0)
    inputs = tmp_path / "delivered.csv"
    delivered.to_csv(inputs, index=False, float_format=lambda v: repr(float(v)))
    host = tmp_path / "host.csv"
    native_reference(scenario, "fmi2", inputs=delivered).to_csv(
        host, index=False, float_format=lambda v: repr(float(v))
    )
    receipt_path = tmp_path / "receipt.json"
    assert _check(host, receipt_path).returncode == 1  # judged against the scenario's own inputs
    replayed = _cli(*_check_args(host, receipt_path), "--replay-inputs", str(inputs))
    assert replayed.returncode == 0, replayed.stdout + replayed.stderr
    assert json.loads(receipt_path.read_text())["levels"]["L2"] == "pass"


@pytest.mark.parametrize(
    "change", ["refused", "truncated", "missing_column", "non_numeric", "rejected_value", "doubled_column"]
)
def test_cli_check_fails_an_invalid_replay_in_its_receipt(tmp_path, change):
    """A replay table off the scenario's grid, incomplete, or with values the model refuses or rejects fails L2."""
    from .scenarios import INPUTS, SCENARIOS, native_reference

    scenario = SCENARIOS["S2-3600"]
    delivered = scenario.inputs[["time", *INPUTS]].copy()
    if change == "refused":
        delivered.loc[2, "RH_out"] = 85.0  # a humidity in percent
    elif change == "truncated":
        delivered = delivered.iloc[:1]  # one step of six
    elif change == "missing_column":
        delivered = delivered.drop(columns="T_sup_w")
    elif change == "rejected_value":
        delivered.loc[2, "T_sup_w"] = 283.15  # a mains temperature in kelvin, which the model's input check rejects
    elif change == "doubled_column":
        delivered.insert(len(delivered.columns), "T_sup_w", 283.15, allow_duplicates=True)  # which one ran?
    else:
        delivered["T0"] = delivered["T0"].astype(object)
        delivered.loc[1, "T0"] = "warm"
    inputs = tmp_path / "delivered.csv"
    delivered.to_csv(inputs, index=False)
    host = tmp_path / "host.csv"
    matching = scenario.inputs.iloc[:1] if change == "truncated" else None  # outputs that match the short replay
    native_reference(scenario, "fmi2", inputs=matching).to_csv(host, index=False, float_format=lambda v: repr(float(v)))
    receipt_path = tmp_path / "receipt.json"
    done = _cli(*_check_args(host, receipt_path), "--replay-inputs", str(inputs))
    assert done.returncode == 1, done.stdout + done.stderr
    receipt = json.loads(receipt_path.read_text())
    assert receipt["levels"]["L2"] == "fail"
    assert [f["kind"] for f in receipt["verdict"]["failures"]] == ["invalid_replay"]
    assert validate_receipt(receipt) == []


def test_cli_check_names_an_unreadable_table_when_the_replay_is_missing_too(tmp_path):
    """A host whose result cannot be read leaves no replay; the receipt names both, the table first."""
    host = tmp_path / "host.csv"
    host.write_text("time,E_tot\nx,1.0\n")
    receipt_path = tmp_path / "receipt.json"
    done = _cli(*_check_args(host, receipt_path), "--replay-inputs", str(tmp_path / "never-written.csv"))
    assert done.returncode == 1, done.stdout + done.stderr
    receipt = json.loads(receipt_path.read_text())
    assert [f["kind"] for f in receipt["verdict"]["failures"]] == ["unreadable", "invalid_replay"]
    assert validate_receipt(receipt) == []


def test_cli_check_writes_each_note_into_the_receipt(tmp_path):
    """``--note`` (repeatable) puts the driver's notes in the receipt without changing any level."""
    reference = tmp_path / "reference.csv"
    assert _cli("reference", "--scenario", "S2-3600", "--fmi", "fmi2", "--out", str(reference)).returncode == 0
    receipt_path = tmp_path / "receipt.json"
    checked = _cli(*_check_args(reference, receipt_path), "--note", "first", "--note", "second")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    receipt = json.loads(receipt_path.read_text())
    assert receipt["notes"] == ["first", "second"]
    assert receipt["levels"]["L2"] == "pass"


def test_cli_check_reads_a_table_written_with_comma_space_separators(tmp_path):
    """A manual host that writes ``", "`` between cells passes: no cell is judged by its leading space."""
    reference = tmp_path / "reference.csv"
    assert _cli("reference", "--scenario", "S2-3600", "--fmi", "fmi2", "--out", str(reference)).returncode == 0
    host = tmp_path / "host.csv"
    host.write_text(reference.read_text().replace(",", ", "))
    receipt_path = tmp_path / "receipt.json"
    checked = _check(host, receipt_path)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert json.loads(receipt_path.read_text())["levels"]["L2"] == "pass"


def test_cli_check_allows_extra_times_only_when_asked(tmp_path):
    """The row a host writes at the end of S3's refused step (11700 s) fails unless ``--allow-extra-times``.

    The receipt says when extra rows were allowed, so a pass on those terms reads as such.
    """
    reference = tmp_path / "reference.csv"
    assert _cli("reference", "--scenario", "S3", "--fmi", "fmi2", "--out", str(reference)).returncode == 0
    table = pd.read_csv(reference, float_precision="round_trip", keep_default_na=False)
    host = tmp_path / "host.csv"
    pd.concat([table, table.iloc[[-1]].assign(time=11700.0)]).to_csv(
        host, index=False, float_format=lambda v: repr(float(v))
    )
    receipt_path = tmp_path / "receipt.json"
    args = list(_check_args(host, receipt_path))
    args[args.index("--scenario") + 1] = "S3"
    strict = _cli(*args)
    assert strict.returncode == 1, strict.stdout + strict.stderr
    receipt = json.loads(receipt_path.read_text())
    assert [f["kind"] for f in receipt["verdict"]["failures"]] == ["extra_times"]
    assert receipt["verdict"]["extra_times_allowed"] is False
    allowed = _cli(*args, "--allow-extra-times")
    assert allowed.returncode == 0, allowed.stdout + allowed.stderr
    receipt = json.loads(receipt_path.read_text())
    assert receipt["levels"]["L2"] == "pass"
    assert receipt["verdict"]["extra_times_allowed"] is True
    assert validate_receipt(receipt) == []
