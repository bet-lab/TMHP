"""Every older constructor argument raises one DeprecationWarning and still reaches its current argument."""

from __future__ import annotations

import inspect
import warnings

import pytest

from tmhp import (
    ASHPB_PV_ESS,
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPump,
    GroundSourceHeatPumpBoiler,
    PhotovoltaicSystem,
    WaterSourceHeatPumpBoiler,
)
from tmhp._deprecated_arguments import DEPRECATED_ARGUMENTS, deprecation_message
from tmhp.hx_fan import SINGLE_ZONE_VAV_COEFFICIENTS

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
    if argument.warned_elsewhere:
        # A shared helper warns, in its own words; it names the argument.
        assert any(argument.name in str(w.message) for w in deprecations), deprecations
        return
    assert [str(w.message) for w in deprecations] == [deprecation_message(cls.__name__, argument)]
    assert deprecations[0].filename == __file__
    if len(argument.use) == 1 and not argument.note:
        assert getattr(model, argument.use[0]) == value


@pytest.mark.parametrize("cls", MODELS.values(), ids=list(MODELS))
def test_current_arguments_raise_no_deprecation_warning(cls) -> None:
    _, deprecations = _build(cls)
    assert deprecations == []


def test_the_warning_names_the_subclass_and_points_past_its_constructor() -> None:
    model, deprecations = _build(ASHPB_PV_ESS, pv=PhotovoltaicSystem(), UA_tank=3000.0)
    assert [str(w.message) for w in deprecations] == [
        "ASHPB_PV_ESS(UA_tank=...) is deprecated; use UA_tank_hx instead."
    ]
    assert deprecations[0].filename == __file__
    assert model.UA_tank_hx == 3000.0
