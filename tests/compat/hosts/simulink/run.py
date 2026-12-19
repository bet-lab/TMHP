"""Run the scenarios through the Simulink FMU block in MATLAB and leave a receipt per scenario.

MATLAB is licensed on a public repository's CI only inside the ``matlab-actions/run-command`` step, so one
driver run has three parts:

``python -m tests.compat.hosts.simulink.run prepare --fmi fmi2|fmi3 --out DIR --env-file FILE ID...``
    builds the FMU and writes, per scenario, its inputs (``in-<ID>.csv``, and ``in-<ID>.bin`` as raw float64
    rows for MATLAB) and ``simulink-<fmi>-<ID>.m``, the one ``run_scenario(...)`` call that runs it
    (``run_scenario.m`` builds the model in code). It appends to ``FILE`` (``$GITHUB_ENV``) the environment
    the MATLAB steps must run with and the command that puts MATLAB in ``DIR``.
one MATLAB step per scenario
    runs ``TMHP_SIMULINK_SETUP eval(fileread('simulink-<fmi>-<ID>.m'))`` with ``LD_PRELOAD``, ``PYTHONPATH``
    and ``PYTHONHOME`` set from ``TMHP_SIMULINK_*``. A session runs one scenario: PythonFMU finalizes the
    embedded Python when Simulink unloads the FMU after a simulation, and a second simulation in the same
    session crashes MATLAB in ``fmi2Instantiate``. ``run_scenario`` writes ``simulink-<fmi>-<ID>.csv``
    (time, the inputs the block received, its outputs) and ``simulink-<fmi>-<ID>.status.json``.
``python -m tests.compat.hosts.simulink.run judge --fmi fmi2|fmi3 --scenario ID --out DIR``
    turns them into ``DIR/receipt-simulink-<fmi>-<ID>.json``.

``run_scenario`` first writes and closes ``simulink-<fmi>-<ID>.started``. A scenario that left no trace (no
``.started``, status or result, and an empty or missing log: MATLAB did not start, for a licence or setup failure)
gets a receipt with L0–L3 ``blocked`` and the reason, and ``judge`` exits 1; any trace makes it a run MATLAB
died in, judged ``fail``.

Levels: L0 that the FMU block took the archive with every input and output port; L1 that ``sim`` completed
without an error and the results were written whole; L2 the comparison with the same-commit reference (``python -m tests.compat
check``); L3, for the scenario that must be refused (S3), that Simulink showed the FMU's refusal, ended the run
within the refused step and kept the outputs there (see :func:`l3_status`).

MATLAB holds its own HDF5 library in the process, so the FMU's embedded Python must not load h5py, whose HDF5
symbols would resolve to MATLAB's older library. ``import tmhp`` does not load pvlib, which loads h5py (#317), so
only libpython is preloaded.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import sysconfig
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pandas as pd

from ... import __main__ as compat_cli
from ...compare import TIME_TOL, read_host_csv
from ...scenarios import INPUTS, OUTPUTS_EXACT, OUTPUTS_REAL, SCENARIOS, Scenario, write_inputs_csv
from .._common import REPO_ROOT, build_fmu_for, libpython, number_text, write_blocked_receipt

#: The folder of ``run_scenario.m``, which the MATLAB command adds to the path.
SCRIPT_DIR = Path(__file__).resolve().parent
#: Prefix of the variables ``prepare`` writes for the MATLAB step.
ENV_PREFIX = "TMHP_SIMULINK_"
#: The FMU's refusal as Simulink displays it (FMU debug logging redirected to the MATLAB command window), a
#: whole line; the FMU's reason follows.
_REFUSAL = re.compile(
    r"Log from FMU: \[category:logStatusDiscard, status:(?P<fmi>fmi[23])Discard\] "
    r"doStep at t = (?P<time>\S+) s rejected: (?P<reason>.*)"
)
#: Simulink's own diagnostic when it ends an FMI 2.0 run on the refusal, a whole line; ``tmhpCompat/FMU`` is the
#: block ``run_scenario.m`` builds.
_HOST_REFUSAL = re.compile(
    r"'(?P<flag>fmi[23])Terminated' flag was set to true for FMU 'tmhpCompat/FMU' after '(?P<fmi>fmi[23])DoStep' function "
    r"returns '(?P<status>fmi[23])Discard' during a step started from '(?P<time>[^']*)'\. "
    r"Simulation will stop after the current time step\."
)


def matlab_string(text: str) -> str:
    """``text`` as a MATLAB character vector literal."""
    return "'" + text.replace("'", "''") + "'"


def _matlab_value(value: float | str) -> str:
    return matlab_string(value) if isinstance(value, str) else number_text(value)


def _matlab_names(names: Sequence[str]) -> str:
    return "{" + ", ".join(matlab_string(name) for name in names) + "}"


def matlab_statement(
    *,
    inputs_bin: Path,
    fmu: Path,
    result_csv: Path,
    status_json: Path,
    scenario: Scenario,
    inputs: Sequence[str],
    outputs: Sequence[str],
) -> str:
    """The ``run_scenario`` call of one scenario: files, grid, parameters and the block's port names in order.

    ``inputs_bin`` holds the scenario's inputs as raw little-endian float64 rows: time, then ``inputs``.
    """
    parameters = "; ".join(f"{matlab_string(name)}, {_matlab_value(v)}" for name, v in scenario.parameters.items())
    arguments = [
        *(matlab_string(str(path)) for path in (inputs_bin, fmu, result_csv, status_json)),
        number_text(scenario.step_s),
        number_text(scenario.stop_s),
        "{" + parameters + "}",
        _matlab_names(inputs),
        _matlab_names(outputs),
    ]
    return f"run_scenario({', '.join(arguments)});"


def work_dir(out: Path) -> Path:
    """``out`` resolved; a path with whitespace is refused.

    PythonFMU builds the FMU's resource URI from the folder the importer extracts it to (Simulink extracts
    under the current folder), and a space there keeps the embedded Python from finding the adapter.
    """
    folder = out.resolve()
    if any(character.isspace() for character in str(folder)):
        raise ValueError(f"{folder}: the work folder must not contain whitespace")
    return folder


def port_names(fmu: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The archive's inputs and outputs in model description order, the order the FMU block numbers its ports."""
    with zipfile.ZipFile(fmu) as archive:
        root = ElementTree.fromstring(archive.read("modelDescription.xml"))
    variables = root.find("ModelVariables")
    found: dict[str, list[str]] = {"input": [], "output": []}
    for variable in [] if variables is None else list(variables):
        causality = variable.get("causality")
        if causality in found:
            found[causality].append(variable.get("name", ""))
    return tuple(found["input"]), tuple(found["output"])


