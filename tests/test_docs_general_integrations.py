"""The integration guides and the support API pages say what the adapters and helpers do.

``integrations/index.rst``, ``integrations/fmu.rst``, ``integrations/energyplus-python.rst``
and ``api/support/{integrations,simulation,visualization}.rst`` and
``api/configuration.rst`` state which hosts were verified, what the FMU reports
on an off step, what the EnergyPlus plugin meters and which sample IDF the CI
runs, and how the helpers behave. Each claim is checked here against the code,
the sample IDF or the compatibility record.
"""

from __future__ import annotations

import ast
import inspect
import math
import re
import warnings
from pathlib import Path

import pandas as pd
import pytest

from tests._docs_figures import flat
from tmhp import (
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPump,
    GroundSourceHeatPumpBoiler,
    GroundSourceHeatPumpEmpirical,
    WaterSourceHeatPumpBoiler,
)
from tmhp.configuration import results

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS = REPO_ROOT / "docs" / "source"
GUIDES = ("integrations/index.rst", "integrations/fmu.rst", "integrations/energyplus-python.rst")


def _page(relative: str) -> str:
    return flat((DOCS / relative).read_text(encoding="utf-8"))


def _raw(relative: str) -> str:
    return (DOCS / relative).read_text(encoding="utf-8")


# --- Verified hosts and links -----------------------------------------------------------------------------


def test_the_overview_sums_up_the_compatibility_matrix() -> None:
    """Each Verified cell of the overview's host table says what the matrix shows for that host."""
    record = _page("integrations/compatibility.rst")
    page = _page("integrations/index.rst").split("Programs that run the FMU ===", 1)[1]
    rows = [row for row in re.split(r"(?:^| )\* - ", page.split(" The levels run from L0", 1)[0])[2:]]
    verified = {re.sub(r"^`([^<`]+?) <.*", r"\1", row): row.rsplit(" - ", 1)[1].strip() for row in rows}
    passed, l3_failed = "- Pass - Pass - Pass - Pass - –", "- Pass - Pass - Pass - :level-fail:`Fail` - –"
    for host, words, shown in (
        ("FMPy", "FMI 2.0 and 3.0, L0–L3 (Linux, Windows)", (f"FMI 2.0 and 3.0, Linux and Windows {passed}",)),
        (
            "Simulink FMU block",
            "FMI 2.0; FMI 3.0 up to L2",
            (f"FMI 2.0, Linux {passed}", f"FMI 3.0, Linux {l3_failed}"),
        ),
        ("OpenModelica / OMSimulator", "OMSimulator, FMI 2.0", (f"FMI 2.0, Linux {passed}",)),
        ("Modelica Buildings Library", "Weather coupling (L4)", ("reader, Linux - Pass - Pass - Pass - – - Pass",)),
        ("Dymola", "Not tested", ("**Dymola** and **MATLAB** through ``pyenv`` have not been tested.",)),
    ):
        assert verified[host] == words, host
        first = {"Simulink FMU block": "`Simulink", "OpenModelica / OMSimulator": "* - OMSimulator"}.get(host, host)
        after = record.split(first, 1)[1] if host != "Dymola" else record
        assert all(line in after for line in shown), host


def test_external_documentation_links_name_the_verified_versions() -> None:
    record = _page("integrations/compatibility.rst")
    (energyplus,) = re.findall(r"\* - EnergyPlus (\d+)\.(\d+)\.\d+", record)
    (openmodelica,) = re.findall(r"`OpenModelica <https://openmodelica.org/>`_ (\d+\.\d+\.\d+)", record)
    plugins = f"https://bigladdersoftware.com/epx/docs/{energyplus[0]}-{energyplus[1]}/input-output-reference/"
    users_guide = f"https://openmodelica.org/doc/OpenModelicaUsersGuide/v{openmodelica}/omsimulator.html"
    for guide in GUIDES:
        page = _raw(guide)
        assert "epx/docs/9-3" not in page and "v1.12.0" not in page, guide
        if "bigladdersoftware" in page:
            assert plugins in page, guide
        if "OpenModelicaUsersGuide" in page:
            assert users_guide in page, guide


# --- FMU outputs on an off step ---------------------------------------------------------------------------


