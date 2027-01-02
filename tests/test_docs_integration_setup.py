"""What the integration guides say a user needs to set up, checked against the adapters, the CI and the sample.

``integrations/index.rst`` opens with a "Can I…?" table; ``integrations/energyplus-python.rst`` gives the
install, the sample IDF, the meters, the environment variables and the condenser guard; and
``integrations/fmu.rst`` gives the runtime caveats and the settings the FMU does not expose. Each claim is read
off the page and compared with the code, ``.github/workflows/energyplus.yml``, ``tests/energyplus/plant.idf``
or the model.
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
import os
import re
import subprocess
import sys
import sysconfig
import warnings
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

from tests._docs_figures import flat, quotes, sentence, states, table
from tests.energyplus import run_smoke
from tmhp import AirSourceHeatPumpBoiler
from tmhp.calc_util import C2K
from tmhp.compressor_envelope import condensing_tank_reach, smallest_duty_on_condensing_limit
from tmhp.enex_functions import calc_mixing_valve_temp
from tmhp.integrations import energyplus_plugin as plugin
from tmhp.integrations._fmi_common import preset_kwargs

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS = REPO_ROOT / "docs" / "source"
ADAPTERS = REPO_ROOT / "src" / "tmhp" / "integrations"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "energyplus.yml"
SAMPLE = REPO_ROOT / "tests" / "energyplus" / "plant.idf"
SAMPLE_URL = "https://github.com/bet-lab/TMHP/blob/main/tests/energyplus/plant.idf"


def _raw(relative: str) -> str:
    return (DOCS / relative).read_text(encoding="utf-8")


def _page(relative: str) -> str:
    return flat(_raw(relative))


def _section(relative: str, title: str) -> str:
    """The text under the heading ``title`` up to the next heading of the same or a higher level."""
    text = _raw(relative)
    match = re.search(rf"^{re.escape(title)}\n([=\-~^]+)\n", text, re.MULTILINE)
    assert match, f"{relative}: no heading {title!r}"
    rest = text[match.end() :]
    following = re.search(r"^[^\n]+\n[=\-~^]{3,}\n", rest, re.MULTILINE)
    return flat(rest[: following.start()] if following else rest)


def _can_i(question: str) -> str:
    """The answer cell of a "Can I…?" row."""
    rows = re.findall(r"\* - (.+?)\n\s+- (.+?)(?=\n\s*\* - |\n\S|\Z)", _raw("integrations/index.rst"), re.DOTALL)
    answers = {flat(q): flat(a) for q, a in rows}
    assert question in answers, f"no row {question!r}: {list(answers)}"
    return answers[question]


def _workflow_releases() -> list[str]:
    """The EnergyPlus release tags the CI's plant job runs, as ``24.2.0``."""
    return re.findall(r"^\s+tag: v(\d+\.\d+\.\d+)$", WORKFLOW.read_text(encoding="utf-8"), re.MULTILINE)


def _english_list(items: list[str]) -> str:
    return ", ".join(items[:-1]) + f" and {items[-1]}"


# --- The "Can I…?" table ----------------------------------------------------------------------------------


def _constructed_models(path: Path) -> set[str]:
    """Names of the ``tmhp`` model classes an adapter module calls."""
    models = {"AirSourceHeatPumpBoiler", "AirSourceHeatPump", "GroundSourceHeatPumpBoiler"}
    models |= {"GroundSourceHeatPump", "GroundSourceHeatPumpEmpirical", "WaterSourceHeatPumpBoiler"}
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in models
    }


def test_the_overview_opens_with_what_runs_where() -> None:
    page = _raw("integrations/index.rst")
    first_heading = re.search(r"^([^\n]+)\n=+\n", page.split("============\nIntegrations\n============\n")[1], re.M)
    assert first_heading and first_heading[1] == "Can I…?"
    assert flat(page).startswith(
        "============ Integrations ============ Only :class:`~tmhp.AirSourceHeatPumpBoiler` (ASHPB) runs inside "
        "another program."
    )
    for module in ("energyplus_plugin.py", "fmu.py", "fmu3.py"):
        assert _constructed_models(ADAPTERS / module) == {"AirSourceHeatPumpBoiler"}, module
    assert _can_i("Run another TMHP model in EnergyPlus or as an FMU?") == "No. Run it in Python."
    opening = flat(page).split("Can I…?")[0].rstrip()
    assert opening.endswith(
        "In EnergyPlus, a Python plugin answers each heating request with its "
        ":meth:`~tmhp.AirSourceHeatPumpBoiler.analyze_steady`, and reuses the result when the rounded inputs "
        "repeat; an FMI master calls its :meth:`~tmhp.AirSourceHeatPumpBoiler.step` at each communication step "
        "through an FMU. Run the other models in Python. The adapters are optional. ``import tmhp`` loads none of "
        "them, and the FMU tooling comes with the ``integrations`` extra. .. _integrations-can-i:"
    )
    for relative, sentence_ in (
        ("integrations/energyplus-python.rst", "Only the ASHPB runs in EnergyPlus; run the other models in Python."),
        ("integrations/fmu.rst", "Only the ASHPB is exported as an FMU; run the other models in Python."),
        ("integrations/index.rst", "Every model runs directly in Python."),
        (
            "integrations/index.rst",
            "EnergyPlus owns the plant loop and tank state; TMHP answers each heating request through "
            "``analyze_steady()``.",
        ),
        (
            "integrations/fmu.rst",
            "Simulink on Linux also needs ``PYTHONHOME`` set to the interpreter's prefix (:ref:`compat-simulink`).",
        ),
        (
            "integrations/energyplus-python.rst",
            "TMHP answers each heating request with a refrigerant-cycle-resolved steady state through "
            ":meth:`~tmhp.AirSourceHeatPumpBoiler.analyze_steady`, and reuses it when the rounded inputs repeat.",
        ),
    ):
        assert sentence_ in flat(_raw(relative)), relative


