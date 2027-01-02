"""Heat exchangers given by their rating-point LMTD (issue #311): ``UA = hp_capacity / LMTD``.

Every exchanger of the five refrigerant-cycle families takes an LMTD at the rating point [K] and its
conductance is the nameplate over it, stated at the rated flow of its fluid. The tests pin:

- the defaults (:data:`tmhp.default_inputs.RATED_LMTD_DEFAULTS_K`) and their record in
  ``default_input_estimates``, and an LMTD the caller gives;
- the deprecated conductance inputs: a warning, the value used as given, its LMTD ``hp_capacity / UA``;
- one value given for one refrigerant role of a two-role exchanger serves both;
- the tank coil without circulating water, which has no default;
- at the rating point the plate condenser (the load side, carrying the nameplate at its rated flow) runs at
  its input LMTD, and every exchanger's solved LMTD times its conductance at the solved flow is its duty --
  the conductance the cycle uses is the one computed from the input.
"""

from __future__ import annotations

import copy
import math
import warnings

import pytest

from tmhp import (
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPump,
    GroundSourceHeatPumpBoiler,
    WaterSourceHeatPumpBoiler,
)
from tmhp.constants import c_w
from tmhp.default_inputs import (
    LIQUID_SOURCE_CONDENSING_STRATUM,
    LIQUID_SOURCE_EVAPORATING_STRATUM,
    OUTDOOR_CONDENSING_STRATUM,
    OUTDOOR_EVAPORATING_STRATUM,
    RATED_LMTD_DEFAULTS_K,
    TANK_HX_STRATUM,
    WALL_INDOOR_STRATUM,
    WATER_TO_AIR_INDOOR_STRATUM,
    estimate_rated_LMTD,
)
from tmhp.equipment_presets import validated_rule_set

CAPACITIES = (3500.0, 9000.0, 15000.0)
#: Relative tolerance of ``UA * LMTD = duty`` from a solved operating point.
DUTY_REL = 1e-3
GSHP_FAST = {"t_max_s": 3600.0}
GSHPB_FAST = {"t_max_s": 86400.0}

#: ``(class, constructor extras, ((LMTD argument, conductance attribute, stratum), ...))`` per family.
FAMILIES = {
    "ASHPB": (
        AirSourceHeatPumpBoiler,
        {},
        (
            ("LMTD_tank_hx_rated", "UA_tank_hx", TANK_HX_STRATUM),
            ("LMTD_ou_rated", "UA_ou_rated", OUTDOOR_EVAPORATING_STRATUM),
        ),
    ),
    "ASHP": (
        AirSourceHeatPump,
        {},
        (
            ("LMTD_ou_cond_rated", "UA_ou_rated", OUTDOOR_CONDENSING_STRATUM),
            ("LMTD_ou_evap_rated", "UA_ou_evap_rated", OUTDOOR_EVAPORATING_STRATUM),
            ("LMTD_iu_rated", "UA_iu_rated", WALL_INDOOR_STRATUM),
        ),
    ),
    "GSHP": (
        GroundSourceHeatPump,
        GSHP_FAST,
        (
            ("LMTD_ground_cond_rated", "UA_ground_rated", LIQUID_SOURCE_CONDENSING_STRATUM),
            ("LMTD_ground_evap_rated", "UA_ground_evap_rated", LIQUID_SOURCE_EVAPORATING_STRATUM),
            ("LMTD_iu_rated", "UA_iu_rated", WATER_TO_AIR_INDOOR_STRATUM),
        ),
    ),
    "GSHPB": (
        GroundSourceHeatPumpBoiler,
        GSHPB_FAST,
        (
            ("LMTD_tank_hx_rated", "UA_tank_hx", TANK_HX_STRATUM),
            ("LMTD_ground_rated", "UA_ground", LIQUID_SOURCE_EVAPORATING_STRATUM),
        ),
    ),
    "WSHPB": (
        WaterSourceHeatPumpBoiler,
        {},
        (
            ("LMTD_tank_hx_rated", "UA_tank_hx", TANK_HX_STRATUM),
            ("LMTD_water_rated", "UA_water", LIQUID_SOURCE_EVAPORATING_STRATUM),
        ),
    ),
}


