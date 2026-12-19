"""Run EnergyPlus on the design-day plant and judge the TMHP plugin by levels L0, L1, L2 and L4.

Run from the repository root as
``python -m tests.energyplus.run_smoke <energyplus executable> [--idf-version 25.2] [--receipt PATH]``.

No check compares with a fixed design-day total: the plant's output follows the model, so the run is
judged by what holds whatever the model computes (#321).

* L0, L1: EnergyPlus loads the plugin and finishes the design day with no warning.
* L2: native TMHP repeats the ``analyze_steady`` solves the embedded interpreter ran, sampled once per
  simulated hour (``[replay]`` lines), and at least one of them is a converged, running cycle.
* L4: in the plant loop, the plugin's loop heat and metered electricity follow natively from the inputs
  the plugin used (``delivered_heat_and_power``: the load request capped at the nominal capacity, the
  inlet temperature, the flow it requested and the specific heat); every hour the plant ran has a sample; the model
  saw the design day's humidity in percent; the hourly J equal W × 3600 s; the ``Metered`` plugin variable
  reaches EnergyPlus's meters (``Heating:Electricity`` holds the hourly J, and the plant and facility
  electricity meters hold them plus the pump's electricity); the plant ran and its peak is within its nameplate electric
  input; and the heat EnergyPlus records across the TMHP component and the pump equals the heat the load
  takes out over the day.

With ``--receipt`` the run leaves a ``tmhp-compat/1`` receipt (``tests/compat/receipt.py``).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sqlite3
import subprocess
import sysconfig
from collections.abc import Callable, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from tests.compat.compare import Failure, Verdict
from tests.compat.receipt import build_receipt, default_run, validate_receipt
from tests.energyplus.replay import DELIVERED_KEYS, Replay, compare_replay, plugin_model_kwargs

from tmhp import AirSourceHeatPumpBoiler

#: Largest share of the design day's load by which the heat put into the loop (TMHP and the pump) may
#: differ from the heat the load takes out. Over a design day repeated until warmup converges, the loop
#: ends near the temperature it started at; EnergyPlus 24.2.0 closes the balance within 0.06 %.
LOOP_BALANCE_TOLERANCE = 0.01
#: The design day the loop balance covers [s].
DAY_SECONDS = 86400.0
#: The zone-timestep rates of the loop balance: (node or component, variable).
LOOP_VARIABLES = {
    "t_in": ("SUPPLY HEATING INLET NODE", "System Node Temperature"),
    "t_out": ("SUPPLY HEATING OUTLET NODE", "System Node Temperature"),
    "m_dot": ("SUPPLY HEATING OUTLET NODE", "System Node Mass Flow Rate"),
    "cp": ("SUPPLY HEATING OUTLET NODE", "System Node Specific Heat"),
    "pump": ("PUMP", "Pump Fluid Heat Gain Rate"),
    "load": ("LOAD PROFILE 1", "Plant Load Profile Heat Transfer Rate"),
}


#: The hourly meters the sample's ``Metered`` plugin variable (resource Electricity, group Plant, end use
#: Heating) adds to, and whether they also hold the pump's electricity, the sample's only other electric use.
METERS = {"Heating:Electricity": False, "Electricity:Plant": True, "Electricity:Facility": True}
#: The pump's hourly electricity in the sample: (component, variable).
PUMP_ELECTRICITY = ("PUMP", "Pump Electricity Energy")


def hourly_values(db: sqlite3.Connection, key: str, units: str, aggregation: str) -> list[float]:
    """Require one finite, nonnegative plugin observation in each design-day hour."""
    rows = db.execute(
        """
        SELECT t.Hour, d.Value
          FROM ReportData AS d
          JOIN ReportDataDictionary AS v USING (ReportDataDictionaryIndex)
          JOIN Time AS t USING (TimeIndex)
         WHERE v.Name = 'PythonPlugin:OutputVariable' AND v.KeyValue = ?
           AND v.Units = ? AND v.Type = ? AND v.ReportingFrequency = 'Hourly'
           AND t.Interval = 60
         ORDER BY t.Hour
        """,
        (key, units, aggregation),
    ).fetchall()
    if [hour for hour, _ in rows] != list(range(1, 25)):
        raise ValueError(f"Expected hours 1–24 for {key} [{units}] ({aggregation}), got {rows}")
    values = [value for _, value in rows]
    if any(not _is_number(value) or not math.isfinite(value) or value < 0 for value in values):
        raise ValueError(f"Invalid {key} [{units}] observations: {values}")
    return values


def _is_number(value: Any) -> bool:
    """An int or float value of the SQL output (SQLite keeps text or NULL as it was written)."""
    return type(value) in (int, float)


def check_results(database: Path) -> tuple[list[float], list[float]]:
    """The hourly J and W of the plugin, which must agree as J = W × 3600 s; total and peak are printed only."""
    with sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True) as db:
        energies = hourly_values(db, "TMHP Energy", "J", "Sum")
        powers = hourly_values(db, "TMHP Power", "W", "Avg")
    for hour, (energy, power) in enumerate(zip(energies, powers, strict=True), 1):
        if not math.isclose(energy, power * 3600, rel_tol=1e-9, abs_tol=1e-5):
            raise ValueError(f"Hour {hour}: {energy} J does not equal {power} W × 3600 s")
    print(
        f"24 hourly J/W pairs verified; total {math.fsum(energies):.3f} J, peak {max(powers):.6f} W (printed, not judged)"
    )
    return energies, powers


def nameplate_electric_input(model_kwargs: dict[str, Any]) -> float:
    """The electricity [W] the plugin's model draws at its rating point and nameplate duty: compressor + fan."""
    hp = AirSourceHeatPumpBoiler(**model_kwargs)
    if hp.reference_state is None:
        raise ValueError("The plugin's model has no rated compressor state to bound the metered power")
    return hp.reference_state.E_cmp + hp.E_fan_rated


