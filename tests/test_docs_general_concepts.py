"""The general concept pages and the README say what the models do: these tests hold them to the code.

``README.md``, ``concepts/why-physics-based.rst``, ``concepts/scope-and-limits.rst``,
``results/failure-reasons.rst`` and ``tutorials/swap-refrigerant.rst``
describe the compressor model, which refrigerants construct, what a few result
keys mean and which families reduce a refused duty. Each claim is checked here
against the module or a model run, and the glossary data against its generator.
"""

from __future__ import annotations

import inspect
import json
import math
import re
import traceback
import warnings
from pathlib import Path

import CoolProp.CoolProp as CP
import numpy as np
import pytest
from scripts.data.gen_glossary import build_glossary

import tmhp
import tmhp.compressor_efficiency as ce
import tmhp.compressor_envelope as envelope
import tmhp.gshp_empirical as gshp_empirical
import tmhp.hx_fan as hx_fan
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
#: How README (Markdown) and the reStructuredText pages write the symbol of each map quantity.
SYMBOLS = {
    "md": {"eta_v": "η_v", "eta_ov": "η_ov", "f_loss": "f_loss"},
    "rst": {"eta_v": r"η\ :sub:`v`", "eta_ov": r"η\ :sub:`ov`", "f_loss": r"f\ :sub:`loss`"},
}
#: The words the pages use for each argument of the map functions of compressor_efficiency.
MAP_INPUTS = dict(pressure_ratio="pressure ratio", rps="shaft speed", T_evap_C="evaporating temperature")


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


def _critical_C(ref: str) -> float:
    return float(CP.PropsSI("Tcrit", ref)) - 273.15


# --- The compressor ---------------------------------------------------------------------------------------


def _map_names() -> dict[str, str]:
    """What compressor_efficiency calls each quantity: ``eta_v`` -> ``volumetric efficiency``."""
    names = dict(re.findall(r"``(\w+)`` -- ([a-z][a-z -]*[a-z]) ``", flat(ce.__doc__ or "")))
    assert set(ce.QUANTITIES) <= names.keys(), names
    return names


def _map_inputs(quantity: str) -> str:
    """The arguments of ``map_<quantity>`` in the pages' words: ``pressure ratio and shaft speed``."""
    words = [MAP_INPUTS[name] for name in inspect.signature(getattr(ce, f"map_{quantity}")).parameters]
    return ", ".join(words[:-1]) + " and " + words[-1]


def test_the_compressor_is_described_by_its_three_maps() -> None:
    """README and the concept page name each map, the data it was fitted to and the inputs it takes."""
    module = flat(ce.__doc__ or "")
    ((points, volume),) = re.findall(r"fitted to the (\d+) measured points of a (\d+) cm3 R290 scroll", module)
    assert "No isentropic or electromechanical efficiency is defined" in module
    assert ce.QUANTITIES == ("eta_v", "eta_ov", "f_loss")
    assert "electrical input at the **inverter input**" in module
    names = _map_names()
    assert _map_inputs("eta_v") == _map_inputs("eta_ov")  # the pages give the two one list of inputs
    for text, style in ((_readme(), "md"), (_page("concepts/why-physics-based.rst"), "rst")):
        s = SYMBOLS[style]
        expected = (
            f"Three measured maps — {names['eta_v']} {s['eta_v']}, {names['eta_ov']} {s['eta_ov']} "
            f"(at the inverter input) and {names['f_loss']} {s['f_loss']} — fitted to {points} measured points "
            f"of one {volume} cm³ R290 scroll compressor. {s['eta_v']} and {s['eta_ov']} are evaluated at "
            f"{_map_inputs('eta_v')}, {s['f_loss']} at {_map_inputs('f_loss')}. No isentropic or "
            "electromechanical efficiency is defined."
        )
        assert expected in text, style
        assert "Isentropic + volumetric + mechanical" not in text
        assert "CompressorMapScale" in text and "calibrate_compressor" in text
    assert {"CompressorMapScale", "calibrate_compressor"} <= set(tmhp.__all__)


