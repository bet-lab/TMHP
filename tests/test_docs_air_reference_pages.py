"""The reference-state and refrigerant pages say how a compressor is defined and where a machine is refused.

``docs/source/concepts/shared/compressor.rst`` describes the compressor as the
measured maps scaled by ``compressor_scale`` (no efficiency of a model's own)
and gives an unreachable rated capacity as its example of a failed reference
state. ``docs/source/concepts/refrigerant-and-coolprop.rst`` says where a
user-defined CoolProp mixture is refused. These tests keep the pages to what
the constructors do.
"""

from __future__ import annotations

import builtins
import csv
import inspect
import json
import re
import traceback
import typing
import warnings
from pathlib import Path

import pytest
from CoolProp.CoolProp import PropsSI

import tmhp
import tmhp.compressor_efficiency as compressor_efficiency
from tests._docs_figures import NUMBER
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import value as _value
from tmhp.compressor_efficiency import (
    COEFFICIENT_VERSION,
    MAP_TERMS,
    CompressorEfficiencies,
    map_eta_ov,
    map_eta_v,
    map_f_loss,
)
from tmhp.compressor_envelope import RATED_SPEED_SEARCH_MAX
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
#: The count a page writes as a word.
COUNTS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}

#: A figure that is not the tail of a longer one, and a whole word (a name, a refrigerant, a count).
FIGURE = r"(?<![\d.,−-])" + NUMBER
WORD = r"(?<![\w-])([A-Za-z][\w-]*)(?![\w-])"


def _read(text: str, template: str) -> list[str]:
    """The figures at the ``{}`` and the words at the ``{w}`` of ``template``, which ``text`` has exactly once."""
    parts = re.split(r"(\{w?\})", _flat(template))
    pattern = "".join(FIGURE if part == "{}" else WORD if part == "{w}" else re.escape(part) for part in parts)
    found = re.findall(pattern, _flat(text))
    assert len(found) == 1, f"on the page {len(found)} times, not once: {template!r}"
    return [found[0]] if isinstance(found[0], str) else list(found[0])


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


@pytest.fixture(scope="module")
def reference_page() -> str:
    return (DOCS / "concepts" / "shared" / "compressor.rst").read_text()


@pytest.fixture(scope="module")
def refrigerant_page() -> str:
    return (DOCS / "concepts" / "refrigerant-and-coolprop.rst").read_text()


@pytest.mark.parametrize("model", MODELS, ids=lambda cls: cls.__name__)
def test_a_model_takes_no_compressor_efficiency_of_its_own(model) -> None:
    """'A model takes no efficiencies of its own': only the scale of the maps is an argument."""
    parameters = inspect.signature(model.__init__).parameters
    assert "compressor_scale" in parameters
    assert not [name for name in parameters if name.startswith(EFFICIENCY_NAMES)], model.__name__


#: How the pages name a map's input, by the map function's argument, in the order of the pages.
#: Keyword form: a quoted ``pressure_ratio`` key would read as the renamed result key (test_result_key_names).
INPUT_NAMES = dict(
    pressure_ratio="the pressure ratio",
    rps="the shaft speed in rev/s",
    P_discharge="the discharge pressure",
    work="the isentropic work of 1 {m3} of suction gas",
)
#: The argument each symbol of the maps' terms is computed from (``p_c/n``: the discharge pressure and the speed).
SYMBOL_INPUTS = {"PR": "pressure_ratio", "n": "rps", "w": "work", "p_c": "P_discharge"}
INPUT_OF_THE_RATIO = SYMBOL_INPUTS["PR"]
#: The archive of the default maps: the measured points and the compressor they were measured on.
ARCHIVE = Path(__file__).resolve().parents[1] / "validation" / "coefficients" / COEFFICIENT_VERSION


def _inputs(function) -> set[str]:
    return set(inspect.signature(function).parameters)


def _listed(inputs: set[str]) -> str:
    assert inputs <= INPUT_NAMES.keys()
    return " and ".join(words for name, words in INPUT_NAMES.items() if name in inputs)


