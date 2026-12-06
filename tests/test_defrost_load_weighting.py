"""Load weighting of the frost adjustment (``DefrostModel.load_weighted``).

The EnergyPlus correction is a function of the outdoor temperature and
humidity alone: a unit at a third of its load is corrected like one flat out.
Its coil-temperature correlation, ``0.82 T_out - 8.589``, is that of a unit
running flat out. With ``load_weighted`` the difference between the air and
the coil is taken in proportion to the load ratio, and the correction follows
the frost drive that is left.

* At a load ratio of one the result is EnergyPlus, bit for bit, at every
  outdoor state.
* The load ratio is the frost-free duty over what the correlation's unit
  delivers at that outdoor temperature -- the nameplate times
  ``(0.18 T + 8.589) / (0.18 * 7 + 8.589)`` -- not over the nameplate: the
  correlation's own temperature difference shrinks with the outdoor
  temperature, which is that unit's capacity decline.
* The correction shrinks monotonically and without a step as the load falls,
  and (at 84 % humidity) as the air gets colder at a given load ratio.
* In air too dry to frost even the rated-load coil there is no correction at
  any load (``frost_point_band_K``, the default). Without that band the
  correction inherits the EnergyPlus floor: the fixed multipliers stay at
  every load there.

``ENERGYPLUS`` below is the rated-load form at every load (``load_weighted=False``)
with the default frost-point band; where the air frosts the coil (every state
at the rating humidity down to -20 degC) it is EnergyPlus.
"""

from __future__ import annotations

import math
import warnings

import numpy as np
import pandas as pd
import pytest

from tmhp import AirSourceHeatPumpBoiler
from tmhp.defrost import T_RATING_HEATING_C, DefrostModel, humidity_ratio, saturation_humidity_ratio

pytestmark = pytest.mark.earlier_defaults  # scenarios pinned on the earlier default machine: tests/conftest.py

ENERGYPLUS = DefrostModel(load_weighted=False)
LOAD_WEIGHTED = DefrostModel()  # the default
LOADS = np.round(np.arange(1.0, 0.195, -0.01), 2)


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _cop_factor(frost) -> float:
    return frost.capacity_multiplier / (frost.power_multiplier + frost.defrost_fraction)


def _build(**kwargs) -> AirSourceHeatPumpBoiler:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return AirSourceHeatPumpBoiler(**kwargs)


@pytest.fixture(scope="module")
def boilers() -> dict[str, AirSourceHeatPumpBoiler]:
    return {
        "off": _build(defrost=False),
        "energyplus": _build(defrost=ENERGYPLUS),
        "load": _build(defrost=LOAD_WEIGHTED),
    }


def test_the_option_is_checked():
    assert LOAD_WEIGHTED.load_weighted is True
    assert ENERGYPLUS.load_weighted is False and DefrostModel(load_weighted=True) == LOAD_WEIGHTED
    with pytest.raises(ValueError, match="load_weighted must be True or False"):
        DefrostModel(load_weighted=1)
    with pytest.raises(ValueError, match="load_ratio"):
        LOAD_WEIGHTED.frost_state(0.0, load_ratio=-0.1)
    # Without the option a load ratio is ignored.
    assert ENERGYPLUS.frost_state(-7.0, load_ratio=0.3) == ENERGYPLUS.frost_state(-7.0)


# ---------------------------------------------------------------------------
# at a load ratio of one: EnergyPlus
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("RH", [1.0, 0.84, 0.6, 0.3, 0.05])
def test_rated_load_is_energyplus_bit_for_bit(RH):
    """At every outdoor state -- also where the deposition is on its floor."""
    for T_out in (4.9, 4.0, 3.0, 2.0, 0.0, -2.0, -7.0, -15.0, -25.0, -40.0):
        reference = ENERGYPLUS.frost_state(T_out, RH)
        for state in (
            LOAD_WEIGHTED.frost_state(T_out, RH),
            LOAD_WEIGHTED.frost_state(T_out, RH, load_ratio=1.0),
            LOAD_WEIGHTED.frost_state(T_out, RH, load_ratio=1.7),  # more than the correlation's unit: not extrapolated
        ):
            assert state.active is reference.active
            assert state.capacity_multiplier == reference.capacity_multiplier
            assert state.power_multiplier == reference.power_multiplier
            assert state.defrost_fraction == reference.defrost_fraction


# ---------------------------------------------------------------------------
# the load ratio
# ---------------------------------------------------------------------------


