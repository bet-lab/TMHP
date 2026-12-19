"""The Simulink host driver: the MATLAB call it prepares, the environment MATLAB needs, and how it judges a run."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

from .hosts._common import number_text
from .hosts.simulink import run as simulink
from .hosts.simulink.run import matlab_statement, matlab_string, port_names, simulink_env, work_dir
from .receipt import validate_receipt
from .scenarios import INPUTS, OUTPUTS_EXACT, OUTPUTS_REAL, PARAMETERS, SCENARIOS, native_reference

_DESCRIPTION = """<?xml version="1.0" encoding="UTF-8"?>
<fmiModelDescription fmiVersion="2.0" modelName="TmhpAshpbSlave">
  <ModelVariables>
    <ScalarVariable name="ref" causality="parameter"><String start="R290"/></ScalarVariable>
    <ScalarVariable name="T0" causality="input"><Real start="0"/></ScalarVariable>
    <ScalarVariable name="E_tot" causality="output"><Real/></ScalarVariable>
    <ScalarVariable name="dhw_draw" causality="input"><Real start="0"/></ScalarVariable>
    <ScalarVariable name="T_tank_w" causality="local"><Real/></ScalarVariable>
    <ScalarVariable name="converged" causality="output"><Boolean/></ScalarVariable>
  </ModelVariables>
</fmiModelDescription>
"""


def _archive(path: Path, description: str = _DESCRIPTION) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("modelDescription.xml", description)
    return path


def test_matlab_statement_passes_grid_and_paths():
    """One ``run_scenario`` call carries the files, the scenario's grid, its parameters and the port names."""
    statement = matlab_statement(
        inputs_bin=Path("/w/out/in-S1.bin"),
        fmu=Path("/w/out/fmu/TmhpAshpbSlave.fmu"),
        result_csv=Path("/w/out/simulink-fmi2-S1.csv"),
        status_json=Path("/w/out/simulink-fmi2-S1.status.json"),
        scenario=SCENARIOS["S1"],
        inputs=("T0", "RH_out"),
        outputs=("E_tot", "converged"),
    )
    assert statement == (
        "run_scenario('/w/out/in-S1.bin', '/w/out/fmu/TmhpAshpbSlave.fmu', '/w/out/simulink-fmi2-S1.csv', "
        "'/w/out/simulink-fmi2-S1.status.json', 900, 172800, "
        "{'ref', 'R1234yf'; 'hp_capacity', 12000; 'T_tank_w_init', 50; 'T_sur', 15}, "
        "{'T0', 'RH_out'}, {'E_tot', 'converged'});"
    )


def test_matlab_statement_doubles_an_apostrophe_in_a_path():
    """A MATLAB character vector escapes ``'`` by doubling it; nothing else in a path needs escaping."""
    statement = matlab_statement(
        inputs_bin=Path("/w/o'k/in.bin"),
        fmu=Path("/w/o'k/a.fmu"),
        result_csv=Path("/w/o'k/out.csv"),
        status_json=Path("/w/o'k/s.json"),
        scenario=SCENARIOS["S3"],
        inputs=("T0",),
        outputs=("E_tot",),
    )
    assert "'/w/o''k/in.bin'" in statement
    assert "'/w/o''k/a.fmu'" in statement
    assert ", 900, 21600, " in statement


@pytest.mark.parametrize("folder", ["with space", "tab\there"])
def test_work_dir_refuses_a_folder_whose_path_has_whitespace(tmp_path, folder):
    """PythonFMU builds its resource URI from the extraction folder, and a space in it breaks the FMU."""
    with pytest.raises(ValueError, match="whitespace"):
        work_dir(tmp_path / folder)


def test_work_dir_returns_the_resolved_folder(tmp_path):
    assert work_dir(tmp_path / "a" / ".." / "out") == (tmp_path / "out").resolve()