def _map_sentence(cubic_metre: str) -> str:
    """The sentences the pages give the maps' inputs in, written from the map functions themselves."""
    for quantity, function in (("eta_v", map_eta_v), ("eta_ov", map_eta_ov), ("f_loss", map_f_loss)):
        # A map takes exactly the inputs that its fitted terms are made of.
        symbols = set(re.findall(r"[A-Za-z]\w*", " ".join(MAP_TERMS[quantity])))
        assert {SYMBOL_INPUTS[symbol] for symbol in symbols} == _inputs(function), quantity
    # eta_ov reads the speed itself and the pressure ratio through its work and its discharge pressure, which is
    # how the refrigerant enters it.
    shared, own = _inputs(map_eta_v), _inputs(map_eta_ov) - _inputs(map_eta_v)
    assert shared == _inputs(map_f_loss) and shared - _inputs(map_eta_ov) == {INPUT_OF_THE_RATIO}
    return (
        "the volumetric efficiency ``eta_v``, the overall efficiency ``eta_ov`` (electrical input at the inverter) and "
        f"the heat-loss share ``f_loss``. Each depends on {_listed(shared)}. ``eta_ov`` also depends on the refrigerant "
        f"and its pressures, through {_listed(own)}."
    ).replace("{m3}", cubic_metre)


#: Where the maps are described: the count of maps, the points and the compressor they were fitted to.
MAPS = {
    "shared/compressor.rst": (
        "The compressor of every model is described by {w} maps fitted to {} measured points of one {} cm³ {w} "
        "scroll (:mod:`tmhp.compressor_efficiency`):"
    ),
    "AirSourceHeatPumpBoiler docstring": (
        "The compressor is described by the {w} maps of :mod:`tmhp.compressor_efficiency`, fitted to {} measured "
        "points of one {} cm3 {w} scroll:"
    ),
}
#: How each of the two writes the cubic metre.
CUBIC_METRE = {"shared/compressor.rst": "m³", "AirSourceHeatPumpBoiler docstring": "m3"}
#: Where the scaling is named: no efficiency of a model's own, the argument, its class, and the function that
#: fits a scale to a catalogue.
SCALING = {
    "shared/compressor.rst": (
        "No isentropic or electromechanical efficiency is defined. A model takes no efficiencies of its own: a target "
        "machine is matched by scaling the maps, with ``{w}`` (a :class:`~tmhp.compressor_efficiency.{w}`) or a "
        "scale fitted to a catalogue by :func:`tmhp.{w}`."
    ),
    "AirSourceHeatPumpBoiler docstring": (
        "No isentropic or electromechanical efficiency is defined, and the model takes no efficiencies of its own: a "
        "target machine is matched by scaling the maps, with ``{w}`` (a :class:`~tmhp.compressor_efficiency.{w}`) "
        "or a scale that :func:`tmhp.{w}` fits to a catalogue."
    ),
}


def _text(where: str, reference_page: str) -> str:
    return reference_page if where == "shared/compressor.rst" else inspect.getdoc(tmhp.AirSourceHeatPumpBoiler)


@pytest.mark.parametrize("where", list(MAPS))
def test_each_map_is_a_function_of_what_the_page_says(reference_page: str, where: str) -> None:
    # The sentence whole: the maps and the compressor, then each map's inputs as the map functions take them.
    sentence = MAPS[where] + " " + _map_sentence(CUBIC_METRE[where])
    count, points, displacement, ref = _read(_text(where, reference_page), sentence)
    # The maps the module defines are the quantities it fits, and the page counts them.
    defined = [
        name
        for name, function in vars(compressor_efficiency).items()
        if name.startswith("map_")
        and inspect.isfunction(function)
        and function.__module__ == compressor_efficiency.__name__
    ]
    assert sorted(defined) == sorted(f"map_{quantity}" for quantity in MAP_TERMS)
    assert COUNTS[count] == len(MAP_TERMS), where
    archive = json.loads((ARCHIVE / "coefficients.json").read_text())
    with (ARCHIVE / "ossorio_thesis_r290_134.csv").open() as rows:
        measured = sum(1 for _ in csv.DictReader(rows))
    assert _value(points) == archive["points"] == measured, where
    archived = re.fullmatch(r"(\d+) cm3/rev (\S+) scroll, .*", archive["compressor"])
    assert archived and (_value(displacement), ref) == (float(archived.group(1)), archived.group(2)), where


@pytest.mark.parametrize("where", list(SCALING))
def test_the_compressor_paragraph_names_the_scale_and_the_calibration(reference_page: str, where: str) -> None:
    argument, scale, calibration = _read(_text(where, reference_page), SCALING[where])
    # No efficiency is defined but the maps' quantities, and no model takes one.
    assert set(CompressorEfficiencies._fields) == set(MAP_TERMS)
    scale_class = getattr(compressor_efficiency, scale)
    for model in MODELS:  # each model takes the argument, annotated with the class the page names
        parameter = inspect.signature(model.__init__).parameters.get(argument)
        assert parameter, model.__name__
        assert not [name for name in inspect.signature(model.__init__).parameters if name.startswith(EFFICIENCY_NAMES)]
        annotation = parameter.annotation
        named = (
            re.findall(r"\w+", annotation)
            if isinstance(annotation, str)
            else [getattr(part, "__name__", "") for part in (annotation, *typing.get_args(annotation))]
        )
        assert scale_class.__name__ in named, (model.__name__, annotation)
    # The calibration fits that scale: it builds the machine from one.
    make_model = inspect.signature(getattr(tmhp, calibration)).parameters["make_model"]
    assert f"[{scale_class.__name__}]" in str(make_model.annotation)


