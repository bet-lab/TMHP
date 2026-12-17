"""Check the smoke runner's assertions without the EnergyPlus CLI."""

import re

import pytest
from tests._expected_warnings import ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF, STEADY_DUTY_CLAMPED
from tests.energyplus import run_smoke


def test_smoke_accepts_model_humidity_from_the_saturated_design_day(tmp_path):
    """A saturated model reading is accepted even with unrelated log messages."""
    log = tmp_path / "plugin.log"
    log.write_text(
        "[TmhpSurrogate handles] rh_out=10\n"
        "[call    3] T0=  7.00C RH_out=100.00% Qreq=  8000.0W -> converged=True\n"
        "[call    4] T0=  7.00C RH_out=99.99% Qreq=  8000.0W -> converged=True\n"
        "[outdoor RH final] run 3f9a1c2b7d4e (pid 4242 #1): zone timesteps with a heating dispatch, warmup days excluded: weather=20 clipped_to_100=4 default=0\n"
    )

    run_smoke.check_humidity_log(log)


@pytest.mark.parametrize(
    "entry",
    [
        "",
        "[call    4] T0=  7.00C Qreq=  8000.0W\n",
        "[call    4] RH_out=default Qreq=  8000.0W\n",
        "[call    4] RH_out=84.00% Qreq=  8000.0W\n",
        "[call    4] RH_out=101.00% Qreq=  8000.0W\n",
        "[call    4] RH_out=100.00 Qreq=  8000.0W\n",
        "[call    4] RH_out=100.00% Qreq=  8000.0W\n[call    5] RH_out=default Qreq=  8000.0W\n",
    ],
    ids=["no-calls", "missing", "default", "model-default-number", "out-of-range", "no-unit", "mixed"],
)
def test_smoke_rejects_missing_or_incorrect_model_humidity(tmp_path, entry):
    """Every logged solve must report percent humidity from the design day."""
    log = tmp_path / "plugin.log"
    log.write_text(
        "[TmhpSurrogate handles] rh_out=10\n"
        + entry
        + "[outdoor RH final] run 3f9a1c2b7d4e (pid 4242 #1): zone timesteps with a heating dispatch, warmup days excluded: weather=20 clipped_to_100=4 default=0\n"
    )

    with pytest.raises(ValueError, match="humidity"):
        run_smoke.check_humidity_log(log)


@pytest.mark.parametrize(
    "summary",
    [
        "",
        "[outdoor RH final] run 3f9a1c2b7d4e (pid 4242 #1): zone timesteps with a heating dispatch, warmup days excluded: "
        "weather=20 clipped_to_100=4 default=1\n",
        "[outdoor RH final] run 3f9a1c2b7d4e (pid 4242 #1): zone timesteps with a heating dispatch, warmup days excluded: "
        "weather=0 clipped_to_100=0 default=0\n",
        "[outdoor RH final] run 3f9a1c2b7d4e (pid 4242 #1): zone timesteps with a heating dispatch, warmup days excluded: "
        "weather=20 clipped_to_100=4 default=1\n"
        "[outdoor RH final] run 3f9a1c2b7d4e (pid 4242 #1): zone timesteps with a heating dispatch, warmup days excluded: "
        "weather=20 clipped_to_100=4 default=0\n",
        "[outdoor RH final] zone timesteps with a heating dispatch, warmup days excluded: "
        "weather=20 clipped_to_100=4 default=0\n",
    ],
    ids=["missing", "default-used", "nothing-counted", "two-summaries", "no-run-id"],
)
def test_smoke_rejects_missing_or_wrong_humidity_summary(tmp_path, summary):
    """The run must end with humidity counts that never fell back to the default."""
    log = tmp_path / "plugin.log"
    log.write_text("[call    3] T0=  7.00C RH_out=100.00% Qreq=  8000.0W -> converged=True\n" + summary)

    with pytest.raises(ValueError, match="humidity summary"):
        run_smoke.check_humidity_log(log)


SUMMARY = (
    "[outdoor RH final] run 3f9a1c2b7d4e (pid 4242 #1): zone timesteps with a heating dispatch, warmup days excluded: "
    "weather=20 clipped_to_100=4 default=0\n"
)


@pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF, STEADY_DUTY_CLAMPED)
def _replay_log(tmp_path, count: int):
    """A plugin log with ``count`` native ``[replay]`` solves, a model-humidity call line and the RH summary."""
    from tests.energyplus.replay import plugin_model_kwargs

    from tmhp import AirSourceHeatPumpBoiler
    from tmhp.integrations.energyplus_plugin import replay_line

    hp = AirSourceHeatPumpBoiler(**plugin_model_kwargs())
    lines = []
    for i in range(count):
        args = {"T_tank_w": 50.0, "T0": 7.0, "Q_ref_tank": 6000.0 + 50.0 * i, "m_dot_w": 0.3, "RH_out": 1.0}
        lines.append(replay_line(args, hp.analyze_steady(**args)))
    log = tmp_path / "plugin.log"
    call = "[call    3] T0=  7.00C RH_out=100.00% Qreq=  8000.0W -> converged=True"
    log.write_text("\n".join([*lines, call]) + f"\n{SUMMARY}")
    return log


def test_smoke_replays_the_logged_solves_natively(tmp_path, capsys):
    """The plugin log passes when its humidity holds and native TMHP repeats every [replay] solve."""
    from tmhp.integrations.energyplus_plugin import REPLAY_LOG_LIMIT

    run_smoke.check_plugin_log(_replay_log(tmp_path, REPLAY_LOG_LIMIT))

    assert f"replay entries verified: {REPLAY_LOG_LIMIT}" in capsys.readouterr().out


def test_smoke_fails_a_log_with_fewer_replay_lines_than_the_limit(tmp_path):
    """The design day makes more cache misses than the limit, so a shorter replay log fails."""
    from tmhp.integrations.energyplus_plugin import REPLAY_LOG_LIMIT

    with pytest.raises(ValueError, match=f"{REPLAY_LOG_LIMIT - 1} of {REPLAY_LOG_LIMIT}"):
        run_smoke.check_plugin_log(_replay_log(tmp_path, REPLAY_LOG_LIMIT - 1))


def test_smoke_fails_a_log_without_replay_lines(tmp_path):
    """A run whose plugin logged no solve to repeat fails the smoke test."""
    log = tmp_path / "plugin.log"
    log.write_text(f"[call    3] T0=  7.00C RH_out=100.00% Qreq=  8000.0W -> converged=True\n{SUMMARY}")

    with pytest.raises(ValueError, match="No \\[replay\\] lines"):
        run_smoke.check_plugin_log(log)


@pytest.mark.parametrize("version", ["24.2", "25.2", "26.2"])
def test_smoke_model_names_the_release_it_runs_on(version):
    """The plant model states the EnergyPlus version it runs on and the wheel's site-packages."""
    text = run_smoke.model_text(version, site_packages="/opt/venv/site-packages")

    assert re.search(r"^Version, (\S+);$", text, flags=re.MULTILINE)[1] == version
    assert "@SITE_PACKAGES@" not in text
    assert "/opt/venv/site-packages" in text


@pytest.mark.parametrize("version", ["24", "24.2.0", "v25.2", "25.2;"])
def test_smoke_model_refuses_a_malformed_version(version):
    """Only a major.minor version can go into the IDF's Version object."""
    with pytest.raises(ValueError, match="major.minor"):
        run_smoke.model_text(version, site_packages="/opt/venv/site-packages")
