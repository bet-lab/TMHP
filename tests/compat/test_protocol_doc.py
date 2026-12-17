"""The public protocol page states the numbers and names the protocol code uses, so neither drifts alone."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.compat.compare import DEFAULT_ATOL, DEFAULT_RTOL
from tests.compat.receipt import LEVELS, PROTOCOL
from tests.compat.scenarios import SCENARIOS

DOC = Path(__file__).resolve().parents[2] / "docs" / "source" / "integrations" / "compatibility.rst"


@pytest.fixture(scope="module")
def text() -> str:
    """The protocol page source."""
    return DOC.read_text(encoding="utf-8")


def test_protocol_doc_states_comparator_tolerances(text: str) -> None:
    """The page gives ``rtol = …`` and ``atol = …`` once each, equal to the comparator's defaults."""
    for name, value in (("rtol", DEFAULT_RTOL), ("atol", DEFAULT_ATOL)):
        stated = re.findall(rf"\b{name} = ([0-9.eE+-]+)", text)
        assert stated, f"the page does not state {name}"
        assert {float(v) for v in stated} == {value}, f"{name} on the page {stated} != {value}"


def test_protocol_doc_lists_every_level_and_scenario(text: str) -> None:
    """Every compatibility level and every scenario id appears on the page."""
    missing = [name for name in (*LEVELS, *SCENARIOS) if re.search(rf"\b{re.escape(name)}\b", text) is None]
    assert not missing, f"not on the protocol page: {missing}"


def test_protocol_doc_names_receipt_protocol(text: str) -> None:
    """The page names the receipt protocol identifier the receipts carry."""
    assert f"``{PROTOCOL}``" in text
