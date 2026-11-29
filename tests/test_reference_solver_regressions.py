"""Invalid numerical trials must not hide valid states or certify false closure."""

import math
import pickle
import re
import warnings
from decimal import Decimal
from types import SimpleNamespace

import pytest
from validation.coefficients.recorded_maps import recorded_efficiencies

from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler, GroundSourceHeatPumpBoiler, WaterSourceHeatPumpBoiler
from tmhp.air_source_heat_pump import OBJ_INFEASIBLE
from tmhp.compressor_envelope import RATED_SPEED_SEARCH_MAX
from tmhp.reference_state import (
    ReferenceStateError,
    _bound_between,
    _evaluable_bracket,
    _exact_watts,
    _OneSignedBalance,
    _root_in_bracket,
)


def test_disconnected_valid_energy_balances_do_not_share_a_bracket():
    def residual(value):
        if 0.4 <= value <= 0.6:
            raise ValueError("Unavailable thermodynamic state")
        return value - (0.2 if value < 0.4 else 0.8)

    bracket = _evaluable_bracket(residual, 0, 1, endpoints_first=True)
    solved = _root_in_bracket(residual, bracket, 1)
    assert solved == pytest.approx(0.2)
    assert residual(solved) == pytest.approx(0, abs=1e-12)


@pytest.mark.parametrize("unavailable", [math.nan, math.inf, -math.inf])
def test_nonfinite_residuals_cannot_certify_a_reference_balance(unavailable):
    with pytest.raises(ReferenceStateError, match="could not bracket a finite"):
        _evaluable_bracket(lambda _: unavailable, 15, 150, endpoints_first=True)


@pytest.mark.parametrize("sign", [1.0, -1.0])
def test_one_signed_finite_balance_is_told_apart_from_an_unevaluable_one(sign):
    with pytest.raises(_OneSignedBalance) as excinfo:
        _evaluable_bracket(lambda x: sign * (1.0 + x), 15, 150)
    assert excinfo.value.sign == sign
    revived = pickle.loads(pickle.dumps(excinfo.value))
    assert (type(revived), str(revived), revived.sign) == (type(excinfo.value), str(excinfo.value), sign)
    # Its message is the generic one: other callers (cooling, source boilers) report as before.
    assert str(excinfo.value) == (
        "reference_capacity_inconsistent: could not bracket a finite energy balance in the reference interval "
        "[15, 150] (None)"
    )


@pytest.mark.parametrize(
    ("duty", "capacity", "above", "expected"),
    [
        (1173.4, 15000.0, False, "1174"),
        # The exact float of 14999.6 is a hair above it, so the true upper bound is 14999.7.
        (14999.6, 15000.0, False, "14999.7"),
        (14999.99999, 15000.0, False, "14999.999991"),
        (15000.04, 15000.0, True, "15000.04"),
        (20602.3, 15000.0, True, "20602"),
        # A fractional rating: neither side may read past it once printed.
        (1234567.5, 1234567.8, False, "1234567.5"),
        (1234567.85, 1234567.8, True, "1234567.85"),
        (15000.35, 15000.4, False, "15000.36"),
    ],
)
def test_reported_duty_bound_stays_on_its_side_of_the_rated_capacity(duty, capacity, above, expected):
    assert _bound_between(duty, _exact_watts(capacity), above=above) == expected


def test_an_integer_capacity_is_printed_too():
    """``hp_capacity=8000`` is an int; ``int.is_integer`` exists only from Python 3.12."""
    assert _exact_watts(8000) == "8000"
    assert _bound_between(7999, "8000", above=False) == "7999"


@pytest.mark.parametrize(
    ("duty", "capacity"),
    [
        # Floats next to each other, large, tiny and exponent-form ratings (Codex review, #249).
        (1000.125, 1000.1250000000001),
        (1000.1249999999995, 1000.1249999999994),
        (1000.1250000000005, 1000.1250000000006),
        (1.0000000000000002e20, 1e20),
        (1.1e-14, 2e-14),
        (2e30, 1e30),
        (1e15 + 0.5, 1e15),
        (0.0, 5e-324),
    ],
)
def test_reported_duty_bound_is_true_and_reads_on_its_side_for_any_floats(duty, capacity):
    above = duty > capacity
    printed = _exact_watts(capacity)
    assert float(printed) == capacity
    text = _bound_between(duty, printed, above=above)
    bound, exact = Decimal(text), Decimal(duty)
    if above:
        assert exact >= bound > Decimal(printed)
    else:
        assert exact <= bound < Decimal(printed)


