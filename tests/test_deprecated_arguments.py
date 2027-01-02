"""Every older constructor argument raises one DeprecationWarning and still reaches its current argument."""

from __future__ import annotations

import ast
import inspect
import warnings
from pathlib import Path

import pytest

from tmhp import (
    ASHPB_PV_ESS,
    GSHPB_PV_ESS,
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    ASHPB_STC_preheat,
    ASHPB_STC_tank,
    GroundSourceHeatPump,
    GroundSourceHeatPumpBoiler,
    GSHPB_STC_ground,
    GSHPB_STC_preheat,
    GSHPB_STC_routed,
    GSHPB_STC_tank,
    WaterSourceHeatPumpBoiler,
)
from tmhp._deprecated_arguments import DEPRECATED_ARGUMENTS, deprecation_message
from tmhp.hx_fan import SINGLE_ZONE_VAV_COEFFICIENTS
from tmhp.subsystems import PhotovoltaicSystem, SolarThermalCollector

from ._expected_warnings import ENVELOPE_BELOW_SET_POINT

pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT)

MODELS = {
    "ASHPB": AirSourceHeatPumpBoiler,
    "ASHP": AirSourceHeatPump,
    "GSHP": GroundSourceHeatPump,
    "GSHPB": GroundSourceHeatPumpBoiler,
    "WSHPB": WaterSourceHeatPumpBoiler,
}

#: A valid value for each older argument (the model's own checks still apply to it); the displacement is the
#: model's own default, which its rating point accepts.
VALUES = {
    "UA_tank": 3000.0,
    "UA_cond_design": 3000.0,
    "UA_evap_design": 2000.0,
    "UA_cond_rated": 3000.0,
    "UA_evap_rated": 2500.0,
    "UA_cond": 2000.0,
    "UA_evap": 1500.0,
    # Conductances [W/K] replaced by the exchanger's rating-point LMTD.
    "UA_tank_hx": 3000.0,
    "UA_ou_rated": 3000.0,
    "UA_ou_evap_rated": 2500.0,
    "UA_iu_rated": 1500.0,
    "UA_ground_rated": 2000.0,
    "UA_ground_evap_rated": 2000.0,
    "ground_hx_ua_per_capacity": 0.18,
    "UA_ground": 2000.0,
    "UA_water": 2000.0,
    "n_cond": 0.6,
    "n_evap": 0.6,
    "dV_ou_fan_a_design": 2.0,
    "dP_ou_fan_design": 70.0,
    "A_cross_ou": 1.0,
    "eta_ou_fan_design": 0.55,
    "vsd_coeffs_ou": dict(SINGLE_ZONE_VAV_COEFFICIENTS),
    "dV_iu_fan_a_design": 0.5,
    "dP_iu_fan_design": 70.0,
    "eta_iu_fan_design": 0.55,
    "refrigerant": "R290",
    "dV_b_f_lpm": 30.0,
    "ground_flow_min_ratio": 0.3,
    "ground_flow_max_ratio": 1.1,
    "dp_common": 0.0,
    "dV_fan_a_ref": 1.6,
    "dV_ou_fan_a_ref": 0.65,
    "dV_iu_fan_a_ref": 0.25,
}

CASES = [(scope, argument) for scope, arguments in DEPRECATED_ARGUMENTS.items() for argument in arguments]


def _build(cls, **kwargs):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        model = cls(**kwargs)
    return model, [w for w in caught if issubclass(w.category, DeprecationWarning)]


def test_the_registry_names_arguments_the_constructors_take() -> None:
    for scope, arguments in DEPRECATED_ARGUMENTS.items():
        parameters = inspect.signature(MODELS[scope]).parameters
        names = [argument.name for argument in arguments]
        assert len(names) == len(set(names)), scope
        for argument in arguments:
            assert argument.name in parameters, (scope, argument.name)
            assert parameters[argument.name].default is None, (scope, argument.name)
            assert all(use in parameters for use in argument.use), (scope, argument.name)
            assert not set(argument.use) & set(names), (scope, argument.name)


@pytest.mark.parametrize(("scope", "argument"), CASES, ids=[f"{s}-{a.name}" for s, a in CASES])
def test_an_older_argument_warns_once_and_reaches_its_current_one(scope, argument) -> None:
    cls = MODELS[scope]
    value = _build(cls)[0].V_cmp_ref if argument.name == "V_disp_cmp" else VALUES[argument.name]
    model, deprecations = _build(cls, **{argument.name: value})
    assert [str(w.message) for w in deprecations] == [deprecation_message(cls.__name__, argument)]
    assert deprecations[0].filename == __file__
    if len(argument.use) == 1 and not argument.note:
        assert getattr(model, argument.use[0]) == value


@pytest.mark.parametrize(
    ("cls", "name", "condensing"),
    [
        (AirSourceHeatPump, "UA_ou_evap_rated", "UA_ou_rated"),
        (GroundSourceHeatPump, "UA_ground_evap_rated", "UA_ground_rated"),
    ],
    ids=["ASHP", "GSHP"],
)
def test_an_evaporator_conductance_says_it_serves_both_roles(cls, name: str, condensing: str) -> None:
    """Given alone, an evaporator conductance also sets the condenser's, and its warning says so."""
    model, deprecations = _build(cls, hp_capacity=8000.0, **{name: 500.0})
    assert (getattr(model, name), getattr(model, condensing)) == (500.0, 500.0)
    assert len(deprecations) == 1
    assert "A value for one role of the" in str(deprecations[0].message)
    assert str(deprecations[0].message).endswith("serves both roles.")