def test_reference_capacity_is_the_capacity_of_the_units_the_correlation_describes():
    """The nameplate at 7 degC, falling with the correlation's own temperature difference."""
    assert T_RATING_HEATING_C == 7.0
    assert DefrostModel.reference_capacity(9000.0, 7.0) == pytest.approx(9000.0, rel=1e-12)
    for T_out, difference in ((2.0, 8.949), (-7.0, 7.329), (-15.0, 5.889)):
        assert 0.18 * T_out + 8.589 == pytest.approx(difference, abs=1e-9)
        assert DefrostModel.reference_capacity(9000.0, T_out) == pytest.approx(9000.0 * difference / 9.849, rel=1e-12)
    # Monotone in the outdoor temperature, and nothing where the correlation puts the coil above the air.
    capacities = [DefrostModel.reference_capacity(1.0, float(T)) for T in range(7, -60, -1)]
    assert all(b <= a for a, b in zip(capacities, capacities[1:], strict=False))
    assert DefrostModel.reference_capacity(1.0, -50.0) == 0.0 and DefrostModel.load_ratio(0.2, 1.0, -50.0) == 1.0


def test_load_ratio_does_not_read_a_cold_units_capacity_as_part_load():
    """0.6 of the nameplate at -15 degC is what the correlation's unit has there: a ratio of one."""
    assert DefrostModel.load_ratio(0.598 * 9000.0, 9000.0, -15.0) == pytest.approx(1.0, abs=1e-3)
    assert DefrostModel.load_ratio(0.6 * 9000.0, 9000.0, -15.0) == 1.0
    assert DefrostModel.load_ratio(0.6 * 9000.0, 9000.0, 2.0) == pytest.approx(0.6 * 9.849 / 8.949, rel=1e-12)
    # In other words: the coil sits (duty / nameplate) x 9.849 K below the air, at most the correlation's difference.
    for T_out, share in ((2.0, 0.5), (-7.0, 0.5), (-15.0, 0.4)):
        ratio = DefrostModel.load_ratio(share * 9000.0, 9000.0, T_out)
        coil = LOAD_WEIGHTED.frost_state(T_out, load_ratio=ratio).T_coil_C
        assert T_out - coil == pytest.approx(share * 9.849, rel=1e-12)
    cold_full = LOAD_WEIGHTED.frost_state_at_duty(-15.0, None, 0.6 * 9000.0, 9000.0)
    assert cold_full.load_ratio == 1.0
    assert cold_full.capacity_multiplier == ENERGYPLUS.frost_state(-15.0).capacity_multiplier


@pytest.mark.parametrize(
    ("T_out", "duty"), [(2.0, 3242.0), (-7.0, 3600.0), (2.0, 9000.0), (-15.0, 500.0), (0.0, 1800.0)]
)
def test_load_ratio_and_correction_are_solved_together(T_out, duty):
    """``frost_state_at_duty``: the ratio is that of the frost-free duty the request needs."""
    rated = 9000.0
    frost = LOAD_WEIGHTED.frost_state_at_duty(T_out, None, duty, rated)
    gross = LOAD_WEIGHTED.gross_duty(frost, duty, LOAD_WEIGHTED.defrost_load(frost, T_out, rated))
    assert frost.load_ratio == pytest.approx(DefrostModel.load_ratio(gross, rated, T_out), abs=1e-9)
    assert DefrostModel.load_ratio(duty, rated, T_out) - 1e-12 <= frost.load_ratio <= 1.0
    assert ENERGYPLUS.frost_state_at_duty(T_out, None, duty, rated) == ENERGYPLUS.frost_state(T_out)


# ---------------------------------------------------------------------------
# the correction below the rated load
# ---------------------------------------------------------------------------


def test_fixed_loss_and_defrost_time_follow_the_frost_drive():
    """-7 degC, 84 %, half the load: the rated-load deposition times the drive that is left."""
    T_out, ratio = -7.0, 0.5
    rated, part = LOAD_WEIGHTED.frost_state(T_out), LOAD_WEIGHTED.frost_state(T_out, load_ratio=ratio)
    assert part.T_coil_C == pytest.approx(T_out - ratio * (0.18 * T_out + 8.589), rel=1e-12)
    w_out = humidity_ratio(T_out, 0.84)
    drive = (w_out - saturation_humidity_ratio(part.T_coil_C)) / (w_out - saturation_humidity_ratio(rated.T_coil_C))
    assert 0.3 < drive < 0.5  # half the temperature difference, less than half the drive
    assert part.frost_drive_ratio == pytest.approx(drive, rel=1e-12) and rated.frost_drive_ratio == 1.0
    assert part.humidity_ratio_difference == pytest.approx(drive * rated.humidity_ratio_difference, rel=1e-12)
    t_frac = 1.0 / (1.0 + 0.01446 / part.humidity_ratio_difference)
    assert part.defrost_fraction == pytest.approx(t_frac, rel=1e-12)
    assert part.capacity_multiplier == pytest.approx((1.0 - drive * 0.125) * (1.0 - t_frac), rel=1e-12)
    assert part.power_multiplier == pytest.approx((1.0 - drive * (1.0 - 0.954)) * (1.0 - t_frac), rel=1e-12)


