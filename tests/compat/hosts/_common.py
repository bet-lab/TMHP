"""What every host driver needs: the FMU of one FMI version, and a process environment that loads Python.

PythonFMU and PythonFMU3 FMUs are not self-contained: their export library embeds the CPython that runs
``tmhp``. On Linux the library does not list libpython among its dependencies, so a host process that has
no Python loaded must preload it (``LD_PRELOAD``); on Windows it links ``python3.dll``, which the importer
must be able to find. ``PYTHONPATH`` then points the embedded interpreter at this checkout and the
environment's packages. These recipes come from the spike runs recorded in the protocol page.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import sysconfig
from collections.abc import Mapping, Sequence
from pathlib import Path

from ..compare import TIME_TOL
from ..receipt import build_receipt, default_run
from ..scenarios import Fmi, Scenario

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


def call_argument(arguments: str, name: str) -> str | None:
    """The text of argument ``name`` in a logged FMI call's argument list, or ``None`` if it is not there."""
    match = re.search(rf"(?:^|, ){name}=([^,]*)", arguments)
    return None if match is None else match.group(1).strip()


def _number(text: str | None) -> float | None:
    """``text`` as a finite number, or ``None`` (``nan`` and ``inf`` included: no time compares with them)."""
    try:
        value = None if text is None else float(text)
    except ValueError:
        return None
    return value if value is not None and math.isfinite(value) else None


def refused_run_ok(
    scenario: Scenario, steps: Sequence[tuple[str | None, str | None]], *, accepted: str, refused: str
) -> bool:
    """Whether a run's DoStep calls are exactly the scenario's run up to its refusal.

    ``steps`` holds ``(arguments, status)`` of every DoStep call in the importer's log, in order, with
    ``(None, None)`` for a DoStep line that did not parse. True when there is one step at each communication
    point ``0, step_s, …`` before ``reject_at_s``, each of ``step_s`` and answered ``accepted``, then one step
    at ``reject_at_s`` answered ``refused``, and nothing after it.
    """
    if scenario.reject_at_s is None:
        return False
    count = round(scenario.reject_at_s / scenario.step_s)
    if len(steps) != count + 1:
        return False
    for k, (arguments, status) in enumerate(steps):
        if arguments is None:
            return False
        point = _number(call_argument(arguments, "currentCommunicationPoint"))
        size = _number(call_argument(arguments, "communicationStepSize"))
        if point is None or abs(point - k * scenario.step_s) > TIME_TOL:
            return False
        if size is None or abs(size - scenario.step_s) > TIME_TOL:
            return False
        if status != (refused if k == count else accepted):
            return False
    return abs(count * scenario.step_s - scenario.reject_at_s) <= TIME_TOL


#: How long a host may take to answer ``--version`` before it counts as not started [s].
VERSION_TIMEOUT_S = 120
#: How much of a log a blocked receipt quotes, at most [characters].
EXCERPT_CHARS = 1500
#: The levels a host that never ran leaves blocked: an FMU run, and the coupled Buildings run.
BLOCKED_FMU_LEVELS = ("L0", "L1", "L2", "L3")
BLOCKED_COUPLED_LEVELS = ("L0", "L1", "L2", "L4")


def log_excerpt(text: str, limit: int = EXCERPT_CHARS) -> str:
    """The end of ``text``, at most ``limit`` characters and starting at a line where it is cut; ``(no output)``."""
    text = text.strip()
    if not text:
        return "(no output)"
    if len(text) <= limit:
        return text
    tail = text[-limit:]
    newline = tail.find("\n")
    return "[...]\n" + (tail[newline + 1 :] if 0 <= newline < len(tail) - 1 else tail)


#: What asking a host for its version can give: its answer, the error that kept it from starting, or a hang.
Probe = subprocess.CompletedProcess[str] | OSError | subprocess.TimeoutExpired


def _text(output: str | bytes | None) -> str:
    return output.decode("utf-8", errors="replace") if isinstance(output, bytes) else output or ""


def did_not_start(name: str, probe: Probe) -> str:
    """Why the host ``name`` counts as not started: the error that kept it from starting, or what ``--version`` gave."""
    if isinstance(probe, OSError):
        return f"{name} did not start: {probe}"
    output = log_excerpt(f"{_text(probe.stdout)}\n{_text(probe.stderr)}")
    if isinstance(probe, subprocess.TimeoutExpired):
        return f"{name} did not start: --version did not answer within {probe.timeout:g} s; it printed:\n{output}"
    return f"{name} did not start: --version gave exit code {probe.returncode} and no version; it printed:\n{output}"


def with_setup_logs(reason: str, logs: Sequence[Path]) -> str:
    """``reason`` followed by the end of each log of the steps that installed the host (missing logs said so)."""
    parts = [reason]
    for log in logs:
        try:
            text = log.read_text(encoding="utf-8", errors="replace")
        except OSError as error:
            parts.append(f"setup log {log.name}: unreadable ({error})")
            continue
        parts.append(f"setup log {log.name} ends:\n{log_excerpt(text)}")
    return "\n".join(parts)


def write_blocked_receipt(
    receipt: Path,
    *,
    host: Mapping[str, str],
    path: str,
    scenario: Scenario,
    fmi: Fmi,
    reason: str,
    levels: Sequence[str] = BLOCKED_FMU_LEVELS,
    artifact: Path | None = None,
) -> None:
    """The receipt of a run the host could not do (spec §6): ``levels`` blocked, the others ``n/a``, the reason kept."""
    record = build_receipt(
        host=host,
        path=path,
        scenario=scenario.id,
        levels=dict.fromkeys(levels, "blocked"),
        run=default_run(),
        artifact=artifact,
        fmi_version={"fmi2": "2.0", "fmi3": "3.0"}[fmi],
        blocked_reason=reason,
    )
    receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt.write_text(json.dumps(record, indent=2) + "\n")