#: Where the heating of the suction gas inside the shell sits (#171), with the density it would take off again.
SHELL_HEATING = (
    "State 1 is the gas at the compressor inlet, with the superheat it has at the evaporator outlet "
    "(``dT_superheat``): no heat is taken up in the suction line. In a compressor whose suction gas cools the motor, "
    "the gas warms further inside the shell before it reaches the compression chamber. The maps already contain that "
    "heating. ``rho_1``, ``h_1`` and ``h_2s`` of each fitted point are those at the measured suction temperature, so "
    "the flow lost because the gas in the chamber is thinner is part of ``eta_v``, and the extra work is part of "
    "``eta_ov``. Adding the heating to ``dT_superheat`` would count it twice: for {w} evaporating at {} °C, {} K of "
    "superheat instead of {} K lowers the density by {} %, and ``eta_v`` already has the flow lost that way."
)


def test_the_shell_heating_is_in_the_maps_and_not_in_the_superheat(reference_page: str) -> None:
    ref, evaporating, warmer, colder, drop = _read(reference_page, SHELL_HEATING)

    def density(superheat: str) -> float:
        T_evap_K = _value(evaporating) + 273.15
        pressure = PropsSI("P", "T", T_evap_K, "Q", 1, ref)
        return PropsSI("D", "P", pressure, "T", T_evap_K + _value(superheat), ref)

    _quotes(drop, 100.0 * (1.0 - density(warmer) / density(colder)), "shared/compressor.rst, density lost to 20 K")
    # Each fitted point reads its inlet state at the measured suction temperature, not at the evaporator's.
    compressor = json.loads((ARCHIVE / "coefficients.json").read_text())["compressor"]
    displacement = float(compressor.split(" cm3/rev")[0])
    with (ARCHIVE / "ossorio_thesis_r290_134.csv").open() as rows:
        measured = {row["point_id"]: row for row in csv.DictReader(rows)}
    with (ARCHIVE / "points.csv").open() as rows:
        fitted = {row["point_id"]: float(row["eta_v"]) for row in csv.DictReader(rows)}
    assert set(fitted) == set(measured)
    for name, row in measured.items():
        pressure = PropsSI("P", "T", float(row["Tevap_C"]) + 273.15, "Q", 1, "R290")
        rho_1 = PropsSI("D", "P", pressure, "T", float(row["Tsuc_C"]) + 273.15, "R290")
        swept = rho_1 * displacement * 1e-6 * float(row["speed_rps"])
        assert fitted[name] == pytest.approx(float(row["mdot_g_s"]) * 1e-3 / swept, rel=1e-6), name
    # The cycle's inlet state has the superheat of the evaporator outlet.
    model = tmhp.AirSourceHeatPumpBoiler()
    row = model.analyze_steady(T_tank_w=50.0, T0=7.0, Q_ref_tank=model.hp_capacity, return_dict=True)
    assert row["T_ref_cmp_in [°C]"] - row["T_ref_evap_sat [°C]"] == pytest.approx(row["dT_ref_superheat [K]"], abs=1e-6)


#: What an explicit rated speed leaves the reference solve, with the default boiler's figures.
GIVEN_SPEED = (
    "With an explicit ``rps_rated`` and no ``m_dot_ref_rated``, the reference state is solved as it is without one: "
    "the speed that delivers ``hp_capacity`` at the rating condition is searched for, and ``m_dot_ref_rated`` is the "
    "mass flow at that speed. ``rps_rated`` stays as given and does not enter that solve, so the derived mass flow "
    "does not depend on it: the default ``AirSourceHeatPumpBoiler`` solves {} rev/s and {} kg/s, and with "
    "``rps_rated`` {} or {} rev/s its ``m_dot_ref_rated`` is the same {} kg/s. Where that state cannot be solved, "
    "``m_dot_ref_rated`` stays ``None`` and a ``RuntimeWarning`` says why."
)


