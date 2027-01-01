"""Where the ground-source boiler runs, with a switch for the tank temperature: one machine of the operating map."""

from __future__ import annotations

from typing import Any

from scripts.data.figures import operating_map

INPUTS = ("scripts/data/figures/operating_map.py",)


def build() -> dict[str, Any]:
    return operating_map.one_machine("GSHPB")
