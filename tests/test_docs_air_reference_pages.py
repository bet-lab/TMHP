"""The reference-state and refrigerant pages say how a compressor is defined and where a machine is refused.

``docs/source/models/reference-state.rst`` describes the compressor as the
measured maps scaled by ``compressor_scale`` (no efficiency of a model's own)
and gives an unreachable rated capacity as its example of a failed reference
state. ``docs/source/concepts/refrigerant-and-coolprop.rst`` says where a
user-defined CoolProp mixture is refused. These tests keep the pages to what
the constructors do.
"""

from __future__ import annotations

import csv
import inspect
import json
import re
import traceback
import warnings
from pathlib import Path

import pytest

import tmhp
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import sentence as _sentence
from tests._docs_figures import value as _value
from tmhp.compressor_efficiency import (
    COEFFICIENT_VERSION,
    MAP_TERMS,
    CompressorMapScale,
    map_eta_ov,
    map_eta_v,
    map_f_loss,
)
from tmhp.reference_state import ReferenceStateError

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"
MODELS = (
    tmhp.AirSourceHeatPump,
    tmhp.GroundSourceHeatPump,
    tmhp.AirSourceHeatPumpBoiler,
    tmhp.GroundSourceHeatPumpBoiler,
    tmhp.WaterSourceHeatPumpBoiler,
)
#: Names a compressor-efficiency input of a model would carry.
EFFICIENCY_NAMES = ("eta_v", "eta_ov", "f_loss", "eta_cmp", "eta_isen", "eta_is", "eta_mech", "eta_elec")


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


@pytest.fixture(scope="module")
def reference_page() -> str:
    return (DOCS / "models" / "reference-state.rst").read_text()


@pytest.fixture(scope="module")
def refrigerant_page() -> str:
    return (DOCS / "concepts" / "refrigerant-and-coolprop.rst").read_text()


@pytest.mark.parametrize("model", MODELS, ids=lambda cls: cls.__name__)
def test_a_model_takes_no_compressor_efficiency_of_its_own(model) -> None:
    """'A model takes no efficiencies of its own': only the scale of the maps is an argument."""
    parameters = inspect.signature(model.__init__).parameters
    assert "compressor_scale" in parameters
    assert not [name for name in parameters if name.startswith(EFFICIENCY_NAMES)], model.__name__


#: How the pages name a map's input, the first time and again, by the map function's argument.
INPUT_NAMES = {
    "pressure_ratio": ("the pressure ratio", "the pressure ratio"),
    "rps": ("the shaft speed in rev/s", "the shaft speed"),
    "T_evap_C": ("the evaporating temperature", "the evaporating temperature"),
}
#: The archive of the default maps: the measured points and the compressor they were measured on.
ARCHIVE = Path(__file__).resolve().parents[1] / "validation" / "coefficients" / COEFFICIENT_VERSION


def _listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _inputs(function, again: bool = False) -> str:
    return _listed([INPUT_NAMES[name][again] for name in inspect.signature(function).parameters])


def _map_sentence() -> str:
    """The sentence the pages give the maps' inputs in, written from the map functions themselves."""
    for quantity, function in (("eta_v", map_eta_v), ("eta_ov", map_eta_ov), ("f_loss", map_f_loss)):
        # The evaporating temperature is an argument exactly where it is a term of the fit.
        assert ("T_e" in MAP_TERMS[quantity]) == ("T_evap_C" in inspect.signature(function).parameters), quantity
    assert _inputs(map_eta_v) == _inputs(map_eta_ov)
    return (
        "the volumetric efficiency ``eta_v`` and the overall efficiency ``eta_ov`` (electrical input at the "
        f"inverter), each a function of {_inputs(map_eta_v)}, and the heat-loss share ``f_loss``, a function of "
        f"{_inputs(map_f_loss, again=True)} only."
    )


@pytest.mark.parametrize("where", ["reference-state.rst", "AirSourceHeatPumpBoiler docstring"])
def test_each_map_is_a_function_of_what_the_page_says(reference_page: str, where: str) -> None:
    text, cm3 = (
        (_flat(reference_page), "cm³")
        if where == "reference-state.rst"
        else (_flat(inspect.getdoc(tmhp.AirSourceHeatPumpBoiler)), "cm3")
    )
    assert _map_sentence() in text, where
    points, displacement = _sentence(text, f"fitted to {{}} measured points of one {{}} {cm3} R290 scroll")
    archive = json.loads((ARCHIVE / "coefficients.json").read_text())
    with (ARCHIVE / "ossorio_thesis_r290_134.csv").open() as rows:
        measured = sum(1 for _ in csv.DictReader(rows))
    assert int(_value(points)) == archive["points"] == measured, where
    archived = re.match(r"(\d+) cm3/rev R290 scroll", archive["compressor"])
    assert archived and _value(displacement) == float(archived.group(1)), where
    assert "No isentropic or electromechanical efficiency is defined" in text, where


def test_the_compressor_paragraph_names_the_scale_and_the_calibration(reference_page: str) -> None:
    text = _flat(reference_page)
    assert ":class:`~tmhp.compressor_efficiency.CompressorMapScale`" in text and CompressorMapScale
    assert ":func:`tmhp.calibrate_compressor`" in text and callable(tmhp.calibrate_compressor)


