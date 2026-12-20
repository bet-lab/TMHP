"""The OpenModelica host driver (OMSimulator): the Lua script it writes and how it reads the result file."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import scipy.io

from .hosts.openmodelica.run import (
    COLUMN_MAP,
    MODEL,
    TEMPLATE,
    UNRECORDED,
    blocked_reason,
    l0_status,
    l3_status,
    read_mat_result,
    render_script,
    simulate_status,
    until_refusal,
)
from .scenarios import INPUTS, OUTPUTS_EXACT, OUTPUTS_REAL, SCENARIOS


def test_render_script_sets_grid_and_parameters():
    """The script runs the scenario's grid, sets every parameter, and wires every input from the table."""
    script = render_script(
        TEMPLATE.read_text(),
        fmu=Path("TmhpAshpbSlave.fmu"),
        model_name=MODEL,
        scenario=SCENARIOS["S1"],
        inputs_csv=Path("in-S1.csv"),
        result_file=Path("out.csv"),
    )
    assert f'oms_setStopTime("{MODEL}", 172800)' in script
    assert f'oms_setFixedStepSize("{MODEL}.root", 900)' in script
    assert f'oms_setLoggingInterval("{MODEL}", 900)' in script
    assert f'oms_setResultFile("{MODEL}", "out.csv")' in script
    assert f'oms_addSubModel("{MODEL}.root.fmu", "TmhpAshpbSlave.fmu")' in script
    assert f'oms_addSubModel("{MODEL}.root.inp", "in-S1.csv")' in script
    for name, value in (("hp_capacity", "12000"), ("T_tank_w_init", "50"), ("T_sur", "15")):
        assert f'oms_setReal("{MODEL}.root.fmu.{name}", {value})' in script
    assert f'oms_setString("{MODEL}.root.fmu.ref", "R1234yf")' in script
    for name in INPUTS:
        assert f'oms_addConnection("{MODEL}.root.inp.{name}", "{MODEL}.root.fmu.{name}")' in script
    assert "@" not in script  # every placeholder filled


def test_column_map_covers_every_output_and_input():
    """Every output the host can record and every delivered input map to a standard name."""
    mapped = set(COLUMN_MAP.values())
    assert set(OUTPUTS_REAL) | set(INPUTS) <= mapped
    assert set(OUTPUTS_EXACT) - set(UNRECORDED) <= mapped
    assert UNRECORDED == ("failure_reason",)  # OMSimulator does not store String signals
    assert all(host.startswith(f"{MODEL}.root.fmu.") for host in COLUMN_MAP)


#: OMSimulator 2.1.3 console lines: the driver's status echo, and the info OMSimulator logs on fmi2Discard
#: (ComponentFMUCS::stepUntil, v2.1.3).
SIMULATED = "tmhp-compat addSubModel fmu status 0\ntmhp-compat simulate status 0\n"
DISCARDED = 'info:    fmi2_doStep discarded for FMU "m.root.fmu"\n'
#: Spike run 4 (OMSimulator 2.1.3 given the FMI 3.0 archive); the first letters of the message are cut there.
FMI3_REFUSED = (
    'warning: invalid "modeldescription.xml" detected in file "TmhpAshpbFmi3Slave.fmu" at line: 2 column: 250, '
    "attribute 'fmiVersion' has value '3.0' that does not match its #FIXED value '2.0'\n"
    'warning: "modeldescription.xml" does not conform to the FMI-2.0 standard schema\n'
    "error:   [NewComponent] upported FMI version: \n"
    "error:   [oms_RunFile] simulate.lua:9: oms_addSubModel(m.root.fmu,TmhpAshpbFmi3Slave.fmu) failed\n"
)


def test_simulate_status_reads_the_echo_of_the_script():
    """The script echoes every OMSimulator status; ``None`` when ``oms_simulate`` was never reached."""
    assert simulate_status(SIMULATED) == 0
    assert simulate_status(SIMULATED.replace("simulate status 0", "simulate status 3")) == 3
    assert simulate_status("tmhp-compat addSubModel fmu status 3\n") is None


def test_l0_needs_the_archive_loaded_without_a_schema_complaint():
    """L0: OMSimulator's own modelDescription check is silent and the submodel loads."""
    assert l0_status(SIMULATED) == "pass"
    assert l0_status(FMI3_REFUSED + "tmhp-compat addSubModel fmu status 3\n") == "fail"
    assert l0_status('warning: "modeldescription.xml" does not conform\n' + SIMULATED) == "fail"


def _result(times: list[float], t_tank_w: list[float]) -> pd.DataFrame:
    """A result table under the standard names, every output but ``T_tank_w`` held constant."""
    n = len(times)
    others = {name: [0.0] * n for name in OUTPUTS_REAL if name != "T_tank_w"}
    return pd.DataFrame({"time": times, **others, "T_tank_w": t_tank_w, "hp_is_on": [0] * n, "converged": [1] * n})


