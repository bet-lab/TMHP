"""Receipts: one JSON per host run that says what ran, on what, and which levels it reached."""

from __future__ import annotations

import hashlib

from .compare import Failure, Verdict
from .receipt import LEVELS, PROTOCOL, build_receipt, summary_markdown, validate_receipt

SPEC_KEYS = {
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
}


def _receipt(**overrides: object) -> dict:
    kwargs: dict = {
        "host": {"name": "fmusim", "version": "0.18.0"},
        "path": "fmi2-cs",
        "scenario": "S1",
        "levels": {"L0": "pass", "L1": "pass", "L2": "pass"},
        "run": "local",
        "fmi_version": "2.0",
        "verdict": Verdict(True, (), {"E_tot": (0.0, 0.0)}),
    }
    kwargs.update(overrides)
    return build_receipt(**kwargs)


def test_receipt_has_every_spec_key():
    """A receipt carries every key of spec §5.6, all five levels, and validates clean."""
    receipt = _receipt()
    assert set(receipt) >= SPEC_KEYS
    assert receipt["protocol"] == PROTOCOL == "tmhp-compat/1"
    assert set(receipt["levels"]) == set(LEVELS)
    assert receipt["levels"]["L3"] == "n/a"
    assert {"name", "version", "os", "arch"} <= set(receipt["host"])
    assert {"commit", "version"} <= set(receipt["tmhp"])
    assert receipt["tmhp"]["commit"]
    assert receipt["max_error"] == {"E_tot": {"abs": 0.0, "rel": 0.0}}
    assert validate_receipt(receipt) == []


def test_blocked_level_requires_reason():
    """A blocked level without a reason is not a receipt anyone can act on."""
    receipt = _receipt(levels={"L0": "pass", "L1": "blocked"}, verdict=None)
    assert any("blocked_reason" in problem for problem in validate_receipt(receipt))
    fixed = _receipt(levels={"L0": "pass", "L1": "blocked"}, verdict=None, blocked_reason="no libpython")
    assert validate_receipt(fixed) == []
    assert any(
        "status" in problem for problem in validate_receipt({**fixed, "levels": {**fixed["levels"], "L2": "ok"}})
    )


def test_failed_verdict_cannot_claim_l2_pass():
    """Numerical equivalence cannot pass when the comparison failed."""
    failed = Verdict(False, (Failure("mismatch", "E_tot", 900.0, 1.0, 2.0),), {"E_tot": (1.0, 1.0)})
    receipt = _receipt(verdict=failed)
    assert any("L2" in problem for problem in validate_receipt(receipt))
    assert receipt["verdict"]["failures"][0]["kind"] == "mismatch"


def test_artifact_hash_matches_file(tmp_path):
    """The artifact block names the exact file that ran."""
    fmu = tmp_path / "TmhpAshpbSlave.fmu"
    fmu.write_bytes(b"not really a zip")
    receipt = _receipt(artifact=fmu)
    assert receipt["artifact"] == {
        "file": "TmhpAshpbSlave.fmu",
        "sha256": hashlib.sha256(b"not really a zip").hexdigest(),
        "fmiVersion": "2.0",
    }


def test_summary_lists_one_row_per_receipt():
    """The job summary is one Markdown row per receipt under a fixed header."""
    first = _receipt()
    second = _receipt(host={"name": "OMSimulator", "version": "2.1"}, scenario="S3", levels={"L3": "pass"})
    lines = summary_markdown([first, second]).strip().splitlines()
    assert lines[0] == "| host | version | path | scenario | L0 | L1 | L2 | L3 | L4 | max rel err |"
    assert len(lines) == 4
    assert lines[2].startswith("| fmusim | 0.18.0 | fmi2-cs | S1 | pass | pass | pass | n/a | n/a |")
    assert lines[3].startswith("| OMSimulator | 2.1 | fmi2-cs | S3 |")


def test_l2_pass_needs_a_passing_boolean_verdict():
    """L2 pass stands only on a verdict that says ``passed: true`` with no failures."""
    for verdict in (None, {"passed": "false", "failures": []}, {"passed": True, "failures": [{"kind": "x"}]}):
        receipt = _receipt()
        receipt["verdict"] = verdict
        assert validate_receipt(receipt), verdict


def test_receipt_needs_this_protocol():
    """A receipt of another protocol version is not one this table can read."""
    receipt = _receipt()
    receipt["protocol"] = "tmhp-compat/0"
    assert validate_receipt(receipt)


def test_summary_refuses_an_invalid_receipt():
    """The summary names the bad receipt instead of putting its claims in the table."""
    import pytest

    bad = _receipt()
    bad["verdict"] = None
    with pytest.raises(ValueError, match="S1"):
        summary_markdown([_receipt(), bad])


def test_receipt_lists_the_outputs_the_host_cannot_record():
    """A host that cannot record a signal (OMSimulator skips String outputs) says so in the receipt."""
    assert _receipt()["unrecorded_outputs"] == []
    receipt = _receipt(unrecorded_outputs=("failure_reason",))
    assert receipt["unrecorded_outputs"] == ["failure_reason"]
    assert validate_receipt(receipt) == []
    receipt["unrecorded_outputs"] = ["not_an_output"]
    assert validate_receipt(receipt)


def test_receipt_keeps_the_drivers_notes():
    """A note from the driver (an excused exit crash, say) is kept in the receipt and listed under the summary."""
    assert _receipt()["notes"] == []
    noted = _receipt(host={"name": "OMSimulator", "version": "2.1.3"}, notes=("exited with SIGSEGV after delete",))
    assert noted["notes"] == ["exited with SIGSEGV after delete"]
    assert validate_receipt(noted) == []
    text = summary_markdown([_receipt(), noted])
    table, _, notes = text.partition("\n\n")
    assert len(table.strip().splitlines()) == 4
    assert notes.strip().splitlines() == ["- OMSimulator 2.1.3 fmi2-cs S1: exited with SIGSEGV after delete"]
    assert "\n\n" not in summary_markdown([_receipt()])


def test_receipt_refuses_notes_that_are_not_text():
    """Notes are a list of strings."""
    receipt = _receipt()
    receipt["notes"] = "one note"
    assert validate_receipt(receipt)
    receipt["notes"] = [1]
    assert validate_receipt(receipt)


def test_receipt_records_the_pull_request_head(tmp_path, monkeypatch):
    """In a ``pull_request`` run the checked-out commit is GitHub's merge commit; the PR head is kept beside it."""
    import json

    event = tmp_path / "event.json"
    event.write_text(json.dumps({"pull_request": {"head": {"sha": "a" * 40}}}))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    assert _receipt()["tmhp"]["pull_request_head"] == "a" * 40
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    assert _receipt()["tmhp"]["pull_request_head"] is None
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    event.write_text("not json")
    assert _receipt()["tmhp"]["pull_request_head"] is None
    monkeypatch.delenv("GITHUB_EVENT_PATH")
    assert _receipt()["tmhp"]["pull_request_head"] is None


def test_summary_lists_why_a_run_was_blocked():
    """A blocked receipt's reason is listed under the table, first line only, so the job summary says why."""
    blocked = _receipt(
        host={"name": "fmusim", "version": "unknown"},
        levels={"L0": "blocked", "L1": "blocked", "L2": "blocked", "L3": "blocked"},
        verdict=None,
        blocked_reason="fmusim did not start\nsetup log: curl: (22) 404",
    )
    _, _, notes = summary_markdown([_receipt(), blocked]).partition("\n\n")
    assert notes.strip().splitlines() == ["- fmusim unknown fmi2-cs S1: blocked: fmusim did not start"]