def test_the_fan_row_names_the_default_fan_curve() -> None:
    """README and the concept page name the fan curve the air-source models use by default."""
    curve = hx_fan.SINGLE_ZONE_VAV_COEFFICIENTS
    assert AirSourceHeatPumpBoiler().vsd_coeffs == curve
    assert AirSourceHeatPump().vsd_coeffs_ou == curve
    assert "PNNL-26917" in inspect.getsource(hx_fan.calc_fan_operating_point)
    # The floor is on the power ratio: at 15 % airflow the polynomial alone is below it.
    flow = 0.15
    polynomial = sum(curve[f"c{k + 1}"] * flow**k for k in range(5))
    assert polynomial < curve["power_min_ratio"]
    point = hx_fan.calc_fan_operating_point(
        flow, {"fan_design_flow_rate": 1.0, "fan_design_power": 100.0}, curve, is_active=True
    )
    assert point["power_W"] == pytest.approx(100.0 * curve["power_min_ratio"])
    for text in (_readme(), _page("concepts/why-physics-based.rst")):
        (floor,) = _sentence(text, "Single-zone VAV fan power curve of PNNL-26917 with a floor of {} % of rated power")
        assert float(floor) == pytest.approx(100.0 * curve["power_min_ratio"])
        assert "ASHRAE 90.1-style" not in text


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
    """The tutorial's critical temperature, set point and quoted message are the ones the code gives."""
    tutorial = _page("tutorials/swap-refrigerant.rst")
    assert "CoolProp ``ValueError``" not in tutorial and "analyze_steady`` fails" not in tutorial
    critical, set_point = _sentence(
        tutorial,
        "the boiler constructors refuse R744 with a ``ValueError`` because its critical temperature ({} °C) "
        "is not above the delivery set point ({} °C by default).",
    )
    _quotes(critical, _critical_C("R744"), "R744 critical temperature")
    (quoted,) = re.findall(r'raise a ``ValueError`` before any point is solved: "(.+?) …"\.', tutorial)
    for cls in BOILERS:
        assert float(set_point) == _default(cls, "T_mix_w_out")
        with pytest.raises(ValueError) as refused:
            cls(ref="R744")
        assert not isinstance(refused.value, ReferenceStateError)
        assert str(refused.value).startswith(quoted), cls.__name__
    # The space-conditioning units: the sentence's comparison is the one the rating-point solve makes.
    (side,) = re.findall(
        r"The space-conditioning constructors raise ``ReferenceStateError`` because the rating point would "
        r"condense (\w+) the critical temperature —",
        tutorial,
    )
    for cls in SPACE:
        with pytest.raises(ReferenceStateError) as refused:
            cls(ref="R744")
        ((condensing, critical),) = re.findall(
            r"condensing temperature ([\d.]+) °C at .+? is at or above the critical temperature of R744 \(([\d.]+) °C\)",
            str(refused.value),
        )
        _quotes(critical, _critical_C("R744"), f"{cls.__name__}: R744 critical temperature")
        assert side == ("above" if float(condensing) >= float(critical) else "below"), (cls.__name__, side)
    assert ".. _refused-outside-models:" in (DOCS / "concepts/scope-and-limits.rst").read_text(encoding="utf-8")


def test_a_refrigerant_must_condense_below_its_critical_temperature_at_the_rating_point() -> None:
    """why-physics-based, refrigerant row: the condition, the rated condensing temperatures and R41."""
    why = _page("concepts/why-physics-based.rst")
    assert "Anything CoolProp supports works" not in why
    assert (
        "A pure or pseudo-pure CoolProp refrigerant works when it condenses below its critical temperature at "
        "the family's rating point and at the condensing temperatures the duty needs."
    ) in why
    water, air, ground = _sentence(
        why,
        "With default settings the rating point condenses at about {} °C in the water heaters, {} °C in "
        "``AirSourceHeatPump`` and {} °C in ``GroundSourceHeatPump``.",
    )
    rated = {}
    for cell, classes in ((water, BOILERS), (air, (AirSourceHeatPump,)), (ground, (GroundSourceHeatPump,))):
        for cls in classes:
            rated[cls] = cls().reference_state.T_cond_sat_C
            _quotes(cell, rated[cls], f"{cls.__name__} rated condensing temperature")
    r41, set_point, r744 = _sentence(
        why,
        "R41 (critical temperature {} °C) is therefore refused by the water heaters although their delivery "
        "set point is {} °C; with these settings R744 ({} °C) is refused by every family. User-defined "
        "``HEOS::`` mixtures are not supported (:ref:`refused-outside-models`).",
    )
    _quotes(r41, _critical_C("R41"), "R41 critical temperature")
    _quotes(r744, _critical_C("R744"), "R744 critical temperature")
    for cls in BOILERS:
        assert _default(cls, "T_mix_w_out") == float(set_point) < _critical_C("R41") < rated[cls]
        message = rf"condensing temperature {rated[cls]:.1f} °C .* critical temperature of R41 \({r41} °C\)"
        with pytest.raises(ReferenceStateError, match=message):
            cls(ref="R41")