#: S3 as OMSimulator 2.1.3 records it (run 50012818064): two rows at the refusal time, then rows at the end of
#: the refused step, where it sets its stop time, repeating the outputs the FMU kept.
STOPPED = _result([9900.0, 10800.0, 10800.0, 11700.0, 11700.0], [54.4, 54.3, 54.3, 54.3, 54.3])


def test_l3_reads_the_discard_and_the_early_stop():
    """S3: OMSimulator logs the discard, stops the run at the refused step, and simulate still returns ok."""
    s3 = SCENARIOS["S3"]
    assert l3_status(s3, console=DISCARDED + SIMULATED, table=STOPPED) == "pass"
    assert l3_status(s3, console=DISCARDED + SIMULATED, table=STOPPED.iloc[:3]) == "pass"  # no rows past it
    ran_on = _result([10800.0, 21600.0], [54.3, 54.3])
    assert l3_status(s3, console=DISCARDED + SIMULATED, table=ran_on) == "fail"
    assert l3_status(s3, console=SIMULATED, table=STOPPED) == "fail"  # no discard
    errored = DISCARDED + SIMULATED.replace("simulate status 0", "simulate status 3")
    assert l3_status(s3, console=errored, table=STOPPED) == "fail"
    assert l3_status(s3, console=DISCARDED + SIMULATED, table=None) == "fail"  # no result file
    assert l3_status(SCENARIOS["S1"], console=SIMULATED, table=None) == "n/a"


def test_l3_fails_when_the_refused_step_changed_an_output():
    """A refused step keeps the outputs of the refusal time; every row OMSimulator writes after it repeats them."""
    s3 = SCENARIOS["S3"]
    for row, column, value in ((4, "T_tank_w", 54.2), (3, "hp_is_on", 1), (3, "E_tot", 1.0)):
        changed = STOPPED.copy()
        changed.loc[row, column] = value
        assert l3_status(s3, console=DISCARDED + SIMULATED, table=changed) == "fail", column


def test_until_refusal_drops_the_rows_of_the_refused_step():
    """L2 compares the rows up to the refusal time; scenarios without a refusal keep every row."""
    assert until_refusal(STOPPED, SCENARIOS["S3"])["time"].tolist() == [9900.0, 10800.0, 10800.0]
    assert until_refusal(STOPPED, SCENARIOS["S1"]).equals(STOPPED)


def test_blocked_reason_quotes_the_refused_fmi_version():
    """OMSimulator 2.1.3 refuses FMI 3.0 archives; the receipt quotes its message instead of a failure."""
    reason = blocked_reason(FMI3_REFUSED)
    assert reason is not None and "upported FMI version" in reason
    assert blocked_reason(SIMULATED) is None


def test_render_coupled_script_wires_the_weather_reader_both_ways():
    """Weather drives T0 and RH_out, the table drives the draw and supply water, E_tot goes back to Modelica."""
    from .hosts.openmodelica.run import COUPLED_TEMPLATE, render_coupled_script

    script = render_coupled_script(
        COUPLED_TEMPLATE.read_text(),
        fmu=Path("TmhpAshpbSlave.fmu"),
        weather_fmu=Path("TmhpBuildingsWeather.fmu"),
        model_name=MODEL,
        scenario=SCENARIOS["S1"],
        inputs_csv=Path("table.csv"),
        result_file=Path("out.csv"),
    )
    root = f"{MODEL}.root"
    assert f'oms_addSubModel("{root}.wea", "TmhpBuildingsWeather.fmu")' in script
    for source, target in (
        ("wea.T0", "fmu.T0"),
        ("wea.RH_out", "fmu.RH_out"),
        ("inp.dhw_draw", "fmu.dhw_draw"),
        ("inp.T_sup_w", "fmu.T_sup_w"),
        ("fmu.E_tot", "wea.E_tot"),
    ):
        assert f'oms_addConnection("{root}.{source}", "{root}.{target}")' in script
    assert f'"{root}.inp.T0"' not in script
    assert f'oms_setStopTime("{MODEL}", 172800)' in script
    assert "@" not in script


def test_expected_energy_lags_one_step():
    """The Modelica integrator sees E_tot of the step just finished, so the last step's power is not in it."""
    import pandas as pd

    from .hosts.openmodelica.run import expected_energy

    reference = pd.DataFrame({"time": [0.0, 900.0, 1800.0, 2700.0], "E_tot": [0.0, 1000.0, 2000.0, 4000.0]})
    assert expected_energy(reference, step_s=900.0) == 900.0 * (0.0 + 1000.0 + 2000.0)