def simulink_env(base: Mapping[str, str]) -> dict[str, str]:
    """``base`` plus what MATLAB needs to run the FMU's embedded Python.

    ``PYTHONPATH`` (this checkout and the environment's packages), ``PYTHONHOME`` (the interpreter's stdlib;
    MATLAB is not a Python executable the library could locate it from) and, on Linux, ``LD_PRELOAD``:
    libpython, ahead of any preload in ``base``.
    """
    env = dict(base)
    paths = [str(REPO_ROOT / "src"), sysconfig.get_paths()["purelib"]]
    if env.get("PYTHONPATH"):
        paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(paths)
    env["PYTHONHOME"] = sys.base_prefix
    if sys.platform.startswith("linux"):
        lib = libpython()
        if lib is None:
            raise RuntimeError(f"{sys.executable} has no shared libpython; the FMU's export library cannot load")
        env["LD_PRELOAD"] = ":".join(filter(None, [str(lib), env.get("LD_PRELOAD", "")]))
    return env


def write_inputs_bin(scenario: Scenario, inputs: Sequence[str], path: Path) -> None:
    """The scenario's ``time`` and ``inputs`` columns as raw little-endian float64 rows, for MATLAB's ``fread``.

    ``readmatrix`` does not always read a decimal back to the same double (one unit in the last place off),
    and the outputs move by far more than that; binary rows carry the values bit for bit.
    """
    scenario.inputs[["time", *inputs]].to_numpy(dtype="<f8").tofile(path)