def test_simulink_sets_the_python_home_the_fmu_page_names() -> None:
    runner = (REPO_ROOT / "tests" / "compat" / "hosts" / "simulink" / "run.py").read_text(encoding="utf-8")
    assert 'env["PYTHONHOME"] = sys.base_prefix' in runner
    assert "``PYTHONHOME`` set to the interpreter's prefix" in flat(_raw("contributing/host-tests.rst"))


def test_the_plugin_solves_only_heating_requests_and_reuses_repeated_inputs() -> None:
    """The opening's account of the plugin: no solve without a load, one solve for repeated inputs."""
    from tests.test_energyplus_plugin import CP_WATER, _FakeApi, _surrogate_handles

    calls = []

    class _CountingModel:
        def analyze_steady(self, **kwargs):
            calls.append(kwargs)
            return {"converged": True, "failure_reason": "none", "Q_ref_tank [W]": 8000.0, "E_cmp [W]": 2000.0}

    surrogate = plugin.TmhpPlantSurrogate()
    surrogate._requested = True
    surrogate._need = False
    surrogate.h = _surrogate_handles()
    surrogate.hp = _CountingModel()
    surrogate._cache.clear()
    surrogate.api = _FakeApi({1: 50.0, 2: 1.0, 3: CP_WATER, 4: 0.0, 7: 7.0})
    for load in (0.0, 8000.0, 8000.0):
        surrogate.api.exchange.values[4] = load
        assert surrogate.on_user_defined_component_model(object()) == 0
    assert len(calls) == 1


def test_import_tmhp_loads_no_adapter() -> None:
    code = "import sys, tmhp; print(sorted(m for m in sys.modules if m.startswith('tmhp.integrations')))"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"
    assert "``import tmhp`` loads none of them" in _page("integrations/index.rst")


def test_verified_energyplus_releases_platform_and_python_are_the_ci_matrix() -> None:
    workflow = WORKFLOW.read_text(encoding="utf-8")
    releases = _workflow_releases()
    assert releases == ["24.2.0", "25.2.0", "26.2.0"]
    assert all(name.endswith("-Linux-Ubuntu24.04-x86_64") for name in re.findall(r"release: (\S+)", workflow))
    assert set(re.findall(r"runs-on: (\S+)", workflow)) == {"ubuntu-24.04"}
    (python,) = re.findall(r'UV_PYTHON: "(\d+\.\d+)"', workflow)
    assert python == "3.12"
    verified = f"Verified with EnergyPlus {_english_list(releases)} on Ubuntu 24.04 x86-64"
    assert _can_i("Run a TMHP heat pump inside EnergyPlus?").endswith(
        f"{verified}; the embedded Python of each release is {python}."
    )
    contract = _section("integrations/energyplus-python.rst", "Runtime contract")
    assert f"must be built for that interpreter: Python {python} for EnergyPlus 24.2, 25.2 and 26.2." in contract
    assert (
        f"The plugin is verified with EnergyPlus {_english_list(releases)}, the official releases for "
        f"Ubuntu 24.04 x86-64, run on Ubuntu 24.04 with Python {python}"
    ) in contract
    assert ", ".join(releases) in plugin.__doc__.replace(" and ", ", ")


def test_the_ci_sample_is_linked_where_users_start() -> None:
    assert SAMPLE_URL in _can_i("Start from a working EnergyPlus model?")
    guide = _raw("integrations/energyplus-python.rst")
    assert guide.count(SAMPLE_URL) == 2
    assert ".. _ep-sample-idf:" in guide


def test_fmu_platforms_in_the_table_are_the_archives() -> None:
    from tests._fmu_build import PLATFORMS_WITH_BINARIES, PYTHONFMU3_PLATFORMS_WITH_BINARIES

    assert {"linux64", "win64"} == PLATFORMS_WITH_BINARIES
    assert {"darwin64"} == PYTHONFMU3_PLATFORMS_WITH_BINARIES - PLATFORMS_WITH_BINARIES
    assert _can_i("Run the FMU on macOS?") == (
        "The FMI 3.0 archive, yes: it carries macOS x86-64 and arm64 binaries. The FMI 2.0 archive carries "
        "Linux and Windows x86-64 only."
    )
    versions = table(_raw("integrations/fmu.rst"), ".. _fmu-two-versions:")
    assert versions["Difference"] == ["FMI 2.0", "FMI 3.0"]
    assert versions["Binaries"] == [
        "Linux and Windows (x86-64)",
        "Linux and Windows (x86-64), macOS (x86-64 and arm64)",
    ]


def test_matlab_needs_the_integrations_extra() -> None:
    tree = ast.parse((ADAPTERS / "fmu.py").read_text(encoding="utf-8"))
    imported = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert "pythonfmu" in imported
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    extra = pyproject.split("integrations = [", 1)[1].split("]", 1)[0]
    assert '"pythonfmu' in extra
    assert "installed with the ``integrations`` extra (the slave class below imports PythonFMU)" in _page(
        "contributing/host-tests.rst"
    )
    assert "with TMHP installed with the ``integrations`` extra" in _can_i("Call TMHP from MATLAB?")


# --- EnergyPlus: install and sample ---------------------------------------------------------------------


def test_the_guide_installs_tmhp_as_the_ci_does() -> None:
    workflow = WORKFLOW.read_text(encoding="utf-8")
    (ci_install,) = re.findall(r"run: (uv sync [^\n]+)", workflow)
    (ci_python,) = re.findall(r'UV_PYTHON: "([\d.]+)"', workflow)
    contract = _raw("integrations/energyplus-python.rst").split("Runtime contract\n================")[1]
    blocks = re.findall(r"\.\. code-block:: bash\n\n((?: {6}[^\n]*\n)+)", contract)
    assert ci_install == "uv sync --locked --no-dev --no-editable" and ci_python == "3.12"
    assert [block.strip() for block in blocks] == [ci_install.replace("uv sync", f"uv sync --python {ci_python}")]
    assert f"Install TMHP into a Python {ci_python} environment" in flat(contract)
    template = (REPO_ROOT / "tests" / "energyplus" / "run_smoke.py").read_text(encoding="utf-8")
    assert 'site_packages=sysconfig.get_path("purelib")' in template
    assert ".venv/bin/python -m tests.energyplus.run_smoke" in workflow
    assert "``.venv/bin/python -c \"import sysconfig; print(sysconfig.get_path('purelib'))\"``" in flat(contract)