def test_an_unreachable_rated_capacity_is_refused(reference_page: str) -> None:
    (most,) = _sentence(
        reference_page,
        '(``AirSourceHeatPumpBoiler(ref="R600a", V_cmp_ref=45e-6)`` delivers at most {} W of its 15 kW at any speed;',
    )
    # 45 cm3/rev is the default displacement of the R32 machine.
    assert tmhp.AirSourceHeatPumpBoiler(ref="R32").V_cmp_ref == pytest.approx(45e-6, rel=0.01)
    with pytest.raises(ReferenceStateError, match=r"^reference_capacity_inconsistent") as refused:
        tmhp.AirSourceHeatPumpBoiler(ref="R600a", V_cmp_ref=45e-6)
    reached = float(str(refused.value).split("(at most ")[1].split(" W)")[0])
    _quotes(most, reached, "reference-state.rst, the most the R600a machine delivers")
    (default,) = _sentence(reference_page, "the default displacement follows the refrigerant, {} cm³/rev for R600a")
    _quotes(default, tmhp.AirSourceHeatPumpBoiler(ref="R600a").V_cmp_ref * 1e6, "reference-state.rst, R600a default")


#: A mixture whose critical point CoolProp does not evaluate, and one it builds no phase envelope for.
NO_CRITICAL_POINT = "HEOS::R32[0.7]&R1234yf[0.3]"
NO_ENVELOPE = "HEOS::R32[0.5]&R125[0.5]"
CRITICAL = "Unable to use input parameter [Tcrit]"
ENVELOPE = "phase envelope must be built to carry out HSU_P_flash for mixture"
NO_LIMIT = "no default T_cond_max"


#: Space-conditioning models and boilers, as the page lists them.
HEAT_PUMPS = (tmhp.AirSourceHeatPump, tmhp.GroundSourceHeatPump)
BOILERS = (tmhp.AirSourceHeatPumpBoiler, tmhp.GroundSourceHeatPumpBoiler, tmhp.WaterSourceHeatPumpBoiler)


def _names(models) -> str:
    return ", ".join(f"``{model.__name__}``" for model in models)


@pytest.mark.parametrize(
    "sentence",
    [
        # Default displacement: each mixture with its own message.
        f"``{CRITICAL}`` for ``{NO_CRITICAL_POINT}``, whose critical point CoolProp does not evaluate, and "
        f"``{ENVELOPE}`` for ``{NO_ENVELOPE}``.",
        # Displacement given.
        f"With ``V_cmp_ref`` given, ``{NO_CRITICAL_POINT}`` fails with the same ``Tcrit`` error and "
        f"``{NO_ENVELOPE}`` raises TMHP's own ``ValueError``, ``{NO_LIMIT}``.",
        # And no condensing limit.
        f"With ``T_cond_max=None`` as well, ``{NO_ENVELOPE}`` makes the space-conditioning models "
        f"({_names(HEAT_PUMPS)}) raise :class:`~tmhp.reference_state.ReferenceStateError` "
        f"(``reference_capacity_inconsistent``) after about 5 s, and the boiler constructors ({_names(BOILERS)}) do "
        "not return.",
    ],
    ids=["default displacement", "displacement given", "no condensing limit"],
)
def test_the_page_names_each_mixture_with_its_message(refrigerant_page: str, sentence: str) -> None:
    assert sentence in _flat(refrigerant_page)
    assert set(HEAT_PUMPS) | set(BOILERS) == set(MODELS)


@pytest.mark.parametrize("model", MODELS, ids=lambda cls: cls.__name__)
def test_with_the_default_displacement_every_model_raises_coolprops_error(model) -> None:
    """Whatever ``T_cond_max`` is: the displacement is estimated first."""
    for T_cond_max in ({}, {"T_cond_max": None}):
        with pytest.raises(ValueError, match=re.escape(CRITICAL)) as refused:
            model(ref=NO_CRITICAL_POINT, **T_cond_max)
        assert "estimate_displacement" in _frames(refused)
        with pytest.raises(ValueError, match=re.escape(ENVELOPE)) as refused:
            model(ref=NO_ENVELOPE, **T_cond_max)
        assert "estimate_displacement" in _frames(refused)


@pytest.mark.parametrize("model", MODELS, ids=lambda cls: cls.__name__)
def test_with_the_displacement_given_the_mixtures_fail_apart(model) -> None:
    with pytest.raises(ValueError, match=re.escape(CRITICAL)):
        model(ref=NO_CRITICAL_POINT, V_cmp_ref=45e-6)
    with pytest.raises(ValueError, match=re.escape(CRITICAL)):
        model(ref=NO_CRITICAL_POINT, V_cmp_ref=45e-6, T_cond_max=None)
    with pytest.raises(ValueError, match=re.escape(NO_LIMIT)) as refused:
        model(ref=NO_ENVELOPE, V_cmp_ref=45e-6)
    assert not isinstance(refused.value, ReferenceStateError)


@pytest.mark.parametrize("model", HEAT_PUMPS, ids=lambda cls: cls.__name__)
def test_without_the_condensing_limit_a_space_conditioning_model_finds_no_reference_state(model) -> None:
    """The boilers' constructors do not return here, so only the heat pumps are run."""
    with pytest.raises(ReferenceStateError, match=r"^reference_capacity_inconsistent"):
        model(ref=NO_ENVELOPE, V_cmp_ref=45e-6, T_cond_max=None)


def _frames(refused: pytest.ExceptionInfo) -> str:
    return " ".join(frame.name for frame in traceback.extract_tb(refused.tb))
