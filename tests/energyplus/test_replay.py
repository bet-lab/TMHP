"""Check the replay of the plugin's sampled calls against native TMHP without the EnergyPlus CLI."""

from __future__ import annotations

import json
from typing import Any

import pytest
from tests._expected_warnings import ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF, STEADY_DUTY_CLAMPED
from tests.energyplus import replay as replay_module
from tests.energyplus.replay import DELIVERED_KEYS, check_replay, compare_replay, parse_replay

from tmhp import AirSourceHeatPumpBoiler
from tmhp.integrations.energyplus_plugin import _ashpb_model_kwargs, metered_heat_and_power, replay_line

pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF, STEADY_DUTY_CLAMPED)

MODEL_KWARGS = _ashpb_model_kwargs(ref="R32", hp_capacity=15000.0)
CP = 4180.0
#: Three calls of the saturated design day: two humidity bins and a lighter load.
POINTS: tuple[dict[str, Any], ...] = (
    {"T_tank_w": 50.0, "T0": 7.0, "Q_ref_tank": 8000.0, "m_dot_w": 0.3, "RH_out": 1.0},
    {"T_tank_w": 51.25, "T0": 7.0, "Q_ref_tank": 12000.0, "m_dot_w": 0.3, "RH_out": 0.9999},
    {"T_tank_w": 45.5, "T0": 6.9, "Q_ref_tank": 4000.0, "m_dot_w": 0.25, "RH_out": None},
)


def _time(hour: int) -> dict[str, int]:
    return {"environment": 1, "day_of_year": 21, "hour": hour, "zone_timestep": 1}


def _native_lines() -> list[str]:
    """The ``[replay]`` lines one native model gives for ``POINTS``, one per hour, in order."""
    hp = AirSourceHeatPumpBoiler(**MODEL_KWARGS)
    lines = []
    for hour, args in enumerate(POINTS):
        res = hp.analyze_steady(**args)
        delivered_args = {"q_request": args["Q_ref_tank"], "t_in": args["T_tank_w"], "m_dot": args["m_dot_w"], "cp": CP}
        delivered = metered_heat_and_power(res, **delivered_args)
        lines.append(replay_line(args, res, time=_time(hour), delivered_args=delivered_args, delivered=delivered))
    return lines


def test_replay_line_round_trips_full_precision():
    """The logged arguments and results parse back to the very floats the call used and returned."""
    args = {"T_tank_w": 50.123456789012345, "T0": 7.000000000000001, "Q_ref_tank": 8000.0, "m_dot_w": 0.3}
    result = {
        "E_tot [W]": 0.1 + 0.2,
        "E_cmp [W]": 2502.8216767512085,
        "Q_ref_tank [W]": 7999.999999999999,
        "converged": True,
        "failure_reason": "none",
    }
    delivered_args = {"q_request": 8000.0, "t_in": 50.123456789012345, "m_dot": 0.3, "cp": 4180.000000000001}

    line = replay_line(args, result, time=_time(5), delivered_args=delivered_args, delivered=(1 / 3, 2 / 3))
    (entry,) = parse_replay([line])

    assert entry["args"] == args
    assert entry["result"] == result
    assert entry["result"]["E_tot [W]"] == 0.30000000000000004
    assert entry["delivered"] == {
        "args": delivered_args,
        "result": {"Q_loop [W]": 1 / 3, "E_meter [W]": 2 / 3},
    }
    assert entry["time"] == _time(5)


def test_replay_line_keeps_numpy_flags_and_numbers():
    """A NumPy flag is logged as a flag and a NumPy number as a float, as native Python values are."""
    import numpy as np

    result = {"E_tot [W]": np.float64(2000.5), "converged": np.bool_(True), "failure_reason": "none"}
    line = replay_line(
        {"T_tank_w": np.float64(50.0)},
        result,
        time=_time(0),
        delivered_args={"t_in": np.float64(50.0)},
        delivered=(np.float64(1.5), 0.0),
    )
    (entry,) = parse_replay([line])

    assert entry["args"] == {"T_tank_w": 50.0}
    assert entry["result"]["converged"] is True
    assert entry["result"]["E_tot [W]"] == 2000.5
    assert entry["delivered"]["result"]["Q_loop [W]"] == 1.5


