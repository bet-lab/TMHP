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


#: A blend CoolProp builds no phase envelope for, and one whose critical point it does not evaluate.
NO_ENVELOPE = "HEOS::R32[0.5]&R125[0.5]"
NO_CRITICAL_POINT = "HEOS::R32[0.697615]&R125[0.302385]"


def test_a_coolprop_mixture_is_refused_at_construction(refrigerant_page: str) -> None:
    text = _flat(refrigerant_page)
    envelope, critical, limit = (
        "phase envelope must be built to carry out HSU_P_flash for mixture",
        "Unable to use input parameter [Tcrit]",
        "no default T_cond_max",
    )
    for message in (envelope, critical, limit):
        assert f"``{message}``" in text
    with pytest.raises(ValueError, match=envelope):
        tmhp.AirSourceHeatPumpBoiler(ref=NO_ENVELOPE)
    with pytest.raises(ValueError, match=envelope):
        tmhp.AirSourceHeatPumpBoiler(ref=NO_ENVELOPE, T_cond_max=None)
    with pytest.raises(ValueError, match=r"Unable to use input parameter \[Tcrit\]"):
        tmhp.AirSourceHeatPumpBoiler(ref=NO_CRITICAL_POINT)
    # With the displacement given, the mixture stops at the condensing limit instead.
    with pytest.raises(ValueError, match=limit):
        tmhp.AirSourceHeatPumpBoiler(ref=NO_ENVELOPE, V_cmp_ref=45e-6)
    with pytest.raises(ValueError, match=r"Unable to use input parameter \[Tcrit\]"):
        tmhp.AirSourceHeatPumpBoiler(ref=NO_CRITICAL_POINT, V_cmp_ref=45e-6)