def test_an_off_step_reports_a_cop_of_zero() -> None:
    pytest.importorskip("pythonfmu")
    from tests.compat.scenarios import SCENARIOS, native_reference

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        frame = native_reference(SCENARIOS["S2-3600"], "fmi2")
    off = frame[~frame["hp_is_on"]]
    on = frame[frame["hp_is_on"]]
    assert len(off) and len(on)
    assert (off["cop_sys"] == 0.0).all()
    assert (on["cop_sys"] > 0.0).all()
    assert (on["E_tot"] > on["E_cmp"]).all()  # so the two denominators give different COPs
    page = _page("integrations/fmu.rst")
    # The paragraph under the outputs.
    assert "On a step on which the compressor did not run, ``cop_sys`` is therefore 0, not NaN" in page
    # The output table: the row's formula, evaluated on the run, and its off-step value.
    row = page.split(".. list-table:: Outputs")[1].split("* - ``cop_sys`` -")[1].split("* -")[0]
    ((heat, power),) = re.findall(r"\(equal to ``(\w+) / (\w+)``\)", row)
    assert on["cop_sys"].to_numpy() == pytest.approx((on[heat] / on[power]).to_numpy())
    assert "0 on a step on which the compressor did not run (``hp_is_on`` false)" in row
    from tmhp.integrations._fmi_common import VARIABLE_DESCRIPTIONS

    assert f"({heat} / {power})" in VARIABLE_DESCRIPTIONS["cop_sys"]


# --- EnergyPlus plugin ------------------------------------------------------------------------------------


def test_the_plugin_meters_system_power_scaled_to_the_delivered_heat() -> None:
    from tmhp.integrations import energyplus_plugin as plugin

    res = {"E_tot [W]": 3000.0, "E_cmp [W]": 2800.0, "Q_ref_tank [W]": 8000.0, "failure_reason": "none"}
    cp, m_dot = 4180.0, 0.05
    # The guide's formula block and the docstring of delivered_heat_and_power, evaluated as written,
    # against the plugin. Each case makes another term bind: the cycle, the request, the outlet
    # headroom, and an inlet above TOUT_MAX (no headroom: nothing delivered or metered).
    guide = _raw("integrations/energyplus-python.rst").split(".. _ep-metered-power:")[1]
    block = guide.split(".. code-block:: text\n\n")[1].split("\n\n", 1)[0]
    formulas = {name.strip(): formula.strip() for name, formula in (line.split("=", 1) for line in block.splitlines())}
    assert set(formulas) == {"q_loop", "E_meter"}, formulas
    (docstring,) = re.findall(r"receives\s+``(min\(.+?\))``", plugin.delivered_heat_and_power.__doc__ or "", re.S)
    cases = ((9000.0, 9500.0), (5000.0, 9500.0), (9000.0, 6000.0), (9000.0, -m_dot * cp * 1.0))
    for q_request, headroom_W in cases:
        t_in = plugin.TOUT_MAX - headroom_W / (m_dot * cp)
        names = {"Q_cycle": 8000.0, "load_request": q_request, "m_dot": m_dot, "cp": cp, "TOUT_MAX": plugin.TOUT_MAX}
        names |= {"T_in": t_in, "E_tot": res["E_tot [W]"], "E_cmp": res["E_cmp [W]"], "min": min, "max": max}
        q_written = eval(formulas["q_loop"].replace("load request", "load_request"), {}, names)  # noqa: S307
        e_written = eval(formulas["E_meter"], {}, names | {"q_loop": q_written})  # noqa: S307
        q_docstring = eval(docstring, {}, names | {"q_request": q_request, "t_in": t_in})  # noqa: S307
        q_loop, e_meter = plugin.metered_heat_and_power(res, q_request=q_request, t_in=t_in, m_dot=m_dot, cp=cp)
        assert (q_written, e_written) == pytest.approx((q_loop, e_meter)), (q_request, headroom_W)
        assert q_docstring == pytest.approx(q_loop), (q_request, headroom_W)
    assert plugin.metered_heat_and_power(res, q_request=9000.0, t_in=96.0, m_dot=m_dot, cp=cp) == (0.0, 0.0)
    assert plugin.TOUT_MAX < 96.0
    assert "An inlet at or above ``TOUT_MAX`` gets no heat, and no electricity is metered." in flat(guide)
    # The outlet actuator: the inlet plus the heat delivered, or the inlet when nothing is delivered.
    assert "t_out = t_in + q / (m_dot * cp) if q > 0.0 else t_in" in inspect.getsource(plugin)
    outputs = _raw("integrations/energyplus-python.rst").split(".. list-table:: What the plugin sets\n")[1]
    outlet_cell = flat(outputs.split("   * - Outlet Temperature\n")[1].split("\n   * - ")[0])
    assert "When the inlet is already above it, the outlet equals the inlet." in outlet_cell
    (ceiling,) = re.findall(r"at most ``TOUT_MAX`` \((\d+(?:\.\d+)?) °C\)", outlet_cell)
    assert float(ceiling) == plugin.TOUT_MAX
    # The prose: system total, and the same expression wherever the metering is described.
    assert "The metered power is the **system total** ``E_tot`` of the solved cycle" in flat(guide)
    for text in (
        _page("api/support/integrations.rst"),
        _page("integrations/energyplus-python.rst"),
        flat(plugin.TmhpPlantSurrogate.__doc__ or ""),
    ):
        written = re.findall(r"``(\w+) [×*] q_loop / Q_cycle``", text)
        assert written and set(written) == {"E_tot"}, written
        assert "instantaneous cycle power" not in text and "Exposes compressor electricity" not in text
        assert "IDF compatibility" in text


