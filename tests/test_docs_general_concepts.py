"""The general concept pages and the README say what the models do: these tests hold them to the code.

``README.md``, ``concepts/why-physics-based.rst``, ``concepts/scope-and-limits.rst``,
``concepts/failure-reason-semantics.rst`` and ``tutorials/swap-refrigerant.rst``
describe the compressor model, which refrigerants construct, what a few result
keys mean and which families reduce a refused duty. Each claim is checked here
against the module or a model run, and the glossary data against its generator.
"""

from __future__ import annotations

import inspect
import json
import math
import re
import warnings
from pathlib import Path

import numpy as np
import pytest
from scripts.data.gen_glossary import build_glossary

import tmhp
import tmhp.compressor_efficiency as ce
from tests._docs_figures import flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import sentence as _sentence
from tmhp import (
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPump,
    GroundSourceHeatPumpBoiler,
    GroundSourceHeatPumpEmpirical,
    WaterSourceHeatPumpBoiler,
)
from tmhp.reference_state import ReferenceStateError

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS = REPO_ROOT / "docs" / "source"
BOILERS = (AirSourceHeatPumpBoiler, GroundSourceHeatPumpBoiler, WaterSourceHeatPumpBoiler)
SPACE = (AirSourceHeatPump, GroundSourceHeatPump)
#: The two user-defined mixtures the scope page quotes, with the CoolProp message each fails with.
MIXTURES = {
    "HEOS::R32[0.7]&R1234yf[0.3]": "Unable to use input parameter [Tcrit]",
    "HEOS::R32[0.5]&R125[0.5]": "phase envelope must be built",
}


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _page(relative: str) -> str:
    return flat((DOCS / relative).read_text(encoding="utf-8"))


def _readme() -> str:
    return flat((REPO_ROOT / "README.md").read_text(encoding="utf-8"))


def _default(cls: type, name: str) -> object:
    return inspect.signature(cls).parameters[name].default


# --- The compressor ---------------------------------------------------------------------------------------


def test_the_compressor_is_described_by_its_three_maps() -> None:
    """README and the concept page describe the maps of compressor_efficiency, not an isentropic model."""
    module = flat(ce.__doc__ or "")
    assert "134 measured points of a 46 cm3 R290 scroll" in module
    assert "No isentropic or electromechanical efficiency is defined" in module
    assert ce.QUANTITIES == ("eta_v", "eta_ov", "f_loss")
    assert "inverter input" in module
    for text in (_readme(), _page("concepts/why-physics-based.rst")):
        assert "Isentropic + volumetric + mechanical" not in text
        assert "fitted to 134 measured points of one 46 cm³ R290 scroll compressor" in text
        assert "no isentropic or electromechanical efficiency is defined" in text.lower()
        assert "CompressorMapScale" in text and "calibrate_compressor" in text
    assert {"CompressorMapScale", "calibrate_compressor"} <= set(tmhp.__all__)


def test_the_operating_range_row_quotes_the_data_domain_of_the_maps() -> None:
    page = _page("concepts/why-physics-based.rst")
    lo, hi = ce.MAP_DOMAIN["N_rps"]
    assert f"outside {lo:g}–{hi:g} rev/s" in page
    assert "limited by the EOS, not by training data" not in page
    # The flag the row names is a key of every cycle result.
    row = AirSourceHeatPumpBoiler().analyze_steady(T_tank_w=50.0, T0=7.0, Q_ref_tank=6000.0)
    assert "efficiency_extrapolated" in row


def test_readme_names_the_one_measured_input_and_no_history() -> None:
    text = _readme()
    assert "no per-unit recalibration" not in text
    assert "three efficiency maps of one R290 scroll compressor" in text
    for history in ("now also", "previous release", "before #280", "earlier releases"):
        assert history not in text, history


# --- Refrigerants -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("cls", BOILERS, ids=lambda c: c.__name__)
def test_a_boiler_refuses_r744_at_construction(cls: type) -> None:
    """swap-refrigerant and scope-and-limits quote this message, raised before any point is solved."""
    with pytest.raises(ValueError, match=r"critical temperature \(31\.0 degC\) is not above the delivery set point"):
        cls(ref="R744")
    assert _default(cls, "T_mix_w_out") == 40.0


@pytest.mark.parametrize("cls", SPACE, ids=lambda c: c.__name__)
def test_a_space_conditioning_unit_refuses_r744_with_a_reference_state_error(cls: type) -> None:
    with pytest.raises(ReferenceStateError, match="reference_capacity_inconsistent"):
        cls(ref="R744")


def test_the_pages_say_where_r744_fails() -> None:
    tutorial = _page("tutorials/swap-refrigerant.rst")
    assert "CoolProp ``ValueError``" not in tutorial and "analyze_steady`` fails" not in tutorial
    assert "is not above the delivery set point T_mix_w_out=40.0 degC" in tutorial
    assert "(40 °C by default)" in tutorial
    assert "ReferenceStateError" in tutorial
    why = _page("concepts/why-physics-based.rst")
    assert "Anything CoolProp supports works" not in why
    assert ":ref:`refused-outside-models`" in why
    assert ".. _refused-outside-models:" in (DOCS / "concepts/scope-and-limits.rst").read_text(encoding="utf-8")


