"""Compatibility of grouped inputs and results with the five model families."""

from inspect import signature
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import tmhp
from tmhp.configuration import Compressor, Controls, Equipment, HeatExchanger, Source, Tank, build_model, results

from .test_docs_examples import _rst_python_blocks


@pytest.mark.parametrize(
    "model,source",
    [
        (tmhp.AirSourceHeatPump, Source(defrost=False)),
        (tmhp.GroundSourceHeatPump, Source(Ts=17.0)),
        (tmhp.AirSourceHeatPumpBoiler, Source(defrost=False)),
        (tmhp.GroundSourceHeatPumpBoiler, Source(Ts=17.0)),
        (tmhp.WaterSourceHeatPumpBoiler, Source(v_river=0.6)),
    ],
)
def test_grouped_and_direct_calculations_match(model, source):
    """Every field in both output formats agrees, including fields outside the shortcuts."""
    boiler = model in (tmhp.AirSourceHeatPumpBoiler, tmhp.GroundSourceHeatPumpBoiler, tmhp.WaterSourceHeatPumpBoiler)
    ground = model in (tmhp.GroundSourceHeatPump, tmhp.GroundSourceHeatPumpBoiler)
    # GroundSourceHeatPump's dt_s has no effect and warns when given; the boiler's dt_s is one of its inputs.
    extra = {"t_max_s": 86400, **({"dt_s": 3600} if boiler else {})} if ground else {}
    equipment = Equipment(hp_capacity=6000.0, dT_subcool=4.0)
    grouped = build_model(
        model,
        equipment=equipment,
        compressor=Compressor(rps_min=12.0),
        heat_exchanger=HeatExchanger(dT_hx_min=0.7),
        source=source,
        tank=Tank(H=1.1, T_sur=21.0) if boiler else None,
        controls=Controls(T_tank_w_lower_bound=55.0, min_on_time_s=30.0) if boiler else None,
        **extra,
    )
    tank_options = dict(H=1.1, T_sur=21.0, T_tank_w_lower_bound=55.0, min_on_time_s=30.0) if boiler else {}
    direct = model(hp_capacity=6000.0, dT_subcool=4.0, dT_hx_min=0.7, rps_min=12.0, **source, **tank_options, **extra)
    assert type(grouped) is model
    assert equipment == {"hp_capacity": 6000.0, "dT_subcool": 4.0}
    steady = dict(T_tank_w=42.0, T0=15.0, Q_ref_tank=4800.0) if boiler else dict(Q_r_iu=4100.0, T0=35.0, T_a_room=26.0)
    if boiler and model is not tmhp.AirSourceHeatPumpBoiler:
        steady["T_source"] = 16.0
    row = grouped.analyze_steady(**steady)
    assert row["failure_reason"] == "none" and row["hp_is_on"]
    pd.testing.assert_frame_equal(
        pd.DataFrame([row]), pd.DataFrame([direct.analyze_steady(**steady)]), check_exact=True
    )
    point = results(row)
    assert point.performance.system_cop == row["cop_sys [-]"]
    assert point.performance.power_W == row["E_tot [W]"]
    assert point.cycle.discharge_C == row["T_ref_cmp_out [°C]"]
    assert point.cycle.evaporation_Pa == row["P_ref_evap_sat [Pa]"]
    assert point.tank.heat_W == row.get("Q_ref_tank [W]")
    assert point.performance.indoor_heat_W == row.get("Q_ref_iu [W]")
    assert point.tank.unmet_dhw_W is None

    schedule = (
        dict(T_tank_w_init_C=42.0, dhw_usage_schedule=np.zeros(2))
        if boiler
        else dict(Q_r_iu_schedule=np.full(2, 4100.0), T_a_room_schedule=np.full(2, 26.0))
    )
    dynamic = dict(simulation_period_sec=7200, dt_s=3600, T0_schedule=np.full(2, steady["T0"]), **schedule)
    frame = grouped.analyze_dynamic(**dynamic)
    pd.testing.assert_frame_equal(frame, direct.analyze_dynamic(**dynamic), check_exact=True)
    view = results(frame)
    pd.testing.assert_series_equal(view.performance.system_cop, frame["cop_sys [-]"])
    pd.testing.assert_series_equal(view.cycle.mass_flow_kg_s, frame["m_dot_ref [kg/s]"])
    if boiler:
        pd.testing.assert_series_equal(view.tank.temperature_C, frame["T_tank_w [°C]"])
        pd.testing.assert_series_equal(view.tank.unmet_dhw_W, frame["Q_dhw_unmet [W]"])
    else:
        assert view.tank.temperature_C is None
    assert view.keys() == tuple(frame.columns)
    assert view.keys(unit="W") == tuple(key for key in frame if key.endswith(" [W]"))


MODELS = (
    tmhp.AirSourceHeatPump,
    tmhp.GroundSourceHeatPump,
    tmhp.AirSourceHeatPumpBoiler,
    tmhp.GroundSourceHeatPumpBoiler,
    tmhp.WaterSourceHeatPumpBoiler,
)
#: Every rating-point LMTD argument of every model, read from the constructors so that a new one is covered.
LMTD_OPTIONS = [
    (model, name)
    for model in MODELS
    for name in signature(model).parameters
    if name.startswith("LMTD_") and name.endswith("_rated")
]


