"""Guard documentation claims that mirror public model boundaries."""

import hashlib
import re
import warnings
from pathlib import Path

import numpy as np
import pytest
import yaml

from tests._docs_figures import failure_reason_entries
from tests._renamed_result_keys import RENAMED_RESULT_KEYS
from tests._result_key_tables import RESULT_KEYS_PAGE, entries, meaning_of, result_keys, system_parts
from tmhp import (
    AirSourceHeatPump,
    AirSourceHeatPumpBoiler,
    GroundSourceHeatPump,
    GroundSourceHeatPumpBoiler,
    WaterSourceHeatPumpBoiler,
)
from tmhp.min_capacity import BELOW_MIN_CAPACITY, MIN_CAPACITY_KEY
from tmhp.operating_limits import LIMITS

REPO_ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (REPO_ROOT / relative).read_text(encoding="utf-8")


def test_model_family_matrix_matches_public_time_boundaries() -> None:
    text = _read("docs/source/models/index.rst")

    assert "AirSourceHeatPumpBoiler" in text
    assert "``analyze_steady()``, ``analyze_dynamic()`` and ``step()``" in text
    assert "The GSHPB has no point-state ``step()``" in " ".join(text.split())
    assert "WaterSourceHeatPumpBoiler" in text
    assert "``Q_r_iu > 0`` cooling, ``Q_r_iu < 0`` heating" in text

    boiler = AirSourceHeatPumpBoiler()
    inputs = {"n": 0, "current_time_s": 0, "T0": 15, "dV_mix_w_out": 0, "T_sup_w": 10, "T_sur": 20}
    _, row = boiler.step(boiler.make_initial_state(45), inputs, 60)
    assert "hp_is_on" in row
    with pytest.raises(NotImplementedError, match="analyze_dynamic"):
        GroundSourceHeatPumpBoiler().step(None, inputs, 60)
    assert "Only ASHPB supports `step()`" in _read("README.md")
    assert "step" not in WaterSourceHeatPumpBoiler.__dict__
    assert "step" not in AirSourceHeatPump.__dict__
    assert "step" not in GroundSourceHeatPump.__dict__


def test_docs_do_not_claim_unreleased_water_source_space_conditioning() -> None:
    docs = "\n".join(
        [
            _read("README.md"),
            _read("docs/source/index.rst"),
            _read("docs/source/models/index.rst"),
            _read("docs/source/concepts/cycle-architecture.rst"),
            _read("docs/source/_static/source_sink_matrix.svg"),
        ]
    )

    assert "There is no water-source space-conditioning model." in docs
    assert "air, water, and ground source sides paired with DHW" not in docs
    assert "Every model in TMHP is the same closed refrigerant cycle" not in docs


# --- Result-key dictionary (docs/source/results/result-keys.rst) ---------------
#
# Every key a released family returns with its default options has to be named
# on that page with the right method. The check covers one default
# machine per family, a handful of steady points (running, off, below the minimum
# speed, above the maximum) and three dynamic steps. A key that only a rarer path
# produces is caught by the collection script the page was written from, not here.


def _space_results(model) -> tuple[set[str], set[str]]:
    capacity = model.hp_capacity
    steady: set[str] = set()
    for load in (-0.5 * capacity, -0.03 * capacity, -2.5 * capacity, 0.5 * capacity, 0.0):
        steady |= set(
            model.analyze_steady(Q_r_iu=load, T0=2.0 if load <= 0 else 35.0, T_a_room=20.0 if load <= 0 else 27.0)
        )
    frame = model.analyze_dynamic(
        simulation_period_sec=1800,
        dt_s=600,
        Q_r_iu_schedule=np.array([-0.5 * capacity, 0.0, -0.03 * capacity]),
        T0_schedule=np.full(3, 2.0),
    )
    return steady, set(frame.columns)


def _boiler_results(model, source: dict) -> tuple[set[str], set[str]]:
    capacity = model.hp_capacity
    steady: set[str] = set()
    for load in (0.6 * capacity, 0.03 * capacity, 2.5 * capacity, 0.0):
        steady |= set(model.analyze_steady(T_tank_w=45.0, Q_ref_tank=load, **source))
    frame = model.analyze_dynamic(
        simulation_period_sec=1800,
        dt_s=600,
        T_tank_w_init_C=50.0,
        dhw_usage_schedule=np.array([1.0e-4, 0.0, 0.0]),
        T0_schedule=np.full(3, 7.0),
    )
    return steady, set(frame.columns)