def test_an_editable_install_is_not_found_from_its_site_packages_alone() -> None:
    """EnergyPlus inserts search paths into ``sys.path`` without reading ``.pth`` files: ``python -S`` does the same.

    An editable install puts only a ``.pth`` file into ``site-packages``; the checkout's ``src`` folder makes
    it importable again. A regular install is found from ``site-packages`` alone.
    """
    purelib = sysconfig.get_path("purelib")
    editable = not (Path(purelib) / "tmhp").is_dir()
    probe = "import sys; sys.path[:0] = sys.argv[1:]; import tmhp; print(tmhp.__file__)"

    def found(*paths: str) -> bool:
        done = subprocess.run([sys.executable, "-I", "-S", "-c", probe, *paths], capture_output=True, text=True)
        return done.returncode == 0

    if editable:
        assert any(".pth" in item.name for item in Path(purelib).iterdir())
        assert not found(purelib)
        assert found(purelib, str(REPO_ROOT / "src"))
    else:
        assert found(purelib)
    contract = _section("integrations/energyplus-python.rst", "Runtime contract")
    assert "With an editable install, name the checkout's ``src`` folder as a second search path." in contract


def test_the_sample_section_describes_the_sample() -> None:
    idf = SAMPLE.read_text(encoding="utf-8")
    section = _section("integrations/energyplus-python.rst", "The sample plant")
    (version,) = re.findall(r"^Version, (\d+\.\d+);$", idf, re.MULTILINE)
    (design_day,) = re.findall(r"^SizingPeriod:DesignDay, [^,]+, \d+, \d+, (WinterDesignDay), ([\d.]+),", idf, re.M)
    (set_point,) = re.findall(r"^Schedule:Compact, Main Loop Temp Sch, .*UNTIL: 24:00, (\d+);$", idf, re.M)
    assert design_day[0] == "WinterDesignDay"
    assert (
        f"is a complete EnergyPlus {version} model: one winter design day at {float(design_day[1]):g} °C, a plant "
        f"loop held at {set_point} °C by a scheduled set point, a variable-speed pump, the TMHP component on the "
        "supply side and a scheduled ``LoadProfile:Plant`` on the demand side."
    ) in section
    assert "\nPump:VariableSpeed, " in idf and "\nLoadProfile:Plant, " in idf
    assert "Branch, Heating Branch, , PlantComponent:UserDefined, ASHPB_UserDefined," in idf
    assert f"The CI runs it with EnergyPlus {_english_list(_workflow_releases())}." in section


def test_the_included_idf_excerpts_are_the_intended_objects() -> None:
    """``literalinclude`` starts at the first line holding ``start-at``: it has to be the object meant."""
    guide = _raw("integrations/energyplus-python.rst")
    includes = re.findall(
        r"\.\. literalinclude:: \.\./\.\./\.\./tests/energyplus/plant\.idf\n"
        r"   :language: text\n   :start-at: ([^\n]+)\n   :end-at: ([^\n]+)\n",
        guide,
    )
    lines = SAMPLE.read_text(encoding="utf-8").splitlines()
    first = {}
    for start, end in includes:
        begin = next(i for i, line in enumerate(lines) if start in line)
        stop = next(i for i, line in enumerate(lines) if i >= begin and end in line)
        first[lines[begin].split(",")[0]] = lines[begin : stop + 1]
    assert list(first) == ["PlantComponent:UserDefined", "PythonPlugin:Instance"]
    (component,) = first["PlantComponent:UserDefined"]
    assert component.endswith(", TMHP Init, TMHP Sim;")
    plugin_objects = [line.split(",")[0] for line in first["PythonPlugin:Instance"]]
    assert plugin_objects[:4] == ["PythonPlugin:Instance", "PythonPlugin:Instance", "PythonPlugin:SearchPaths"] + [
        "PythonPlugin:Variables"
    ]
    assert first["PythonPlugin:Instance"][-1] == "Output:Meter, Electricity:Facility, Hourly;"
    assert "@SITE_PACKAGES@" in "\n".join(first["PythonPlugin:Instance"])
    assert "``@SITE_PACKAGES@`` is the CI's placeholder" in _page("integrations/energyplus-python.rst")


def test_the_sample_is_started_as_the_ci_starts_it() -> None:
    """The command of the page has the flags of ``run_smoke.run``, and the two lines the CI fills in are named."""
    tree = ast.parse((REPO_ROOT / "tests" / "energyplus" / "run_smoke.py").read_text(encoding="utf-8"))
    (call,) = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and ast.unparse(node.func) == "subprocess.run"
        and "TMHP_PLUGIN_LOG" in ast.unparse(node)
    ]
    assert ast.unparse(call.args[0]) == "[energyplus, '-D', '-d', output, model]"
    section = _section("integrations/energyplus-python.rst", "The sample plant")
    assert 'TMHP_PLUGIN_LOG="$PWD/plugin.log" energyplus -D -d out plant.idf' in section
    filled = run_smoke.model_text("25.2", site_packages="/env/site-packages").splitlines()
    changed = [
        line for line, sample in zip(filled, SAMPLE.read_text("utf-8").splitlines(), strict=True) if line != sample
    ]
    assert changed == ["Version, 25.2;", "PythonPlugin:SearchPaths, TMHP paths, No, No, No, /env/site-packages;"]
    assert "For a later release, change the ``Version`` line too." in section