def test_delivered_inputs_take_the_last_row_of_each_step():
    """OMSimulator writes a row before and a row after it sets the inputs; the step ran on the second one."""
    from .hosts.openmodelica.run import delivered_inputs

    s1 = SCENARIOS["S1"]
    table = pd.DataFrame(
        {
            "time": [0.0, 900.0, 900.0, 1800.0, 1800.0, s1.stop_s, s1.stop_s],
            "T0": [-12.2, -12.2, -12.25, -12.25, -12.3, -11.0, -11.1],
            "RH_out": [0.73] * 7,
            "dhw_draw": [0.0] * 7,
            "T_sup_w": [10.0] * 7,
            "E_tot": [0.0] * 7,
        }
    )
    delivered = delivered_inputs(table, s1)
    assert list(delivered.columns) == ["time", *INPUTS]
    assert delivered["time"].tolist() == [0.0, 900.0, 1800.0]  # the stop time starts no step
    assert delivered["T0"].tolist() == [-12.2, -12.25, -12.3]


def test_l4_needs_inputs_in_range_and_the_energy_of_the_integrator():
    """L4: the delivered inputs are in their units, and Modelica's integral of E_tot matches the reference."""
    from .hosts.openmodelica.run import l4_status

    expected = 2.7e7
    assert l4_status([], energy=expected * (1 + 5e-7), expected=expected) == "pass"
    assert l4_status([], energy=expected * (1 + 2e-6), expected=expected) == "fail"
    assert (
        l4_status(["T0 = 260.95 at t = 0.0 s is outside [-60.0, 60.0] °C"], energy=expected, expected=expected)
        == "fail"
    )
    assert l4_status([], energy=None, expected=expected) == "fail"
    assert l4_status([], energy=float("nan"), expected=expected) == "fail"


#: The calls of a short script, by the names they echo.
CALLS = ("addSubModel fmu", "initialize", "simulate", "terminate", "delete")


def _echo(calls: tuple[str, ...], failed: dict[str, int] | None = None) -> str:
    """The console of a script whose ``calls`` echoed their status: 0, or the one ``failed`` gives."""
    return "".join(f"tmhp-compat {call} status {(failed or {}).get(call, 0)}\n" for call in calls)


CLEAN = _echo(CALLS)


@pytest.mark.parametrize("coupled", [False, True], ids=["fmu", "buildings"])
def test_script_calls_lists_every_call_of_the_rendered_script(coupled):
    """The calls the driver expects to see echoed are read from the script it wrote, in order."""
    from .hosts.openmodelica.run import COUPLED_TEMPLATE, render_coupled_script, script_calls

    common = {"fmu": Path("f.fmu"), "model_name": MODEL, "scenario": SCENARIOS["S1"]}
    paths = {"inputs_csv": Path("in.csv"), "result_file": Path("out.csv")}
    if coupled:
        script = render_coupled_script(COUPLED_TEMPLATE.read_text(), weather_fmu=Path("w.fmu"), **common, **paths)
    else:
        script = render_script(TEMPLATE.read_text(), **common, **paths)
    calls = script_calls(script)
    assert calls[0] == "setCommandLineOption"
    assert calls[-4:] == ("initialize", "simulate", "terminate", "delete")
    assert len(calls) == script.count("\nstep(")
    assert {"set T_sur", "addConnection fmu.T0"} <= set(calls)


@pytest.mark.parametrize("coupled", [False, True], ids=["fmu", "buildings"])
def test_script_sets_the_parameters_between_instantiate_and_initialize(coupled):
    """OMSimulator 2.1.3 drops a String parameter set before ``oms_instantiate`` (status ok, start value kept)."""
    from .hosts.openmodelica.run import COUPLED_TEMPLATE, render_coupled_script, script_calls

    common = {"fmu": Path("f.fmu"), "model_name": MODEL, "scenario": SCENARIOS["S1"]}
    paths = {"inputs_csv": Path("in.csv"), "result_file": Path("out.csv")}
    if coupled:
        script = render_coupled_script(COUPLED_TEMPLATE.read_text(), weather_fmu=Path("w.fmu"), **common, **paths)
    else:
        script = render_script(TEMPLATE.read_text(), **common, **paths)
    calls = script_calls(script)
    for name in SCENARIOS["S1"].parameters:
        assert calls.count(f"set {name}") == 1, name
        assert calls.index("instantiate") < calls.index(f"set {name}") < calls.index("initialize"), name


