"""What the library computes for the charts and diagrams of the documentation.

One module here is one figure: ``build()`` returns the payload, and the module's name with hyphens is the file
in ``docs/source/_static/data/figures/``. ``PAGES`` names the documents whose code the figure runs, so that the
chart on a page shows the run the page prints, and ``INPUTS`` the files outside the library it reads, such as a
result of ``validation/``. Modules whose name starts with an underscore are shared by them.

A file records a digest of what it was computed from: the library, the locked dependencies, the figure's own
module, its inputs, and the code of the pages it runs. A figure whose digest still matches is left alone, so a build after
an edit to the text costs nothing, and a build after a change of the library never shows the old numbers.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import time
from functools import cache
from pathlib import Path
from types import ModuleType

from scripts.data._common import DATA_DIR, REPO_ROOT, page_code, write_json

_HERE = Path(__file__).parent


def figure_names() -> list[str]:
    """The figures, by the name of their data file."""
    return [path.stem.replace("_", "-") for path in sorted(_HERE.glob("[!_]*.py"))]


def _module(name: str) -> ModuleType:
    return importlib.import_module(f"scripts.data.figures.{name.replace('-', '_')}")


@cache
def _shared_inputs() -> bytes:
    """Digest of what every figure depends on."""
    library = REPO_ROOT / "src" / "tmhp"
    sources = [
        *sorted(library.rglob("*.py")),
        *sorted((library / "data").glob("*.json")),
        *sorted(_HERE.glob("_[!_]*.py")),
        _HERE.parent / "_common.py",
        REPO_ROOT / "uv.lock",
    ]
    digest = hashlib.sha256()
    for path in sources:
        digest.update(path.relative_to(REPO_ROOT).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.digest()


def inputs_digest(name: str) -> str:
    """Digest of everything ``name`` is computed from."""
    module = _module(name)
    digest = hashlib.sha256(_shared_inputs())
    digest.update((_HERE / f"{name.replace('-', '_')}.py").read_bytes())
    for page in getattr(module, "PAGES", ()):
        digest.update("\0".join([page, *page_code(page)]).encode())
    for path in getattr(module, "INPUTS", ()):
        digest.update(path.encode() + (REPO_ROOT / path).read_bytes())
    return digest.hexdigest()[:16]


def is_current(name: str) -> bool:
    """Whether the file of ``name`` was computed from what is in the tree now."""
    try:
        written = json.loads((DATA_DIR / "figures" / f"{name}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(written.get("inputs") == inputs_digest(name))


def write(name: str) -> str:
    """Compute one figure and write its file."""
    start = time.perf_counter()
    payload = {"inputs": inputs_digest(name), **_module(name).build()}
    path = write_json(f"figures/{name}.json", payload, compact=True)
    return f"{name}: {path.stat().st_size / 1024:.0f} kB in {time.perf_counter() - start:.1f} s"
