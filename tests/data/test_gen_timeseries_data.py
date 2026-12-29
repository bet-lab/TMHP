"""Compare the tutorial's executable inputs and outputs with its published data."""

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scripts.data.gen_timeseries_data import main

from tests._docs_figures import NUMBER, flat, quotes
from tests._expected_warnings import DYNAMIC_BELOW_DUTY, ENVELOPE_BELOW_SET_POINT
from tests.test_docs_examples import _rst_python_blocks

pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT, DYNAMIC_BELOW_DUTY)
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
    # In the cold morning the discharge limit reduces the duty for 15 minutes and stops the unit for 63 (ten and
    # none before the superheat was held, #373).
    assert payload["limited_steps"] == df.attrs["operating_limits"]["limited_steps [-]"] == 15
    assert set(df["capacity_binding"].dropna()) == {"discharge_temperature"}
    assert payload["off_steps"] == df.attrs["operating_limits"]["off_steps [-]"] == 63
    assert set(df["failure_reason"]) == {"none", "discharge_temp_above_max"}
    assert payload["unmet_kwh"] == 0


def test_the_page_tells_the_day_the_code_runs(tutorial: dict) -> None:
    """The times, duties and totals in the running text are those of the run."""
    df = tutorial["df"].reset_index(drop=True)
    flat = " ".join((SOURCE / "tutorials" / "realistic-dynamic-simulation.rst").read_text(encoding="utf-8").split())

    def clock(minute: int) -> str:
        return f"{minute // 60:02d}:{minute % 60:02d}"

    started = df.index[df["hp_starts [-]"] > 0]
    morning = started[started < 720]
    assert f"starts {len(started)} times, {len(morning)} of them in the cold morning" in flat
    first, noon = int(morning[0]), df.index < 720
    last = int(df.index[noon & (df["runtime_fraction [-]"] > 0)][-1])
    heat = df["Q_ref_tank [W]"] / 1000.0
    outdoor = f"{tutorial['T0_schedule'][first]:.1f}".replace("-", "−")
    assert f"At **{clock(first)}** the boiler starts in outdoor air of {outdoor} °C" in flat
    assert (
        f"{heat[first + 1]:.1f} kW in the first full minute, {heat[first + 3]:.1f} kW at {clock(first + 3)}. "
        f"With the tank at {df['T_tank_w [°C]'][first + 3]:.1f} °C no duty"
    ) in flat
    assert df["failure_reason"][first + 4] == "discharge_temp_above_max"
    assert f"Until **{clock(last)}** it runs a minute at a time" in flat
    evening = started[started >= 720]
    assert f"The first evening start is at **{clock(int(evening[0]))}**" in flat
    assert heat[df.index >= 720].max() == pytest.approx(15.0) and "its full 15 kW" in flat
    assert (
        f"delivers **{tutorial['Q_cond_kWh']:.2f} kWh** to the tank and uses **{tutorial['E_tot_kWh']:.2f} kWh** of "
        f"electricity for a **system COP of {tutorial['cop_sys_day']:.2f}**"
    ) in flat
    off = int((df["failure_reason"] != "none").sum())
    limited = int(df["capacity_binding"].notna().sum())
    assert f"In {limited} minutes of the cold morning" in flat and f"In {off} others" in flat
    assert f"The other {len(df) - off:,} rows report" in flat


def test_running_system_cop_counts_auxiliaries_and_is_undefined_until_start(payload: dict, tutorial: dict) -> None:
    """Every prefix uses total electrical energy, including partially run minutes."""
    df = tutorial["df"]
    rows = payload["series"]
    assert "cop_running" in rows[0]
    assert rows[0]["cop_running"] is None
    cumulative = df["Q_ref_tank [W]"].cumsum() / df["E_tot [W]"].cumsum()
    np.testing.assert_allclose(pd.DataFrame(rows)["cop_running"], cumulative, atol=1e-6)
    assert rows[-1]["cop_running"] == pytest.approx(tutorial["cop_sys_day"])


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


def test_the_text_says_what_the_day_does(tutorial: dict) -> None:
    """The minutes, the limit and the totals that the page names, read off the run of its code."""
    page = flat((SOURCE / "tutorials" / "realistic-dynamic-simulation.rst").read_text(encoding="utf-8"))
    df = tutorial["df"]
    heat, electricity, tank = df["Q_ref_tank [W]"], df["E_tot [W]"], df["T_tank_w [°C]"]
    first, later, delivered, peak, evening = _said(
        page,
        "From **{t}** the discharge temperature limit reduces the heat rate. At {t} the boiler still delivers {} kW and "
        "the tank continues to warm. At **{t}** the morning draw peaks, but the tank can supply it with the compressor "
        "off. The first evening start is at **{t}**. The warmer outdoor air lets the boiler deliver similar heat with "
        "less electricity.",
    )
    held = df["capacity_binding"].notna().to_numpy()
    assert first == held.argmax() and set(df["capacity_binding"][held]) == {"discharge_temperature"}
    assert held[later]
    quotes(delivered, heat.iloc[later] / 1e3, "heat rate at the limit")
    assert tank.iloc[later + 1] > tank.iloc[later]
    running = (df["runtime_fraction [-]"] > 0).to_numpy()
    assert peak == tutorial["dhw_usage_schedule"][:720].argmax() and not running[peak]
    starts = [minute for minute in range(1, len(df)) if running[minute] and not running[minute - 1]]
    assert evening == min(minute for minute in starts if minute >= 720)
    burst = np.cumsum(np.isin(np.arange(len(df)), starts))
    warm, cold = burst == 1 + starts.index(evening), burst == 1
    assert heat[warm].sum() == pytest.approx(heat[cold].sum(), rel=0.02)
    assert electricity[warm].sum() < 0.7 * electricity[cold].sum()
    (minutes,) = _said(
        page,
        "During {w} minutes of the cold morning the compressor runs at reduced duty because its discharge temperature "
        "reaches ``T_dis_max``",
    )
    assert held.nonzero()[0].max() < 12 * 60
    assert held.sum() == {"ten": 10}[minutes]
    delivered, used, cop = _said(
        page,
        "The 100 L day delivers **{} kWh** to the tank and uses **{} kWh** of electricity for a **system COP of {}**.",
    )
    quotes(delivered, tutorial["Q_cond_kWh"], "heat of the day")
    quotes(used, tutorial["E_tot_kWh"], "electricity of the day")
    quotes(cop, tutorial["cop_sys_day"], "system COP of the day")
    morning, at_night, low, high, figure = _said(
        page,
        "Two draw peaks at {t} and {t}, four bursts of heating between {} and {} °C, and cumulative system COP ending "
        "at {}.",
    )
    assert len(starts) == 4 and (morning, figure) == (peak, cop)
    assert at_night == 720 + tutorial["dhw_usage_schedule"][720:].argmax()
    quotes(low, tank.min(), "least tank temperature")
    quotes(high, tank.max(), "largest tank temperature")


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
