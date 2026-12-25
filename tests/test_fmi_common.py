"""Unit tests for FMI adapter boundary helpers."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement

import pytest

from tmhp.integrations import _fmi_common
from tmhp.integrations._fmi_common import (
    apply_fmi2_real_units,
    ensure_unit_definitions,
    failure_reason,
    finite,
    is_finite,
    keep_uarray_error_type_alive,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, 0.0),
        (float("nan"), 0.0),
        (float("inf"), 0.0),
        (float("-inf"), 0.0),
        (2.5, 2.5),
    ],
)
def test_fmi_numeric_boundary_outputs_are_finite(raw: float | None, expected: float) -> None:
    assert finite(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, "none"),
        ("cycle_invalid", "cycle_invalid"),
        (42, "42"),
    ],
)
def test_fmi_failure_reason_is_normalized(raw: object, expected: str) -> None:
    assert failure_reason(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (1.0, True),
        ("2.5", True),
        (float("nan"), False),
        (float("inf"), False),
        ("not-a-number", False),
        (None, False),
    ],
)
def test_fmi_importer_scalar_validation(raw: object, expected: bool) -> None:
    assert is_finite(raw) is expected


def test_ensure_unit_definitions_inserts_once_after_interface_element() -> None:
    root = Element("fmiModelDescription")
    SubElement(root, "CoSimulation")
    SubElement(root, "ModelVariables")

    ensure_unit_definitions(
        root,
        (("W", {"kg": "1", "m": "2", "s": "-3"}),),
        insertion_after={"CoSimulation"},
    )
    ensure_unit_definitions(
        root,
        (("degC", {"K": "1", "offset": "273.15"}),),
        insertion_after={"CoSimulation"},
    )

    assert [child.tag for child in root] == ["CoSimulation", "UnitDefinitions", "ModelVariables"]
    units = root.findall("./UnitDefinitions/Unit")
    assert len(units) == 1
    assert units[0].attrib["name"] == "W"
    assert units[0].find("BaseUnit").attrib == {"kg": "1", "m": "2", "s": "-3"}


def test_apply_fmi2_real_units_updates_known_real_variables_only() -> None:
    root = Element("fmiModelDescription")
    variables = SubElement(root, "ModelVariables")
    known = SubElement(variables, "ScalarVariable", attrib={"name": "T0"})
    known_real = SubElement(known, "Real")
    unknown = SubElement(variables, "ScalarVariable", attrib={"name": "not_unitized"})
    unknown_real = SubElement(unknown, "Real")
    boolean = SubElement(variables, "ScalarVariable", attrib={"name": "converged"})
    SubElement(boolean, "Boolean")

    apply_fmi2_real_units(root, {"T0": "degC", "converged": "1"})

    assert known_real.attrib["unit"] == "degC"
    assert "unit" not in unknown_real.attrib


def _run(code: str, env: dict[str, str] | None = None) -> str:
    """Run ``code`` in a fresh interpreter and return its stdout; raises if it exits non-zero."""
    return subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True, env=env).stdout


_NEEDS_PYTHONFMU = pytest.mark.skipif(importlib.util.find_spec("pythonfmu") is None, reason="pythonfmu not installed")
_NEEDS_PYTHONFMU3 = pytest.mark.skipif(
    importlib.util.find_spec("pythonfmu3") is None, reason="pythonfmu3 not installed"
)


@pytest.mark.parametrize(
    ("modules", "blocked"),
    [
        pytest.param(("tmhp.integrations.fmu",), "pythonfmu3", marks=_NEEDS_PYTHONFMU, id="fmu"),
        pytest.param(("tmhp.integrations.fmu3",), "pythonfmu", marks=_NEEDS_PYTHONFMU3, id="fmu3"),
        pytest.param(
            ("tmhp.integrations.fmu", "tmhp.integrations.fmu3"),
            None,
            marks=[_NEEDS_PYTHONFMU, _NEEDS_PYTHONFMU3],
            id="both",
        ),
    ],
)
def test_fmu_adapters_hold_one_more_reference_to_the_uarray_error_type(modules, blocked):
    """Importing the FMU adapters adds exactly one reference to scipy _uarray's exception type (#315).

    PythonFMU finalizes the embedded Python from an exit handler, and there scipy's ``_uarray`` frees that type
    while a dictionary still refers to it; the reference that is never released keeps it alive. ``tmhp.integrations``
    imports every adapter whose extra is installed, so the other adapter's extra is blocked when one is checked alone.
    """
    block = f"sys.modules[{blocked!r}] = None\n" if blocked else ""
    imports = "".join(f"import {name}\n" for name in modules)
    out = _run(
        "import sys, tmhp\n"
        f"{block}"
        "from scipy._lib._uarray import _uarray\n"
        "before = sys.getrefcount(_uarray.BackendNotImplementedError)\n"
        f"{imports}"
        "print(sys.getrefcount(_uarray.BackendNotImplementedError) - before)\n"
        "print(sorted(m for m in ('tmhp.integrations.fmu', 'tmhp.integrations.fmu3') if m in sys.modules))"
    )
    count, loaded = out.splitlines()
    assert count == "1"
    assert loaded == repr(sorted(modules))


def test_keep_uarray_error_type_alive_does_nothing_without_the_private_module(monkeypatch):
    """``scipy._lib._uarray`` is private: when it cannot be imported the workaround is skipped, not an error."""
    monkeypatch.setattr(_fmi_common, "_uarray_error_type_held", False)
    monkeypatch.setitem(sys.modules, "scipy._lib._uarray._uarray", None)
    assert keep_uarray_error_type_alive() is False
    assert _fmi_common._uarray_error_type_held is False


_FMU_SCRIPTS = [
    pytest.param("fmu", marks=_NEEDS_PYTHONFMU),
    pytest.param("fmu3", marks=_NEEDS_PYTHONFMU3),
]

# PythonFMU imports the FMU's script as a top-level module named after the file, before anything has loaded numpy.
_RUN_AS_FMU_SCRIPT = """
import importlib.util, os, pathlib, sys
package = pathlib.Path(importlib.util.find_spec("tmhp").submodule_search_locations[0])
assert "numpy" not in sys.modules
spec = importlib.util.spec_from_file_location("{name}", package / "integrations" / "{name}.py")
spec.loader.exec_module(importlib.util.module_from_spec(spec))
print(os.environ.get("OPENBLAS_NUM_THREADS"))
"""


def _env_without_blas_threads(**extra: str) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key != "OPENBLAS_NUM_THREADS"}
    env.update(extra)
    return env


@pytest.mark.parametrize("name", _FMU_SCRIPTS)
def test_fmu_script_asks_openblas_for_one_thread_before_numpy_loads(name):
    """Run as the FMU's script, the adapter sets OPENBLAS_NUM_THREADS=1 before numpy starts OpenBLAS (#315).

    With OpenBLAS worker threads, about one OMSimulator run in 220 aborted at exit while OpenBLAS joined them.
    """
    assert _run(_RUN_AS_FMU_SCRIPT.format(name=name), env=_env_without_blas_threads()).strip() == "1"


@pytest.mark.parametrize("name", _FMU_SCRIPTS)
def test_fmu_script_keeps_the_thread_count_the_environment_sets(name):
    """A thread count the host's environment already sets wins over the FMU script's default."""
    out = _run(_RUN_AS_FMU_SCRIPT.format(name=name), env=_env_without_blas_threads(OPENBLAS_NUM_THREADS="3"))
    assert out.strip() == "3"


@pytest.mark.parametrize("name", _FMU_SCRIPTS)
def test_importing_the_fmu_module_leaves_openblas_threads_alone(name):
    """An ordinary import comes after ``tmhp`` has loaded numpy, so it does not touch the environment."""
    out = _run(
        f"import os, tmhp.integrations.{name}\nprint(os.environ.get('OPENBLAS_NUM_THREADS'))",
        env=_env_without_blas_threads(),
    )
    assert out.strip() == "None"


@pytest.mark.skipif(not os.path.isdir("/proc/self/task"), reason="counts threads through /proc")
@pytest.mark.parametrize("name", _FMU_SCRIPTS)
def test_fmu_script_leaves_the_process_with_one_thread(name):
    """With the default in place, loading numpy and scipy through the FMU's script starts no OpenBLAS threads."""
    code = _RUN_AS_FMU_SCRIPT.format(name=name) + "print(len(os.listdir('/proc/self/task')))\n"
    assert _run(code, env=_env_without_blas_threads()).split() == ["1", "1"]


