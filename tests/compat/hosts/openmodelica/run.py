"""Run one scenario through OMSimulator, OpenModelica's FMI co-simulation host, and leave a receipt.

``python -m tests.compat.hosts.openmodelica.run --omsimulator PATH --fmi fmi2|fmi3 --scenario ID --out DIR``

The driver writes a Lua script (``simulate.lua.in``) that puts the FMU and the scenario's input table into a
weakly coupled system on the scenario's grid, sets every parameter after ``oms_instantiate`` (OMSimulator 2.1.3
drops a String parameter set before it), and records the FMU's inputs and outputs.
OpenModelica's own ``importFMU`` takes FMI 2.0 Model Exchange only, so OMSimulator is the OpenModelica host
for these Co-Simulation FMUs.

Levels: L0 that OMSimulator loads the archive without complaining about its ``modelDescription.xml``; L1 that
the run reached ``oms_simulate`` with status ok, wrote results and exited cleanly (a signal after every call
returned ok is the known exit crash of issue #315, noted in the receipt); L2 the comparison with the same-commit
reference (``python -m tests.compat check``), leaving out ``failure_reason``, a String output OMSimulator does
not record; L3, for S3, that OMSimulator logged the discard, ended the run at the refused step, and recorded the
outputs unchanged there. OMSimulator writes result rows at the end of the refused step, which the reference does
not have: L2 compares the rows up to the refusal time (``<stem>.until-refusal.csv``). OMSimulator 2.1.3 refuses
FMI 3.0 archives, which the receipt records as ``blocked`` with OMSimulator's message; a blocked run exits 1.
So does a host that never ran: OMSimulator missing (its ``apt`` install failed) or answering ``--version`` with
nothing, or for the Buildings run a weather FMU omc did not export. Those receipts quote the end of each
``--setup-log``.

The Buildings run (``--buildings``) has OMSimulator write its ``.mat`` result instead of CSV: the CSV writer
rounds to 12 significant digits, and the inputs the FMU received, which L2 replays the reference on, must be
read as the FMU got them. The driver decodes the ``.mat`` (:func:`read_mat_result`) to ``<stem>.csv`` with
every value at full precision, and L1, L2, the replay and L4 read that file.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import signal
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.io

from ... import __main__ as compat_cli
from ...compare import TIME_TOL, read_host_csv
from ...inputs_check import check_delivered_inputs, replay_problem
from ...receipt import LEVELS, build_receipt, default_run
from ...scenarios import INPUTS, OUTPUTS_EXACT, OUTPUTS_REAL, SCENARIOS, Scenario, native_reference
from .._common import (
    BLOCKED_COUPLED_LEVELS,
    VERSION_TIMEOUT_S,
    Probe,
    build_fmu_for,
    did_not_start,
    number_text,
    python_env,
    with_setup_logs,
    write_blocked_receipt,
)

TEMPLATE = Path(__file__).with_name("simulate.lua.in")
#: The script that couples the FMU with the Buildings weather reader (level L4).
COUPLED_TEMPLATE = Path(__file__).with_name("coupled.lua.in")
#: The Modelica model of the weather reader, exported by ``export_weather.mos`` as ``TmhpBuildingsWeather.fmu``.
WEATHER_MODEL = Path(__file__).with_name("TmhpBuildingsWeather.mo")
#: L4 tolerance on the electric energy Modelica integrates against the replayed reference.
ENERGY_RTOL = 1e-6
#: The OMSimulator model name; result columns are ``<MODEL>.root.fmu.<variable>``.
MODEL = "m"
#: Outputs OMSimulator does not write to its result file (it records Real, Integer and Boolean signals only).
UNRECORDED = ("failure_reason",)
#: Result column -> standard name, for every recorded output and every input the FMU received.
COLUMN_MAP: Mapping[str, str] = {
    f"{MODEL}.root.fmu.{name}": name
    for name in (*OUTPUTS_REAL, *(n for n in OUTPUTS_EXACT if n not in UNRECORDED), *INPUTS)
}

_STATUS = re.compile(r"^tmhp-compat (?P<call>.+) status (?P<status>-?\d+)\s*$", re.MULTILINE)
#: A call of the Lua script, which echoes its status under this name.
_CALL = re.compile(r'^step\("(?P<call>[^"]+)"', re.MULTILINE)
_DISCARD = "fmi2_doStep discarded"
_SCHEMA = "does not conform"
_REFUSED_VERSION = re.compile(r"^.*upported FMI version.*$", re.MULTILINE)


def _lua_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _setters(scenario: Scenario, model_name: str) -> str:
    lines = []
    for name, value in scenario.parameters.items():
        call = "oms_setString" if isinstance(value, str) else "oms_setReal"
        literal = _lua_string(value) if isinstance(value, str) else number_text(value)
        lines.append(f'step("set {name}", {call}("{model_name}.root.fmu.{name}", {literal}))')
    return "\n".join(lines)


def _connections(model_name: str, pairs: Sequence[tuple[str, str]]) -> str:
    root = f"{model_name}.root"
    return "\n".join(
        f'step("addConnection {target}", oms_addConnection("{root}.{source}", "{root}.{target}"))'
        for source, target in pairs
    )


def _fill(template: str, fields: Mapping[str, str]) -> str:
    script = template
    for key, value in fields.items():
        script = script.replace(f"@{key}@", value)
    return script


def _grid(scenario: Scenario, model_name: str, fmu: Path, inputs_csv: Path, result_file: Path) -> dict[str, str]:
    return {
        "TEMP": "./temp/",
        "MODEL": model_name,
        "FMU": fmu.as_posix(),
        "INPUTS": inputs_csv.as_posix(),
        "RESULT": result_file.as_posix(),
        "PARAMETERS": _setters(scenario, model_name),
        "STOP": number_text(scenario.stop_s),
        "STEP": number_text(scenario.step_s),
    }


def render_script(
    template: str, *, fmu: Path, model_name: str, scenario: Scenario, inputs_csv: Path, result_file: Path
) -> str:
    """The Lua script of one run: ``template`` with every ``@PLACEHOLDER@`` filled for ``scenario``."""
    fields = _grid(scenario, model_name, fmu, inputs_csv, result_file)
    fields["CONNECTIONS"] = _connections(model_name, [(f"inp.{name}", f"fmu.{name}") for name in INPUTS])
    return _fill(template, fields)


#: Signal flow of the coupled run: the weather reader drives the outdoor air, the scenario table the draw and
#: supply water, and the FMU's electric power goes back to Modelica's integrator.
COUPLED_CONNECTIONS: tuple[tuple[str, str], ...] = (
    ("wea.T0", "fmu.T0"),
    ("wea.RH_out", "fmu.RH_out"),
    ("inp.dhw_draw", "fmu.dhw_draw"),
    ("inp.T_sup_w", "fmu.T_sup_w"),
    ("fmu.E_tot", "wea.E_tot"),
)
#: The scenario columns the table still supplies in the coupled run.
COUPLED_TABLE_INPUTS = ("dhw_draw", "T_sup_w")


def render_coupled_script(
    template: str,
    *,
    fmu: Path,
    weather_fmu: Path,
    model_name: str,
    scenario: Scenario,
    inputs_csv: Path,
    result_file: Path,
) -> str:
    """The Lua script of the Buildings run: the FMU, the weather reader ``wea`` and the table, on ``scenario``'s grid.

    ``result_file`` ending in ``.mat`` makes OMSimulator write OpenModelica's MAT v4 result (full precision).
    """
    fields = _grid(scenario, model_name, fmu, inputs_csv, result_file)
    fields["WEATHER"] = weather_fmu.as_posix()
    fields["CONNECTIONS"] = _connections(model_name, COUPLED_CONNECTIONS)
    return _fill(template, fields)


def write_table_csv(scenario: Scenario, path: Path, columns: Sequence[str] = INPUTS) -> None:
    """The scenario's ``columns`` as an OMSimulator table, with the last row repeated at ``stop_s``.

    OMSimulator interpolates a table linearly and refuses a time past its last row; the inputs only change
    at communication points, where the table holds its rows exactly, and the extra row keeps the table
    defined up to the end of the run.
    """
    table = scenario.inputs[["time", *columns]]
    last = table.iloc[[-1]].assign(time=scenario.stop_s)
    pd.concat([table, last]).to_csv(path, index=False, float_format=lambda v: repr(float(v)))


def call_status(console: str, call: str) -> int | None:
    """The status the script echoed for ``call`` (``"simulate"``, ``"terminate"`` …), or ``None`` if never called."""
    for match in _STATUS.finditer(console):
        if match["call"] == call:
            return int(match["status"])
    return None


def simulate_status(console: str) -> int | None:
    """The status ``oms_simulate`` returned, as the script echoed it, or ``None`` if it was never called."""
    return call_status(console, "simulate")


def script_calls(script: str) -> tuple[str, ...]:
    """The calls of a rendered Lua script, in order, by the name each echoes with its status."""
    return tuple(match["call"] for match in _CALL.finditer(script))


def calls_ok(console: str, calls: Sequence[str]) -> bool:
    """Whether the console echoes every one of ``calls``, in order and nothing else, each with status 0."""
    echoed = [(match["call"], int(match["status"])) for match in _STATUS.finditer(console)]
    return bool(calls) and echoed == [(call, 0) for call in calls]


def exit_crash_note(console: str, returncode: int, calls: Sequence[str]) -> str | None:
    """The receipt note for OMSimulator dying at exit after every call of its script returned ok, else ``None``.

    With the TMHP FMU loaded, OMSimulator 2.1.3 sometimes dies at process exit (about one run in sixteen),
    after ``oms_delete`` returned ok and the result file was closed: PythonFMU finalizes Python from an exit
    handler, the garbage collector then writes into a type object scipy's ``_uarray`` module has already
    freed, and PythonFMU reads instance memory an earlier exit handler deleted (valgrind; issue #315). That
    crash ends in SIGSEGV or in SIGABRT from glibc's heap checks. Only one of those two signals, after every
    call of the script (``calls``, :func:`script_calls`) echoed ok, ``oms_delete`` included, is that crash.
    """
    if returncode not in (-signal.SIGSEGV, -signal.SIGABRT) or not calls_ok(console, calls):
        return None
    return (
        f"OMSimulator exited with {signal.Signals(-returncode).name} after every call of the script returned ok, "
        "oms_delete included: the known use-after-free at process exit (PythonFMU finalizing Python, scipy "
        "_uarray), after the result file was closed; see https://github.com/bet-lab/TMHP/issues/315"
    )


def l1_status(console: str, *, returncode: int, produced: bool, calls: Sequence[str]) -> str:
    """Pass when results were written, every call of the script echoed ok and OMSimulator exited 0.

    The script stops at the first call that does not return ok, and OMSimulator then exits with 1. The known
    crash at exit after every call returned ok (:func:`exit_crash_note`) counts as a clean exit.
    """
    exited = returncode == 0 or exit_crash_note(console, returncode, calls) is not None
    return "pass" if produced and exited and calls_ok(console, calls) else "fail"


def read_result(path: Path, column_map: Mapping[str, str] | None = None) -> pd.DataFrame | None:
    """The result table with numeric times, or ``None`` when it is missing, empty, unreadable or has a bad time."""
    if not path.exists() or path.stat().st_size == 0:
        return None
    try:
        table = read_host_csv(path, column_map)
    except (OSError, ValueError):
        return None
    times = pd.to_numeric(table["time"], errors="coerce")
    if table.empty or bool(times.isna().any()):
        return None
    return table.assign(time=times.astype(float))


#: The ``Aclass`` rows of OpenModelica's result file as OMSimulator writes it: a transposed binary trajectory.
MAT_CLASS = ("Atrajectory", "1.1", "", "binTrans")


def _strings(chars: np.ndarray) -> list[str]:
    return ["".join(row).rstrip("\x00 ") for row in chars]


def read_mat_result(path: Path) -> pd.DataFrame | None:
    """Every variable of an OMSimulator ``.mat`` result at full precision, one column per variable.

    OpenModelica's MAT v4 layout: ``name`` holds one variable name per column, and ``dataInfo`` says where
    each variable is. Matrix 2 (``data_2``, one row per signal and one column per time) holds the signals and
    matrix 0 the time; matrix 1 (``data_1``) holds the parameters, one value for the whole run. A negative row
    number means the variable is that row negated (an alias). ``None`` when the file is missing, empty,
    unreadable, not in this layout, or names a variable twice.
    """
    try:
        return _decode_mat(path)
    except Exception:  # noqa: BLE001 - scipy and numpy raise several types for a damaged file; any is no result
        return None


def _decode_mat(path: Path) -> pd.DataFrame | None:
    if not path.exists() or path.stat().st_size == 0:
        return None
    raw = scipy.io.loadmat(path, chars_as_strings=False)
    aclass = tuple(_strings(raw["Aclass"]))
    names = _strings(raw["name"].T)
    info = np.asarray(raw["dataInfo"], dtype=np.int64)
    signals = np.asarray(raw["data_2"], dtype=np.float64)
    parameters = np.asarray(raw["data_1"], dtype=np.float64) if "data_1" in raw else None
    if aclass != MAT_CLASS or signals.ndim != 2 or info.shape != (4, len(names)) or len(set(names)) != len(names):
        return None
    if parameters is not None and (parameters.ndim != 2 or parameters.shape[1] == 0):
        return None
    columns: dict[str, np.ndarray] = {}
    for name, matrix, row in zip(names, info[0], info[1], strict=True):
        source = parameters if matrix == 1 else signals
        if source is None or matrix not in (0, 1, 2) or not 1 <= abs(row) <= source.shape[0]:
            return None
        values = source[abs(row) - 1] * (1.0 if row > 0 else -1.0)
        columns[name] = np.full(signals.shape[1], values[0]) if matrix == 1 else values
    if "time" not in columns:
        return None
    table = pd.DataFrame(columns)
    return table[["time", *(name for name in table.columns if name != "time")]]


def write_full_precision_csv(table: pd.DataFrame, path: Path) -> None:
    """``table`` as CSV with every float as its shortest round-trip repr, so reading it back loses nothing."""
    table.to_csv(path, index=False, float_format=lambda v: repr(float(v)))


def l0_status(console: str) -> str:
    """Pass when the FMU submodel loaded (status 0) and OMSimulator did not reject its modelDescription."""
    loaded = any(m["call"] == "addSubModel fmu" and m["status"] == "0" for m in _STATUS.finditer(console))
    return "pass" if loaded and _SCHEMA not in console else "fail"


def l3_status(scenario: Scenario, *, console: str, table: pd.DataFrame | None) -> str:
    """``n/a`` without a refusal in the scenario; else whether OMSimulator honoured it.

    OMSimulator 2.1.3 answers ``fmi2Discard`` by logging ``fmi2_doStep discarded``, setting its stop time to
    the end of the refused step and writing result rows there; ``oms_simulate`` still returns ok. Pass needs
    that line, status 0, a result ``table`` (standard column names) whose last time lies within the refused
    step, and every row after the refusal time repeating the outputs of the last row at it: the refused step
    left the FMU's outputs as they were.
    """
    if scenario.reject_at_s is None:
        return "n/a"
    if _DISCARD not in console or simulate_status(console) != 0 or table is None or table.empty:
        return "fail"
    reject = scenario.reject_at_s
    times = table["time"].astype(float)
    if not reject - TIME_TOL <= float(times.max()) <= reject + scenario.step_s + TIME_TOL:
        return "fail"
    outputs = [name for name in (*OUTPUTS_REAL, *OUTPUTS_EXACT) if name not in UNRECORDED]
    at_refusal = table[(times - reject).abs() <= TIME_TOL]
    if at_refusal.empty or any(name not in table.columns for name in outputs):
        return "fail"
    kept = at_refusal.iloc[-1][outputs]
    after = table.loc[times > reject + TIME_TOL, outputs]
    return "pass" if (after == kept).to_numpy().all() else "fail"


def until_refusal(table: pd.DataFrame, scenario: Scenario) -> pd.DataFrame:
    """The rows L2 compares: up to the refusal time in a scenario with one, else every row.

    The rows OMSimulator writes at the end of a refused step have no counterpart in the reference, which ends
    at the refusal; L3 checks them instead.
    """
    if scenario.reject_at_s is None:
        return table
    return table[table["time"].astype(float) <= scenario.reject_at_s + TIME_TOL]


def delivered_inputs(table: pd.DataFrame, scenario: Scenario) -> pd.DataFrame:
    """The inputs the FMU ran each step on: the last row at each time before ``stop_s`` (standard names).

    OMSimulator writes a row before and a row after it sets the inputs at a communication point; the step
    starting there runs on the second. The stop time starts no step.
    """
    steps = table[table["time"].astype(float) < scenario.stop_s - TIME_TOL]
    return steps.drop_duplicates("time", keep="last")[["time", *INPUTS]].reset_index(drop=True)


def expected_energy(reference: pd.DataFrame, step_s: float) -> float:
    """The electric energy [J] Modelica integrates from ``reference``'s ``E_tot`` [W].

    During a step the integrator's input is the ``E_tot`` the FMU reported at the step's start (the power of
    the step before), so the sum covers every row but the last.
    """
    return step_s * math.fsum(float(v) for v in reference["E_tot"].iloc[:-1])


def energy_at_stop(table: pd.DataFrame, scenario: Scenario) -> float | None:
    """``E_el`` [J] in the last row at ``scenario.stop_s``, or ``None`` when the result has no row there.

    A non-numeric cell reads as NaN, which fails L4.
    """
    at_stop = table[(table["time"].astype(float) - scenario.stop_s).abs() <= TIME_TOL]
    if at_stop.empty:
        return None
    return float(pd.to_numeric(at_stop["E_el"], errors="coerce").iloc[-1])


def l4_status(problems: Sequence[str], *, energy: float | None, expected: float, rtol: float = ENERGY_RTOL) -> str:
    """Pass when the delivered inputs raised no ``problems`` and ``energy`` matches ``expected`` within ``rtol``."""
    if problems or energy is None or not math.isfinite(energy):
        return "fail"
    return "pass" if math.isclose(energy, expected, rel_tol=rtol, abs_tol=0.0) else "fail"


def blocked_reason(console: str) -> str | None:
    """OMSimulator's message when it refuses the archive's FMI version, else ``None``."""
    match = _REFUSED_VERSION.search(console)
    return None if match is None else f"OMSimulator refused the archive: {match.group(0).strip()}"


def _run(
    command: Sequence[str], *, cwd: Path, env: Mapping[str, str] | None = None, timeout: float = 3600
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(command),
        cwd=cwd,
        env=None if env is None else dict(env),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=timeout,
    )


def omsimulator_version(omsimulator: Path, cwd: Path) -> tuple[str, None] | tuple[None, str]:
    """``(version, None)`` from ``OMSimulator --version``, or ``(None, why it counts as not started)``."""
    try:
        probe: Probe = _run([str(omsimulator), "--version"], cwd=cwd, timeout=VERSION_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as error:  # not installed, not runnable, or hung
        probe = error
    if not isinstance(probe, subprocess.CompletedProcess) or probe.returncode != 0 or not probe.stdout.strip():
        return None, did_not_start("OMSimulator", probe)
    return probe.stdout.strip().removeprefix("OMSimulator ").strip(), None


def main(argv: Sequence[str] | None = None) -> int:
    """Run the scenario and write ``DIR/receipt-omsimulator-<fmi>-<scenario>.json``; 0 when every level passes.

    A blocked run returns 1 as well (spec §6): its receipt records OMSimulator's refusal as ``blocked``.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--omsimulator", required=True, type=Path)
    parser.add_argument("--fmi", required=True, choices=("fmi2", "fmi3"))
    parser.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--buildings",
        type=Path,
        metavar="WEATHER_FMU",
        help="couple the FMU with this export of TmhpBuildingsWeather.mo instead of the scenario's weather (L4)",
    )
    parser.add_argument("--buildings-version", default="14.0.0", help="the Buildings release the FMU was built with")
    parser.add_argument(
        "--setup-log",
        action="append",
        default=[],
        type=Path,
        help="log of a step that installed the host (or exported the weather FMU); a blocked receipt quotes its "
        "end (repeatable)",
    )
    args = parser.parse_args(argv)

    scenario = SCENARIOS[args.scenario]
    out: Path = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.buildings is not None:
        if args.fmi != "fmi2" or scenario.reject_at_s is not None:
            parser.error("--buildings runs the FMI 2.0 FMU on a scenario without a refusal")
        return _run_buildings(args, scenario, out)
    stem = f"omsimulator-{args.fmi}-{scenario.id}"
    receipt = out / f"receipt-{stem}.json"
    result = out / f"{stem}.csv"
    judged = out / f"{stem}.until-refusal.csv"
    for stale in (receipt, result, judged):  # an earlier run's files must not be judged
        stale.unlink(missing_ok=True)
    fmu = build_fmu_for(args.fmi, out / "fmu")
    version, problem = omsimulator_version(args.omsimulator, out)
    if version is None:
        return _blocked(args, receipt, scenario=scenario, path=f"{args.fmi}-cs", fmu=fmu, problem=problem)

    inputs = out / f"table-{scenario.id}.csv"
    write_table_csv(scenario, inputs)
    script = out / f"{stem}.lua"
    script.write_text(
        render_script(
            TEMPLATE.read_text(encoding="utf-8"),
            fmu=fmu.relative_to(out),
            model_name=MODEL,
            scenario=scenario,
            inputs_csv=inputs.relative_to(out),
            result_file=result.relative_to(out),
        ),
        encoding="utf-8",
    )
    calls = script_calls(script.read_text(encoding="utf-8"))
    done = _run([str(args.omsimulator), script.name], cwd=out, env=python_env(os.environ))
    console = f"{done.stdout}\n{done.stderr}"
    (out / f"{stem}.console.txt").write_text(f"$ returncode {done.returncode}\n{console}", encoding="utf-8")
    host = {"name": "OMSimulator", "version": version}
    path = f"{args.fmi}-cs"
    fmi_version = {"fmi2": "2.0", "fmi3": "3.0"}[args.fmi]

    reason = blocked_reason(console)
    if reason is not None:
        record = build_receipt(
            host=host,
            path=path,
            scenario=scenario.id,
            levels={level: "blocked" for level in LEVELS if level != "L4"},
            run=default_run(),
            artifact=fmu,
            fmi_version=fmi_version,
            blocked_reason=reason,
        )
        receipt.write_text(json.dumps(record, indent=2) + "\n")
        print(f"OMSimulator {args.fmi} {scenario.id}: blocked ({reason})")
        # A blocked host fails the job (spec §6), so it does not look green: OMSimulator 2.1.3 loads FMI 2.0 only.
        return 1

    table = read_result(result)
    host_csv = result
    if table is not None and scenario.reject_at_s is not None:
        until_refusal(table, scenario).to_csv(judged, index=False, float_format=lambda v: repr(float(v)))
        host_csv = judged
    l0 = l0_status(console)
    standard = None if table is None else table.rename(columns=dict(COLUMN_MAP))
    l3 = l3_status(scenario, console=console, table=standard)
    l1 = l1_status(console, returncode=done.returncode, produced=table is not None, calls=calls)
    print(f"OMSimulator {host['version']} {args.fmi} {scenario.id}: rc={done.returncode} L0={l0} L1={l1} L3={l3}")
    if table is None:
        print(console[-4000:], file=sys.stderr)
    column_map = out / "column-map.json"
    column_map.write_text(json.dumps(dict(COLUMN_MAP), indent=2) + "\n")
    check = [
        "check",
        "--scenario",
        scenario.id,
        "--fmi",
        args.fmi,
        "--host-csv",
        str(host_csv),
        "--host",
        host["name"],
        "--host-version",
        host["version"],
        "--path",
        path,
        "--receipt",
        str(receipt),
        "--artifact",
        str(fmu),
        "--column-map",
        str(column_map),
        "--level-l0",
        l0,
        "--level-l1",
        l1,
    ]
    for name in UNRECORDED:
        check += ["--unrecorded", name]
    if (note := exit_crash_note(console, done.returncode, calls)) is not None:
        check += ["--note", note]
    if l3 != "n/a":
        check += ["--level-l3", l3]
    compared = compat_cli.main(check)
    return 0 if compared == 0 and l0 == l1 == "pass" and l3 != "fail" else 1