@pytest.mark.parametrize("name", ["energyplus-wiring", "energyplus-wiring-narrow"])
def test_the_wiring_drawing_shows_the_objects_of_the_sample(name: str) -> None:
    """Each object of the drawing is in the sample with the names, the classes and the kind the drawing gives it."""
    root = ElementTree.parse(DOCS / "_drawings" / f"{name}.svg").getroot()
    svg = "{http://www.w3.org/2000/svg}"
    objects: list[list[str]] = []
    for text in root.iter(f"{svg}text"):
        classes = text.attrib["class"].split()
        if "dw-code" not in classes:
            continue
        if "dw-strong" in classes:
            objects.append([])
        objects[-1].append(text.text or "")
    meters = [entry.pop() for entry in objects if entry[-1] == "Electricity:Facility"]
    assert meters == ["Electricity:Facility"]
    assert sorted(entry[0] for entry in objects) == [
        "PlantComponent:UserDefined",
        "PythonPlugin:Instance",
        "PythonPlugin:Instance",
        "PythonPlugin:OutputVariable",
        "PythonPlugin:SearchPaths",
        "PythonPlugin:Variables",
    ]
    sample = SAMPLE.read_text(encoding="utf-8").replace("@SITE_PACKAGES@", "site-packages")
    lines = [[field.strip(" ;") for field in line.split(",")] for line in sample.splitlines()]
    for kind, *fields in objects:
        assert any(line[0] == kind and set(fields) <= set(line) for line in lines), (kind, fields)
    assert f"Output:Meter, {meters[0]}, Hourly;" in sample


def test_the_meters_section_is_what_the_sample_declares_and_the_ci_checks() -> None:
    idf = SAMPLE.read_text(encoding="utf-8")
    (fields,) = re.findall(r"^PythonPlugin:OutputVariable, [^,]+, tmhp_E_cmp_J, Metered, (.*);$", idf, re.M)
    _, units, resource, group, end_use, subcategory = (field.strip() for field in fields.split(","))
    assert (units, resource, group, end_use, subcategory) == ("J", "Electricity", "Plant", "Heating", "TMHP")
    section = _section("integrations/energyplus-python.rst", "Electricity on EnergyPlus meters")
    assert f"with the resource type ``{resource}``, the group ``{group}`` and the end use ``{end_use}``" in section
    meters = list(run_smoke.METERS)
    assert meters == ["Heating:Electricity", "Electricity:Plant", "Electricity:Facility"]
    assert f"adds it to ``{meters[0]}``, ``{meters[1]}`` and ``{meters[2]}``" in section
    with_pump = [meter for meter, pump in run_smoke.METERS.items() if pump]
    assert with_pump == meters[1:]
    assert (
        f"The CI checks each hour that ``{meters[0]}`` equals the plugin's energy and that the plant and facility "
        "meters equal it plus the pump's electricity." in section
    )
    key, variable = run_smoke.PUMP_ELECTRICITY
    assert re.findall(rf"^Output:Variable, (\w+), {variable}, Hourly;$", idf, re.M | re.I) == ["Pump"]
    assert key == "PUMP"
    assert f"(``{subcategory}`` in the sample) is optional" in section
    assert re.findall(r"^Output:Meter, ([^,]+), Hourly;$", idf, re.M) == meters


# --- EnergyPlus: inputs, outputs and the stored solves ---------------------------------------------------


def test_the_input_table_is_what_the_plugin_reads_and_passes_on() -> None:
    from tests.test_energyplus_plugin import CP_WATER, _FakeApi, _surrogate_handles

    page = _raw("integrations/energyplus-python.rst")
    (header, columns), *inputs = table(page, ".. list-table:: What the plugin reads").items()
    assert [header, *columns] == ["EnergyPlus value", "Argument", "Meaning"]
    arguments = {name: cells[0].strip("`") for name, cells in inputs}
    source = inspect.getsource(plugin.TmhpPlantSurrogate._get_handles)
    internal = re.findall(r'"([\w ]+) for Plant Connection 1"', source)
    assert list(arguments) == [*internal, *plugin._WEATHER_VARIABLES.values()]
    calls = []

    class _Recorder:
        def analyze_steady(self, **kwargs):
            calls.append(kwargs)
            return {"converged": True, "failure_reason": "none", "Q_ref_tank [W]": 8000.0, "E_tot [W]": 2000.0}

    def call(**values: float) -> _FakeApi:
        """One plant call; the values are those behind the handles of ``_surrogate_handles``."""
        surrogate = plugin.TmhpPlantSurrogate()
        surrogate._requested, surrogate._need, surrogate.h = True, False, _surrogate_handles()
        surrogate.hp = _Recorder()
        read = {"t_in": 50.0, "mdot": 1.0, "cp": CP_WATER, "load": 8000.0, "t0": 7.0, "rh_out": 60.0, **values}
        surrogate.api = _FakeApi({surrogate.h[field]: value for field, value in read.items()})
        assert surrogate.on_user_defined_component_model(object()) == 0
        return surrogate.api

    call()
    behind = dict(zip(arguments, (50.0, 1.0, CP_WATER, 8000.0, 7.0, 0.6), strict=True))
    assert calls.pop() == {argument: behind[name] for name, argument in arguments.items() if argument != "None"}
    # The two rules of the table: no loop flow yet, and a load request the component does not take.
    (floor, off) = sentence(page, "At {} kg/s or less the plugin takes the design flow.") + sentence(
        page, "Below {} W the component is off."
    )
    assert float(floor) == plugin.MDOT_FLOOR
    api = call(mdot=float(floor))
    assert calls.pop()["m_dot_w"] == plugin.LOOP_DESIGN_VDOT * plugin.RHO_WATER == api.exchange.actuators[6]
    assert call(load=0.99 * float(off)).exchange.actuators[6] == 0.0 and not calls
    call(load=float(off))
    call(load=2.0 * plugin.HP_CAPACITY)
    assert [entry["Q_ref_tank"] for entry in calls] == [float(off), plugin.HP_CAPACITY]
    # And what it sets: the actuators of the connection, and the globals.
    (header, columns), *outputs = table(page, ".. list-table:: What the plugin sets").items()
    assert [header, *columns] == ["Actuator or global", "Unit", "Meaning"]
    assert {name.strip("`"): cells[0] for name, cells in outputs} == {
        **dict(zip(re.findall(r'"Plant Connection 1", "([\w ]+)"', source), ("°C", "kg/s"), strict=True)),
        plugin.ECMP_ENERGY_GLOBAL: "J",
        plugin.ECMP_POWER_GLOBAL: "W",
    }