@pytest.mark.parametrize("RH", [0.84, 0.6])
@pytest.mark.parametrize("T_out", [4.0, 2.0, -2.0, -7.0, -15.0])
def test_correction_shrinks_continuously_with_the_load(RH, T_out):
    """From the rated load down: monotone, no step -- also where the coil passes 0 degC in humid air (4 degC)."""
    states = [LOAD_WEIGHTED.frost_state(T_out, RH, load_ratio=float(r)) for r in LOADS]
    capacity = [s.capacity_multiplier for s in states]
    factor = [_cop_factor(s) for s in states]
    fraction = [s.defrost_fraction for s in states]
    assert all(b >= a - 1e-12 for a, b in zip(capacity, capacity[1:], strict=False))
    assert all(b >= a - 1e-12 for a, b in zip(factor, factor[1:], strict=False))
    assert all(b <= a + 1e-12 for a, b in zip(fraction, fraction[1:], strict=False))
    # One hundredth of the load never moves the COP multiplier by more than 1.5 %.
    assert max(b - a for a, b in zip(factor, factor[1:], strict=False)) < 0.015
    # At a fifth of the load the coil is within 2 K of the air: (almost) nothing is left.
    assert capacity[-1] > 0.995 and fraction[-1] < 1e-3


@pytest.mark.parametrize("ratio", [1.0, 0.75, 0.5])
def test_correction_is_continuous_and_monotone_in_the_outdoor_temperature_at_rating_humidity(ratio):
    """84 % humidity, a given load ratio: from 2 degC down to -25 degC colder air only takes less, and nothing steps.

    (Further down the EnergyPlus floor comes into view, see
    ``test_dry_cold_air_keeps_the_energyplus_fixed_loss_at_every_load``: at
    84 % it is reached at -39 degC, and a half-loaded coil starts to lose its
    advantage over the rated one from about -29 degC.)
    """
    temperatures = np.round(np.arange(5.5, -25.01, -0.1), 1)
    factor = [_cop_factor(LOAD_WEIGHTED.frost_state(float(T), 0.84, load_ratio=ratio)) for T in temperatures]
    assert max(abs(b - a) for a, b in zip(factor, factor[1:], strict=False)) < 0.01  # per 0.1 K (the 5 -> 2 degC onset)
    cold = [f for T, f in zip(temperatures, factor, strict=True) if T <= 2.0]
    assert all(b >= a - 1e-12 for a, b in zip(cold, cold[1:], strict=False))
    assert min(factor) == pytest.approx(_cop_factor(LOAD_WEIGHTED.frost_state(2.0, 0.84, load_ratio=ratio)), rel=1e-12)


def test_lightly_loaded_coil_does_not_frost_at_rating_humidity():
    """At 30 % of the load the coil is within 3 K of the air: under 2 % from +5 to -20 degC."""
    for T_out in np.arange(5.0, -20.01, -0.5):
        state = LOAD_WEIGHTED.frost_state(float(T_out), 0.84, load_ratio=0.3)
        assert _cop_factor(state) > 0.98, T_out
        assert state.defrost_fraction < 0.012


def test_correction_is_continuous_in_the_outdoor_temperature_at_a_given_duty():
    """A duty of half the nameplate from +5.5 to -30 degC at 84 %: no step where the load ratio reaches one."""
    rated, duty = 9000.0, 4500.0
    temperatures = np.round(np.arange(5.5, -30.01, -0.1), 1)
    states = [LOAD_WEIGHTED.frost_state_at_duty(float(T), 0.84, duty, rated) for T in temperatures]
    factor = [_cop_factor(s) for s in states]
    assert max(abs(b - a) for a, b in zip(factor, factor[1:], strict=False)) < 0.01
    # The same duty loads the coil of a colder unit more: at -25 degC it is the correlation's own state.
    assert states[0].load_ratio < states[-1].load_ratio == 1.0
    assert _cop_factor(states[-1]) == pytest.approx(_cop_factor(ENERGYPLUS.frost_state(-30.0, 0.84)), rel=1e-12)