def test_a_duty_that_needs_condensing_above_the_critical_temperature_does_not_run() -> None:
    """The same row, in operation: R125 passes the rating point and runs only below its critical temperature.

    ``T_cond_max=None`` takes the compressor envelope away, so the critical temperature is the only bound.
    """
    critical = _critical_C("R125")
    rated = GroundSourceHeatPumpBoiler(ref="R125").reference_state.T_cond_sat_C
    assert rated < critical  # constructs: the rating point condenses below the critical temperature
    with pytest.warns(tmhp.OperatingLimitWarning, match="at or above the critical temperature of R125"):
        model = GroundSourceHeatPumpBoiler(ref="R125", T_cond_max=None)
    point = {"T_source": 10.0, "Q_ref_tank": 6000.0}
    approach = model.analyze_steady(T_tank_w=50.0, **point)["T_ref_cond_sat_v [°C]"] - 50.0
    below = model.analyze_steady(T_tank_w=critical - approach - 1.0, **point)
    assert below["hp_is_on"] and below["failure_reason"] == "none"
    assert below["T_ref_cond_sat_v [°C]"] < critical
    above = model.analyze_steady(T_tank_w=critical - approach + 1.0, **point)
    assert not above["hp_is_on"] and above["failure_reason"] == "cycle_invalid"
    assert above["Q_ref_tank [W]"] == 0.0


@pytest.mark.parametrize("cls", (*BOILERS, *SPACE), ids=lambda c: c.__name__)
@pytest.mark.parametrize("ref", sorted(MIXTURES))
def test_a_mixture_fails_in_coolprop_at_construction(cls: type, ref: str) -> None:
    """With the default displacement, sized at the rating point, whatever T_cond_max is (scope-and-limits)."""
    assert _default(cls, "V_cmp_ref") is None  # no displacement given: the default one is sized
    for options in ({}, {"T_cond_max": None}):
        with pytest.raises(ValueError, match=re.escape(MIXTURES[ref])) as failed:
            cls(ref=ref, **options)
        frames = {frame.name for frame in traceback.extract_tb(failed.value.__traceback__)}
        assert "_default_displacement" in frames, frames


def test_a_mixture_with_a_displacement_still_fails() -> None:
    """The mixtures row: which failure goes with the default displacement and which with ``V_cmp_ref``."""
    page = _page("concepts/scope-and-limits.rst")
    assert (
        "With the default compressor displacement every family raises CoolProp's ``ValueError`` while it sizes "
        "the compressor at the rating point, whatever ``T_cond_max`` is:"
    ) in page
    quoted = re.findall(r'"([^"]+) …" for ``(HEOS::[^`]+)``', page)
    assert dict((ref, message) for message, ref in quoted) == MIXTURES
    (first, first_message), (second, _) = ((ref, message) for message, ref in quoted)
    assert (
        "With ``V_cmp_ref`` given, the first fails the same way and the second raises TMHP's ``ValueError`` "
        "(no default ``T_cond_max`` for a mixture); with ``T_cond_max=None`` as well, ``AirSourceHeatPump`` "
        "raises ``ReferenceStateError``"
    ) in page
    with pytest.raises(ValueError, match=re.escape(first_message)):
        AirSourceHeatPumpBoiler(ref=first, V_cmp_ref=2e-5)
    with pytest.raises(ValueError, match="no default T_cond_max") as refused:
        AirSourceHeatPumpBoiler(ref=second, V_cmp_ref=2e-5)
    assert "phase envelope" not in str(refused.value)
    with pytest.raises(ReferenceStateError):
        AirSourceHeatPump(ref=second, V_cmp_ref=2e-5, T_cond_max=None)
    assert "the default ``T_cond_max`` is not defined for a mixture" not in page
    # The condition of all this, and what happens when the reference state is given instead.
    assert (
        "Not supported. With the reference state left to be solved (``rps_rated`` and ``m_dot_ref_rated`` "
        "omitted), construction fails."
    ) in page
    assert (
        "With ``V_cmp_ref``, ``T_cond_max=None``, ``rps_rated`` and ``m_dot_ref_rated`` all given, the second "
        'mixture builds, and the points tried are off with ``failure_reason == "cycle_invalid"``'
    ) in page
    given = dict(V_cmp_ref=45e-6, T_cond_max=None, rps_rated=60.0, m_dot_ref_rated=0.04)
    model = AirSourceHeatPumpBoiler(ref=second, **given)
    point = model.analyze_steady(Q_ref_tank=8000.0, T_tank_w=45.0, T0=7.0)
    assert not point["hp_is_on"] and point["failure_reason"] == "cycle_invalid"


