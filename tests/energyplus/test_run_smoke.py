"""Check the smoke runner's assertions without the EnergyPlus CLI."""

import re

import pytest
from tests._expected_warnings import ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF, STEADY_DUTY_CLAMPED
from tests.energyplus import run_smoke

pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF, STEADY_DUTY_CLAMPED)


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


HOURS = 24
STEPS = 6  # zone timesteps per hour in plant.idf
CP = 4180.0
PUMP_W = 300.0  # the canned pump's electric power [W]
#: The cycle a running hour of the canned design day replays: a converged, running solve.
RUNNING_ARGS = {"T_tank_w": 39.0, "T0": 7.0, "Q_ref_tank": 7000.0, "m_dot_w": 2.0, "RH_out": 1.0}
#: A request below the smallest continuous duty: the off row (``compressor_min_speed``).
OFF_ARGS = {**RUNNING_ARGS, "Q_ref_tank": 500.0}


@pytest.fixture(scope="module")
def solves():
    """The native results of ``RUNNING_ARGS`` and ``OFF_ARGS`` (solved once for the module)."""
    import warnings

    from tests.energyplus.replay import plugin_model_kwargs

    from tmhp import AirSourceHeatPumpBoiler

    hp = AirSourceHeatPumpBoiler(**plugin_model_kwargs())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return {"running": hp.analyze_steady(**RUNNING_ARGS), "off": hp.analyze_steady(**OFF_ARGS)}


def _replay_lines(solves, hours, *, kind="running"):
    """One ``[replay]`` line per hour (0-based) of the canned design day, as the plugin writes it."""
    from tmhp.integrations.energyplus_plugin import metered_heat_and_power, replay_line

    args = RUNNING_ARGS if kind == "running" else OFF_ARGS
    res = solves[kind]
    delivered_args = {"q_request": args["Q_ref_tank"], "t_in": args["T_tank_w"], "m_dot": args["m_dot_w"], "cp": CP}
    delivered = metered_heat_and_power(res, **delivered_args)
    return [
        replay_line(
            args,
            res,
            time={"environment": 1, "day_of_year": 21, "hour": hour, "zone_timestep": 1},
            delivered_args=delivered_args,
            delivered=delivered,
        )
        for hour in hours
    ]


def _plugin_log(replay_lines):
    call = "[call    3] T_in= 39.00C T0=  7.00C RH_out=100.00% Qreq=  7000.0W -> converged=True"
    handles = "[TmhpSurrogate handles] t_in=1, mdot=2, cp=5, load=3, t0=0, rh_out=1, e_cmp_j=0, e_cmp_w=1"
    return "\n".join([handles, call, *replay_lines]) + f"\n{SUMMARY}"


def _per_step(value, steps):
    return list(value) if isinstance(value, (list, tuple)) else [value] * steps