def hourly_energy(db: sqlite3.Connection, name: str, key: str | None = None) -> list[float]:
    """Require one finite, nonnegative hourly electricity value [J] of a meter (no ``key``) or of a
    component's variable in each design-day hour."""
    rows = db.execute(
        """
        SELECT t.Hour, d.Value
          FROM ReportData AS d
          JOIN ReportDataDictionary AS v USING (ReportDataDictionaryIndex)
          JOIN Time AS t USING (TimeIndex)
         WHERE v.Name = ? AND v.IsMeter = ? AND (? IS NULL OR upper(v.KeyValue) = ?)
           AND v.Units = 'J' AND v.ReportingFrequency = 'Hourly' AND t.Interval = 60
         ORDER BY t.Hour
        """,
        (name, int(key is None), key, key),
    ).fetchall()
    what = name if key is None else f"{name} of {key}"
    if [hour for hour, _ in rows] != list(range(1, 25)):
        raise ValueError(f"Expected hours 1–24 of {what}, got {rows}")
    values = [value for _, value in rows]
    if any(not _is_number(value) or not math.isfinite(value) or value < 0 for value in values):
        raise ValueError(f"Invalid {what} values: {values}")
    return values


def check_meters(database: Path, energies: Sequence[float]) -> None:
    """The plugin's ``Metered`` energy is on EnergyPlus's meters, hour by hour (L4).

    ``Heating:Electricity`` holds exactly the plugin's hourly energy; ``Electricity:Plant`` and
    ``Electricity:Facility`` hold exactly it plus the pump's electricity.
    """
    with sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True) as db:
        meters = {meter: hourly_energy(db, meter) for meter in METERS}
        pump = hourly_energy(db, PUMP_ELECTRICITY[1], PUMP_ELECTRICITY[0])
    for meter, with_pump in METERS.items():
        for hour, (metered, energy, pumped) in enumerate(zip(meters[meter], energies, pump, strict=True), 1):
            expected = energy + pumped if with_pump else energy
            if not math.isclose(metered, expected, rel_tol=1e-9, abs_tol=1e-5):
                what = f"the plugin's {energy} J and the pump's {pumped} J" if with_pump else f"the plugin's {energy} J"
                raise ValueError(f"Hour {hour}: the {meter} meter, {metered} J, does not equal {what}")
    print(f"meters verified: {', '.join(METERS)} hold the plugin's hourly energy (plant and facility with the pump's)")