_RESULT_KEY_CASES = {
    "ASHP": lambda: _space_results(AirSourceHeatPump()),
    "GSHP": lambda: _space_results(GroundSourceHeatPump()),
    "ASHPB": lambda: _boiler_results(AirSourceHeatPumpBoiler(), {"T0": 7.0}),
    "GSHPB": lambda: _boiler_results(GroundSourceHeatPumpBoiler(), {"T_source": 10.0}),
    "WSHPB": lambda: _boiler_results(WaterSourceHeatPumpBoiler(), {"T_source": 10.0}),
}


@pytest.mark.parametrize("family", sorted(_RESULT_KEY_CASES))
def test_every_result_key_is_in_the_result_key_dictionary(family: str) -> None:
    """Each model filter must surface every output its model actually returns."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        steady, dynamic = _RESULT_KEY_CASES[family]()

    assert len(steady) > 50 and len(dynamic) > 50, "the probe returned too little to mean anything"
    for mode, keys in (("s", steady), ("d", dynamic)):
        documented = result_keys(family, mode)
        assert not keys - documented, f"{family} ({mode}) missing from {RESULT_KEYS_PAGE}: {sorted(keys - documented)}"
        unexpected = (documented & (steady | dynamic)) - keys
        if family == "ASHPB" and mode == "d":
            unexpected.discard("tank_level [-]")  # Only present in variable-level runs, exercised below.
        assert not unexpected, f"{family} ({mode}) promises unavailable keys: {sorted(unexpected)}"
    # Renamed keys are gone, not aliased (#96, round 5; tests/test_result_key_names.py).
    old = sorted((steady | dynamic) & set(RENAMED_RESULT_KEYS))
    assert not old, f"{family} still returns renamed result keys: {old}"


def test_a_result_key_stands_in_one_place_with_the_models_that_report_it() -> None:
    current = [(name, entry) for entry in entries() if not entry.former for name in entry.names]
    names = [name for name, _ in current]
    assert len(names) == len(set(names)), sorted(name for name in set(names) if names.count(name) > 1)
    assert not [name for name, entry in current if not entry.models or not entry.meaning]
    assert not [entry.names for entry in entries() if entry.former and not entry.models]


#: The parts each model has. The outdoor and the indoor unit change roles between heating and cooling, not places.
_CYCLE = {"machine", "compressor", "expansion"}
_LOOP = _CYCLE | {"loop", "source-hx"}
_TANK = {"tank-hx", "tank", "draw"}
_PARTS = {
    "ASHP": _CYCLE | {"outdoor", "indoor", "room"},
    "GSHP": _LOOP | {"boreholes", "indoor", "room"},
    "ASHPB": _CYCLE | {"outdoor"} | _TANK,
    "GSHPB": _LOOP | {"boreholes"} | _TANK,
    "WSHPB": _LOOP | {"source-coil"} | _TANK,
}


@pytest.mark.parametrize("family", _PARTS)
def test_every_result_key_belongs_to_a_part_the_machine_has(family: str) -> None:
    """The lookup of the page offers a model's parts, and each of them finds a key."""
    source, demand = system_parts.FAMILIES[family]
    for heating in (True, False) if demand == "room" else (True,):
        found = {
            key: system_parts.part_of_result(key, source=source, demand=demand, heating=heating)
            for key in result_keys(family)
        }
        assert {key: part for key, part in found.items() if part not in _PARTS[family]} == {}
        assert set(found.values()) == _PARTS[family]
    assert set().union(*_PARTS.values()) == set(system_parts.PART_NAMES)


