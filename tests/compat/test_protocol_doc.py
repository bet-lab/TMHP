"""The public pages about the hosts state what the protocol code uses and what the workflows run.

``integrations/compatibility.rst`` shows the levels each host passed, ``contributing/host-protocol.rst`` gives the
scenarios, tolerances and receipts, and ``contributing/host-tests.rst`` runs the hosts: it holds the fmusim example,
the OMSimulator build and the CI's expected limitations.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from tests.compat.ci import EXPECTED_LEVELS, OMS_VERSION, SIM_VERSION
from tests.compat.compare import DEFAULT_ATOL, DEFAULT_RTOL
from tests.compat.hosts._common import number_text
from tests.compat.receipt import LEVELS, PROTOCOL
from tests.compat.scenarios import PARAMETERS, SCENARIOS

REPO_ROOT = Path(__file__).resolve().parents[2]
DOC = REPO_ROOT / "docs" / "source" / "contributing" / "host-protocol.rst"
MATRIX = REPO_ROOT / "docs" / "source" / "integrations" / "compatibility.rst"
HOST_TESTS = DOC.with_name("host-tests.rst")
WORKFLOWS = REPO_ROOT / ".github" / "workflows"


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def text() -> str:
    """The protocol page source."""
    return DOC.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def matrix_page() -> str:
    """The source of the page with the host matrix."""
    return MATRIX.read_text(encoding="utf-8")


def _rows(page: str) -> list[list[str]]:
    """The cells of every row of the host matrix, the header row first, each as one line."""
    after = page.split("\nHost and path matrix\n", 1)[1]
    table = re.split(r"\n\n(?=\S)", after[after.index(".. list-table::") :], maxsplit=1)[0]
    rows = re.split(r"^   \* - ", table, flags=re.MULTILINE)[1:]
    return [[_flat(cell).strip() for cell in re.split(r"^     - ", row, flags=re.MULTILINE)] for row in rows]


def test_protocol_doc_states_comparator_tolerances(text: str, matrix_page: str) -> None:
    """The page gives ``rtol = …`` and ``atol = …`` once each, equal to the comparator's defaults."""
    for name, value in (("rtol", DEFAULT_RTOL), ("atol", DEFAULT_ATOL)):
        stated = re.findall(rf"\b{name} = ([0-9.eE+-]+)", text)
        assert stated, f"the page does not state {name}"
        assert {float(v) for v in stated} == {value}, f"{name} on the page {stated} != {value}"
    summary = re.search(r"with a tolerance of (\S+) absolute plus (\S+) relative\.", _flat(matrix_page))
    assert summary is not None
    assert [float(v) for v in summary.groups()] == [DEFAULT_ATOL, DEFAULT_RTOL]


def test_the_pages_list_every_level_and_scenario(text: str, matrix_page: str) -> None:
    """Every scenario id appears on the protocol page, and every level is defined next to the matrix."""
    missing = [name for name in SCENARIOS if re.search(rf"\b{re.escape(name)}\b", text) is None]
    assert not missing, f"not on the protocol page: {missing}"
    defined = re.findall(r"^   \* - (L\d) ", matrix_page.split("\nCompatibility levels\n", 1)[1], flags=re.MULTILINE)
    assert defined == list(LEVELS)


def test_the_compatibility_page_sums_the_scenarios_up(matrix_page: str) -> None:
    """The one-sentence summary gives the lengths and steps of the scenarios."""
    s1, s2, s2_long, s3 = (SCENARIOS[name] for name in ("S1", "S2-60", "S2-3600", "S3"))
    assert (s1.stop_s, s1.step_s) == (2 * 86400, 900)
    assert {scenario.stop_s for scenario in (s2, s2_long, s3)} == {6 * 3600}
    assert (s2.step_s, s2_long.step_s) == (60, 3600)
    assert (
        "two winter days with morning and evening hot-water draws at 900 s steps, six hours of the first day at 60 s "
        "and at 3600 s steps, and six hours in which one step carries an unusable humidity."
    ) in _flat(matrix_page)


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


def test_omsimulator_package_is_pinned_where_the_page_says() -> None:
    """Every ``apt-get install`` of omsimulator in the workflow takes ``OMSIMULATOR_APT``, the build the page names.

    The host-tests page, where the OMSimulator job is described, names it.
    """
    loaded = _workflow("compat.yml")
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


