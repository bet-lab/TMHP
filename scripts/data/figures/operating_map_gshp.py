"""Where the default GSHP runs, in heating and in cooling: its machine of the operating map."""

from __future__ import annotations

from typing import Any

from scripts.data.figures import operating_map

INPUTS = ("scripts/data/figures/operating_map.py",)


def build() -> dict[str, Any]:
    return operating_map.one_machine("GSHP")
