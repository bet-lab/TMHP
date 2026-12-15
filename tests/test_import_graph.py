"""The intra-package import graph of ``tmhp`` has no cycle, function-level imports included (#284).

A module-level cycle fails at import time, but an import placed inside a function to dodge one does not:
the package imports, and the cycle stays hidden until someone moves that import to the top of the file.
This test reads every module under ``src/tmhp`` with :mod:`ast` (nothing is imported), collects every
import of a ``tmhp`` module wherever it sits -- module level, inside functions, methods or ``try``
blocks -- except the bodies of ``if TYPE_CHECKING:`` blocks, which never run, and fails with the
cycle spelt out if the resulting directed graph has one.

Edges are explicit imports only. The implicit import of a parent package that Python performs before a
submodule (``tmhp/__init__.py`` before ``tmhp.pump``) is not an edge: every submodule would otherwise sit
on a cycle with the package ``__init__`` that re-exports it, and that pattern is safe because the package
is already partly initialised when its submodules run.

Limits: imports made at run time by name (``importlib.import_module``, ``__import__``) are not edges; the
guard is recognised only as the name ``TYPE_CHECKING`` or ``typing.TYPE_CHECKING`` (an alias such as
``from typing import TYPE_CHECKING as TC`` reads as an ordinary condition, so its body counts); a module
importing itself is not a cycle here.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = "tmhp"
SRC_ROOT = Path(__file__).resolve().parents[1] / "src"


def module_name(path: Path, src_root: Path) -> str:
    """Dotted name of the module at ``path`` under ``src_root`` (``pkg/__init__.py`` names ``pkg``)."""
    parts = list(path.relative_to(src_root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _is_type_checking(test: ast.expr) -> bool:
    """True for the guard ``TYPE_CHECKING`` or ``typing.TYPE_CHECKING``."""
    if isinstance(test, ast.Name):
        return test.id == "TYPE_CHECKING"
    return (
        isinstance(test, ast.Attribute)
        and test.attr == "TYPE_CHECKING"
        and isinstance(test.value, ast.Name)
        and test.value.id == "typing"
    )


def _imports(node: ast.AST) -> list[ast.Import | ast.ImportFrom]:
    """Every import statement under ``node`` at any depth, skipping the bodies of ``if TYPE_CHECKING:``."""
    return _imports_in(ast.iter_child_nodes(node))


def _imports_in(statements) -> list[ast.Import | ast.ImportFrom]:
    """Every import statement in ``statements`` and below them, skipping the bodies of ``if TYPE_CHECKING:``.

    The ``else`` branch of such a block does run, so it is walked like any other statement list (a guard
    nested in it is recognised too).
    """
    found: list[ast.Import | ast.ImportFrom] = []
    for child in statements:
        if isinstance(child, ast.Import | ast.ImportFrom):
            found.append(child)
        elif isinstance(child, ast.If) and _is_type_checking(child.test):
            found.extend(_imports_in(child.orelse))
        else:
            found.extend(_imports(child))
    return found


def import_graph(src_root: Path, package: str) -> dict[str, set[str]]:
    """Directed graph ``module -> modules it imports`` over every module of ``package`` under ``src_root``.

    Relative imports are resolved against the importing module (a package ``__init__`` is its own
    package). ``from X import name`` adds an edge to ``X.name`` when that is a module of the package,
    and to ``X`` otherwise. Imports of modules outside the package are ignored. Raises ``SyntaxError``
    if a module does not parse.
    """
    paths = sorted((src_root / package).rglob("*.py"))
    modules = {module_name(p, src_root): p for p in paths}
    graph: dict[str, set[str]] = {name: set() for name in modules}

    def add(source: str, target: str) -> None:
        if target in modules and target != source:
            graph[source].add(target)

    for name, path in modules.items():
        is_package = path.name == "__init__.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in _imports(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    add(name, alias.name)
                continue
            if node.level:
                base_parts = name.split(".") if is_package else name.split(".")[:-1]
                base_parts = base_parts[: len(base_parts) - (node.level - 1)]
                base = ".".join(base_parts + ([node.module] if node.module else []))
            else:
                base = node.module or ""
            for alias in node.names:
                submodule = f"{base}.{alias.name}"
                add(name, submodule if submodule in modules else base)
    return graph


def find_cycle(graph: dict[str, set[str]]) -> list[str] | None:
    """One cycle of ``graph`` as ``[a, b, ..., a]``, or ``None`` if the graph is acyclic.

    Iterative depth-first search in sorted order, so the cycle reported is deterministic.
    """
    white, grey, black = 0, 1, 2
    colour = dict.fromkeys(graph, white)
    for root in sorted(graph):
        if colour[root] != white:
            continue
        stack: list[tuple[str, list[str]]] = [(root, sorted(graph[root]))]
        path = [root]
        colour[root] = grey
        while stack:
            node, pending = stack[-1]
            if not pending:
                colour[node] = black
                stack.pop()
                path.pop()
                continue
            nxt = pending.pop(0)
            if colour[nxt] == grey:
                return path[path.index(nxt) :] + [nxt]
            if colour[nxt] == white:
                colour[nxt] = grey
                path.append(nxt)
                stack.append((nxt, sorted(graph[nxt])))
    return None


def test_tmhp_import_graph_has_no_cycle() -> None:
    graph = import_graph(SRC_ROOT, PACKAGE)
    assert len(graph) > 50, "the walk did not find the package's modules"
    cycle = find_cycle(graph)
    assert cycle is None, "import cycle (function-level imports included): " + " -> ".join(cycle or [])


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_a_cycle_hidden_in_a_function_is_found(tmp_path: Path) -> None:
    _write(tmp_path, "pkg/__init__.py", "from . import a, b\n")
    _write(tmp_path, "pkg/a.py", "from .b import X\n")
    _write(tmp_path, "pkg/b.py", "X = 1\n\ndef f():\n    from .a import Y\n    return Y\n")
    assert find_cycle(import_graph(tmp_path, "pkg")) == ["pkg.a", "pkg.b", "pkg.a"]


def test_a_cycle_through_a_subpackage_and_a_bare_relative_import_is_found(tmp_path: Path) -> None:
    _write(tmp_path, "pkg/__init__.py", "")
    _write(tmp_path, "pkg/a.py", "import pkg.sub.c\n")
    _write(tmp_path, "pkg/sub/__init__.py", "")
    _write(tmp_path, "pkg/sub/c.py", "class K:\n    def m(self):\n        from .. import a\n")
    assert find_cycle(import_graph(tmp_path, "pkg")) == ["pkg.a", "pkg.sub.c", "pkg.a"]


@pytest.mark.parametrize("guard", ["TYPE_CHECKING", "typing.TYPE_CHECKING"])
def test_imports_under_type_checking_are_not_edges_but_its_else_branch_is(tmp_path: Path, guard: str) -> None:
    _write(tmp_path, "pkg/__init__.py", "")
    _write(tmp_path, "pkg/a.py", "from .b import X\n")
    _write(tmp_path, "pkg/b.py", f"import typing\nif {guard}:\n    from .a import Y\nelse:\n    from .c import Z\n")
    _write(tmp_path, "pkg/c.py", "Z = 1\n")
    graph = import_graph(tmp_path, "pkg")
    assert graph["pkg.b"] == {"pkg.c"}
    assert find_cycle(graph) is None
