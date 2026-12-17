"""The OpenModelica host driver (OMSimulator): the Lua script it writes and how it reads the result file."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from .hosts.openmodelica.run import (
    COLUMN_MAP,
    MODEL,
    TEMPLATE,
    UNRECORDED,
    blocked_reason,
    l0_status,
    l3_status,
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
        result_csv=Path("out.csv"),
    )
    assert f'oms_setStopTime("{MODEL}", 172800)' in script
    assert f'oms_setFixedStepSize("{MODEL}.root", 900)' in script
    assert f'oms_setLoggingInterval("{MODEL}", 900)' in script
    assert f'oms_setResultFile("{MODEL}", "out.csv")' in script
    assert f'oms_addSubModel("{MODEL}.root.fmu", "TmhpAshpbSlave.fmu")' in script
    assert f'oms_addSubModel("{MODEL}.root.inp", "in-S1.csv")' in script
    for name, value in (("hp_capacity", "15000"), ("T_tank_w_init", "55"), ("T_sur", "20")):
        assert f'oms_setReal("{MODEL}.root.fmu.{name}", {value})' in script
    assert f'oms_setString("{MODEL}.root.fmu.ref", "R32")' in script
    for name in INPUTS:
        assert f'oms_addConnection("{MODEL}.root.inp.{name}", "{MODEL}.root.fmu.{name}")' in script
    assert script.index("oms_setReal") < script.index("oms_instantiate")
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