def test_check_replay_accepts_native_results(tmp_path):
    """Lines whose steady results and loop heat native TMHP reproduces pass; the entries are returned."""
    log = tmp_path / "plugin.log"
    log.write_text("[TmhpSurrogate handles] rh_out=10\n" + "\n".join(_native_lines()) + "\n[call    3] T0=  7.00C\n")

    replay = check_replay(log, model_kwargs=MODEL_KWARGS)

    assert [entry["time"]["hour"] for entry in replay.entries] == [0, 1, 2]
    assert replay.differences == []
    assert set(replay.max_error) == {"E_tot [W]", "E_cmp [W]", "Q_ref_tank [W]", "Q_loop [W]", "E_meter [W]"}
    assert all(error == (0.0, 0.0) for error in replay.max_error.values())


def _altered(part: str, key: str, change) -> list[str]:
    lines = _native_lines()
    entry = json.loads(lines[1].removeprefix("[replay] "))
    target = entry["delivered"] if part.startswith("delivered") else entry
    target = target["args"] if part.endswith("args") else target["result"]
    target[key] = change(target[key])
    lines[1] = "[replay] " + json.dumps(entry)
    return lines


@pytest.mark.parametrize(
    ("part", "key", "change", "reported"),
    [
        ("result", "E_tot [W]", lambda v: v * (1 + 1e-6), "E_tot"),
        ("result", "Q_ref_tank [W]", lambda v: v * (1 - 1e-6), "Q_ref_tank"),
        ("result", "converged", lambda v: not v, "converged"),
        ("result", "failure_reason", lambda v: "pr_max", "failure_reason"),
        ("delivered-result", "Q_loop [W]", lambda v: v * (1 + 1e-6), "Q_loop"),
        ("delivered-result", "E_meter [W]", lambda v: v * (1 - 1e-6), "E_meter"),
        ("delivered-args", "q_request", lambda v: v / 2, "Q_loop"),
    ],
    ids=["E_tot", "Q_ref_tank", "converged", "failure_reason", "Q_loop", "E_meter", "q_request"],
)
def test_check_replay_rejects_altered_result(tmp_path, part, key, change, reported):
    """A result native TMHP does not reproduce — a float off by 1e-6, a different flag, or loop heat that
    does not follow from the call's own arguments — fails, naming the entry and the result."""
    log = tmp_path / "plugin.log"
    log.write_text("\n".join(_altered(part, key, change)) + "\n")

    with pytest.raises(ValueError, match=r"replay entry 2 .*" + reported):
        check_replay(log, model_kwargs=MODEL_KWARGS)
    replay = compare_replay(log, model_kwargs=MODEL_KWARGS)
    assert {d.entry for d in replay.differences} == {2}


def test_check_replay_requires_lines(tmp_path):
    """A log without ``[replay]`` lines proves nothing and fails."""
    log = tmp_path / "plugin.log"
    log.write_text("[call    3] T0=  7.00C RH_out=100.00% Qreq=  8000.0W -> converged=True\n")

    with pytest.raises(ValueError, match="No \\[replay\\] lines"):
        check_replay(log, model_kwargs=MODEL_KWARGS)


def test_check_replay_names_an_argument_native_tmhp_does_not_take(tmp_path):
    """A damaged steady argument name is a failed replay, not a crash."""
    entry = json.loads(_native_lines()[0].removeprefix("[replay] "))
    entry["args"]["tank"] = entry["args"].pop("T_tank_w")
    log = tmp_path / "plugin.log"
    log.write_text("[replay] " + json.dumps(entry) + "\n")

    with pytest.raises(ValueError, match="replay entry 1 has arguments"):
        check_replay(log, model_kwargs=MODEL_KWARGS)


def test_compare_replay_keeps_the_steady_result_when_the_loop_arguments_are_damaged(tmp_path):
    """Loop arguments native TMHP cannot take fail the loop heat results only; the steady ones still compare."""
    entry = json.loads(_native_lines()[0].removeprefix("[replay] "))
    entry["delivered"]["args"]["flow"] = entry["delivered"]["args"].pop("m_dot")
    log = tmp_path / "plugin.log"
    log.write_text("[replay] " + json.dumps(entry) + "\n")

    replay = compare_replay(log, model_kwargs=MODEL_KWARGS)

    assert {d.key for d in replay.differences} == set(DELIVERED_KEYS)
    assert all(str(d.native).startswith("not computed") for d in replay.differences)