def stem(fmi: str, scenario_id: str) -> str:
    return f"simulink-{fmi}-{scenario_id}"


def _run_files(out: Path, fmi: str, scenario_id: str) -> dict[str, Path]:
    name = stem(fmi, scenario_id)
    return {
        "result": out / f"{name}.csv",
        "status": out / f"{name}.status.json",
        "log": out / f"{name}.log",
        "started": out / f"{name}.started",
        "judged": out / f"{name}.until-refusal.csv",
        "receipt": out / f"receipt-{name}.json",
        "statement": out / f"{name}.m",
    }


def prepare(fmi: str, scenario_ids: Sequence[str], out: Path, env_file: Path) -> int:
    """Write each scenario's inputs and MATLAB statement, and the MATLAB steps' variables; 0 when done."""
    out.mkdir(parents=True, exist_ok=True)
    for scenario_id in scenario_ids:  # an earlier run's files must not be judged
        for path in _run_files(out, fmi, scenario_id).values():
            path.unlink(missing_ok=True)
    fmu = build_fmu_for(fmi, out / "fmu")  # type: ignore[arg-type]
    inputs, outputs = port_names(fmu)
    for scenario_id in scenario_ids:
        scenario = SCENARIOS[scenario_id]
        files = _run_files(out, fmi, scenario_id)
        write_inputs_csv(scenario, out / f"in-{scenario_id}.csv")
        rows = out / f"in-{scenario_id}.bin"
        write_inputs_bin(scenario, inputs, rows)
        statement = matlab_statement(
            inputs_bin=rows,
            fmu=fmu,
            result_csv=files["result"],
            status_json=files["status"],
            scenario=scenario,
            inputs=inputs,
            outputs=outputs,
        )
        files["statement"].write_text(statement + "\n", encoding="utf-8")
    env = simulink_env(os.environ)
    variables = {name: env.get(name, "") for name in ("LD_PRELOAD", "PYTHONPATH", "PYTHONHOME")}
    variables["SETUP"] = f"addpath({matlab_string(str(SCRIPT_DIR))}); cd({matlab_string(str(out))});"
    with env_file.open("a", encoding="utf-8") as handle:
        for name, value in variables.items():
            handle.write(f"{ENV_PREFIX}{name}={value}\n")
    print(f"prepared {len(scenario_ids)} Simulink run(s) of {fmu.name} in {out}")
    return 0


def read_status(path: Path) -> dict[str, Any] | None:
    """The status ``run_scenario`` wrote, or ``None`` when MATLAB left none (or an unreadable one)."""
    try:
        status = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return status if isinstance(status, dict) else None


def l0_status(status: Mapping[str, Any] | None) -> str:
    """Pass when the FMU block took the archive and shows one port per input and per output."""
    if status is None:
        return "fail"
    ports = status.get("inports") == len(INPUTS) and status.get("outports") == len(OUTPUTS_REAL) + len(OUTPUTS_EXACT)
    return "pass" if status.get("loaded") is True and ports else "fail"


def read_result(path: Path) -> pd.DataFrame | None:
    """The result table, or ``None`` when it is missing, empty or unreadable."""
    try:
        table = read_host_csv(path)
    except (OSError, ValueError):
        return None
    return None if table.empty else table


def written(status: Mapping[str, Any] | None) -> bool:
    """Whether ``run_scenario`` finished writing the result file: one cut short by an error is not a run."""
    return status is not None and status.get("written") is True