@pytest.mark.parametrize(("model", "name"), LMTD_OPTIONS, ids=[f"{m.__name__}-{n}" for m, n in LMTD_OPTIONS])
def test_every_rating_point_lmtd_goes_through_the_heat_exchanger_group(model, name):
    """An LMTD given in the group builds the same exchangers as the same keyword given directly."""
    extra = {"t_max_s": 86400} if model in (tmhp.GroundSourceHeatPump, tmhp.GroundSourceHeatPumpBoiler) else {}
    grouped = build_model(model, heat_exchanger={name: 3.0}, **extra)
    direct = model(**{name: 3.0}, **extra)

    def exchangers(hp):
        return {key: value for key, value in vars(hp).items() if key.startswith(("LMTD_", "UA_"))}

    assert getattr(grouped, name) == 3.0
    assert exchangers(grouped) == exchangers(direct)


def test_every_model_has_a_rating_point_lmtd_to_group():
    """The signature scan above finds arguments for all five models (it cannot pass by being empty)."""
    assert {model for model, _ in LMTD_OPTIONS} == set(MODELS)


def test_explicit_none_is_distinct_from_an_omitted_option():
    """A disabled limit must reach the constructor even if its default is automatic."""
    hp = build_model(tmhp.AirSourceHeatPump, compressor=Compressor(T_dis_max=None))
    assert hp.T_dis_max is None
    assert build_model(tmhp.AirSourceHeatPump).T_dis_max is not None


@pytest.mark.parametrize(
    "options,diagnostic",
    [
        (dict(equipment=Equipment(ref="R32"), ref="R290"), "ref.*equipment"),
        (dict(tank=Tank(H=1.0)), "AirSourceHeatPump.*H"),
        (dict(source=Source(v_river=0.5)), "AirSourceHeatPump.*v_river"),
        (dict(equipment={"rps_max": 100.0}), "equipment.*rps_max"),
        (dict(hp_capcity=5000.0), "AirSourceHeatPump.*hp_capcity"),
    ],
)
def test_configuration_reports_the_rejected_option(options, diagnostic):
    """Misspellings, duplicate inputs and options on the wrong model identify the cause."""
    with pytest.raises(TypeError, match=diagnostic):
        build_model(tmhp.AirSourceHeatPump, **options)


def test_absence_zero_and_undefined_remain_distinct():
    """Absent results give None, unlike off-state zero power and undefined COP."""
    row = {"E_tot [W]": 0.0, "cop_sys [-]": np.nan, "X [W/K]": 202.0, "mode": "off"}
    view = results(row)
    assert view.performance.power_W == 0.0
    assert np.isnan(view.performance.system_cop)
    assert view.tank.temperature_C is None
    assert view.keys(unit="W") == ("E_tot [W]",)
    assert view.keys(unit="W/K") == ("X [W/K]",)
    assert view.keys(unit="°C") == ()


def test_configuration_tutorial_runs_in_order():
    """A reader can run the tutorial from top to bottom using the public imports."""
    page = Path(__file__).resolve().parents[1] / "docs/source/tutorials/configuration-results.rst"
    namespace = {}
    blocks = _rst_python_blocks(page)
    assert blocks
    for block in blocks:
        exec(block, namespace)
    assert namespace["point"].performance.system_cop > 0
    assert namespace["run"].tank.temperature_C.notna().all()


def test_frame_with_duplicate_columns_cannot_choose_a_series():
    """Duplicate result names would return a second frame instead of one Series."""
    frame = pd.DataFrame([[10.0, 20.0]], columns=["E_tot [W]", "E_tot [W]"])
    with pytest.raises(ValueError, match="unique"):
        results(frame)


def test_shortcuts_keep_their_keys_across_column_order_and_partial_outputs():
    """Distinct values catch unit or location swaps even where two measured states coincide."""
    names = {
        "performance.system_cop": "cop_sys [-]",
        "performance.refrigerant_cop": "cop_ref [-]",
        "performance.power_W": "E_tot [W]",
        "performance.compressor_W": "E_cmp [W]",
        "performance.request_W": "Q_request [W]",
        "performance.indoor_heat_W": "Q_ref_iu [W]",
        "cycle.evaporation_C": "T_ref_evap_sat [°C]",
        "cycle.condensation_C": "T_ref_cond_sat_v [°C]",
        "cycle.evaporation_Pa": "P_ref_evap_sat [Pa]",
        "cycle.condensation_Pa": "P_ref_cond_sat_v [Pa]",
        "cycle.discharge_C": "T_ref_cmp_out [°C]",
        "cycle.mass_flow_kg_s": "m_dot_ref [kg/s]",
        "cycle.speed_rpm": "cmp_rpm [rpm]",
        "tank.temperature_C": "T_tank_w [°C]",
        "tank.heat_W": "Q_ref_tank [W]",
        "tank.loss_W": "Q_tank_loss [W]",
        "tank.draw_m3_s": "dV_mix_w_out [m3/s]",
        "tank.unmet_dhw_W": "Q_dhw_unmet [W]",
    }
    rng = np.random.default_rng(34)
    keys = list(names.values())
    for size in range(len(keys) + 1):
        rng.shuffle(keys)
        row = {key: rng.random() for key in keys[:size]}
        view = results(row)
        for path, key in names.items():
            group, field = path.split(".")
            assert getattr(getattr(view, group), field) == row.get(key), path
