"""Guards for keeping the GitHub Actions test matrix focused and fast.

The workflow is checked as parsed YAML (jobs, steps, ``if``/``needs`` values), not as
text, so re-indenting or re-wrapping the file cannot break these tests; only a change
in *which job runs under which condition* can.
"""

import argparse
import json
import os
import re
import shlex
import subprocess
from collections.abc import Callable
from pathlib import Path
from textwrap import dedent
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ".github/workflows/tests.yml"


def _read(relative: str) -> str:
    return (REPO_ROOT / relative).read_text(encoding="utf-8")


def _workflow() -> dict[str, Any]:
    loaded = yaml.safe_load(_read(WORKFLOW))
    assert isinstance(loaded, dict)
    return loaded


def _job(name: str) -> dict[str, Any]:
    return _workflow()["jobs"][name]


def _steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    return job["steps"]


def _step_names(job: dict[str, Any]) -> list[str]:
    return [step["name"] for step in _steps(job) if "name" in step]


def _step(job: dict[str, Any], name: str) -> dict[str, Any]:
    matches = [step for step in _steps(job) if step.get("name") == name]
    assert len(matches) == 1, f"expected exactly one step named {name!r}, found {len(matches)}"
    return matches[0]


def _commands(run: str) -> list[list[str]]:
    """Split a (possibly multi-line, backslash-continued) ``run`` block into argv lists."""
    joined = run.replace("\\\n", " ")
    return [shlex.split(line) for line in joined.splitlines() if line.strip()]


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


#: GitHub-hosted runner images TMHP's workflows may use (Linux everywhere, Windows for the fmusim host job).
HOSTED_RUNNER_LABELS = {"ubuntu-24.04", "windows-2025"}


def _runner_labels(job: dict[str, Any]) -> list[Any]:
    """The runner labels a job can land on, expanding ``${{ matrix.<key> }}`` over the job's matrix.

    The values come from the matrix list of that key and from every ``include`` entry that sets it. An
    expression the guard cannot expand comes back as itself.
    """
    runs_on = job["runs-on"]
    if isinstance(runs_on, str) and runs_on.startswith("${{ matrix.") and runs_on.endswith("}}"):
        key = runs_on.removeprefix("${{ matrix.").removesuffix("}}").strip()
        matrix = job["strategy"]["matrix"]
        include = matrix.get("include", []) if isinstance(matrix, dict) else None
        # A nested key (matrix.target.os), a computed matrix or a computed include is not expanded.
        if key.isidentifier() and isinstance(include, list):
            included = [entry[key] for entry in include if isinstance(entry, dict) and key in entry]
            labels = [*_as_list(matrix.get(key, [])), *included]
            if labels:
                return labels
    return [runs_on]  # unexpanded: the raw expression is no hosted label, so the guard fails on it


def _is_hosted(label: Any) -> bool:
    """A single hosted image label; label lists (self-hosted selection) and other names are not."""
    return isinstance(label, str) and label in HOSTED_RUNNER_LABELS


def test_runner_guard_reads_labels_added_by_matrix_include() -> None:
    """``matrix.include`` can add a runner the matrix list does not name; the guard must see it."""
    added = {
        "runs-on": "${{ matrix.os }}",
        "strategy": {"matrix": {"os": ["ubuntu-24.04"], "include": [{"os": "self-hosted"}]}},
    }
    only_include = {"runs-on": "${{ matrix.os }}", "strategy": {"matrix": {"include": [{"os": "self-hosted"}]}}}
    assert "self-hosted" in _runner_labels(added)
    assert "self-hosted" in _runner_labels(only_include)


def test_runner_guard_fails_on_a_runner_expression_it_cannot_expand() -> None:
    """A nested or computed ``runs-on`` expression yields no label the guard can check, so it is refused."""
    nested = {
        "runs-on": "${{ matrix.target.os }}",
        "strategy": {"matrix": {"include": [{"target": {"os": "self-hosted"}}]}},
    }
    computed = {"runs-on": "${{ inputs.runner }}"}
    dynamic_include = {
        "runs-on": "${{ matrix.os }}",
        "strategy": {"matrix": {"os": ["ubuntu-24.04"], "include": "${{ fromJSON(needs.plan.outputs.extra) }}"}},
    }
    dynamic_matrix = {"runs-on": "${{ matrix.os }}", "strategy": {"matrix": "${{ fromJSON(needs.plan.outputs.m) }}"}}
    for job in (nested, computed, dynamic_include, dynamic_matrix):
        labels = _runner_labels(job)
        assert labels, job
        assert not all(_is_hosted(label) for label in labels), job


