"""The Development checks page runs what CI runs.

``docs/source/contributing/dev-checks.rst`` lists every command of ``.github/workflows/tests.yml``, in the
workflow's order, apart from the steps named in ``NOT_ON_PAGE``, and says what the local runner
``scripts/ci-local.sh`` runs. A step added, removed, renamed or reordered in the workflow, a path added to the
lint or a coverage floor moved must be moved on the page too, and a command left out of the page fails here.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
PAGE = REPO_ROOT / "docs" / "source" / "contributing" / "dev-checks.rst"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "tests.yml"
CI_LOCAL = REPO_ROOT / "scripts" / "ci-local.sh"

#: Workflow steps (job, step name) whose commands the page does not list, and why.
NOT_ON_PAGE = {
    ("test-scope", "Decide whether full pytest matrix is needed"): "decides whether CI runs the test matrix",
    ("test", "Verify matrix interpreter"): "compares the interpreter with the CI matrix entry",
    ("docs", "Use restored cycle grid"): "reuses the cycle grid CI cached",
}
#: The static-analysis job installs the dev group alone. The page installs once for the lint and the tests, so
#: it writes the test job's install, with the integrations extra, in that place.
LINT_INSTALL = ("lint-type", "Install project (dev group, lockfile pinned)")
TEST_INSTALL = ("test", "Install project (dev group + integrations extra, lockfile pinned)")


def _one_line(command: str) -> str:
    return " ".join(command.replace("\\\n", " ").split())


def _commands(run: str) -> list[str]:
    """The commands of a ``run:`` block, a backslash continuation joined to its line."""
    return [_one_line(line) for line in run.replace("\\\n", " ").splitlines() if line.strip()]


def _bash_blocks(text: str) -> list[list[str]]:
    """The commands of each ``code-block:: bash``, a backslash continuation joined to its line."""
    blocks = re.findall(r"^\.\. code-block:: bash\n\n((?:   [^\n]*\n|\n)+)", text, re.MULTILINE)
    return [[_one_line(c) for c in re.split(r"(?<!\\)\n", block.strip()) if c.strip()] for block in blocks]


def _workflow() -> dict[str, Any]:
    loaded = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _run_steps() -> list[tuple[tuple[str, str], dict[str, Any]]]:
    """Every step of the workflow that runs commands, as ((job, step name), step), in the file's order."""
    return [
        ((job, step["name"]), step)
        for job, spec in _workflow()["jobs"].items()
        for step in spec["steps"]
        if "run" in step
    ]


def _command_of(key: tuple[str, str]) -> str:
    (step,) = [step for found, step in _run_steps() if found == key]
    (command,) = _commands(step["run"])
    return command


def _page_form(key: tuple[str, str], step: dict[str, Any], command: str) -> str:
    """The command as the page writes it."""
    if key == LINT_INSTALL:
        assert command == "uv sync --group dev --locked", command
        return _command_of(TEST_INSTALL)
    # The 3.12 step sets COVERAGE_CORE in its environment; the page sets it on the command line.
    prefix = "".join(f"{name}={value} " for name, value in step.get("env", {}).items())
    # CI installs the browser with its system libraries; locally the browser alone.
    return prefix + command.replace("--install chromium-with-deps", "--install chromium")


def _workflow_sequence() -> list[str]:
    """The workflow's commands in its order, the steps the page leaves out skipped, each as the page writes it."""
    return [
        _page_form(key, step, command)
        for key, step in _run_steps()
        if key not in NOT_ON_PAGE
        for command in _commands(step["run"])
    ]


def _ci_local_steps() -> list[tuple[str, str]]:
    """The (name, command) of each ``run_step`` of the local runner, in the script's order."""
    script = CI_LOCAL.read_text(encoding="utf-8")
    paths = re.search(r"^lint_paths=\((.+)\)$", script, re.MULTILINE).group(1)
    joined = script.replace("\\\n", " ").replace('"${lint_paths[@]}"', paths)
    steps = re.findall(r'^\s*run_step "([^"]+)" (.+)$', joined, re.MULTILINE)
    return [(name, _one_line(command)) for name, command in steps]


def test_the_page_runs_the_workflow_commands_in_order() -> None:
    blocks = _bash_blocks(PAGE.read_text(encoding="utf-8"))
    runner, *checks = blocks
    assert runner == ["scripts/ci-local.sh", "scripts/ci-local.sh --docs"]
    steps = {key for key, _ in _run_steps()}
    assert set(NOT_ON_PAGE) <= steps, set(NOT_ON_PAGE) - steps
    assert {LINT_INSTALL, TEST_INSTALL} <= steps
    # Every command, none left out or added, in the workflow's order.
    page = [command for block in checks for command in block]
    assert page == _workflow_sequence()
    assert "COVERAGE_CORE=sysmon uv run pytest" in " ".join(page)


def test_the_local_runner_runs_what_the_page_says() -> None:
    page_text = PAGE.read_text(encoding="utf-8")
    page = " ".join(page_text.split())
    script = CI_LOCAL.read_text(encoding="utf-8")
    for option in ("--docs", "--no-sync"):
        assert f"``{option}``" in page
        assert f"{option})" in script, option
    # It installs the environment and runs Ruff, the format check, mypy and pytest with the 3.12 floor.
    assert (
        "installs the environment and runs Ruff, the format check, mypy and pytest, in that order; pytest runs "
        "with the coverage floor of the Python 3.12 step" in page
    )
    _, lint, tests, coverage, docs, browser = _bash_blocks(page_text)
    steps = _ci_local_steps()
    names = [name for name, _ in steps]
    assert names == ["sync", "ruff-check", "ruff-format", "mypy", "pytest", "sync-docs", "docs", "docs-ui"]
    commands = dict(steps)
    assert [commands[name] for name in names[:4]] == lint
    assert commands["sync"] == tests[2]
    (coverage_command,) = coverage
    assert commands["pytest"] == coverage_command.removeprefix("COVERAGE_CORE=sysmon ")
    # With --docs it builds and checks the docs as the page does.
    assert commands["docs"] == docs[1] and [commands["docs-ui"]] == browser
    floor = re.search(r"requires at least (\d+) % coverage", page).group(1)
    assert f"--cov-fail-under={floor}" in commands["pytest"]
    assert f"--cov-fail-under={floor}" in _one_line(WORKFLOW.read_text(encoding="utf-8"))


def test_the_install_page_points_to_the_checks() -> None:
    install = (REPO_ROOT / "docs" / "source" / "getting-started" / "installation.rst").read_text(encoding="utf-8")
    assert ":doc:`/contributing/dev-checks`" in install
    assert "ruff check" not in install and "check_docs_ui" not in install
