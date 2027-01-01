"""The default compressor efficiency maps (#217, #442): archive, equations, comparison and data domain.

Ten constants fitted to 134 measured points of one R290 scroll (Ossorio's thesis, Appendix 1). With
``n = N / (60 rev/s)``, the discharge pressure ``p_c`` [bar] and the isentropic compression work ``w`` of 1 m3 of
suction gas [bar]::

    w / eta_ov = c . [w, p_c, p_c / n, n^2]
    eta_v      = c . [1, PR, PR / n]
    f_loss     = c . [1, PR, PR / n]
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import CoolProp.CoolProp as CP
import numpy as np
import pandas as pd
import pytest

from tmhp import compressor_efficiency as ce
from tmhp.compressor_efficiency import (
    COEFFICIENT_VERSION,
    DOMAIN,
    IDENTITY_SCALE,
    CompressorMapScale,
    compression_work,
    efficiency_extrapolated,
    map_eta_ov,
    map_eta_v,
    map_f_loss,
)
from tmhp.refrigerant import calc_ref_state, compression_state

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "validation" / "coefficients" / COEFFICIENT_VERSION
BAR = 1e5


def _archive() -> dict:
    """What the fit script recorded."""
    return json.loads((ARCHIVE / "coefficients.json").read_text())


def _points() -> pd.DataFrame:
    """The 134 measured points, as the maps were fitted to them."""
    return pd.read_csv(ARCHIVE / "points.csv")


def _eta_ov_at(refrigerant: str, pressure_ratio: float, rps: float, T_evap_C: float) -> float:
    """The overall efficiency of a refrigerant at a pressure ratio, a speed and an evaporating temperature."""
    P_discharge, work = compression_state(refrigerant, T_evap_C, pressure_ratio)
    return map_eta_ov(work, P_discharge, rps)


# --- the archive ------------------------------------------------------------------------------------------


def test_the_generated_block_is_the_archive():
    """The constants the library ships are those the fit script wrote."""
    from validation.compressor_maps.ossorio_te.emit import block_data
    from validation.compressor_maps.ossorio_te.fit import N_REF_RPS

    data = block_data()
    assert data == {
        "COEFFICIENT_VERSION": ce.COEFFICIENT_VERSION,
        "MAP_COEFFICIENTS": ce.MAP_COEFFICIENTS,
        "MAP_DOMAIN": ce.MAP_DOMAIN,
        "MAP_TERMS": ce.MAP_TERMS,
    }
    assert ce.N_REF_RPS == N_REF_RPS == _archive()["N_ref_rps"]


def test_the_maps_have_the_ten_constants_of_442():
    """The adopted equations and their constants, as the issue states them."""
    assert ce.MAP_TERMS == {
        "eta_ov": ("w", "p_c", "p_c/n", "n^2"),
        "eta_v": ("1", "PR", "PR/n"),
        "f_loss": ("1", "PR", "PR/n"),
    }
    assert ce.MAP_COEFFICIENTS["eta_ov"] == pytest.approx((0.5031, 0.2180, 0.1028, 0.7223), abs=5e-5)
    assert ce.MAP_COEFFICIENTS["eta_v"] == pytest.approx((1.00753, -0.00928, -0.00564), abs=5e-6)
    assert ce.MAP_COEFFICIENTS["f_loss"] == pytest.approx((0.09583, -0.00279, 0.00839), abs=5e-6)


def test_the_archive_refits_from_the_measured_points():
    """The archive's constants and errors are the least-squares fit of its own derived points."""
    from validation.compressor_maps.ossorio_te.fit import fit

    points = _points()
    assert len(points) == 134
    refit = fit(points)
    for quantity, entry in _archive()["maps"].items():
        assert refit[quantity]["coefficients"] == pytest.approx(entry["coefficients"], rel=1e-6, abs=1e-9)
        for error in ("rmse", "left_out_rmse", "max_abs_error"):
            assert refit[quantity][error] == pytest.approx(entry[error], rel=1e-6), (quantity, error)