def test_l1_needs_every_call_ok_results_and_a_clean_exit():
    """L1: results written, every call of the script echoed ok, and OMSimulator exited with 0."""
    from .hosts.openmodelica.run import l1_status

    assert l1_status(CLEAN, returncode=0, produced=True, calls=CALLS) == "pass"
    assert l1_status(CLEAN, returncode=1, produced=True, calls=CALLS) == "fail"
    assert l1_status(_echo(CALLS, {"terminate": 3}), returncode=0, produced=True, calls=CALLS) == "fail"
    assert l1_status(_echo(CALLS, {"delete": 3}), returncode=0, produced=True, calls=CALLS) == "fail"
    assert l1_status(_echo(CALLS[:-2]), returncode=0, produced=True, calls=CALLS) == "fail"  # never terminated
    assert l1_status(_echo(CALLS[:1] + CALLS[2:]), returncode=0, produced=True, calls=CALLS) == "fail"  # one silent
    assert l1_status(CLEAN, returncode=0, produced=False, calls=CALLS) == "fail"


@pytest.mark.parametrize("returncode", [-11, -6])
def test_l1_excuses_a_crash_after_every_call_returned_ok(returncode):
    """SIGSEGV or SIGABRT after every call echoed ok is the known exit crash: L1 passes, and a note names it."""
    from .hosts.openmodelica.run import exit_crash_note, l1_status

    assert l1_status(CLEAN, returncode=returncode, produced=True, calls=CALLS) == "pass"
    note = exit_crash_note(CLEAN, returncode, CALLS)
    assert note is not None
    assert {-11: "SIGSEGV", -6: "SIGABRT"}[returncode] in note
    assert "oms_delete" in note


@pytest.mark.parametrize(
    ("console", "returncode", "produced"),
    [
        (_echo(CALLS[:-1]), -11, True),  # died before oms_delete returned
        (_echo(CALLS, {"delete": 3}), -11, True),
        (_echo(CALLS, {"terminate": 3}), -11, True),
        (_echo(CALLS[:1] + CALLS[2:]), -11, True),  # initialize echoed nothing
        (CLEAN, -9, True),  # killed (SIGKILL), not the exit crash
        (CLEAN, -15, True),  # stopped (SIGTERM)
        (CLEAN, 1, True),  # an exit code, not a signal
        (CLEAN, -11, False),  # no results
    ],
    ids=[
        "before-delete",
        "delete-failed",
        "terminate-failed",
        "a-call-silent",
        "sigkill",
        "sigterm",
        "exit-code",
        "no-results",
    ],
)
def test_l1_still_fails_a_crash_that_is_not_after_a_clean_run(console, returncode, produced):
    """Only SIGSEGV or SIGABRT after every call echoed ok is excused; anything else still fails L1, without a note."""
    from .hosts.openmodelica.run import exit_crash_note, l1_status

    assert l1_status(console, returncode=returncode, produced=produced, calls=CALLS) == "fail"
    if produced:
        assert exit_crash_note(console, returncode, CALLS) is None


def write_om_mat(
    path: Path,
    table: pd.DataFrame,
    *,
    parameters: dict[str, float] | None = None,
    aliases: dict[str, str] | None = None,
    aclass: tuple[str, ...] = ("Atrajectory", "1.1", "", "binTrans"),
) -> None:
    """``table`` (a ``time`` column first) as OpenModelica's MAT v4 result, laid out as OMSimulator 2.1.3 writes
    it: names one per column, ``dataInfo`` 4 × n, parameters in ``data_1``, signals in ``data_2`` (one row per
    signal), and each ``aliases`` name pointing at its signal negated."""
    signals = [name for name in table.columns if name != "time"]
    parameters = parameters or {}
    aliases = aliases or {}
    names = ["time", *signals, *parameters, *aliases]
    width = max(len(name) for name in names)
    chars = np.ascontiguousarray(np.array([list(name.ljust(width)) for name in names]).T)
    info = np.zeros((4, len(names)), dtype=np.int32)
    info[3] = -1
    info[:2, 0] = (0, 1)
    for k, _ in enumerate(signals, start=1):
        info[:2, k] = (2, k + 1)
    for k, _ in enumerate(parameters, start=1):
        info[:2, len(signals) + k] = (1, k + 1)
    for k, signal in enumerate(aliases.values(), start=1):
        info[:2, len(signals) + len(parameters) + k] = (2, -(signals.index(signal) + 2))
    times = table["time"].to_numpy(dtype=float)
    span = [times[0], times[-1]] if len(times) else [0.0, 0.0]
    data_1 = np.array([span, *([value, value] for value in parameters.values())], dtype=float)
    data_2 = np.array([times, *(table[name].to_numpy(dtype=float) for name in signals)], dtype=float)
    width_a = max(len(row) for row in aclass)
    scipy.io.savemat(
        path,
        {
            "Aclass": np.array([list(row.ljust(width_a)) for row in aclass]),
            "name": chars,
            "description": np.array([[" "] * len(names)]),
            "dataInfo": info,
            "data_1": data_1,
            "data_2": data_2.reshape(len(names) - len(parameters) - len(aliases), len(times)),
        },
        format="4",
    )


