"""The tables of ``docs/source/results/result-keys.rst``, read from its source for the tests.

``docs/source/_ext/result_keys.py`` describes the four kinds of table and reads the same ones from the parsed page.
Sphinx is not needed here.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULT_KEYS_PAGE = "docs/source/results/result-keys.rst"
sys.path.insert(0, str(ROOT / "docs/source/_ext"))

import system_parts  # noqa: E402 - a module of the documentation, not of the library


@dataclass(frozen=True)
class Entry:
    """Keys that share a cell: their models, each with "sd", "s" (steady only) or "d", and what they mean.

    A fold inside the meaning is written out after its title: "When the unit is off: NaN when …".
    """

    names: tuple[str, ...]
    models: dict[str, str]
    meaning: str
    former: bool = False


def _names(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"``([^`]+)``", text))


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def entries(page: str = RESULT_KEYS_PAGE) -> list[Entry]:
    """Every cell of keys in the tables of ``page``, in the order of the page."""
    found = []
    source = (ROOT / page).read_text(encoding="utf-8")
    for table in re.finditer(r"^( *)\.\. list-table::.*\n((?:\1 {4}.*\n| *\n)*)", source, flags=re.M):
        kind = re.search(r":class: (key|state|exergy|former)-index", table[2])
        if kind is None:
            continue
        head, *rows = [
            re.split(rf"\n{table[1]}      -(?: |(?=\n)|\Z)", row)
            for row in re.split(rf"^{table[1]}    \* - ", table[2].rstrip("\n"), flags=re.M)[1:]
        ]
        for first, *cells in rows:
            if kind[1] in ("key", "former"):
                names, _, where = first.partition("\n\n")
                meaning = re.sub(r"\.\. dropdown:: (.*)\n(?: *:[\w-]+:.*\n)*", r"\1: ", cells[-1])
                models = system_parts.reported_by(where)
                found.append(Entry(_names(names), models, _flat(meaning), kind[1] == "former"))
                continue
            for column, cell in zip(head[1:], cells, strict=True):
                for names, where in re.findall(r"((?:``[^`]+``\s*)+)([^`]*)", cell):
                    models = dict.fromkeys(system_parts.FAMILIES, "sd")
                    if kind[1] == "exergy":
                        models = {
                            family: "sd" if family == "ASHP" else "d" for family in system_parts.reported_by(where)
                        }
                    found.append(Entry(_names(names), models, f"{_flat(column)}: {_flat(first)}"))
    return found


def result_keys(family: str | None = None, method: str | None = None) -> set[str]:
    """The current keys the page gives a family, or all of them; ``method`` is "s" or "d"."""
    return {
        name
        for entry in entries()
        if not entry.former and (family is None or (method or "") in entry.models.get(family, "-"))
        for name in entry.names
        if family is None or family in entry.models
    }


def meaning_of(key: str) -> str:
    """What the page says about ``key``."""
    (found,) = [entry.meaning for entry in entries() if not entry.former and entry.names == (key,)]
    return found