def test_air_too_dry_to_frost_the_rated_load_coil_is_not_corrected_at_any_load():
    """Below about -18.38 degC at 60 % humidity the air cannot deposit even on the rated-load coil.

    The fixed losses follow the frost drive of the rated-load coil
    (``frost_point_band_K``), so there is no correction there at any load, and
    a half-loaded coil approaches that state without giving anything back: its
    COP multiplier does not fall as the air gets colder and drier.
    """
    RH = 0.6
    for model in (ENERGYPLUS, LOAD_WEIGHTED):
        for ratio in (1.0, 0.6, 0.2):
            state = model.frost_state(-19.0, RH, load_ratio=ratio)
            assert not state.active and state.capacity_multiplier == 1.0 and state.power_multiplier == 1.0
    temperatures = np.round(np.arange(-10.0, -30.001, -0.01), 2)
    rated = [_cop_factor(LOAD_WEIGHTED.frost_state(float(T), RH)) for T in temperatures]
    assert rated[0] == pytest.approx(0.962, abs=2e-3) and rated[-1] == 1.0
    assert all(b >= a for a, b in zip(rated, rated[1:], strict=False))  # colder, drier: less correction
    assert max(b - a for a, b in zip(rated, rated[1:], strict=False)) < 0.002  # no step
    # A half-loaded coil is above the frost point of this air throughout: no frost, no correction.
    for T in temperatures[::25]:
        half = LOAD_WEIGHTED.frost_state(float(T), RH, load_ratio=0.5)
        assert not half.active and _cop_factor(half) == 1.0 and half.defrost_fraction == 0.0
    # At the rating humidity the same end is reached at -39 degC, from the full correction at -20 degC.
    assert LOAD_WEIGHTED.frost_state(-20.0, 0.84).frost_onset == 1.0
    assert 0.0 < LOAD_WEIGHTED.frost_state(-30.0, 0.84).frost_onset < 1.0
    assert not LOAD_WEIGHTED.frost_state(-39.5, 0.84).active


def test_a_part_loaded_coil_the_air_cannot_frost_is_not_corrected():
    """The drive of the load term ends at zero: no defrost time on a coil above the frost point of the air.

    With the EnergyPlus floor on that drive (1e-6 kg/kg) such a coil kept a defrost
    time of 0.007 % and a share of the fixed losses that grew as the air got drier
    and colder -- at -5 degC and a quarter load, more loss at 70 % humidity than at 84 %.
    """
    for RH in (0.55, 0.7, 0.84):
        state = LOAD_WEIGHTED.frost_state(-5.0, RH, load_ratio=0.25)
        assert state.T_coil_C == pytest.approx(-5.0 - 0.25 * (0.18 * -5.0 + 8.589), rel=1e-12)
        assert humidity_ratio(-5.0, RH) < saturation_humidity_ratio(state.T_coil_C)  # no drive on this coil
        assert not state.active and state.defrost_fraction == 0.0 and state.capacity_multiplier == 1.0
        # The state says why: no drive on this coil (0, not the rated-load 1), at the load it was asked for,
        # with the onset share of the rated-load coil, which this air does frost.
        rated = LOAD_WEIGHTED.frost_state(-5.0, RH)
        assert rated.active and rated.frost_drive_ratio == 1.0
        assert state.frost_drive_ratio == 0.0 and state.load_ratio == 0.25
        assert state.frost_onset == rated.frost_onset > 0.0 and state.frost_share == 0.0
    floor = DefrostModel(frost_point_band_K=None)
    assert floor.frost_state(-5.0, 0.7, load_ratio=0.25).defrost_fraction == pytest.approx(6.915e-5, rel=1e-3)
    assert (
        floor.frost_state(-5.0, 0.7, load_ratio=0.25).capacity_multiplier
        < floor.frost_state(-5.0, 0.84, load_ratio=0.25).capacity_multiplier
    )
    # More humid air never means less correction, at any load ...
    for ratio in (1.0, 0.75, 0.5, 0.25):
        for T_out in (2.0, -5.0, -15.0, -30.0):
            factor = [
                _cop_factor(LOAD_WEIGHTED.frost_state(T_out, float(RH), load_ratio=ratio))
                for RH in np.round(np.arange(0.0, 1.0001, 0.01), 2)
            ]
            assert all(b <= a + 1e-15 for a, b in zip(factor, factor[1:], strict=False))
    # ... and a quarter-loaded coil at the rating humidity is not corrected more as the air gets colder.
    cold = [_cop_factor(LOAD_WEIGHTED.frost_state(float(T), 0.84, load_ratio=0.25)) for T in range(-20, -46, -1)]
    assert all(b >= a - 1e-15 for a, b in zip(cold, cold[1:], strict=False)) and cold[-1] == 1.0


