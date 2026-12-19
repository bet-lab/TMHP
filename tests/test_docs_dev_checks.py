"""The Development checks page runs what CI runs.

``docs/source/contributing/dev-checks.rst`` lists the lint, type, test and
documentation commands of ``.github/workflows/tests.yml`` and the local runner
``scripts/ci-local.sh``. A step renamed, a path added to the lint or a coverage
floor moved in the workflow must be moved on the page too.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PAGE = REPO_ROOT / "docs" / "source" / "contributing" / "dev-checks.rst"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "tests.yml"
CI_LOCAL = REPO_ROOT / "scripts" / "ci-local.sh"


def _one_line(command: str) -> str:
    return " ".join(command.replace("\\\n", " ").split())


def _bash_blocks(text: str) -> list[list[str]]:
    """The commands of each ``code-block:: bash``, a backslash continuation joined to its line."""
    blocks = re.findall(r"^\.\. code-block:: bash\n\n((?:   [^\n]*\n|\n)+)", text, re.MULTILINE)
    return [[_one_line(c) for c in re.split(r"(?<!\\)\n", block.strip()) if c.strip()] for block in blocks]


def _workflow_commands() -> set[str]:
    """Every command a ``run:`` step of the tests workflow executes, folded onto one line."""
    text = WORKFLOW.read_text(encoding="utf-8")
    commands = {_one_line(m) for m in re.findall(r"^\s+run: (?!\|)(.+)$", text, re.MULTILINE)}
    for block in re.findall(r"^(\s+)run: \|\n((?:\1  .*\n)+)", text, re.MULTILINE):
        commands.add(_one_line(block[1]))
    return commands


def test_the_page_runs_the_workflow_commands() -> None:
    blocks = _bash_blocks(PAGE.read_text(encoding="utf-8"))
    runner, checks, coverage, docs, browser = blocks
    assert runner == ["scripts/ci-local.sh", "scripts/ci-local.sh --docs"]
    workflow = _workflow_commands()
    # The install step of the test matrix, then the static analysis and the plain pytest step.
    for command in checks:
        assert command in workflow, command
    # The 3.12 step sets COVERAGE_CORE in its environment; the page sets it on the command line.
    (coverage_command,) = coverage
    assert coverage_command.removeprefix("COVERAGE_CORE=sysmon ") in workflow
    assert "COVERAGE_CORE: sysmon" in WORKFLOW.read_text(encoding="utf-8")
    assert docs[1] in workflow
    assert docs[0] == "uv sync --group docs --locked" and docs[0] in workflow
    # CI installs the browser with its system libraries; locally the browser alone.
    assert browser == ["uv run scripts/check_docs_ui.py --install chromium"]
    assert "uv run scripts/check_docs_ui.py --install chromium-with-deps" in workflow


def test_the_local_runner_takes_the_options_and_floor_the_page_names() -> None:
    page = " ".join(PAGE.read_text(encoding="utf-8").split())
    script = CI_LOCAL.read_text(encoding="utf-8")
    for option in ("--docs", "--no-sync"):
        assert f"``{option}``" in page
        assert f"{option})" in script, option
    floor = re.search(r"requires (\d+) percent", page).group(1)
    assert f"--cov-fail-under={floor}" in script
    assert f"--cov-fail-under={floor}" in _one_line(WORKFLOW.read_text(encoding="utf-8"))


def test_the_install_page_points_to_the_checks() -> None:
    install = (REPO_ROOT / "docs" / "source" / "getting-started" / "installation.rst").read_text(encoding="utf-8")
    assert ":doc:`/contributing/dev-checks`" in install
    assert "ruff check" not in install and "check_docs_ui" not in install
