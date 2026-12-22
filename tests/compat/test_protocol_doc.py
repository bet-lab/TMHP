"""The public protocol page states the numbers and names the protocol code uses, so neither drifts alone.

The page that runs the hosts (``contributing/host-tests.rst``) gives the fmusim example and the OMSimulator build.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from tests.compat.compare import DEFAULT_ATOL, DEFAULT_RTOL
from tests.compat.hosts._common import number_text
from tests.compat.receipt import LEVELS, PROTOCOL
from tests.compat.scenarios import PARAMETERS, SCENARIOS

DOC = Path(__file__).resolve().parents[2] / "docs" / "source" / "integrations" / "compatibility.rst"
HOST_TESTS = DOC.parents[1] / "contributing" / "host-tests.rst"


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


def test_protocol_doc_states_the_scenario_parameters(text: str) -> None:
    """The scenario paragraph and the fmusim example give each parameter's value, and no other value."""
    for name, value in PARAMETERS.items():
        shown = f'"{value}"' if isinstance(value, str) else number_text(value)
        stated = re.findall(rf"``{name} = (\"[^\"]*\"|[0-9.]+)``", text)
        assert stated == [shown], f"the scenario paragraph gives {name} = {stated}, the scenarios {shown}"
        started = re.findall(rf"--start-value {name}=(\S+)", HOST_TESTS.read_text(encoding="utf-8"))
        assert not re.findall(rf"--start-value {name}=", text), "the fmusim example moved to the host-tests page"
        assert started == [number_text(value)], f"the fmusim example sets {name}={started}, the scenarios {value}"


def test_protocol_doc_names_receipt_protocol(text: str) -> None:
    """The page names the receipt protocol identifier the receipts carry."""
    assert f"``{PROTOCOL}``" in text


def test_omsimulator_package_is_pinned_where_the_page_says(text: str) -> None:
    """Every ``apt-get install`` of omsimulator in the workflow takes ``OMSIMULATOR_APT``, the build the page names.

    The host-tests page, where the OMSimulator job is described, names it.
    """
    import yaml

    workflow = DOC.parents[3] / ".github" / "workflows" / "compat.yml"
    loaded = yaml.safe_load(workflow.read_text(encoding="utf-8"))
    pin = loaded["env"]["OMSIMULATOR_APT"]
    assert f"pinned to ``{pin}``" in HOST_TESTS.read_text(encoding="utf-8")
    installs = [
        line
        for job in loaded["jobs"].values()
        for step in job["steps"]
        for line in step.get("run", "").splitlines()
        if "apt-get install" in line and "omsimulator" in line.lower()
    ]
    assert installs, "no job installs omsimulator"
    assert all('"omsimulator=$OMSIMULATOR_APT"' in line for line in installs), installs


def _status_cells(text: str) -> list[str]:
    """The Status cell of every row of the host table, as its source lines joined."""
    after = text.split("Host and path matrix", 1)[1]
    after = after[after.index(".. list-table::") :]
    table = re.split(r"\n\n(?=\S)", after, maxsplit=1)[0]  # the table ends at the first unindented paragraph
    rows = re.split(r"^   \* - ", table, flags=re.MULTILINE)[2:]  # [0] is the directive, [1] the header row
    return [re.split(r"^     - ", row, flags=re.MULTILINE)[3] for row in rows]


def test_every_verified_cell_gives_the_date_and_run_it_was_checked_in(text: str) -> None:
    """A Verified status ends with the date of the CI run it was checked against and a link to that run."""
    cells = _status_cells(text)
    verified = [cell for cell in cells if cell.startswith("Verified")]
    assert len(verified) >= 6
    checked = re.compile(
        r"\n\n       Checked on \d{4}-\d{2}-\d{2} \(`CI run <https://github\.com/bet-lab/TMHP/actions/runs/\d+>`__\)\.\s*$"
    )
    for cell in cells:
        assert bool(checked.search(cell)) == cell.startswith("Verified"), cell[:60]


def test_each_matrix_row_links_the_procedure_for_its_own_host(text: str) -> None:
    """The matrix links each host's procedure on the host-tests page, and each label sits on that host's heading."""
    after = text.split("Host and path matrix", 1)[1]
    after = after[after.index(".. list-table::") :]
    table = re.split(r"\n\n(?=\S)", after, maxsplit=1)[0]
    rows = re.split(r"^   \* - ", table, flags=re.MULTILINE)[2:]
    links = {re.sub(r"\s+", " ", row.split("\n     - ")[0]): re.findall(r":ref:`([^`]+)`", row) for row in rows}
    linked = {host: refs for host, refs in links.items() if refs}
    assert {host.split(" ")[0].strip("`"): refs for host, refs in linked.items()} == {
        "FMPy": ["compat-fmpy"],
        "OpenModelica": ["compat-omsimulator", "compat-omsimulator"],
        "Simulink": ["compat-simulink"],
        "MATLAB": ["manual-hosts"],
        "Dymola": ["manual-hosts"],
    }
    procedures = HOST_TESTS.read_text(encoding="utf-8")
    for label, heading in (
        ("compat-fmpy", "Running FMPy"),
        ("compat-omsimulator", "Running OMSimulator"),
        ("compat-simulink", "Running Simulink"),
        ("manual-hosts", "Manual hosts"),
    ):
        assert re.search(rf"^\.\. _{label}:\n\n(?:\.\. _[\w-]+:\n\n)*{heading}\n[=\-]+\n", procedures, re.MULTILINE), (
            label
        )