def test_every_row_gives_the_date_and_run_it_was_checked_in(matrix_page: str) -> None:
    """The last cell of a row is the date of the CI run it was checked against, linked to that run."""
    checked = re.compile(r"`\d{4}-\d{2}-\d{2} <https://github\.com/bet-lab/TMHP/actions/runs/\d+>`__")
    _, *rows = _rows(matrix_page)
    assert len(rows) >= 6
    for row in rows:
        assert checked.fullmatch(row[-1]), row[0]


def test_the_matrix_shows_the_hosts_the_workflows_run(matrix_page: str) -> None:
    """Hosts, versions, FMI versions, platforms and levels are those of the two workflows and of the CI policy."""
    compat = _workflow("compat.yml")
    jobs = compat["jobs"]
    fmi = {"fmi2": "2.0", "fmi3": "3.0"}
    system = {"ubuntu-24.04": "Linux", "windows-2025": "Windows"}
    word = {"pass": "Pass", "fail": "Fail", "blocked": "Blocked", "n/a": "–"}
    passed = ("Pass", "Pass", "Pass", "Pass", "–")
    coupled = ("Pass", "Pass", "Pass", "–", "Pass")

    def everywhere(job: str) -> str:
        axes = jobs[job]["strategy"]["matrix"]
        versions, systems = [fmi[name] for name in axes["fmi"]], [system[name] for name in axes["os"]]
        return f"FMI {' and '.join(versions)}, {' and '.join(systems)}"

    expected: dict[tuple[str, str], tuple[str, ...]] = {
        ("FMPy", everywhere("fmpy")): passed,
        (f"fmusim {jobs['fmusim']['env']['FMUSIM_RELEASE'].removeprefix('v')}", everywhere("fmusim")): passed,
    }
    release = re.fullmatch(r"\S+ \((R\w+)\) (Update \d+)", SIM_VERSION)
    assert release is not None
    assert {step["with"]["release"] for step in jobs["simulink"]["steps"] if "release" in step.get("with", {})} == {
        release[1]
    }
    omsimulator = OMS_VERSION.split("~")[0]
    openmodelica = compat["env"]["OMSIMULATOR_APT"].split("-")[0]
    for job, limited, name in (
        ("simulink", "Simulink", f"Simulink {release[1]} {release[2]}"),
        ("openmodelica", "OMSimulator", f"OMSimulator {omsimulator}"),
    ):
        assert {row["fmi"] for row in jobs[job]["strategy"]["matrix"]["include"]} == {"fmi2", "fmi3"}
        of = f" of OpenModelica {openmodelica}" if job == "openmodelica" else ""
        expected[(name + of, "FMI 2.0, Linux")] = passed
        expected[(name, "FMI 3.0, Linux")] = tuple(word[EXPECTED_LEVELS[limited][level]] for level in LEVELS)
    buildings = re.fullmatch(r"OMSimulator \+ Buildings (\S+)", jobs["buildings"]["name"])
    assert buildings is not None
    assert any("--fmi fmi2 --scenario S1" in _flat(step.get("run", "")) for step in jobs["buildings"]["steps"])
    expected[
        (
            f"Modelica Buildings Library {buildings[1]}, in OMSimulator",
            "FMI 2.0 FMU with the library's weather reader, Linux",
        )
    ] = coupled
    plants = _workflow("energyplus.yml")["jobs"]["plant"]["strategy"]["matrix"]["include"]
    versions = ", ".join(plant["tag"].removeprefix("v") for plant in plants)
    expected[(f"EnergyPlus {versions}", "Python plugin, Linux")] = coupled

    header, *rows = _rows(matrix_page)
    assert [name.split(" ")[0] for name in header[2:7]] == list(LEVELS)

    def plain(cell: str) -> str:
        cell = re.sub(r"(?::doc:)?`([^`<]+) <[^`]+>`_{0,2}", r"\1", cell)
        return re.sub(r":[\w-]+:`([^`]+)`", r"\1", cell)

    shown = {(plain(row[0]), plain(row[1])): tuple(plain(cell) for cell in row[2:7]) for row in rows}
    assert len(shown) == len(rows)
    # FMPy is a package of the locked environment; the row names the release its run used.
    (fmpy,) = [host for host, _ in shown if host.startswith("FMPy ")]
    assert re.fullmatch(r"FMPy \d+\.\d+\.\d+", fmpy)
    assert {("FMPy" if host == fmpy else host, path): levels for (host, path), levels in shown.items()} == expected