def test_workflow_jobs_use_only_hosted_runner_labels() -> None:
    """TMHP is public: its CI/CD runs on GitHub-hosted runners only, never self-hosted.

    Hosted runners are free for public repositories and isolated per job. Main pushes
    pinned to the lab's ``ml-main`` runner queued for about four hours on 2026-11-14
    while the same checks on PRs (hosted) were green. A list-valued ``runs-on`` selects
    runners by label set, which is how self-hosted runners are addressed, so it fails too.
    """
    workflows = sorted((REPO_ROOT / ".github" / "workflows").glob("*.y*ml"))

    assert {path.name for path in workflows} >= {"tests.yml", "docs.yml"}
    for path in workflows:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        for name, job in loaded["jobs"].items():
            for label in _runner_labels(job):
                assert _is_hosted(label), f"{path.name}:{name} runs on {label!r}"
    assert not all(_is_hosted(label) for label in _runner_labels({"runs-on": ["self-hosted", "linux"]}))
    matrix_job = {"runs-on": "${{ matrix.os }}", "strategy": {"matrix": {"os": ["ubuntu-24.04", "self-hosted"]}}}
    assert not all(_is_hosted(label) for label in _runner_labels(matrix_job))


COMPAT_PATHS = {
    "src/tmhp/integrations/**",
    "tests/compat/**",
    "tests/_fmu_build.py",
    ".github/workflows/compat.yml",
    "pyproject.toml",
    "uv.lock",
}


@pytest.mark.parametrize("path", sorted((REPO_ROOT / ".github/workflows").glob("*.yml")), ids=lambda path: path.name)
def test_workflows_pin_their_actions_and_limit_the_token(path: Path) -> None:
    """The jobs run the code and the dependencies of a pull request, and only the deployment writes to the repository."""
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    deploys = path.name == "docs.yml"
    assert loaded["permissions"] == {"contents": "write" if deploys else "read"}
    for name, job in loaded["jobs"].items():
        assert "permissions" not in job, name
        for step in job["steps"]:
            if "uses" not in step:
                continue
            action, ref = step["uses"].split("@", 1)
            assert re.fullmatch(r"[0-9a-f]{40}", ref), (name, step["uses"])
            if deploys and action == "actions/checkout":  # the build must not find the token in .git/config
                assert step["with"]["persist-credentials"] is False


def test_compat_workflow_triggers() -> None:
    """The host compatibility jobs run on integration changes, monthly and by hand.

    They are informational: no job may hide a failure with ``continue-on-error``.
    """
    text = _read(".github/workflows/compat.yml")
    loaded = yaml.safe_load(text)
    triggers = loaded.get("on", loaded.get(True))
    assert set(triggers["pull_request"]["paths"]) == COMPAT_PATHS
    assert set(triggers["push"]["paths"]) == COMPAT_PATHS
    assert triggers["push"]["branches"] == ["main"]
    assert triggers["schedule"] == [{"cron": "17 3 1 * *"}]
    assert "workflow_dispatch" in triggers
    for name, job in loaded["jobs"].items():
        assert "continue-on-error" not in job, name
        for step in job["steps"]:
            assert "continue-on-error" not in step, (name, step.get("name"))