def test_port_names_follow_the_model_description(tmp_path):
    """The FMU block numbers its ports in the order the model description lists inputs and outputs."""
    assert port_names(_archive(tmp_path / "m.fmu")) == (("T0", "dhw_draw"), ("E_tot", "converged"))


def test_port_names_of_both_built_fmus_cover_the_protocol(tmp_path):
    """The FMUs this checkout builds have exactly the protocol's inputs and outputs."""
    from .hosts._common import build_fmu_for

    for fmi in ("fmi2", "fmi3"):
        inputs, outputs = port_names(build_fmu_for(fmi, tmp_path / fmi))
        assert set(inputs) == set(INPUTS)
        assert set(outputs) == {*OUTPUTS_REAL, *OUTPUTS_EXACT}


def test_simulink_env_preloads_libpython_alone_and_sets_pythonhome(monkeypatch, tmp_path):
    """Only libpython is preloaded, ahead of the caller's preload: ``import tmhp`` loads no h5py (#317).

    The environment here has an h5py wheel with its bundled HDF5 libraries; they stay out of the preload.
    """
    lib = tmp_path / "libpython3.12.so.1.0"
    (tmp_path / "h5py").mkdir()
    (tmp_path / "h5py" / "__init__.py").touch()
    (tmp_path / "h5py.libs").mkdir()
    (tmp_path / "h5py.libs" / "libhdf5-1.so").touch()
    h5py = importlib.machinery.ModuleSpec("h5py", None, origin=str(tmp_path / "h5py" / "__init__.py"))
    find_spec = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util, "find_spec", lambda name, *a, **k: h5py if name == "h5py" else find_spec(name, *a, **k)
    )
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(simulink, "libpython", lambda: lib)
    env = simulink_env({"PATH": "/bin"})
    assert env["LD_PRELOAD"] == str(lib)
    assert simulink_env({"LD_PRELOAD": "/opt/x.so"})["LD_PRELOAD"].split(":") == [str(lib), "/opt/x.so"]
    assert env["PYTHONHOME"] == sys.base_prefix
    assert env["PYTHONPATH"].split(":")[0].endswith("src")
    assert env["PATH"] == "/bin"