def test_rated_capacity_outside_the_speed_range_is_named_as_such():
    """Issue #249: finite balances of one sign over the speed range are not a failed bracket.

    A displacement too small for the capacity: the condenser falls short at every
    sampled speed. (Too large, the library maps fail the evaporator balance first
    at every speed, which stays the generic message.)
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with pytest.raises(ReferenceStateError) as excinfo:
            AirSourceHeatPumpBoiler(V_cmp_ref=2e-6)
    message = str(excinfo.value)
    assert re.match(
        r"reference_capacity_inconsistent: hp_capacity=15000 W at EN 14511-2:2022 A7/W55 .* was not reached at any of "
        r"the \d+ speeds sampled inside rps_min=15 \.\. rps_max=150: the condenser delivers less than that "
        r"\(at most \d+ W\) at each \(V_cmp_ref=2e-06 m3/rev\); supply V_cmp_ref or rps_rated consistent with the machine$",
        message,
    ), message
    assert "could not bracket" not in message


def test_default_raw_fit_reference_closes_despite_decreasing_low_speed_condenser_duty():
    # The former capacity-independent heat exchangers (500 W/K, 24 L/min) put
    # this rating point at PR 7.40; they are spelled out now that the defaults
    # scale with capacity. It condenses at 71 °C, above the R32 condensing
    # limit, which is therefore off for this solver regression.
    # The raw fit is the BITZER quadratic map (a recorded release), the default compressor efficiency
    # when the regression was found (now the rotary-compressor model, whose
    # condenser duty rises with the speed), so it is given here together with
    # the machine of then: 42 cm3/rev per 9 kW and a tank coil without
    # circulating water.
    hp = GroundSourceHeatPumpBoiler(
        ref="R32",
        R_b=0.2,
        t_max_s=3600,
        UA_tank_hx=500.0,
        m_dot_w_rated=0.0,
        UA_ground=500.0,
        ground_flow_ref_lpm=24.0,
        T_cond_max=None,
        V_cmp_ref=8000.0 * 42e-6 / 9000.0,
        **recorded_efficiencies("BITZER-three-C3-absolute-N-2026-10-06", 50.0),
    )
    state = hp.reference_state
    assert state is not None
    # This reference is independently obtained from the coupled mass-flow and
    # both-HX equations, rather than the former synthetic extrapolation.
    # 20.884 rev/s before the validity-domain guard (issue #96): the rated point
    # (PR 7.40, ~21-25 rev/s) lies outside the fitting box on both axes, where
    # the raw quadratic was followed; the guarded fit gives eta_is 0.229 there.
    # 25.485 rev/s while the rating point's source side was solved as water: the
    # loop is the default 25 % ethylene glycol, whose 24 L/min carry 8 % less
    # heat per kelvin, so the evaporator needs a larger approach (#96).
    assert state.rps_rated == pytest.approx(25.55024770904721, rel=1e-9)
    expected_evap = state.condition.source.conductance * (state.condition.source.T_in_C - state.T_evap_sat_C)
    assert state.Q_cond == pytest.approx(8000, rel=1e-9)
    assert state.Q_evap == pytest.approx(expected_evap, rel=1e-9)
    # The rated speed is searched up to RATED_SPEED_SEARCH_MAX (150 rev/s); the
    # raw fit is negative there and the guard keeps it positive.
    top = RATED_SPEED_SEARCH_MAX
    assert hp.eta_cmp_isen.raw(state.pressure_ratio, top) < 0 < hp.eta_cmp_isen(state.pressure_ratio, top)


def _capacity_probe(mode, *, binding="cycle", other=80.0, ceiling_error=False, ceiling=100.0):
    """A failed request plus an independently controlled envelope candidate."""
    hp = object.__new__(AirSourceHeatPump)
    hp._last_pr_event = None
    hp.ref = "R32"  # the finished row reports the condenser's dew point for its refrigerant
    hp._optimize_operation = lambda **_: SimpleNamespace(x=[5.0, 5.0], fun=OBJ_INFEASIBLE, success=True)

    def max_capacity(**_):
        if ceiling_error:
            raise ValueError("Unavailable fluid property in envelope search")
        return {
            "Q_max [W]": ceiling,
            "dT_ref_evap [K]": 5.0,
            "dT_ref_cond [K]": 5.0,
            "binding": binding,
        }

    def calc_state(**inputs):
        if abs(inputs["Q_r_iu"]) == 200:
            return None
        if inputs["Q_r_iu"] == 0:
            return {"hp_is_on": False, "E_cmp [W]": 0.0}
        return {
            "converged": True,
            "Q_ref_iu [W]": 100.0,
            "Q_ref_ou [W]": other,
            "E_cmp [W]": 25.0,
            "eta_cmp [-]": 0.8,
            "hp_is_on": True,
        }

    hp.max_capacity = max_capacity
    hp._calc_state = calc_state
    request = 200.0 if mode == "cooling" else -200.0
    return hp.analyze_steady(Q_r_iu=request, T0=2, T_a_room=21, postprocess=False, verbose=False)


@pytest.mark.parametrize("mode,other,requested_duty", [("heating", 80, -200), ("cooling", 120, 200)])
def test_verified_capacity_limit_preserves_signed_request_and_cycle_work(mode, other, requested_duty):
    result = _capacity_probe(mode, other=other)
    assert result["failure_reason"] == "none"
    assert result["capacity_clamped"] == "max"
    assert result["Q_request [W]"] == requested_duty
    assert result["Q_ref_iu [W]"] == 100
    assert result["converged"] and result["hp_is_on"]


@pytest.mark.parametrize(
    "parameters",
    [
        {"binding": "unbounded"},
        {"binding": "infeasible"},
        {"other": math.nan},
        {"other": math.inf},
        {"other": 70.0},
        {"ceiling_error": True},
        {"ceiling": 0.0},
        {"ceiling": 250.0},
    ],
)
def test_incomplete_or_unneeded_ceiling_keeps_original_failure(parameters):
    result = _capacity_probe("heating", **parameters)
    assert result["failure_reason"] == "cycle_invalid"
    assert not result["converged"] and not result["hp_is_on"]
    assert result["E_cmp [W]"] == 0
    assert result.get("capacity_clamped") != "max"


@pytest.mark.parametrize("cls,side", [(GroundSourceHeatPumpBoiler, "ground"), (WaterSourceHeatPumpBoiler, "water")])
@pytest.mark.parametrize(
    "error,required,converged,accepted",
    [
        (math.nan, 1000, True, False),
        (math.inf, 1000, True, False),
        (0, math.nan, True, False),
        (0, math.inf, True, False),
        (0, -1000, True, False),
        (0, 1000, False, False),
        (1, 1000, True, False),
        (0, 1000, True, True),
    ],
)
def test_boiler_final_balance_is_checked_again_after_the_root(cls, side, error, required, converged, accepted):
    hp = object.__new__(cls)
    hp.hp_capacity = 8000.0
    hp.T_dis_max = None  # the stub states carry no discharge temperature

    def calc_state(*args, **inputs):
        final = bool(args)
        return {
            "converged_rps": converged if final else True,
            "source_hx_residual [W]": error if final else inputs[f"dT_ref_{side}"] - 10,
            f"Q_ref_{side} [W]": required if final else 1000,
            # A running state: the solver also checks it is an operating point.
            "hp_is_on": True,
            "Q_ref_tank [W]": 8000.0,
            "E_cmp [W]": 2000.0,
        }

    hp._calc_state = calc_state
    result = hp._optimize_operation(50, 8000, 5, flow_state={})
    assert result.success is accepted
    if accepted:
        assert result.x == pytest.approx(10)
    else:
        assert math.isnan(result.x)
