"""What every host driver shares: the FMU it runs must be built from the checkout the receipt names."""

from __future__ import annotations

from pathlib import Path

import pytest

from .hosts import _common


@pytest.fixture
def builds(monkeypatch):
    """Record builds instead of running PythonFMU; each build writes a new archive."""
    built: list[str] = []

    def fake_build(fmi, dest: Path) -> Path:
        built.append(fmi)
        archive = dest / _common.FMU_NAMES[fmi]
        archive.write_bytes(f"build {len(built)}".encode())
        return archive

    monkeypatch.setattr(_common, "_build", fake_build)
    return built


def test_build_fmu_for_reuses_an_archive_only_while_its_fingerprint_holds(tmp_path, monkeypatch, builds):
    """Four scenarios of one job share one build; a changed adapter, builder or platform builds again."""
    monkeypatch.setattr(_common, "fmu_fingerprint", lambda fmi: "A")
    _common.build_fmu_for("fmi2", tmp_path)
    _common.build_fmu_for("fmi2", tmp_path)
    assert builds == ["fmi2"]
    monkeypatch.setattr(_common, "fmu_fingerprint", lambda fmi: "B")
    _common.build_fmu_for("fmi2", tmp_path)
    assert builds == ["fmi2", "fmi2"]


def test_an_archive_without_a_fingerprint_is_rebuilt(tmp_path, monkeypatch, builds):
    """An archive of unknown origin in the output folder is not trusted."""
    (tmp_path / _common.FMU_NAMES["fmi3"]).write_bytes(b"from somewhere else")
    monkeypatch.setattr(_common, "fmu_fingerprint", lambda fmi: "A")
    archive = _common.build_fmu_for("fmi3", tmp_path)
    assert builds == ["fmi3"]
    assert archive.read_bytes() == b"build 1"


def test_fingerprint_follows_the_adapter_source(tmp_path, monkeypatch):
    """Editing the adapter script the archive wraps changes the fingerprint."""
    pytest.importorskip("pythonfmu")
    script = tmp_path / "fmu.py"
    script.write_text("first = 1\n")
    monkeypatch.setitem(_common.FMU_SCRIPTS, "fmi2", str(script))
    before = _common.fmu_fingerprint("fmi2")
    script.write_text("first = 2\n")
    assert _common.fmu_fingerprint("fmi2") != before