def test_read_mat_result_decodes_signals_parameters_and_aliases(tmp_path):
    """Signals at full precision, a parameter held over the run, and an alias as its signal negated."""
    path = tmp_path / "r.mat"
    table = pd.DataFrame({"time": [0.0, 900.0, 900.0], "m.root.fmu.T_tank_w": [50.0, 64.97948105756836, 0.1 + 0.2]})
    write_om_mat(
        path, table, parameters={"m.root.fmu.hp_capacity": 12000.0}, aliases={"m.root.wea.neg": "m.root.fmu.T_tank_w"}
    )
    decoded = read_mat_result(path)
    assert decoded is not None
    assert list(decoded.columns) == ["time", "m.root.fmu.T_tank_w", "m.root.fmu.hp_capacity", "m.root.wea.neg"]
    assert decoded["m.root.fmu.T_tank_w"].tolist() == [50.0, 64.97948105756836, 0.1 + 0.2]
    assert decoded["m.root.fmu.hp_capacity"].tolist() == [12000.0] * 3
    assert decoded["m.root.wea.neg"].tolist() == [-50.0, -64.97948105756836, -(0.1 + 0.2)]


@pytest.mark.parametrize(
    "damage", ["missing", "empty", "not_mat", "other_class", "row_out_of_range", "no_parameter_values", "twice"]
)
def test_read_mat_result_gives_none_for_a_file_it_cannot_read(tmp_path, damage):
    """No result rather than an exception: L1 then fails in a receipt."""
    path = tmp_path / "r.mat"
    table = pd.DataFrame({"time": [0.0, 900.0], "m.root.fmu.T_tank_w": [50.0, 51.0]})
    if damage == "empty":
        path.write_bytes(b"")
    elif damage == "not_mat":
        path.write_text("time,m.root.fmu.T_tank_w\n0,50\n")
    elif damage == "other_class":
        write_om_mat(path, table, aclass=("Atrajectory", "1.1", "", "binNormal"))
    elif damage == "row_out_of_range":
        write_om_mat(path, table, aliases={"m.root.wea.neg": "m.root.fmu.T_tank_w"})
        raw = scipy.io.loadmat(path, chars_as_strings=False)
        raw["dataInfo"][1, -1] = -9
        scipy.io.savemat(path, {k: v for k, v in raw.items() if not k.startswith("__")}, format="4")
    elif damage == "no_parameter_values":  # the row numbers are right, but data_1 holds no column to read
        write_om_mat(path, table, parameters={"m.root.fmu.hp_capacity": 12000.0})
        raw = scipy.io.loadmat(path, chars_as_strings=False)
        raw["data_1"] = np.zeros((2, 0))
        scipy.io.savemat(path, {k: v for k, v in raw.items() if not k.startswith("__")}, format="4")
    elif damage == "twice":  # two variables of one name: the second would silently replace the first
        write_om_mat(path, table, aliases={"m.root.fmu.T_tank_w": "m.root.fmu.T_tank_w"})
    assert read_mat_result(path) is None


def _omsimulator_table(scenario, *, buildings: bool) -> pd.DataFrame:
    """A faithful OMSimulator result for ``scenario``: the reference's outputs and the inputs of each step."""
    from .scenarios import native_reference

    reference = native_reference(scenario, "fmi2")
    steps = scenario.inputs.set_index("time")
    table = reference.drop(columns="failure_reason")
    for name in INPUTS:
        table[name] = [float(steps[name].get(t, steps[name].iloc[-1])) for t in reference["time"]]
    names = {name: f"{MODEL}.root.fmu.{name}" for name in table.columns if name != "time"}
    if buildings:
        energy = [0.0]
        for power in reference["E_tot"].iloc[:-1]:
            energy.append(energy[-1] + scenario.step_s * float(power))
        table["E_el"] = energy
        names["E_el"] = f"{MODEL}.root.wea.E_el"
    return table.rename(columns=names)


