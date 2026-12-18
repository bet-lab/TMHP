"""The reference-state and refrigerant pages say how a compressor is defined and where a machine is refused.

``docs/source/models/reference-state.rst`` describes the compressor as the
measured maps scaled by ``compressor_scale`` (no efficiency of a model's own)
and gives an unreachable rated capacity as its example of a failed reference
state. ``docs/source/concepts/refrigerant-and-coolprop.rst`` says where a
user-defined CoolProp mixture is refused. These tests keep the pages to what
the constructors do.
"""

from __future__ import annotations

import inspect
import re
import traceback
import warnings
from pathlib import Path

import pytest

import tmhp
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import sentence as _sentence
from tmhp.compressor_efficiency import CompressorMapScale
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


def test_the_compressor_paragraph_names_the_scale_and_the_calibration(reference_page: str) -> None:
    text = _flat(reference_page)
    assert ":class:`~tmhp.compressor_efficiency.CompressorMapScale`" in text and CompressorMapScale
    assert ":func:`tmhp.calibrate_compressor`" in text and callable(tmhp.calibrate_compressor)
    assert "No isentropic or electromechanical efficiency is defined." in text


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


def test_the_page_names_the_mixtures_and_their_messages(refrigerant_page: str) -> None:
    text = _flat(refrigerant_page)
    for literal in (NO_CRITICAL_POINT, NO_ENVELOPE, CRITICAL, ENVELOPE, NO_LIMIT, "reference_capacity_inconsistent"):
        assert f"``{literal}``" in text, literal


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


@pytest.mark.parametrize("model", [tmhp.AirSourceHeatPump, tmhp.GroundSourceHeatPump], ids=lambda cls: cls.__name__)
def test_without_the_condensing_limit_a_space_conditioning_model_finds_no_reference_state(model) -> None:
    """The boilers' constructors do not return here, so only the heat pumps are run."""
    with pytest.raises(ReferenceStateError, match=r"^reference_capacity_inconsistent"):
        model(ref=NO_ENVELOPE, V_cmp_ref=45e-6, T_cond_max=None)


def _frames(refused: pytest.ExceptionInfo) -> str:
    return " ".join(frame.name for frame in traceback.extract_tb(refused.tb))