def build(cls, **kwargs):
    """A model with every warning silenced (operating-limit notices are not under test here)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return cls(**kwargs)


def log_mean(dT_a: float, dT_b: float) -> float:
    """Log-mean of two positive end temperature differences [K] (their value where they are equal)."""
    assert dT_a > 0 and dT_b > 0, (dT_a, dT_b)
    if math.isclose(dT_a, dT_b, rel_tol=1e-12):
        return dT_a
    return (dT_a - dT_b) / math.log(dT_a / dT_b)


# ---------------------------------------------------------------------------
# Defaults, given values, deprecated conductances
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("family", list(FAMILIES))
@pytest.mark.parametrize("capacity", CAPACITIES)
def test_default_conductance_is_the_nameplate_over_the_default_lmtd(family: str, capacity: float) -> None:
    """Left out, each exchanger takes its stratum's default LMTD, recorded, and ``UA = hp_capacity / LMTD``."""
    cls, extra, exchangers = FAMILIES[family]
    model = build(cls, hp_capacity=capacity, **extra)
    for lmtd, ua, stratum in exchangers:
        default = RATED_LMTD_DEFAULTS_K[stratum]
        assert getattr(model, lmtd) == default, lmtd
        assert getattr(model, ua) == pytest.approx(capacity / default, rel=1e-12), ua
        record = model.default_input_estimates[lmtd]
        assert (record.key, record.value, record.unit, record.status) == (stratum, default, "K", "shipped")
        assert record.extrapolated == (capacity < 5000.0), (lmtd, capacity)
        assert ua not in model.default_input_estimates


def test_default_lmtd_table_is_the_one_issue_311_settled() -> None:
    """The shipped defaults are the values agreed in #311 (nameplate basis, 0.5 K steps)."""
    assert dict(RATED_LMTD_DEFAULTS_K) == {
        OUTDOOR_EVAPORATING_STRATUM: 6.5,
        OUTDOOR_CONDENSING_STRATUM: 5.0,
        WALL_INDOOR_STRATUM: 6.5,
        WATER_TO_AIR_INDOOR_STRATUM: 7.5,
        TANK_HX_STRATUM: 4.0,
        LIQUID_SOURCE_CONDENSING_STRATUM: 5.0,
        LIQUID_SOURCE_EVAPORATING_STRATUM: 6.5,
    }
    with pytest.raises(ValueError, match="No default rating-point LMTD"):
        estimate_rated_LMTD("indoor_coil|cassette|fin_tube|condensing", nameplate=9000.0)


@pytest.mark.parametrize("family", list(FAMILIES))
def test_given_lmtd_sets_the_conductance_and_records_no_estimate(family: str) -> None:
    """An LMTD the caller gives is used: ``UA = hp_capacity / LMTD``, nothing recorded for it."""
    cls, extra, exchangers = FAMILIES[family]
    given = {lmtd: 3.0 + 0.5 * i for i, (lmtd, _, _) in enumerate(exchangers)}
    model = build(cls, hp_capacity=8000.0, **given, **extra)
    for lmtd, ua, _ in exchangers:
        assert getattr(model, lmtd) == given[lmtd]
        assert getattr(model, ua) == pytest.approx(8000.0 / given[lmtd], rel=1e-12)
        assert lmtd not in model.default_input_estimates


