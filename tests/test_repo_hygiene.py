"""The public repository links to no internal workspace, and its docs cite no file it lacks."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = (".py", ".rst", ".md", ".txt", ".json", ".toml", ".yml", ".yaml", ".cfg", ".js", ".css", ".html")
# A link into the lab's own workspace; the repository is public.
INTERNAL_LINK = re.compile(r"https?://(?:[\w-]+\.)*notion\.(?:so|site|com)\b", re.IGNORECASE)
# Paths the pages and docstrings once cited that the repository does not carry.
UNCARRIED_PATHS = ("docs/audits", "references/fan_model")


def _tracked_files() -> list[str]:
    try:
        out = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "ls-files"], check=True, capture_output=True, text=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [p for p in out.splitlines() if p.endswith(TEXT_SUFFIXES) and (REPO_ROOT / p).is_file()]


def _lines(path: str) -> list[str]:
    try:
        return (REPO_ROOT / path).read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        return []


def test_no_tracked_file_links_to_an_internal_workspace() -> None:
    hits = [
        f"{path}:{no}"
        for path in _tracked_files()
        for no, line in enumerate(_lines(path), 1)
        if INTERNAL_LINK.search(line)
    ]
    assert not hits, hits


def test_pages_and_docstrings_cite_no_file_the_repository_lacks() -> None:
    hits = [
        f"{path}:{no}: {cited}"
        for path in _tracked_files()
        if path.startswith(("docs/source/", "src/tmhp/"))
        for no, line in enumerate(_lines(path), 1)
        for cited in UNCARRIED_PATHS
        if cited in line
    ]
    assert not hits, hits