def test_a_stored_answer_serves_the_inputs_the_page_calls_equal(monkeypatch) -> None:
    section = _section("integrations/energyplus-python.rst", "How one plant call works")
    temperature, request, flow, humidity = sentence(
        section,
        "the two temperatures to {} °C, the request to {} W, the flow to {} kg/s and the humidity to {} percentage point",
    )
    surrogate = plugin.TmhpPlantSurrogate()
    solves = []
    monkeypatch.setattr(surrogate.hp, "analyze_steady", lambda **kwargs: solves.append(kwargs) or {})
    point = {"t_in": 50.0, "t0": 7.0, "q_target": 8000.0, "m_dot": 1.0, "rh_out": 0.6}
    steps = {
        "t_in": float(temperature),
        "t0": float(temperature),
        "q_target": float(request),
        "m_dot": float(flow),
        "rh_out": float(humidity) / 100.0,
    }
    surrogate._solve(**point)
    for name, step in steps.items():
        solves.clear()
        surrogate._solve(**{**point, name: point[name] + 0.4 * step})
        assert not solves, name
        surrogate._solve(**{**point, name: point[name] + 0.6 * step})
        assert len(solves) == 1, name


# --- EnergyPlus: configuration and the condenser guard ----------------------------------------------------


def _environment_reads() -> dict[str, str | None]:
    """Each environment variable the plugin reads, with the default it passes (``None``: no default)."""
    tree = ast.parse((ADAPTERS / "energyplus_plugin.py").read_text(encoding="utf-8"))
    reads: dict[str, str | None] = {}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and ast.unparse(node.func.value) == "os.environ"
        ):
            name = node.args[0].value
            reads[name] = node.args[1].value if len(node.args) > 1 else None
        elif isinstance(node, ast.Subscript) and ast.unparse(node.value) == "os.environ":
            reads.setdefault(node.slice.value, None)
    return reads


def _numeric_environment_reads() -> set[str]:
    """The environment variables the plugin converts with ``float()`` when it loads."""
    tree = ast.parse((ADAPTERS / "energyplus_plugin.py").read_text(encoding="utf-8"))
    return {
        read.args[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "float" and node.args
        for read in [node.args[0]]
        if isinstance(read, ast.Call) and ast.unparse(read.func) == "os.environ.get"
    }


def test_the_configuration_table_lists_every_variable_the_plugin_reads() -> None:
    configuration = _section("integrations/energyplus-python.rst", "Configuration")
    (header, columns), *settings = table(_raw("integrations/energyplus-python.rst"), "Configuration\n====").items()
    assert [header, *columns] == ["Variable", "Default", "Meaning"]
    rows = {name.strip("`"): cells for name, cells in settings}
    reads = _environment_reads()
    assert set(rows) == set(reads)
    for name, default in reads.items():
        # "0" only marks a size that was not given: the plugin refuses it with a preset.
        shown = {None: "Unset", "0": "Unset", "": "Empty"}.get(default, f"``{default}``")
        assert rows[name][0] == shown, name
    assert "Empty: the model's own defaults." in configuration
    numbers = _numeric_environment_reads()
    sizes = ("TMHP_ASHPB_VDISP_CC", "TMHP_ASHPB_FAN_M3S")
    assert (
        "When ``TMHP_ASHPB_PRESET`` is set, ``{}`` and ``{}`` are required, finite and positive. Otherwise they are "
        "not used, but the plugin still reads them as numbers when it loads, so leave them unset rather than empty."
    ).format(*sizes) in configuration
    for name in sizes:
        assert name in numbers, name
        loaded = subprocess.run(
            [sys.executable, "-c", "import tmhp.integrations.energyplus_plugin"],
            env={**os.environ, name: "", "TMHP_ASHPB_PRESET": ""},
            capture_output=True,
            text=True,
        )
        assert loaded.returncode != 0 and "could not convert string to float" in loaded.stderr, name
    with pytest.raises(ValueError, match="V_cmp_disp_cc must be finite and > 0"):
        plugin._ashpb_model_kwargs(ref="R290", hp_capacity=15000.0, preset="validated_rule_set")
    assert plugin._ashpb_model_kwargs(ref="R290", hp_capacity=15000.0, V_cmp_disp_cc=-1.0) == {
        "ref": "R290",
        "hp_capacity": 15000.0,
    }
    wiring = _page("integrations/energyplus-python.rst").split("IDF wiring")[1]
    assert f"only the older global ``{plugin.ECMP_LEGACY_GLOBAL}`` still gets the timestep energy" in wiring


def test_the_log_section_names_the_lines_the_plugin_writes(monkeypatch, capsys) -> None:
    """The four kinds of line, and how often each appears, over a design day's worth of calls."""
    from tests.test_energyplus_plugin import CP_WATER, _FakeApi, _surrogate_handles

    page = _raw("integrations/energyplus-python.rst")
    (header, columns), *lines = table(page, ".. dropdown:: What the plugin logs").items()
    assert [header, *columns] == ["Line", "When", "Content"]
    assert [line.strip("`") for line, _ in lines] == ["[call …]", "[tally …]", "[outdoor RH final]", "[replay]"]
    when = {line.strip("`"): " ".join(cells[0].split()) for line, cells in lines}
    (calls,) = re.fullmatch(r"The first (\d+) heating calls", when["[call …]"]).groups()
    (tally,) = re.fullmatch(r"Every ([\d,]+) heating calls", when["[tally …]"]).groups()
    (hours,) = sentence(page, "The first heating call of each simulated hour, for the first {} such hours")
    assert int(hours) == plugin.REPLAY_LOG_LIMIT

    surrogate = plugin.TmhpPlantSurrogate()
    assert surrogate._tally_every == int(tally.replace(",", ""))
    surrogate._requested, surrogate._need, surrogate.h = True, False, _surrogate_handles()
    row = {
        "converged": True,
        "failure_reason": "none",
        "Q_ref_tank [W]": 8000.0,
        "E_tot [W]": 3000.0,
        "RH_out [-]": 0.84,
    }
    monkeypatch.setattr(surrogate, "_solve", lambda *args, rh_out: dict(row))
    surrogate._solve_args = {"T_tank_w": 50.0}
    surrogate.api = _FakeApi({1: 50.0, 2: 1.0, 3: CP_WATER, 4: 8000.0, 7: 7.0})
    clock = surrogate.api.exchange
    capsys.readouterr()
    for hour in range(30):
        clock.hour_value = hour
        for _ in range(2):
            assert surrogate.on_user_defined_component_model(object()) == 0
    surrogate._log_humidity_summary()
    written = capsys.readouterr().out.splitlines()
    assert sum(line.startswith("[call ") for line in written) == int(calls)
    assert sum(line.startswith("[replay] ") for line in written) == int(hours)
    assert sum(line.startswith("[outdoor RH final] run ") for line in written) == 1
    counts = "weather=30 clipped_to_100=0 default=0"
    assert any(line.startswith("[outdoor RH final]") and line.endswith(counts) for line in written)
    for name in re.findall(r"(\w+)=", counts):
        assert f"(``{name}``)" in flat(page)


def _guard_call(monkeypatch, result: dict, *, calls: int = 1):
    """Drive the plugin's simulation manager with a canned cycle result; returns the surrogate."""
    from tests.test_energyplus_plugin import CP_WATER, _FakeApi, _surrogate_handles

    surrogate = plugin.TmhpPlantSurrogate()
    surrogate._requested = True
    surrogate._need = False
    surrogate.h = _surrogate_handles()
    monkeypatch.setattr(surrogate, "_solve", lambda *args, rh_out: dict(result))
    surrogate.api = _FakeApi({1: 50.0, 2: 1.0, 3: CP_WATER, 4: 8000.0, 7: 7.0})
    for _ in range(calls):
        assert surrogate.on_user_defined_component_model(object()) == 0
    return surrogate


def test_the_condenser_guard_section_is_what_the_plugin_does(monkeypatch) -> None:
    section = _section("integrations/energyplus-python.rst", "Condenser guard")
    assert f'(``failure_reason == "{plugin.GUARD_TRIP_REASON}"``)' in section
    (limit,) = sentence(section, "naming the reason and the inlet, outdoor and requested values, up to {} per run")
    assert int(limit) == plugin.GUARD_WARNING_LIMIT
    tripped = _guard_call(
        monkeypatch,
        {"converged": False, "failure_reason": plugin.GUARD_TRIP_REASON, "Q_ref_tank [W]": 6e3, "E_cmp [W]": 2e3},
        calls=plugin.GUARD_WARNING_LIMIT + 2,
    )
    ex, handles = tripped.api.exchange, tripped.h
    assert ex.actuators[handles["mdot_act"]] == 0.0
    assert ex.actuators[handles["t_out_act"]] == 50.0
    assert ex.globals[handles["e_cmp_j"]] == 0.0 and ex.globals[handles["e_cmp_w"]] == 0.0
    warned = tripped.api.runtime.warnings
    assert len(warned) == plugin.GUARD_WARNING_LIMIT
    assert all(plugin.GUARD_TRIP_REASON in text and "T_in=50.00C" in text for text in warned)
    assert "suppressed" in warned[-1] and not any("suppressed" in text for text in warned[:-1])
    off = _guard_call(monkeypatch, {"converged": True, "failure_reason": "compressor_min_speed", "Q_ref_tank [W]": 0.0})
    assert off.api.exchange.actuators[off.h["mdot_act"]] == 1.0
    assert off.api.exchange.actuators[off.h["t_out_act"]] == 50.0
    assert "keeps the requested flow and sets the outlet to the inlet temperature" in section


# --- FMU ---------------------------------------------------------------------------------------------------


def _initialization_call(module: str) -> str:
    """The model construction in the adapter's ``exit_initialization_mode``."""
    tree = ast.parse((ADAPTERS / f"{module}.py").read_text(encoding="utf-8"))
    (method,) = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "exit_initialization_mode"]
    (call,) = [
        n
        for n in ast.walk(method)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "AirSourceHeatPumpBoiler"
    ]
    return ast.unparse(call)


