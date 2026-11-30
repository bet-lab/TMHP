"""The efficiency maps of library releases, recorded outside the library (#164).

``validation/coefficients/recorded_maps`` keeps two releases' maps, for the
validation studies that compare against them and for the tests whose
scenarios were recorded on machines built with them (``tests/conftest.py``,
marker ``earlier_defaults``). These tests pin each record to its archive:

* the ``ossorio-r290-te-2026-11-21`` maps: the coefficients against the
  archive, and the values against the library while the library ships the
  same version;
* the ``v2026-09-24`` correlations: their constants against the archive and
  the shapes the standalone-compressor data put there.

The rules every efficiency obeys, whatever its origin (``0 < eta <= 1``, call
forms), are in ``test_compressor_efficiency_guards.py``; the library's default
models in ``test_compressor_default_map.py``.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from validation.coefficients import recorded_maps
from validation.coefficients.recorded_maps import ossorio_r290_te_2026_11_21 as ossorio
from validation.coefficients.recorded_maps import v2026_09_24 as correlations

import tmhp.compressor_efficiency as library
from tmhp.compressor_efficiency import SuctionState, _eval_eff

REPO = Path(__file__).resolve().parents[1]
COEFFICIENTS = REPO / "validation" / "coefficients"

# --------------------------------------------------------------------------------------------------------------
# The record as a whole
# --------------------------------------------------------------------------------------------------------------


def test_every_recorded_release_has_its_archive_folder():
    assert set(recorded_maps.RELEASES) == {"ossorio-r290-te-2026-11-21", "v2026-09-24"}
    for release, module in recorded_maps.RELEASES.items():
        assert release == module.COEFFICIENT_VERSION
        assert (COEFFICIENTS / release).is_dir()


@pytest.mark.parametrize("release", sorted(recorded_maps.RELEASES))
def test_recorded_efficiencies_are_the_three_constructor_arguments(release):
    module = recorded_maps.RELEASES[release]
    models = recorded_maps.recorded_efficiencies(release, 47.0)
    assert sorted(models) == ["eta_cmp", "eta_cmp_isen", "eta_cmp_vol"]
    for name, factory in (
        ("eta_cmp_isen", module.make_eta_isen),
        ("eta_cmp_vol", module.make_eta_vol),
        ("eta_cmp", module.make_eta_em),
    ):
        for pr, rps in ((1.8, 20.0), (3.0, 47.0), (6.0, 90.0)):
            if library.needs_state(models[name]):
                # model(PR, rps, state), like the library's defaults
                state = SuctionState(273.15 - 5.0)
                assert models[name](pr, rps, state) == factory(47.0)(pr, rps, state)
                assert _eval_eff(models[name], pr, rps, state) == min(1.0, models[name](pr, rps, state))
            else:
                # plain user-style callables: the library evaluates them as model(PR, rps), no suction state
                assert models[name](pr, rps) == factory(47.0)(pr, rps)
                assert _eval_eff(models[name], pr, rps) == min(1.0, models[name](pr, rps))
    with pytest.raises(ValueError, match="no recorded map"):
        recorded_maps.recorded_efficiencies("semi-empirical-2026-11-15", 47.0)


# --------------------------------------------------------------------------------------------------------------
# ossorio-r290-te-2026-11-21: the maps of 2026-11-21
# --------------------------------------------------------------------------------------------------------------

OSSORIO_QUANTITIES = ("eta_cmp_isen", "eta_cmp_vol", "eta_cmp")
#: (PR, rps, T_e [C]) inside and outside the fitting data, the speed floor and the ceiling included.
OSSORIO_POINTS = [
    (pr, rps, te)
    for pr in (1.3, 2.0, 3.5, 6.0, 9.0, 12.0)
    for rps in (15.0, 30.0, 70.0, 110.0, 120.0)
    for te in (-30.0, -5.0, 15.0)
]


def test_ossorio_record_coefficients_are_the_archive():
    archive = json.loads((COEFFICIENTS / ossorio.COEFFICIENT_VERSION / "coefficients.json").read_text())
    assert archive["version"] == ossorio.COEFFICIENT_VERSION
    for name, count in ossorio.TERMS.items():
        assert ossorio.coefficients()[name] == tuple(archive["maps"][name]["coefficients"])
        assert len(archive["maps"][name]["terms"]) == count


@pytest.mark.skipif(
    library.COEFFICIENT_VERSION != ossorio.COEFFICIENT_VERSION,
    reason="the library ships another map now; the record keeps the numbers of 2026-11-21",
)
@pytest.mark.parametrize("quantity", OSSORIO_QUANTITIES)
def test_ossorio_record_is_the_library_map_of_the_same_version(quantity):
    """While the library ships this version, the record gives its default maps number for number."""
    assert dict(ossorio.coefficients()) == library.MAP_COEFFICIENTS
    recorded = recorded_maps.recorded_efficiencies(ossorio.COEFFICIENT_VERSION, 60.0)[quantity]
    shipped = library.default_efficiencies()[quantity]
    for pr, rps, te in OSSORIO_POINTS:
        state = SuctionState(te + 273.15)
        assert recorded(pr, rps, state) == shipped(pr, rps, state)


def test_ossorio_record_reads_the_suction_state_and_no_rated_speed():
    model = ossorio.make_eta_isen(40.0)
    assert library.needs_state(model)
    assert model(3.0, 60.0, SuctionState(268.15)) == ossorio.make_eta_isen(90.0)(3.0, 60.0, SuctionState(268.15))
    assert model(3.0, 60.0, SuctionState(268.15)) != model(3.0, 60.0, SuctionState(283.15))  # the T_e term
    # no validity domain: a machine built with the record reports no extrapolation, like any caller's model
    assert getattr(model, "validity_domain", None) is None


def test_ossorio_record_answers_invalid_calls_as_the_library_maps_do():
    """No state, nonfinite inputs, and a loss share that leaves nothing for the gas: the library's exceptions."""
    state = SuctionState(268.15)
    for quantity in OSSORIO_QUANTITIES:
        model = ossorio.RecordedMapEfficiency(quantity)
        with pytest.raises(library.SuctionStateRequired):
            model(3.0, 60.0)
        with pytest.raises(library.SuctionStateRequired):
            model(3.0, 60.0, None)
        for pr, rps in ((math.nan, 60.0), (3.0, math.inf), (-1.0, 60.0)):
            with pytest.raises(library.InvalidCompressorEfficiency):
                model(pr, rps, state)
    # f_loss grows with N^2: far above the data (500 rev/s) it exceeds one, and no isentropic efficiency follows
    assert ossorio.RecordedMapEfficiency("eta_cmp")(3.0, 500.0, state) <= 0.0
    with pytest.raises(library.InvalidCompressorEfficiency):
        ossorio.RecordedMapEfficiency("eta_cmp_isen")(3.0, 500.0, state)
    with pytest.raises(ValueError, match="no recorded map"):
        ossorio.RecordedMapEfficiency("eta_cmp_total")