def test_no_change_of_a_constant_lowers_the_error_of_a_map():
    """The weighted fit of ``w / eta_ov`` gives, to 1 %, the least error of ``eta_ov`` itself that four constants can."""
    from scipy.optimize import least_squares
    from validation.compressor_maps.ossorio_te.fit import QUANTITIES, evaluate

    points = _points()
    for quantity in QUANTITIES:
        measured, found = points[quantity].to_numpy(), np.asarray(ce.MAP_COEFFICIENTS[quantity])
        best = least_squares(lambda c, q=quantity, y=measured: evaluate(points, q, c) - y, found)
        least = float(np.sqrt(np.mean(best.fun**2)))
        assert _archive()["maps"][quantity]["rmse"] < 1.01 * least, quantity


def test_points_are_derived_as_the_author_tabulated_them():
    """eta_v and the overall efficiency agree with the author's table (power = compressor + inverter)."""
    check = _archive()["check"]
    assert check["eta_v_vs_author_max_abs"] < 0.006
    assert check["eta_ov_vs_author_max_abs"] < 0.009


def test_the_comparison_with_the_constants_before_is_remade_by_its_script():
    """The errors of the 21 constants and of these ten, on both data sets, are what the script gives now (#442)."""
    from validation.compressor_maps.ossorio_te.compare import other_compressors, score

    recorded = json.loads((ARCHIVE / "comparison.json").read_text())
    others = other_compressors()
    assert {name: len(points) for name, points in others.items()} == recorded["other_compressors"]
    scores = score(_points(), others)
    for quantity, forms in recorded["scores"].items():
        assert set(scores[quantity]) == set(forms)
        for form, entry in forms.items():
            for key in ("constants", "rmse", "left_out_rmse", "other_compressors_mean"):
                assert scores[quantity][form][key] == pytest.approx(entry[key], rel=1e-6), (quantity, form, key)


def test_the_overall_efficiency_map_is_the_better_one_on_both_data_sets():
    """Why the four constants replaced the eight: smaller errors at left-out conditions and on other compressors."""
    scores = json.loads((ARCHIVE / "comparison.json").read_text())["scores"]["eta_ov"]
    before, adopted = scores["before"], scores["adopted"]
    assert (before["constants"], adopted["constants"]) == (8, 4)
    assert adopted["left_out_rmse"] < before["left_out_rmse"]
    smaller = [adopted["other_compressors"][k] < v for k, v in before["other_compressors"].items()]
    assert (sum(smaller), len(smaller)) == (10, 11)
    # a term in the evaporating temperature does not help where it was not fitted
    assert scores["adopted, with T_evap"]["left_out_rmse"] > adopted["left_out_rmse"]


# --- the equations ----------------------------------------------------------------------------------------


def test_the_library_evaluates_the_equations():
    """The three functions are the equations of the module docstring, term by term."""
    rng = np.random.default_rng(1)
    for pr, rps, w, p_c in zip(
        rng.uniform(1.2, 9, 20), rng.uniform(20, 120, 20), rng.uniform(1, 20, 20), rng.uniform(8, 45, 20), strict=True
    ):
        n = rps / 60.0
        terms = {"w": w, "p_c": p_c, "p_c/n": p_c / n, "n^2": n**2, "1": 1.0, "PR": pr, "PR/n": pr / n}
        total = {
            quantity: sum(
                c * terms[name] for c, name in zip(ce.MAP_COEFFICIENTS[quantity], ce.MAP_TERMS[quantity], strict=True)
            )
            for quantity in ce.QUANTITIES
        }
        assert map_eta_v(pr, rps) == pytest.approx(total["eta_v"], rel=1e-12)
        assert map_f_loss(pr, rps) == pytest.approx(total["f_loss"], rel=1e-12)
        assert map_eta_ov(w * BAR, p_c * BAR, rps) == pytest.approx(w / total["eta_ov"], rel=1e-12)


def test_the_maps_reproduce_their_points_to_the_archived_error():
    """Read through the library, the maps are as far from the measured points as the archive says."""
    points, archive = _points(), _archive()["maps"]
    pred = {
        "eta_v": [map_eta_v(r.PR, r.N_rps) for r in points.itertuples()],
        "eta_ov": [map_eta_ov(r.w_bar * BAR, r.p_cond_bar * BAR, r.N_rps) for r in points.itertuples()],
        "f_loss": [map_f_loss(r.PR, r.N_rps) for r in points.itertuples()],
    }
    for quantity, values in pred.items():
        rmse = float(np.sqrt(np.mean((np.asarray(values) - points[quantity]) ** 2)))
        assert rmse == pytest.approx(archive[quantity]["rmse"], rel=1e-9)


