"""Compare the tutorial's executable inputs and outputs with its published data."""

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scripts.data.gen_timeseries_data import main, reduced_duty_minutes, running_cop

from tests._docs_figures import NUMBER, flat
from tests._expected_warnings import DYNAMIC_BELOW_DUTY, DYNAMIC_OFF_AND_BELOW_DUTY, ENVELOPE_BELOW_SET_POINT
from tests.test_docs_examples import _rst_python_blocks
from tmhp.compressor_envelope import condensing_tank_cutout

pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT, DYNAMIC_BELOW_DUTY, DYNAMIC_OFF_AND_BELOW_DUTY)
SOURCE = Path(__file__).resolve().parents[2] / "docs" / "source"


def _record(figure: str) -> dict:
    """Read a checked-in figure record independently of its generator."""
    return json.loads((SOURCE / "_static" / "provenance" / f"{figure}.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def payload(tmp_path_factory: pytest.TempPathFactory) -> dict:
    """Exercise the build command's actual writer without replacing published data."""
    folder = tmp_path_factory.mktemp("day")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("scripts.data._common.DATA_DIR", folder)
        main()
    result = json.loads((folder / "timeseries-24h.json").read_text(encoding="utf-8"))
    json.dumps(result, allow_nan=False)  # browsers cannot parse NaN or Infinity
    return result


@pytest.fixture(scope="module")
def tutorial(tmp_path_factory: pytest.TempPathFactory) -> dict:
    """Run the reader's code including its CSV export, independently of the generator."""
    folder = tmp_path_factory.mktemp("tutorial")
    namespace: dict = {}
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(folder)
        for block in _rst_python_blocks(SOURCE / "tutorials" / "realistic-dynamic-simulation.rst"):
            exec(block, namespace)
    return namespace


def test_widget_matches_every_minute_of_the_example(payload: dict, tutorial: dict) -> None:
    """Catch a replacement of the dynamic run with pulses or a coarser time step."""
    df = tutorial["df"]
    data = pd.DataFrame(payload["series"])
    assert payload["step_min"] == 1
    assert data["t_min"].tolist() == list(range(1440))
    assert payload["lower_c"] == pytest.approx(tutorial["ashpb"].T_tank_w_lower_bound)
    assert payload["upper_c"] == pytest.approx(tutorial["ashpb"].T_tank_w_upper_bound)
    assert payload["volume_l"] == pytest.approx(100)
    np.testing.assert_allclose(data["draw_lpm"], tutorial["dhw_usage_schedule"] * 60_000, atol=1e-6)
    np.testing.assert_allclose(data["t_amb_c"], tutorial["T0_schedule"], atol=1e-6)
    for key, column, scale in (
        ("t_tank_c", "T_tank_w [°C]", 1),
        ("run", "runtime_fraction [-]", 1),
        ("q_heat_kw", "Q_ref_tank [W]", 1_000),
        ("q_demand_kw", "Q_dhw_request [W]", 1_000),
        ("q_unmet_kw", "Q_dhw_unmet [W]", 1_000),
        ("p_total_kw", "E_tot [W]", 1_000),
        ("p_cmp_kw", "E_cmp [W]", 1_000),
        ("cop", "cop_sys [-]", 1),
    ):
        np.testing.assert_allclose(data[key], df[column] / scale, atol=1e-6, err_msg=key)
    assert data["limit"].fillna("").tolist() == df["capacity_binding"].fillna("").tolist()
    # The default charges on at the condensing limit; in the cold morning the discharge limit holds the duty or
    # stops the unit.
    assert df.attrs["operating_limits"]["limited_steps [-]"] == 450
    # The time at reduced duty is not the number of steps with one. A step that charges on at the condensing limit
    # starts at the full duty and counts for its part on the limit; a step at one duty counts for its whole run.
    # Most of those are held by the discharge limit, and some by the condensing limit with the charge withheld.
    run, clamped = df["runtime_fraction [-]"], df["capacity_clamped"] == "max"
    condensing = df["capacity_binding"] == "condensing_temperature"
    part = df["reduced_duty_fraction [-]"]
    on_limit = clamped & (part > 0.0)
    held = clamped & ~on_limit
    assert not (part[~clamped] > 0.0).any() and condensing[on_limit].all()
    assert (part[on_limit] <= run[on_limit] + 1e-12).all()
    withheld = held & condensing
    assert withheld.any() and set(df["reduced_duty_withheld"][withheld]) == {"discharge_temperature"}
    assert part[on_limit].sum() < run[on_limit].sum() - 0.9  # the first minute is at the full duty, before the limit
    duty = df["Q_ref_tank [W]"][held] / run[held]
    assert (duty < 0.9 * tutorial["ashpb"].hp_capacity).all()
    minutes = part[on_limit].sum() + run[held].sum()
    assert reduced_duty_minutes(df) == pytest.approx(minutes, rel=1e-9)
    assert payload["limited_min"] == pytest.approx(minutes, abs=0.051)
    assert set(df["capacity_binding"].dropna()) == {"condensing_temperature", "discharge_temperature"}
    assert payload["off_steps"] == df.attrs["operating_limits"]["off_steps [-]"] == 10
    assert set(df["failure_reason"]) == {"none", "discharge_temp_above_max"}
    assert payload["unmet_kwh"] == 0


def test_the_page_tells_the_day_the_code_runs(tutorial: dict) -> None:
    """The times, duties and totals in the running text are those of the run."""
    df, model = tutorial["df"].reset_index(drop=True), tutorial["ashpb"]
    flat = " ".join((SOURCE / "tutorials" / "realistic-dynamic-simulation.rst").read_text(encoding="utf-8").split())

    def clock(minute: int) -> str:
        return f"{minute // 60:02d}:{minute % 60:02d}"

    started = df.index[df["hp_starts [-]"] > 0]
    (morning,) = started[(started > 60) & (started < 720)]
    assert f"starts {len(started)} times: at midnight, in the cold morning and in the evening" in flat
    tank, heat, run = df["T_tank_w [°C]"], df["Q_ref_tank [W]"] / 1000.0, df["runtime_fraction [-]"]
    outdoor = [f"{T:.1f}".replace("-", "−") for T in tutorial["T0_schedule"]]
    # Midnight: on the condensing limit from the first minute, to where the discharge ends the charge.
    assert started[0] == 0 and df["capacity_binding"][0] == "condensing_temperature"
    assert (
        f"At **00:00** the tank is below the lower bound and the boiler starts in outdoor air of {outdoor[0]} °C"
        in flat
    )
    assert f"{heat[1]:.1f} kW in the second minute, {heat[7]:.1f} kW at 00:07" in flat
    assert run[7] == 1.0 and run[9] == 0.0 and f"It stops at {tank[8]:.1f} °C" in flat
    # The cold morning: no reduced duty, the nameplate cut-out, no duty at all, single minutes, the hold.
    cut_out = condensing_tank_cutout(model)
    assert f"the boiler heats the tank to {cut_out:.1f} °C at most" in flat
    below = int(df.index[tank < cut_out - 0.01][df.index[tank < cut_out - 0.01] > 60][0])
    assert (
        f"When it falls below {cut_out:.1f} °C at **{clock(below)}**, the outdoor air is at {outdoor[below]} °C" in flat
    )
    assert run[9 : below + 1].max() == 0.0 and tank[below - 1] < model.T_tank_w_lower_bound
    assert df["failure_reason"][below + 1] == "discharge_temp_above_max"
    assert (
        f"At **{clock(morning)}** the tank is at {tank[morning]:.1f} °C, the hottest at which the discharge limit "
        "leaves a duty. The boiler starts and holds the tank there." in flat
    )
    hold = int(df.index[(df.index > morning) & (tank > cut_out - 0.01)][0])
    assert set(df["hp_stop_reason"][morning:hold]) == {"discharge_limit"}
    assert (tank[morning:hold].diff().dropna() > -1e-3).all() and run[morning:hold].min() > 0.0
    assert f"from {clock(hold)} the boiler holds the tank at {cut_out:.1f} °C" in flat
    resumed = int(df.index[tank > cut_out + 0.01][df.index[tank > cut_out + 0.01] > hold][0])
    assert tank[hold : resumed - 1].to_numpy() == pytest.approx(cut_out, abs=0.01)
    assert f"At **{clock(resumed)}** the air is at {outdoor[resumed]} °C" in flat
    upper = int(df.index[(df.index > resumed) & (run == 0.0)][0]) - 1
    assert tank[upper] == pytest.approx(model.T_tank_w_upper_bound, abs=0.02)
    assert f"to the upper bound at {clock(upper)}" in flat
    (evening,) = started[started >= 720]
    assert f"The evening start is at **{clock(int(evening))}**" in flat
    last = int(df.index[run > 0][-1])
    assert f"holds it near the upper bound until {clock(last)}" in flat
    assert tank[evening + 4 : last].min() > model.T_tank_w_upper_bound - 0.5
    low, high = model.T_tank_w_lower_bound, model.T_tank_w_upper_bound
    assert f"lowers the band to {low:.0f}–{high:.0f} °C with a warning" in flat
    assert f"needs {model.T_cond_max - high:.1f} K of that across the tank heat exchanger" in flat
    assert (
        f"delivers **{tutorial['Q_cond_kWh']:.2f} kWh** to the tank and uses **{tutorial['E_tot_kWh']:.2f} kWh** of "
        f"electricity for a **system COP of {tutorial['cop_sys_day']:.2f}**"
    ) in flat
    off = int((df["failure_reason"] != "none").sum())
    # The rows that count as limited: the hold at the stop carries the binding on a row without heat too.
    bindings = df.attrs["operating_limits"]["limited_bindings"]
    limited = {name: row["steps [-]"] for name, row in bindings.items()}
    assert sum(limited.values()) == df.attrs["operating_limits"]["limited_steps [-]"]
    assert f"The summary counts {sum(limited.values())} one-minute steps that deliver less than the duty" in flat
    assert f"In {limited['condensing_temperature']} of them the condensing limit holds the compressor" in flat
    held = run[(df["capacity_binding"] == "condensing_temperature") & (run > 0.0)]
    assert (held < 1.0).mean() > 0.5 and "runs for only a part of the minute in most of them" in flat
    assert f"In the other {limited['discharge_temperature']}, in the cold morning, the discharge temperature" in flat
    assert df.index[df["capacity_binding"] == "discharge_temperature"].max() < 720
    assert f"In {off} more steps the thermostat calls" in flat
    assert f"The other {len(df) - off:,} rows report" in flat


def test_running_system_cop_counts_auxiliaries_and_is_undefined_until_start(payload: dict, tutorial: dict) -> None:
    """Every prefix uses total electrical energy, including partially run minutes."""
    df = tutorial["df"]
    rows = payload["series"]
    cumulative = df["Q_ref_tank [W]"].cumsum() / df["E_tot [W]"].cumsum()
    np.testing.assert_allclose(pd.DataFrame(rows)["cop_running"], cumulative, atol=1e-6)
    assert rows[-1]["cop_running"] == pytest.approx(tutorial["cop_sys_day"])
    # This day starts at midnight; a day that starts later has no ratio before the first start.
    late = pd.DataFrame({"Q_ref_tank [W]": [0.0, 0.0, 300.0], "E_tot [W]": [0.0, 0.0, 100.0]})
    assert running_cop(late).isna().tolist() == [True, True, False] and running_cop(late).iloc[-1] == 3.0


def test_figure_totals_match_the_tutorial(tutorial: dict) -> None:
    """Detect a different initial tank, weather or draw profile in the illustration."""
    record = _record("dynamic_24h_timeseries")["data"]
    assert record["Q_ref_tank_kWh"] == pytest.approx(tutorial["Q_cond_kWh"])
    assert record["E_tot_kWh"] == pytest.approx(tutorial["E_tot_kWh"])
    assert record["cop_sys_day"] == pytest.approx(tutorial["cop_sys_day"])


def _said(page: str, template: str) -> list:
    """What the page says at the ``{}`` (a figure), ``{w}`` (a word) and ``{t}`` (a time, in minutes) of ``template``."""
    kinds = {"{}": NUMBER, "{w}": r"(\w+)", "{t}": r"(\d\d:\d\d)"}
    parts = re.split(r"(\{[wt]?\})", template)
    (found,) = re.findall("".join(kinds.get(part) or re.escape(part) for part in parts), page)
    cells = [found] if isinstance(found, str) else found
    return [60 * int(cell[:2]) + int(cell[3:]) if ":" in cell else cell for cell in cells]


def test_the_text_says_what_the_draw_and_the_evening_do(tutorial: dict) -> None:
    """The morning draw that the tank supplies, and the electricity of the evening against the morning's."""
    page = flat((SOURCE / "tutorials" / "realistic-dynamic-simulation.rst").read_text(encoding="utf-8"))
    df = tutorial["df"].reset_index(drop=True)
    (peak,) = _said(page, "The morning draw peaks at **{t}**, and the tank supplies it.")
    assert peak == tutorial["dhw_usage_schedule"][:720].argmax()
    assert df["Q_dhw_unmet [W]"][:720].max() == 0.0
    evening, last = _said(
        page,
        "The evening start is at **{t}**. In the warmer outdoor air the boiler heats the tank with less electricity and "
        "holds it near the upper bound until {t}.",
    )
    assert df["hp_starts [-]"][evening] == 1 and df["runtime_fraction [-]"][last + 1 :].max() == 0.0
    morning_run, evening_run = df[60:720], df[evening : last + 1]
    spent = [run["E_tot [W]"].sum() / run["Q_ref_tank [W]"].sum() for run in (morning_run, evening_run)]
    assert spent[1] < 0.85 * spent[0]


def test_heavy_draw_keeps_the_two_original_peaks(payload: dict) -> None:
    """The alternate day preserves the high-demand case and its own starting tank."""
    assert "heavy" in payload
    alternative = payload["heavy"]
    assert alternative["initial_c"] == 50
    draw = np.array([r["draw_lpm"] for r in alternative["series"]])
    assert draw[:720].argmax() == 7 * 60
    assert draw[720:].argmax() + 720 == 20 * 60
    np.testing.assert_allclose(draw[[420, 1200]], [12, 8])
    assert draw.sum() == pytest.approx(alternative["volume_l"], abs=1e-4)


def test_refrigerant_figure_matches_four_default_frost_corrected_cycles() -> None:
    """The figure must use the same fluids, pressures and frost settings as the sweep."""
    namespace: dict = {}
    exec(_rst_python_blocks(SOURCE / "tutorials" / "swap-refrigerant.rst")[0], namespace)
    records = _record("refrigerant_compare_ph")["data"]
    assert list(records) == namespace["refrigerants"] == ["R32", "R290", "R410A", "R134a"]
    for ref, row in namespace["df"].items():
        point = records[ref]
        assert point["cop_sys [-]"] == pytest.approx(row["cop_sys [-]"])
        assert point["Q_ref_tank [W]"] == pytest.approx(8_000)
        assert point["defrost_fraction [-]"] > 0
        assert point["P_ref_cond_sat_v [Pa]"] == pytest.approx(row["P_ref_cond_sat_v [Pa]"])
        assert point["P_ref_evap_sat [Pa]"] == pytest.approx(row["P_ref_evap_sat [Pa]"])
