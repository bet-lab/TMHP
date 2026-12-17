"""What every host driver needs: the FMU of one FMI version, and a process environment that loads Python.

PythonFMU and PythonFMU3 FMUs are not self-contained: their export library embeds the CPython that runs
``tmhp``. On Linux the library does not list libpython among its dependencies, so a host process that has
no Python loaded must preload it (``LD_PRELOAD``); on Windows it links ``python3.dll``, which the importer
must be able to find. ``PYTHONPATH`` then points the embedded interpreter at this checkout and the
environment's packages. These recipes come from the spike runs recorded in the protocol page.
"""

from __future__ import annotations

import hashlib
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


def fmu_fingerprint(fmi: Fmi) -> str:
    """What an archive of ``fmi`` is built from: the ``tmhp`` sources, the builder's version, the platform.

    The builder imports the adapter script, and through it ``tmhp``, to write ``modelDescription.xml``;
    so every Python file under ``src/tmhp`` counts, not only the script the archive wraps.
    """
    from importlib.metadata import version

    builder = {"fmi2": "pythonfmu", "fmi3": "pythonfmu3"}[fmi]
    package = REPO_ROOT / "src" / "tmhp"
    digest = hashlib.sha256()
    for source in sorted([*package.rglob("*.py"), REPO_ROOT / FMU_SCRIPTS[fmi]]):
        name = source.relative_to(REPO_ROOT).as_posix() if source.is_relative_to(REPO_ROOT) else str(source)
        digest.update(name.encode() + b"\0" + source.read_bytes() + b"\0")
    parts = [digest.hexdigest(), f"{builder}=={version(builder)}", sysconfig.get_platform()]
    return " ".join(parts)


def _build(fmi: Fmi, dest: Path) -> Path:
    from ..._fmu_build import build_fmu

    if fmi == "fmi2":
        from pythonfmu.builder import FmuBuilder
    else:
        from pythonfmu3.builder import FmuBuilder  # type: ignore[no-redef]
    return build_fmu(FmuBuilder, str(REPO_ROOT / FMU_SCRIPTS[fmi]), dest)


def build_fmu_for(fmi: Fmi, dest: Path) -> Path:
    """The FMU of the requested FMI version from this checkout, built into ``dest``.

    An archive already in ``dest`` is reused only when the fingerprint written beside it at build time
    (``<archive>.fingerprint``) equals :func:`fmu_fingerprint` now, so the scenarios of one job share one
    build and a changed adapter is never judged by an older archive.
    """
    dest.mkdir(parents=True, exist_ok=True)
    fingerprint = fmu_fingerprint(fmi)
    existing = dest / FMU_NAMES[fmi]
    stamp = existing.with_name(existing.name + ".fingerprint")
    if existing.is_file() and stamp.is_file() and stamp.read_text(encoding="utf-8") == fingerprint:
        return existing
    stamp.unlink(missing_ok=True)
    existing.unlink(missing_ok=True)
    archive = _build(fmi, dest)
    stamp.write_text(fingerprint, encoding="utf-8")
    return archive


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


def number_text(value: float | str) -> str:
    """Integral floats without a trailing ``.0`` (``900``), others as their shortest repr, text as is."""
    if isinstance(value, str):
        return value
    return str(int(value)) if float(value).is_integer() else repr(float(value))


def os_tag() -> str:
    """``linux``, ``windows`` or ``darwin`` for receipt and file names."""
    return {"win32": "windows"}.get(sys.platform, sys.platform.rstrip("0123456789"))