def test_the_guide_names_the_sample_the_ci_runs() -> None:
    idf = (REPO_ROOT / "tests/energyplus/plant.idf").read_text(encoding="utf-8")
    objects = {line.split(",", 1)[0] for line in idf.splitlines() if line and not line.startswith("!")}
    assert "LoadProfile:Plant" in objects
    assert not any(name.startswith("WaterHeater") for name in objects)
    (setpoint,) = re.findall(r"Schedule:Compact, Main Loop Temp Sch, .*?UNTIL: 24:00, (\d+);", idf)
    page = _page("integrations/energyplus-python.rst")
    assert f"a plant loop held at {setpoint} °C that serves a scheduled ``LoadProfile:Plant`` demand" in page
    assert "no CI run covers it" in page
    import tmhp.integrations as package
    from tmhp.integrations import energyplus_plugin as plugin

    assert f"a {setpoint} °C plant loop serving a scheduled ``LoadProfile:Plant``" in flat(plugin.__doc__ or "")
    assert "a scheduled load in the sample the CI runs" in flat(package.__doc__ or "")


def test_the_guide_links_the_speed_floor_without_the_gshpb_page() -> None:
    page = _raw("integrations/energyplus-python.rst")
    assert "boiler-steady-min-capacity" not in page
    assert ":ref:`compressor-min-speed`" in page
    assert ".. _compressor-min-speed:" in _raw("results/failure-reasons.rst")
    assert "#269" not in page and "used to meter" not in page


def test_the_adapter_package_renders_no_class_twice() -> None:
    page = _raw("api/support/integrations.rst")
    package = page.split(".. automodule:: tmhp.integrations\n", 1)[1].split("\n\n", 1)[0]
    assert package.strip() == ":no-members:"


# --- Support API pages ------------------------------------------------------------------------------------


def test_no_model_prints_a_summary_by_itself() -> None:
    """simulation.rst: the print_* tables appear only when called; no model module calls them."""
    for path in (REPO_ROOT / "src/tmhp").glob("*.py"):
        if path.name in {"simulation_summary.py", "visualization.py"}:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        names |= {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        assert not {name for name in names if name.startswith("print_") and name.endswith("_summary")}, path.name
    page = _page("api/support/simulation.rst")
    assert "emitted at the end of a dynamic run" not in page
    assert "no model calls them for you" in page


def test_plot_compressor_map_belongs_to_the_cycle_models_only() -> None:
    for cls in (
        AirSourceHeatPumpBoiler,
        GroundSourceHeatPumpBoiler,
        WaterSourceHeatPumpBoiler,
        AirSourceHeatPump,
        GroundSourceHeatPump,
    ):
        assert callable(getattr(cls, "plot_compressor_map", None)), cls.__name__
    assert not hasattr(GroundSourceHeatPumpEmpirical, "plot_compressor_map")
    page = _page("api/support/visualization.rst")
    assert "Every heat-pump model has it" not in page
    assert "``GroundSourceHeatPumpEmpirical`` has no compressor map and no such method" in page
    assert "figma-plot" not in page and "(#256)" not in page and "(#258)" not in page


def test_results_types_as_the_configuration_page_states() -> None:
    steady = results({"cop_sys [-]": 3, "E_tot [W]": 1000.0})
    assert isinstance(steady.performance.system_cop, float) and steady.performance.system_cop == 3.0
    assert steady.tank.temperature_C is None
    frame = pd.DataFrame({"cop_sys [-]": [2.5, math.nan]}, index=[10, 20])
    dynamic = results(frame)
    assert isinstance(dynamic.performance.system_cop, pd.Series)
    assert list(dynamic.performance.system_cop.index) == [10, 20]
    assert dynamic.cycle.discharge_C is None
    page = _raw("api/configuration.rst")
    assert "py:data:: tmhp.configuration._" not in page
    text = flat(page)
    for claim in ("gives a ``float``", "``pandas.Series`` with the frame's index", "is ``None``"):
        assert claim in text, claim