@pytest.mark.parametrize("job_name", ["openmodelica", "simulink"])
def test_compat_jobs_keep_known_limitations_apart(job_name: str) -> None:
    """S3 runs in a matrix entry of its own, so a known limitation (Simulink FMI 3.0 fails L3 in
    S3) never hides a new S1 or S2 failure; only the OMSimulator FMI 3.0 entry, blocked in every scenario,
    keeps them together. Every FMI version runs every scenario exactly once, and each Simulink run step
    runs only in the entries that hold its scenario.
    """
    job = yaml.safe_load(_read(".github/workflows/compat.yml"))["jobs"][job_name]
    entries = job["strategy"]["matrix"]["include"]
    scenarios = ["S1", "S2-60", "S2-3600", "S3"]
    runs = [(entry["fmi"], scenario) for entry in entries for scenario in entry["scenarios"]]
    assert sorted(runs) == sorted((fmi, s) for fmi in ("fmi2", "fmi3") for s in scenarios)
    blocked_together = {("openmodelica", "fmi3")}
    for entry in entries:
        if "S3" in entry["scenarios"] and (job_name, entry["fmi"]) not in blocked_together:
            assert entry["scenarios"] == ["S3"], entry
    assert len({(entry["fmi"], entry["part"]) for entry in entries}) == len(entries)
    names = [step["name"] for step in job["steps"] if "name" in step]
    assert len(names) == len(set(names)), names
    commands = "\n".join(step.get("run", "") for step in job["steps"])
    assert "S1 S2-60" not in commands, "a step lists the scenarios itself instead of taking the matrix entry's"
    loops = [line.strip() for line in commands.splitlines() if line.strip().startswith("for scenario in")]
    assert loops and all(line == "for scenario in ${{ join(matrix.scenarios, ' ') }}; do" for line in loops), loops
    takes_matrix = [step["name"] for step in job["steps"] if "join(matrix.scenarios, ' ')" in step.get("run", "")]
    expected = ["Prepare the scenarios", "Judge the runs"] if job_name == "simulink" else ["Run the scenarios"]
    assert takes_matrix == [*expected, "Summarize the receipts"]
    assert f"python -m tests.compat.ci {'OMSimulator' if job_name == 'openmodelica' else 'Simulink'}" in commands
    assert "|| code=$?" in commands
    assert 'exit "$status"' in commands
    assert "(( ${#receipts[@]} == ${#expected[@]} ))" in commands
    if job_name == "simulink":
        prepare = next(step for step in job["steps"] if step.get("name") == "Prepare the scenarios")["run"]
        assert prepare.rstrip().endswith("${{ join(matrix.scenarios, ' ') }}"), prepare
        runs = {step["name"]: step for step in job["steps"] if str(step.get("name", "")).startswith("Run S")}
        assert sorted(runs) == sorted(f"Run {scenario} in Simulink" for scenario in scenarios)
        for scenario in scenarios:
            condition = runs[f"Run {scenario} in Simulink"]["if"]
            assert f"contains(matrix.scenarios, '{scenario}')" in condition, condition


def test_static_analysis_runs_once_outside_python_test_matrix() -> None:
    lint, test = _job("lint-type"), _job("test")

    assert lint["name"] == "Static analysis"
    assert "strategy" not in lint
    for name in ("Ruff lint", "Ruff format", "Mypy"):
        assert _step_names(lint).count(name) == 1, name
        assert name not in _step_names(test), name

    (ruff_check,) = _commands(_step(lint, "Ruff lint")["run"])
    (ruff_format,) = _commands(_step(lint, "Ruff format")["run"])
    assert ruff_check[:4] == ["uv", "run", "ruff", "check"]
    assert ruff_format[:5] == ["uv", "run", "ruff", "format", "--check"]
    # validation/ is linted in CI too, so its scripts cannot drift again.
    expected_paths = {"src/tmhp", "tests", "scripts", "validation"}
    assert set(ruff_check[4:]) == expected_paths
    assert set(ruff_format[5:]) == expected_paths
    assert _commands(_step(lint, "Mypy")["run"]) == [["uv", "run", "mypy", "src/tmhp"]]


def test_coverage_is_collected_once_on_canonical_python() -> None:
    test = _job("test")
    plain = _step(test, "Pytest")
    covered = _step(test, "Pytest with coverage")
    upload = _step(test, "Upload coverage XML")

    assert plain["if"] == "matrix.python-version != '3.12'"
    assert covered["if"] == "matrix.python-version == '3.12'"
    assert upload["if"] == "matrix.python-version == '3.12'"
    assert upload["with"]["name"] == "coverage-3.12"
    assert upload["with"]["path"] == "coverage.xml"