# --- The figure of two sources ----------------------------------------------------------------------------


def test_the_two_source_units_differ_in_superheat_and_subcooling() -> None:
    page = _page("concepts/why-physics-based.rst")
    air, ground = AirSourceHeatPumpBoiler, GroundSourceHeatPumpBoiler
    sh_a, sc_a, sh_g, sc_g = _sentence(
        page,
        "the air-source unit has {} K of superheat and {} K of subcooling, the ground-source unit {} K of superheat "
        "and {} K of subcooling",
    )
    _quotes(sh_a, _default(air, "dT_superheat"), "ASHPB superheat")
    _quotes(sc_a, _default(air, "dT_subcool"), "ASHPB subcooling")
    _quotes(sh_g, _default(ground, "dT_superheat"), "GSHPB superheat")
    _quotes(sc_g, _default(ground, "dT_subcool"), "GSHPB subcooling")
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
    """The scope page names the schedule ``Ts`` repeats and the key a steady ``T_source`` lands in."""
    page = _page("concepts/scope-and-limits.rst")
    (schedule_name,) = re.findall(r"In ``analyze_dynamic``, ``Ts \[°C\]`` repeats the step's ``(\w+)`` value", page)
    (source_key,) = re.findall(
        r"In ``analyze_steady``, ``T_source`` is the loop fluid leaving the source-water coil and appears as "
        r"``(\w+ \[°C\])``",
        page,
    )
    (default,) = _sentence(page, "``Ts [°C]`` there is the constructor's ``Ts`` (default {} °C)")
    _quotes(default, _default(WaterSourceHeatPumpBoiler, "Ts"), "WSHPB Ts")
    T_source = 10.0
    row = WaterSourceHeatPumpBoiler().analyze_steady(T_tank_w=50.0, T_source=T_source, Q_ref_tank=4000.0)
    assert row["Ts [°C]"] == _default(WaterSourceHeatPumpBoiler, "Ts") != T_source
    assert row[source_key] == pytest.approx(T_source)
    assert row["T_bhe_f_in [°C]"] != pytest.approx(T_source)  # the coil inlet is the other key
    # Two schedules that differ at every step, so the page has to name the right one.
    schedules = {"T0_schedule": np.array([0.0, 1.0, 2.0, 3.0]), "T_source_w_schedule": np.array([8.0, 9.0, 10.0, 11.0])}
    frame = WaterSourceHeatPumpBoiler().analyze_dynamic(2400, 600, 50.0, np.full(4, 1e-5), **schedules)
    for name, values in schedules.items():
        repeats = bool(np.allclose(frame["Ts [°C]"].to_numpy(), values))
        assert repeats == (name == schedule_name), name


def test_only_the_air_source_unit_takes_a_sensible_room_load() -> None:
    assert "request_basis" in inspect.signature(AirSourceHeatPump.analyze_steady).parameters
    assert "request_basis" in inspect.signature(AirSourceHeatPump.analyze_dynamic).parameters
    assert "request_basis" not in inspect.signature(GroundSourceHeatPump.analyze_steady).parameters
    page = _page("concepts/scope-and-limits.rst")
    assert "in GSHP a request stated as the room's sensible load" in page
    assert 'ASHP takes one with ``request_basis="sensible"``' in page


