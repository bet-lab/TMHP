"""The shared page of the collector, the UV lamp, the array and the battery: its numbers and its chart are the library's.

Page: ``docs/source/concepts/shared/subsystems.rst``. The chart of a day with an array and a battery is
``scripts/data/figures/pv_battery_day.py``; the balances the page prints are held at every step of its runs.
"""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scripts.data.figures import pv_battery_day

import tmhp
from tests._docs_figures import flat, quotes, sentence, value
from tmhp.subsystems import EnergyStorageSystem, PhotovoltaicSystem, SolarThermalCollector

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"
PAGE = (DOCS / "concepts" / "shared" / "subsystems.rst").read_text(encoding="utf-8")
CHART: dict[str, Any] = json.loads((DOCS / "_static/data/figures/pv-battery-day.json").read_text(encoding="utf-8"))
SIZES = pv_battery_day.BATTERIES_KWH


@pytest.fixture(scope="module", params=range(len(SIZES)), ids=[f"{size:g} kWh" for size in SIZES])
def day(request: pytest.FixtureRequest) -> tuple[int, Any]:
    return request.param, pv_battery_day.run(SIZES[request.param])


def test_every_step_of_the_day_closes(day: tuple[int, Any]) -> None:
    """The balances the page prints, at every step of the runs behind the chart."""
    at, rows = day
    of = {key.removesuffix(" [W]"): rows[key].to_numpy(dtype=float) for key in rows if key.endswith(" [W]")}
    np.testing.assert_allclose(
        of["E_pv_out"], of["Q_l_ctrl"] + of["E_pv_to_inv"] + of["E_ess_chg"] + of["E_dump"], atol=1e-6
    )
    np.testing.assert_allclose(of["E_tot"], of["E_inv_out"] + of["E_grid_import"], atol=1e-6)
    into = of["E_pv_to_inv"] + of["E_ess_dis"]
    eta_inv = inspect.signature(tmhp.ASHPB_PV_ESS).parameters["eta_inv"].default
    np.testing.assert_allclose(of["E_inv_out"], eta_inv * into, atol=1e-6)
    np.testing.assert_allclose(of["Q_l_inv"], (1 - eta_inv) * into, atol=1e-6)
    charge = np.array([EnergyStorageSystem().SOC_init, *rows["SOC_ess [-]"]])
    stored = SIZES[at] * pv_battery_day.JOULES * np.diff(charge) / pv_battery_day.DT_S
    np.testing.assert_allclose(of["E_ess_chg"] - of["E_ess_dis"], stored + of["Q_l_ess"], atol=1e-6)
    for line in (
        "E_pv_out  = Q_l_ctrl + E_pv_to_inv + E_ess_chg + E_dump",
        "E_tot     = E_inv_out + E_grid_import",
        "E_inv_out = eta_inv * (E_pv_to_inv + E_ess_dis)",
        "Q_l_inv   = (1 - eta_inv) * (E_pv_to_inv + E_ess_dis)",
        "E_ess_chg - E_ess_dis = C_ess_max * dSOC_ess/dt + Q_l_ess",
    ):
        assert line in PAGE


def test_the_lines_of_the_chart_add_up() -> None:
    """What the chart draws: the array's power less the controller's loss, and the sources of the load."""
    eta_ctrl = PhotovoltaicSystem().eta_ctrl
    for at in range(len(SIZES)):
        array, supply, charge = (
            {s["name"]: np.array(s["values"]) for s in panel["series"] if s["when"] == [at]}
            for panel in CHART["panels"]
        )
        used = array["To the boiler"] + array["To the battery"] + array["Discarded"]
        np.testing.assert_allclose(used, eta_ctrl * array["Output"], atol=0.002)
        np.testing.assert_allclose(supply["Array"] + supply["Battery"] + supply["Grid"], supply["Load"], atol=0.002)
        assert charge["Charge"][0] == 100 * EnergyStorageSystem().SOC_init