def check_operation(energies: Sequence[float], powers: Sequence[float], *, nameplate: float) -> list[int]:
    """The hours (1–24) in which the plant metered electricity; there must be one, and no peak above ``nameplate``."""
    running = [hour for hour, energy in enumerate(energies, 1) if energy > 0]
    if not running:
        raise ValueError("The plant never ran on the design day: no hour metered electricity")
    peak = max(powers)
    if peak > nameplate:
        raise ValueError(f"Peak {peak} W is above the model's nameplate electric input, {nameplate} W")
    print(
        f"The plant ran in {len(running)} of 24 hours; peak {peak:.1f} W ≤ nameplate electric input {nameplate:.1f} W"
    )
    return running


def loop_heat(database: Path) -> dict[str, float]:
    """The design day's heat [J] across the TMHP component (``m·cp·ΔT``), from the pump and to the load.

    Read from the zone-timestep rates of ``LOOP_VARIABLES``, weighted by each timestep's length. The steps
    must follow one another from midnight to midnight: each one's clock time (its end, ``Hour·60 + Minute``)
    is the sum of the lengths so far.
    """
    with sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True) as db:
        series = {}
        for field, (key, name) in LOOP_VARIABLES.items():
            rows = db.execute(
                """
                SELECT d.TimeIndex, t.Interval, t.Hour, t.Minute, d.Value
                  FROM ReportData AS d
                  JOIN ReportDataDictionary AS v USING (ReportDataDictionaryIndex)
                  JOIN Time AS t USING (TimeIndex)
                 WHERE upper(v.KeyValue) = ? AND v.Name = ? AND v.ReportingFrequency = 'Zone Timestep'
                 ORDER BY d.TimeIndex
                """,
                (key, name),
            ).fetchall()
            if not rows or any(not _is_number(value) or not math.isfinite(value) for *_, value in rows):
                raise ValueError(f"No finite zone-timestep {name} of {key} for the loop energy balance")
            if any(
                type(interval) is not int or type(hour) is not int or type(minute) is not int or not 0 <= minute < 60
                for _, interval, hour, minute, _ in rows
            ):
                raise ValueError("A loop balance timestep has no clock time or length")
            series[field] = [
                (index, interval, 60 * hour + minute, value) for index, interval, hour, minute, value in rows
            ]
    times = [[tuple(row[:3]) for row in rows] for rows in series.values()]
    if any(t != times[0] for t in times):
        raise ValueError("The loop balance variables are not reported at the same timesteps")
    if len({index for index, *_ in times[0]}) != len(times[0]) or any(interval <= 0 for _, interval, _ in times[0]):
        raise ValueError("The loop balance timesteps repeat or have no length")
    seconds = [60.0 * interval for _, interval, _ in times[0]]
    if not math.isclose(math.fsum(seconds), DAY_SECONDS):
        raise ValueError(
            f"The loop balance timesteps cover {math.fsum(seconds):.0f} s, not the day's {DAY_SECONDS:.0f} s"
        )
    elapsed = 0
    for index, interval, clock in times[0]:
        elapsed += interval
        if clock != elapsed:
            raise ValueError(
                f"The loop balance timestep {index} ends at clock time {clock // 60:02d}:{clock % 60:02d}, "
                f"not {elapsed // 60:02d}:{elapsed % 60:02d} after the steps before it"
            )
    value = {field: [row[-1] for row in rows] for field, rows in series.items()}
    tmhp = zip(value["m_dot"], value["cp"], value["t_out"], value["t_in"], seconds, strict=True)
    return {
        "tmhp": math.fsum(m * cp * (t_out - t_in) * dt for m, cp, t_out, t_in, dt in tmhp),
        "pump": math.fsum(q * dt for q, dt in zip(value["pump"], seconds, strict=True)),
        "load": math.fsum(q * dt for q, dt in zip(value["load"], seconds, strict=True)),
    }