def test_gshp_reduces_a_refused_duty_and_the_page_says_so() -> None:
    """failure-reasons, *A request above a limit*: GroundSourceHeatPump answers with a ceiling."""
    gshp = GroundSourceHeatPump()
    for Q_r_iu, T0 in ((12000.0, 30.0), (-12000.0, 0.0)):
        row = gshp.analyze_steady(Q_r_iu=Q_r_iu, T0=T0)
        assert row["hp_is_on"] and row["failure_reason"] == "none"
        assert row["capacity_clamped"] == "max" and row["capacity_binding"] == "cycle", Q_r_iu
    cold = gshp.analyze_steady(Q_r_iu=-8000.0, T0=0.0, T_bhe_wall=-2.0)
    assert cold["capacity_clamped"] == "max" and cold["capacity_binding"] == "source_fluid_freezing"
    page = _page("results/failure-reasons.rst")
    section = page.split("A request above a limit ---")[1].split("The request fails with")[0]
    assert "``GroundSourceHeatPump``" in section
    for binding in ("compressor", "discharge_temperature", "condensing_temperature", "source_fluid_freezing", "cycle"):
        assert f'``"{binding}"``' in section, binding


def test_each_family_closes_its_duty_search_to_its_own_tolerance() -> None:
    """*A request above a limit*: the relative width each family's search stops at, as the page gives it."""
    page = _page("results/failure-reasons.rst")
    boiler, air, ground = _sentence(
        page,
        "(to {} % of the request by a boiler, to {} % by ``AirSourceHeatPump`` and {} % by ``GroundSourceHeatPump``)",
    )
    gshp = inspect.signature(GroundSourceHeatPump._capacity_limited_operating_point).parameters["rel_tol"].default
    assert "self._capacity_limited_operating_point(Q_r_iu, T0, T_a_room, wall_K)" in inspect.getsource(
        GroundSourceHeatPump
    )  # called with its default tolerance
    for cell, rel_tol, what in (
        (boiler, envelope._REDUCTION_REL_TOL, "boilers (compressor_envelope)"),
        (air, AirSourceHeatPump._REDUCTION_REL_TOL, "AirSourceHeatPump"),
        (ground, gshp, "GroundSourceHeatPump"),
    ):
        assert float(cell) == pytest.approx(100.0 * rel_tol), what


@pytest.mark.parametrize("cls", BOILERS, ids=lambda cls: cls.__name__)
def test_a_boiler_request_with_no_cycle_is_refused_by_the_limit_only_where_a_tenth_of_it_is(cls: type) -> None:
    """The ``condensing_temp_above_max`` row: a request with no cycle, as the tenth of it is refused or has none.

    An 8 kW R410A boiler with water at 10 degC on the source side. Without the condensing limit
    (``T_cond_max=None``) a request whose condensing temperature is at or above the critical point has no cycle
    (``cycle_invalid``). 12 kW into a 65 degC tank has none, and a tenth of it has a cycle that the limit refuses:
    the request is refused by the limit. 16 kW into a 70 degC tank has none, and neither has a tenth of it: the
    request stays ``cycle_invalid``. The discharge temperature refuses a tenth of the third request, 24 kW from an
    8 kW R32 boiler into a 60 degC tank with the source at -10 degC, and names it.
    """
    page = _page("results/failure-reasons.rst")
    assert (
        "and for a boiler request with no cycle, its condensing temperature at or above the critical point, when a "
        "tenth of the request is refused by the condensing limit (``discharge_temp_above_max`` when the discharge "
        "temperature refuses it). Where a tenth of it is also at or above the critical point, the request is "
        "``cycle_invalid``."
    ) in page
    source = "T0" if cls is AirSourceHeatPumpBoiler else "T_source"
    limited, unlimited = cls(ref="R410A", hp_capacity=8000.0), cls(ref="R410A", hp_capacity=8000.0, T_cond_max=None)

    def reason(model, tank: float, duty: float, T_source: float = 10.0) -> str:
        row = model.analyze_steady(T_tank_w=tank, Q_ref_tank=duty, **{source: T_source})
        assert not row["hp_is_on"], (tank, duty)
        return row["failure_reason"]

    for tank, duty in ((65.0, 12000.0), (70.0, 16000.0)):
        assert reason(unlimited, tank, duty) == "cycle_invalid", (tank, duty)  # no cycle
    # A tenth of the first has a cycle (off for another reason without the limit), and the limit refuses it.
    assert reason(unlimited, 65.0, 1200.0) != "cycle_invalid"
    assert reason(limited, 65.0, 1200.0) == "condensing_temp_above_max"
    assert reason(limited, 65.0, 12000.0) == "condensing_temp_above_max"
    # A tenth of the second has no cycle either.
    assert reason(unlimited, 70.0, 1600.0) == "cycle_invalid"
    assert reason(limited, 70.0, 16000.0) == "cycle_invalid"
    # A tenth of the third discharges above T_dis_max.
    limited, unlimited = cls(ref="R32", hp_capacity=8000.0), cls(ref="R32", hp_capacity=8000.0, T_cond_max=None)
    assert reason(unlimited, 60.0, 24000.0, T_source=-10.0) == "cycle_invalid"  # no cycle
    assert reason(limited, 60.0, 2400.0, T_source=-10.0) == "discharge_temp_above_max"
    assert reason(limited, 60.0, 24000.0, T_source=-10.0) == "discharge_temp_above_max"