@pytest.mark.parametrize("family", ["ASHPB", "GSHPB", "WSHPB"])
def test_the_lookup_files_a_step_start_with_the_tank_and_the_make_up_with_the_tap(family: str) -> None:
    source, demand = system_parts.FAMILIES[family]
    keys = result_keys(family)
    parts = {key: system_parts.part_of_result(key, source=source, demand=demand) for key in keys}
    starts = {key for key in keys if "_start [" in key}
    assert {"T_tank_w_start [°C]", "tank_level_start [-]"} <= starts
    assert {parts[key] for key in starts} == {"tank"}
    assert {parts[key] for key in ("T_sup_w [°C]", "T_makeup_w [°C]", "X_feed_w [W]") if key in keys} == {"draw"}


def test_result_key_dictionary_names_the_keys_callers_branch_on() -> None:
    documented = result_keys()
    for key in (
        "failure_reason",
        "capacity_clamped",
        "capacity_binding",
        "runtime_fraction [-]",
        "Q_request [W]",
        "Q_unmet [W]",
        "Q_min [W]",
        "Q_dhw_request [W]",
        "Q_dhw_unmet [W]",
        "failure_detail",
    ):
        assert key in documented, key


def test_ground_flow_and_pump_speed_ratios_are_what_the_dictionary_says_off_failed_and_running() -> None:
    """``ground_flow_ratio`` and ``pump_speed_ratio`` of a running row, off rows and failed coupled points.

    A GSHP whose ground exchanger is far too small (UA 40 W/K) cannot deliver 4 kW of heating: with the default
    constant flow the row is an ordinary off row; with a prescribed flow, or with a pump map, the coupled
    ground-flow solve finds no flow that runs it, and the row keeps the pump speed of the diagnostic row it
    reports (NaN without a pump map, the map's speed at the candidate flow with one). Each setting the page names,
    alone, makes that solve run; the pump map alone uses a head curve that stays inside its catalogue without the
    auxiliary loss. A mapped GSHPB below its minimum speed at a prescribed 24 L/min keeps the map's speed at that
    flow, two thirds of the reference, which is not the speed at the reference flow. A GSHPB asked for a tank
    against a -40 °C loop at a prescribed flow fails on the pressure ratio with no diagnostic row: speed 0. Points
    the solve finds but a limit checked after it turns off (the loop liquid below its limit, a GSHPB condensing
    above its maximum) are ordinary off rows: 0 and 0, with and without a pump map. A default GSHP runs the request
    without a pump map.
    """
    from tests.test_pump_performance_map import PARAMETERS
    from tmhp.ground_loop import ground_flow_state

    assert meaning_of("ground_flow_ratio") == (
        "Loop flow over the rated flow ``ground_flow_ref_lpm``. When the unit is off: NaN when the coupled "
        "ground-flow solve (:doc:`/concepts/shared/ground-flow`) finds no flow that runs the requested point; 0 "
        "otherwise, also when the solve finds one and a limit checked after it (the loop-liquid freezing limit, for "
        "example) turns the unit off. The coupled solve runs for a prescribed ``ground_flow_lpm`` and whenever the "
        "loop leaves its default: ``optimal_power`` control, variable UA or borehole resistance, the hydraulic pump "
        "or a pump map, ``dp_aux_ref`` above zero, or a constant flow other than ``ground_flow_ref_lpm``."
    )
    assert meaning_of("pump_speed_ratio") == (
        "The pump map's speed fraction at the operating point (``pump_map``, with the hydraulic pump model); NaN "
        "for a running unit without a pump map. When the unit is off: 0, except when the coupled ground-flow solve "
        "finds no flow that runs the requested point: then the value of the diagnostic row it reports (NaN, 0 or a "
        "speed fraction)."
    )
    request = {"Q_r_iu": -4000.0, "T0": 0.0, "T_a_room": 20.0, "T_bhe_wall": 10.0}
    mapping = {"pump_map": PARAMETERS, "ground_flow_ref_lpm": 36.0, "dp_aux_ref": 200000.0}
    map_alone = {"pump_map": PARAMETERS | {"head_coefficients": [40, 0, -1, 0, 0, 0]}, "ground_flow_ref_lpm": 36.0}
    hot_tank = {"T_tank_w": 75.0, "T_source": 10.0, "Q_ref_tank": 4000.0, "ground_flow_lpm": 24.0}
    cold_wall = request | {"T_bhe_wall": -10.0}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        # A 40 W/K evaporator; the condenser keeps its default LMTD (a value given for one role alone sizes both).
        small = GroundSourceHeatPump(LMTD_ground_evap_rated=100.0, LMTD_ground_cond_rated=5.0)
        off = small.analyze_steady(**request)
        prescribed = small.analyze_steady(**request, ground_flow_lpm=12.0)
        mapped_models = [
            GroundSourceHeatPump(LMTD_ground_evap_rated=100.0, LMTD_ground_cond_rated=5.0, **mapping),
            GroundSourceHeatPump(LMTD_ground_evap_rated=100.0, LMTD_ground_cond_rated=5.0, **map_alone),
            GroundSourceHeatPumpBoiler(**mapping),
        ]
        mapped = [
            mapped_models[0].analyze_steady(**request),
            mapped_models[1].analyze_steady(**request),
            mapped_models[2].analyze_steady(T_tank_w=50.0, T_source=10.0, Q_ref_tank=200.0, ground_flow_lpm=24.0),
        ]
        settings = (
            {"ground_flow_control": "optimal_power"},
            {"variable_ground_hx_UA": True},
            {"variable_Rb": True},
            {"hydraulic_pump": True},
            {"dp_aux_ref": 200000.0},
            {"ground_flow_constant_lpm": 14.0},
        )
        coupled = [
            GroundSourceHeatPump(LMTD_ground_evap_rated=100.0, LMTD_ground_cond_rated=5.0, **one).analyze_steady(
                **request
            )
            for one in settings
        ]
        refused = GroundSourceHeatPumpBoiler().analyze_steady(
            T_tank_w=40.0, T_source=-40.0, Q_ref_tank=4000.0, ground_flow_lpm=24.0
        )
        limited = [
            GroundSourceHeatPump().analyze_steady(**cold_wall, ground_flow_lpm=12.0),
            GroundSourceHeatPump(**mapping).analyze_steady(**cold_wall),
            GroundSourceHeatPumpBoiler().analyze_steady(**hot_tank),
            GroundSourceHeatPumpBoiler(**mapping).analyze_steady(**hot_tank),
        ]
        running = GroundSourceHeatPump().analyze_steady(**request)
    assert not off["hp_is_on"] and off["failure_reason"] != "none"
    assert off["ground_flow_ratio"] == 0.0 and off["pump_speed_ratio"] == 0.0
    for row in (prescribed, refused, *mapped, *coupled):
        assert not row["hp_is_on"] and row["failure_reason"] != "none" and np.isnan(row["ground_flow_ratio"])
    assert np.isnan(prescribed["pump_speed_ratio"])
    assert mapped[2]["failure_reason"] == "compressor_min_speed"
    assert mapped[2]["candidate_ground_flow_ratio"] == pytest.approx(24.0 / 36.0, rel=1e-12)
    reference_speed = ground_flow_state(mapped_models[2]._ground_settings, 1.0)["pump_speed_ratio"]
    assert mapped[2]["pump_speed_ratio"] == pytest.approx(0.476298, rel=1e-5)
    assert reference_speed == pytest.approx(0.697167, rel=1e-5)
    for model, row in zip(mapped_models, mapped, strict=True):
        diagnostic = ground_flow_state(model._ground_settings, row["candidate_ground_flow_ratio"])
        assert 0.0 < row["pump_speed_ratio"] < 1.0 and row["E_pmp [W]"] == 0.0
        assert row["pump_speed_ratio"] == pytest.approx(diagnostic["pump_speed_ratio"], rel=1e-9)
    assert refused["failure_reason"] == "pressure_ratio_limit" and refused["pump_speed_ratio"] == 0.0
    reasons = ["source_fluid_freezing"] * 2 + ["condensing_temp_above_max"] * 2
    for row, reason in zip(limited, reasons, strict=True):
        assert not row["hp_is_on"] and row["failure_reason"] == reason
        assert row["ground_flow_ratio"] == 0.0 and row["pump_speed_ratio"] == 0.0
    assert running["hp_is_on"] and running["ground_flow_ratio"] == pytest.approx(1.0)
    assert np.isnan(running["pump_speed_ratio"])