def test_the_host_tests_page_sends_the_reader_back_to_the_protocol() -> None:
    """The procedures page opens by naming the compatibility page as the one that defines what a run is checked against."""
    intro = re.sub(r"\s+", " ", HOST_TESTS.read_text(encoding="utf-8").split("Running the tests\n")[0])
    assert intro.split("=== ")[-1].strip() == (
        "Run a host of :doc:`/integrations/compatibility` on your own machine: the command line that writes a "
        "scenario's inputs, the same-commit reference and the receipt, the job each CI host runs, and the procedure "
        "for the hosts the CI cannot run. The levels, scenarios, tolerances and receipt format are defined on that "
        "page, and its references give the sources."
    )


def test_the_status_update_procedure_is_on_the_host_tests_page(text: str) -> None:
    """The compatibility page says what a status's date and link are; how a status is updated is for contributors."""
    flat = re.sub(r"\s+", " ", text)
    matrix = text.split("Host and path matrix\n", 1)[1].split("\nScenarios\n", 1)[0]
    assert "pull request" not in matrix.lower()
    assert "edited by hand" not in flat
    assert (
        "Each verified status ends with the date of the CI run it was checked against and a link to that run, "
        "whose job summaries and artifacts hold the receipts."
    ) in flat
    # The linked section gives the triggers of the host workflow only, so the link promises no more.
    assert (
        "For when the ``Host compatibility`` workflow runs and how a status is updated, see :ref:`compat-ci-runs`."
    ) in flat
    procedures = re.sub(r"\s+", " ", HOST_TESTS.read_text(encoding="utf-8"))
    section = procedures.split(".. _compat-ci-runs: CI runs and the status column ===", 1)[1].split(".. _", 1)[0]
    for words in (
        "The EnergyPlus plugin row of the compatibility matrix runs in ``energyplus.yml``, one job per EnergyPlus "
        "release, each leaving a receipt.",
        "on pull requests and ``main`` pushes that touch ``src/tmhp/integrations/``, ``tests/compat/``, the FMU "
        "build helper, the workflow, ``pyproject.toml`` or ``uv.lock``, and once a month",
        "That workflow is informational, not a required check.",
        "Its OMSimulator FMI 3.0 job and its Simulink FMI 3.0 S3 job pass only while they show exactly the expected "
        "limitations listed in :doc:`/integrations/compatibility`; any red job is a finding to review.",
        "each FMI version of Simulink and the FMI 2.0 OMSimulator runs put S3 in a job of its own, apart from S1 and "
        "both S2 runs. The OMSimulator FMI 3.0 job keeps all four scenarios together",
        "The status column of the matrix is edited by hand in a pull request, from the receipts.",
        "A pull request that changes what a status says checks it against its own run and updates the date and the "
        "link.",
    ):
        assert words in section, words
    # The triggers the section names are the workflow's: the same paths on both events, main only, once a month.
    workflows = DOC.parents[3] / ".github" / "workflows"
    compat = yaml.safe_load((workflows / "compat.yml").read_text(encoding="utf-8"))
    events = compat.get("on", compat.get(True))  # YAML 1.1 reads the bare key ``on`` as true
    paths = {
        "src/tmhp/integrations/**",
        "tests/compat/**",
        "tests/_fmu_build.py",
        ".github/workflows/compat.yml",
        "pyproject.toml",
        "uv.lock",
    }
    assert set(events["pull_request"]["paths"]) == paths
    assert set(events["push"]["paths"]) == paths
    assert events["push"]["branches"] == ["main"]
    # Once a month: the first day of any month, any day of the week.
    assert [entry["cron"].split()[2:] for entry in events["schedule"]] == [["1", "*", "*"]]
    assert yaml.safe_load((workflows / "energyplus.yml").read_text(encoding="utf-8"))["name"] == "EnergyPlus"
    # The jobs the section names: S3 alone except in OMSimulator FMI 3.0, and only the FMI 3.0 runs judged by
    # the expected-limitation check.
    jobs = {"OMSimulator": compat["jobs"]["openmodelica"], "Simulink": compat["jobs"]["simulink"]}
    split: dict[tuple[str, str], list[tuple[str, ...]]] = {}
    for host, job in jobs.items():
        for row in job["strategy"]["matrix"]["include"]:
            split.setdefault((host, row["fmi"]), []).append(tuple(row["scenarios"]))
    assert split == {
        ("OMSimulator", "fmi2"): [("S1", "S2-60", "S2-3600"), ("S3",)],
        ("OMSimulator", "fmi3"): [("S1", "S2-60", "S2-3600", "S3")],
        ("Simulink", "fmi2"): [("S1", "S2-60", "S2-3600"), ("S3",)],
        ("Simulink", "fmi3"): [("S1", "S2-60", "S2-3600"), ("S3",)],
    }
    only = {
        "OMSimulator": 'if [[ "${{ matrix.fmi }}" == fmi3 ]]; then',
        "Simulink": 'if [[ "${{ matrix.fmi }}" == fmi3 && "${{ matrix.part }}" == S3 ]]; then',
    }
    for host, job in jobs.items():
        judged = [step["run"] for step in job["steps"] if "tests.compat.ci" in step.get("run", "")]
        assert len(judged) == 1, host
        assert f"{only[host]}\n  printf" in judged[0] and f"python -m tests.compat.ci {host} " in judged[0], host
