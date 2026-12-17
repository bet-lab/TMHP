"""Run one scenario through OMSimulator, OpenModelica's FMI co-simulation host, and leave a receipt.

``python -m tests.compat.hosts.openmodelica.run --omsimulator PATH --fmi fmi2|fmi3 --scenario ID --out DIR``

The driver writes a Lua script (``simulate.lua.in``) that puts the FMU and the scenario's input table into a
weakly coupled system on the scenario's grid, sets every parameter, and records the FMU's inputs and outputs.
OpenModelica's own ``importFMU`` takes FMI 2.0 Model Exchange only, so OMSimulator is the OpenModelica host
for these Co-Simulation FMUs.

Levels: L0 that OMSimulator loads the archive without complaining about its ``modelDescription.xml``; L1 that
the run reached ``oms_simulate`` with status ok and wrote results; L2 the comparison with the same-commit
reference (``python -m tests.compat check``), leaving out ``failure_reason``, a String output OMSimulator does
not record; L3, for S3, that OMSimulator logged the discard, ended the run at the refused step, and recorded the
outputs unchanged there. OMSimulator writes result rows at the end of the refused step, which the reference does
not have: L2 compares the rows up to the refusal time (``<stem>.until-refusal.csv``). OMSimulator 2.1.3 refuses
FMI 3.0 archives, which the receipt records as ``blocked`` with OMSimulator's message.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

import pandas as pd

from ... import __main__ as compat_cli
from ...compare import TIME_TOL, read_host_csv
from ...receipt import LEVELS, build_receipt, default_run
from ...scenarios import INPUTS, OUTPUTS_EXACT, OUTPUTS_REAL, SCENARIOS, Scenario
from .._common import build_fmu_for, number_text, python_env

TEMPLATE = Path(__file__).with_name("simulate.lua.in")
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
_DISCARD = "fmi2_doStep discarded"
_SCHEMA = "does not conform"
_REFUSED_VERSION = re.compile(r"^.*upported FMI version.*$", re.MULTILINE)


def _lua_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render_script(
    template: str, *, fmu: Path, model_name: str, scenario: Scenario, inputs_csv: Path, result_csv: Path
) -> str:
    """The Lua script of one run: ``template`` with every ``@PLACEHOLDER@`` filled for ``scenario``."""
    connections = "\n".join(
        f'step("addConnection {name}", oms_addConnection("{model_name}.root.inp.{name}", '
        f'"{model_name}.root.fmu.{name}"))'
        for name in INPUTS
    )
    setters = []
    for name, value in scenario.parameters.items():
        call = "oms_setString" if isinstance(value, str) else "oms_setReal"
        literal = _lua_string(value) if isinstance(value, str) else number_text(value)
        setters.append(f'step("set {name}", {call}("{model_name}.root.fmu.{name}", {literal}))')
    fields = {
        "TEMP": "./temp/",
        "MODEL": model_name,
        "FMU": fmu.as_posix(),
        "INPUTS": inputs_csv.as_posix(),
        "RESULT": result_csv.as_posix(),
        "CONNECTIONS": connections,
        "PARAMETERS": "\n".join(setters),
        "STOP": number_text(scenario.stop_s),
        "STEP": number_text(scenario.step_s),
    }
    script = template
    for key, value in fields.items():
        script = script.replace(f"@{key}@", value)
    return script


def write_table_csv(scenario: Scenario, path: Path) -> None:
    """The scenario's inputs as an OMSimulator table, with the last row repeated at ``stop_s``.

    OMSimulator interpolates a table linearly and refuses a time past its last row; the inputs only change
    at communication points, where the table holds its rows exactly, and the extra row keeps the table
    defined up to the end of the run.
    """
    table = scenario.inputs[["time", *INPUTS]]
    last = table.iloc[[-1]].assign(time=scenario.stop_s)
    pd.concat([table, last]).to_csv(path, index=False, float_format=lambda v: repr(float(v)))


def simulate_status(console: str) -> int | None:
    """The status ``oms_simulate`` returned, as the script echoed it, or ``None`` if it was never called."""
    for match in _STATUS.finditer(console):
        if match["call"] == "simulate":
            return int(match["status"])
    return None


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


def blocked_reason(console: str) -> str | None:
    """OMSimulator's message when it refuses the archive's FMI version, else ``None``."""
    match = _REFUSED_VERSION.search(console)
    return None if match is None else f"OMSimulator refused the archive: {match.group(0).strip()}"


def _run(
    command: Sequence[str], *, cwd: Path, env: Mapping[str, str] | None = None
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
        timeout=3600,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the scenario and write ``DIR/receipt-omsimulator-<fmi>-<scenario>.json``; 0 when every level passes.

    A blocked FMI version also returns 0: the receipt records the refusal, and the run is as expected.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--omsimulator", required=True, type=Path)
    parser.add_argument("--fmi", required=True, choices=("fmi2", "fmi3"))
    parser.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    scenario = SCENARIOS[args.scenario]
    out: Path = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    stem = f"omsimulator-{args.fmi}-{scenario.id}"
    receipt = out / f"receipt-{stem}.json"
    result = out / f"{stem}.csv"
    judged = out / f"{stem}.until-refusal.csv"
    for stale in (receipt, result, judged):  # an earlier run's files must not be judged
        stale.unlink(missing_ok=True)
    fmu = build_fmu_for(args.fmi, out / "fmu")
    version = _run([str(args.omsimulator), "--version"], cwd=out).stdout.strip()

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
            result_csv=result.relative_to(out),
        ),
        encoding="utf-8",
    )
    done = _run([str(args.omsimulator), script.name], cwd=out, env=python_env(os.environ))
    console = f"{done.stdout}\n{done.stderr}"
    (out / f"{stem}.console.txt").write_text(f"$ returncode {done.returncode}\n{console}", encoding="utf-8")
    host = {"name": "OMSimulator", "version": version.removeprefix("OMSimulator ").strip()}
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
        return 0

    produced = result.exists() and result.stat().st_size > 0
    table = None
    if produced:
        try:
            table = read_host_csv(result)
        except (OSError, ValueError):
            produced = False
    host_csv = result
    if table is not None and scenario.reject_at_s is not None:
        until_refusal(table, scenario).to_csv(judged, index=False, float_format=lambda v: repr(float(v)))
        host_csv = judged
    l0 = l0_status(console)
    standard = None if table is None else table.rename(columns=dict(COLUMN_MAP))
    l3 = l3_status(scenario, console=console, table=standard)
    l1 = "pass" if produced and simulate_status(console) == 0 else "fail"
    print(f"OMSimulator {host['version']} {args.fmi} {scenario.id}: rc={done.returncode} L0={l0} L1={l1} L3={l3}")
    if not produced:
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
    if l3 != "n/a":
        check += ["--level-l3", l3]
    compared = compat_cli.main(check)
    return 0 if compared == 0 and l0 == l1 == "pass" and l3 != "fail" else 1


if __name__ == "__main__":
    raise SystemExit(main())