def check_loop_balance(database: Path) -> str:
    """The heat put into the loop (TMHP + pump) equals the heat the load takes out, within the tolerance.

    This is what the replay cannot see: whether EnergyPlus applied the outlet temperature and flow the
    plugin actuated, and whether the plant met the load the loop asked for.
    """
    heat = loop_heat(database)
    if heat["load"] <= 0:
        raise ValueError(f"The design day has no load to balance: {heat}")
    imbalance = (heat["tmhp"] + heat["pump"] - heat["load"]) / heat["load"]
    summary = (
        f"loop energy balance: TMHP {heat['tmhp']:.0f} J + pump {heat['pump']:.0f} J against load "
        f"{heat['load']:.0f} J ({imbalance:+.3%})"
    )
    if abs(imbalance) > LOOP_BALANCE_TOLERANCE:
        raise ValueError(f"{summary}, outside ±{LOOP_BALANCE_TOLERANCE:.0%}")
    print(summary)
    return summary


def _is_running(entry: dict[str, Any]) -> bool:
    """A converged solve with finite, positive heat and electricity: the cycle ran (its loop heat is L4's)."""
    result = entry["result"]
    return (
        result["converged"] is True
        and result["failure_reason"] == "none"
        and all(
            isinstance(result[key], float) and math.isfinite(result[key]) and result[key] > 0
            for key in ("Q_ref_tank [W]", "E_tot [W]", "E_cmp [W]")
        )
    )


def check_running_sample(replay: Replay) -> int:
    """At least one replayed call is a converged cycle with positive heat and electricity (L2)."""
    running = sum(_is_running(entry) for entry in replay.entries)
    if not running:
        raise ValueError("No replayed sample is a converged, running cycle: the replay shows no solved cycle")
    return running


def check_samples(replay: Replay, running_hours: Sequence[int]) -> str:
    """The samples come from one simulated day, one per hour, and cover every hour the plant ran (L4)."""
    entries = replay.entries
    if not entries:
        raise ValueError("No [replay] samples")
    days = {(entry["time"]["environment"], entry["time"]["day_of_year"]) for entry in entries}
    if len(days) != 1:
        raise ValueError(f"The [replay] samples come from more than one simulated day: {sorted(days)}")
    # The EnergyPlus API counts hours from 0; the SQL output names an hour by its end (1–24).
    hours = [entry["time"]["hour"] + 1 for entry in entries]
    if len(set(hours)) != len(hours):
        raise ValueError(f"More than one [replay] sample in an hour: {hours}")
    missing = sorted(set(running_hours) - set(hours))
    if missing:
        raise ValueError(f"No [replay] sample in the hours {missing}, in which the plant ran")
    return f"{len(entries)} in hours {min(hours)}–{max(hours)}"


def check_humidity_log(log: Path) -> None:
    """Require the model to report the saturated design-day humidity on each logged call."""
    lines = log.read_text(encoding="utf-8").splitlines()
    calls = [line for line in lines if line.startswith("[call ")]
    if not calls:
        raise ValueError(f"No dispatched calls to check for model humidity in {log}")
    for call in calls:
        humidity = re.search(r"\sRH_out=(\d+(?:\.\d+)?)%(?:\s|$)", call)
        # plant.idf holds the dry bulb and wet bulb at 7 °C (saturation).
        # Allow one percentage point for psychrometric approximations.
        if humidity is None or not 99.0 <= float(humidity[1]) <= 100.0:
            raise ValueError(f"Expected 99–100% model humidity on the saturated design day: {call}")
    # The plugin logs its humidity counts when EnergyPlus shuts the plugin
    # interpreter down; the saturated design day never falls back to the default.
    final = [line for line in lines if line.startswith("[outdoor RH final]")]
    summary = (
        r"\[outdoor RH final\] run [0-9a-f]{12} \(pid \d+ #\d+\): .* weather=(\d+) clipped_to_100=(\d+) default=(\d+)"
    )
    counts = re.fullmatch(summary, final[0]) if len(final) == 1 else None
    if counts is None or int(counts[3]) != 0 or int(counts[1]) + int(counts[2]) == 0:
        raise ValueError(f"Expected a final outdoor humidity summary with no default timesteps: {final}")
    print(f"Model humidity verified on {len(calls)} logged dispatch calls; {final[0]}")