def _pytest_options(job: dict[str, Any]) -> list[argparse.Namespace]:
    """Parse each matrix pytest shell command independent of option order."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-n", "--numprocesses")
    parser.add_argument("--dist", default="load")
    parser.add_argument("--cov", action="append", default=[])
    parser.add_argument("--cov-report", action="append", default=[])
    parser.add_argument("--cov-fail-under", default=None)
    commands = []
    for step in _steps(job):
        for command in _commands(step.get("run", "")):
            if command[:3] == ["uv", "run", "pytest"]:
                options, _ = parser.parse_known_args(command[3:])
                commands.append(options)
    return commands


def test_test_matrix_runs_pytest_with_xdist_workers() -> None:
    """Both matrix commands group shared trajectories and only one collects coverage."""
    commands = _pytest_options(_job("test"))
    pyproject = _read("pyproject.toml")

    assert '"pytest-xdist>=' in pyproject
    assert len(commands) == 2
    assert all(command.numprocesses == "auto" for command in commands)
    assert all(command.dist == "loadgroup" for command in commands)
    assert sorted((command.cov, command.cov_report) for command in commands) == [([], []), (["tmhp"], ["term", "xml"])]


def test_coverage_job_enforces_a_floor() -> None:
    """The canonical-Python run fails if total coverage drops below the floor."""
    covered = [command for command in _pytest_options(_job("test")) if command.cov]
    assert len(covered) == 1
    assert covered[0].cov_fail_under is not None
    assert float(covered[0].cov_fail_under) >= 88


def test_local_ci_script_enforces_the_same_coverage_floor() -> None:
    """scripts/ci-local.sh must fail on a coverage drop exactly as the 3.12 CI job does."""
    covered = [command for command in _pytest_options(_job("test")) if command.cov]
    script = _read("scripts/ci-local.sh").replace("\\\n", " ")
    local = [shlex.split(line) for line in script.splitlines() if "uv run pytest" in line and "run_step" in line]

    assert len(local) == 1
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--cov", action="append", default=[])
    parser.add_argument("--cov-fail-under", default=None)
    options, _ = parser.parse_known_args(local[0])
    assert options.cov == ["tmhp"]
    assert options.cov_fail_under == covered[0].cov_fail_under


def test_local_ci_script_never_drops_the_integrations_extra() -> None:
    """Every ``uv sync`` of scripts/ci-local.sh keeps the extra the FMU adapter tests need.

    The docs step used to sync without it, which uninstalled fmpy and
    pythonfmu: the next ``--no-sync`` run then skipped those tests silently.
    """
    script = _read("scripts/ci-local.sh").replace("\\\n", " ")
    syncs = [shlex.split(line) for line in script.splitlines() if "run_step" in line and "uv sync" in line]

    assert len(syncs) == 2
    for command in syncs:
        assert command[command.index("--extra") + 1] == "integrations", command


def test_pytest_matrix_is_gated_by_the_scope_job() -> None:
    workflow = _workflow()
    scope, test = workflow["jobs"]["test-scope"], workflow["jobs"]["test"]

    assert scope["outputs"]["run-matrix"] == "${{ steps.changed-files.outputs.run-matrix }}"
    assert _as_list(test["needs"]) == ["test-scope"]
    assert test["if"] == "needs.test-scope.outputs.run-matrix == 'true'"
    (checkout,) = [step for step in _steps(scope) if str(step.get("uses", "")).startswith("actions/checkout@")]
    assert checkout["if"] == "github.event_name == 'pull_request'"
    assert checkout["with"]["fetch-depth"] == 2


def test_matrix_covers_every_supported_python_and_the_classifiers_agree() -> None:
    assert (
        _job("test")["strategy"]["matrix"]["python-version"]
        == "${{ fromJSON(needs.test-scope.outputs.python-versions) }}"
    )
    assert _job("test-scope")["outputs"]["python-versions"] == "${{ steps.changed-files.outputs.python-versions }}"
    versions = json.loads(_scope_script().split("versions='", 1)[1].split("'", 1)[0])
    pyproject = _read("pyproject.toml")

    assert _job("test")["strategy"]["fail-fast"] is False
    assert versions == sorted(versions, key=lambda v: tuple(map(int, v.split("."))))
    assert "3.12" in versions  # the canonical version that collects coverage
    assert "3.14" in versions
    for version in versions:
        assert f'"Programming Language :: Python :: {version}"' in pyproject, version


def test_matrix_pins_uv_interpreter_and_checks_the_actual_version() -> None:
    test = _job("test")
    verify = _step(test, "Verify matrix interpreter")

    assert test["env"]["UV_PYTHON"] == "${{ matrix.python-version }}"
    assert "sys.version_info[:2]" in verify["run"]
    assert "${{ matrix.python-version }}" in verify["run"]
    setup = [step for step in _steps(test) if str(step.get("uses", "")).startswith("actions/setup-python@")]
    assert [step["with"]["python-version"] for step in setup] == ["${{ matrix.python-version }}"]


def _scope_script() -> str:
    scope = _job("test-scope")
    (step,) = [step for step in _steps(scope) if step.get("id") == "changed-files"]
    return dedent(step["run"])


FULL = 'python-versions=["3.12","3.13","3.14"]\nrun-matrix=true'
ORDINARY = 'python-versions=["3.12","3.14"]\nrun-matrix=true'
LICENSE_ONLY = FULL.replace("true", "false")

# (changed path, event, exact pytest matrix decision)
SCOPE_CASES = (
    # Everything pytest reads or imports triggers the matrix on a PR.
    ("README.md", "pull_request", ORDINARY),
    ("THIRD_PARTY_NOTICES.md", "pull_request", ORDINARY),
    (".github/migration-notes.txt", "pull_request", FULL),
    ("examples/result_columns.csv.gz", "pull_request", FULL),
    ("notebooks/example.ipynb", "pull_request", FULL),
    ("new-area/future-input", "pull_request", FULL),
    ("LICENSE/reference.md", "pull_request", FULL),
    ("src/unusual\nfilename.py", "pull_request", FULL),
    ("src/tmhp/fixture.py", "pull_request", FULL),
    ("tests/test_fixture.py", "pull_request", ORDINARY),
    ("scripts/fixture.py", "pull_request", FULL),
    ("pyproject.toml", "pull_request", FULL),
    ("uv.lock", "pull_request", FULL),
    (".github/workflows/tests.yml", "pull_request", FULL),
    # test_ci_workflow_acceleration.py reads every workflow (hosted-runner guard).
    (".github/workflows/docs.yml", "pull_request", FULL),
    # tests/test_docs_alignment.py, test_docs_examples.py read docs/;
    # test_validation_docs_alignment.py reads validation/results/.
    ("docs/source/index.rst", "pull_request", ORDINARY),
    ("docs/source/guide/page.rst", "pull_request", ORDINARY),
    ("validation/results/summary.csv", "pull_request", FULL),
    ("validation/parity/run.py", "pull_request", FULL),
    ("tests/compat/test_nested.py", "pull_request", ORDINARY),
    ("docs/requirements.txt", "pull_request", FULL),
    ("docs/source/conf.py", "pull_request", ORDINARY),
    ("docs/source/_static/plot.svg", "pull_request", ORDINARY),
    ("docs/source/_static/widgets/plot.js", "pull_request", ORDINARY),
    ("scripts/check_docs_ui.py", "pull_request", ORDINARY),
    ("CHANGELOG.md", "pull_request", ORDINARY),
    ("tests/data/fixture.csv.gz", "pull_request", ORDINARY),
    ("tests/unknown.bin", "pull_request", FULL),
    (".github/dependabot.yml", "pull_request", FULL),
    ("README.md", "workflow_dispatch", FULL),
    ("README.md", "schedule", FULL),
    ("README.md", "release", FULL),
    # Only the root license is exempt on a PR.
    ("LICENSE", "pull_request", LICENSE_ONLY),
    # Trusted pushes always run it.
    ("LICENSE", "push", FULL),
    ("docs/another.rst", "push", FULL),
)


@pytest.fixture
def scope_environment() -> dict[str, str]:
    """Use a synthetic Git author without inheriting another repository's Git environment."""
    return {
        **{key: value for key, value in os.environ.items() if not key.startswith("GIT_")},
        "GIT_AUTHOR_NAME": "CI scope fixture",
        "GIT_AUTHOR_EMAIL": "scope@example.invalid",
        "GIT_COMMITTER_NAME": "CI scope fixture",
        "GIT_COMMITTER_EMAIL": "scope@example.invalid",
    }