def test_failure_reasons_has_one_entry_for_each_limit_and_reports_the_speed_floor() -> None:
    """The shared minimum-speed result must not be hidden by a ground-only definition."""
    entries = failure_reason_entries()
    # The entries cover the result rows' values, the two the curve-fit GSHP sets as attributes and, in a fold of
    # their own, the limits that only reduce a duty.
    curve_fit = {"outside_curve_domain", "not_converged"}
    reduced_only = {limit.binding for limit in LIMITS if not limit.reason}
    reasons = {limit.reason for limit in LIMITS if limit.reason}
    assert entries.keys() == {"none"} | reasons | curve_fit | reduced_only
    # LIMITS has no words for these: the entry gives the meaning and the next step itself.
    for reason in {"none"} | curve_fit:
        assert len(entries[reason].paragraphs) == 2, reason
    floor = entries[BELOW_MIN_CAPACITY]
    assert floor.models == "All five models"
    (limit,) = [limit for limit in LIMITS if limit.reason == BELOW_MIN_CAPACITY]
    assert MIN_CAPACITY_KEY in limit.meaning and f"``{MIN_CAPACITY_KEY}``" in " ".join(floor.paragraphs)


@pytest.mark.parametrize(
    ("family", "model"),
    [("ASHPB", AirSourceHeatPumpBoiler), ("GSHPB", GroundSourceHeatPumpBoiler), ("WSHPB", WaterSourceHeatPumpBoiler)],
)
def test_variable_tank_level_adds_documented_dynamic_columns(family, model):
    """The default air-source run alone omits the tank level. Unmet flow needs a variable level in every boiler."""
    documented = result_keys(family, "d")
    for options in ({}, {"tank_always_full": False}, {"prevent_simultaneous_flow": True}):
        frame = model(**options).analyze_dynamic(600, 600, 50.0, [1e-5], [10.0])
        assert ("tank_level [-]" in frame) == (family != "ASHPB" or bool(options))
        assert ("dV_mix_w_out_unmet [m3/s]" in frame) == bool(options)
        assert set(frame.columns) <= documented