def test_a_request_whose_own_load_leaves_the_coil_without_frost_runs_there():
    """The load a request resolves to: its own, when the coil there carries no frost.

    Where the rated-load state cannot deliver the request either (its net heat is
    below it), that state used to be returned first, and a request a hundredth of
    a watt larger stepped from a frost-free coil to the rated-load one.
    """
    # A total pressure of 700 Pa, where the rated-load state delivers 18.05 W net of a 10 kW unit.
    low, high = (LOAD_WEIGHTED.frost_state_at_duty(-12.0, 0.7, Q, 10000.0, P_Pa=700.0) for Q in (18.05, 18.06))
    assert not low.active and not high.active
    assert high.load_ratio == pytest.approx(low.load_ratio * 18.06 / 18.05, rel=1e-9)
    # A band of zero at one atmosphere, air that barely frosts the rated-load coil.
    for band_K in (0.0, 1e-12, 3.0):
        model = DefrostModel(frost_point_band_K=band_K)
        a, b = (model.frost_state_at_duty(-5.0, 0.5083, Q, 10000.0) for Q in (6831.020114, 6831.022114))
        assert not a.active and not b.active and b.load_ratio == pytest.approx(a.load_ratio, rel=1e-6)
    # A request above what the frosted rated-load unit delivers is still answered with the rated-load state.
    full = LOAD_WEIGHTED.frost_state_at_duty(-7.0, None, 9000.0, 9000.0)
    assert full.active and full.load_ratio == 1.0


def test_the_load_term_needs_no_saturation_the_humid_air_properties_cannot_give():
    """At 620 Pa saturated air at 0 degC is outside the range of the properties; the air state is not."""
    for model in (LOAD_WEIGHTED, DefrostModel(frost_point_band_K=None)):
        state = model.frost_state_at_duty(0.0, 0.49, 3121.0, 10000.0, P_Pa=620.0)
        assert 0.0 < state.capacity_multiplier <= 1.0 and 0.0 < state.load_ratio <= 1.0
        part = model.frost_state(0.0, 0.49, P_Pa=620.0, load_ratio=0.4)
        assert 0.0 < part.capacity_multiplier <= 1.0


def test_without_the_frost_point_band_dry_cold_air_keeps_the_energyplus_fixed_loss_at_every_load():
    """``frost_point_band_K=None``: what the correction inherits from EnergyPlus.

    EnergyPlus applies its fixed multipliers where the air cannot deposit even
    on the rated-load coil (the deposition sits on its floor of 1e-6): a loss
    that is not tied to a deposition, so there is none for the load to scale,
    and it stays at every load. Just above that limit a half-loaded coil has
    no frost and no correction. The COP multiplier at half load therefore
    *falls* from 0.997 at -15 degC to 0.917 at -18.3 degC and below -- more
    correction in drier, colder air.
    """
    energyplus = DefrostModel(load_weighted=False, frost_point_band_K=None)
    load_weighted = DefrostModel(frost_point_band_K=None)
    RH = 0.6
    reference = energyplus.frost_state(-19.0, RH)
    assert reference.humidity_ratio_difference == 1e-6
    assert reference.capacity_multiplier == pytest.approx(0.875, abs=1e-3)
    for ratio in (1.0, 0.6, 0.2):
        assert (
            load_weighted.frost_state(-19.0, RH, load_ratio=ratio).capacity_multiplier == reference.capacity_multiplier
        )
    above = _cop_factor(load_weighted.frost_state(-15.0, RH, load_ratio=0.5))
    below = _cop_factor(load_weighted.frost_state(-18.5, RH, load_ratio=0.5))
    assert above == pytest.approx(0.997, abs=1e-3)
    assert below == pytest.approx(_cop_factor(energyplus.frost_state(-18.5, RH)), rel=1e-12)
    assert below == pytest.approx(0.917, abs=1e-3)
    # Steep, not a jump: continuous across the limit.
    temperatures = np.round(np.arange(-15.0, -19.001, -0.01), 2)
    factor = [_cop_factor(load_weighted.frost_state(float(T), RH, load_ratio=0.5)) for T in temperatures]
    assert max(abs(b - a) for a, b in zip(factor, factor[1:], strict=False)) < 0.02
    # At the rating humidity the floor is reached at -39 degC, and the half-loaded coil gives its
    # advantage back gradually from about -29 degC: 0.997 at -30 degC, the rated value at -39.5 degC.
    assert energyplus.frost_state(-38.0, 0.84).humidity_ratio_difference > 1e-6
    assert energyplus.frost_state(-39.5, 0.84).humidity_ratio_difference == 1e-6
    assert _cop_factor(load_weighted.frost_state(-30.0, 0.84, load_ratio=0.5)) == pytest.approx(0.997, abs=1e-3)
    assert _cop_factor(load_weighted.frost_state(-39.5, 0.84, load_ratio=0.5)) == pytest.approx(
        _cop_factor(energyplus.frost_state(-39.5, 0.84)), rel=1e-12
    )


