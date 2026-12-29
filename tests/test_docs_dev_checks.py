"""The Development checks page runs what CI runs.

``docs/source/contributing/dev-checks.rst`` lists every command of ``.github/workflows/tests.yml``, in the
workflow's order, apart from the steps named in ``NOT_ON_PAGE``, and says what the local runner
``scripts/ci-local.sh`` runs. A step added, removed, renamed or reordered in the workflow, a path added to the
lint or a coverage floor moved must be moved on the page too, and a command left out of the page fails here.
The Python versions the page names (the lint job's, the matrix's span and the one that runs pytest with
coverage) and the conditions under which each job and listed step runs are read from the workflow as well.
"""

from __future__ import annotations

import json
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
#: The matrix runs one of the two pytest steps on each Python, chosen by the step's ``if:``.
PLAIN_PYTEST = ("test", "Pytest")
COVERAGE_PYTEST = ("test", "Pytest with coverage")
#: The steps (job, step name) whose commands the page lists, in the workflow's order. A step renamed, added or
#: moved in the workflow no longer matches, so the sentence that describes it is read again.
PAGE_STEPS = (
    LINT_INSTALL,
    ("lint-type", "Ruff lint"),
    ("lint-type", "Ruff format"),
    ("lint-type", "Mypy"),
    ("test", "Check the runtime-only installation"),
    TEST_INSTALL,
    ("test", "Require the FMU tools for the documentation and adapter tests"),
    PLAIN_PYTEST,
    COVERAGE_PYTEST,
    ("docs", "Install project (dev + docs groups, lockfile pinned)"),
    ("docs", "Build docs with interactive data (warnings-as-errors)"),
    ("docs", "Check that the committed figure data are what the library gives"),
    ("docs", "Check documentation in desktop and mobile Chromium"),
)
#: The ``if:`` of each job. The scope job runs for pull requests only, and the test matrix always runs outside
#: them. In a pull request the scope job skips it if nothing but the root license file changes.
#: ``tests/test_ci_workflow_acceleration.py`` says why the second one is written this way.
JOB_CONDITIONS = {
    "lint-type": None,
    "test-scope": "github.event_name == 'pull_request'",
    "test": (
        "!cancelled() && (github.event_name != 'pull_request' || "
        "(needs.test-scope.result == 'success' && needs.test-scope.outputs.run-matrix != 'false'))"
    ),
    "docs": None,
}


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
    keys = [key for key, _ in _run_steps()]
    steps = set(keys)
    assert set(NOT_ON_PAGE) <= steps, set(NOT_ON_PAGE) - steps
    assert {LINT_INSTALL, TEST_INSTALL} <= steps
    # Every step the page lists, by its name, in the workflow's order: a step renamed in the workflow fails here.
    assert [key for key in keys if key not in NOT_ON_PAGE] == list(PAGE_STEPS)
    # Every command, none left out or added, in the workflow's order.
    page = [command for block in checks for command in block]
    assert page == _workflow_sequence()
    assert "COVERAGE_CORE=sysmon uv run pytest" in " ".join(page)


