"""Regression tests for copy-runnable documentation examples."""

import ast
import math
import re
import textwrap
import warnings
from pathlib import Path

import pytest

from ._expected_warnings import DYNAMIC_BELOW_DUTY, ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF, STEADY_DUTY_CLAMPED

pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _rst_python_blocks(path: Path) -> list[str]:
    """Extract Python code blocks from an RST document."""
    lines = path.read_text(encoding="utf-8").splitlines()
    blocks: list[str] = []
    index = 0

    while index < len(lines):
        if lines[index].strip() != ".. code-block:: python":
            index += 1
            continue

        indent = len(lines[index]) - len(lines[index].lstrip())
        index += 1
        while index < len(lines) and lines[index].strip().startswith(":"):
            index += 1

        block_lines: list[str] = []
        while index < len(lines):
            line = lines[index]
            if line.strip() and len(line) - len(line.lstrip()) <= indent:
                break
            block_lines.append(line)
            index += 1

        blocks.append(textwrap.dedent("\n".join(block_lines)).strip())

    return blocks


def _markdown_python_blocks(path: Path) -> list[str]:
    """Extract fenced Python code blocks from a Markdown document."""
    blocks: list[str] = []
    block_lines: list[str] = []
    in_python_block = False

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() == "```python":
            in_python_block = True
            block_lines = []
            continue

        if in_python_block and line.strip() == "```":
            blocks.append("\n".join(block_lines).strip())
            in_python_block = False
            continue

        if in_python_block:
            block_lines.append(line)

    return blocks


def _find_block(blocks: list[str], marker: str) -> str:
    """Return the single documentation code block containing marker."""
    matches = [block for block in blocks if marker in block]
    assert len(matches) == 1
    return matches[0]


def test_readme_refrigerant_swap_example_is_copy_runnable() -> None:
    blocks = _markdown_python_blocks(REPO_ROOT / "README.md")
    code = _find_block(blocks, 'ashpb_r134a = AirSourceHeatPumpBoiler(ref="R134a")')
    # R744 is transcritical at DHW temperatures; the cycle does not support it (#96).
    assert "R744" not in code

    from tmhp import OperatingLimitWarning

    namespace: dict[str, object] = {}
    with pytest.warns(OperatingLimitWarning) as caught:
        exec(code, namespace)

    assert namespace["ashpb_r32"].ref == "R32"
    assert namespace["ashpb_r410"].ref == "R410A"
    assert namespace["ashpb_r134a"].ref == "R134a"
    # The sentence after the block: R32 and R410A warn, and their tank limits move to about 60–63 °C.
    assert len(caught) == 2
    for model in (namespace["ashpb_r32"], namespace["ashpb_r410"]):
        assert round(model.T_tank_w_lower_bound) == 60
        assert round(model.T_tank_w_upper_bound) == 63
    assert (namespace["ashpb_r134a"].T_tank_w_lower_bound, namespace["ashpb_r134a"].T_tank_w_upper_bound) == (60, 65)
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "from 60–65 °C to about 60–63 °C" in readme


def test_quickstart_refrigerant_swap_example_is_copy_runnable() -> None:
    path = REPO_ROOT / "docs/source/getting-started/quickstart.rst"
    code = _find_block(
        _rst_python_blocks(path),
        'AirSourceHeatPumpBoiler(ref="R32")',
    )
    assert "R744" not in code

    # R32 and R410A shift the thermostat and say so; test_docs_first_run checks the warnings and the page.
    from tmhp import OperatingLimitWarning

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", OperatingLimitWarning)
        exec(code, {})


def test_coolprop_refrigerant_list_example_is_copy_runnable() -> None:
    path = REPO_ROOT / "docs/source/concepts/refrigerant-and-coolprop.rst"
    code = _find_block(
        _rst_python_blocks(path),
        'AirSourceHeatPumpBoiler(ref="R600a"',
    )

    exec(code, {})