# ---------------------------------------------------------------------------
# through the boiler
# ---------------------------------------------------------------------------


def test_boiler_at_the_reference_capacity_and_in_a_dynamic_run_is_energyplus(boilers):
    load, default = boilers["load"], boilers["energyplus"]
    # (At A-15/W55 the pressure-ratio ceiling, 8.0 kW, is below the 9.0 kW of the correlation's unit there: the
    # row runs at a part load, ``test_ashpb_defrost.test_envelope_ceiling_under_frost_reports_the_mean_it_delivers``.)
    for T_tank_w, T0 in ((35.0, 2.0), (45.0, -7.0), (50.0, -15.0)):
        a = load.analyze_steady(T_tank_w=T_tank_w, T0=T0, Q_ref_tank=15000.0)
        b = default.analyze_steady(T_tank_w=T_tank_w, T0=T0, Q_ref_tank=15000.0)
        assert all(a[k] == b[k] or (a[k] != a[k] and b[k] != b[k]) for k in b), (T_tank_w, T0)
    # 0.6 of the nameplate at -15 degC: the capacity the correlation's unit has there, not a part load.
    point = {"T_tank_w": 45.0, "T0": -15.0, "Q_ref_tank": 0.6 * 15000.0}
    assert load.analyze_steady(**point)["cop_sys [-]"] == default.analyze_steady(**point)["cop_sys [-]"]
    # The thermostat asks for the nameplate: every step of a dynamic run is at a load ratio of one.
    n = 12
    schedule = {
        "simulation_period_sec": n * 600,
        "dt_s": 600,
        "T_tank_w_init_C": 55.0,
        "dhw_usage_schedule": np.zeros(n),
        "T0_schedule": np.linspace(-6.0, 4.0, n),
    }
    pd.testing.assert_frame_equal(
        load.analyze_dynamic(**schedule), default.analyze_dynamic(**schedule), check_exact=True
    )


def test_boiler_part_load_frosts_less(boilers):
    """EN 14825 point B for a 15 kW unit sized at 0.667: +2 degC, 54 % of the design load."""
    point = {"T_tank_w": 27.5, "T0": 2.0, "Q_ref_tank": 0.54 * 0.667 * 15000.0}
    full_load_form = boilers["energyplus"].analyze_steady(**point)
    weighted = boilers["load"].analyze_steady(**point)
    frost_free = boilers["off"].analyze_steady(**point)
    for result in (full_load_form, weighted):
        assert result["failure_reason"] == "none"
        assert result["Q_ref_tank [W]"] == pytest.approx(point["Q_ref_tank"], rel=1e-9)
    assert weighted["defrost_fraction [-]"] < 0.5 * full_load_form["defrost_fraction [-]"]
    assert full_load_form["cop_sys [-]"] < weighted["cop_sys [-]"] < frost_free["cop_sys [-]"]
    # The load ratio is that of the frost-free duty the row was solved at.
    ratio = DefrostModel.load_ratio(weighted["Q_ref_tank_frost_free [W]"], 15000.0, 2.0)
    assert 0.35 < ratio < 0.5
    assert weighted["frost_capacity_factor [-]"] == pytest.approx(
        LOAD_WEIGHTED.frost_state(2.0, load_ratio=ratio).capacity_multiplier, rel=1e-9
    )