def _fmu_default_ref(module: str) -> str:
    tree = ast.parse((ADAPTERS / f"{module}.py").read_text(encoding="utf-8"))
    (value,) = [
        n.value.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "self.ref" and isinstance(n.value, ast.Constant)
    ]
    return value


def test_the_fmu_settings_it_does_not_expose_are_the_model_defaults() -> None:
    for module in ("fmu", "fmu3"):
        assert _initialization_call(module) == (
            "AirSourceHeatPumpBoiler(ref=self.ref, hp_capacity=self.hp_capacity, **preset_kwargs)"
        ), module
        assert _fmu_default_ref(module) == "R290", module
    section = _section("integrations/fmu.rst", "What the FMU does not expose")
    assert "``AirSourceHeatPumpBoiler(ref=ref, hp_capacity=hp_capacity)``" in section
    model = AirSourceHeatPumpBoiler(hp_capacity=15000.0)
    assert model.ref == "R290"
    litres, radius, height = sentence(section, "the tank: {} L (radius ``r0`` {} m, height ``H`` {} m)")
    quotes(litres, model.V_tank_full * 1000.0, "tank volume [L]")
    defaults = inspect.signature(AirSourceHeatPumpBoiler).parameters
    quotes(radius, defaults["r0"].default, "r0 [m]")
    quotes(height, defaults["H"].default, "H [m]")
    lower, upper = sentence(section, "the heat pump charges the tank from {} °C to {} °C")
    quotes(lower, model.T_tank_w_lower_bound, "lower set point")
    quotes(upper, model.T_tank_w_upper_bound, "upper set point")
    (delivered,) = sentence(section, "a mixing valve blends tank and mains water to {} °C. It passes the mains")
    quotes(delivered, model.T_mix_w_out, "mixed-water temperature")
    assert (
        "It passes the mains water alone while the mains is at least that warm, and otherwise the tank water "
        "alone while the tank is cooler than that." in section
    )
    target = C2K(model.T_mix_w_out)
    for tank, mains, out, tank_share in ((60.0, 15.0, model.T_mix_w_out, None), (30.0, 15.0, 30.0, 1.0)):
        mixed = calc_mixing_valve_temp(C2K(tank), C2K(mains), target)
        assert mixed["T_mix_w_out"] == pytest.approx(out), (tank, mains)
        assert tank_share is None or mixed["alp"] == tank_share
    for tank in (60.0, 30.0):
        mixed = calc_mixing_valve_temp(C2K(tank), C2K(45.0), target)
        assert mixed["alp"] == 0.0 and mixed["T_mix_w_out"] == pytest.approx(45.0), tank
    assert "The FMU's default refrigerant is ``R290``, the model's own." in section
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        # 40 cm3/rev: R290 reaches the 15 kW nameplate with it, not with 30 cm3/rev.
        kwargs = {
            ref: preset_kwargs(
                "validated_rule_set", ref=ref, hp_capacity=15000.0, V_cmp_disp_cc=40.0, dV_fan_a_rated=1.5
            )
            for ref in ("R290", "R32")
        }
        r290 = AirSourceHeatPumpBoiler(ref="R290", hp_capacity=15000.0)
        r290_preset = AirSourceHeatPumpBoiler(ref="R290", hp_capacity=15000.0, **kwargs["R290"])
        r290_warnings = len(caught)
        r32 = AirSourceHeatPumpBoiler(ref="R32", hp_capacity=15000.0)
        preset = AirSourceHeatPumpBoiler(ref="R32", hp_capacity=15000.0, **kwargs["R32"])
        blend = AirSourceHeatPumpBoiler(ref="R407C", hp_capacity=15000.0)
    assert r290_warnings == 0, [str(w.message) for w in caught]
    assert sum("compressor envelope of R32" in str(w.message) for w in caught) == 2
    assert sum("compressor envelope of R407C" in str(w.message) for w in caught) == 1
    (r290_limit,) = sentence(section, "Its condensing limit, {} °C, lies above the upper set point plus the tank")
    quotes(r290_limit, r290.T_cond_max, "R290 condensing limit")
    for hp in (r290, r290_preset):
        assert hp.T_cond_max > hp.T_tank_w_upper_bound + hp.hp_capacity / hp.K_tank_hx
        bounds = (hp.T_tank_w_lower_bound, hp.T_tank_w_upper_bound)
        assert bounds == (model.T_tank_w_lower_bound, model.T_tank_w_upper_bound)
    assert (
        "so the set points above hold with or without the ``validated_rule_set`` preset and building the model "
        "issues no warning." in section
    )
    # The cap is the bubble point at the limit's pressure less the approach at the smallest duty: the limit itself for a pure
    # refrigerant (R32), lower by the glide for a blend (R407C: 61.2 °C at a 65 °C limit).
    assert (
        "caps the upper set point at the bubble point at its condensing limit's pressure less the approach at the "
        "smallest duty the compressor runs at, and building the model issues a warning. For a pure refrigerant that bubble point is the condensing limit "
        "itself; for a blend it lies lower by the glide." in section
    )
    approaches = []
    for hp in (r32, preset, blend):
        smallest = smallest_duty_on_condensing_limit(
            hp,
            hp._frost_free_steady_floor(hp.charge_limit_reference_C),
            solve=hp._frost_free_steady_cycle(hp.charge_limit_reference_C),
        )
        approaches.append(smallest / hp.K_tank_hx)
        assert hp.T_tank_w_upper_bound == pytest.approx(condensing_tank_reach(hp) - approaches[-1], abs=1e-9), hp.ref
    assert condensing_tank_reach(r32) == pytest.approx(r32.T_cond_max, abs=1e-6)
    assert condensing_tank_reach(blend) < blend.T_cond_max - 1.0
    (limit,) = sentence(section, "The R32 condensing limit is {} °C:")
    quotes(limit, r32.T_cond_max, "R32 condensing limit")
    lower, upper, approach, preset_lower, preset_upper, preset_approach = sentence(
        section,
        'with ``ref = "R32"`` the tank is charged from {} °C to {} °C without a preset, with a {} K approach '
        "at that duty, and from {} °C to {} °C with the ``validated_rule_set`` preset, whose tank heat exchanger works against "
        "the tank temperature without circulating water and has a {} K approach.",
    )
    quotes(lower, r32.T_tank_w_lower_bound, "R32 lower set point")
    quotes(upper, r32.T_tank_w_upper_bound, "R32 upper set point")
    quotes(approach, approaches[0], "tank heat-exchanger approach at the smallest duty")
    quotes(preset_lower, preset.T_tank_w_lower_bound, "R32 lower set point, preset")
    quotes(preset_upper, preset.T_tank_w_upper_bound, "R32 upper set point, preset")
    quotes(preset_approach, approaches[1], "tank heat-exchanger approach at the smallest duty, preset")
    assert kwargs["R32"]["m_dot_w_rated"] == 0.0 and r32.m_dot_w_rated > 0.0


