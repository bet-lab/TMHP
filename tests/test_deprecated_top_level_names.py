"""``tmhp.<name>`` for a name of a support module: still answered, with a ``DeprecationWarning`` (#302).

The public names are ``tmhp.__all__`` and the module paths. ``tests/data/deprecated_top_level_names.txt`` fixes
the 196 names that eleven ``import *`` lines had put at the top level, with the module that defines each.
"""

from __future__ import annotations

import importlib
import re
import subprocess
import sys
import types
import warnings
from pathlib import Path

import pytest

import tmhp
from tmhp._deprecated_names import DEPRECATED_NAMES

ROOT = Path(__file__).resolve().parents[1]
_LISTED = (ROOT / "tests" / "data" / "deprecated_top_level_names.txt").read_text(encoding="utf-8").splitlines()
OLD_NAMES = dict(line.split() for line in _LISTED)


def test_the_list_of_old_names_is_closed():
    assert len(OLD_NAMES) == 196
    assert DEPRECATED_NAMES == OLD_NAMES
    assert not set(OLD_NAMES) & set(tmhp.__all__)


@pytest.mark.parametrize("name", OLD_NAMES)
def test_an_old_name_warns_and_is_the_object_of_its_module(name):
    module = OLD_NAMES[name]
    with pytest.warns(DeprecationWarning) as caught:
        value = getattr(tmhp, name)
    assert value is getattr(importlib.import_module(f"tmhp.{module}"), name)
    assert len(caught) == 1
    assert f"use tmhp.{module}.{name} instead" in str(caught[0].message)
    assert caught[0].filename == __file__  # the caller's line, not the package's


def test_from_import_of_an_old_name_warns_at_the_importing_line():
    code = "from tmhp import K2C\nfrom tmhp.calc_util import K2C as own\nassert K2C is own\n"
    done = subprocess.run([sys.executable, "-W", "default", "-c", code], capture_output=True, text=True, check=True)
    assert done.stderr.count("<string>:1: DeprecationWarning: tmhp.K2C is deprecated at the top level") == 1


def test_the_public_names_do_not_warn():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for name in dir(tmhp):
            getattr(tmhp, name)
        namespace: dict[str, object] = {}
        exec("from tmhp import *", namespace)  # noqa: S102 - what the statement itself brings in
    namespace.pop("__builtins__")
    assert set(namespace) == set(tmhp.__all__)


def test_dir_lists_the_public_names_only():
    listed = {name for name in dir(tmhp) if not name.startswith("_")}
    modules = {name for name in listed if isinstance(getattr(tmhp, name), types.ModuleType)}
    assert listed == set(tmhp.__all__) | modules
    assert all(getattr(tmhp, name).__name__ == f"tmhp.{name}" for name in modules)
    # The eleven modules the package star-imported stay reachable after ``import tmhp`` alone.
    code = (
        "import tmhp\n"
        "for name in ('calc_util constants dhw dynamic_context enex_functions heat_transfer refrigerant subsystems '\n"
        "             'thermodynamics visualization weather').split():\n"
        "    assert getattr(tmhp, name).__name__ == 'tmhp.' + name and name in dir(tmhp)\n"
    )
    subprocess.run([sys.executable, "-W", "error", "-c", code], check=True)


def test_an_unknown_name_is_an_attribute_error():
    with pytest.raises(AttributeError, match="module 'tmhp' has no attribute 'no_such_name'"):
        _ = tmhp.no_such_name
    with pytest.raises(ImportError):
        exec("from tmhp import no_such_name")  # noqa: S102


def test_a_type_checker_sees_the_old_names_and_still_refuses_a_misspelt_one(tmp_path):
    """The package is ``py.typed``: ``tmhp.K2C`` keeps its type, and the ``__getattr__`` does not hide a typo."""
    user = tmp_path / "user.py"
    user.write_text("import tmhp\n\ntmhp.K2C(273.15)\ntmhp.AirSorceHeatPump\n", encoding="utf-8")
    command = [sys.executable, "-m", "mypy", "--follow-imports=silent", f"--cache-dir={tmp_path / 'cache'}", str(user)]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    errors = [line for line in done.stdout.splitlines() if ": error: " in line]
    assert len(errors) == 1 and 'user.py:4: error: Module has no attribute "AirSorceHeatPump"' in errors[0], done.stdout


_FROM_IMPORT = re.compile(r"^\s*(?:>>> )?from tmhp import (?:\(([^)]*)\)|([^\n(]+))", re.MULTILINE)
_ATTRIBUTE = re.compile(r"(?<![\w./-])tmhp\.([A-Za-z]\w*)\b")


def _old_names_used(text: str) -> set[str]:
    imported = " ".join(a or b.split("#")[0] for a, b in _FROM_IMPORT.findall(text))
    names = {part.split(" as ")[0].strip() for part in re.split(r"[,\n]", imported)}
    return (names | set(_ATTRIBUTE.findall(text))) & set(OLD_NAMES)


def test_the_repository_does_not_use_the_old_names():
    """Sources, scripts, studies and documentation name the module paths; only the text about #302 does not."""
    assert _old_names_used(
        "from tmhp import (\n    AirSourceHeatPump,\n    K2C as k,\n)\nx = tmhp.c_w\ny = tmhp.rho_w.real"
    ) == {
        "K2C",
        "c_w",
        "rho_w",
    }
    files = [ROOT / "README.md"]
    for folder in ("src", "tests", "scripts", "validation", "docs"):
        files += [
            path
            for path in (ROOT / folder).rglob("*")
            if path.suffix in {".py", ".rst", ".md", ".ipynb"} and not {"_build", "build"} & set(path.parts)
        ]
    about_302 = {Path(__file__), ROOT / "src/tmhp/_deprecated_names.py", ROOT / "docs/source/api/index.rst"}
    used = {
        str(path.relative_to(ROOT)): found
        for path in files
        if path not in about_302 and (found := _old_names_used(path.read_text(encoding="utf-8", errors="replace")))
    }
    assert len(files) > 300
    assert used == {}