@pytest.mark.parametrize("T0", [2.0, -7.0])
def test_small_request_is_weighed_at_the_machine_on_the_speed_floor(T0):
    """A request too small to frost by its own load ratio is weighed at the machine at ``Q_min`` that does.

    With a high speed floor the unit runs at 36-47 % of its nameplate at the
    least. A request of 10 % is below that: the unit is off (tmhp.min_capacity),
    and the bottom of the range it reports is the mean the floor machine
    delivers under the frost of its own load, not the frost-free duty.
    """
    boiler = _build(defrost=LOAD_WEIGHTED, rps_min=45.0)
    frost_free = _build(defrost=False, rps_min=45.0)
    request = 1500.0
    alone = LOAD_WEIGHTED.frost_state_at_duty(T0, None, request, boiler.hp_capacity)
    assert (
        alone.capacity_multiplier > 0.999 and alone.defrost_fraction < 1e-4
    )  # by its own ratio: (as good as) no frost
    result = boiler.analyze_steady(T_tank_w=35.0, T0=T0, Q_ref_tank=request)
    reference = frost_free.analyze_steady(T_tank_w=35.0, T0=T0, Q_ref_tank=request)
    assert result["failure_reason"] == reference["failure_reason"] == "compressor_min_speed"
    assert result["Q_ref_tank [W]"] == 0.0 and result["Q_request [W]"] == request
    q_floor = reference["Q_min [W]"]  # the frost-free floor machine
    assert q_floor > 2.0 * request
    running = LOAD_WEIGHTED.frost_state(T0, load_ratio=DefrostModel.load_ratio(q_floor, boiler.hp_capacity, T0))
    assert running.active
    mean = running.capacity_multiplier * q_floor - DefrostModel.defrost_load(running, T0, boiler.hp_capacity)
    assert result["Q_min [W]"] == pytest.approx(mean, rel=1e-6) and result["Q_min [W]"] < q_floor
    # A request at that mean runs, frosted.
    floor = boiler.analyze_steady(T_tank_w=35.0, T0=T0, Q_ref_tank=1.001 * result["Q_min [W]"])
    assert floor["failure_reason"] == "none" and floor["defrost_fraction [-]"] > 0.0
    # Met to the floor's search tolerance (tmhp._opt_utils.FLOOR_MATCH_RTOL).
    assert floor["Q_ref_tank [W]"] == pytest.approx(1.001 * result["Q_min [W]"], rel=2e-4)
    # Where the floor machine does not frost either, the bottom of the range is the frost-free one.
    warm = boiler.analyze_steady(T_tank_w=35.0, T0=5.5, Q_ref_tank=300.0)
    assert warm["capacity_clamped"] == "min" and warm["failure_reason"] == "compressor_min_speed"
    assert warm["defrost_fraction [-]"] == 0.0 and warm["frost_capacity_factor [-]"] == 1.0
    assert warm["Q_min [W]"] == frost_free.analyze_steady(T_tank_w=35.0, T0=5.5, Q_ref_tank=300.0)["Q_min [W]"]


def test_off_is_the_frost_free_boiler(boilers):
    result = boilers["off"].analyze_steady(T_tank_w=45.0, T0=-7.0, Q_ref_tank=8000.0)
    # the frost-free solve (2.697665898531736 on the #222 maps; the default maps since #274)
    assert result["cop_sys [-]"] == pytest.approx(2.6973203836516557, rel=1e-6)
    assert result["defrost_fraction [-]"] == 0.0 and math.isnan(result["RH_out [-]"])


# ---------------------------------------------------------------------------
# through the air-to-air model
# ---------------------------------------------------------------------------

#: ``AirSourceHeatPump()`` (EnergyPlus form, no load weighting) heating a 20 degC room, as on main 91f3fe5
#: before the load weighting was wired in, recorded again on the compressor maps of 2026-11-21 (#222) and
#: on the default maps when the marker stopped holding those (#274; cop_sys moved by +0.02 to +0.12 %):
#: (T0, share of the nameplate) -> (cop_sys, E_tot, defrost fraction).
ASHP_ENERGYPLUS = {
    (2.0, 1.0): (2.9585023809499793, 1267.1364248762102, 0.0982587345902903),
    (2.0, 0.5): (3.633067666759939, 555.1093116372541, 0.0982587345902903),
    (-7.0, 0.5): (3.1190156248916043, 646.9065640670226, 0.04429631693979424),
    (-15.0, 1.0): (2.316788163574713, 1573.5390388721937, 0.01847577393553895),
}


@pytest.fixture(scope="module")
def heat_pumps():
    from tmhp import AirSourceHeatPump

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return {
            "off": AirSourceHeatPump(defrost=False),
            "energyplus": AirSourceHeatPump(defrost=ENERGYPLUS),
            "load": AirSourceHeatPump(defrost=LOAD_WEIGHTED),
        }


def _heat(model, T0: float, share: float) -> dict:
    return model.analyze_steady(Q_r_iu=-share * model.hp_capacity, T0=T0, T_a_room=20.0, verbose=False)


@pytest.mark.parametrize("point", list(ASHP_ENERGYPLUS))
def test_air_to_air_without_load_weighting_is_what_it_was(heat_pumps, point):
    result = _heat(heat_pumps["energyplus"], *point)
    for key, expected in zip(("cop_sys [-]", "E_tot [W]", "defrost_fraction [-]"), ASHP_ENERGYPLUS[point], strict=True):
        assert result[key] == pytest.approx(expected, rel=1e-6), key