# --------------------------------------------------------------------------------------------------------------
# v2026-09-24: the correlations before the quadratic map
# --------------------------------------------------------------------------------------------------------------

SPEEDS = [5.0, 10.0, 15.0, 20.0, 30.0, 40.0, 50.0, 70.0, 90.0, 110.0, 130.0, 150.0]
PRESSURE_RATIOS = [1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0]


def test_correlation_constants_match_their_archive() -> None:
    """The numbers in the record are the numbers in validation/coefficients/v2026-09-24/."""
    archive = json.loads((COEFFICIENTS / correlations.COEFFICIENT_VERSION / "coefficients.json").read_text())
    c = correlations.coefficients()
    assert archive["version"] == correlations.COEFFICIENT_VERSION == c["version"]
    for k in ("ETA_VOL_A", "ETA_VOL_B", "ETA_VOL_C"):
        assert c[k] == pytest.approx(archive["eta_vol"][k], abs=5e-6)
    for k in ("ETA_OI_A", "ETA_OI_B", "ETA_OI_C", "ETA_LEAK_C", "ETA_FLOW_D"):
        assert c[k] == pytest.approx(archive["eta_oi"][k], abs=5e-6)
    for k in ("ETA_LEAK_TWO_SIDED", "ETA_FLOW_TWO_SIDED", "ETA_OI_HAS_DRIVE"):
        assert c[k] == archive["eta_oi"][k]
    for k in ("ETA_EM_N0", "ETA_EM_P0"):
        assert c[k] == pytest.approx(archive["split"][k], abs=5e-6)
    assert c["ETA_EM_REF"] == pytest.approx(archive["split"]["ETA_EM_REF"], abs=5e-5)