def _plugin_default(variable: str) -> str:
    """The default the EnergyPlus plugin gives ``os.environ.get(variable, default)``."""
    tree = ast.parse(Path(plugin.__file__).read_text(encoding="utf-8"))
    (value,) = [
        n.args[1].value
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and ast.unparse(n.func) == "os.environ.get"
        and len(n.args) == 2
        and isinstance(n.args[0], ast.Constant)
        and n.args[0].value == variable
    ]
    return value


def test_the_tables_give_the_adapters_default_refrigerant() -> None:
    (fmu,) = re.findall(r"\* - ``ref``\s+- ``(\w+)``\s+- Refrigerant name\.", _raw("integrations/fmu.rst"))
    assert {_fmu_default_ref(module) for module in ("fmu", "fmu3")} == {fmu}
    (energyplus,) = re.findall(
        r"\* - ``TMHP_ASHPB_REF``\s+- ``(\w+)``\s+- Refrigerant name\.",
        _raw("integrations/energyplus-python.rst"),
    )
    assert _plugin_default("TMHP_ASHPB_REF") == energyplus


@pytest.mark.parametrize(("adapter", "slave"), [("fmu", "TmhpAshpbSlave"), ("fmu3", "TmhpAshpbFmi3Slave")])
def test_the_fmu_tables_list_the_variables_the_archives_declare(adapter: str, slave: str) -> None:
    """Parameters, inputs and outputs of the page: the names, start values, units and types of the archive."""
    pytest.importorskip({"fmu": "pythonfmu", "fmu3": "pythonfmu3"}[adapter])
    module = importlib.import_module(f"tmhp.integrations.{adapter}")
    declared: dict[str, dict[str, tuple[str, str | None, str | None]]] = {"parameter": {}, "input": {}, "output": {}}
    for variable in getattr(module, slave)(instance_name="page").to_xml().find("ModelVariables"):
        if variable.get("causality") == "independent":  # the time of FMI 3.0
            continue
        fmi2 = variable.tag == "ScalarVariable"
        kind = variable[0].tag if fmi2 else variable.tag
        start = (variable[0] if fmi2 else variable).get("start")
        if start is None and variable.find("Start") is not None:
            start = variable.find("Start").get("value")
        unit = (variable[0] if fmi2 else variable).get("unit")
        declared[variable.get("causality")][variable.get("name")] = (kind, start, unit)
    page = _raw("integrations/fmu.rst")
    assert (
        "the master can set seven parameters that stay fixed for the run. At each communication step it can update "
        "four inputs and read eight outputs."
    ) in flat(page)
    assert [len(variables) for variables in declared.values()] == [7, 4, 8]
    units = {"W": "W", "degC": "°C", "m3/s": "m³/s", "cm3": "cm³", "1": "1"}
    for causality, title in (("parameter", "Parameters"), ("input", "Inputs")):
        header, *rows = table(page, f".. list-table:: {title}").items()
        assert header[1] == [{"parameter": "Default", "input": "Start value"}[causality], "Meaning"]
        assert {name.strip("`") for name, _ in rows} == set(declared[causality])
        for name, (cell, _) in rows:
            kind, start, unit = declared[causality][name.strip("`")]
            if kind == "String":
                assert cell == (f"``{start}``" if start else "empty"), name
            else:
                figure, _, shown_unit = cell.strip("`").partition(" ")
                states(figure, float(start), name)
                assert shown_unit == ("" if unit == "1" else units[unit]), name
    _, *rows = table(page, ".. list-table:: Outputs").items()
    assert {name.strip("`") for name, _ in rows} == set(declared["output"])
    for name, (cell, _) in rows:
        kind, _, unit = declared["output"][name.strip("`")]
        assert cell == (kind if unit is None else units[unit]), name