@pytest.mark.parametrize("family", list(FAMILIES))
def test_conductance_does_not_follow_the_rated_flow(family: str) -> None:
    """``UA`` comes from the nameplate and the LMTD alone; a larger rated flow does not change it."""
    cls, extra, exchangers = FAMILIES[family]
    reference = build(cls, hp_capacity=8000.0, **extra)
    larger = {
        "ASHPB": lambda m: {"m_dot_w_rated": 1.3 * m.m_dot_w_rated, "dV_fan_a_rated": 1.3 * m.dV_fan_a_rated},
        "ASHP": lambda m: {
            "dV_ou_fan_a_rated": 1.3 * m.dV_ou_fan_a_rated,
            "dV_iu_fan_a_rated": 1.3 * m.dV_iu_fan_a_rated,
        },
        "GSHP": lambda m: {
            "ground_flow_ref_lpm": 1.3 * m.ground_flow_ref_lpm,
            "dV_iu_fan_a_rated": 1.3 * m.dV_iu_fan_a_rated,
        },
        "GSHPB": lambda m: {"m_dot_w_rated": 1.3 * m.m_dot_w_rated, "ground_flow_ref_lpm": 1.3 * m.ground_flow_ref_lpm},
        "WSHPB": lambda m: {"m_dot_w_rated": 1.3 * m.m_dot_w_rated, "dV_b_f_lpm": 1.3 * 60000.0 * m.dV_b_f_m3s},
    }
    flows = larger[family](reference)
    model = build(cls, hp_capacity=8000.0, **flows, **extra)
    for _, ua, _ in exchangers:
        assert getattr(model, ua) == getattr(reference, ua), ua


#: ``(class, extras, deprecated conductance argument, LMTD argument, conductance attribute)``.
DEPRECATED = [
    (AirSourceHeatPumpBoiler, {}, "UA_tank_hx", "LMTD_tank_hx_rated", "UA_tank_hx"),
    (AirSourceHeatPumpBoiler, {}, "UA_tank", "LMTD_tank_hx_rated", "UA_tank_hx"),
    (AirSourceHeatPumpBoiler, {}, "UA_ou_rated", "LMTD_ou_rated", "UA_ou_rated"),
    (AirSourceHeatPump, {}, "UA_iu_rated", "LMTD_iu_rated", "UA_iu_rated"),
    (AirSourceHeatPump, {}, "UA_ou_evap_rated", "LMTD_ou_evap_rated", "UA_ou_evap_rated"),
    (GroundSourceHeatPump, GSHP_FAST, "UA_ground_rated", "LMTD_ground_cond_rated", "UA_ground_rated"),
    (GroundSourceHeatPump, GSHP_FAST, "UA_iu_rated", "LMTD_iu_rated", "UA_iu_rated"),
    (GroundSourceHeatPumpBoiler, GSHPB_FAST, "UA_ground", "LMTD_ground_rated", "UA_ground"),
    (WaterSourceHeatPumpBoiler, {}, "UA_water", "LMTD_water_rated", "UA_water"),
    (WaterSourceHeatPumpBoiler, {}, "UA_cond_design", "LMTD_tank_hx_rated", "UA_tank_hx"),
]


@pytest.mark.parametrize(("cls", "extra", "argument", "lmtd", "ua"), DEPRECATED)
def test_deprecated_conductance_is_used_as_given_with_a_warning(cls, extra, argument, lmtd, ua) -> None:
    """A conductance given the old way warns, naming the LMTD argument; it is used as given, LMTD = hp / UA."""
    with pytest.warns(DeprecationWarning, match=lmtd):
        model = cls(hp_capacity=8000.0, **{argument: 1234.0}, **extra)
    assert getattr(model, ua) == 1234.0
    assert getattr(model, lmtd) == pytest.approx(8000.0 / 1234.0, rel=1e-12)
    assert lmtd not in model.default_input_estimates


def test_lmtd_and_deprecated_conductance_together_are_refused() -> None:
    """Both forms for one exchanger are ambiguous: ``ValueError`` names both arguments."""
    with pytest.raises(ValueError, match=r"LMTD_tank_hx_rated.*UA_tank_hx"):
        build(AirSourceHeatPumpBoiler, hp_capacity=8000.0, LMTD_tank_hx_rated=4.0, UA_tank_hx=2000.0)


@pytest.mark.parametrize("value", (0.0, -2.0, math.inf, math.nan))
def test_lmtd_must_be_positive_and_finite(value: float) -> None:
    """A rating-point LMTD of zero, below zero or not finite is refused at construction."""
    with pytest.raises(ValueError, match="LMTD_ou_rated"):
        build(AirSourceHeatPumpBoiler, hp_capacity=8000.0, LMTD_ou_rated=value)


