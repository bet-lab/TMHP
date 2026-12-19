"""Repeat the plugin's sampled calls in native TMHP: the embedded interpreter must answer the same.

Each ``[replay]`` line is one dispatched call: the ``analyze_steady`` solve the plugin used and the heat
and electricity it handed the loop (:func:`~tmhp.integrations.energyplus_plugin.metered_heat_and_power`,
which applies ``delivered_heat_and_power``). The native side solves the same arguments and passes its own
result on to the same function, so both steps are compared.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tmhp import AirSourceHeatPumpBoiler
from tmhp.integrations import energyplus_plugin
from tmhp.integrations.energyplus_plugin import metered_heat_and_power

PREFIX = "[replay] "
#: Relative and absolute tolerance on a float result (the compatibility protocol's comparator).
TOLERANCE = 1e-9
TIME_KEYS = ("environment", "day_of_year", "hour", "zone_timestep")
DELIVERED_KEYS = ("Q_loop [W]", "E_meter [W]")


def plugin_model_kwargs() -> dict[str, Any]:
    """The model the plugin builds from this process's environment (``TMHP_ASHPB_*``)."""
    return energyplus_plugin._ashpb_model_kwargs(
        ref=energyplus_plugin.REF,
        hp_capacity=energyplus_plugin.HP_CAPACITY,
        preset=energyplus_plugin.PRESET,
        V_cmp_disp_cc=energyplus_plugin.V_CMP_DISP_CC,
        dV_fan_a_rated=energyplus_plugin.DV_FAN_A_RATED,
    )


def _is_part(value: Any) -> bool:
    return isinstance(value, dict) and isinstance(value.get("args"), dict) and isinstance(value.get("result"), dict)


def parse_replay(lines: Iterable[str]) -> list[dict[str, Any]]:
    """The entries of the ``[replay]`` lines, in order; other lines are skipped.

    An entry is ``{"time": …, "args": …, "result": …, "delivered": {"args": …, "result": …}}``; a line that
    is not such an object, or whose steady result lacks a key the plugin acts on, is an error. A missing
    loop heat result is left to :func:`compare_replay`, which reports it as a difference of that result.
    """
    entries = []
    for number, line in enumerate((line for line in lines if line.startswith(PREFIX)), 1):
        try:
            entry = json.loads(line.removeprefix(PREFIX))
        except json.JSONDecodeError as err:
            raise ValueError(f"replay line {number} is not JSON: {err}") from err
        time = entry.get("time") if isinstance(entry, dict) else None
        if (
            not _is_part(entry)
            or not _is_part(entry.get("delivered"))
            or not isinstance(time, dict)
            or sorted(time) != sorted(TIME_KEYS)
            or not all(type(value) is int for value in time.values())
            or not 0 <= time["hour"] <= 23  # the API hour
            or time["zone_timestep"] < 1
        ):
            raise ValueError(f"replay line {number} is not an object with time, args, result and delivered: {line}")
        missing = [key for key in energyplus_plugin.REPLAY_RESULT_KEYS if key not in entry["result"]]
        if missing:
            raise ValueError(f"replay line {number} lacks the results {missing}: {line}")
        entries.append(entry)
    return entries


@dataclass(frozen=True)
class Difference:
    """A logged result native TMHP does not reproduce: ``entry`` counts from 1, ``key`` names the result."""

    entry: int
    key: str
    logged: Any
    native: Any
    time: Mapping[str, int]


@dataclass(frozen=True)
class Replay:
    """The replayed entries, the results that differ, and per float result ``(max abs, max rel)`` error.

    The relative error is ``|logged − native| / max(|native|, 1)``: the compatibility comparator's
    ``max(|reference|, atol / rtol)`` with its equal tolerances.
    """

    entries: list[dict[str, Any]]
    differences: list[Difference]
    max_error: dict[str, tuple[float, float]]


