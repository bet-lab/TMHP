"""Exercise the published FMU build commands and the host's FMPy example in a small checkout."""

import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest

from ._docs_figures import flat, quotes, sentence
from ._expected_warnings import ENVELOPE_BELOW_SET_POINT
from ._fmu_build import PYTHONFMU3_PLATFORMS_WITH_BINARIES, simulation_obstacle
from .test_docs_first_run import DOCS, _examples

pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT)


def test_fmu_commands_export_only_the_adapter_and_simulate_on_supported_hosts(tmp_path, monkeypatch):
    """A positional dot embeds the working tree. A correct archive builds and drives the documented outputs."""
    pytest.importorskip("pythonfmu")
    pytest.importorskip("pythonfmu3")
    pytest.importorskip("fmpy")
    from fmpy.validation import validate_fmu

    guide = (DOCS / "integrations/fmu.rst").read_text(encoding="utf-8")
    commands = [block for block in _examples(guide, "bash") if " build " in block]
    builds = [block for block in commands if "<folder>" not in block]
    assert len(builds) == 2
    (without_clone,) = [block for block in commands if "<folder>" in block]
    folder, *commands_without_clone = without_clone.splitlines()
    interpreter, *arguments = shlex.split(folder)
    assert interpreter == "python"
    printed = subprocess.run([sys.executable, *arguments], check=True, capture_output=True, text=True).stdout.strip()
    assert {"fmu.py", "fmu3.py"} <= {file.name for file in Path(printed).iterdir()}
    assert commands_without_clone == [
        build.removeprefix("uv run --no-sync ").replace("src/tmhp/integrations", "<folder>") for build in builds
    ]
    monkeypatch.chdir(tmp_path)
    marker = tmp_path / "unrelated.txt"
    marker.write_text("A build must not package other files from this directory.", encoding="utf-8")
    adapters = Path("src/tmhp/integrations")
    adapters.mkdir(parents=True)
    monkeypatch.setenv("PATH", os.pathsep.join((str(Path(sys.executable).parent), os.environ["PATH"])))
    for build in builds:
        command = shlex.split(build)
        source = Path(command[command.index("-f") + 1])
        shutil.copyfile(DOCS.parents[1] / source, source)
        subprocess.run(command, check=True, timeout=60)
        assert re.search(r"^    " + re.escape(build) + "$", source.read_text(encoding="utf-8"), re.MULTILINE)
    archives = sorted(tmp_path.glob("*.fmu"))
    assert len(archives) == 2
    for archive in archives:
        with ZipFile(archive) as package:
            assert all(Path(member).name != marker.name for member in package.namelist())
        assert validate_fmu(str(archive)) == []
    if simulation_obstacle(tmp_path / "TmhpAshpbFmi3Slave.fmu", PYTHONFMU3_PLATFORMS_WITH_BINARIES):
        return
    (example,) = _examples(guide)
    scope = {}
    exec(example, scope)
    assert set(scope["results"]) == {archive.name for archive in archives if simulation_obstacle(archive) is None}
    for result in scope["results"].values():
        assert result["time"][-1] == pytest.approx(3600.0)
        assert set(result.dtype.names) == {
            "time",
            "E_cmp",
            "E_tot",
            "Q_ref_tank",
            "cop_sys",
            "T_tank_w",
            "hp_is_on",
            "converged",
        }
        assert all(np.isfinite(result[name]).all() for name in result.dtype.names)
        end, tank = sentence(flat(guide), "Each archive that runs ends at {} s with the tank at {} °C.")
        quotes(end, result["time"][-1], "end of the run [s]")
        quotes(tank, result["T_tank_w"][-1], "tank temperature at the end [°C]")
        # The averages: the third step holds the switch-off at the upper set point.
        mean, running = sentence(
            flat(guide),
            "In the third step of the run above, the tank reaches its upper set point and the heat pump stops: "
            "``Q_ref_tank`` is {} W, although the heat pump delivers {} W while it runs.",
        )
        quotes(mean, result["Q_ref_tank"][3], "heat of the third step [W]")
        quotes(running, result["Q_ref_tank"][2], "heat of a step without a stop [W]")
        assert result["hp_is_on"][3] and not result["hp_is_on"][4]