def test_minimal_input_examples_run_and_match_the_page() -> None:
    """Capacity, refrigerant and family are enough; the page's numbers are the model's."""
    path = REPO_ROOT / "docs/source/getting-started/minimal-input.rst"
    blocks = _rst_python_blocks(path)
    text = path.read_text(encoding="utf-8")

    five = _find_block(blocks, "wshpb = WaterSourceHeatPumpBoiler(hp_capacity=9_000")
    namespace: dict[str, object] = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        exec(five, namespace)
    cops = []
    for name in ("a2a", "g2a", "a2w", "g2w", "w2w"):
        row = namespace[name]
        assert row["failure_reason"] == "none" and row["hp_is_on"] and row["capacity_clamped"] is None, name
        cops.append(row["cop_sys [-]"])
    quoted = "COP of " + ", ".join(f"{cop:.2f}" for cop in cops[:-1]) + f" and {cops[-1]:.2f}"
    assert quoted in " ".join(text.split()), quoted

    # "What follows the refrigerant": the span of rated speeds of each default machine over seven fluids.
    from tmhp import (
        AirSourceHeatPump,
        AirSourceHeatPumpBoiler,
        GroundSourceHeatPump,
        GroundSourceHeatPumpBoiler,
        WaterSourceHeatPumpBoiler,
    )

    fluids = ("R32", "R290", "R410A", "R134a", "R600a", "R1234yf", "R1234ze(E)")
    spans = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for cls in (
            GroundSourceHeatPump,
            AirSourceHeatPump,
            WaterSourceHeatPumpBoiler,
            AirSourceHeatPumpBoiler,
            GroundSourceHeatPumpBoiler,
        ):
            speeds = [cls(ref=ref).rps_rated for ref in fluids]
            low, high = f"{min(speeds):.0f}", f"{max(speeds):.0f}"
            spans.append(low if low == high else f"{low}–{high}")  # one figure where the span rounds to one
    quoted = (
        f"{spans[0]} rev/s for the default GSHP, {spans[1]} ASHP, {spans[2]} WSHPB, {spans[3]} ASHPB and "
        f"{spans[4]} GSHPB"
    )
    assert quoted in " ".join(text.split()), quoted

    sizing = _find_block(blocks, "gshp = GroundSourceHeatPump(hp_capacity=30_000)")
    namespace = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        exec(sizing, namespace)
    gshp = namespace["gshp"]
    assert (gshp.N_1, gshp.N_2, gshp.H_b) == (3, 2, 100.0)
    assert math.isclose(gshp.ground_flow_ref_lpm, 115.3, abs_tol=0.05)
    assert math.isclose(gshp.E_pmp, 640.0, abs_tol=0.5)
    # "6000 W/K (condensing; 4615 W/K evaporating)", the nameplate over the default rating-point LMTDs.
    assert math.isclose(gshp.UA_ground_rated, 6000.0, abs_tol=0.5)
    assert math.isclose(gshp.UA_ground_evap_rated, 4615.0, abs_tol=0.5)


def test_result_keys_example_is_copy_runnable() -> None:
    path = REPO_ROOT / "docs/source/results/result-keys.rst"
    code = _find_block(_rst_python_blocks(path), "row = AirSourceHeatPump().analyze_steady(Q_r_iu=-9_000")

    namespace: dict[str, object] = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        exec(code, namespace)
    row = namespace["row"]
    assert row["failure_reason"] == "none"
    assert row["capacity_clamped"] == "max"
    assert row["capacity_binding"] == "discharge_temperature"
    assert '"discharge_temperature": the discharge limit stops it' in code
    # The comments quote the delivered and the unmet heat to 0.1 kW; they are the model's.
    for key, words in (("Q_ref_iu [W]", "heat delivered"), ("Q_unmet [W]", "the rest of the request")):
        quoted = re.search(rf"# {words}, about (\d+\.\d) kW", code)
        assert quoted, words
        assert quoted.group(1) == f"{row[key] / 1000.0:.1f}", (key, quoted.group(1), row[key])
    assert math.isclose(row["Q_ref_iu [W]"] + row["Q_unmet [W]"], 9000.0, rel_tol=1e-9)


