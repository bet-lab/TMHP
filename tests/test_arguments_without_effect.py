"""The constructor arguments no calculation uses: listed once, warned about when given, and still without effect.

Each model's docstring group *Arguments without effect* lists exactly the arguments of
:data:`tmhp._deprecated_arguments.ARGUMENTS_WITHOUT_EFFECT`; giving one raises a ``DeprecationWarning`` at the
caller's line, leaving one out keeps the value the model stored before, and a run gives the same table either way.
"""

from __future__ import annotations

import inspect
import warnings

import numpy as np
import pandas as pd
import pytest

from tmhp import (
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPump,
    GroundSourceHeatPumpBoiler,
    GSHPB_STC_tank,
    SolarThermalCollector,
    WaterSourceHeatPumpBoiler,
)
from tmhp import calc_util as cu
from tmhp._constructor_docs import parse_groups
from tmhp._deprecated_arguments import ARGUMENTS_WITHOUT_EFFECT, without_effect_message

from ._expected_warnings import ENVELOPE_BELOW_SET_POINT

pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT)

MODELS = {
    "ASHPB": AirSourceHeatPumpBoiler,
    "ASHP": AirSourceHeatPump,
    "GSHP": GroundSourceHeatPump,
    "GSHPB": GroundSourceHeatPumpBoiler,
    "WSHPB": WaterSourceHeatPumpBoiler,
}

GROUP = "Arguments without effect"
SENTENCE = "Giving it raises DeprecationWarning."

#: A valid value other than the stored one for each argument without effect. The draw limit lies below the
#: 1.0e-4 m³/s that :func:`_run` draws, so a run that honoured it would differ.
GIVEN = {
    "T0": 5.0,
    "dV_mix_w_out_max": 0.00005,
    "B": 8.0,
    "D_b": 1.0,
    "r_b": 0.1,
    "k_g": 2.0,
    "k_s": 3.0,
    "c_s": 900.0,
    "rho_s": 2100.0,
    "t_max_s": 86_400.0,
    "dt_s": 600.0,
    "x_suction_min": 0.9,
}

#: Where the model keeps each argument, and how: ``None`` for one it does not store.
STORED_AS = {
    "T0": ("T0_K", cu.C2K),
    "dV_mix_w_out_max": ("dV_mix_w_out_max", float),
    "B": ("B", float),
    "D_b": ("D_b", float),
    "r_b": ("r_b", float),
    "k_s": ("k_s", float),
    "c_s": ("c_s", float),
    "rho_s": ("rho_s", float),
    "dt_s": ("dt_s", float),
    "k_g": None,
    "t_max_s": None,
    "x_suction_min": None,
}

CASES = [(scope, argument) for scope, arguments in ARGUMENTS_WITHOUT_EFFECT.items() for argument in arguments]
IDS = [f"{scope}-{argument.name}" for scope, argument in CASES]


def _build(cls, **kwargs):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        model = cls(**kwargs)
    return model, [w for w in caught if issubclass(w.category, DeprecationWarning)]


def test_the_registry_holds_the_arguments_the_owner_deprecated() -> None:
    assert {scope: [a.name for a in arguments] for scope, arguments in ARGUMENTS_WITHOUT_EFFECT.items()} == {
        "ASHPB": ["dV_mix_w_out_max", "x_suction_min"],
        "ASHP": ["x_suction_min"],
        "GSHP": ["dt_s", "x_suction_min"],
        "GSHPB": ["T0", "dV_mix_w_out_max", "x_suction_min"],
        "WSHPB": [
            "T0",
            "dV_mix_w_out_max",
            "B",
            "D_b",
            "r_b",
            "k_g",
            "k_s",
            "c_s",
            "rho_s",
            "t_max_s",
            "x_suction_min",
        ],
    }


@pytest.mark.parametrize("scope", MODELS)
def test_the_docstring_group_lists_exactly_the_arguments_without_effect(scope: str) -> None:
    groups = {group.title: group for group in parse_groups(MODELS[scope].__init__.__doc__ or "")[1]}
    names = [argument.name for argument in ARGUMENTS_WITHOUT_EFFECT[scope]]
    if not names:
        assert GROUP not in groups
        return
    assert [entry.name for entry in groups[GROUP].entries] == names
    for entry in groups[GROUP].entries:
        assert SENTENCE in " ".join(" ".join(entry.meaning).split()), entry.name
    others = [entry for title, group in groups.items() if title != GROUP for entry in group.entries]
    assert not any(SENTENCE in " ".join(entry.meaning) for entry in others)