def _write_sql(
    path,
    *,
    powers,
    q_tmhp,
    q_pump=800.0,
    q_load=8000.0,
    intervals=None,
    drop_step=None,
    energy_error_hour=None,
    meters=None,
    pump_electricity=None,
):
    """An EnergyPlus SQLite subset: the plugin's hourly J and W, its meters, and the loop's zone-timestep rates.

    ``q_tmhp`` and ``q_load`` are a rate [W] or one per zone timestep; ``intervals`` the timestep lengths
    [min] (10 each by default); ``drop_step`` leaves one timestep out of every loop series;
    ``energy_error_hour`` (1–24) puts 1 J too many in one hourly energy; ``meters`` replaces the hourly
    values of the named meters (by default ``Heating:Electricity`` holds the plugin's energy, and the plant
    and facility meters add the pump's ``PUMP_W``); and ``pump_electricity`` the pump's hourly J.
    """
    import sqlite3

    steps = HOURS * STEPS
    intervals = intervals or [10] * steps
    db = sqlite3.connect(path)
    db.executescript(
        """
        CREATE TABLE Time (TimeIndex INTEGER PRIMARY KEY, Hour INTEGER, Minute INTEGER, Interval INTEGER);
        CREATE TABLE ReportDataDictionary (ReportDataDictionaryIndex INTEGER PRIMARY KEY, IsMeter INTEGER,
            KeyValue TEXT, Name TEXT, Units TEXT, Type TEXT, ReportingFrequency TEXT);
        CREATE TABLE ReportData (ReportDataIndex INTEGER PRIMARY KEY, TimeIndex INTEGER,
            ReportDataDictionaryIndex INTEGER, Value REAL);
        """
    )
    energies = [p * 3600 + (1.0 if hour == energy_error_hour else 0.0) for hour, p in enumerate(powers, 1)]
    variables = {
        ("TMHP Energy", "PythonPlugin:OutputVariable", "J", "Sum", "Hourly"): energies,
        ("TMHP Power", "PythonPlugin:OutputVariable", "W", "Avg", "Hourly"): list(powers),
    }
    pump = [PUMP_W * 3600] * HOURS if pump_electricity is None else pump_electricity
    variables[("PUMP", "Pump Electricity Energy", "J", "Sum", "Hourly")] = pump
    with_pump = [e + p for e, p in zip(energies, [PUMP_W * 3600] * HOURS, strict=True)]
    metered = {
        "Heating:Electricity": energies,
        "Electricity:Plant": with_pump,
        "Electricity:Facility": with_pump,
        **(meters or {}),
    }
    variables.update({(None, meter, "J", "Sum", "Hourly"): values for meter, values in metered.items()})
    t_in, m_dot = 39.0, 2.0
    zone = "Zone Timestep"
    variables.update(
        {
            ("SUPPLY HEATING INLET NODE", "System Node Temperature", "C", "Avg", zone): [t_in] * steps,
            ("SUPPLY HEATING OUTLET NODE", "System Node Temperature", "C", "Avg", zone): [
                t_in + q / (m_dot * CP) for q in _per_step(q_tmhp, steps)
            ],
            ("SUPPLY HEATING OUTLET NODE", "System Node Mass Flow Rate", "kg/s", "Avg", zone): [m_dot] * steps,
            ("SUPPLY HEATING OUTLET NODE", "System Node Specific Heat", "J/kg-K", "Avg", zone): [CP] * steps,
            ("PUMP", "Pump Fluid Heat Gain Rate", "W", "Avg", zone): _per_step(q_pump, steps),
            ("LOAD PROFILE 1", "Plant Load Profile Heat Transfer Rate", "W", "Avg", zone): _per_step(q_load, steps),
        }
    )
    for step in range(steps):
        end = sum(intervals[: step + 1])  # EnergyPlus stamps a step with its end: hour 1, minute 0 ends the first hour
        db.execute("INSERT INTO Time VALUES (?, ?, ?, ?)", (step + 1, end // 60, end % 60, intervals[step]))
    for hour in range(HOURS):
        db.execute("INSERT INTO Time VALUES (?, ?, 0, 60)", (steps + hour + 1, hour + 1))
    for index, ((key, name, units, kind, frequency), values) in enumerate(variables.items(), 1):
        db.execute(
            "INSERT INTO ReportDataDictionary VALUES (?, ?, ?, ?, ?, ?, ?)",
            (index, int(key is None), key, name, units, kind, frequency),
        )
        first = 1 if frequency == zone else steps + 1
        db.executemany(
            "INSERT INTO ReportData (TimeIndex, ReportDataDictionaryIndex, Value) VALUES (?, ?, ?)",
            [(first + i, index, value) for i, value in enumerate(values) if frequency != zone or i != drop_step],
        )
    db.commit()
    db.close()


FAKE_ENERGYPLUS = """\
import os, shutil, sys
from pathlib import Path

canned = Path({canned!r})
if sys.argv[1:] == ["--version"]:
    print("EnergyPlus, Version 24.2.0-fake")
    sys.exit(0)
output = Path(sys.argv[sys.argv.index("-d") + 1])
for name in ("eplusout.sql", "eplusout.end", "eplusout.err"):
    if (canned / name).exists():
        shutil.copy(canned / name, output / name)
if (canned / "plugin.log").exists():
    shutil.copy(canned / "plugin.log", os.environ["TMHP_PLUGIN_LOG"])
sys.exit(int((canned / "returncode").read_text()))
"""


def _fake_energyplus(tmp_path, *, powers, replay_lines, q_tmhp=7200.0, returncode=0, end=None, skip=(), **sql):
    """An ``energyplus`` stand-in that writes a canned design day: SQL, end summary and plugin log.

    ``skip`` names files it leaves out (``eplusout.sql``, ``plugin.log``); ``sql`` goes to ``_write_sql``.
    """
    import stat
    import sys

    canned = tmp_path / "canned"
    canned.mkdir()
    _write_sql(canned / "eplusout.sql", powers=powers, q_tmhp=q_tmhp, **sql)
    (canned / "eplusout.end").write_text(
        end or "EnergyPlus Completed Successfully-- 0 Warning; 0 Severe Errors; Elapsed Time=00hr 00min  1.75sec\n"
    )
    (canned / "eplusout.err").write_text("Program Version,EnergyPlus, Version 24.2.0-fake\n")
    (canned / "plugin.log").write_text(_plugin_log(replay_lines))
    (canned / "returncode").write_text(str(returncode))
    for name in skip:
        (canned / name).unlink()
    exe = tmp_path / "energyplus"
    exe.write_text(f"#!{sys.executable}\n" + FAKE_ENERGYPLUS.format(canned=str(canned)))
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    out = tmp_path / "out"
    out.mkdir()
    return exe, out


RUNNING_HOURS = (0, 1, 12, 23)


def _powers(watts=2000.0, hours=RUNNING_HOURS):
    return [watts if hour in hours else 0.0 for hour in range(HOURS)]


def _smoke(tmp_path, **kwargs):
    """Run the smoke against the fake host; return (error or None, receipt)."""
    import json

    missing_host = kwargs.pop("missing_host", False)
    exe, out = _fake_energyplus(tmp_path, **kwargs)
    if missing_host:
        exe = tmp_path / "no-such-energyplus"
    receipt = tmp_path / "receipt.json"
    try:
        run_smoke.run(exe, out, receipt=receipt)
    except ValueError as err:
        return err, json.loads(receipt.read_text())
    return None, json.loads(receipt.read_text())


@pytest.mark.parametrize("watts", [600.0, 2000.0, 4000.0])
def test_smoke_passes_whatever_the_design_day_totals_and_writes_a_receipt(tmp_path, capsys, solves, watts):
    """No fixed design-day total or peak: any plausible output passes, and the values are printed.

    The receipt (``tmhp-compat/1``) records L0, L1, L2 and L4 as passed and the replay's largest errors.
    """
    from tests.compat.receipt import validate_receipt

    error, receipt = _smoke(tmp_path, powers=_powers(watts), replay_lines=_replay_lines(solves, RUNNING_HOURS))

    assert error is None
    out = capsys.readouterr().out
    assert f"total {watts * 3600 * len(RUNNING_HOURS):.3f} J, peak {watts:.6f} W (printed, not judged)" in out
    assert "replay samples verified: 4 in hours 1–24, 4 converged and running" in out
    assert validate_receipt(receipt) == []
    assert receipt["levels"] == {"L0": "pass", "L1": "pass", "L2": "pass", "L3": "n/a", "L4": "pass"}
    assert receipt["host"]["name"] == "EnergyPlus" and receipt["host"]["version"] == "24.2.0-fake"
    assert (receipt["path"], receipt["scenario"]) == ("python-plugin", "design-day")
    assert receipt["artifact"]["file"] == "plant.idf" and len(receipt["artifact"]["sha256"]) == 64
    assert set(receipt["max_error"]) >= {"E_tot [W]", "Q_loop [W]", "E_meter [W]"}
    assert receipt["verdict"] == {"passed": True, "failures": [], "extra_times_allowed": False}


def test_smoke_fails_when_the_plant_never_runs(tmp_path, solves):
    """A plant that is dispatched but delivers nothing all day fails, whatever the replay says."""
    error, receipt = _smoke(
        tmp_path, powers=[0.0] * HOURS, replay_lines=_replay_lines(solves, range(HOURS), kind="off"), q_tmhp=0.0
    )

    assert error is not None and "never ran" in str(error)
    assert receipt["levels"]["L4"] == "fail"
    assert receipt["levels"]["L2"] == "fail"  # no converged, running call among the samples
    assert any("never ran" in note for note in receipt["notes"])


def test_smoke_fails_a_replay_mismatch(tmp_path, solves):
    """A sampled solve whose logged result native TMHP does not reproduce fails L2, with the difference."""
    import json

    lines = _replay_lines(solves, RUNNING_HOURS)
    entry = json.loads(lines[2].removeprefix("[replay] "))
    entry["result"]["E_tot [W]"] *= 1 + 1e-6
    lines[2] = "[replay] " + json.dumps(entry)

    error, receipt = _smoke(tmp_path, powers=_powers(), replay_lines=lines)

    assert error is not None and "replay entry 3" in str(error)
    assert receipt["levels"]["L2"] == "fail"
    (failure,) = receipt["verdict"]["failures"]
    assert (failure["kind"], failure["column"], failure["time"]) == ("mismatch", "E_tot [W]", 12 * 3600.0)


def test_smoke_fails_loop_heat_that_does_not_follow_from_the_call(tmp_path, solves):
    """Logged loop heat that native ``delivered_heat_and_power`` does not give fails L4, not L2."""
    import json

    lines = _replay_lines(solves, RUNNING_HOURS)
    entry = json.loads(lines[1].removeprefix("[replay] "))
    entry["delivered"]["result"]["Q_loop [W]"] *= 0.5
    lines[1] = "[replay] " + json.dumps(entry)

    error, receipt = _smoke(tmp_path, powers=_powers(), replay_lines=lines)

    assert error is not None and "Q_loop" in str(error)
    assert (receipt["levels"]["L2"], receipt["levels"]["L4"]) == ("pass", "fail")
    assert any("Q_loop" in note for note in receipt["notes"])


def test_smoke_fails_an_hour_the_plant_ran_without_a_sample(tmp_path, solves):
    """Every hour with metered electricity has a replayed sample: the samples span the day."""
    error, receipt = _smoke(tmp_path, powers=_powers(), replay_lines=_replay_lines(solves, RUNNING_HOURS[:-1]))

    assert error is not None and "hours [24]" in str(error)
    assert receipt["levels"]["L4"] == "fail"


def test_smoke_fails_without_a_converged_running_sample(tmp_path, solves):
    """Replayed off rows alone do not show the cycle in the embedded interpreter: L2 needs a running one."""
    error, receipt = _smoke(tmp_path, powers=_powers(), replay_lines=_replay_lines(solves, RUNNING_HOURS, kind="off"))

    assert error is not None and "converged, running" in str(error)
    assert receipt["levels"]["L2"] == "fail"


def test_smoke_fails_a_peak_above_the_nameplate_electric_input(tmp_path, solves):
    """A metered peak above what the machine draws at its rating point is not plausible."""
    error, receipt = _smoke(tmp_path, powers=_powers(9000.0), replay_lines=_replay_lines(solves, RUNNING_HOURS))

    assert error is not None and "nameplate electric input" in str(error)
    assert receipt["levels"]["L4"] == "fail"


@pytest.mark.parametrize("q_tmhp", [0.0, 3600.0, 7400.0])
def test_smoke_fails_a_loop_whose_heat_does_not_balance(tmp_path, solves, q_tmhp):
    """The heat EnergyPlus records across the TMHP component plus the pump's must equal the load's."""
    error, receipt = _smoke(
        tmp_path, powers=_powers(), replay_lines=_replay_lines(solves, RUNNING_HOURS), q_tmhp=q_tmhp
    )

    assert error is not None and "loop energy balance" in str(error)
    assert receipt["levels"]["L4"] == "fail"


def test_smoke_judges_nothing_more_when_energyplus_fails(tmp_path, solves):
    """A run EnergyPlus ends with an error fails L1; the levels it did not reach are not passed."""
    error, receipt = _smoke(
        tmp_path,
        powers=_powers(),
        replay_lines=_replay_lines(solves, RUNNING_HOURS),
        returncode=1,
        end="EnergyPlus Terminated--Fatal Error Detected. 0 Warning; 1 Severe Errors\n",
    )

    assert error is not None and "exited with 1" in str(error)
    assert receipt["levels"] == {"L0": "pass", "L1": "fail", "L2": "fail", "L3": "n/a", "L4": "fail"}


def test_smoke_fails_a_warning(tmp_path, solves):
    """The design day must finish without a single EnergyPlus warning."""
    error, receipt = _smoke(
        tmp_path,
        powers=_powers(),
        replay_lines=_replay_lines(solves, RUNNING_HOURS),
        end="EnergyPlus Completed Successfully-- 1 Warning; 0 Severe Errors; Elapsed Time=00hr 00min  1.75sec\n",
    )

    assert error is not None and "1 Warning" in str(error)
    assert receipt["levels"]["L1"] == "fail"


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


@pytest.mark.parametrize(
    ("meter", "plugin", "pump", "offset"),
    [
        ("Heating:Electricity", True, False, 1.0),
        ("Heating:Electricity", True, False, -1.0),
        ("Electricity:Plant", True, True, -1.0),
        ("Electricity:Facility", True, True, 1.0),
        ("Electricity:Plant", False, True, 0.0),
        ("Electricity:Facility", True, False, 0.0),
    ],
    ids=["heating-above", "heating-below", "plant-below", "facility-above", "plant-pump-only", "facility-no-pump"],
)
def test_smoke_fails_a_meter_that_does_not_hold_the_plugin_energy(tmp_path, solves, meter, plugin, pump, offset):
    """``Heating:Electricity`` holds exactly the plugin's hourly energy; the plant and facility meters exactly it
    plus the pump's electricity (L4): a meter missing either fails, even when the other is larger."""
    powers = _powers()
    values = [(p * 3600 if plugin else 0.0) + (PUMP_W * 3600 if pump else 0.0) for p in powers]
    values[0] += offset
    error, receipt = _smoke(
        tmp_path, powers=powers, replay_lines=_replay_lines(solves, RUNNING_HOURS), meters={meter: values}
    )

    assert error is not None and f"the {meter} meter" in str(error)
    assert receipt["levels"]["L4"] == "fail"
    assert receipt["levels"]["L2"] == "pass"


@pytest.mark.parametrize(
    "sql",
    [{"meters": {"Electricity:Facility": []}}, {"pump_electricity": []}],
    ids=["facility-meter", "pump-electricity"],
)
def test_smoke_fails_a_missing_meter(tmp_path, solves, sql):
    """A meter, or the pump's electricity, that the sample asks for but EnergyPlus did not write fails L4."""
    error, receipt = _smoke(tmp_path, powers=_powers(), replay_lines=_replay_lines(solves, RUNNING_HOURS), **sql)

    assert error is not None and ("Electricity:Facility" in str(error) or "Pump Electricity Energy" in str(error))
    assert receipt["levels"]["L4"] == "fail"


def test_the_sample_meters_its_energy_as_the_smoke_expects():
    """The IDF declares the energy global ``Metered`` on Electricity, Plant, Heating and asks for each meter checked."""
    from pathlib import Path

    idf = (Path(run_smoke.__file__).with_name("plant.idf")).read_text()
    (metered,) = re.findall(r"^PythonPlugin:OutputVariable, [^,]+, tmhp_E_cmp_J, Metered, (.*);$", idf, re.MULTILINE)
    assert [field.strip() for field in metered.split(",")][:5] == [
        "SystemTimestep",
        "J",
        "Electricity",
        "Plant",
        "Heating",
    ]
    requested = re.findall(r"^Output:Meter, ([^,]+), Hourly;$", idf, re.MULTILINE)
    assert requested == list(run_smoke.METERS)
    key, variable = run_smoke.PUMP_ELECTRICITY
    assert re.findall(rf"^Output:Variable, (\w+), {variable}, Hourly;$", idf, re.MULTILINE | re.IGNORECASE) == ["Pump"]
    assert re.search(rf"^Pump:VariableSpeed, {key}, ", idf, re.MULTILINE | re.IGNORECASE)


def test_smoke_fails_hourly_joules_that_are_not_watts_times_an_hour(tmp_path, solves):
    """The summed J and the averaged W of each hour must agree (J = W × 3600 s)."""
    error, receipt = _smoke(
        tmp_path, powers=_powers(), replay_lines=_replay_lines(solves, RUNNING_HOURS), energy_error_hour=13
    )

    assert error is not None and "Hour 13" in str(error)
    assert receipt["levels"]["L4"] == "fail"


@pytest.mark.parametrize(("imbalance", "passes"), [(0.009, True), (-0.009, True), (0.011, False), (-0.011, False)])
def test_smoke_loop_balance_tolerance_is_one_percent_of_the_load(tmp_path, solves, imbalance, passes):
    """The loop balance passes within ±1 % of the day's load and fails outside it."""
    error, receipt = _smoke(
        tmp_path,
        powers=_powers(),
        replay_lines=_replay_lines(solves, RUNNING_HOURS),
        q_tmhp=7200.0 + 8000.0 * imbalance,
    )

    assert (error is None) == passes
    assert receipt["levels"]["L4"] == ("pass" if passes else "fail")


def test_smoke_loop_balance_weights_each_timestep_by_its_length(tmp_path, solves):
    """Steps of 5 and 15 minutes: the heat balances in joules though the rates alone would not (±2.5 %)."""
    steps = HOURS * STEPS
    intervals = [15 if step % 2 == 0 else 5 for step in range(steps)]
    # 200 W short in the long steps, 600 W over in the short ones: 0 J over the day.
    q_tmhp = [7200.0 - 200.0 if step % 2 == 0 else 7200.0 + 600.0 for step in range(steps)]

    error, receipt = _smoke(
        tmp_path,
        powers=_powers(),
        replay_lines=_replay_lines(solves, RUNNING_HOURS),
        q_tmhp=q_tmhp,
        intervals=intervals,
    )

    assert error is None
    assert any("(+0.000%)" in note for note in receipt["notes"])


def test_smoke_loop_balance_fails_rates_that_balance_only_unweighted(tmp_path, solves):
    """Steps of 5 and 15 minutes: rates that cancel step by step leave 1.9 % of the load unbalanced in joules."""
    steps = HOURS * STEPS
    intervals = [15 if step % 2 == 0 else 5 for step in range(steps)]
    q_tmhp = [7200.0 + 300.0 if step % 2 == 0 else 7200.0 - 300.0 for step in range(steps)]

    error, receipt = _smoke(
        tmp_path,
        powers=_powers(),
        replay_lines=_replay_lines(solves, RUNNING_HOURS),
        q_tmhp=q_tmhp,
        intervals=intervals,
    )

    assert error is not None and "+1.875%" in str(error)
    assert receipt["levels"]["L4"] == "fail"


def test_smoke_loop_balance_needs_distinct_clock_times(tmp_path, solves, monkeypatch):
    """Two timesteps reported at one clock time are not one design day, even when the lengths add up."""
    import sqlite3

    exe, out = _fake_energyplus(tmp_path, powers=_powers(), replay_lines=_replay_lines(solves, RUNNING_HOURS))
    db = sqlite3.connect(tmp_path / "canned" / "eplusout.sql")
    db.execute("UPDATE Time SET Hour = 0, Minute = 10 WHERE TimeIndex = 2")
    db.commit()
    db.close()

    with pytest.raises(ValueError, match="clock time"):
        run_smoke.run(exe, out)


@pytest.mark.parametrize("column", ["Hour", "Minute", "Interval"])
def test_smoke_loop_balance_fails_a_missing_clock_value_with_a_receipt(tmp_path, solves, column):
    """A timestep without its clock time or length fails L4, and the receipt is still written."""
    import json
    import sqlite3

    exe, out = _fake_energyplus(tmp_path, powers=_powers(), replay_lines=_replay_lines(solves, RUNNING_HOURS))
    db = sqlite3.connect(tmp_path / "canned" / "eplusout.sql")
    db.execute(f"UPDATE Time SET {column} = NULL WHERE TimeIndex = 30")
    db.commit()
    db.close()
    receipt = tmp_path / "receipt.json"

    with pytest.raises(ValueError, match="clock time or length"):
        run_smoke.run(exe, out, receipt=receipt)
    assert json.loads(receipt.read_text())["levels"]["L4"] == "fail"


def test_smoke_loop_balance_fails_a_clock_time_that_is_not_a_number(tmp_path, solves):
    """A minute SQLite would read as 0 at a full hour is still not a clock time."""
    import sqlite3

    exe, out = _fake_energyplus(tmp_path, powers=_powers(), replay_lines=_replay_lines(solves, RUNNING_HOURS))
    db = sqlite3.connect(tmp_path / "canned" / "eplusout.sql")
    db.execute("UPDATE Time SET Minute = 'bad' WHERE TimeIndex = 6")  # ends at 01:00
    db.commit()
    db.close()

    with pytest.raises(ValueError, match="clock time or length"):
        run_smoke.run(exe, out)


@pytest.mark.parametrize("time_index", [10, HOURS * STEPS + 3], ids=["zone-timestep", "hourly"])
def test_smoke_fails_an_observation_that_is_not_a_number_with_a_receipt(tmp_path, solves, time_index):
    """A text value in the SQL output fails L4, and the receipt is still written."""
    import json
    import sqlite3

    exe, out = _fake_energyplus(tmp_path, powers=_powers(), replay_lines=_replay_lines(solves, RUNNING_HOURS))
    db = sqlite3.connect(tmp_path / "canned" / "eplusout.sql")
    db.execute("UPDATE ReportData SET Value = 'x' WHERE TimeIndex = ?", (time_index,))
    db.commit()
    db.close()
    receipt = tmp_path / "receipt.json"

    with pytest.raises(ValueError, match="L4"):
        run_smoke.run(exe, out, receipt=receipt)
    assert json.loads(receipt.read_text())["levels"]["L4"] == "fail"


def test_smoke_loop_balance_needs_the_whole_day(tmp_path, solves):
    """A timestep missing from every loop series is not a balanced day."""
    error, receipt = _smoke(tmp_path, powers=_powers(), replay_lines=_replay_lines(solves, RUNNING_HOURS), drop_step=70)

    assert error is not None and "86400" in str(error)
    assert receipt["levels"]["L4"] == "fail"


@pytest.mark.parametrize(
    ("skip", "failed"),
    [(("eplusout.sql",), {"L4"}), (("plugin.log",), {"L0", "L2", "L4"})],
    ids=["no-sql", "no-plugin-log"],
)
def test_smoke_writes_a_receipt_when_an_output_is_missing(tmp_path, solves, skip, failed):
    """A missing SQL output or plugin log fails its levels and still leaves a receipt."""
    error, receipt = _smoke(tmp_path, powers=_powers(), replay_lines=_replay_lines(solves, RUNNING_HOURS), skip=skip)

    assert error is not None
    assert {level for level, status in receipt["levels"].items() if status == "fail"} == failed


def test_smoke_writes_a_receipt_when_energyplus_cannot_start(tmp_path, solves):
    """An executable that does not start fails L1 and the levels after it, with a receipt."""
    error, receipt = _smoke(
        tmp_path, powers=_powers(), replay_lines=_replay_lines(solves, RUNNING_HOURS), missing_host=True
    )

    assert error is not None and "could not start" in str(error)
    assert receipt["levels"] == {"L0": "fail", "L1": "fail", "L2": "fail", "L3": "n/a", "L4": "fail"}
    assert receipt["host"]["version"] == "unknown"


def test_smoke_fails_a_sample_without_a_steady_result(tmp_path, solves):
    """A ``[replay]`` line that lacks a steady result the plugin acts on is a damaged line: L2 fails."""
    import json

    lines = _replay_lines(solves, RUNNING_HOURS)
    entry = json.loads(lines[0].removeprefix("[replay] "))
    entry["result"].pop("converged")
    lines[0] = "[replay] " + json.dumps(entry)

    error, receipt = _smoke(tmp_path, powers=_powers(), replay_lines=lines)

    assert error is not None and "replay line 1" in str(error)
    assert receipt["levels"]["L2"] == "fail"
    assert receipt["verdict"] is None


def test_smoke_fails_a_sample_without_its_loop_heat_in_l4_only(tmp_path, solves):
    """A sample without its loop heat fails L4; the steady comparison of every sample still stands (L2)."""
    import json

    lines = _replay_lines(solves, RUNNING_HOURS)
    entry = json.loads(lines[0].removeprefix("[replay] "))
    entry["delivered"]["result"].pop("Q_loop [W]")
    lines[0] = "[replay] " + json.dumps(entry)

    error, receipt = _smoke(tmp_path, powers=_powers(), replay_lines=lines)

    assert error is not None and "Q_loop" in str(error)
    assert (receipt["levels"]["L2"], receipt["levels"]["L4"]) == ("pass", "fail")
    assert receipt["verdict"]["passed"] is True


def test_running_needs_finite_heat_and_electricity():
    """An infinite heat or electricity is no running cycle, even when native TMHP gives the same."""
    entry = {
        "result": {
            "converged": True,
            "failure_reason": "none",
            "Q_ref_tank [W]": 7000.0,
            "E_tot [W]": 1600.0,
            "E_cmp [W]": 1500.0,
        }
    }
    assert run_smoke._is_running(entry)
    for key in ("Q_ref_tank [W]", "E_tot [W]", "E_cmp [W]"):
        for value in (float("inf"), float("nan"), 0.0):
            assert not run_smoke._is_running({"result": {**entry["result"], key: value}})


def test_smoke_judges_the_running_cycle_by_its_solve(tmp_path, solves):
    """Corrupt loop heat on the only running sample fails L4; the steady solve still shows a running cycle (L2)."""
    import json

    lines = [*_replay_lines(solves, (0, 1, 12), kind="off"), *_replay_lines(solves, (23,))]
    entry = json.loads(lines[3].removeprefix("[replay] "))
    entry["delivered"]["result"]["Q_loop [W]"] = 0.0
    lines[3] = "[replay] " + json.dumps(entry)

    error, receipt = _smoke(tmp_path, powers=_powers(), replay_lines=lines)

    assert error is not None
    assert (receipt["levels"]["L2"], receipt["levels"]["L4"]) == ("pass", "fail")


def test_smoke_receipt_has_no_verdict_without_samples(tmp_path, solves):
    """No sample compared is no comparison: the receipt carries no passing verdict."""
    error, receipt = _smoke(tmp_path, powers=_powers(), replay_lines=[])

    assert error is not None and "No [replay] lines" in str(error)
    assert receipt["levels"]["L2"] == "fail"
    assert receipt["verdict"] is None