def _reason_rows(section: str) -> dict[str, list[str]]:
    """The rows of the one table of a section of raw reStructuredText: value -> its flattened cells."""
    (table,) = section.split(".. list-table::")[1:]
    rows = {}
    for chunk in table.split("\n    * - ")[1:]:
        label, *cells = chunk.split("\n      - ")
        rows[label.strip()] = [flat(cell).strip() for cell in cells]
    return rows


def test_the_curve_fit_gshp_reports_its_own_reasons_as_attributes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each row of the curve-fit GSHP's reasons, checked against a run that produces it."""
    from tmhp.cop import GSHP_EQFIT_DOMAIN

    raw = (DOCS / "results/failure-reasons.rst").read_text(encoding="utf-8")
    section = raw.split("Curve-fit GSHP (``GroundSourceHeatPumpEmpirical``)")[1].split("A request above a limit")[0]
    rows = _reason_rows(section)
    assert set(rows) == {"Value", "``outside_curve_domain``", "``not_converged``"}
    assert ":class: reason-index" in section  # the failure-reason lookup offers both values
    domain, unsettled = rows["``outside_curve_domain``"], rows["``not_converged``"]
    assert rows["Value"] == ["Means", "Result", "Next step"]
    assert domain[2] == (
        "Read ``failure_detail``: it names the mode, the variable (``w`` the entering air, ``x`` the entering "
        "water), its value and the fitted range. The entering water follows the borehole length, the ground "
        "temperature ``T_g`` and the load history; a change that brings a value above the range back inside can take "
        "one below it further out, so run again after each change. The entering air is ``T_a_room``, checked as "
        "dry-bulb in heating and as the wet-bulb at 50 % relative humidity in cooling. "
        "Otherwise use ``GroundSourceHeatPump``, which solves the refrigerant cycle instead of reading fitted curves."
    )
    assert unsettled[2] == (
        "Treat the step of the curve-fit model as unsolved, and report a condition that fails repeatedly."
    )
    assert domain[0].startswith("The entering air, or the entering water once it has converged, is outside")
    assert "fitted range of the EquationFit curves (``GSHP_EQFIT_DOMAIN`` in ``tmhp.cop``)" in domain[0]
    assert "``failure_detail`` names the variable and its value" in domain[0]
    assert domain[1].startswith("The unit is off for the step")
    assert unsettled[0].startswith("The loop fluid temperature did not settle against the borehole response")
    assert unsettled[1] == "The same off step as ``outside_curve_domain``."
    (iterations, tolerance) = _sentence(unsettled[0], "within {} iterations (to {} K at the borehole inlet)")
    source = inspect.getsource(GroundSourceHeatPumpEmpirical.system_update)
    match = re.search(r"max_iter, tol = (\d+), ([\d.e-]+)", source)
    assert match, "the loop-fluid iteration of system_update() has moved"
    assert int(iterations) == int(match.group(1)) and float(tolerance) == float(match.group(2))
    assert "abs(T_f_in - T_f_in_old) < tol" in source  # T_f_in: the fluid entering the borehole

    # The result cell of outside_curve_domain, with what it gives the two COPs and converged read off it.
    cell = re.fullmatch(
        r"The unit is off for the step: no heat, compressor or pump power, no load on the borehole, "
        r"``COP`` and ``COP_sys`` (\w+) and ``converged == (\w+)``\.",
        domain[1],
    )
    assert cell, domain[1]
    cop_word, converged_word = cell.groups()
    stated_cop = {"NaN": math.nan, "0": 0.0}[cop_word]
    stated_converged = {"True": True, "False": False}[converged_word]

    def off_step(model: GroundSourceHeatPumpEmpirical) -> tuple:
        """What the cell states, as the run gives it: heat, compressor and pump power, borehole load, COPs."""
        pump = model.exergy_bal["ground heat exchanger"]["in"]["E_pmp"]
        borehole = (model.q_b, model.Q_r_ghx)
        return (model.Q_iu, model.E_cmp, pump, borehole, model.COP, model.COP_sys, model.converged)

    def as_stated(state: tuple) -> None:
        heat, compressor, pump, borehole, cop, cop_sys, converged = state
        assert heat == 0.0 and compressor == 0.0 and pump == 0.0 and borehole == (0.0, 0.0), state
        for value in (cop, cop_sys):
            assert math.isnan(value) if math.isnan(stated_cop) else value == stated_cop, state
        assert converged is stated_converged, state

    # outside_curve_domain: room air above the heating curve's range.
    model = GroundSourceHeatPumpEmpirical(sim_hours=4, T_g=10.0)
    model.Q_r_iu, model.T0, model.T_a_room = -8000.0, 0.0, 30.0
    model.system_update()
    assert model.failure_reason == "outside_curve_domain"
    assert re.search(r"\bw=[\d.]+ outside the fitted range .*\(= 30\.00 °C\)", model.failure_detail or ""), (
        model.failure_detail
    )
    mode, variable, value = _curve_fit_detail(model.failure_detail, model.Q_r_iu)
    assert (mode, variable) == ("heating", "w") and value > GSHP_EQFIT_DOMAIN["heating"]["w"][1]
    domain_step = off_step(model)
    as_stated(domain_step)
    # A running step of the same model, for contrast: every quantity the cell names is then nonzero.
    model.T_a_room = 20.0
    model.system_update()
    assert model.failure_reason == "none" and model.converged
    assert model.Q_iu != 0.0 and model.E_cmp > 0.0 and model.q_b != 0.0 and model.COP > 0.0
    assert model.exergy_bal["ground heat exchanger"]["in"]["E_pmp"] > 0.0

    # not_converged: curves whose output alternates every call never let the loop settle.
    calls = []

    def alternating(T_a_K: float, T_w_K: float, y: float, mode: str) -> tuple[float, float]:
        calls.append(T_w_K)
        return (0.4, 0.5) if len(calls) % 2 else (1.2, 1.0)

    monkeypatch.setattr(gshp_empirical, "gshp_equation_fit_ratios", alternating)
    model = GroundSourceHeatPumpEmpirical(sim_hours=4, T_g=10.0)
    model.Q_r_iu, model.T0, model.T_a_room = -8000.0, 0.0, 20.0
    model.system_update()
    assert model.failure_reason == "not_converged" and model.failure_detail is None
    assert len(calls) == 1 + int(iterations)  # the entering-air check, then every iteration
    # "The same off step as outside_curve_domain".
    unsettled_step = off_step(model)
    as_stated(unsettled_step)
    assert repr(unsettled_step) == repr(domain_step)  # NaN-aware: the two off steps are the same
    assert not hasattr(model, "analyze_steady")