def check_plugin_loaded(log: Path) -> None:
    """The embedded interpreter imported the plugin and found its EnergyPlus handles (L0)."""
    text = log.read_text(encoding="utf-8") if log.exists() else ""
    if not any(line.startswith("[TmhpSurrogate handles] ") for line in text.splitlines()):
        raise ValueError(f"The plugin did not report its EnergyPlus handles in {log}: it was not loaded")


def check_completed(returncode: int, end: Path) -> None:
    """EnergyPlus finished the design day with no warning and no error (L1)."""
    if returncode != 0:
        raise ValueError(f"EnergyPlus exited with {returncode}")
    summary = end.read_text() if end.exists() else f"no {end.name}"
    if "Completed Successfully-- 0 Warning; 0 Severe Errors;" not in summary:
        raise ValueError(summary.strip())


def model_text(idf_version: str, *, site_packages: str) -> str:
    """The plant model for EnergyPlus ``idf_version`` (``major.minor``) with the wheel's ``site_packages``.

    The fixture is written for 24.2; a release warns about an IDF of another version, and the smoke run
    allows no warning, so the model states the version it runs on.
    """
    if re.fullmatch(r"\d+\.\d+", idf_version) is None:
        raise ValueError(f"The IDF version must be major.minor, got {idf_version!r}")
    fixture = Path(__file__).with_name("plant.idf").read_text()
    text, count = re.subn(r"^Version, 24\.2;$", f"Version, {idf_version};", fixture, flags=re.MULTILINE)
    if count != 1:
        raise ValueError("plant.idf no longer holds the line 'Version, 24.2;'")
    return text.replace("@SITE_PACKAGES@", site_packages)


class _Levels:
    """The status of each level and the reasons for the failed ones."""

    def __init__(self) -> None:
        self.status = {"L0": "n/a", "L1": "n/a", "L2": "n/a", "L4": "n/a"}
        self.errors: list[str] = []

    def judge(self, level: str, check: Callable[[], Any]) -> Any:
        """Run ``check``; a failed check or an unreadable output fails ``level``, else it passes unless it
        already failed."""
        try:
            value = check()
        except (ValueError, OSError, sqlite3.Error) as err:
            self.fail(level, str(err))
            return None
        if self.status[level] != "fail":
            self.status[level] = "pass"
        return value

    def fail(self, level: str, reason: str) -> None:
        self.status[level] = "fail"
        self.errors.append(f"{level}: {reason}")