def _flat(relative: str) -> str:
    return re.sub(r"\s+", " ", _read(relative))


def test_the_configuration_tutorial_sends_defaults_to_the_constructor_tables() -> None:
    """Defaults are in the API constructor tables and the sizing page, not in the model-choice page."""
    text = _flat("docs/source/tutorials/configuration-results.rst")
    assert ":doc:`/models/index` for defaults" not in text
    assert (
        "Each model's API page gives every constructor argument under its current name with its default, unit and "
        "meaning; for the boiler above, see :meth:`~tmhp.AirSourceHeatPumpBoiler.__init__`."
    ) in text
    assert ":doc:`/getting-started/minimal-input` gives the default capacity, refrigerant and rating point" in text


def _sizing_rows() -> dict[str, list[str]]:
    """The cells of each family's row in the "What you give" table of the sizing page, by class name."""
    page = _read("docs/source/getting-started/minimal-input.rst")
    table = page[page.index("What you give") : page.index("The room load ``Q_r_iu``")]
    rows = re.split(r"^    \* - ", table, flags=re.MULTILINE)[2:]
    cells = [[re.sub(r"\s+", " ", c).strip() for c in re.split(r"^      - ", row, flags=re.MULTILINE)] for row in rows]
    return {re.search(r"~tmhp\.(\w+)", row[0]).group(1): row for row in cells}