#: The older names of a fan's rated airflow and the argument each one stands for.
RATED_AIRFLOWS = [
    (scope, argument.name, argument.use[0])
    for scope, arguments in DEPRECATED_ARGUMENTS.items()
    for argument in arguments
    if argument.name.endswith("_fan_a_ref")
]


def test_the_rated_airflow_aliases_are_the_four_the_models_take() -> None:
    assert sorted((scope, name) for scope, name, _ in RATED_AIRFLOWS) == [
        ("ASHP", "dV_iu_fan_a_ref"),
        ("ASHP", "dV_ou_fan_a_ref"),
        ("ASHPB", "dV_fan_a_ref"),
        ("GSHP", "dV_iu_fan_a_ref"),
    ]


@pytest.mark.parametrize(("scope", "name", "use"), RATED_AIRFLOWS, ids=[f"{s}-{n}" for s, n, _ in RATED_AIRFLOWS])
def test_an_older_rated_airflow_is_the_rated_airflow_and_wins_over_it(scope, name, use) -> None:
    """The older name sets the rated airflow; given with the current name, the older one is used, as its note says."""
    cls = MODELS[scope]
    alone, _ = _build(cls, **{name: VALUES[name]})
    assert getattr(alone, use) == getattr(alone, name) == VALUES[name]
    both, deprecations = _build(cls, **{name: VALUES[name], use: 2.0 * VALUES[name]})
    assert getattr(both, use) == VALUES[name]
    assert [str(w.message) for w in deprecations] == [
        f"{cls.__name__}({name}=...) is deprecated; use {use} instead. When both are given, the older name wins."
    ]


@pytest.mark.parametrize("cls", [GroundSourceHeatPump, GroundSourceHeatPumpBoiler], ids=["GSHP", "GSHPB"])
def test_each_older_ground_loop_argument_warns_on_its_own(cls) -> None:
    older = {"dV_b_f_lpm": 30.0, "ground_flow_min_ratio": 0.3, "ground_flow_max_ratio": 1.1, "dp_common": 0.0}
    _, deprecations = _build(cls, **older)
    assert sorted(str(w.message).split("(")[1].split("=")[0] for w in deprecations) == sorted(older)
    assert {w.filename for w in deprecations} == {__file__}


@pytest.mark.parametrize("cls", MODELS.values(), ids=list(MODELS))
def test_current_arguments_raise_no_deprecation_warning(cls) -> None:
    _, deprecations = _build(cls)
    assert deprecations == []


#: The solar and battery variants, which the API pages say accept the older names as their model does.
VARIANTS = {
    cls: {"pv": PhotovoltaicSystem} if "PV" in cls.__name__ else {"stc": SolarThermalCollector}
    for cls in (
        ASHPB_STC_preheat,
        ASHPB_STC_tank,
        ASHPB_PV_ESS,
        GSHPB_STC_preheat,
        GSHPB_STC_tank,
        GSHPB_STC_ground,
        GSHPB_STC_routed,
        GSHPB_PV_ESS,
    )
}


@pytest.mark.parametrize("cls", VARIANTS, ids=lambda cls: cls.__name__)
def test_a_variant_names_itself_and_points_past_its_constructor(cls) -> None:
    subsystems = {name: make() for name, make in VARIANTS[cls].items()}
    model, deprecations = _build(cls, **subsystems, UA_tank=3000.0)
    (older,) = (argument for argument in DEPRECATED_ARGUMENTS["ASHPB"] if argument.name == "UA_tank")
    assert [str(w.message) for w in deprecations] == [deprecation_message(cls.__name__, older)]
    assert str(deprecations[0].message).startswith(
        f"{cls.__name__}(UA_tank=...) is deprecated; use LMTD_tank_hx_rated instead."
    )
    assert deprecations[0].filename == __file__
    assert model.UA_tank_hx == 3000.0


API = Path(__file__).resolve().parents[1] / "docs" / "source" / "api" / "models"


def test_each_model_api_page_tables_its_older_arguments() -> None:
    conf = ast.parse((API.parents[1] / "conf.py").read_text(encoding="utf-8"))
    scopes = next(
        ast.literal_eval(node.value)
        for node in conf.body
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "_DEPRECATED_SCOPES"
    )
    assert scopes == {cls.__name__: scope for scope, cls in MODELS.items()}
    for scope, cls in MODELS.items():
        page = (API / f"{scope.lower()}.rst").read_text(encoding="utf-8")
        assert page.count(".. deprecated-arguments::") == 1, scope
        assert f".. deprecated-arguments:: {cls.__name__}\n" in page, scope
        # The page may render other classes (GSHP's curve-fit model): the table names whose constructor it is.
        intro = f"The :class:`~tmhp.{cls.__name__}` constructor still accepts these older names"
        assert intro in " ".join(page.split()), scope