def _fake_omsimulator(monkeypatch, out: Path, *, console: str | None, returncode: int, result: str | None):
    """Replace the FMU build and OMSimulator; the fake host writes ``result`` to the script's result file.

    With ``console=None`` it echoes every call of the script with status 0, as a run where each returned ok.
    """
    import io
    import re
    import subprocess

    from .hosts.openmodelica import run

    fmu = out / "fmu" / "TmhpAshpbSlave.fmu"
    fmu.parent.mkdir(parents=True, exist_ok=True)
    fmu.write_bytes(b"not an archive")
    monkeypatch.setattr(run, "build_fmu_for", lambda fmi, dest: fmu)

    def fake_run(command, *, cwd, env=None, timeout=None):
        if "--version" in command:
            return subprocess.CompletedProcess(command, 0, "OMSimulator 2.1.3\n", "")
        if result is not None:
            target = re.search(r'oms_setResultFile\("m", "([^"]+)"\)', (cwd / command[-1]).read_text())[1]
            if target.endswith(".mat"):  # the Buildings run: the same table, every cell a number or NaN
                table = pd.read_csv(io.StringIO(result)).apply(pd.to_numeric, errors="coerce").astype(float)
                write_om_mat(cwd / target, table)
            else:
                (cwd / target).write_text(result)
        script = (cwd / command[-1]).read_text()
        echoed = (
            console
            if console is not None
            else "".join(
                f"tmhp-compat {name} status 0\n" for name in re.findall(r'^step\("([^"]+)"', script, re.MULTILINE)
            )
        )
        return subprocess.CompletedProcess(command, returncode, echoed, "")

    monkeypatch.setattr(run, "_run", fake_run)


def _receipt(out: Path, stem: str) -> dict[str, Any]:
    import json

    receipt: dict[str, Any] = json.loads((out / f"receipt-{stem}.json").read_text())
    return receipt


def test_driver_fails_a_run_that_exits_with_an_error_after_simulating(tmp_path, monkeypatch):
    """Correct results do not pass L1 when terminate failed and OMSimulator exited with 1."""
    from .hosts.openmodelica import run

    out = tmp_path / "out"
    csv = _omsimulator_table(SCENARIOS["S2-3600"], buildings=False).to_csv(index=False)
    console = SIMULATED + "tmhp-compat terminate status 3\n"
    _fake_omsimulator(monkeypatch, out, console=console, returncode=1, result=csv)
    code = run.main(["--omsimulator", "OMSimulator", "--fmi", "fmi2", "--scenario", "S2-3600", "--out", str(out)])
    receipt = _receipt(out, "omsimulator-fmi2-S2-3600")
    assert receipt["levels"]["L2"] == "pass"
    assert receipt["levels"]["L1"] == "fail"
    assert code == 1


@pytest.mark.parametrize("buildings", [False, True], ids=["fmu", "buildings"])
def test_driver_passes_a_run_that_crashes_after_every_call_and_notes_it(tmp_path, monkeypatch, buildings):
    """The known exit crash does not fail a run whose calls all returned ok; the receipt carries the note."""
    from .hosts.openmodelica import run

    out = tmp_path / "out"
    csv = _omsimulator_table(SCENARIOS["S2-3600"], buildings=buildings).to_csv(index=False)
    _fake_omsimulator(monkeypatch, out, console=None, returncode=-11, result=csv)
    if buildings:
        code, stem = _buildings_main(out), "omsimulator-buildings-fmi2-S2-3600"
    else:
        args = ["--omsimulator", "OMSimulator", "--fmi", "fmi2", "--scenario", "S2-3600", "--out", str(out)]
        code, stem = run.main(args), "omsimulator-fmi2-S2-3600"
    receipt = _receipt(out, stem)
    assert receipt["levels"]["L1"] == "pass"
    assert receipt["levels"]["L2"] == "pass"
    (note,) = receipt["notes"]
    assert "SIGSEGV" in note
    assert code == 0


@pytest.mark.parametrize("fmi", ["fmi2", "fmi3"])
def test_driver_fails_when_omsimulator_refuses_the_archive(tmp_path, monkeypatch, fmi):
    """A refused archive leaves blocked receipts and fails the driver (spec §6), even for the known FMI 3.0 limit."""
    from .hosts.openmodelica import run

    out = tmp_path / "out"
    _fake_omsimulator(monkeypatch, out, console=FMI3_REFUSED, returncode=1, result=None)
    code = run.main(["--omsimulator", "OMSimulator", "--fmi", fmi, "--scenario", "S1", "--out", str(out)])
    assert _receipt(out, f"omsimulator-{fmi}-S1")["levels"]["L0"] == "blocked"
    assert code == 1


def _buildings_main(out: Path) -> int:
    from .hosts.openmodelica import run

    weather = out / "TmhpBuildingsWeather.fmu"
    weather.parent.mkdir(parents=True, exist_ok=True)
    weather.write_bytes(b"not an archive")
    return run.main(
        [
            "--omsimulator",
            "OMSimulator",
            "--fmi",
            "fmi2",
            "--scenario",
            "S2-3600",
            "--out",
            str(out),
            "--buildings",
            str(weather),
        ]
    )