@pytest.mark.parametrize(
    "model",
    [
        AirSourceHeatPump,
        GroundSourceHeatPump,
        AirSourceHeatPumpBoiler,
        GroundSourceHeatPumpBoiler,
        WaterSourceHeatPumpBoiler,
    ],
)
def test_the_sizing_page_gives_each_family_its_default_capacity_refrigerant_and_rating_point(model) -> None:
    """The page the tutorial sends readers to for defaults quotes the constructor's and the rating table's."""
    from tmhp.reference_state import RATING_STANDARDS

    row = _sizing_rows()[model.__name__]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        machine = model()
    assert f"({machine.hp_capacity / 1000:g} kW, {machine.ref})" in row[0]
    rating = RATING_STANDARDS[model._RATING_FAMILY][model._RATING_DEFAULT_MODE]
    # "ISO 5151:2017 T1 cooling (outdoor 35 °C DB, indoor 27 °C DB)" -> "ISO 5151 T1 cooling: outdoor 35 °C, ...".
    designation, _, conditions = rating.standard.partition(" (")
    designation = re.sub(r"(?:-2)?:\d{4}", "", designation)
    if model in (AirSourceHeatPump, GroundSourceHeatPump):
        assert row[1] == f"{designation}: {conditions.rstrip(')').replace(' DB', '')}"
        temperatures = [float(t) for t in re.findall(r"(-?\d+(?:\.\d+)?) °C", row[1])]
        assert temperatures == [rating.source_T_C, rating.load_T_C]
    else:
        # The boilers' cell is the designation alone, "EN 14511 A7/W55": source and leaving water.
        assert row[1] == designation
        source, leaving = re.fullmatch(r"EN 14511 [ABW](-?\d+)/W(\d+)", row[1]).groups()
        assert (float(source), float(leaving)) == (rating.source_T_C, rating.load_T_C)


def test_the_results_entry_names_the_hot_water_shortfall_and_its_run_totals() -> None:
    """The keys, the warning and the totals the Results entry names are the ones a boiler run gives."""
    import pandas as pd

    import tmhp
    from tmhp.dhw import DHWUnmetWarning

    text = _flat("docs/source/results/index.rst")
    assert "**The hot water ran short.**" in text
    for words in (
        "the heat the draw schedule asked for (``Q_dhw_request [W]``) and the part not delivered (``Q_dhw_unmet [W]``)",
        "one ``tmhp.dhw.DHWUnmetWarning``",
        "``Q_dhw_unmet [kWh]``",
        '``df.attrs["operating_limits"]``',
        "``tmhp.summarize_operating_limits(df, dt_s)`` gives them for rows collected from ``step()``",
    ):
        assert words in text, words
    assert issubclass(DHWUnmetWarning, tmhp.OperatingLimitWarning)
    dt = 300
    draw = 6 / 60_000  # 6 L/min
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        # A tank below the 40 °C service set point cannot serve the first draw.
        frame = AirSourceHeatPumpBoiler().analyze_dynamic(
            simulation_period_sec=3 * dt,
            dt_s=dt,
            T_tank_w_init_C=30.0,
            dhw_usage_schedule=np.full(3, draw),
            T0_schedule=np.full(3, 7.0),
        )
    # Every step is short, and the run still warns once.
    assert (frame["Q_dhw_unmet [W]"] > 0.0).all()
    assert len([w for w in caught if issubclass(w.category, DHWUnmetWarning)]) == 1
    # The part not delivered is a part of what was asked for.
    assert (frame["Q_dhw_unmet [W]"] < frame["Q_dhw_request [W]"]).all()
    unmet = float(frame["Q_dhw_unmet [W]"].sum()) * dt / 3.6e6
    assert unmet > 0.0
    assert frame.attrs["operating_limits"]["Q_dhw_unmet [kWh]"] == pytest.approx(unmet)
    # The same run stepped by hand: a plain frame of step() rows, without attrs, gives the same totals.
    boiler = AirSourceHeatPumpBoiler()
    state, rows = boiler.make_initial_state(30.0), []
    for n in range(3):
        inputs = {"n": n, "current_time_s": n * dt, "T0": 7.0, "dV_mix_w_out": draw, "T_sup_w": 15.0, "T_sur": 20.0}
        state, row = boiler.step(state, inputs, dt)
        rows.append(row)
    stepped = pd.DataFrame(rows)
    assert not stepped.attrs
    stepped_unmet = float(stepped["Q_dhw_unmet [W]"].sum()) * dt / 3.6e6
    assert stepped_unmet > 0.0
    assert tmhp.summarize_operating_limits(stepped, dt)["Q_dhw_unmet [kWh]"] == pytest.approx(stepped_unmet)


