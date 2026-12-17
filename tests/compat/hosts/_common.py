"""What every host driver needs: the FMU of one FMI version, and a process environment that loads Python.

PythonFMU and PythonFMU3 FMUs are not self-contained: their export library embeds the CPython that runs
``tmhp``. On Linux the library does not list libpython among its dependencies, so a host process that has
no Python loaded must preload it (``LD_PRELOAD``); on Windows it links ``python3.dll``, which the importer
must be able to find. ``PYTHONPATH`` then points the embedded interpreter at this checkout and the
environment's packages. These recipes come from the spike runs recorded in the protocol page.
"""

from __future__ import annotations

import os
import shutil
import sys
import sysconfig
from collections.abc import Mapping
from pathlib import Path

from ..scenarios import Fmi

REPO_ROOT = Path(__file__).resolve().parents[3]
FMU_SCRIPTS = {"fmi2": "src/tmhp/integrations/fmu.py", "fmi3": "src/tmhp/integrations/fmu3.py"}
FMU_NAMES = {"fmi2": "TmhpAshpbSlave.fmu", "fmi3": "TmhpAshpbFmi3Slave.fmu"}


def build_fmu_for(fmi: Fmi, dest: Path) -> Path:
    """Build (or reuse, if already in ``dest``) the FMU of the requested FMI version from this checkout."""
    existing = dest / FMU_NAMES[fmi]
    if existing.is_file():
        return existing
    dest.mkdir(parents=True, exist_ok=True)
    from ..._fmu_build import build_fmu

    if fmi == "fmi2":
        from pythonfmu.builder import FmuBuilder
    else:
        from pythonfmu3.builder import FmuBuilder  # type: ignore[no-redef]
    return build_fmu(FmuBuilder, str(REPO_ROOT / FMU_SCRIPTS[fmi]), dest)


def libpython() -> Path | None:
    """The shared libpython of this interpreter's installation, or ``None`` if it has none (static build)."""
    names = [sysconfig.get_config_var(key) for key in ("INSTSONAME", "LDLIBRARY")]
    base = Path(sys.base_prefix)
    dirs = [
        sysconfig.get_config_var("LIBDIR"),
        base / "lib",
        base / "lib" / (sysconfig.get_config_var("MULTIARCH") or ""),
    ]
    for folder in dirs:
        for name in names:
            if folder and name and ".so" in name and (Path(folder) / name).is_file():
                return Path(folder) / name
    return None


def python_dlls() -> list[Path]:
    """``python3.dll`` and ``python3X.dll`` of this interpreter's installation (Windows)."""
    return sorted(Path(sys.base_prefix).glob("python3*.dll"))


def place_python_dlls(folder: Path) -> list[Path]:
    """Copy the Python DLLs next to a host executable, where Windows looks for an FMU's dependencies."""
    placed = []
    for dll in python_dlls():
        target = folder / dll.name
        if not target.exists():
            shutil.copy2(dll, target)
        placed.append(target)
    return placed


def python_env(base: Mapping[str, str]) -> dict[str, str]:
    """``base`` plus ``PYTHONPATH`` (this checkout and the environment's packages) and, on Linux, ``LD_PRELOAD``."""
    env = dict(base)
    paths = [str(REPO_ROOT / "src"), sysconfig.get_paths()["purelib"]]
    if env.get("PYTHONPATH"):
        paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(paths)
    if sys.platform.startswith("linux"):
        lib = libpython()
        if lib is None:
            raise RuntimeError(f"{sys.executable} has no shared libpython; the FMU's export library cannot load")
        env["LD_PRELOAD"] = " ".join(filter(None, [str(lib), env.get("LD_PRELOAD", "")]))
    return env


def os_tag() -> str:
    """``linux``, ``windows`` or ``darwin`` for receipt and file names."""
    return {"win32": "windows"}.get(sys.platform, sys.platform.rstrip("0123456789"))