@pytest.mark.parametrize("pressure_ratio", PRESSURE_RATIOS)
@pytest.mark.parametrize("rated", [40.0, 50.0, 60.0])
def test_delivered_duty_is_monotonic_in_speed(pressure_ratio: float, rated: float) -> None:
    """`solve_compressor_speed` brackets a root, so duty must rise with speed."""
    eta_vol = correlations.make_eta_vol(rated)
    previous = -math.inf
    for rps in SPEEDS:
        duty = rps * eta_vol(pressure_ratio, rps)
        assert duty > previous, f"duty fell between speeds at rps={rps}"
        previous = duty


def test_volumetric_speed_term_penalises_low_speed_only() -> None:
    """No bonus above rated speed: that direction is thin in the data."""
    eta_vol = correlations.make_eta_vol(60.0)
    at_rated = eta_vol(3.0, 60.0)
    assert eta_vol(3.0, 20.0) < at_rated
    assert eta_vol(3.0, 90.0) == pytest.approx(at_rated)
    # a quarter of rated speed costs a few points, as the Copeland set shows (~5-7 pp at n* 0.27)
    assert 0.02 < at_rated - eta_vol(3.0, 15.0) < 0.12


def test_speed_factor_is_one_at_rated_and_saturating() -> None:
    speed_factor_em = correlations.speed_factor_em
    assert speed_factor_em(1.0) == pytest.approx(1.0)
    assert speed_factor_em(0.5) < speed_factor_em(0.8) < 1.0
    # drive-only floor of the electro-mechanical loss (Ossorio & Navarro-Peris 2023):
    # 4-15 % at a quarter of rated speed, and no less than the drive alone shows
    drop = 1.0 - speed_factor_em(0.25)
    assert 0.04 < drop < 0.15, drop


def test_speed_factor_is_held_past_twice_rated_speed() -> None:
    """Above n* = 2 the data end; the factor is held, not followed."""
    speed_factor_em = correlations.speed_factor_em
    assert correlations.N_STAR_MAX == 2.0
    assert 1.0 < speed_factor_em(1.3) < speed_factor_em(2.0) < 1.0 + correlations.ETA_EM_N0
    assert speed_factor_em(2.5) == pytest.approx(speed_factor_em(2.0))


def test_leakage_term_scales_with_lift_and_is_one_sided() -> None:
    """The low-speed loss of the isentropic efficiency grows with (PR-1)/n* and awards no bonus above rated."""
    leakage_factor = correlations.leakage_factor
    assert correlations.ETA_LEAK_C > 0.0
    assert leakage_factor(2.0, 1.0) == pytest.approx(1.0)
    assert leakage_factor(2.0, 1.5) == pytest.approx(1.0)
    assert leakage_factor(4.5, 0.375) < leakage_factor(3.0, 0.375) < leakage_factor(2.0, 0.375) < 1.0
    # the Copeland median machine: about 8 % of the product at PR 3 and 0.375 n*, 14 % at PR 4.5
    assert 0.04 < 1.0 - leakage_factor(3.0, 0.375) < 0.12
    assert 0.08 < 1.0 - leakage_factor(4.5, 0.375) < 0.20