def parameters_taken(scenario: Scenario, status: Mapping[str, Any] | None) -> bool:
    """Whether the block reads back every scenario parameter as ``run_scenario`` set it (``get_param`` text)."""
    readback = (status or {}).get("parameters")
    if not isinstance(readback, Mapping):
        return False
    for name, value in scenario.parameters.items():
        text = readback.get(name)
        if not isinstance(text, str):
            return False
        if isinstance(value, str):
            if text != matlab_string(value):
                return False
            continue
        try:
            if float(text) != value:
                return False
        except ValueError:
            return False
    return True


def refusal_logged(log: str, at: float, fmi: str) -> bool:
    """Whether the MATLAB log shows the FMU refusing the step that starts at ``at`` seconds, and no other.

    The FMU's own message must be there. Every line that mentions a discard must be, as a whole, that message
    (with a reason that mentions no other discard) or Simulink's ``fmi2Terminated`` diagnostic, and each must
    name this FMI version and ``at``: a refusal at another time means Simulink stepped again, and one of the
    other version, at no readable time or in a form this driver does not read contradicts the run.
    """
    found = False
    for line in log.splitlines():
        text = line.strip()
        if "discard" not in text.lower():
            continue
        refusal = _REFUSAL.fullmatch(text)
        match = refusal or _HOST_REFUSAL.fullmatch(text)
        if match is None or (refusal is not None and "discard" in refusal["reason"].lower()):
            return False
        try:
            time = float(match["time"])
        except ValueError:
            return False
        names = match.groupdict()
        versions = {names["fmi"], names.get("status") or fmi, names.get("flag") or fmi}
        if versions != {fmi} or not math.isfinite(time) or abs(time - at) > TIME_TOL:
            return False
        found = found or refusal is not None
    return found


def l3_status(
    scenario: Scenario, status: Mapping[str, Any] | None, table: pd.DataFrame | None, log: str, fmi: str
) -> str:
    """``n/a`` without a refusal in the scenario; else whether Simulink honoured it.

    Simulink R2026b shows the FMU's refusal in the log. With FMI 2.0 it then sets ``fmi2Terminated`` and ends
    the run after the current step without an error, writing one more row at the end of the refused step;
    with FMI 3.0 it runs on to the stop time. Pass needs results written whole, this version's refusal in
    the log at the refusal time and no other (:func:`refusal_logged`), results that end within the refused
    step, and every row after the refusal repeating the outputs of the last row at it: the refused step left
    the outputs as they were.
    """
    if scenario.reject_at_s is None:
        return "n/a"
    reject = scenario.reject_at_s
    if not written(status) or table is None or not refusal_logged(log, reject, fmi):
        return "fail"
    times = table["time"].astype(float)
    if not reject - TIME_TOL <= float(times.max()) <= reject + scenario.step_s + TIME_TOL:
        return "fail"
    outputs = [*OUTPUTS_REAL, *OUTPUTS_EXACT]
    at_refusal = table[(times - reject).abs() <= TIME_TOL]
    if at_refusal.empty or any(name not in table.columns for name in outputs):
        return "fail"
    kept = at_refusal.iloc[-1][outputs]
    after = table.loc[times > reject + TIME_TOL, outputs]
    return "pass" if (after == kept).to_numpy().all() else "fail"