def test_an_explicit_rated_speed_leaves_the_rated_mass_flow_to_the_solved_state(reference_page: str) -> None:
    solved_speed, solved_flow, *given, same_flow = _read(reference_page, GIVEN_SPEED)
    default = tmhp.AirSourceHeatPumpBoiler()
    _quotes(solved_speed, default.rps_rated, "shared/compressor.rst, solved rated speed")
    _quotes(solved_flow, default.m_dot_ref_rated, "shared/compressor.rst, solved rated mass flow")
    assert len({_value(speed) for speed in given}) == 2
    for speed in given:
        model = tmhp.AirSourceHeatPumpBoiler(rps_rated=_value(speed))
        assert model.rps_rated == _value(speed)
        assert model.m_dot_ref_rated == pytest.approx(default.m_dot_ref_rated, rel=1e-12), speed
        _quotes(same_flow, model.m_dot_ref_rated, f"shared/compressor.rst, rated mass flow at {speed} rev/s")
    # A state that cannot be solved: the mass flow is left unset, with a warning.
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        unsolved = tmhp.AirSourceHeatPumpBoiler(ref="R600a", V_cmp_ref=45e-6, rps_rated=60.0)
    assert unsolved.m_dot_ref_rated is None
    assert any(issubclass(w.category, RuntimeWarning) and "m_dot_ref_rated" in str(w.message) for w in caught)


#: The first way a reference state fails, with its example: a fluid on another refrigerant's displacement.
UNREACHABLE = (
    "With ``{w}`` omitted, the constructor raises :class:`tmhp.reference_state.{w}` (a ``{w}``) whose message starts "
    "with ``{w}`` when * the speed needed is outside ``[rps_min, rps_max]`` (``[rps_min, {}]`` when ``rps_max`` is "
    "omitted), as with a displacement that does not match the capacity or the refrigerant;"
)
UNREACHABLE_EXAMPLE = (
    "**Displacement.** {w} has a low pressure and needs a large displacement. On the 45 cm³ of an {w} machine, "
    '``AirSourceHeatPumpBoiler(ref="{w}", V_cmp_ref=45e-6)`` delivers at most {} W of its {} kW at the speeds the '
    "search samples from ``rps_min``, {} rev/s, to {} rev/s. With ``rps_max={}`` it reaches {} kW at {} rev/s and "
    "builds. The default displacement follows the refrigerant: a machine with {} cm³/rev for {w} builds too."
)


def test_an_unreachable_rated_capacity_is_refused(reference_page: str) -> None:
    (
        omitted,
        error,
        base,
        prefix,
        search_max,
        fluid,
        machine,
        called,
        most,
        capacity,
        lowest,
        highest,
        wider,
        reached_capacity,
        speed,
        default,
        built,
    ) = [*_read(reference_page, UNREACHABLE), *_read(reference_page, UNREACHABLE_EXAMPLE)]
    assert omitted == "rps_rated"
    assert error == ReferenceStateError.__name__ and issubclass(ReferenceStateError, getattr(builtins, base))
    assert _value(search_max) == _value(highest) == RATED_SPEED_SEARCH_MAX  # the rated speed is solved up to it
    assert fluid == called == built, (fluid, called, built)  # one fluid throughout the example
    # The default capacity: the call gives none.
    assert inspect.signature(tmhp.AirSourceHeatPumpBoiler.__init__).parameters["hp_capacity"].default == (
        1000.0 * _value(capacity)
    )
    # 45 cm3/rev is the default displacement of the machine the page names.
    assert tmhp.AirSourceHeatPumpBoiler(ref=machine).V_cmp_ref == pytest.approx(45e-6, rel=0.01)
    with pytest.raises(ReferenceStateError, match=rf"^{re.escape(prefix)}\b") as refused:
        tmhp.AirSourceHeatPumpBoiler(ref=called, V_cmp_ref=45e-6)
    reached = float(str(refused.value).split("(at most ")[1].split(" W)")[0])
    _quotes(most, reached, "shared/compressor.rst, the most the machine on another displacement delivers")
    # The speeds sampled: from the default rps_min to the search bound.
    assert f"rps_min={_value(lowest):g} .. rps_max={_value(highest):g}" in str(refused.value)
    assert tmhp.AirSourceHeatPumpBoiler(ref=machine).rps_min == _value(lowest)
    # A wider speed range reaches the capacity.
    wide = tmhp.AirSourceHeatPumpBoiler(ref=called, V_cmp_ref=45e-6, rps_max=_value(wider))
    assert wide.hp_capacity == 1000.0 * _value(reached_capacity)
    _quotes(speed, wide.rps_rated, "shared/compressor.rst, rated speed on the wider range")
    _quotes(
        default, tmhp.AirSourceHeatPumpBoiler(ref=built).V_cmp_ref * 1e6, "shared/compressor.rst, default displacement"
    )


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
        # The condition the failures below were measured under.
        "User-defined ``HEOS::`` mixtures. With the reference state left to be solved (``rps_rated`` and "
        "``m_dot_ref_rated`` omitted), construction fails in one of two ways.",
        # Default displacement: each mixture with its own message.
        "With the default compressor displacement, every model raises CoolProp's ``ValueError`` while it estimates "
        "the displacement at the rating point (:func:`tmhp.default_inputs.estimate_displacement`), whatever "
        f"``T_cond_max`` is: ``{CRITICAL}`` for ``{NO_CRITICAL_POINT}``, whose critical point CoolProp does not "
        f"evaluate, and ``{ENVELOPE}`` for ``{NO_ENVELOPE}``.",
        # Displacement given.
        f"With ``V_cmp_ref`` given, ``{NO_CRITICAL_POINT}`` fails with the same ``Tcrit`` error and "
        f"``{NO_ENVELOPE}`` raises TMHP's own ``ValueError``, ``{NO_LIMIT}``.",
        # And no condensing limit.
        f"With ``T_cond_max=None`` as well, ``{NO_ENVELOPE}`` makes the space-conditioning models "
        f"({_names(HEAT_PUMPS)}) raise :class:`~tmhp.reference_state.ReferenceStateError` "
        f"(``reference_capacity_inconsistent``), and the boiler constructors ({_names(BOILERS)}) run for more than a "
        "minute without returning.",
    ],
    ids=["condition", "default displacement", "displacement given", "no condensing limit"],
)
def test_the_page_names_each_mixture_with_its_message(refrigerant_page: str, sentence: str) -> None:
    assert sentence in _flat(refrigerant_page)
    assert set(HEAT_PUMPS) | set(BOILERS) == set(MODELS)


