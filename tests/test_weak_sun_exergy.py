"""Sunlight carries exergy however weak it is, and the PV cell never destroys a negative amount.

The radiation entropy correlation ``k·G^0.9`` falls more slowly than the irradiance ``G``. Carried on to darkness it
gave dawn and dusk an exergy below zero (diffuse light under about 1e-4 W/m²), so a check that destruction is not
negative failed there. Below 1 W/m² the light now keeps the entropy per watt it has at 1 W/m² (#363).
"""

from __future__ import annotations

import pytest

from tmhp.constants import k_D, k_d
from tmhp.subsystems import PhotovoltaicSystem, SolarThermalCollector

WEAK = [1e-12, 1e-9, 1e-6, 1e-5, 1e-4, 1e-3, 1e-2, 0.1, 0.5, 1.0, 5.0]


def _plane(beam: float, sky: float) -> dict:
    """Light on a horizontal surface, the beam at normal incidence."""
    return {"total": beam + sky, "beam": beam, "aoi": 0.0, "sky": sky, "ground": 0.0}


def _pv(plane: dict, T0_C: float, **cell: float) -> dict:
    return PhotovoltaicSystem(pv_tilt=0.0, b0_pv=0.0, **cell).calc_performance(0.0, 0.0, T0_C + 273.15, plane=plane)


def _stc(plane: dict, T0_C: float) -> dict:
    stc = SolarThermalCollector(stc_tilt=0.0)
    return stc.calc_performance(0.0, 0.0, T0_C + 273.15, T0_C + 273.15, plane=plane)


@pytest.mark.parametrize("T0_C", [-30.0, -10.0, 20.0, 40.0])
@pytest.mark.parametrize("G", WEAK)
@pytest.mark.parametrize("beam_share", [0.0, 0.5, 1.0])
def test_weak_light_has_exergy_and_the_cell_destroys_some_of_it(T0_C, G, beam_share):
    plane = _plane(beam_share * G, (1.0 - beam_share) * G)
    for cell in ({}, {"eta_pv": 0.24, "beta_pv": 0.003}):
        r = _pv(plane, T0_C, **cell)
        assert r["X_sol"] > r["E_pv_out"] > 0.0
        assert r["X_c_pv"] > 0.0
        # The cell's exergy balance: light in = electricity + heat to the air + destruction.
        assert r["X_sol"] == pytest.approx(r["X_pv_out"] + r["X_l_pv"] + r["X_c_pv"], rel=1e-6)
    s = _stc(plane, T0_C)
    assert 0.0 < s["X_sol_stc"] < s["Q_sol_stc"]


def test_darkness_has_no_exergy():
    pv, stc = _pv(_plane(0.0, 0.0), 20.0), _stc(_plane(0.0, 0.0), 20.0)
    assert pv["X_sol"] == pv["X_c_pv"] == stc["X_sol_stc"] == stc["S_sol_stc"] == 0.0


@pytest.mark.parametrize(("beam", "sky"), [(1.0, 1.0), (0.0, 1.0), (850.0, 110.0), (0.0, 60.0), (20.0, 5.0)])
def test_from_1_watt_per_square_metre_the_correlation_is_as_before(beam, sky):
    T0 = 293.15
    s = k_D * beam**0.9 + k_d * sky**0.9
    pv = PhotovoltaicSystem()
    assert _pv(_plane(beam, sky), 20.0)["X_sol"] == pytest.approx(
        pv.A_pv * pv.alp_pv * (beam + sky - s * T0), rel=1e-12
    )
    r = _stc(_plane(beam, sky), 20.0)
    assert r["X_sol_stc"] / r["Q_sol_stc"] == pytest.approx(1.0 - s * T0 / (beam + sky), rel=1e-12)


@pytest.mark.parametrize("kind", ["beam", "sky"])
def test_the_exergy_does_not_jump_at_1_watt_per_square_metre(kind):
    def x(G: float) -> float:
        return _pv(_plane(G, 0.0) if kind == "beam" else _plane(0.0, G), 20.0)["X_sol"]

    assert x(1.0 - 1e-9) == pytest.approx(x(1.0 + 1e-9), rel=1e-8)