# ---------------------------------------------------------------------------
# Two refrigerant roles of one exchanger (ASHP outdoor coil, GSHP ground exchanger)
# ---------------------------------------------------------------------------
TWO_ROLES = {
    "ASHP": (AirSourceHeatPump, {}, ("LMTD_ou_cond_rated", "LMTD_ou_evap_rated"), ("UA_ou_rated", "UA_ou_evap_rated")),
    "GSHP": (
        GroundSourceHeatPump,
        GSHP_FAST,
        ("LMTD_ground_cond_rated", "LMTD_ground_evap_rated"),
        ("UA_ground_rated", "UA_ground_evap_rated"),
    ),
}


@pytest.mark.parametrize("family", list(TWO_ROLES))
@pytest.mark.parametrize("role", (0, 1))
def test_a_value_given_for_one_role_serves_both(family: str, role: int) -> None:
    """A coil value given for one refrigerant role is not split: the other role takes the same LMTD and UA."""
    cls, extra, lmtds, uas = TWO_ROLES[family]
    model = build(cls, hp_capacity=8000.0, **{lmtds[role]: 5.5}, **extra)
    assert (getattr(model, lmtds[0]), getattr(model, lmtds[1])) == (5.5, 5.5)
    assert getattr(model, uas[0]) == getattr(model, uas[1]) == pytest.approx(8000.0 / 5.5)
    assert not set(lmtds) & set(model.default_input_estimates)


@pytest.mark.parametrize("family", list(TWO_ROLES))
def test_both_roles_given_keep_their_own_values(family: str) -> None:
    """Given for both roles, each keeps its own (which one a mode uses: the duty tests below)."""
    cls, extra, lmtds, uas = TWO_ROLES[family]
    model = build(cls, hp_capacity=8000.0, **{lmtds[0]: 4.0, lmtds[1]: 8.0}, **extra)
    assert (getattr(model, uas[0]), getattr(model, uas[1])) == pytest.approx((2000.0, 1000.0))


def test_ashp_deprecated_outdoor_conductance_serves_both_roles() -> None:
    """``UA_ou_rated`` alone (deprecated) is one coil value for both roles, as it was."""
    with pytest.warns(DeprecationWarning, match="LMTD_ou_cond_rated"):
        model = AirSourceHeatPump(hp_capacity=8000.0, UA_ou_rated=1600.0)
    assert (model.UA_ou_rated, model.UA_ou_evap_rated) == (1600.0, 1600.0)
    assert model.LMTD_ou_cond_rated == model.LMTD_ou_evap_rated == pytest.approx(5.0)


def test_gshp_proportional_rule_is_an_lmtd_of_its_inverse() -> None:
    """``ground_hx_ua_per_capacity`` (deprecated) is ``UA = coefficient * hp`` for both roles: LMTD = 1 / coefficient."""
    with pytest.warns(DeprecationWarning, match="ground_hx_ua_per_capacity"):
        model = GroundSourceHeatPump(hp_capacity=8000.0, ground_hx_ua_per_capacity=0.2, **GSHP_FAST)
    assert model.LMTD_ground_cond_rated == model.LMTD_ground_evap_rated == pytest.approx(5.0)
    assert model.UA_ground_rated == model.UA_ground_evap_rated == pytest.approx(1600.0)


# ---------------------------------------------------------------------------
# GroundSourceHeatPump: an LMTD beside an older input that would replace it
# ---------------------------------------------------------------------------
#: The deprecated condenser- and evaporator-role conductances of GroundSourceHeatPump [W/K].
GSHP_ROLE_NAMES = ("UA_cond", "UA_evap", "UA_cond_design", "UA_evap_design")