def _same(logged: Any, native: Any) -> bool:
    """The comparator's rule ``|logged − native| ≤ atol + rtol·|native|`` for floats, equality otherwise.

    Native TMHP is the reference here, so a non-finite steady result passes only when native TMHP gives the
    same (NaN for NaN, the same infinity). The compatibility comparator fails any non-finite output; this one
    keeps them in the steady result, which a solve that does not run can report, because what reaches
    EnergyPlus is the loop heat, and that must be finite (:func:`_same_loop_value`). A sample with a
    non-finite heat or electricity does not count as a running cycle (``run_smoke._is_running``).
    """
    if isinstance(logged, float) and isinstance(native, float):
        if not (math.isfinite(logged) and math.isfinite(native)):
            return logged == native or (math.isnan(logged) and math.isnan(native))
        return abs(logged - native) <= TOLERANCE + TOLERANCE * abs(native)
    return type(logged) is type(native) and logged == native


def _same_loop_value(logged: Any, native: Any) -> bool:
    """:func:`_same` for a loop heat or metered electricity, which the plugin hands EnergyPlus: finite only."""
    return isinstance(logged, float) and math.isfinite(logged) and _same(logged, native)


def _float_or_none(value: Any) -> float | None:
    return value if isinstance(value, float) and math.isfinite(value) else None


def compare_replay(log: Path, *, model_kwargs: Mapping[str, Any]) -> Replay:
    """Solve every ``[replay]`` line of ``log`` again in one native model, in order, and compare.

    A float result must agree within ``TOLERANCE``, a flag or a reason exactly; every difference is kept.
    Loop heat that native TMHP cannot compute from the logged arguments is a difference of the loop heat
    results, so the steady comparison of the entry still stands.
    """
    entries = parse_replay(log.read_text(encoding="utf-8").splitlines())
    if not entries:
        return Replay([], [], {})
    hp = AirSourceHeatPumpBoiler(**model_kwargs)
    differences: list[Difference] = []
    max_error: dict[str, tuple[float, float]] = {}
    for number, entry in enumerate(entries, 1):
        try:
            steady = hp.analyze_steady(**entry["args"])
        except TypeError as err:  # an argument analyze_steady does not take
            raise ValueError(f"replay entry {number} has arguments native TMHP does not take: {err}") from err
        native: dict[str, Any] = {
            key: energyplus_plugin._replay_value(steady.get(key)) for key in energyplus_plugin.REPLAY_RESULT_KEYS
        }
        try:
            q_loop, e_meter = metered_heat_and_power(steady, **entry["delivered"]["args"])
        except TypeError as err:  # loop arguments metered_heat_and_power does not take
            native.update(dict.fromkeys(DELIVERED_KEYS, f"not computed: {err}"))
        else:
            native.update(zip(DELIVERED_KEYS, (float(q_loop), float(e_meter)), strict=True))
        for key, value in native.items():
            # Each result is read from its own part: a loop heat logged as a steady result does not count.
            loop = key in DELIVERED_KEYS
            logged = entry["delivered"]["result"] if loop else entry["result"]
            same = _same_loop_value if loop else _same
            if key not in logged or not same(logged[key], value):
                differences.append(Difference(number, key, logged.get(key), value, entry["time"]))
            logged_float, native_float = _float_or_none(logged.get(key)), _float_or_none(value)
            if logged_float is not None and native_float is not None:
                error = abs(logged_float - native_float)
                worst = max_error.get(key, (0.0, 0.0))
                max_error[key] = (max(worst[0], error), max(worst[1], error / max(abs(native_float), 1.0)))
    return Replay(entries, differences, max_error)


def check_replay(log: Path, *, model_kwargs: Mapping[str, Any]) -> Replay:
    """:func:`compare_replay`, raising ``ValueError`` when the log has no ``[replay]`` line or a result differs."""
    replay = compare_replay(log, model_kwargs=model_kwargs)
    if not replay.entries:
        raise ValueError(f"No [replay] lines in {log}")
    if replay.differences:
        first = replay.differences[0]
        entry = replay.entries[first.entry - 1]
        raise ValueError(
            f"replay entry {first.entry} ({entry['time']}, {entry['args']}) differs: "
            + "; ".join(
                f"{d.key}: logged {d.logged!r}, native {d.native!r}"
                for d in replay.differences
                if d.entry == first.entry
            )
        )
    return replay