@pytest.mark.parametrize("cls", (*BOILERS, *SPACE), ids=lambda c: c.__name__)
@pytest.mark.parametrize("ref", sorted(MIXTURES))
def test_a_mixture_fails_in_coolprop_at_construction(cls: type, ref: str) -> None:
    """With the default displacement, whatever T_cond_max is (scope-and-limits, mixtures row)."""
    for options in ({}, {"T_cond_max": None}):
        with pytest.raises(ValueError, match=re.escape(MIXTURES[ref])):
            cls(ref=ref, **options)


def test_a_mixture_with_a_displacement_still_fails() -> None:
    with pytest.raises(ValueError, match=re.escape(MIXTURES["HEOS::R32[0.7]&R1234yf[0.3]"])):
        AirSourceHeatPumpBoiler(ref="HEOS::R32[0.7]&R1234yf[0.3]", V_cmp_ref=2e-5)
    with pytest.raises(ValueError, match="no default T_cond_max"):
        AirSourceHeatPumpBoiler(ref="HEOS::R32[0.5]&R125[0.5]", V_cmp_ref=2e-5)
    with pytest.raises(ReferenceStateError):
        AirSourceHeatPump(ref="HEOS::R32[0.5]&R125[0.5]", V_cmp_ref=2e-5, T_cond_max=None)
    page = _page("concepts/scope-and-limits.rst")
    for ref, message in MIXTURES.items():
        assert f'"{message} …" for ``{ref}``' in page, ref
    assert "the default ``T_cond_max`` is not defined for a mixture" not in page


# --- The figure of two sources ----------------------------------------------------------------------------


def test_the_two_source_units_differ_in_superheat_and_subcooling() -> None:
    page = _page("concepts/why-physics-based.rst")
    air, ground = AirSourceHeatPumpBoiler, GroundSourceHeatPumpBoiler
    sh_a, sc_a, both_g = _sentence(
        page,
        "the air-source unit has {} K of superheat and {} K of subcooling, the ground-source unit {} K of each",
    )
    _quotes(sh_a, _default(air, "dT_superheat"), "ASHPB superheat")
    _quotes(sc_a, _default(air, "dT_subcool"), "ASHPB subcooling")
    _quotes(both_g, _default(ground, "dT_superheat"), "GSHPB superheat")
    _quotes(both_g, _default(ground, "dT_subcool"), "GSHPB subcooling")
    (limit,) = _sentence(page, "Giving the ground-source unit the air-source settings changes its COP by less than {},")
    settings = {"ref": "R290", "hp_capacity": 8000.0}
    shipped = GroundSourceHeatPumpBoiler(**settings)
    swapped = GroundSourceHeatPumpBoiler(
        **settings, dT_superheat=_default(air, "dT_superheat"), dT_subcool=_default(air, "dT_subcool")
    )
    for T_source in (12.0, 15.0):  # the loop range of the figure
        point = {"T_tank_w": 50.0, "T_source": T_source, "Q_ref_tank": 6000.0}
        a = shipped.analyze_steady(**point)["cop_sys [-]"]
        b = swapped.analyze_steady(**point)["cop_sys [-]"]
        assert abs(a - b) < float(limit), (T_source, a, b)


def test_the_figure_alt_text_quotes_the_recorded_cop_ranges() -> None:
    record = json.loads((DOCS / "_static/provenance/source_cop_timeseries.json").read_text(encoding="utf-8"))["data"]
    page = _page("concepts/why-physics-based.rst")
    a_lo, a_hi, g_lo, g_hi = _sentence(
        page,
        "system COP of the air-source unit between about {} and {}, and of the ground-source unit between about {} and {}.",
    )
    for cell, values, pick, what in (
        (a_lo, record["cop_ashp"], min, "ASHPB lowest"),
        (a_hi, record["cop_ashp"], max, "ASHPB highest"),
        (g_lo, record["cop_gshp"], min, "GSHPB lowest"),
        (g_hi, record["cop_gshp"], max, "GSHPB highest"),
    ):
        _quotes(cell, pick(v for v in values if v is not None and math.isfinite(v)), what)


# --- Result keys and failure reasons ----------------------------------------------------------------------