def test_indoor_fan_example_uses_declared_power_and_airflow() -> None:
    """The complete fan example must construct the unit with both catalogue inputs."""
    code = _find_block(_rst_python_blocks(REPO_ROOT / "docs/source/concepts/models/ashp.rst"), "E_iu_fan_rated=400.0")
    scope = {}
    exec(code, scope)
    assert scope["unit"].dV_iu_fan_a_rated == pytest.approx(0.833)
    assert scope["unit"].E_iu_fan_rated == pytest.approx(400.0)


def test_solar_preheat_saves_compressor_energy_for_the_same_daytime_draw() -> None:
    """A dry collector cannot preheat make-up water, even on a clear day."""
    page = REPO_ROOT / "docs/source/tutorials/solar-preheat.rst"
    blocks = _rst_python_blocks(page)
    scope = {}
    for marker in ('start_time="2026-03-20"', "site.get_clearsky", "saving = daily_kwh"):
        exec(_find_block(blocks, marker), scope)
    solar, base, dt = scope["df"], scope["base"], scope["dt_s"]
    for run in (solar, base):
        assert len(run) * dt == 86400
        assert run["dV_mix_w_out [m3/s]"].sum() * dt == pytest.approx(0.12)
        assert run["Q_dhw_unmet [W]"].sum() == pytest.approx(0, abs=1e-6)
    assert solar["stc_active [-]"].any()
    assert solar["Q_stc_w_out [W]"].sum() > solar["Q_stc_w_in [W]"].sum()
    assert solar["T_tank_w [°C]"].iloc[-1] == pytest.approx(base["T_tank_w [°C]"].iloc[-1], abs=0.05)
    expected = (base["E_cmp [W]"].sum() - solar["E_cmp [W]"].sum()) * dt / 3.6e6
    assert expected > 0
    assert scope["saving"] == pytest.approx(expected)
    # The page quotes the saving and the final tank temperature of both runs.
    text = re.sub(r"\s+", " ", page.read_text(encoding="utf-8"))
    (saved, final) = re.fullmatch(
        r".*preheating saves about (\d+\.\d+) kWh of compressor electricity\. "
        r"Both tanks finish near (\d+\.\d+) °C and meet the full draw\..*",
        text,
    ).groups()
    assert float(saved) == pytest.approx(expected, abs=0.006)
    for run in (solar, base):
        assert float(final) == pytest.approx(run["T_tank_w [°C]"].iloc[-1], abs=0.006)


