"""The words of the library for one ``failure_reason``, without Sphinx: the directive writes them, the tests read them."""

from __future__ import annotations

import re

from tmhp.operating_limits import LIMITS, Limit

#: An argument, attribute or result key inside a sentence of ``LIMITS``, with the value or the unit it is given with.
_NAME = re.compile(r"([A-Za-z]\w*_\w+(?:=(?:<[^>]+>|'[^']+'))?(?: \[W\])?)")


def limit_of(name: str) -> Limit | None:
    """The limit a ``failure_reason`` names or, for one that only reduces a duty, a ``capacity_binding``."""
    return next((limit for limit in LIMITS if name in (limit.reason, None if limit.reason else limit.binding)), None)


def sentences(limit: Limit) -> tuple[str, str]:
    """The meaning as a sentence of its own, and the remedy."""
    return limit.meaning[0].upper() + limit.meaning[1:] + ".", limit.remedy


def around_names(text: str) -> list[str]:
    """``text`` cut at the names of arguments and keys: every second piece is a name."""
    return _NAME.split(text)