def _solar_runs(model, **subsystem):
    """A 14 h run from midnight in a constant sun, at 0 °C and at 20 °C outdoor air; the 12:00 row of each."""
    hours = 14
    rows = []
    for T0 in (0.0, 20.0):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            frame = model(**{name: kind() for name, kind in subsystem.items()}).analyze_dynamic(
                simulation_period_sec=hours * 3600,
                dt_s=3600,
                T_tank_w_init_C=50.0,
                dhw_usage_schedule=np.full(hours, 6 / 60_000),
                T0_schedule=np.full(hours, T0),
                I_DN_schedule=np.full(hours, 700.0),
                I_dH_schedule=np.full(hours, 100.0),
            )
        rows.append(frame.loc[12])
    return rows


def test_t0_is_the_reference_temperature_and_the_outdoor_air_only_where_something_is_outdoors() -> None:
    """``T0`` moves the COP of the air-source models and a collector or PV array, not the liquid-source cycles."""
    import tmhp
    from tmhp.subsystems import PhotovoltaicSystem, SolarThermalCollector

    text = _flat("docs/source/results/result-keys.rst")
    assert "``T0`` is the outdoor (dead-state) temperature" not in text
    assert (
        "``T0`` is the reference (dead-state) temperature of the row, from which the enthalpy and exergy flows are "
        "counted. It is also the outdoor air at the outdoor coil of ASHP and ASHPB and around the collector or PV "
        "array of a solar or battery variant. On GSHP, GSHPB and WSHPB without such a subsystem it does not change "
        "``cop_sys`` or ``E_tot``."
    ) in text
    assert meaning_of("T0 [°C]") == (
        "``T0`` given for the row: the reference temperature of the enthalpy and exergy flows, and the outdoor air "
        "at an outdoor coil (ASHP, ASHPB) or a solar collector or PV array."
    )
    assert "counted from the row's reference temperature ``T0``" in text
    runs = {
        "ASHP": lambda T0: AirSourceHeatPump().analyze_steady(Q_r_iu=-3_000, T0=T0, T_a_room=20.0, return_dict=True),
        "ASHPB": lambda T0: AirSourceHeatPumpBoiler().analyze_steady(
            T_tank_w=45.0, T0=T0, Q_ref_tank=6_000, return_dict=True
        ),
        "GSHP": lambda T0: GroundSourceHeatPump().analyze_steady(
            Q_r_iu=-3_000, T0=T0, T_a_room=20.0, T_bhe_wall=10.0, return_dict=True
        ),
        "GSHPB": lambda T0: GroundSourceHeatPumpBoiler().analyze_steady(
            T_tank_w=45.0, T_source=8.0, T0=T0, Q_ref_tank=6_000, return_dict=True
        ),
        "WSHPB": lambda T0: WaterSourceHeatPumpBoiler().analyze_steady(
            T_tank_w=45.0, T_source=10.0, T0=T0, Q_ref_tank=6_000, return_dict=True
        ),
    }
    for family, run in runs.items():
        cold, warm = run(0.0), run(15.0)
        assert (cold["T0 [°C]"], warm["T0 [°C]"]) == (0.0, 15.0), family
        assert cold["hp_is_on"] and warm["hp_is_on"], family
        if family in ("ASHP", "ASHPB"):
            # Warmer outdoor air at the outdoor coil: a higher heating COP for the same duty.
            assert warm["cop_sys [-]"] > 1.05 * cold["cop_sys [-]"], family
        else:
            assert warm["cop_sys [-]"] == pytest.approx(cold["cop_sys [-]"], rel=1e-9), family
            assert warm["E_tot [W]"] == pytest.approx(cold["E_tot [W]"], rel=1e-9), family
    # An enthalpy flow is counted from T0: the room air entering the indoor unit, ṁ c (20 °C − T0).
    ground = [runs["GSHP"](T0) for T0 in (0.0, 15.0)]
    assert ground[0]["Q_a_iu_in [W]"] / 20.0 == pytest.approx(ground[1]["Q_a_iu_in [W]"] / 5.0, rel=1e-9)
    # On a ground-source boiler with a collector or a PV array, T0 is the air around it.
    stc = _solar_runs(tmhp.GSHPB_STC_preheat, stc=SolarThermalCollector)
    assert stc[0]["stc_active [-]"] and stc[1]["stc_active [-]"]
    assert stc[0]["Q_l_stc [W]"] > stc[1]["Q_l_stc [W]"]  # the collector loses more heat to colder air
    pv = _solar_runs(tmhp.GSHPB_PV_ESS, pv=PhotovoltaicSystem)
    assert pv[0]["T_pv [°C]"] < pv[1]["T_pv [°C]"] and pv[0]["E_pv_out [W]"] > pv[1]["E_pv_out [W]"]