def test_wshpb_ts_repeats_the_schedule_in_a_run_and_the_constructor_in_a_point() -> None:
    page = _page("concepts/scope-and-limits.rst")
    (default,) = _sentence(page, "``Ts [°C]`` there is the constructor's ``Ts`` (default {} °C)")
    _quotes(default, _default(WaterSourceHeatPumpBoiler, "Ts"), "WSHPB Ts")
    row = WaterSourceHeatPumpBoiler().analyze_steady(T_tank_w=50.0, T_source=10.0, Q_ref_tank=4000.0)
    assert row["Ts [°C]"] == _default(WaterSourceHeatPumpBoiler, "Ts")
    assert row["T_bhe_f_out [°C]"] == pytest.approx(10.0)
    schedule = np.array([8.0, 9.0, 10.0, 11.0])
    frame = WaterSourceHeatPumpBoiler().analyze_dynamic(
        2400, 600, 50.0, np.full(4, 1e-5), schedule, T_source_w_schedule=schedule
    )
    assert frame["Ts [°C]"].to_numpy() == pytest.approx(schedule)


def test_only_the_air_source_unit_takes_a_sensible_room_load() -> None:
    assert "request_basis" in inspect.signature(AirSourceHeatPump.analyze_steady).parameters
    assert "request_basis" in inspect.signature(AirSourceHeatPump.analyze_dynamic).parameters
    assert "request_basis" not in inspect.signature(GroundSourceHeatPump.analyze_steady).parameters
    page = _page("concepts/scope-and-limits.rst")
    assert "in GSHP a request stated as the room's sensible load" in page
    assert 'ASHP takes one with ``request_basis="sensible"``' in page


def test_gshp_reduces_a_refused_duty_and_the_page_says_so() -> None:
    """failure-reason-semantics, *A request above a limit*: GroundSourceHeatPump answers with a ceiling."""
    gshp = GroundSourceHeatPump()
    for Q_r_iu, T0 in ((12000.0, 30.0), (-12000.0, 0.0)):
        row = gshp.analyze_steady(Q_r_iu=Q_r_iu, T0=T0)
        assert row["hp_is_on"] and row["failure_reason"] == "none"
        assert row["capacity_clamped"] == "max" and row["capacity_binding"] == "cycle", Q_r_iu
    cold = gshp.analyze_steady(Q_r_iu=-8000.0, T0=0.0, T_bhe_wall=-2.0)
    assert cold["capacity_clamped"] == "max" and cold["capacity_binding"] == "source_fluid_freezing"
    page = _page("concepts/failure-reason-semantics.rst")
    section = page.split("A request above a limit ---")[1].split("The request fails with")[0]
    assert "``GroundSourceHeatPump``" in section
    for binding in ("compressor", "discharge_temperature", "condensing_temperature", "source_fluid_freezing", "cycle"):
        assert f'``"{binding}"``' in section, binding


def test_the_curve_fit_gshp_reports_its_own_reasons_as_attributes() -> None:
    page = _page("concepts/failure-reason-semantics.rst")
    section = page.split("Curve-fit GSHP (``GroundSourceHeatPumpEmpirical``)")[1].split("A request above a limit")[0]
    assert "``outside_curve_domain``" in section and "``not_converged``" in section
    (iterations, tolerance) = _sentence(section, "within {} iterations (to {} K)")
    match = re.search(r"max_iter, tol = (\d+), ([\d.e-]+)", inspect.getsource(GroundSourceHeatPumpEmpirical))
    assert match, "the entering-water iteration of system_update() has moved"
    assert int(iterations) == int(match.group(1)) and float(tolerance) == float(match.group(2))
    model = GroundSourceHeatPumpEmpirical(sim_hours=4, T_g=10.0)
    model.Q_r_iu, model.T0, model.T_a_room = -8000.0, 0.0, 30.0  # room air above the heating curve
    model.system_update()
    assert model.failure_reason == "outside_curve_domain" and model.failure_detail
    assert not model.converged and math.isnan(model.COP) and math.isnan(model.COP_sys)
    assert model.Q_iu == 0.0 and model.E_cmp == 0.0
    assert not hasattr(model, "analyze_steady")


def test_the_operating_limit_totals_example_imports_tmhp() -> None:
    from tests.test_docs_examples import _rst_python_blocks

    blocks = _rst_python_blocks(DOCS / "concepts/failure-reason-semantics.rst")
    (block,) = [b for b in blocks if "summarize_operating_limits" in b]
    assert block.splitlines()[0] == "import tmhp"


# --- Glossary ---------------------------------------------------------------------------------------------


def test_the_glossary_names_the_three_compressor_quantities() -> None:
    glossary = build_glossary()
    assert {"eta-v", "eta-ov", "f-loss"} <= glossary.keys()
    assert not {"eta-is", "eta-vol", "eta-mech"} & glossary.keys()
    assert "η_v = ṁ / (ρ₁ V N)" in glossary["eta-v"]["def"]
    assert "inverter input" in glossary["eta-ov"]["def"]
    assert "f_loss = Q_cmp_loss / E_cmp" in glossary["f-loss"]["def"]
    module = ce.__doc__ or ""
    assert "eta_v = m_dot / (rho_1 V N)" in module and "f_loss = Q_cmp_loss / E_cmp" in module
    committed = json.loads((DOCS / "_static/data/glossary.json").read_text(encoding="utf-8"))
    assert committed == glossary
