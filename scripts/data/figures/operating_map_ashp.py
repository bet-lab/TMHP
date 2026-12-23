"""Where the default ASHP runs, in heating and in cooling: one machine of the operating map."""

from __future__ import annotations

from typing import Any

from scripts.data.figures import operating_map

INPUTS = ("scripts/data/figures/operating_map.py",)


def build() -> dict[str, Any]:
    payload = operating_map.one_machine("ASHP")
    columns = payload["table"]["columns"]
    columns[columns.index("Source [°C]")] = "Outdoor air [°C]"
    return payload