@pytest.fixture
def scope_git(tmp_path: Path, scope_environment: dict[str, str]) -> Callable[..., None]:
    """Create a checkout for exercising the workflow's real Git comparison."""

    def git(*args: str) -> None:
        """Run isolated fixture Git without invoking user hooks or commit signing."""
        subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", *args],
            cwd=tmp_path,
            env=scope_environment,
            check=True,
            capture_output=True,
            text=True,
        )

    git("init", "-q", "-b", "base")
    return git


def _run_scope(tmp_path: Path, environment: dict[str, str], event: str) -> tuple[int, str]:
    """Run the workflow step and return its exit status and emitted matrix decision."""
    output = tmp_path / "output"
    output.write_text("", encoding="utf-8")
    result = subprocess.run(
        ["bash", "-c", _scope_script()],
        cwd=tmp_path,
        env={**environment, "GITHUB_EVENT_NAME": event, "GITHUB_OUTPUT": str(output)},
        capture_output=True,
        text=True,
    )
    return result.returncode, output.read_text(encoding="utf-8").strip()


@pytest.mark.parametrize(("relative", "event", "expected"), SCOPE_CASES, ids=[f"{e}:{r}" for r, e, _ in SCOPE_CASES])
def test_matrix_scope_selects_tests_for_changed_paths(
    tmp_path: Path,
    scope_environment: dict[str, str],
    scope_git: Callable[..., None],
    relative: str,
    event: str,
    expected: str,
) -> None:
    """Exercise the real scope shell so no input of the tests can bypass the PR matrix."""
    (tmp_path / "fixture").write_text("base\n", encoding="utf-8")
    scope_git("add", "fixture")
    scope_git("commit", "-qm", "base")
    scope_git("checkout", "-qb", "pr")

    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("fixture\n", encoding="utf-8")
    scope_git("add", relative)
    scope_git("commit", "-qm", relative)
    scope_git("checkout", "-q", "base")
    # A base-only source change belongs to the merge result independently of
    # the PR. It must not send an unrelated LICENSE-only PR through the matrix.
    (tmp_path / "src").mkdir(exist_ok=True)
    (tmp_path / "src/base-only.py").write_text("base change\n", encoding="utf-8")
    scope_git("add", "src/base-only.py")
    scope_git("commit", "-qm", "base advanced")
    scope_git("merge", "--no-ff", "-qm", "PR merge", "pr")

    assert _run_scope(tmp_path, scope_environment, event) == (0, expected)