@pytest.mark.parametrize("old", GSHP_ROLE_NAMES)
@pytest.mark.parametrize("lmtd", [lmtd for lmtd, _, _ in FAMILIES["GSHP"][2]])
def test_gshp_refuses_an_lmtd_beside_a_cycle_role_conductance(lmtd: str, old: str) -> None:
    """The cycle-role conductances are what the cycle would use, so an LMTD beside them is refused, not dropped."""
    with pytest.raises(ValueError) as refused:
        build(GroundSourceHeatPump, **{lmtd: 5.0, old: 1000.0}, **GSHP_FAST)
    assert str(refused.value).startswith(f"Give {lmtd} [K] or the deprecated {old} [W/K], not both")


def test_gshp_refusal_names_every_argument_given() -> None:
    """With several of each given, the message names all of them."""
    with pytest.raises(ValueError) as refused:
        build(
            GroundSourceHeatPump,
            hp_capacity=8000.0,
            LMTD_ground_cond_rated=5.0,
            LMTD_iu_rated=5.0,
            UA_cond=2000.0,
            UA_evap=1500.0,
            **GSHP_FAST,
        )
    assert str(refused.value).startswith(
        "Give LMTD_ground_cond_rated, LMTD_iu_rated [K] or the deprecated UA_cond, UA_evap [W/K], not both"
    )


def test_gshp_refuses_a_condensing_lmtd_beside_the_proportional_rule() -> None:
    """The coefficient sets the condensing role, so a condensing LMTD beside it is refused."""
    with pytest.raises(ValueError) as refused:
        build(GroundSourceHeatPump, LMTD_ground_cond_rated=5.0, ground_hx_ua_per_capacity=0.1, **GSHP_FAST)
    assert str(refused.value).startswith(
        "Give LMTD_ground_cond_rated [K] or the deprecated ground_hx_ua_per_capacity [W/K per W], not both"
    )


def test_gshp_evaporating_lmtd_keeps_its_value_beside_the_proportional_rule() -> None:
    """Different roles: the condensing role takes the coefficient, the evaporating role the LMTD."""
    model = build(
        GroundSourceHeatPump,
        hp_capacity=8000.0,
        LMTD_ground_evap_rated=5.0,
        ground_hx_ua_per_capacity=0.1,
        **GSHP_FAST,
    )
    assert (model.UA_ground_rated, model.UA_ground_evap_rated) == pytest.approx((800.0, 1600.0))


@pytest.mark.parametrize(
    ("beside", "cooling", "heating"),
    [
        # The coefficient gives way to the role conductances; UA_ground_rated wins over them on the ground side.
        ({"ground_hx_ua_per_capacity": 0.1}, (2000.0, 1600.0), (1600.0, 2000.0)),
        ({"UA_ground_rated": 800.0}, (800.0, 1600.0), (800.0, 2000.0)),
    ],
    ids=["coefficient", "UA_ground_rated"],
)
def test_gshp_older_names_together_are_still_taken(beside: dict, cooling: tuple, heating: tuple) -> None:
    """Older inputs given together give the cycle the (ground, indoor) conductances they gave before."""
    model = build(GroundSourceHeatPump, hp_capacity=8000.0, UA_cond=2000.0, **beside, **GSHP_FAST)
    assert model._rated_hx_UAs("cooling") == pytest.approx(cooling)
    assert model._rated_hx_UAs("heating") == pytest.approx(heating)


# ---------------------------------------------------------------------------
# Tank coil without circulating water
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("cls", "extra", "source"),
    (
        (AirSourceHeatPumpBoiler, {}, "LMTD_ou_rated"),
        (GroundSourceHeatPumpBoiler, GSHPB_FAST, "LMTD_ground_rated"),
        (WaterSourceHeatPumpBoiler, {}, "LMTD_water_rated"),
    ),
)
def test_tank_coil_without_circulating_water_needs_its_lmtd(cls, extra, source: str) -> None:
    """``m_dot_w_rated = 0`` has no default LMTD; given 5 K it is the earlier coil, ``UA = hp / 5``, rated at W55."""
    with pytest.raises(ValueError, match="LMTD_tank_hx_rated"):
        build(cls, hp_capacity=8000.0, m_dot_w_rated=0.0, **extra)
    model = build(cls, hp_capacity=8000.0, m_dot_w_rated=0.0, LMTD_tank_hx_rated=5.0, **{source: 6.5}, **extra)
    assert model.UA_tank_hx == model.K_tank_hx == pytest.approx(1600.0)
    load = model.rated_condition.load
    assert (load.fluid, load.T_in_C, load.UA) == ("tank", 55.0, pytest.approx(1600.0))