def test_compare_replay_reports_a_missing_loop_heat_result(tmp_path):
    """A sample without a loop heat result keeps its steady comparison and differs in that result."""
    entry = json.loads(_native_lines()[0].removeprefix("[replay] "))
    entry["delivered"]["result"].pop("E_meter [W]")
    log = tmp_path / "plugin.log"
    log.write_text("[replay] " + json.dumps(entry) + "\n")

    replay = compare_replay(log, model_kwargs=MODEL_KWARGS)

    assert [(d.key, d.logged) for d in replay.differences] == [("E_meter [W]", None)]


@pytest.mark.parametrize(
    ("key", "source", "target"),
    [
        ("Q_loop [W]", ("delivered", "result"), ("result",)),
        ("E_tot [W]", ("result",), ("delivered", "result")),
    ],
    ids=["loop-heat-in-the-steady-result", "steady-result-in-the-loop-heat"],
)
def test_compare_replay_reads_each_result_from_its_own_part(tmp_path, key, source, target):
    """A result logged in the wrong part does not stand in for the one that belongs there."""
    entry = json.loads(_native_lines()[0].removeprefix("[replay] "))

    def part(path):
        node = entry
        for name in path:
            node = node[name]
        return node

    value = part(source)[key]
    if key in DELIVERED_KEYS:
        part(source).pop(key)
    else:
        part(source)[key] = value + 1000.0  # wrong where it belongs, right where it does not
    part(target)[key] = value
    log = tmp_path / "plugin.log"
    log.write_text("[replay] " + json.dumps(entry) + "\n")

    replay = compare_replay(log, model_kwargs=MODEL_KWARGS)

    assert [d.key for d in replay.differences] == [key]


def test_compare_replay_requires_finite_loop_heat(tmp_path):
    """The plugin hands the loop finite numbers: a non-finite loop heat differs even from the same native value."""
    entry = json.loads(_native_lines()[0].removeprefix("[replay] "))
    entry["delivered"]["result"]["Q_loop [W]"] = float("nan")
    log = tmp_path / "plugin.log"
    log.write_text("[replay] " + json.dumps(entry) + "\n")

    replay = compare_replay(log, model_kwargs=MODEL_KWARGS)

    assert [d.key for d in replay.differences] == ["Q_loop [W]"]
    assert replay_module._same_loop_value(float("nan"), float("nan")) is False


@pytest.mark.parametrize(
    "line",
    [
        "[replay] {not json",
        '[replay] {"args": {"T0": 7.0}}',
        '[replay] ["args", "result"]',
        '[replay] {"args": {}, "result": {}, "delivered": {"args": {}, "result": {}}}',
        '[replay] {"time": {"hour": 1}, "args": {}, "result": {}, "delivered": {"args": {}, "result": {}}}',
        '[replay] {"time": {"environment": 1, "day_of_year": 21, "hour": 1.5, "zone_timestep": 1}, '
        '"args": {}, "result": {}, "delivered": {"args": {}, "result": {}}}',
        '[replay] {"time": {"environment": 1, "day_of_year": 21, "hour": 1, "zone_timestep": 1}, '
        '"args": {}, "result": {}}',
    ],
    ids=[
        "not-json",
        "no-result",
        "not-an-object",
        "no-time",
        "partial-time",
        "fractional-hour",
        "no-delivered",
    ],
)
def test_parse_replay_rejects_malformed_lines(line):
    """A damaged ``[replay]`` line is an error, not a line to skip."""
    with pytest.raises(ValueError, match="replay line 1"):
        parse_replay([line])


@pytest.mark.parametrize(("key", "value"), [("hour", 24), ("hour", -1), ("zone_timestep", 0)])
def test_parse_replay_rejects_a_time_outside_the_day(key, value):
    """The API hour runs 0–23 and the zone timestep from 1: a sample outside them is a damaged line."""
    entry = json.loads(_native_lines()[0].removeprefix("[replay] "))
    entry["time"][key] = value

    with pytest.raises(ValueError, match="replay line 1"):
        parse_replay(["[replay] " + json.dumps(entry)])
