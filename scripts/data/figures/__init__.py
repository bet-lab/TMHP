"""What the library computes for the charts and diagrams of the documentation.

One module here is one figure: ``build()`` returns the payload, and the module's name with hyphens is the file
in ``docs/source/_static/data/figures/``. ``PAGES`` names the documents whose code the figure runs, so that the
chart on a page shows the run the page prints, and ``INPUTS`` the files outside the library it reads, such as a
result of ``validation/``. Modules whose name starts with an underscore are shared by them.

A file carries a digest of the figure's own sources: its module, the shared ones, its inputs and the code of the
pages it runs. When only the library changed, a file is written again if a number moved by more than the last digit
it is printed with, so that a change of the library touches the figures it changes and no others. An integer is a
count or a position, which has to be the same: write a value rounded to whole units as a float, ``round(watts, 0)``.

``RECORD`` remembers what each file was last held against, the library included. A figure whose record still matches
is left alone: a build after an edit to the text costs nothing, and a build after a change of the library never shows
the old numbers. The record belongs to one checkout and is not tracked.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import time
from decimal import Decimal
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any

from scripts.data._common import DATA_DIR, REPO_ROOT, page_code, write_json

_HERE = Path(__file__).parent
#: What each file of this checkout was last held against.
RECORD = REPO_ROOT / "docs" / "build" / "figures.json"


def figure_names() -> list[str]:
    """The figures, by the name of their data file."""
    return [path.stem.replace("_", "-") for path in sorted(_HERE.glob("[!_]*.py"))]


def _module(name: str) -> ModuleType:
    return importlib.import_module(f"scripts.data.figures.{name.replace('-', '_')}")


def _digest(paths: list[Path]) -> bytes:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.relative_to(REPO_ROOT).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.digest()


@cache
def _library() -> bytes:
    """Digest of the library and the locked dependencies."""
    library = REPO_ROOT / "src" / "tmhp"
    return _digest([*sorted(library.rglob("*.py")), *sorted((library / "data").glob("*.json")), REPO_ROOT / "uv.lock"])


@cache
def _shared() -> bytes:
    """Digest of the modules that every figure uses."""
    return _digest([*sorted(_HERE.glob("_[!_]*.py")), _HERE.parent / "_common.py"])


def own_digest(name: str) -> str:
    """Digest of the sources of ``name`` outside the library: the file carries it."""
    module = _module(name)
    digest = hashlib.sha256(_shared())
    digest.update((_HERE / f"{name.replace('-', '_')}.py").read_bytes())
    for page in getattr(module, "PAGES", ()):
        digest.update("\0".join([page, *page_code(page)]).encode())
    for path in getattr(module, "INPUTS", ()):
        digest.update(path.encode() + (REPO_ROOT / path).read_bytes())
    return digest.hexdigest()[:16]


def _path(name: str) -> Path:
    return DATA_DIR / "figures" / f"{name}.json"


def _state(name: str) -> str | None:
    """Digest of the file of ``name`` and of everything it is computed from; None where there is no file."""
    try:
        written = _path(name).read_bytes()
    except OSError:
        return None
    return hashlib.sha256(_library() + own_digest(name).encode() + written).hexdigest()[:16]


def _recorded() -> dict[str, str]:
    try:
        loaded = json.loads(RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def is_current(name: str) -> bool:
    """Whether the file of ``name`` was held against what is in the tree now."""
    state = _state(name)
    return state is not None and _recorded().get(name) == state


def record(name: str) -> None:
    """Remember that the file of ``name`` holds what the tree gives now. One process at a time."""
    known = set(figure_names())
    states = {figure: state for figure, state in _recorded().items() if figure in known} | {name: _state(name)}
    RECORD.parent.mkdir(parents=True, exist_ok=True)
    part = RECORD.with_suffix(".tmp")
    part.write_text(json.dumps(states, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    part.replace(RECORD)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _decimals(value: float) -> int:
    """The decimals a number is printed with: 2 for 2.95, 0 for 50.0."""
    exponent = Decimal(repr(value)).normalize().as_tuple().exponent
    return max(0, -exponent) if isinstance(exponent, int) else 0


def agree(old: Any, new: Any, decimals: int = 0) -> bool:
    """Whether two payloads hold the same: integers exactly, other numbers to within one unit of their last digit.

    The numbers of a series share the digits of the longest: 50.0 beside 51.42 has two.
    """
    if isinstance(old, dict) and isinstance(new, dict):
        return list(old) == list(new) and all(agree(old[key], new[key]) for key in old)
    if isinstance(old, list) and isinstance(new, list):
        if len(old) != len(new):
            return False
        filled = [value for value in (*old, *new) if value is not None]
        digits = max(map(_decimals, filled), default=0) if all(map(_is_number, filled)) else 0
        return all(agree(before, after, digits) for before, after in zip(old, new, strict=True))
    if _is_count(old) and _is_count(new):
        return bool(old == new)
    if _is_number(old) and _is_number(new):
        step = 10.0 ** -max(decimals, _decimals(old), _decimals(new))
        return abs(old - new) <= 1.5 * step or math.isclose(old, new, rel_tol=1e-9)
    return bool(old == new)


def write(name: str) -> str:
    """Compute one figure and write its file, unless the file holds the same already."""
    start = time.perf_counter()
    payload = {"inputs": own_digest(name), **_module(name).build()}
    try:
        before = json.loads(_path(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        before = None
    # JSON has neither tuples nor numbers for keys: compare what a reader of the file gets.
    after = json.loads(json.dumps(payload))
    kept = before is not None and before.get("inputs") == after["inputs"] and agree(before, after)
    if not kept:
        write_json(f"figures/{name}.json", payload, compact=True)
    return f"{name}: {'the same' if kept else 'written'}, {time.perf_counter() - start:.1f} s"