def test_the_compression_work_is_that_of_the_suction_gas_from_state_to_state():
    """``w`` is the isentropic enthalpy rise of 1 m3 of suction gas; for an ideal gas it is the area v dP over v_1."""
    P_discharge, work = compression_state("R32", 2.0, 3.0, 5.0)
    P_1 = CP.PropsSI("P", "T", 275.15, "Q", 1, "R32")
    h_1, s_1, rho_1 = (CP.PropsSI(k, "T", 280.15, "P", P_1, "R32") for k in "HSD")
    h_2s = CP.PropsSI("H", "P", 3.0 * P_1, "S", s_1, "R32")
    assert P_discharge == pytest.approx(3.0 * P_1, rel=1e-12)
    assert work == compression_work(rho_1, h_1, h_2s) == rho_1 * (h_2s - h_1)
    P = np.linspace(P_1, 3.0 * P_1, 2001)
    v = 1.0 / np.array([CP.PropsSI("D", "P", p, "S", s_1, "R32") for p in P])
    assert work == pytest.approx(rho_1 * float(np.trapezoid(v, P)), rel=1e-5)


def test_a_state_above_the_critical_pressure_or_outside_coolprop_is_refused():
    """There is no condensing temperature above the critical pressure, so the map is not read there."""
    with pytest.raises(ValueError, match="critical pressure of R290"):
        compression_state("R290", 0.0, 9.1)
    assert compression_state("R290", 0.0, 8.9)[0] < CP.PropsSI("Pcrit", "R290")


@pytest.mark.parametrize("refrigerant", ["R290", "R32"])
def test_a_superheat_too_small_for_a_flash_is_read_as_the_cycle_reads_it(refrigerant):
    """Below the saturation margin the suction is saturated vapour; a negative or undefined superheat is refused."""
    dry = compression_state(refrigerant, 0.0, 3.0, 0.0)
    assert compression_state(refrigerant, 0.0, 3.0, 1e-6) == dry
    P_evap = CP.PropsSI("P", "T", 273.15, "Q", 1, refrigerant)
    T_cond = CP.PropsSI("T", "P", 3.0 * P_evap, "Q", 1, refrigerant)
    cycle = calc_ref_state(273.15, T_cond, refrigerant, eta_ov=0.6, f_loss=0.1, dT_superheat=1e-6)
    assert cycle["h_ref_cmp_in [J/kg]"] == CP.PropsSI("H", "T", 273.15, "Q", 1, refrigerant)
    for bad in (-1.0, math.nan):
        with pytest.raises(ValueError, match="dT_superheat"):
            compression_state(refrigerant, 0.0, 3.0, bad)


@pytest.mark.parametrize("refrigerant", ["R290", "R32", "R410A"])
def test_eta_ov_has_no_value_between_equal_pressures(refrigerant):
    """The fluid properties may leave a work of round-off size there, which is no work; just above, the map has a value."""
    P_evap, _ = compression_state(refrigerant, 0.0, 1.0)
    for work in (0.0, 1e-9, 1e-12 * P_evap):
        with pytest.raises(ce.InvalidCompressorEfficiency):
            ce.map_eta_ov(work, P_evap, 60.0)
    P_discharge, work = compression_state(refrigerant, 0.0, 1.001)
    assert 0.0 < ce.map_eta_ov(work, P_discharge, 60.0) < 0.01


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_an_undefined_argument_is_an_invalid_efficiency(bad):
    """A pressure ratio, speed, discharge pressure or work that is no positive number has no map value."""
    P_discharge, work = compression_state("R290", 0.0, 3.0)
    for call in (
        lambda: IDENTITY_SCALE.evaluate(bad, 60.0, P_discharge, work),
        lambda: IDENTITY_SCALE.evaluate(3.0, bad, P_discharge, work),
        lambda: IDENTITY_SCALE.evaluate(3.0, 60.0, bad, work),
        lambda: IDENTITY_SCALE.evaluate(3.0, 60.0, P_discharge, bad),
    ):
        with pytest.raises(ce.InvalidCompressorEfficiency):
            call()