def judge(fmi: str, scenario_id: str, out: Path) -> int:
    """Judge one scenario's run and write its receipt; 0 when every level passes."""
    scenario = SCENARIOS[scenario_id]
    files = _run_files(out, fmi, scenario_id)
    files["receipt"].unlink(missing_ok=True)
    files["judged"].unlink(missing_ok=True)
    status = read_status(files["status"])
    table = read_result(files["result"])
    fmu = out / "fmu" / {"fmi2": "TmhpAshpbSlave.fmu", "fmi3": "TmhpAshpbFmi3Slave.fmu"}[fmi]
    try:
        log = files["log"].read_text(encoding="utf-8", errors="replace")
        log_written = bool(log.strip())
    except OSError:
        log = ""
        log_written = files["log"].exists()  # one that cannot be read may still hold the run
    # run_scenario writes and closes <stem>.started before anything else; with no trace of the run at all,
    # MATLAB never reached it, and a run that crashed (in loading the FMU, say) still fails
    traces = [files[name] for name in ("started", "status", "result")]
    if not any(path.exists() for path in traces) and not log_written:
        reason = (
            f"MATLAB did not run {scenario_id}: run_scenario left none of {', '.join(path.name for path in traces)}, "
            f"and {files['log'].name} is missing or empty. run_scenario writes {files['started'].name} before it "
            "does anything else, so MATLAB did not start or did not reach it (a licence, installation or setup "
            "failure); the job log of this scenario's MATLAB step says why."
        )
        write_blocked_receipt(
            files["receipt"],
            host={"name": "Simulink", "version": "unknown"},
            path=f"{fmi}-cs",
            scenario=scenario,
            fmi=fmi,  # type: ignore[arg-type]
            reason=reason,
            artifact=fmu if fmu.is_file() else None,
        )
        print(f"Simulink {fmi} {scenario_id}: blocked\n  {reason}", file=sys.stderr)
        return 1
    l0 = l0_status(status)
    l3 = l3_status(scenario, status, table, log, fmi)
    # An error fails L1 even at the refusal: the rows cannot tell whether it came in a later step.
    completed = status is not None and status.get("simulated") is True
    taken = parameters_taken(scenario, status)
    l1 = "pass" if table is not None and written(status) and completed and taken else "fail"
    version = str((status or {}).get("release") or "unknown")
    print(f"Simulink {version} {fmi} {scenario_id}: L0={l0} L1={l1} L3={l3}")
    if status is not None and status.get("error_message"):
        print(f"  MATLAB: {status.get('error_id', '')} {status['error_message']}", file=sys.stderr)
    if status is not None and not taken:
        print(f"  parameters read back: {status.get('parameters')!r}", file=sys.stderr)
    host_csv = files["result"]
    if table is not None and scenario.reject_at_s is not None:
        kept = table[table["time"].astype(float) <= scenario.reject_at_s + TIME_TOL]
        kept.to_csv(files["judged"], index=False, float_format=lambda v: repr(float(v)))
        host_csv = files["judged"]
    check = [
        "check",
        "--scenario",
        scenario_id,
        "--fmi",
        fmi,
        "--host-csv",
        str(host_csv),
        "--host",
        "Simulink",
        "--host-version",
        version,
        "--path",
        f"{fmi}-cs",
        "--receipt",
        str(files["receipt"]),
        "--level-l0",
        l0,
        "--level-l1",
        l1,
    ]
    if fmu.is_file():
        check += ["--artifact", str(fmu)]
    if l3 != "n/a":
        check += ["--level-l3", l3]
    compared = compat_cli.main(check)
    return 0 if compared == 0 and l0 == l1 == "pass" and l3 != "fail" else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    first = commands.add_parser("prepare", help="build the FMU and write the MATLAB batch")
    first.add_argument("--fmi", required=True, choices=("fmi2", "fmi3"))
    first.add_argument("--out", required=True, type=Path)
    first.add_argument("--env-file", required=True, type=Path, help="file the MATLAB step's variables go to")
    first.add_argument("scenarios", nargs="+", choices=sorted(SCENARIOS))
    last = commands.add_parser("judge", help="judge one scenario's run and write its receipt")
    last.add_argument("--fmi", required=True, choices=("fmi2", "fmi3"))
    last.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
    last.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        out = work_dir(args.out)
    except ValueError as error:
        parser.error(str(error))
    if args.command == "prepare":
        return prepare(args.fmi, args.scenarios, out, args.env_file)
    return judge(args.fmi, args.scenario, out)


if __name__ == "__main__":
    raise SystemExit(main())