def test_simulink_env_needs_a_shared_libpython(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(simulink, "libpython", lambda: None)
    with pytest.raises(RuntimeError, match="libpython"):
        simulink_env({})


def _prepared(tmp_path, monkeypatch, scenarios=("S2-3600", "S3")):
    out = tmp_path / "out"
    fmu = _archive(tmp_path / "TmhpAshpbSlave.fmu")
    monkeypatch.setattr(simulink, "build_fmu_for", lambda fmi, dest: fmu)
    monkeypatch.setattr(
        simulink, "simulink_env", lambda base: {"LD_PRELOAD": "a b", "PYTHONPATH": "p", "PYTHONHOME": "h"}
    )
    env_file = tmp_path / "github-env"
    code = simulink.main(["prepare", "--fmi", "fmi2", "--out", str(out), "--env-file", str(env_file), *scenarios])
    return code, out, fmu, env_file


def test_prepare_writes_the_inputs_the_batch_and_the_matlab_environment(tmp_path, monkeypatch):
    """``prepare`` leaves one MATLAB statement per scenario, and the variables the MATLAB steps map.

    Each scenario runs in a MATLAB session of its own: PythonFMU finalizes the embedded Python when Simulink
    unloads the FMU after a simulation, and a second simulation in that session crashes in ``fmi2Instantiate``.
    """
    code, out, fmu, env_file = _prepared(tmp_path, monkeypatch)
    assert code == 0
    for scenario in ("S2-3600", "S3"):
        table = (out / f"in-{scenario}.csv").read_text().splitlines()
        assert table[0] == "time," + ",".join(INPUTS)
        assert len(table) == 1 + len(SCENARIOS[scenario].inputs)
        (statement,) = (out / f"simulink-fmi2-{scenario}.m").read_text().splitlines()
        assert statement.startswith(f"run_scenario('{out / f'in-{scenario}.bin'}', '{fmu}', ")
        assert f"'{out / f'simulink-fmi2-{scenario}.status.json'}'" in statement
    variables = dict(line.split("=", 1) for line in env_file.read_text().splitlines())
    assert variables["TMHP_SIMULINK_LD_PRELOAD"] == "a b"
    assert variables["TMHP_SIMULINK_PYTHONPATH"] == "p"
    assert variables["TMHP_SIMULINK_PYTHONHOME"] == "h"
    assert variables["TMHP_SIMULINK_SETUP"] == f"addpath('{simulink.SCRIPT_DIR}'); cd('{out}');"


def test_prepare_writes_the_inputs_as_the_doubles_they_are(tmp_path, monkeypatch):
    """MATLAB reads the inputs from raw float64 rows (time, then the block's inputs in port order).

    ``readmatrix`` read a CSV value one unit in the last place off (spike: T0 by 4.4e-16), which moved the
    outputs by 1e-10 relative; binary rows carry the values bit for bit.
    """
    _, out, fmu, _ = _prepared(tmp_path, monkeypatch, scenarios=("S2-3600",))
    ports, _ = port_names(fmu)
    rows = np.fromfile(out / "in-S2-3600.bin", dtype="<f8").reshape(-1, 1 + len(ports))
    expected = SCENARIOS["S2-3600"].inputs[["time", *ports]].to_numpy(dtype=float)
    assert np.array_equal(rows, expected)


def test_prepare_deletes_the_files_of_an_earlier_run(tmp_path, monkeypatch):
    """An earlier run's result, status, start marker or receipt must not be judged as this run's."""
    out = tmp_path / "out"
    out.mkdir()
    stale = [
        out / "simulink-fmi2-S3.csv",
        out / "simulink-fmi2-S3.status.json",
        out / "simulink-fmi2-S3.log",
        out / "simulink-fmi2-S3.started",
        out / "receipt-simulink-fmi2-S3.json",
    ]
    for path in stale:
        path.write_text("old")
    _prepared(tmp_path, monkeypatch, scenarios=("S3",))
    assert not any(path.exists() for path in stale)


def test_prepare_refuses_a_work_folder_with_a_space(tmp_path, monkeypatch):
    monkeypatch.setattr(simulink, "build_fmu_for", lambda fmi, dest: pytest.fail("built an FMU"))
    with pytest.raises(SystemExit):
        simulink.main(["prepare", "--fmi", "fmi2", "--out", str(tmp_path / "a b"), "--env-file", "x", "S1"])


def _readback(parameters=PARAMETERS):
    """What ``get_param`` reads back from the block for each parameter ``run_scenario`` set."""
    return {name: matlab_string(v) if isinstance(v, str) else number_text(v) for name, v in parameters.items()}


def _status(**fields):
    status = {
        "release": "26.2.0.3476561 (R2026b) Update 3",
        "loaded": True,
        "inports": len(INPUTS),
        "outports": len(OUTPUTS_REAL) + len(OUTPUTS_EXACT),
        "simulated": True,
        "written": True,
        "error_id": "",
        "error_message": "",
        "parameters": _readback(),
    }
    status.update(fields)
    return status


def _host_table(scenario_id: str, fmi: str = "fmi2"):
    """What ``run_scenario`` writes for a host that matches the reference: time, the inputs, the outputs."""
    scenario = SCENARIOS[scenario_id]
    reference = native_reference(scenario, fmi)
    inputs = scenario.inputs.set_index("time").reindex(reference["time"], method="ffill").reset_index()
    return reference.assign(**{name: inputs[name].to_numpy() for name in INPUTS})


def _judge(out: Path, scenario: str = "S2-3600", fmi: str = "fmi2"):
    code = simulink.main(["judge", "--fmi", fmi, "--scenario", scenario, "--out", str(out)])
    return code, json.loads((out / f"receipt-simulink-{fmi}-{scenario}.json").read_text())


def test_judge_passes_a_run_that_matches_the_reference(tmp_path, monkeypatch):
    code, out, _, _ = _prepared(tmp_path, monkeypatch, scenarios=("S2-3600",))
    _host_table("S2-3600").to_csv(out / "simulink-fmi2-S2-3600.csv", index=False)
    (out / "simulink-fmi2-S2-3600.status.json").write_text(json.dumps(_status()))
    code, receipt = _judge(out)
    assert code == 0
    assert {level: receipt["levels"][level] for level in ("L0", "L1", "L2", "L3")} == {
        "L0": "pass",
        "L1": "pass",
        "L2": "pass",
        "L3": "n/a",
    }
    assert (receipt["host"]["name"], receipt["host"]["version"]) == ("Simulink", "26.2.0.3476561 (R2026b) Update 3")
    assert receipt["path"] == "fmi2-cs"


def test_judge_blocks_a_scenario_matlab_never_reached(tmp_path, monkeypatch):
    """No log and no status (a licence outage, MATLAB not starting): the host never ran, so blocked (spec §6)."""
    code, out, _, _ = _prepared(tmp_path, monkeypatch, scenarios=("S2-3600",))
    code, receipt = _judge(out)
    assert code == 1
    assert validate_receipt(receipt) == []
    assert receipt["levels"] == {"L0": "blocked", "L1": "blocked", "L2": "blocked", "L3": "blocked", "L4": "n/a"}
    assert "MATLAB did not run S2-3600" in receipt["blocked_reason"]
    assert (receipt["host"]["name"], receipt["host"]["version"]) == ("Simulink", "unknown")


@pytest.mark.parametrize("log", ["", "  \n"])
def test_judge_blocks_when_the_log_is_empty(tmp_path, monkeypatch, log):
    """An empty log file is no sign that run_scenario started."""
    code, out, _, _ = _prepared(tmp_path, monkeypatch, scenarios=("S2-3600",))
    (out / "simulink-fmi2-S2-3600.log").write_text(log)
    code, receipt = _judge(out)
    assert receipt["levels"]["L0"] == "blocked"


def test_judge_fails_a_run_whose_log_it_cannot_read(tmp_path, monkeypatch):
    """A log that exists but cannot be read may hold the run, so it is no proof MATLAB never started."""
    code, out, _, _ = _prepared(tmp_path, monkeypatch, scenarios=("S2-3600",))
    log = out / "simulink-fmi2-S2-3600.log"
    log.write_text("Simulink is loading the FMU\n")
    read_text = Path.read_text

    def refuse(path, *args, **kwargs):
        if path == log:
            raise PermissionError(13, "Permission denied", str(path))
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", refuse)
    code, receipt = _judge(out)
    assert code == 1
    assert receipt["levels"]["L0"] == "fail"


@pytest.mark.parametrize(
    ("trace", "content"),
    [
        ("log", "Simulink is loading the FMU\n"),
        ("started", "25.2.0\n"),  # a crash while loading the FMU, before the diary was flushed
        ("csv", "time,T_a_room\n0.0,20.0\n"),
        ("status.json", "{"),  # cut short
    ],
)
def test_judge_fails_a_run_that_matlab_died_in(tmp_path, monkeypatch, trace, content):
    """Any trace of run_scenario without a status it finished writing is a run MATLAB died in, which fails."""
    code, out, _, _ = _prepared(tmp_path, monkeypatch, scenarios=("S2-3600",))
    (out / f"simulink-fmi2-S2-3600.{trace}").write_text(content)
    code, receipt = _judge(out)
    assert code == 1
    assert [receipt["levels"][level] for level in ("L0", "L1", "L2")] == ["fail", "fail", "fail"]
    assert receipt["blocked_reason"] is None


@pytest.mark.parametrize(
    "fields",
    [{"loaded": False}, {"inports": 3}, {"outports": 7}],
    ids=["not-loaded", "missing-inport", "missing-outport"],
)
def test_judge_fails_l0_when_the_block_did_not_take_the_archive_whole(tmp_path, monkeypatch, fields):
    code, out, _, _ = _prepared(tmp_path, monkeypatch, scenarios=("S2-3600",))
    _host_table("S2-3600").to_csv(out / "simulink-fmi2-S2-3600.csv", index=False)
    (out / "simulink-fmi2-S2-3600.status.json").write_text(json.dumps(_status(**fields)))
    code, receipt = _judge(out)
    assert code == 1
    assert receipt["levels"]["L0"] == "fail"


def test_judge_fails_l1_when_the_simulation_raised(tmp_path, monkeypatch):
    """Rows logged before an error are still judged by L2, but the run did not complete (L1)."""
    code, out, _, _ = _prepared(tmp_path, monkeypatch, scenarios=("S2-3600",))
    _host_table("S2-3600").iloc[:3].to_csv(out / "simulink-fmi2-S2-3600.csv", index=False)
    status = _status(simulated=False, error_id="Simulink:x", error_message="boom at 7200")
    (out / "simulink-fmi2-S2-3600.status.json").write_text(json.dumps(status))
    code, receipt = _judge(out)
    assert code == 1
    assert receipt["levels"]["L1"] == "fail"
    assert receipt["levels"]["L2"] == "fail"


def _discard_log(fmi: str = "fmi2", at: str = "10800.0") -> str:
    """The MATLAB log of an S3 run: the FMU's refusal as Simulink displays it, then Simulink's own line."""
    return (
        "# Debug Logging enabled for block tmhpCompat/FMU\n"
        f"Log from FMU: [category:logStatusDiscard, status:{fmi}Discard] doStep at t = {at} s rejected: "
        "RH_out must be a fraction from 0 to 1.1, or the start value -1, but was 1.5. "
        "The FMU state and outputs are unchanged.\n"
    )


def _terminated_line(at: str = "10800", fmi: str = "fmi2") -> str:
    """Simulink's own line when it ends an FMI 2.0 run on the refusal (run 50060385036)."""
    return (
        f"'{fmi}Terminated' flag was set to true for FMU 'tmhpCompat/FMU' after '{fmi}DoStep' function returns "
        f"'{fmi}Discard' during a step started from '{at}'. Simulation will stop after the current time step.\n"
    )


def _s3_table(fmi: str, *, runs_on: bool = False, changed: bool = False):
    """Simulink's S3 rows: the reference up to the refusal, then rows at the next steps.

    Without ``runs_on`` the run stops one step after the refusal (Simulink with FMI 2.0); with it, the run goes
    on to the stop time and the tank cools again (Simulink with FMI 3.0). ``changed`` alters an output of the
    row after the refusal.
    """
    import pandas as pd

    scenario = SCENARIOS["S3"]
    table = _host_table("S3", fmi)
    last = table.iloc[-1]
    times = [scenario.reject_at_s + scenario.step_s * k for k in range(1, 3 if not runs_on else 6)]
    if not runs_on:
        times = times[:1]
    extra = []
    for k, time in enumerate(times):
        row = last.copy()
        row["time"] = time
        if runs_on and k > 0:
            row["T_tank_w"] = last["T_tank_w"] - 0.05 * k
        extra.append(row)
    if changed:
        extra[0]["T_tank_w"] = last["T_tank_w"] + 1e-6
    return pd.concat([table, pd.DataFrame(extra)], ignore_index=True)


@pytest.mark.parametrize(
    "readback",
    [
        {**_readback(), "hp_capacity": "not set: Invalid setting in 'tmhpCompat/FMU' for parameter 'hp_capacity'"},
        {name: text for name, text in _readback().items() if name != "T_sur"},
        {**_readback(), "ref": "'R290'"},
        {**_readback(), "T_tank_w_init": "55"},
        {**_readback(), "hp_capacity": "capacity"},
        {**_readback(), "ref": "R1234yf"},
        None,
    ],
    ids=["not-set", "missing", "another-string", "another-number", "not-a-number", "unquoted-string", "no-readback"],
)
def test_l1_fails_a_run_whose_block_did_not_take_the_scenario_parameters(tmp_path, monkeypatch, readback):
    """L1 is a run initialized with the scenario's parameters, so the block must read each one back as set."""
    _, out, _, _ = _prepared(tmp_path, monkeypatch, scenarios=("S2-3600",))
    _host_table("S2-3600").to_csv(out / "simulink-fmi2-S2-3600.csv", index=False)
    status = _status(parameters=readback) if readback is not None else _status()
    if readback is None:
        del status["parameters"]
    (out / "simulink-fmi2-S2-3600.status.json").write_text(json.dumps(status))
    code, receipt = _judge(out)
    assert receipt["levels"]["L1"] == "fail"
    assert code == 1


def _judge_s3(tmp_path, monkeypatch, *, fmi="fmi2", table=None, log=None, status=None):
    _, out, _, _ = _prepared(tmp_path, monkeypatch, scenarios=("S3",))
    (table if table is not None else _s3_table(fmi)).to_csv(out / f"simulink-{fmi}-S3.csv", index=False)
    (out / f"simulink-{fmi}-S3.status.json").write_text(json.dumps(status or _status()))
    if log is not None:
        (out / f"simulink-{fmi}-S3.log").write_text(log)
    return _judge(out, "S3", fmi)


def test_l3_passes_a_run_that_stops_after_the_refused_step(tmp_path, monkeypatch):
    """Simulink with FMI 2.0: the refusal is logged and the run ends one step later with the outputs unchanged."""
    code, receipt = _judge_s3(tmp_path, monkeypatch, log=_discard_log("fmi2") + _terminated_line())
    assert [receipt["levels"][level] for level in ("L0", "L1", "L2", "L3")] == ["pass", "pass", "pass", "pass"]
    assert code == 0


def test_l3_fails_a_run_that_goes_on_after_the_refusal(tmp_path, monkeypatch):
    """Simulink with FMI 3.0: the refusal is logged but the run goes on to the stop time; L2 still holds."""
    table = _s3_table("fmi2", runs_on=True)
    code, receipt = _judge_s3(tmp_path, monkeypatch, table=table, log=_discard_log("fmi2"))
    assert receipt["levels"]["L3"] == "fail"
    assert receipt["levels"]["L2"] == "pass"
    assert code == 1


@pytest.mark.parametrize(
    "log",
    [None, "# Debug Logging enabled for block tmhpCompat/FMU\n", _discard_log("fmi2", at="9900.0")],
    ids=["no-log", "no-refusal", "another-time"],
)
def test_l3_fails_without_the_refusal_in_the_log(tmp_path, monkeypatch, log):
    """A refusal the host never shows is not honoured, even if the rows look right."""
    code, receipt = _judge_s3(tmp_path, monkeypatch, log=log)
    assert receipt["levels"]["L3"] == "fail"
    assert code == 1


def test_l3_fails_when_the_refused_step_changed_the_outputs(tmp_path, monkeypatch):
    """The refused step must leave the outputs as they were at the refusal."""
    table = _s3_table("fmi2", changed=True)
    code, receipt = _judge_s3(tmp_path, monkeypatch, table=table, log=_discard_log("fmi2"))
    assert receipt["levels"]["L3"] == "fail"
    assert code == 1


def test_l1_fails_a_run_that_sim_ended_with_an_error_even_at_the_refusal(tmp_path, monkeypatch):
    """The rows cannot tell when an error came, so a run that ended with one is not a completed run (L1)."""
    table = _host_table("S3")
    status = _status(simulated=False, error_id="Simulink:FMU:Discard", error_message="fmi2DoStep returned fmi2Discard")
    code, receipt = _judge_s3(tmp_path, monkeypatch, table=table, log=_discard_log("fmi2"), status=status)
    assert [receipt["levels"][level] for level in ("L1", "L2", "L3")] == ["fail", "pass", "pass"]
    assert code == 1


@pytest.mark.parametrize(
    "message", ["Solver error at 12600", "Solver failed at 12600 after fmi2Discard"], ids=["plain", "naming-discard"]
)
def test_l1_fails_an_s3_run_that_sim_ended_with_an_error_other_than_the_refusal(tmp_path, monkeypatch, message):
    """An error after the refusal is a failure of the run, even when the rows look honoured."""
    status = _status(simulated=False, error_id="Simulink:Engine:SolverError", error_message=message)
    code, receipt = _judge_s3(tmp_path, monkeypatch, log=_discard_log("fmi2"), status=status)
    assert receipt["levels"]["L1"] == "fail"
    assert code == 1


@pytest.mark.parametrize(
    ("scenario", "fmi"),
    [("S2-3600", "fmi2"), ("S3", "fmi3")],
    ids=["S2-3600", "S3-fmi3-cut-at-refusal"],
)
def test_judge_fails_a_run_whose_results_matlab_did_not_finish_writing(tmp_path, monkeypatch, scenario, fmi):
    """A result file cut short by a failed write is not a run: it can end where an honoured refusal would."""
    _, out, _, _ = _prepared(tmp_path, monkeypatch, scenarios=(scenario,))
    _host_table(scenario, fmi).to_csv(out / f"simulink-{fmi}-{scenario}.csv", index=False)
    status = _status(written=False, error_id="MATLAB:badfid", error_message="writeResults failed")
    (out / f"simulink-{fmi}-{scenario}.status.json").write_text(json.dumps(status))
    (out / f"simulink-{fmi}-{scenario}.log").write_text(_discard_log(fmi))
    code, receipt = _judge(out, scenario, fmi)
    assert receipt["levels"]["L1"] == "fail"
    if scenario == "S3":
        assert receipt["levels"]["L3"] == "fail"
    assert code == 1


@pytest.mark.parametrize(
    "log",
    [
        _discard_log("fmi3"),
        _discard_log("fmi2") + _discard_log("fmi2", at="12600.0"),
        _discard_log("fmi2") + _discard_log("fmi3"),
        _discard_log("fmi2") + _discard_log("fmi2", at="nan"),
        _discard_log("fmi2") + _terminated_line(at="12600"),
        _discard_log("fmi2") + _terminated_line(fmi="fmi3"),
        _discard_log("fmi2") + _terminated_line(at="soon"),
        _discard_log("fmi2") + "fmi2DoStep returned fmi2Discard at 12600 s\n",
        _discard_log("fmi2").rstrip("\n") + " fmi2DoStep returned fmi2Discard at 12600 s\n" + _terminated_line(),
        _discard_log("fmi2") + _terminated_line().rstrip("\n") + " Another fmi2Discard from '12600'.\n",
        _discard_log("fmi2") + _terminated_line().replace("'fmi2Terminated'", "'fmi3Terminated'"),
        _discard_log("fmi2")
        + _terminated_line().replace("'tmhpCompat/FMU'", "'tmhpCompat/FMU fmi3Discard at 12600 s'"),
    ],
    ids=[
        "other-fmi-version",
        "a-later-refusal",
        "both-versions",
        "a-refusal-at-no-time",
        "simulink-ended-another-step",
        "simulink-names-another-version",
        "simulink-names-no-time",
        "a-discard-in-another-form",
        "more-on-the-fmu-line",
        "more-on-the-simulink-line",
        "simulink-names-another-flag",
        "simulink-names-another-block",
    ],
)
def test_l3_fails_when_the_log_shows_another_refusal(tmp_path, monkeypatch, log):
    """Every refusal in the log must be this FMI version's, at the refusal time: any other is another step."""
    code, receipt = _judge_s3(tmp_path, monkeypatch, log=log)
    assert receipt["levels"]["L3"] == "fail"
    assert code == 1
