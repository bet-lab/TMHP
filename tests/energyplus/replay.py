"""Repeat the plugin's logged solves in native TMHP: the embedded interpreter must answer the same."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from tmhp import AirSourceHeatPumpBoiler
from tmhp.integrations import energyplus_plugin
from tmhp.integrations.energyplus_plugin import replay_line

PREFIX = "[replay] "
#: Relative and absolute tolerance on a float result (the compatibility protocol's comparator).
TOLERANCE = 1e-9


def plugin_model_kwargs() -> dict[str, Any]:
    """The model the plugin builds from this process's environment (``TMHP_ASHPB_*``)."""
    return energyplus_plugin._ashpb_model_kwargs(
        ref=energyplus_plugin.REF,
        hp_capacity=energyplus_plugin.HP_CAPACITY,
        preset=energyplus_plugin.PRESET,
        V_cmp_disp_cc=energyplus_plugin.V_CMP_DISP_CC,
        dV_fan_a_rated=energyplus_plugin.DV_FAN_A_RATED,
    )


def parse_replay(lines: Iterable[str]) -> list[dict[str, Any]]:
    """The ``{"args": …, "result": …}`` entries of the ``[replay]`` lines, in order; other lines are skipped."""
    entries = []
    for number, line in enumerate((line for line in lines if line.startswith(PREFIX)), 1):
        try:
            entry = json.loads(line.removeprefix(PREFIX))
        except json.JSONDecodeError as err:
            raise ValueError(f"replay line {number} is not JSON: {err}") from err
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("args"), dict)
            or not isinstance(entry.get("result"), dict)
        ):
            raise ValueError(f"replay line {number} is not an object with args and result: {line}")
        entries.append(entry)
    return entries


def _same(logged: Any, native: Any) -> bool:
    if isinstance(logged, float) and isinstance(native, float):
        if math.isnan(logged) or math.isnan(native):
            return math.isnan(logged) and math.isnan(native)
        return math.isclose(logged, native, rel_tol=TOLERANCE, abs_tol=TOLERANCE)
    return type(logged) is type(native) and logged == native


def check_replay(log: Path, *, model_kwargs: Mapping[str, Any]) -> int:
    """Solve every ``[replay]`` line of ``log`` again in one native model, in order, and count them.

    A float result must agree within ``TOLERANCE``, a flag or a reason exactly. Raises ``ValueError`` on
    the first entry that differs, or when the log has no ``[replay]`` line.
    """
    entries = parse_replay(log.read_text(encoding="utf-8").splitlines())
    if not entries:
        raise ValueError(f"No [replay] lines in {log}")
    hp = AirSourceHeatPumpBoiler(**model_kwargs)
    for number, entry in enumerate(entries, 1):
        native = json.loads(replay_line(entry["args"], hp.analyze_steady(**entry["args"])).removeprefix(PREFIX))
        logged = entry["result"]
        differ = [
            f"{key}: logged {logged.get(key)!r}, native {value!r}"
            for key, value in native["result"].items()
            if key not in logged or not _same(logged[key], value)
        ]
        if differ:
            raise ValueError(f"replay entry {number} ({entry['args']}) differs: " + "; ".join(differ))
    return len(entries)