# Another package carries its own copy of TMHP, and the tmhp installed beside it is another release (#351).
_IMPORT_VENDORED = """
import importlib, sys, types
decoy = types.ModuleType("tmhp")  # a tmhp without anything the adapters need
decoy.AirSourceHeatPumpBoiler = object
sys.modules["tmhp"] = decoy
adapter = importlib.import_module("vendor_{name}.tmhp.integrations.{name}")
own = importlib.import_module("vendor_{name}.tmhp")
assert adapter.AirSourceHeatPumpBoiler is own.AirSourceHeatPumpBoiler
assert adapter._fmi_common.__name__ == "vendor_{name}.tmhp.integrations._fmi_common"
kwargs = adapter._fmi_common.preset_kwargs(
    "validated_rule_set", ref="R32", hp_capacity=9000.0, V_cmp_disp_cc=42.0, dV_fan_a_rated=1.0
)
assert kwargs
assert type(own.AirSourceHeatPumpBoiler()).__module__.startswith("vendor_{name}.")  # with the copy's data files
print(sorted(m for m in sys.modules if m.startswith("tmhp")))
"""


@pytest.mark.parametrize("name", [*_FMU_SCRIPTS, "energyplus_plugin"])
def test_adapter_in_a_copy_of_the_package_uses_that_copy(name, tmp_path):
    """An adapter of a TMHP carried inside another package takes that copy's classes, not the installed tmhp's."""
    source = Path(_fmi_common.__file__).parents[1]
    vendor = tmp_path / f"vendor_{name}"
    vendor.mkdir()
    (vendor / "__init__.py").touch()
    shutil.copytree(source, vendor / "tmhp", ignore=shutil.ignore_patterns("__pycache__"))
    out = _run(_IMPORT_VENDORED.format(name=name), env={**os.environ, "PYTHONPATH": str(tmp_path)})
    assert out.strip() == "['tmhp']"