def test_air_to_air_at_the_reference_capacity_is_energyplus(heat_pumps):
    """The nameplate at -7 and -15 degC is more than the correlation's unit has there: a load ratio of one."""
    for T0 in (-7.0, -15.0):
        a, b = _heat(heat_pumps["load"], T0, 1.0), _heat(heat_pumps["energyplus"], T0, 1.0)
        assert all(a[k] == b[k] or (a[k] != a[k] and b[k] != b[k]) for k in b), T0
        # ... and so is 0.6 of it at -15 degC, the capacity of the correlation's unit.
    a, b = _heat(heat_pumps["load"], -15.0, 0.6), _heat(heat_pumps["energyplus"], -15.0, 0.6)
    assert a["cop_sys [-]"] == b["cop_sys [-]"]
    # The capacity ceiling is the rated-load state under either model.
    for T0 in (2.0, -15.0):
        assert heat_pumps["load"].max_capacity(T0, mode="heating", T_a_room=20.0) == heat_pumps[
            "energyplus"
        ].max_capacity(T0, mode="heating", T_a_room=20.0)


def test_air_to_air_part_load_frosts_less(heat_pumps):
    weighted, full_load_form, frost_free = (_heat(heat_pumps[k], 2.0, 0.5) for k in ("load", "energyplus", "off"))
    assert abs(weighted["Q_ref_iu [W]"]) == pytest.approx(2000.0, rel=1e-9)
    assert weighted["defrost_fraction [-]"] < 0.6 * full_load_form["defrost_fraction [-]"]
    assert full_load_form["cop_sys [-]"] < weighted["cop_sys [-]"] < frost_free["cop_sys [-]"]
    ratio = DefrostModel.load_ratio(weighted["Q_ref_iu_frost_free [W]"], 4000.0, 2.0)
    assert weighted["frost_capacity_factor [-]"] == pytest.approx(
        LOAD_WEIGHTED.frost_state(2.0, load_ratio=ratio).capacity_multiplier, rel=1e-9
    )
    # Cooling is not touched.
    cooling = [m.analyze_steady(Q_r_iu=3000.0, T0=35.0, T_a_room=27.0, verbose=False) for m in heat_pumps.values()]
    assert cooling[0]["failure_reason"] == "none"
    assert cooling[0]["cop_sys [-]"] == cooling[1]["cop_sys [-]"] == cooling[2]["cop_sys [-]"]


def test_air_to_air_small_request_is_weighed_at_the_machine_on_the_speed_floor(heat_pumps):
    """2 % of the nameplate at 0 degC: below the bottom of the range, which is the floor machine's frosted mean."""
    weighted, frost_free = _heat(heat_pumps["load"], 0.0, 0.02), _heat(heat_pumps["off"], 0.0, 0.02)
    assert weighted["failure_reason"] == frost_free["failure_reason"] == "compressor_min_speed"
    assert weighted["Q_ref_iu [W]"] == 0.0 and weighted["Q_unmet [W]"] == pytest.approx(80.0, rel=1e-12)
    alone = LOAD_WEIGHTED.frost_state_at_duty(0.0, None, 80.0, 4000.0)
    assert alone.capacity_multiplier > 0.999  # by its own ratio: (as good as) no frost
    q_floor = frost_free["Q_min [W]"]
    running = LOAD_WEIGHTED.frost_state(0.0, load_ratio=DefrostModel.load_ratio(q_floor, 4000.0, 0.0))
    assert running.defrost_fraction > 0.01
    # (The floor machine of the frost solve and of the frost-free one are found by separate searches.)
    mean = running.capacity_multiplier * q_floor - DefrostModel.defrost_load(running, 0.0, 4000.0)
    assert weighted["Q_min [W]"] == pytest.approx(mean, rel=2e-3) and weighted["Q_min [W]"] < q_floor
    floor = heat_pumps["load"].analyze_steady(
        Q_r_iu=-1.001 * weighted["Q_min [W]"], T0=0.0, T_a_room=20.0, verbose=False
    )
    assert floor["failure_reason"] == "none" and floor["defrost_fraction [-]"] > 0.01


def test_load_weighting_is_the_only_option():
    """One switch for the load: on (the default) or the rated-load form. No other form of it is offered.

    ``frost_point_band_K`` is not a form of the load term: it is where the
    fixed losses end in air too dry to frost the coil (``tests/test_defrost.py``).
    """
    import dataclasses

    assert [f.name for f in dataclasses.fields(DefrostModel)] == [
        "T_out_max",
        "RH_out",
        "transition_K",
        "load_weighted",
        "frost_point_band_K",
    ]
    with pytest.raises(TypeError):
        DefrostModel(frost_loss="moisture")