def test_electro_mechanical_level_follows_the_machines_rated_speed() -> None:
    for rated in (35.0, 40.0, 60.0, 80.0):
        eta = correlations.make_eta_em(rated)
        assert eta(3.0, rated) == pytest.approx(correlations.ETA_EM_REF)
        assert eta(3.0, rated * 0.5) < eta(3.0, rated)
        # motor load: lower lift, lower torque, lower motor efficiency
        assert eta(1.5, rated) < eta(3.0, rated) <= eta(5.0, rated) + 1e-9
    assert correlations.eta_em_default(3.0, correlations.RPS_REF) == pytest.approx(correlations.ETA_EM_REF)


def test_isentropic_efficiency_peaks_near_the_built_in_volume_ratio() -> None:
    """g(PR) = A - B PR - C/PR peaks at sqrt(C/B); for the fitted set that is near PR 2.9."""
    eta_isen_default = correlations.eta_isen_default
    grid = [1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0, 8.0]
    values = {pr: eta_isen_default(pr) for pr in grid}
    peak = max(values, key=lambda k: values[k])
    assert 2.0 <= peak <= 4.0, values
    assert values[8.0] < values[peak]
    assert values[1.5] < values[peak]
    # the split reproduces the fitted product at every (PR, n*)
    for rated in (40.0, 50.0, 60.0):
        eta_isen, eta_em = correlations.make_eta_isen(rated), correlations.make_eta_em(rated)
        for pr in grid:
            for n_star in (0.3, 0.5, 1.0, 1.5):
                isen = eta_isen(pr, rated * n_star)
                if isen <= correlations.ETA_ISEN_FLOOR + 1e-12:  # held, not followed: the product is not reproduced
                    continue
                product = correlations.eta_oi_product(pr, n_star)
                assert isen * eta_em(pr, rated * n_star) == pytest.approx(product, rel=1e-9)
    # with rps omitted the rated speed is assumed
    assert eta_isen_default(3.0) == pytest.approx(eta_isen_default(3.0, correlations.RPS_REF))


def test_isentropic_efficiency_carries_the_low_speed_leakage() -> None:
    """All three efficiencies depend on speed (plan v3); the lift x speed term sits in eta_isen."""
    eta_isen = correlations.make_eta_isen(60.0)
    assert eta_isen(4.5, 15.0) < eta_isen(4.5, 30.0) < eta_isen(4.5, 60.0)
    # and the penalty is larger at high lift than at low lift
    low_lift = eta_isen(2.0, 60.0) - eta_isen(2.0, 15.0)
    high_lift = eta_isen(4.5, 60.0) - eta_isen(4.5, 15.0)
    assert high_lift > low_lift > -0.03


def test_correlations_stay_physical_across_the_envelope() -> None:
    for pressure_ratio in PRESSURE_RATIOS:
        assert 0.0 < correlations.eta_isen_default(pressure_ratio) <= 1.0
        for rps in SPEEDS:
            assert 0.0 < correlations.eta_vol_default(pressure_ratio, rps) <= 1.0
            assert 0.0 < correlations.eta_em_default(pressure_ratio, rps) <= 1.0
            assert 0.0 < correlations.eta_isen_default(pressure_ratio, rps) <= 1.0


@pytest.mark.parametrize("pressure_ratio", PRESSURE_RATIOS)
@pytest.mark.parametrize("kappa", [0.1, 0.3, 0.6])
def test_heating_duty_is_monotonic_in_speed_with_the_speed_dependent_isentropic_efficiency(
    pressure_ratio: float, kappa: float
) -> None:
    """The boiler residual is rps * eta_vol * (dh_liq + dh_is / eta_isen); with eta_isen falling at low speed
    it must still rise with speed, or the bracketing search loses its root."""
    rated = 40.0
    eta_vol, eta_isen = correlations.make_eta_vol(rated), correlations.make_eta_isen(rated)
    previous = -math.inf
    for rps in SPEEDS:
        duty = rps * eta_vol(pressure_ratio, rps) * (1.0 + kappa / eta_isen(pressure_ratio, rps))
        assert duty > previous, f"heating duty fell between speeds at rps={rps}"
        previous = duty