def test_ashpb_circulation_flow_of_a_call() -> None:
    """``None`` is the rated circulation flow; ``0`` (a call, or ``m_dot_w_rated``) the no-flow form."""
    model = build(AirSourceHeatPumpBoiler, hp_capacity=8000.0)
    rated = model.analyze_steady(T_tank_w=40.0, T0=7.0, Q_ref_tank=6000.0, return_dict=True)
    explicit = model.analyze_steady(
        T_tank_w=40.0, T0=7.0, Q_ref_tank=6000.0, m_dot_w=model.m_dot_w_rated, return_dict=True
    )
    assert rated["C_w_tank [W/K]"] == pytest.approx(model.m_dot_w_rated * c_w)
    assert rated["cop_sys [-]"] == explicit["cop_sys [-]"]
    assert rated["dT_ref_tank [K]"] == pytest.approx(6000.0 / model.K_tank_hx)

    # The earlier tank exchanger: UA_tank_hx = hp_capacity / 5 (an LMTD of 5 K) against the tank temperature.
    # A call with m_dot_w=0 takes that form whatever the model's rated flow.
    previous = {"LMTD_tank_hx_rated": 5.0, "LMTD_ou_rated": 5.0 / 0.7}
    call = build(AirSourceHeatPumpBoiler, hp_capacity=8000.0, **previous).analyze_steady(
        T_tank_w=40.0, T0=7.0, Q_ref_tank=6000.0, m_dot_w=0.0, return_dict=True
    )
    # With m_dot_w_rated=0 the machine is the earlier one: rated against a tank at the W55 outlet.
    no_flow_model = build(AirSourceHeatPumpBoiler, hp_capacity=8000.0, m_dot_w_rated=0.0, **previous)
    assert no_flow_model.K_tank_hx == 8000.0 / 5.0
    no_flow = no_flow_model.analyze_steady(T_tank_w=40.0, T0=7.0, Q_ref_tank=6000.0, return_dict=True)
    no_flow_zero = no_flow_model.analyze_steady(T_tank_w=40.0, T0=7.0, Q_ref_tank=6000.0, m_dot_w=0, return_dict=True)
    for row in (call, no_flow, no_flow_zero):
        assert row["dT_ref_tank [K]"] == pytest.approx(6000.0 / 1600.0, rel=1e-9)
        assert math.isnan(row["C_w_tank [W/K]"]) and math.isnan(row["epsilon_tank_hx [-]"])
    for key in ("cop_sys [-]", "E_cmp [W]", "T_ref_cond_sat_l [°C]", "dV_ou_a [m3/s]"):
        assert no_flow[key] == no_flow_zero[key], key


def test_validated_rule_set_keeps_its_conductances() -> None:
    """The paper rule set, now given as LMTDs, still builds ``UA_tank_hx = hp / 5`` and ``UA_ou_rated = 0.7 of it``."""
    kwargs = validated_rule_set("R290", 9000.0, V_cmp_disp_cc=30.0, dV_fan_a_rated=0.9)
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        model = build(AirSourceHeatPumpBoiler, hp_capacity=9000.0, **kwargs)
    assert model.UA_tank_hx == pytest.approx(1800.0)
    assert model.UA_ou_rated == pytest.approx(0.7 * 1800.0)


# ---------------------------------------------------------------------------
# At the rating point
# ---------------------------------------------------------------------------
TANK_BOILERS = {
    "ASHPB": (AirSourceHeatPumpBoiler, {"outdoor_wet_coil": False}, {"T0": 7.0}),
    "GSHPB": (GroundSourceHeatPumpBoiler, GSHPB_FAST, {"T_source": 0.0}),
    "WSHPB": (WaterSourceHeatPumpBoiler, {}, {"T_source": 10.0}),
}