# --- what the maps say ------------------------------------------------------------------------------------


@pytest.mark.parametrize("refrigerant", ["R290", "R32", "R410A"])
def test_the_maps_stay_in_their_ranges_far_outside_the_data(refrigerant):
    """Nothing is clipped, and nothing has to be: 0 < eta_ov < 1 at every condensing state, speed and lift."""
    P_crit = CP.PropsSI("Pcrit", refrigerant)
    lowest, highest = 1.0, 0.0
    for T_evap_C in range(-30, 26, 5):
        P_evap = CP.PropsSI("P", "T", T_evap_C + 273.15, "Q", 1, refrigerant)
        for pr in np.geomspace(1.05, 12.0, 12):
            if not pr * P_evap < P_crit:
                continue
            P_discharge, work = compression_state(refrigerant, float(T_evap_C), float(pr))
            for rps in (10.0, 30.0, 60.0, 90.0, 120.0):
                eta = IDENTITY_SCALE.evaluate(float(pr), rps, P_discharge, work)  # range-checked
                lowest, highest = min(lowest, eta.eta_ov), max(highest, eta.eta_ov)
                assert 0.4 < eta.eta_v < 1.0 and 0.09 < eta.f_loss < 0.7, (T_evap_C, pr, rps, eta)
    assert 0.02 < lowest < 0.04 and 0.68 < highest < 0.77


def test_eta_ov_depends_on_the_refrigerant_and_on_the_evaporating_temperature():
    """At one pressure ratio and speed, only through the discharge pressure and the work of the suction gas."""
    cold, warm = _eta_ov_at("R290", 3.0, 70.0, -10.0), _eta_ov_at("R290", 3.0, 70.0, 15.0)
    assert 0.04 < warm - cold < 0.05
    assert _eta_ov_at("R32", 3.0, 70.0, 0.0) > _eta_ov_at("R290", 3.0, 70.0, 0.0) + 0.05


def test_overall_efficiency_peaks_inside_the_data_at_every_measured_speed():
    """The map rises and falls with the pressure ratio within the measured range, at every speed of the tests."""
    pr = np.linspace(1.5, 8.5, 200)
    for rps in (30.0, 50.0, 70.0, 90.0, 110.0):
        values = [_eta_ov_at("R290", float(p), rps, 0.0) for p in pr]
        peak = pr[int(np.argmax(values))]
        assert 2.5 < peak < 4.5, (rps, peak)
        assert 0.59 < max(values) < 0.68, (rps, max(values))


def test_the_data_domain_is_the_speed_range_and_the_pr_te_hull():
    """The extrapolation flag follows the speeds and the pairs of pressure ratio and evaporating temperature measured."""
    domain = DOMAIN
    assert domain.rps_range == (30.0, 110.0)
    for r in _points().itertuples():
        assert domain.contains(r.PR, r.N_rps, r.T_evap_C, rtol=1e-6), r.point_id
    assert efficiency_extrapolated(None, 3.0, 20.0, 0.0)  # below the measured speeds
    assert efficiency_extrapolated(None, 9.0, 60.0, 10.0)  # a lift the data reach only at low T_e
    assert efficiency_extrapolated(None, 2.0, 60.0, 30.0)  # warmer than the data
    assert not efficiency_extrapolated(None, 9.0, 60.0, -28.0)


def test_every_family_runs_its_rated_point_inside_the_measured_speeds():
    """A default machine is sized where the maps were measured."""
    from tmhp import (
        AirSourceHeatPump,
        AirSourceHeatPumpBoiler,
        GroundSourceHeatPump,
        GroundSourceHeatPumpBoiler,
        WaterSourceHeatPumpBoiler,
    )

    for cls in (
        AirSourceHeatPump,
        GroundSourceHeatPump,
        AirSourceHeatPumpBoiler,
        GroundSourceHeatPumpBoiler,
        WaterSourceHeatPumpBoiler,
    ):
        hp = cls()
        assert hp.compressor_scale == CompressorMapScale()
        assert 30.0 <= hp.rps_rated <= 110.0, (cls.__name__, hp.rps_rated)