def test_buildings_driver_passes_a_faithful_host(tmp_path, monkeypatch):
    """A coupled run whose outputs, inputs and integral agree with the reference passes L0, L1, L2 and L4."""
    out = tmp_path / "out"
    csv = _omsimulator_table(SCENARIOS["S2-3600"], buildings=True).to_csv(index=False)
    _fake_omsimulator(monkeypatch, out, console=None, returncode=0, result=csv)
    assert _buildings_main(out) == 0
    levels = _receipt(out, "omsimulator-buildings-fmi2-S2-3600")["levels"]
    assert (levels["L0"], levels["L1"], levels["L2"], levels["L4"]) == ("pass", "pass", "pass", "pass")


@pytest.mark.parametrize(
    ("damage", "failed"),
    [("header_only", "L1"), ("bad_time", "L1"), ("bad_energy", "L4")],
)
def test_buildings_driver_judges_a_damaged_result_in_its_receipt(tmp_path, monkeypatch, damage, failed):
    """A header-only or malformed result file, or one without rows at the stop time, fails a level in a receipt."""
    scenario = SCENARIOS["S2-3600"]
    table = _omsimulator_table(scenario, buildings=True)
    if damage == "header_only":
        table = table.iloc[:0]
    elif damage == "bad_time":
        table["time"] = table["time"].astype(object)
        table.loc[2, "time"] = "x"
    elif damage == "bad_energy":
        table[f"{MODEL}.root.wea.E_el"] = table[f"{MODEL}.root.wea.E_el"].astype(object)
        table.loc[len(table) - 1, f"{MODEL}.root.wea.E_el"] = "x"
    out = tmp_path / "out"
    _fake_omsimulator(monkeypatch, out, console=None, returncode=0, result=table.to_csv(index=False))
    assert _buildings_main(out) == 1
    assert _receipt(out, "omsimulator-buildings-fmi2-S2-3600")["levels"][failed] == "fail"


@pytest.mark.parametrize(
    ("column", "value"),
    [("T_sup_w", "x"), ("dhw_draw", "x"), ("T_sup_w", 283.15), ("dhw_draw", 1.0)],
)
def test_buildings_driver_judges_a_malformed_water_input_in_its_receipt(tmp_path, monkeypatch, column, value):
    """A delivered water input that is not a number, or one the model rejects (kelvin, a draw that empties the
    tank in a second), fails L2 (invalid replay) and L4 in a receipt instead of crashing the driver."""
    table = _omsimulator_table(SCENARIOS["S2-3600"], buildings=True)
    name = f"{MODEL}.root.fmu.{column}"
    table[name] = table[name].astype(object)
    table.loc[2, name] = value
    out = tmp_path / "out"
    _fake_omsimulator(monkeypatch, out, console=None, returncode=0, result=table.to_csv(index=False))
    assert _buildings_main(out) == 1
    receipt = _receipt(out, "omsimulator-buildings-fmi2-S2-3600")
    assert (receipt["levels"]["L2"], receipt["levels"]["L4"]) == ("fail", "fail")
    assert [f["kind"] for f in receipt["verdict"]["failures"]] == ["invalid_replay"]


def test_buildings_driver_replays_the_delivered_inputs_without_the_energy(tmp_path, monkeypatch):
    """L2 judges against the inputs the FMU received even when Modelica's energy is missing.

    The host's outputs are the scenario's, but the weather it delivered is 3 K colder: the outputs ignored the
    inputs, so L2 fails, and L4 fails for the missing energy.
    """
    table = _omsimulator_table(SCENARIOS["S2-3600"], buildings=True).drop(columns=f"{MODEL}.root.wea.E_el")
    table[f"{MODEL}.root.fmu.T0"] -= 3.0
    out = tmp_path / "out"
    _fake_omsimulator(monkeypatch, out, console=None, returncode=0, result=table.to_csv(index=False))
    assert _buildings_main(out) == 1
    receipt = _receipt(out, "omsimulator-buildings-fmi2-S2-3600")
    assert (receipt["levels"]["L2"], receipt["levels"]["L4"]) == ("fail", "fail")
    kinds = {f["kind"] for f in receipt["verdict"]["failures"]}
    assert "mismatch" in kinds and "invalid_replay" not in kinds  # judged on the replay, not refused for lack of one


def test_energy_is_read_at_the_stop_time():
    """L4 reads Modelica's integral at the stop time; a result that ends earlier has no such value."""
    from .hosts.openmodelica.run import energy_at_stop

    s1 = SCENARIOS["S1"]
    table = pd.DataFrame({"time": [0.0, 900.0, s1.stop_s, s1.stop_s], "E_el": [0.0, 5.0, 7.0, 8.0]})
    assert energy_at_stop(table, s1) == 8.0
    assert energy_at_stop(table.iloc[:2], s1) is None  # idle last steps would leave the same number earlier