def test_the_day_is_described_with_the_numbers_of_the_chart() -> None:
    of = {(battery, what): number for battery, what, number in CHART["table"]["rows"]}
    area, large, small, output, stored, full, discarded = sentence(
        PAGE,
        "A clear day of an ASHPB with a {} m² array, for a battery of {} kWh and one of {} kWh. The array delivers {} kWh, "
        "nearly all of it while the boiler is off. The large battery stores {} kWh and serves most of the evening run. The "
        "small one is full before {}:00, and {} kWh are discarded.",
    )
    assert value(area) == pv_battery_day.A_PV_M2 and (value(large), value(small)) == SIZES
    assert value(small) == EnergyStorageSystem().C_ess_max / 3.6e6
    first, second = f"{large} kWh", f"{small} kWh"
    quotes(output, of[first, "Array output"], "array output")
    quotes(stored, of[first, "Into the battery"], "stored by the large battery")
    quotes(discarded, of[second, "Discarded"], "discarded with the small battery")
    assert of[first, "Discarded"] == 0
    assert of[first, "To the boiler"] < 0.05 * of[first, "Array output"]
    charge = next(s["values"] for s in CHART["panels"][2]["series"] if s["when"] == [1])
    assert charge[int(full) * 6] == 100.0 > charge[(int(full) - 1) * 6]
    # "most of the evening run": the battery's share of the load after 18:00.
    load, battery = (
        sum(next(s["values"] for s in CHART["panels"][1]["series"] if s["when"] == [0] and s["name"] == name)[108:])
        for name in ("Load", "Battery")
    )
    assert battery > 0.5 * load


def test_the_first_tenth_of_the_charge_stays_in_the_battery() -> None:
    (cost,) = sentence(PAGE, "it costs {} kWh of array power for each kWh of capacity.")
    battery = EnergyStorageSystem()
    assert (battery.SOC_init, battery.SOC_min) == (0.0, 0.10)
    assert "``SOC_init`` is 0, and a battery does not discharge below ``SOC_min``, 0.10." in flat(PAGE)
    hour = 3600.0
    battery.charge(battery.SOC_min * battery.C_ess_max / battery.eta_ess_chg / hour, hour, 293.15)
    assert battery.SOC_ess == pytest.approx(battery.SOC_min)
    assert battery.discharge(1000.0, hour, 293.15)["E_ess_dis"] == pytest.approx(0.0, abs=1e-9)
    quotes(cost, battery.SOC_min / battery.eta_ess_chg, "charge below the floor")
    # A battery that starts at the floor gives its first charge back.
    used = EnergyStorageSystem(SOC_init=0.10)
    used.charge(100.0, hour, 293.15)
    given_back = used.discharge(1000.0, hour, 293.15)["E_ess_dis"]
    assert given_back == pytest.approx(100.0 * used.eta_ess_chg * used.eta_ess_dis)


def test_the_tables_give_the_defaults_of_the_library() -> None:
    collector, text = SolarThermalCollector(), flat(PAGE)
    for name in ("dT_stc_on", "dT_stc_off"):
        assert f"``{name}``, {getattr(collector, name):g} K" in text
    for name in ("T_stc_tank_max", "T_stc_boil", "T_stc_freeze", "T_stc_lockout"):
        assert f"``{name}``, {getattr(collector, name):g} °C" in text
    window = f"{collector.preheat_start_hour:g} to {collector.preheat_end_hour:g} h"
    assert f"``preheat_start_hour``, ``preheat_end_hour``, {window}" in text and f"({window})" in text
    for name, unit in (("eta0_stc", ""), ("a1_stc", " W/(m²·K)"), ("a2_stc", " W/(m²·K²)"), ("b0_stc", "")):
        assert re.search(rf"``{name}`` {getattr(collector, name):g}0*{re.escape(unit)}", text), name
    battery = EnergyStorageSystem()
    assert battery.eta_ess_chg == battery.eta_ess_dis == 0.90
    assert "* - ``eta_ess_chg``, ``eta_ess_dis`` - 0.90 each" in text
    assert f"* - ``eta_ctrl``, charge controller - {PhotovoltaicSystem().eta_ctrl:.2f}" in text
    eta_inv = inspect.signature(tmhp.ASHPB_PV_ESS).parameters["eta_inv"].default
    assert f"* - ``eta_inv``, inverter - {eta_inv:.2f}" in text