def _curve_fit_detail(detail: str, load_W: float) -> tuple[str, str, float]:
    """The mode, variable and value a curve-fit GSHP detail names (heating for a negative load).

    A detail must name the mode of the load, the variable, its value and the fitted range of that variable in that
    mode.
    """
    from tmhp.cop import GSHP_EQFIT_DOMAIN

    found = re.match(
        r"GSHP EquationFit \((cooling|heating)\): ([wx])=(\S+) outside the fitted range \[(\S+), (\S+)\]", detail
    )
    assert found, detail
    mode, variable, value, low, high = found.groups()
    assert (mode == "cooling") == (load_W > 0), detail
    assert (float(low), float(high)) == GSHP_EQFIT_DOMAIN[mode][variable], detail
    return mode, variable, float(value)


def _curve_fit_step(load_W: float, *, H_b: float = 150.0, T_g: float = 15.0, T_a_room: float = 20.0):
    """One step of the curve-fit GSHP (heating for a negative load); its reason, detail and the variable's value."""
    model = GroundSourceHeatPumpEmpirical(sim_hours=4, H_b=H_b, T_g=T_g)
    model.Q_r_iu, model.T0, model.T_a_room = load_W, 0.0, T_a_room
    model.system_update()
    detail = model.failure_detail or ""
    if not detail:
        return model.failure_reason, detail, None
    return model.failure_reason, detail, _curve_fit_detail(detail, load_W)[2]