def test_solar_preheat_window_counts_hours_from_simulation_second_zero() -> None:
    """The page tells the reader to start at local midnight: ``start_time`` places the sun, not the clock window.

    The same noon draw in the same sun runs through the collector in a run that starts at midnight and bypasses it
    in a run that starts at noon, where the draw falls at hour 0 of the clock, outside the window.
    """
    import numpy as np

    from tmhp import ASHPB_STC_preheat
    from tmhp.subsystems import SolarThermalCollector

    page = REPO_ROOT / "docs/source/tutorials/solar-preheat.rst"
    text = re.sub(r"\s+", " ", page.read_text(encoding="utf-8"))
    assert "Start the run at local midnight: set ``start_time`` to that midnight and begin your weather data" in text
    (start, end) = re.search(
        r"the collector's clock window \(``preheat_start_hour`` to ``preheat_end_hour``, (\d+)–(\d+) h by "
        r"default\) counts hours from simulation second 0\. A run that starts at noon puts its noon draw at hour 0 "
        r"of that clock, outside the window, and the collector is bypassed even in full sun\.",
        text,
    ).groups()
    defaults = SolarThermalCollector()
    assert (defaults.preheat_start_hour, defaults.preheat_end_hour) == (float(start), float(end))
    assert not defaults.is_preheat_on(0.0) and defaults.is_preheat_on(12.0)

    dt_s = 1200  # one 20-minute step carries the page's 120 L draw at 6 L/min

    def noon_draw(start_time: str, steps: int) -> tuple[bool, float, float]:
        stc = SolarThermalCollector(A_stc=4.0, stc_tilt=35.0, stc_azimuth=180.0, start_time=start_time)
        model = ASHPB_STC_preheat(stc=stc, ref="R32", T_tank_w_lower_bound=50.0, T_tank_w_upper_bound=55.0)
        dhw = np.zeros(steps)
        dhw[-1] = 6e-3 / 60  # the last step starts at local noon
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            df = model.analyze_dynamic(
                simulation_period_sec=steps * dt_s,
                dt_s=dt_s,
                T_tank_w_init_C=50.0,
                dhw_usage_schedule=dhw,
                T0_schedule=np.full(steps, 5.0),
                I_DN_schedule=np.full(steps, 800.0),
                I_dH_schedule=np.full(steps, 100.0),
            )
        row = df.iloc[-1]
        return bool(row["stc_active [-]"]), float(row["Q_solar_tank [W]"]), float(row["T_stc_stag [°C]"])

    midnight = noon_draw("2026-03-20 00:00", 12 * 3600 // dt_s + 1)
    noon = noon_draw("2026-03-20 12:00", 1)
    assert midnight[0] and midnight[1] > 0.0  # hour 12 of the window: the draw passes through the collector
    assert not noon[0] and noon[1] == 0.0  # hour 0 of the clock, outside the window: bypassed
    assert noon[2] == pytest.approx(midnight[2], rel=1e-9) and noon[2] > 100.0  # the same sun at local noon


@pytest.mark.filterwarnings(DYNAMIC_BELOW_DUTY)
def test_first_dynamic_walkthrough_computes_service_limits_and_cop():
    """The example should work on an always-full tank, with no variable-level columns."""
    scope = {}
    for code in _rst_python_blocks(REPO_ROOT / "docs/source/getting-started/first-dynamic-simulation.rst"):
        exec(code, scope)
    df = scope["df"]
    assert len(df) == 1440
    assert scope["service"]["Q_dhw_request [kWh]"] == 0
    assert scope["limits"]["off_steps [-]"] == 0
    assert scope["cop_day"] > 0
    assert "tank_level [-]" not in df


def test_space_and_hot_water_examples_deliver_the_scheduled_loads():
    """Exercise the daily ASHP/GSHP comparison and the two liquid-source boiler runs."""
    air, ground = _rst_python_blocks(REPO_ROOT / "docs/source/tutorials/heat-and-cool-a-room.rst")
    (water,) = _rst_python_blocks(REPO_ROOT / "docs/source/tutorials/hot-water-from-a-loop.rst")
    scope = {}
    exec(air, scope)
    exec(ground, scope)
    for key in ("air", "ground"):
        df = scope[key]
        assert len(df) == 24
        assert (df["mode"] == "heating").sum() == 6
        assert (df["mode"] == "cooling").sum() == 5
        assert df["Q_unmet [W]"].sum() == pytest.approx(0)
        assert df["E_tot [W]"].sum() > df["E_cmp [W]"].sum() > 0
    scope = {}
    exec(water, scope)
    for key in ("borehole", "water"):
        df = scope[key]
        assert df["dV_mix_w_out [m3/s]"].sum() * scope["dt_s"] == pytest.approx(0.03)
        assert df["Q_dhw_unmet [W]"].sum() == pytest.approx(0)
        assert df["E_tot [W]"].sum() > 0


@pytest.mark.parametrize(("year", "count"), [(2026, 8760), (2028, 8784)])
def test_annual_example_counts_each_hour_and_rejects_duplicate_times(year, count, tmp_path, monkeypatch, capsys):
    """Two active hours per mode at the ends of a real calendar keep the integration, sign and COP checks cheap."""
    import pandas as pd

    from tmhp import OperatingLimitWarning

    monkeypatch.chdir(tmp_path)
    day, _ = _rst_python_blocks(REPO_ROOT / "docs/source/tutorials/heat-and-cool-a-room.rst")
    _, annual, cop = _rst_python_blocks(REPO_ROOT / "docs/source/tutorials/annual-electricity.rst")
    scope = {}
    exec(day, scope)
    capsys.readouterr()
    times = pd.date_range(f"{year}-01-01", periods=count, freq="h", name="time")
    hours = pd.DataFrame({"load_W": 0, "outdoor_C": 7.0, "room_C": 20.0}, index=times)
    heating, cooling = [0, 1], [-2, -1]
    hours.iloc[heating] = [[-2000, 7, 20], [-1200, 2, 20]]
    hours.iloc[cooling] = [[1200, 27, 26], [2000, 32, 26]]
    hours.to_csv("hourly.csv")
    exec(annual, scope)
    rows = scope["annual"]
    assert len(rows) == count
    assert rows["time [h]"].iloc[-1] == count - 1
    assert rows["mode"].iloc[heating + cooling].tolist() == ["heating"] * 2 + ["cooling"] * 2
    printed = capsys.readouterr().out.splitlines()
    for line, steps in zip(printed[:2], (heating, cooling), strict=True):
        assert float(line.split()[-1]) == pytest.approx(rows["E_tot [W]"].iloc[steps].sum() / 1000)
    # The COP over the year is the heat the room air received or gave up (the indoor coil's sensible heat with the
    # indoor fan's heat, and its latent heat) over the electricity, a ratio of sums.
    exec(cop, scope)
    printed = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in printed] == ["Heating", "Cooling"]
    for line, steps in zip(printed, (heating, cooling), strict=True):
        hourly = rows.iloc[steps]
        assert hourly["Q_unmet [W]"].sum() == pytest.approx(0)
        ratio = (hourly["Q_room_sensible [W]"].abs() + hourly["Q_iu_latent [W]"]).sum() / hourly["E_tot [W]"].sum()
        assert float(line.split()[-1]) == pytest.approx(ratio)
        assert ratio != pytest.approx(hourly["cop_sys [-]"].mean(), rel=1e-3)
    # A year with no cooling has no cooling COP, and says so instead of dividing by zero.
    heated_only = rows.assign(**{"Q_request [W]": rows["Q_request [W]"].clip(upper=0)})
    exec(cop, {**scope, "annual": heated_only})
    assert capsys.readouterr().out.splitlines()[1] == "Cooling COP undefined: no cooling electricity"
    # So does a cooling request below the speed floor: it stands, and the unit does not run.
    short = pd.DataFrame({"load_W": [-2000, 100], "outdoor_C": [7.0, 27.0], "room_C": [20.0, 26.0]})
    with pytest.warns(OperatingLimitWarning, match="compressor_min_speed"):
        refused = scope["run_hours"](scope["AirSourceHeatPump"](), short)
    assert refused["Q_request [W]"].iloc[1] > 0
    assert refused["E_tot [W]"].iloc[1] == 0
    capsys.readouterr()
    exec(cop, {**scope, "annual": refused})
    assert capsys.readouterr().out.splitlines()[1] == "Cooling COP undefined: no cooling electricity"
    hours.index = times.where(times != times[1], times[0])
    hours.to_csv("hourly.csv")
    with pytest.raises(ValueError, match="consecutive"):
        exec(annual, scope)