@pytest.mark.parametrize("family", list(TANK_BOILERS))
@pytest.mark.parametrize("capacity", CAPACITIES)
def test_plate_condenser_runs_at_its_input_lmtd_at_the_nameplate(family: str, capacity: float) -> None:
    """Tank water at the rated circulation flow carrying ``hp_capacity``: the condenser's LMTD is its input.

    The load side carries the nameplate at its rated flow, so its rating-point LMTD is the input itself
    (definition of #311); here with water entering at 30 degC.
    """
    cls, extra, source = TANK_BOILERS[family]
    model = build(cls, hp_capacity=capacity, **extra)
    row = model.analyze_steady(T_tank_w=30.0, Q_ref_tank=capacity, return_dict=True, **source)
    assert row["failure_reason"] == "none" and row["Q_ref_tank [W]"] == pytest.approx(capacity)
    C_w = model.m_dot_w_rated * c_w
    inlet = row["dT_ref_tank [K]"]
    solved = log_mean(inlet, inlet - row["Q_ref_tank [W]"] / C_w)
    assert solved == pytest.approx(model.LMTD_tank_hx_rated, rel=1e-6)


@pytest.mark.parametrize("capacity", CAPACITIES)
def test_ashpb_outdoor_coil_carries_its_duty_at_the_computed_conductance(capacity: float) -> None:
    """A7: the dry outdoor coil's solved LMTD times ``UA_ou_rated (V / V_ref)^n_ou`` is the heat it absorbs."""
    model = build(AirSourceHeatPumpBoiler, hp_capacity=capacity, outdoor_wet_coil=False)
    row = model.analyze_steady(T_tank_w=30.0, T0=7.0, Q_ref_tank=capacity, return_dict=True)
    assert row["failure_reason"] == "none"
    T_evap = row["T_ref_evap_sat [°C]"]
    solved = log_mean(7.0 - T_evap, row["T_ou_a_mid [°C]"] - T_evap)
    UA = model.UA_ou_rated * (row["dV_ou_a [m3/s]"] / model.dV_fan_a_ref) ** model.n_ou
    assert UA * solved == pytest.approx(row["Q_ref_ou [W]"], rel=DUTY_REL)


@pytest.mark.parametrize("capacity", CAPACITIES)
def test_ashp_coils_carry_their_duty_at_the_computed_conductances(capacity: float) -> None:
    """ISO 5151 T1 and H1 (dry coils): each coil's solved LMTD times its conductance at its airflow is its duty."""
    model = build(AirSourceHeatPump, hp_capacity=capacity, outdoor_wet_coil=False)
    for mode, Q, T0, T_room in (("cooling", capacity, 35.0, 27.0), ("heating", -capacity, 7.0, 20.0)):
        row = model.analyze_steady(Q_r_iu=Q, T0=T0, T_a_room=T_room, RH_room=0.0, return_dict=True, verbose=False)
        assert row["failure_reason"] == "none", mode
        T_cond, T_evap = row["T_ref_cond_sat_l [°C]"], row["T_ref_evap_sat [°C]"]
        if mode == "cooling":
            outdoor = log_mean(T_cond - T0, T_cond - row["T_ou_a_mid [°C]"])
            indoor = log_mean(T_room - T_evap, row["T_iu_a_mid [°C]"] - T_evap)
            UA_ou_rated = model.UA_ou_rated
        else:
            outdoor = log_mean(T0 - T_evap, row["T_ou_a_mid [°C]"] - T_evap)
            indoor = log_mean(T_cond - T_room, T_cond - row["T_iu_a_mid [°C]"])
            UA_ou_rated = model.UA_ou_evap_rated
        UA_ou = UA_ou_rated * (row["dV_ou_a [m3/s]"] / model.dV_ou_fan_a_ref) ** model.n_ou
        UA_iu = model.UA_iu_rated * (row["dV_iu_a [m3/s]"] / model.dV_iu_fan_a_ref) ** model.n_iu
        assert UA_ou * outdoor == pytest.approx(abs(row["Q_ref_ou [W]"]), rel=DUTY_REL), mode
        assert UA_iu * indoor == pytest.approx(abs(row["Q_ref_iu [W]"]), rel=DUTY_REL), mode


