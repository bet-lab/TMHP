"""A candidate must match both the published and the locked outputs."""

import tomllib
from pathlib import Path

import pytest
import yaml
from packaging.requirements import Requirement
from scripts import ci_catalogues as ci

from tests import test_validation_results_current as validation_results

GITHUB = Path(__file__).resolve().parents[1] / ".github"


def test_numerical_workflow_keeps_two_isolated_installs_and_a_separate_preflight():
    workflow = yaml.safe_load((GITHUB / "workflows/numerical.yml").read_text())
    assert workflow[True] == {"workflow_dispatch": None}
    catalogues = workflow["jobs"]["catalogues"]
    assert catalogues["defaults"]["run"]["shell"] == "bash"  # Actions invokes bash with -eo pipefail.
    locked, candidate, immutable = [step["run"] for step in catalogues["steps"] if "run" in step]
    assert "uv sync --locked" in locked and "uv pip check" in locked
    assert "scripts.ci_catalogues results/locked" in locked
    assert 'uv venv --python "$UV_PYTHON" "$RUNNER_TEMP/candidate"' in candidate
    assert 'uv pip install --no-config --python "$py" --prerelease disallow --upgrade .' in candidate
    assert 'uv pip check --python "$py"' in candidate
    assert '"$py" -m scripts.ci_catalogues results/candidate --baseline results/locked' in candidate
    assert "uv sync" not in candidate and "uv run" not in candidate
    assert "git diff --exit-code HEAD -- pyproject.toml uv.lock validation/results" in immutable
    assert catalogues["steps"][-1]["if"] == "always()"
    preflight = workflow["jobs"]["preflight"]
    assert any(step.get("with", {}).get("python-version") == "3.15" for step in preflight["steps"])
    assert "--locked --no-dev --no-build" in preflight["steps"][-1]["run"]
    assert "pytest" not in preflight["steps"][-1]["run"]
    for job in workflow["jobs"].values():
        assert "continue-on-error" not in job
        assert all("continue-on-error" not in step for step in job["steps"])


def test_candidate_detects_drift_against_either_reference(tmp_path, monkeypatch):
    """Reproduction reports drift against either reference and rejects missing inputs."""
    slug = "panasonic_wh_uq09he8"
    monkeypatch.setattr(validation_results, "_slugs", lambda: [slug])
    frame = validation_results._committed(slug)
    monkeypatch.setattr(validation_results, "_rerun", lambda _: frame)
    locked = tmp_path / "locked"
    assert ci.reproduce(locked, None) == 0
    assert ci.reproduce(tmp_path / "identical", locked) == 0
    changed = frame.iloc[:-1]
    changed.to_csv(locked / f"{slug}.csv", index=False)
    assert ci.reproduce(tmp_path / "baseline-drift", locked) == 1
    assert (tmp_path / "baseline-drift" / f"{slug}-vs-locked.txt").is_file()
    monkeypatch.setattr(validation_results, "_rerun", lambda _: changed)
    assert ci.reproduce(tmp_path / "shared-drift", locked) == 1
    assert (tmp_path / "shared-drift" / f"{slug}-vs-published.txt").is_file()
    with pytest.raises(FileNotFoundError):
        ci.reproduce(tmp_path / "incomplete", tmp_path / "absent")
    monkeypatch.setattr(validation_results, "_slugs", list)
    with pytest.raises(ValueError, match="No catalogues"):
        ci.reproduce(tmp_path / "empty", None)


def _dependabot(ecosystem):
    """The one entry of an ecosystem in ``dependabot.yml``."""
    updates = yaml.safe_load((GITHUB / "dependabot.yml").read_text())["updates"]
    (update,) = [entry for entry in updates if entry["package-ecosystem"] == ecosystem]
    return update


def test_dependabot_leaves_the_pinned_dependencies_alone():
    """An exact pin in ``constraint-dependencies`` makes every update of that package fail to resolve."""
    update = _dependabot("uv")
    pyproject = tomllib.loads((GITHUB.parent / "pyproject.toml").read_text())
    constraints = [Requirement(text) for text in pyproject["tool"]["uv"]["constraint-dependencies"]]
    pinned = {r.name for r in constraints if any(s.operator == "==" for s in r.specifier)}
    assert pinned == {"coolprop"}
    assert {entry["dependency-name"] for entry in update["ignore"]} == pinned


@pytest.mark.parametrize(("ecosystem", "group"), [("uv", "python-dependencies"), ("github-actions", "actions")])
def test_dependabot_groups_monthly_updates(ecosystem, group):
    update = _dependabot(ecosystem)
    assert update["directory"] == "/"
    assert update["schedule"]["interval"] == "monthly"
    assert update["groups"] == {group: {"patterns": ["*"]}}