@pytest.mark.parametrize("family", ["ashp", "gshp", "ashpb", "gshpb", "wshpb"])
def test_model_guide_delivers_the_quoted_duty_and_system_cop(family):
    """Each guide's first example should deliver its stated heat and COP without clipping."""
    path = REPO_ROOT / f"docs/source/models/{family}.rst"
    scope = {}
    code = _rst_python_blocks(path)[0]
    # Each guide builds the family's default machine, refrigerant included, and warns of nothing.
    assert "ref=" not in code
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        exec(code, scope)
    result = scope["result"]
    assert result["hp_is_on"] and result["failure_reason"] == "none"
    assert result["capacity_clamped"] is None
    key = "Q_ref_tank [W]" if family.endswith("b") else "Q_ref_iu [W]"
    page = " ".join(path.read_text(encoding="utf-8").split())
    assert f"{result[key]:,.0f} W" in page
    assert f"COP of {result['cop_sys [-]']:.2f}" in page


@pytest.mark.filterwarnings(STEADY_COMPRESSOR_OFF, STEADY_DUTY_CLAMPED)
@pytest.mark.parametrize(
    "page",
    [
        "models/ashp",
        "models/ashpb",
        "models/gshpb",
        "models/wshpb",
        "shared/compressor",
        pytest.param("shared/condensing-limit-charging", marks=pytest.mark.filterwarnings(DYNAMIC_BELOW_DUTY)),
        "shared/discharge-limit",
        "shared/frost",
        "shared/loop-liquid",
        "shared/subsystems",
    ],
)
def test_theory_examples_work_without_imports_from_the_model_guide(page):
    """Individually copied examples should work, including those nested in tabs."""
    blocks = _rst_python_blocks(REPO_ROOT / f"docs/source/concepts/{page}.rst")
    assert blocks
    for block in blocks:
        exec(block, {})