@pytest.mark.parametrize("capacity", CAPACITIES)
def test_gshp_exchangers_carry_their_duty_at_the_computed_conductances(capacity: float) -> None:
    """ISO 13256-1 ground loop, 25 degC cooling and 0 degC heating: ground and indoor LMTD times UA is the duty."""
    model = build(GroundSourceHeatPump, hp_capacity=capacity, **GSHP_FAST)
    C = model.dV_b_f_m3s * model.source_fluid.rho * model.source_fluid.cp
    for mode, Q, T_brine, T_room in (("cooling", capacity, 25.0, 27.0), ("heating", -capacity, 0.0, 20.0)):
        target = copy.copy(model)
        target.T_bhe_f_out, target.T_bhe_f_out_K = T_brine, T_brine + 273.15
        row = target.analyze_steady(Q_r_iu=Q, T0=T_brine, T_a_room=T_room)
        assert row["failure_reason"] == "none", mode
        T_cond, T_evap = row["T_ref_cond_sat_l [°C]"], row["T_ref_evap_sat [°C]"]
        duty = abs(row["Q_ref_ground [W]"])
        T_entering = T_brine + row["E_pmp [W]"] / C  # the pump's heat warms the loop before the exchanger
        if mode == "cooling":
            ground = log_mean(T_cond - T_entering, T_cond - T_entering - duty / C)
            indoor = log_mean(T_room - T_evap, row["T_iu_a_mid [°C]"] - T_evap)
        else:
            ground = log_mean(T_entering - T_evap, T_entering - duty / C - T_evap)
            indoor = log_mean(T_cond - T_room, T_cond - row["T_iu_a_mid [°C]"])
        UA_ground = model.UA_ground_rated if mode == "cooling" else model.UA_ground_evap_rated
        assert row["dV_bhe_f [m3/s]"] == pytest.approx(model.dV_b_f_m3s)
        assert UA_ground * ground == pytest.approx(duty, rel=DUTY_REL), mode
        # The indoor coil's airflow exponent (calc_HX_perf_for_target_heat default).
        UA_iu = model.UA_iu_rated * (row["dV_iu_a [m3/s]"] / model.dV_iu_fan_a_ref) ** 0.71
        assert UA_iu * indoor == pytest.approx(abs(row["Q_ref_iu [W]"]), rel=DUTY_REL), mode


@pytest.mark.parametrize("family", ("GSHPB", "WSHPB"))
@pytest.mark.parametrize("capacity", CAPACITIES)
def test_source_evaporator_carries_its_duty_at_the_computed_conductance(family: str, capacity: float) -> None:
    """B0/W10 with water entering the tank exchanger at 30 degC: the source LMTD times UA is the heat absorbed."""
    cls, extra, source = TANK_BOILERS[family]
    model = build(cls, hp_capacity=capacity, **extra)
    row = model.analyze_steady(T_tank_w=30.0, Q_ref_tank=capacity, return_dict=True, **source)
    assert row["failure_reason"] == "none"
    C = model.dV_b_f_m3s * model.source_fluid.rho * model.source_fluid.cp
    duty = row["Q_ref_ground [W]" if family == "GSHPB" else "Q_ref_water [W]"]
    T_entering = source["T_source"] + row["E_pmp [W]"] / C
    T_evap = row["T_ref_evap_sat [°C]"]
    solved = log_mean(T_entering - T_evap, T_entering - duty / C - T_evap)
    UA = model.UA_ground if family == "GSHPB" else model.UA_water
    assert row["dV_bhe_f [m3/s]"] == pytest.approx(model.dV_b_f_m3s)
    assert UA * solved == pytest.approx(duty, rel=DUTY_REL)