def test_each_note_links_the_procedure_for_its_own_host(matrix_page: str) -> None:
    """The notes and the untested hosts link their procedure, and each label sits on that host's heading."""
    untested, rest = matrix_page.split("\nThese paths have no result:\n", 1)[1].split("\nCompatibility levels\n", 1)
    notes = rest.split("\nNotes on each host\n", 1)[1].split("\nHow a host is tested\n", 1)[0]
    linked = {
        _flat(row.split("\n     - ")[0]): set(re.findall(r":ref:`((?:compat|manual)-[^`]+)`", row))
        for row in re.split(r"^   \* - ", notes, flags=re.MULTILINE)[2:]
    }
    assert {host: refs for host, refs in linked.items() if refs} == {
        "FMPy, fmusim": {"compat-fmpy"},
        "OMSimulator": {"compat-omsimulator"},
        "Simulink": {"compat-simulink"},
    }
    (manual,) = [item for item in re.split(r"^- ", untested, flags=re.MULTILINE) if ":ref:`manual-hosts`" in item]
    assert manual.startswith("**Dymola** and **MATLAB** through ``pyenv`` have not been tested.")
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
    """The procedures page opens by naming the page that shows the results and the one that defines a run."""
    intro = re.sub(r"\s+", " ", HOST_TESTS.read_text(encoding="utf-8").split("Running the tests\n")[0])
    assert intro.split("=== ")[-1].strip() == (
        "Run a host of :doc:`/integrations/compatibility` on your own machine: the command line that writes a "
        "scenario's inputs, the same-commit reference and the receipt, the job each CI host runs, and the procedure "
        "for the hosts the CI cannot run. :doc:`host-protocol` defines the scenarios, the tolerances and the receipt "
        "format, and gives the sources."
    )


def test_the_update_procedure_is_on_the_host_tests_page(matrix_page: str) -> None:
    """The compatibility page says what a row's date and link are; how a row is updated is for contributors."""
    flat = _flat(matrix_page)
    assert "pull request" not in flat.lower()
    assert "edited by hand" not in flat
    assert (
        "Each date links the CI run it was checked in, whose job summaries and artifacts hold the receipts."
    ) in flat
    procedures = _flat(HOST_TESTS.read_text(encoding="utf-8"))
    section = procedures.split(".. _compat-ci-runs: CI runs and the matrix ===", 1)[1].split(".. _", 1)[0]
    for words in (
        "The EnergyPlus plugin row of the compatibility matrix runs in ``energyplus.yml``, one job per EnergyPlus "
        "release, each leaving a receipt.",
        "on pull requests and ``main`` pushes that touch ``src/tmhp/integrations/``, ``tests/compat/``, the FMU "
        "build helper, the workflow, ``pyproject.toml`` or ``uv.lock``, and once a month",
        "That workflow is informational, not a required check: a red job is a finding about a host",
        f"* OMSimulator {OMS_VERSION.split('~')[0]} (``{OMS_VERSION}``) refuses the FMI 3.0 archive in all four "
        "scenarios, blocking L0 through L3.",
        f"* Simulink R2026b Update 3 (``{SIM_VERSION.split(' ')[0]}``) passes L0 through L2 in S3 with FMI 3.0.",
        "each FMI version of Simulink and the FMI 2.0 OMSimulator runs put S3 in a job of its own, apart from S1 and "
        "both S2 runs. The OMSimulator FMI 3.0 job keeps all four scenarios together",
        "The levels, versions and dates of the matrix are edited by hand in a pull request, from the receipts.",
        "A pull request that changes a row checks it against its own run and updates the date and the link.",
    ):
        assert words in section, words
    # The triggers the section names are the workflow's: the same paths on both events, main only, once a month.
    compat = _workflow("compat.yml")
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
    assert _workflow("energyplus.yml")["name"] == "EnergyPlus"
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