def _blocked(receipt: dict[str, Any], levels: tuple[str, ...]) -> str:
    from .receipt import LEVELS, validate_receipt

    assert validate_receipt(receipt) == []
    assert receipt["levels"] == {level: "blocked" if level in levels else "n/a" for level in LEVELS}
    reason: str = receipt["blocked_reason"]
    return reason


@pytest.mark.parametrize("buildings", [False, True], ids=["fmu", "buildings"])
def test_driver_blocks_when_omsimulator_did_not_install(tmp_path, monkeypatch, buildings):
    """An ``apt`` install that failed leaves no OMSimulator: blocked receipts quoting the install log, and exit 1."""
    from .hosts.openmodelica import run

    out = tmp_path / "out"
    _fake_omsimulator(monkeypatch, out, console=None, returncode=0, result=None)

    def no_host(command, *, cwd, env=None, timeout=None):
        raise FileNotFoundError(2, "No such file or directory", command[0])

    monkeypatch.setattr(run, "_run", no_host)
    setup = tmp_path / "apt.log"
    setup.write_text("E: Version '1.26.3-1' for 'omsimulator' was not found\n")
    if buildings:
        weather = out / "TmhpBuildingsWeather.fmu"
        weather.write_bytes(b"not an archive")
        extra = ["--buildings", str(weather)]
        stem, levels = "omsimulator-buildings-fmi2-S2-3600", ("L0", "L1", "L2", "L4")
    else:
        extra, stem, levels = [], "omsimulator-fmi2-S2-3600", ("L0", "L1", "L2", "L3")
    args = ["--omsimulator", "OMSimulator", "--fmi", "fmi2", "--scenario", "S2-3600", "--out", str(out)]
    assert run.main([*args, *extra, "--setup-log", str(setup)]) == 1
    reason = _blocked(_receipt(out, stem), levels)
    assert "OMSimulator did not start" in reason
    assert "'omsimulator' was not found" in reason


@pytest.mark.parametrize(("stdout", "returncode"), [("", 0), (" \n", 0), ("OMSimulator 2.1.3\n", 127), ("", "hang")])
def test_driver_blocks_when_omsimulator_gives_no_version(tmp_path, monkeypatch, stdout, returncode):
    """An OMSimulator that answers ``--version`` with nothing, fails, or hangs is blocked, and no script runs."""
    import subprocess

    from .hosts.openmodelica import run

    out = tmp_path / "out"
    _fake_omsimulator(monkeypatch, out, console=None, returncode=0, result=None)

    def silent(command, *, cwd, env=None, timeout=None):
        assert "--version" in command, "nothing but the version query may run on a host that did not start"
        assert timeout is not None and timeout <= 600, "the version query must not wait as long as a run"
        if returncode == "hang":
            raise subprocess.TimeoutExpired(command, timeout, output=b"loading", stderr=None)
        return subprocess.CompletedProcess(command, returncode, stdout, "libOMSimulator.so: cannot open shared object")

    monkeypatch.setattr(run, "_run", silent)
    args = ["--omsimulator", "OMSimulator", "--fmi", "fmi2", "--scenario", "S3", "--out", str(out)]
    assert run.main(args) == 1
    reason = _blocked(_receipt(out, "omsimulator-fmi2-S3"), ("L0", "L1", "L2", "L3"))
    if returncode == "hang":
        assert "did not answer within" in reason
        assert "loading" in reason
    else:
        assert f"exit code {returncode}" in reason
        assert "cannot open shared object" in reason


@pytest.mark.parametrize("empty", [False, True], ids=["missing", "empty"])
def test_buildings_driver_blocks_without_the_weather_fmu(tmp_path, monkeypatch, empty):
    """When omc did not export the weather reader, the coupled run never ran: blocked, quoting the export log."""
    from .hosts.openmodelica import run

    out = tmp_path / "out"
    _fake_omsimulator(monkeypatch, out, console=None, returncode=0, result=None)
    export = tmp_path / "export.log"
    export.write_text("Error: Failed to load package Buildings (14.0.0) using MODELICAPATH\n")
    args = ["--omsimulator", "OMSimulator", "--fmi", "fmi2", "--scenario", "S2-3600", "--out", str(out)]
    missing = out / "weather" / "TmhpBuildingsWeather.fmu"
    if empty:
        missing.parent.mkdir(parents=True)
        missing.write_bytes(b"")
    assert run.main([*args, "--buildings", str(missing), "--setup-log", str(export)]) == 1
    reason = _blocked(_receipt(out, "omsimulator-buildings-fmi2-S2-3600"), ("L0", "L1", "L2", "L4"))
    assert "TmhpBuildingsWeather.fmu" in reason
    assert "Failed to load package Buildings" in reason