def test_the_fmu_page_lists_what_each_version_can_do() -> None:
    """Co-Simulation only, no saved FMU state, scalars only: the flags and variables of the two model descriptions."""
    pytest.importorskip("pythonfmu")
    pytest.importorskip("pythonfmu3")
    from tmhp.integrations import fmu, fmu3

    section = _section("integrations/fmu.rst", "FMI 2.0 or FMI 3.0")
    assert (
        "Both are for Co-Simulation only. They give no state derivatives for Model Exchange, and an importer cannot "
        "save the FMU's state and roll back to it. The FMI 3.0 archive uses scalars only: no clocks, Scheduled "
        "Execution or arrays."
    ) in section
    for root, flag in (
        (fmu.TmhpAshpbSlave(instance_name="page").to_xml(), "canGetAndSetFMUstate"),
        (fmu3.TmhpAshpbFmi3Slave(instance_name="page").to_xml(), "canGetAndSetFMUState"),
    ):
        interfaces = {"ModelExchange", "CoSimulation", "ScheduledExecution"} & {child.tag for child in root}
        assert interfaces == {"CoSimulation"}
        assert root.find("CoSimulation").get(flag, "false") == "false"
        variables = root.find("ModelVariables")
        assert variables.find(".//Dimension") is None and variables.find("Clock") is None


def test_the_fmu_crash_figures_are_the_ones_measured() -> None:
    """The counts the runtime contract quotes are the ones the adapter and the host-tests page give."""
    contract = _section("integrations/fmu.rst", "Runtime contract")
    default, environment = sentence(
        contract,
        "{} of 1500 runs with the adapters' defaults, {} of 1500 with ``OPENBLAS_NUM_THREADS=1`` set in the environment",
    )
    adapter = flat((ADAPTERS / "fmu.py").read_text(encoding="utf-8"))
    assert (
        f"{default} of 1500 with this default and {environment} of 1500 with the variable set in the environment"
        in (adapter)
    )
    record = _page("contributing/host-tests.rst")  # the OMSimulator job's account of its runs
    assert f"With that default {default} of 1500 runs aborted" in record
    assert f"with the variable set in the environment instead, {environment} of 1500" in record
    fmpy = sentence(contract, "in FMPy, {} of about {} CI jobs of four runs each")
    assert sentence(record, "as under OMSimulator (see :ref:`compat-omsimulator`): {} of about {} CI jobs") == fmpy


def test_the_blas_thread_default_reaches_the_programs_the_host_starts() -> None:
    """Run as the FMU's script, the setting is in the process environment, so a program started later has it."""
    pytest.importorskip("pythonfmu")
    package = Path(importlib.util.find_spec("tmhp").submodule_search_locations[0])
    code = (
        "import importlib.util, subprocess, sys\n"
        "assert 'numpy' not in sys.modules\n"
        f"spec = importlib.util.spec_from_file_location('fmu', {str(package / 'integrations' / 'fmu.py')!r})\n"
        "spec.loader.exec_module(importlib.util.module_from_spec(spec))\n"
        "child = 'import os; print(os.environ.get(\"OPENBLAS_NUM_THREADS\"))'\n"
        "print(subprocess.run([sys.executable, '-c', child], capture_output=True, text=True).stdout.strip())\n"
    )
    env = {key: value for key, value in __import__("os").environ.items() if key != "OPENBLAS_NUM_THREADS"}
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True).stdout
    assert out.strip() == "1"
    contract = _section("integrations/fmu.rst", "Runtime contract")
    assert "The setting then holds for the whole host process and the programs it starts afterwards" in contract