def test_matrix_scope_runs_when_a_test_input_is_renamed_to_the_license(
    tmp_path: Path, scope_environment: dict[str, str], scope_git: Callable[..., None]
) -> None:
    """The deletion still runs pytest when the destination of a rename is exempt."""
    (tmp_path / "THIRD_PARTY_NOTICES.md").write_text("fixture\n", encoding="utf-8")
    scope_git("add", "THIRD_PARTY_NOTICES.md")
    scope_git("commit", "-qm", "base")
    scope_git("checkout", "-qb", "pr")
    scope_git("mv", "THIRD_PARTY_NOTICES.md", "LICENSE")
    scope_git("commit", "-qm", "rename notice")
    scope_git("checkout", "-q", "base")
    scope_git("merge", "--no-ff", "-qm", "PR merge", "pr")

    assert _run_scope(tmp_path, scope_environment, "pull_request") == (0, ORDINARY)


def test_move_from_the_core_to_docs_keeps_all_versions(
    tmp_path: Path, scope_environment: dict[str, str], scope_git: Callable[..., None]
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src/core.py").write_text("original")
    scope_git("add", "src/core.py")
    scope_git("commit", "-qm", "base")
    scope_git("checkout", "-qb", "pr")
    (tmp_path / "docs").mkdir()
    scope_git("mv", "src/core.py", "docs/example.rst")
    scope_git("commit", "-qm", "move core")
    scope_git("checkout", "-q", "base")
    scope_git("merge", "--no-ff", "-qm", "PR merge", "pr")
    assert _run_scope(tmp_path, scope_environment, "pull_request") == (0, FULL)


def test_matrix_scope_fails_when_the_merge_base_parent_is_missing(
    tmp_path: Path, scope_environment: dict[str, str], scope_git: Callable[..., None]
) -> None:
    """A Git comparison error cannot emit a decision to skip pytest."""
    scope_git("commit", "--allow-empty", "-qm", "no parent")

    status, output = _run_scope(tmp_path, scope_environment, "pull_request")
    assert status != 0
    assert not output
