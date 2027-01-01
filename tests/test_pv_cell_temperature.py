"""The PV array's efficiency is the one at the cell temperature it reports.

A cell converts ``eta`` of the irradiance and rejects the rest of what it absorbs through both faces, and ``eta``
falls with the cell temperature: one state satisfies both. The array used to take the efficiency at a temperature
found with the reference efficiency, and to report another temperature.
"""

from __future__ import annotations

import numpy as np
import pytest

from tmhp.subsystems import PhotovoltaicSystem


def _plane(irradiance: float) -> dict:
    """Beam at normal incidence: nothing is lost to the incidence-angle modifier."""
    return {"total": irradiance, "beam": irradiance, "aoi": 0.0, "sky": 0.0, "ground": 0.0}


def _run(pv: PhotovoltaicSystem, irradiance: float, T0_C: float) -> dict:
    return pv.calc_performance(irradiance, 0.0, T0_C + 273.15, plane=_plane(irradiance))


@pytest.mark.parametrize("T0_C", [-15.0, 10.0, 35.0])
@pytest.mark.parametrize("irradiance", [50.0, 400.0, 1000.0])
@pytest.mark.parametrize("cell", [{}, {"beta_pv": 0.0}, {"eta_pv": 0.22, "beta_pv": 0.003, "h_o": 8.0, "A_pv": 1.7}])
def test_one_cell_state_closes_the_heat_balance_and_the_efficiency_law(T0_C, irradiance, cell):
    pv = PhotovoltaicSystem(**cell)
    r = _run(pv, irradiance, T0_C)
    T_cell = r["T_pv_K"]
    # Absorbed irradiance = electricity + heat through the two faces.
    absorbed = pv.alp_pv * irradiance * pv.A_pv
    rejected = 2.0 * pv.h_o * pv.A_pv * (T_cell - (T0_C + 273.15))
    assert r["E_pv_out"] + rejected == pytest.approx(absorbed, rel=1e-12)
    assert r["Q_l_pv"] == pytest.approx(rejected, rel=1e-9)
    # The efficiency of that electricity is the module's at the reported cell temperature.
    at_cell = pv.eta_pv * (1.0 - pv.beta_pv * (T_cell - pv.T_ref_pv_K))
    assert r["E_pv_out"] / (irradiance * pv.A_pv) == pytest.approx(at_cell, rel=1e-12)
    assert r["eta_pv"] == pytest.approx(at_cell, rel=1e-12)


def test_the_output_is_where_a_repeated_substitution_settles():
    """35 °C and 1000 W/m² on the default 5 m²: 629.156 W at 60.806 °C (631.875 W with the two temperatures)."""
    pv = PhotovoltaicSystem()
    T_cell = 308.15
    for _ in range(100):
        eta = pv.eta_pv * (1.0 - pv.beta_pv * (T_cell - pv.T_ref_pv_K))
        T_cell = 308.15 + 1000.0 * (pv.alp_pv - eta) / (2.0 * pv.h_o)
    r = _run(pv, 1000.0, 35.0)
    assert r["E_pv_out"] == pytest.approx(5000.0 * eta, rel=1e-12)
    assert r["T_pv_K"] == pytest.approx(T_cell, rel=1e-12)
    assert r["E_pv_out"] == pytest.approx(629.156, abs=5e-4)
    assert r["T_pv_K"] - 273.15 == pytest.approx(60.806, abs=5e-4)


def test_a_cell_too_hot_to_generate_gives_nothing():
    """Where the efficiency law reaches zero the array only heats up, and never consumes electricity."""
    pv = PhotovoltaicSystem(h_o=2.0)
    r = _run(pv, 1000.0, 35.0)
    assert r["E_pv_out"] == r["eta_pv"] == 0.0
    assert r["T_pv_K"] == pytest.approx(308.15 + 1000.0 * pv.alp_pv / (2.0 * pv.h_o), rel=1e-12)
    assert r["T_pv_K"] > pv.T_ref_pv_K + 1.0 / pv.beta_pv


@pytest.mark.parametrize(
    ("cell", "irradiance", "T0_C", "eta"),
    [
        # The law gives more than the cell absorbs: all of it leaves as electricity, and the cell stays at the air.
        ({"alp_pv": 0.15}, 1000.0, -10.0, 0.15),
        # So little cooling that the law's own feedback reaches one: the limits still hold.
        ({"h_o": 1.0, "eta_pv": 0.2, "beta_pv": 0.01}, 1000.0, 35.0, 0.0),
        ({"h_o": 1.0, "eta_pv": 0.2, "beta_pv": 0.01, "alp_pv": 0.2}, 1100.0, 0.0, 0.2),
    ],
)
def test_the_efficiency_stays_between_nothing_and_all_that_is_absorbed(cell, irradiance, T0_C, eta):
    pv = PhotovoltaicSystem(**cell)
    r = _run(pv, irradiance, T0_C)
    assert r["eta_pv"] == eta
    assert r["E_pv_out"] == pytest.approx(eta * irradiance * pv.A_pv, rel=1e-12)
    assert r["T_pv_K"] == pytest.approx(T0_C + 273.15 + irradiance * (pv.alp_pv - eta) / (2.0 * pv.h_o), rel=1e-12)
    law = pv.eta_pv * (1.0 - pv.beta_pv * (r["T_pv_K"] - pv.T_ref_pv_K))
    assert min(max(law, 0.0), pv.alp_pv) == eta


def test_no_sun_leaves_the_cell_at_the_outdoor_air():
    r = _run(PhotovoltaicSystem(), 0.0, 10.0)
    assert r["T_pv_K"] == 283.15
    assert r["E_pv_out"] == 0.0
    assert np.isfinite(list(r.values())).all()