def test_the_workflow_runs_each_step_where_the_page_says() -> None:
    page = " ".join(PAGE.read_text(encoding="utf-8").split())
    lint_python = re.search(r"CI runs Ruff and mypy on Python (\d+\.\d+)\.", page).group(1)
    major, first, last = re.search(
        r"The test matrix runs on Python (\d+)\.(\d+) through \1\.(\d+) for main pushes, monthly runs, manual runs and releases\.",
        page,
    ).groups()
    coverage_python = re.search(r"On Python (\d+\.\d+), CI runs pytest with coverage and requires", page).group(1)
    assert f"pytest runs with the coverage floor of the Python {coverage_python} step" in page
    workflow = _workflow()
    jobs = workflow["jobs"]
    # PyYAML reads the ``on:`` key as the boolean true.
    assert workflow[True] == {
        "push": {"branches": ["main"]},
        "pull_request": None,
        "schedule": [{"cron": "13 4 1 * *"}],
        "workflow_dispatch": None,
        "release": {"types": ["published"]},
    }
    # Ruff and mypy run on the page's Python: the job sets it up, and its UV_PYTHON (its own, else the workflow's)
    # names the same one.
    (setup,) = [step for step in jobs["lint-type"]["steps"] if step.get("uses", "").startswith("actions/setup-python@")]
    assert setup["with"]["python-version"] == lint_python
    effective = jobs["lint-type"].get("env", {}).get("UV_PYTHON", workflow.get("env", {}).get("UV_PYTHON"))
    assert effective == lint_python
    # The matrix spans the page's versions, and uv runs each entry's interpreter. It has that one axis and no
    # ``include`` or ``exclude``, which would add or drop entries the version list does not show.
    assert set(jobs["test"]["strategy"]["matrix"]) == {"python-version"}
    expression = jobs["test"]["strategy"]["matrix"]["python-version"]
    (everywhere,) = re.fullmatch(
        r"\$\{\{ fromJSON\(github\.event_name == 'pull_request' && needs\.test-scope\.outputs\.python-versions "
        r"\|\| '([^']+)'\) \}\}",
        expression,
    ).groups()
    scope = next(step["run"] for step in jobs["test-scope"]["steps"] if step.get("id") == "changed-files")
    # The selection writes one of two lists: every version, the same as outside pull requests, or the outer two.
    matrix, pair = [json.loads(value) for value in re.findall(r"='(\[[^']*\])'", scope)]
    assert json.loads(everywhere) == matrix
    assert pair == [matrix[0], matrix[-1]]
    assert f"Two kinds of pull request run Python {pair[0]} and {pair[1]}:" in page
    assert "Edits of existing modules directly in ``src/tmhp/``, alone or with new or edited unit tests" in page
    assert "For a pull request, a job that runs only there selects the versions from the changed files." in page
    (left_out,) = set(matrix) - set(pair)
    assert f"breaks only Python {left_out}, the run on ``main`` after the merge fails." in page
    assert "All other pull requests run all three versions" in page and len(matrix) == 3
    assert matrix == [f"{major}.{minor}" for minor in range(int(first), int(last) + 1)]
    assert jobs["test"]["env"]["UV_PYTHON"] == "${{ matrix.python-version }}"
    assert coverage_python in matrix
    # Every job and listed step runs unconditionally, apart from the matrix itself and the two pytest steps:
    # the plain run on every other Python, the coverage run on the page's one.
    assert {job: spec.get("if") for job, spec in jobs.items()} == JOB_CONDITIONS
    conditions = {key: step.get("if") for key, step in _run_steps() if key in PAGE_STEPS}
    assert conditions == {
        **dict.fromkeys(PAGE_STEPS),
        PLAIN_PYTEST: f"matrix.python-version != '{coverage_python}'",
        COVERAGE_PYTEST: f"matrix.python-version == '{coverage_python}'",
    }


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
    _, lint, tests, coverage, docs, figure_data, browser = _bash_blocks(page_text)
    steps = _ci_local_steps()
    names = [name for name, _ in steps]
    assert names == [
        *("sync", "ruff-check", "ruff-format", "mypy", "pytest"),
        *("sync-docs", "docs", "figure-data", "docs-ui"),
    ]
    commands = dict(steps)
    assert [commands[name] for name in names[:4]] == lint
    assert commands["sync"] == tests[2]
    (coverage_command,) = coverage
    assert commands["pytest"] == coverage_command.removeprefix("COVERAGE_CORE=sysmon ")
    # With --docs it builds and checks the docs as the page does.
    assert commands["docs"] == docs[1]
    assert [commands["figure-data"]] == figure_data and [commands["docs-ui"]] == browser
    floor = re.search(r"requires at least (\d+) % coverage", page).group(1)
    assert f"--cov-fail-under={floor}" in commands["pytest"]
    assert f"--cov-fail-under={floor}" in _one_line(WORKFLOW.read_text(encoding="utf-8"))


def test_the_install_page_points_to_the_checks() -> None:
    install = (REPO_ROOT / "docs" / "source" / "getting-started" / "installation.rst").read_text(encoding="utf-8")
    assert ":doc:`/contributing/dev-checks`" in install
    assert "ruff check" not in install and "check_docs_ui" not in install


def test_pip_installs_the_plotting_dependency_from_the_project_metadata() -> None:
    """Both pip commands rely on TMHP to select a release the plots run on."""
    import tomllib

    install = (REPO_ROOT / "docs" / "source" / "getting-started" / "installation.rst").read_text(encoding="utf-8")
    section = install.split("Install into an existing environment\n")[1].split("Fix or update the version\n")[0]
    commands = [command for block in _bash_blocks(section) for command in block]  # every command, nothing between
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert "dartwork-mpl>=0.11.0" in project["dependencies"]
    repository = project["urls"]["Repository"]
    assert commands == [
        f'python -m pip install "git+{repository}.git"',
        'python -c "from tmhp import AirSourceHeatPumpBoiler"',
        f'python -m pip install "tmhp[integrations] @ git+{repository}.git"',
    ]
    # The extra holds the three FMU tools: PythonFMU and PythonFMU3 build the archives, FMPy simulates them.
    from packaging.requirements import Requirement

    entries = [Requirement(entry) for entry in project["optional-dependencies"]["integrations"]]
    assert {entry.name for entry in entries} == {"fmpy", "pythonfmu", "pythonfmu3"}
    assert all(entry.marker is None for entry in entries)  # on every Python and platform the extra installs all three
    fmu_page = (REPO_ROOT / "docs" / "source" / "integrations" / "fmu.rst").read_text(encoding="utf-8")
    assert "from fmpy import simulate_fmu" in fmu_page
    integrations = REPO_ROOT / "src" / "tmhp" / "integrations"
    assert "from pythonfmu import (" in (integrations / "fmu.py").read_text(encoding="utf-8")
    assert "from pythonfmu3 import (" in (integrations / "fmu3.py").read_text(encoding="utf-8")
    requirements = " ".join(
        install.split("Requirements\n============\n")[1].split("Install into an existing environment\n")[0].split()
    )
    assert requirements == (
        "- Python **3.12 – 3.14** - `Git <https://git-scm.com/>`_, which both ways of installing use to fetch the "
        "repository - pip, to install into an environment you already have, or the `uv <https://docs.astral.sh/uv/>`_ "
        "package manager, to work in a clone of the repository"
    )
    assert "git clone https://github.com/bet-lab/TMHP.git" in install
