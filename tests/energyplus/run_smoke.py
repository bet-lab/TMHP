"""Run EnergyPlus and check TMHP's hourly SQLite outputs, model humidity and native replay.

Run from the repository root as
``python -m tests.energyplus.run_smoke <energyplus executable> [--idf-version 25.2]``.
"""

import argparse
import math
import os
import re
import sqlite3
import subprocess
import sysconfig
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.energyplus.replay import check_replay, plugin_model_kwargs

from tmhp.integrations.energyplus_plugin import REPLAY_LOG_LIMIT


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
    if any(value is None or not math.isfinite(value) or value < 0 for value in values):
        raise ValueError(f"Invalid {key} [{units}] observations: {values}")
    return values


def check_results(database: Path) -> None:
    """Compare both metered channels and the stock 24.2 design-day reference."""
    with sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True) as db:
        energies = hourly_values(db, "TMHP Energy", "J", "Sum")
        powers = hourly_values(db, "TMHP Power", "W", "Avg")
    for hour, (energy, power) in enumerate(zip(energies, powers, strict=True), 1):
        if not math.isclose(energy, power * 3600, rel_tol=1e-9, abs_tol=1e-5):
            raise ValueError(f"Hour {hour}: {energy} J does not equal {power} W × 3600 s")

    total, peak = math.fsum(energies), max(powers)
    # Stock 24.2.0-e7ecb2d53b on Linux x86-64 and macOS ARM64 agreed within
    # 0.001 J/day and 1e-6 W. Allow 0.01% for differences in native libraries.
    # Stock 25.2.0-cf7368216c and 26.2.0-4bd7a1f26f on Linux x86-64 gave the
    # same total and peak as 24.2.0 to the printed digits (CI run 50042004860).
    # Values without the on/off cycling model (#278), read from the Linux x86-64
    # CI run of PR #305; macOS was not rerun for them. A request below the
    # smallest continuous duty is now an off row with no supply and no metered
    # power, and the tank thermostat asks again on a later step: +0.249 % energy,
    # peak +0.003 %.
    # Earlier: 147 237 877.51 J and 2160.29720 W with the wet outdoor coil (#279)
    # on the default compressor maps ossorio-r290-2026-11-30 (CI run of PR #304;
    # the design day is +7 °C saturated, above the 5 °C frost limit, so #280 leaves
    # it unchanged; the latent heat the coil takes from the saturated air raises
    # the evaporating temperature: -7.4 % energy); 158 931 329.58 J and
    # 2343.03447 W with the dry coil (CI run of #273); 159 090 907.60 J and
    # 2345.31708 W on the ln PR maps of #217/#218 (CI run of #223);
    # 172 377 180.49 J and 2457.35060 W with the semi-empirical models.
    if not math.isclose(total, 147_604_939.54, rel_tol=1e-4) or not math.isclose(peak, 2160.36245, rel_tol=1e-4):
        raise ValueError(f"Design-day output outside reference tolerance: {total} J, {peak} W peak")
    print(f"24 hourly J/W pairs verified; total {total:.3f} J, peak {peak:.6f} W")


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


def check_plugin_log(log: Path) -> None:
    """Check the model humidity of the logged calls and repeat the logged solves in native TMHP."""
    check_humidity_log(log)
    count = check_replay(log, model_kwargs=plugin_model_kwargs())
    if count < REPLAY_LOG_LIMIT:
        # The design day makes far more cache misses than the limit, so a full run logs the limit.
        raise ValueError(f"The plugin logged {count} of {REPLAY_LOG_LIMIT} [replay] solves in {log}")
    print(f"replay entries verified: {count}")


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


def run(energyplus: Path, output: Path, *, idf_version: str = "24.2") -> None:
    """Run the official CLI with the installed wheel; check metering, model humidity and native replay."""
    model = output / "plant.idf"
    model.write_text(model_text(idf_version, site_packages=sysconfig.get_path("purelib")))
    log = output / "tmhp-plugin.log"
    log.unlink(missing_ok=True)
    result = subprocess.run(
        [energyplus, "-D", "-d", output, model], cwd=output, env={**os.environ, "TMHP_PLUGIN_LOG": str(log)}
    )
    error_file = output / "eplusout.err"
    if error_file.exists():
        print(error_file.read_text(), flush=True)
    result.check_returncode()
    summary = (output / "eplusout.end").read_text()
    if "Completed Successfully-- 0 Warning; 0 Severe Errors;" not in summary:
        raise ValueError(summary)
    check_results(output / "eplusout.sql")
    check_plugin_log(log)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("energyplus", type=Path, help="the energyplus executable of an official release")
    parser.add_argument("--idf-version", default="24.2", help="the release's major.minor version (default 24.2)")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="tmhp-energyplus-") as directory:
        run(args.energyplus.resolve(), Path(directory).resolve(), idf_version=args.idf_version)