def _readme_section(start: str, end: str) -> str:
    readme = _read("README.md")
    return readme[readme.index(start) : readme.index(end, readme.index(start))]


def test_readme_states_facts_without_release_status_words() -> None:
    assert not re.search(r"\b(released|shipped|unreleased)\b", _read("README.md"), re.IGNORECASE)


def test_the_notices_name_every_font_and_library_of_the_documentation() -> None:
    notices = _read("THIRD_PARTY_NOTICES.md")
    section = notices[notices.index("## Fonts and scripts of the documentation") :].partition("\n## ")[0]
    paths = re.findall(r"`(docs/source/_static/[^`]+)`", section)
    named = {file for path in paths for file in REPO_ROOT.glob(path)}
    static = REPO_ROOT / "docs/source/_static"
    assert named == {file for folder in ("fonts", "js/lib") for file in (static / folder).iterdir()} - {
        static / "js/lib/D3_BUILD.md"
    }


#: The SHA-256 of the changelog section of each tagged version, newest first.
TAGGED_VERSIONS = {
    "0.1.0 (2026-12-25)": "1239c8a19575aa07edd36a8452aa687fd78b14934cdb81b176f6cc4236d049a4",
}


def test_the_changelog_of_a_tagged_version_takes_no_new_entries() -> None:
    """A branch from before a tag merges its entry into the section of that version without a conflict: move it up."""
    unreleased, *sections = re.split(r"^(?=## \d)", _read("CHANGELOG.md"), flags=re.MULTILINE)
    assert "## Unreleased\n" in unreleased
    found = [(text.partition("\n")[0][3:], hashlib.sha256(text.encode()).hexdigest()) for text in sections]
    assert found == list(TAGGED_VERSIONS.items())


def test_the_citation_names_the_newest_tagged_version() -> None:
    citation = yaml.safe_load(_read("CITATION.cff"))
    assert f"{citation['version']} ({citation['date-released']})" == next(iter(TAGGED_VERSIONS))


def test_readme_module_table_lists_the_public_modules_the_api_reference_documents() -> None:
    """The table holds the documented public support modules; the layout names every public-named module file.

    A module whose name starts with an underscore is private even where the API reference shows it next to a
    public one, and the ``integrations`` package is listed through its modules.
    """
    api = REPO_ROOT / "docs" / "source" / "api"
    documented: set[str] = set()
    for page in api.rglob("*.rst"):
        if page.parent.name == "models":  # the model classes have tables of their own in the README
            continue
        source = page.read_text(encoding="utf-8")
        documented |= set(re.findall(r"^\.\. automodule:: tmhp\.([\w.]+)", source, re.MULTILINE))
        documented |= set(re.findall(r"^\.\. auto(?:class|function):: tmhp\.(\w+)\.\w+", source, re.MULTILINE))
    private = {name for name in documented if name.split(".")[-1].startswith("_")}
    assert private == {"_online_convolution"}, private  # a new private module shown in the API reference: decide
    documented -= private | {"integrations"}
    table = _readme_section("<summary><b>Supporting modules</b></summary>", "</details>")
    assert "The table lists the public modules the API reference documents." in table
    listed = [name.replace("/", ".") for name in re.findall(r"^\| `([\w/]+)\.py`", table, re.MULTILINE)]
    assert len(listed) == len(set(listed))
    assert set(listed) == documented
    layout = _readme_section("<summary><b>Project layout</b></summary>", "</details>")
    package = REPO_ROOT / "src" / "tmhp"
    files = {path.stem for path in package.glob("*.py") if not path.name.startswith("_")}
    assert files <= set(re.findall(r"── (\w+)\.py", layout))
    adapters = {path.stem for path in (package / "integrations").glob("*.py") if not path.name.startswith("_")}
    assert adapters <= {name.split(".")[-1] for name in listed if name.startswith("integrations.")}