def test_the_curve_fit_gshp_next_step_for_entering_water_outside_the_fit() -> None:
    """The same change brings an entering water above the range back inside and takes one below it further out.

    Cooling against a 5 °C ground: 16 kW on a 40 m borehole drives the water above the cooling fit, and 80 m
    brings it back inside; 1 kW on 40 m leaves it below the fit, and 150 m takes it further below.
    """
    from tmhp.cop import GSHP_EQFIT_DOMAIN

    low, high = GSHP_EQFIT_DOMAIN["cooling"]["x"]
    cold = {"T_g": 5.0, "T_a_room": 26.0}
    hot, detail, above = _curve_fit_step(16000.0, H_b=40.0, **cold)
    assert hot == "outside_curve_domain" and detail.startswith("GSHP EquationFit (cooling): x=") and above > high
    assert _curve_fit_step(16000.0, H_b=80.0, **cold)[0] == "none"
    light, detail, below = _curve_fit_step(1000.0, H_b=40.0, **cold)
    assert light == "outside_curve_domain" and detail.startswith("GSHP EquationFit (cooling): x=") and below < low
    longer, _, further = _curve_fit_step(1000.0, **cold)
    assert longer == "outside_curve_domain" and further < below


def test_the_curve_fit_gshp_checks_the_entering_air_as_dry_bulb_in_heating_and_wet_bulb_in_cooling() -> None:
    """A 15 °C room lies inside the heating fit as dry-bulb; in cooling its wet-bulb at 50 % RH is below the fit."""
    from CoolProp.HumidAirProp import HAPropsSI

    from tmhp.cop import GSHP_EQFIT_DOMAIN, GSHP_EQFIT_T_REF_K

    low = GSHP_EQFIT_DOMAIN["cooling"]["w"][0] * GSHP_EQFIT_T_REF_K - 273.15
    assert low < 15.0  # inside the range as a dry-bulb temperature
    assert _curve_fit_step(-3000.0, T_a_room=15.0)[0] == "none"
    reason, detail, w = _curve_fit_step(3000.0, T_a_room=15.0)
    assert reason == "outside_curve_domain" and detail.startswith("GSHP EquationFit (cooling): w=")
    wet_bulb = HAPropsSI("Twb", "T", 288.15, "RH", 0.5, "P", 101325.0)
    assert w * GSHP_EQFIT_T_REF_K == pytest.approx(wet_bulb, abs=3e-3)  # w is printed to five decimals
    assert abs(HAPropsSI("Twb", "T", 288.15, "RH", 0.4, "P", 101325.0) - wet_bulb) > 1.0  # 40 % would differ
    assert _curve_fit_step(3000.0, T_a_room=26.0)[0] == "none"


def test_the_operating_limit_totals_example_imports_tmhp() -> None:
    from tests.test_docs_examples import _rst_python_blocks

    blocks = _rst_python_blocks(DOCS / "results/failure-reasons.rst")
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
    names = _map_names()
    for quantity, term in (("eta_v", "eta-v"), ("eta_ov", "eta-ov"), ("f_loss", "f-loss")):
        assert glossary[term]["name"] == f"{SYMBOLS['md'][quantity]} ({names[quantity]})", term
        inputs = f"scroll compressor in {_map_inputs(quantity)}."
        assert inputs in flat(glossary[term]["def"]), term
    module = ce.__doc__ or ""
    assert "eta_v = m_dot / (rho_1 V N)" in module and "f_loss = Q_cmp_loss / E_cmp" in module
    committed = json.loads((DOCS / "_static/data/glossary.json").read_text(encoding="utf-8"))
    assert committed == glossary