def _energyplus_version(energyplus: Path) -> str:
    try:
        done = subprocess.run([energyplus, "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    found = re.search(r"Version (\S+)", done.stdout)
    return found[1].rstrip(",") if found else "unknown"


def _replay_verdict(replay: Replay | None) -> Verdict | None:
    """The L2 comparison: the ``analyze_steady`` results; loop heat differences are L4 and go to the notes."""
    if replay is None or not replay.entries:
        return None
    failures = tuple(
        Failure("mismatch", d.key, 3600.0 * d.time["hour"], d.native, d.logged)
        for d in replay.differences
        if d.key not in DELIVERED_KEYS
    )
    return Verdict(passed=not failures, failures=failures, max_error=replay.max_error)


def run(energyplus: Path, output: Path, *, idf_version: str = "24.2", receipt: Path | None = None) -> None:
    """Run the official CLI with the installed wheel and judge the plugin; raise ``ValueError`` on a failed level.

    With ``receipt``, write the ``tmhp-compat/1`` receipt there first, whatever the outcome.
    """
    model = output / "plant.idf"
    model.write_text(model_text(idf_version, site_packages=sysconfig.get_path("purelib")))
    log = output / "tmhp-plugin.log"
    log.unlink(missing_ok=True)
    levels = _Levels()
    notes: list[str] = []
    replay: Replay | None = None
    try:
        returncode = subprocess.run(
            [energyplus, "-D", "-d", output, model], cwd=output, env={**os.environ, "TMHP_PLUGIN_LOG": str(log)}
        ).returncode
    except OSError as err:
        returncode = None
        for level in ("L0", "L1"):
            levels.fail(level, f"EnergyPlus could not start: {err}")
    error_file = output / "eplusout.err"
    if error_file.exists():
        print(error_file.read_text(), flush=True)

    if returncode is not None:
        levels.judge("L0", lambda: check_plugin_loaded(log))
        levels.judge("L1", lambda: check_completed(returncode, output / "eplusout.end"))
    if levels.status["L1"] == "fail":
        for level in ("L2", "L4"):
            levels.fail(level, "not judged: EnergyPlus did not complete the design day")
    else:
        hourly = levels.judge("L4", lambda: check_results(output / "eplusout.sql"))
        running_hours = None
        if hourly is not None:
            energies, powers = hourly
            notes.append(f"design day: total {math.fsum(energies):.3f} J, peak {max(powers):.6f} W (not judged)")
            levels.judge("L4", lambda: check_meters(output / "eplusout.sql", energies))
            running_hours = levels.judge(
                "L4",
                lambda: check_operation(energies, powers, nameplate=nameplate_electric_input(plugin_model_kwargs())),
            )
        notes.extend(filter(None, [levels.judge("L4", lambda: check_loop_balance(output / "eplusout.sql"))]))
        levels.judge("L4", lambda: check_humidity_log(log))
        replay = levels.judge("L2", lambda: compare_replay(log, model_kwargs=plugin_model_kwargs()))
        if replay is not None:
            _judge_replay(levels, replay, running_hours, notes)
        else:
            levels.fail("L4", "not judged: the [replay] lines could not be read")

    if receipt is not None:
        _write_receipt(receipt, energyplus=energyplus, model=model, levels=levels, replay=replay, notes=notes)
    if levels.errors:
        raise ValueError("; ".join(levels.errors))


def _judge_replay(levels: _Levels, replay: Replay, running_hours: Sequence[int] | None, notes: list[str]) -> None:
    """L2 from the replayed solves, L4 from the replayed loop heat and the hours the samples cover."""
    if not replay.entries:
        levels.fail("L2", "No [replay] lines in the plugin log")
        levels.fail("L4", "No [replay] samples to check the loop heat with")
        return
    for level, loop in (("L2", False), ("L4", True)):
        differ = [d for d in replay.differences if (d.key in DELIVERED_KEYS) == loop]
        if differ:
            first = differ[0]
            levels.fail(
                level,
                f"replay entry {first.entry} (hour {first.time['hour']}) differs: "
                f"{first.key}: logged {first.logged!r}, native {first.native!r}"
                + (f" (and {len(differ) - 1} more)" if len(differ) > 1 else ""),
            )
    running = levels.judge("L2", lambda: check_running_sample(replay))
    # Without the hours the plant ran, L4 has already failed (check_results or check_operation).
    covered = None if running_hours is None else levels.judge("L4", lambda: check_samples(replay, running_hours))
    if covered is not None and running is not None:
        print(f"replay samples verified: {covered}, {running} converged and running")
        notes.append(f"replay samples: {covered}, {running} converged and running")


def _write_receipt(
    path: Path, *, energyplus: Path, model: Path, levels: _Levels, replay: Replay | None, notes: list[str]
) -> None:
    receipt = build_receipt(
        host={"name": "EnergyPlus", "version": _energyplus_version(energyplus)},
        path="python-plugin",
        scenario="design-day",
        levels=levels.status,
        run=default_run(),
        artifact=model,
        verdict=_replay_verdict(replay),
        notes=[*notes, *levels.errors],
    )
    problems = validate_receipt(receipt)
    if problems:
        raise RuntimeError(f"The EnergyPlus receipt is invalid: {problems}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(receipt, indent=2) + "\n")
    print(f"receipt written to {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("energyplus", type=Path, help="the energyplus executable of an official release")
    parser.add_argument("--idf-version", default="24.2", help="the release's major.minor version (default 24.2)")
    parser.add_argument("--receipt", type=Path, help="write the tmhp-compat/1 receipt of the run to this file")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="tmhp-energyplus-") as directory:
        run(args.energyplus.resolve(), Path(directory).resolve(), idf_version=args.idf_version, receipt=args.receipt)