#: The reference state given: the inputs the page names, and the points tried with each air-source model.
GIVEN_STATE = dict(ref=NO_ENVELOPE, V_cmp_ref=45e-6, T_cond_max=None, rps_rated=60.0, m_dot_ref_rated=0.04)
GIVEN_STATE_TEXT = (
    "With both given, the constructor does not solve the reference state. "
    f"``{NO_ENVELOPE}`` with ``V_cmp_ref=45e-6``, ``T_cond_max=None``, ``rps_rated=60`` and "
    "``m_dot_ref_rated=0.04`` then builds every model, and ``analyze_steady`` of ``AirSourceHeatPump`` (cooling and "
    'heating) and of ``AirSourceHeatPumpBoiler`` returns the off row, with ``failure_reason == "cycle_invalid"``, at '
    "each of the three points tried for each."
)
POINTS_TRIED = {
    tmhp.AirSourceHeatPump: [
        dict(Q_r_iu=3000.0, T0=35.0, T_a_room=27.0, return_dict=True),
        dict(Q_r_iu=-2000.0, T0=2.0, T_a_room=20.0, return_dict=True),
        dict(Q_r_iu=-1500.0, T0=15.0, T_a_room=20.0, return_dict=True),
    ],
    tmhp.AirSourceHeatPumpBoiler: [
        dict(T_tank_w=35.0, T0=15.0, Q_ref_tank=4000.0),
        dict(T_tank_w=45.0, T0=2.0, Q_ref_tank=8000.0),
        dict(T_tank_w=30.0, T0=20.0, Q_ref_tank=3000.0),
    ],
}


def test_with_the_reference_state_given_every_model_builds(refrigerant_page: str) -> None:
    assert GIVEN_STATE_TEXT in _flat(refrigerant_page)
    for model in MODELS:
        built = model(**GIVEN_STATE)
        assert built.reference_state is None, model.__name__  # nothing was solved


@pytest.mark.parametrize("model", list(POINTS_TRIED), ids=lambda cls: cls.__name__)
def test_with_the_reference_state_given_no_point_runs(model) -> None:
    built = model(**GIVEN_STATE)
    for point in POINTS_TRIED[model]:
        row = built.analyze_steady(**point)
        assert row["failure_reason"] == "cycle_invalid" and not row["hp_is_on"], point
        assert row["E_tot [W]"] == 0.0, point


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
    """The boilers' constructors run for more than a minute here, so only the heat pumps are run."""
    with pytest.raises(ReferenceStateError, match=r"^reference_capacity_inconsistent"):
        model(ref=NO_ENVELOPE, V_cmp_ref=45e-6, T_cond_max=None)


def _frames(refused: pytest.ExceptionInfo) -> str:
    return " ".join(frame.name for frame in traceback.extract_tb(refused.tb))