@pytest.mark.parametrize(("scope", "argument"), CASES, ids=IDS)
def test_the_signature_default_is_none_and_the_docstring_gives_the_stored_value(scope, argument) -> None:
    assert inspect.signature(MODELS[scope]).parameters[argument.name].default is None
    entry = next(
        entry
        for group in parse_groups(MODELS[scope].__init__.__doc__ or "")[1]
        for entry in group.entries
        if entry.name == argument.name
    )
    text = " ".join(" ".join(entry.meaning).split())
    if STORED_AS[argument.name] is None:
        assert "None: the model stores" not in text
    else:
        stored = {"T0": f"{argument.stored:g} °C", "dt_s": f"{argument.stored!r} s"}.get(
            argument.name, repr(argument.stored)
        )
        assert f"None: the model stores {stored}." in text


@pytest.mark.parametrize(("scope", "argument"), CASES, ids=IDS)
def test_leaving_it_out_stores_the_former_default_and_giving_it_warns_once(scope, argument) -> None:
    cls = MODELS[scope]
    default, quiet = _build(cls)
    assert quiet == []
    given, deprecations = _build(cls, **{argument.name: GIVEN[argument.name]})
    assert [str(w.message) for w in deprecations] == [without_effect_message(cls.__name__, argument)]
    assert deprecations[0].filename == __file__
    if STORED_AS[argument.name] is not None:
        attribute, convert = STORED_AS[argument.name]
        assert getattr(default, attribute) == convert(argument.stored)
        assert getattr(given, attribute) == convert(GIVEN[argument.name])


def test_a_variant_names_itself_in_the_warning() -> None:
    _, deprecations = _build(
        GSHPB_STC_tank, stc=SolarThermalCollector(A_stc=4.0), T0=5.0, N_1=1, N_2=1, t_max_s=86_400.0
    )
    (T0,) = [argument for argument in ARGUMENTS_WITHOUT_EFFECT["GSHPB"] if argument.name == "T0"]
    assert [str(w.message) for w in deprecations] == [without_effect_message("GSHPB_STC_tank", T0)]
    assert deprecations[0].filename == __file__


def _run(scope: str, **kwargs) -> pd.DataFrame:
    n, dt = 4, 3600.0
    draw = np.where(np.arange(n) == 1, 1.0e-4, 0.0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if scope == "ASHPB":
            return AirSourceHeatPumpBoiler(**kwargs).analyze_dynamic(n * dt, dt, 50.0, draw, np.full(n, 7.0))
        if scope == "GSHPB":
            model = GroundSourceHeatPumpBoiler(t_max_s=86_400.0, **kwargs)
            return model.analyze_dynamic(n * dt, dt, 50.0, draw, np.full(n, 7.0))
        if scope == "WSHPB":
            return WaterSourceHeatPumpBoiler(**kwargs).analyze_dynamic(
                n * dt, dt, 50.0, draw, np.full(n, 7.0), T_source_w_schedule=np.full(n, 10.0)
            )
        if scope == "ASHP":
            return AirSourceHeatPump(**kwargs).analyze_dynamic(n * dt, dt, np.full(n, -3000.0), np.full(n, 2.0))
        model = GroundSourceHeatPump(t_max_s=86_400.0, hp_capacity=8000.0, **kwargs)
        return model.analyze_dynamic(n * dt, dt, np.full(n, -3000.0), np.full(n, 2.0))


@pytest.mark.parametrize("scope", [scope for scope, arguments in ARGUMENTS_WITHOUT_EFFECT.items() if arguments])
def test_a_run_gives_the_same_table_with_them_given(scope: str) -> None:
    given = {argument.name: GIVEN[argument.name] for argument in ARGUMENTS_WITHOUT_EFFECT[scope]}
    pd.testing.assert_frame_equal(_run(scope), _run(scope, **given), check_exact=True)


def test_the_checks_tied_to_a_stored_value_still_run_when_it_is_left_out() -> None:
    """``r_b`` left out is checked as the 0.08 m the model stores: a pipe radius above it is refused, and the
    warning for a given ``r_b`` says so."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        with pytest.raises(ValueError, match=r"r_out must be < r_b, got r_out=0\.09, r_b=0\.08"):
            WaterSourceHeatPumpBoiler(r_out=0.09)
    with pytest.warns(DeprecationWarning) as caught:
        WaterSourceHeatPumpBoiler(r_out=0.09, r_b=0.1, R_b=0.2)
    assert [str(w.message) for w in caught] == [
        "WaterSourceHeatPumpBoiler(r_b=...) has no effect and is deprecated; leave it out. Until it is removed it "
        "must still lie above r_out, and left out it is 0.08 m."
    ]
