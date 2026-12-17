"""Check the replay of the plugin's solves against native TMHP without the EnergyPlus CLI."""

from __future__ import annotations

import json

import pytest
from tests._expected_warnings import ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF, STEADY_DUTY_CLAMPED
from tests.energyplus.replay import check_replay, parse_replay

from tmhp import AirSourceHeatPumpBoiler
from tmhp.integrations.energyplus_plugin import TmhpPlantSurrogate, _ashpb_model_kwargs, replay_line

pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF, STEADY_DUTY_CLAMPED)

MODEL_KWARGS = _ashpb_model_kwargs(ref="R32", hp_capacity=15000.0)
#: Three cache misses of the saturated design day: two humidity bins and a lighter load.
POINTS = (
    {"T_tank_w": 50.0, "T0": 7.0, "Q_ref_tank": 8000.0, "m_dot_w": 0.3, "RH_out": 1.0},
    {"T_tank_w": 51.25, "T0": 7.0, "Q_ref_tank": 12000.0, "m_dot_w": 0.3, "RH_out": 0.9999},
    {"T_tank_w": 45.5, "T0": 6.9, "Q_ref_tank": 4000.0, "m_dot_w": 0.25, "RH_out": None},
)


def _native_lines() -> list[str]:
    """The ``[replay]`` lines one native model gives for ``POINTS``, in order."""
    hp = AirSourceHeatPumpBoiler(**MODEL_KWARGS)
    return [replay_line(args, hp.analyze_steady(**args)) for args in POINTS]


def test_replay_line_round_trips_full_precision(capsys):
    """The logged arguments and results parse back to the very floats the solve used and returned."""
    result = {
        "E_tot [W]": 0.1 + 0.2,
        "E_cmp [W]": 2502.8216767512085,
        "Q_ref_tank [W]": 7999.999999999999,
        "converged": True,
        "failure_reason": "none",
    }

    class _StubHp:
        def analyze_steady(self, **kwargs):
            return result

    plant = TmhpPlantSurrogate()
    plant.hp = _StubHp()
    plant._solve(50.123456789012345, 7.000000000000001, 8000.0, 0.3, rh_out=0.99994)

    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("[replay] ")]
    (entry,) = parse_replay(lines)
    assert entry["args"] == {
        "T_tank_w": 50.123456789012345,
        "T0": 7.000000000000001,
        "Q_ref_tank": 8000.0,
        "m_dot_w": 0.3,
        "RH_out": 0.9999,
    }
    assert entry["result"] == result
    assert entry["result"]["E_tot [W]"] == 0.30000000000000004


def test_replay_line_keeps_numpy_flags_and_numbers():
    """A NumPy flag is logged as a flag and a NumPy number as a float, as native Python values are."""
    import numpy as np

    result = {"E_tot [W]": np.float64(2000.5), "converged": np.bool_(True), "failure_reason": "none"}
    (entry,) = parse_replay([replay_line({"T_tank_w": np.float64(50.0)}, result)])

    assert entry["args"] == {"T_tank_w": 50.0}
    assert entry["result"]["converged"] is True
    assert entry["result"]["E_tot [W]"] == 2000.5


def test_check_replay_accepts_native_results(tmp_path):
    """Lines whose results native TMHP reproduces pass, and the count of checked lines is returned."""
    log = tmp_path / "plugin.log"
    log.write_text("[TmhpSurrogate handles] rh_out=10\n" + "\n".join(_native_lines()) + "\n[call    3] T0=  7.00C\n")

    assert check_replay(log, model_kwargs=MODEL_KWARGS) == 3


@pytest.mark.parametrize(
    ("key", "change"),
    [
        ("E_tot [W]", lambda v: v * (1 + 1e-6)),
        ("Q_ref_tank [W]", lambda v: v * (1 - 1e-6)),
        ("converged", lambda v: not v),
        ("failure_reason", lambda v: "pr_max"),
    ],
    ids=["E_tot", "Q_ref_tank", "converged", "failure_reason"],
)
def test_check_replay_rejects_altered_result(tmp_path, key, change):
    """A result native TMHP does not reproduce — a float off by 1e-6 or a different flag — fails."""
    lines = _native_lines()
    entry = json.loads(lines[1].removeprefix("[replay] "))
    entry["result"][key] = change(entry["result"][key])
    lines[1] = "[replay] " + json.dumps(entry)
    log = tmp_path / "plugin.log"
    log.write_text("\n".join(lines) + "\n")

    with pytest.raises(ValueError, match=r"replay entry 2 .*" + key.split(" ")[0]):
        check_replay(log, model_kwargs=MODEL_KWARGS)


def test_check_replay_requires_lines(tmp_path):
    """A log without ``[replay]`` lines proves nothing and fails."""
    log = tmp_path / "plugin.log"
    log.write_text("[call    3] T0=  7.00C RH_out=100.00% Qreq=  8000.0W -> converged=True\n")

    with pytest.raises(ValueError, match="No \\[replay\\] lines"):
        check_replay(log, model_kwargs=MODEL_KWARGS)


@pytest.mark.parametrize(
    "line",
    [
        "[replay] {not json",
        '[replay] {"args": {"T0": 7.0}}',
        '[replay] ["args", "result"]',
    ],
    ids=["not-json", "no-result", "not-an-object"],
)
def test_parse_replay_rejects_malformed_lines(line):
    """A damaged ``[replay]`` line is an error, not a line to skip."""
    with pytest.raises(ValueError, match="replay line 1"):
        parse_replay([line])