def _run_buildings(args: argparse.Namespace, scenario: Scenario, out: Path) -> int:
    """The L4 run: the FMU coupled with the Buildings weather reader; 0 when L0, L1, L2 and L4 pass.

    The reader supplies ``T0`` and ``RH_out``, so L2 compares with the reference replayed on the inputs the FMU
    received (``--replay-inputs``), and L4 checks those inputs' units and Modelica's integral of ``E_tot``.
    """
    stem = f"omsimulator-buildings-fmi2-{scenario.id}"
    receipt = out / f"receipt-{stem}.json"
    mat = out / f"{stem}.mat"  # what OMSimulator writes
    result = out / f"{stem}.csv"  # the .mat decoded at full precision: what L1, L2, the replay and L4 read
    replay = out / f"{stem}.delivered-inputs.csv"
    for stale in (receipt, mat, result, replay):  # an earlier run's files must not be judged
        stale.unlink(missing_ok=True)
    fmu = build_fmu_for("fmi2", out / "fmu")
    version, problem = omsimulator_version(args.omsimulator, out)
    if version is not None and not (args.buildings.is_file() and args.buildings.stat().st_size > 0):
        problem = f"the Buildings weather reader was not exported: {args.buildings} is missing or empty"
    if version is None or problem is not None:
        return _blocked(
            args,
            receipt,
            scenario=scenario,
            path="fmi2-cs+buildings-weather",
            fmu=fmu,
            problem=problem,
            levels=BLOCKED_COUPLED_LEVELS,
            version=f"{version or 'unknown'} (Buildings {args.buildings_version})",
        )

    inputs = out / f"table-buildings-{scenario.id}.csv"
    write_table_csv(scenario, inputs, COUPLED_TABLE_INPUTS)
    script = out / f"{stem}.lua"
    script.write_text(
        render_coupled_script(
            COUPLED_TEMPLATE.read_text(encoding="utf-8"),
            fmu=fmu.relative_to(out),
            weather_fmu=args.buildings.resolve(),
            model_name=MODEL,
            scenario=scenario,
            inputs_csv=inputs.relative_to(out),
            result_file=mat.relative_to(out),
        ),
        encoding="utf-8",
    )
    calls = script_calls(script.read_text(encoding="utf-8"))
    done = _run([str(args.omsimulator), script.name], cwd=out, env=python_env(os.environ))
    decoded = read_mat_result(mat)
    if decoded is not None:
        write_full_precision_csv(decoded, result)
    console = f"{done.stdout}\n{done.stderr}"
    (out / f"{stem}.console.txt").write_text(f"$ returncode {done.returncode}\n{console}", encoding="utf-8")
    column_map = {**COLUMN_MAP, f"{MODEL}.root.wea.E_el": "E_el"}
    map_file = out / "column-map-buildings.json"
    map_file.write_text(json.dumps(column_map, indent=2) + "\n")

    table = read_result(result, column_map)
    l0 = l0_status(console)
    l1 = l1_status(console, returncode=done.returncode, produced=table is not None, calls=calls)
    l4 = "fail"
    if table is not None and all(name in table.columns for name in INPUTS):
        # The replay is written whenever the inputs were recorded: L2 on this path is judged on them alone.
        delivered = delivered_inputs(table, scenario)
        write_full_precision_csv(delivered, replay)
        problems = check_delivered_inputs(delivered)
        unusable = replay_problem(delivered, scenario)  # a non-number, a missing step, a step off the grid
        if unusable is not None:
            problems.append(unusable)
        energy = energy_at_stop(table, scenario) if "E_el" in table.columns else None
        if energy is None:
            problems.append(f"the result has no E_el at the stop time {scenario.stop_s} s")
        expected = math.nan
        if not problems:
            try:
                replayed = native_reference(scenario, "fmi2", inputs=delivered.astype(float))
                expected = expected_energy(replayed, scenario.step_s)
            except (RuntimeError, ValueError) as error:  # a refused step, or an input value the model rejects
                problems.append(str(error))
        l4 = l4_status(problems, energy=energy, expected=expected)
        print(f"Buildings coupling: E_el = {energy!r} J, expected {expected!r} J; inputs: {problems or 'in range'}")
    print(f"OMSimulator {version} + Buildings {args.buildings_version} {scenario.id}: L0={l0} L1={l1} L4={l4}")
    if table is None:
        print(console[-4000:], file=sys.stderr)
    host_version = f"{version} (Buildings {args.buildings_version})"
    check = [
        "check",
        "--scenario",
        scenario.id,
        "--fmi",
        "fmi2",
        "--host-csv",
        str(result),
        "--host",
        "OMSimulator",
        "--host-version",
        host_version,
        "--path",
        "fmi2-cs+buildings-weather",
        "--receipt",
        str(receipt),
        "--artifact",
        str(fmu),
        "--column-map",
        str(map_file),
        "--level-l0",
        l0,
        "--level-l1",
        l1,
        "--level-l4",
        l4,
    ]
    check += ["--replay-inputs", str(replay)]  # a replay that could not be written fails L2 as invalid_replay
    for name in UNRECORDED:
        check += ["--unrecorded", name]
    if (note := exit_crash_note(console, done.returncode, calls)) is not None:
        check += ["--note", note]
    compared = compat_cli.main(check)
    return 0 if compared == 0 and l0 == l1 == l4 == "pass" else 1


def _blocked(
    args: argparse.Namespace,
    receipt: Path,
    *,
    scenario: Scenario,
    path: str,
    fmu: Path,
    problem: str | None,
    levels: Sequence[str] = ("L0", "L1", "L2", "L3"),
    version: str = "unknown",
) -> int:
    """Write the receipt of a run the host never did, with the setup logs' ends, and return 1 (spec §6)."""
    reason = with_setup_logs(problem or "OMSimulator did not start", args.setup_log)
    write_blocked_receipt(
        receipt,
        host={"name": "OMSimulator", "version": version},
        path=path,
        scenario=scenario,
        fmi=args.fmi,
        reason=reason,
        levels=levels,
        artifact=fmu,
    )
    print(f"OMSimulator {path} {scenario.id}: blocked\n{reason}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