def test_ashp_wet_coil_guide_distinguishes_total_and_sensible_loads():
    """A zone can request net sensible cooling directly, even when the coil removes moisture."""
    path = REPO_ROOT / "docs/source/concepts/models/ashp.rst"
    wet_coil = path.read_text(encoding="utf-8").split(".. _ashp-wet-coil:")[1].split(".. _ashp-wet-outdoor-coil:")[0]
    scope = {}
    exec(_find_block(_rst_python_blocks(path), "room = ashp.analyze_steady"), scope)
    coil, room = scope["coil"], scope["room"]
    for row in (coil, room):
        assert f'``request_basis="{row["request_basis"]}"``' in wet_coil
    assert coil["Q_room_sensible [W]"] < coil["Q_request [W]"]
    assert room["Q_room_sensible [W]"] == pytest.approx(room["Q_request [W]"], rel=1e-4)
    assert room["Q_ref_iu [W]"] > room["Q_request [W]"]


@pytest.mark.filterwarnings(DYNAMIC_BELOW_DUTY)
def test_readme_steady_and_dynamic_examples_use_available_outputs():
    """The two README examples run independently and read fields available in each mode."""
    blocks = _markdown_python_blocks(REPO_ROOT / "README.md")
    steady, dynamic = {}, {}
    steady_code = _find_block(blocks, "result = ashpb.analyze_steady")
    dynamic_code = _find_block(blocks, "df = ashpb.analyze_dynamic")
    # Both examples run the default refrigerant, without an operating-limit warning.
    for code in (steady_code, dynamic_code):
        calls = [node for node in ast.walk(ast.parse(code)) if isinstance(node, ast.Call)]
        assert not any(keyword.arg == "ref" for call in calls for keyword in call.keywords), code
    from tmhp import OperatingLimitWarning

    with warnings.catch_warnings():
        warnings.simplefilter("error", OperatingLimitWarning)
        exec(steady_code, steady)
        exec(dynamic_code, dynamic)
    # However the refrigerant is passed (keyword, position, unpacked), the model that ran is on the default.
    from tmhp import AirSourceHeatPumpBoiler

    default = AirSourceHeatPumpBoiler().ref
    assert steady["ashpb"].ref == default and dynamic["ashpb"].ref == default
    assert steady["result"]["Q_ref_tank [W]"] == pytest.approx(8000)
    df = dynamic["df"]
    assert len(df) == 1440
    assert df["runtime_fraction [-]"].between(0, 1).all()
    assert df["E_tot [W]"].sum() > 0
