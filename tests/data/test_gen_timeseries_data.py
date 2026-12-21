"""Compare the tutorial's executable inputs and outputs with its published data."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scripts.data.gen_timeseries_data import main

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
    # Ten minutes held by the discharge limit (four by the condensing limit before the dry suction of #357).
    assert payload["limited_steps"] == df.attrs["operating_limits"]["limited_steps [-]"] == 10
    assert set(df["capacity_binding"].dropna()) == {"discharge_temperature"}
    assert payload["off_steps"] == df.attrs["operating_limits"]["off_steps [-]"] == 0
    assert payload["unmet_kwh"] == 0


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
    for row in namespace["df"].to_dict("records"):
        point = records[row["ref"]]
        assert point["cop_sys [-]"] == pytest.approx(row["cop_sys [-]"])
        assert point["Q_ref_tank [W]"] == pytest.approx(8_000)
        assert point["defrost_fraction [-]"] > 0
        assert point["P_ref_cond_sat_v [Pa]"] / 1e6 == pytest.approx(row["P_cond [MPa]"])
        assert point["P_ref_evap_sat [Pa]"] / 1e6 == pytest.approx(row["P_evap [MPa]"])
