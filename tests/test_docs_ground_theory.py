"""The ground-source theory pages quote figures of the default machines: these tests keep them the model's.

Pages: ``docs/source/concepts/models/gshpb.rst``, ``gshp.rst`` and
``docs/source/concepts/shared/tank.rst``, ``ground-flow.rst``, ``ground-response.rst``, ``index.rst``.
Every figure is read off the page (``tests/_docs_figures.py``) and compared
with what the model returns at the stated point. A quoted figure passes if it
is a rounding of the model's value.
"""

from __future__ import annotations

import inspect
import math
import re
import textwrap
import warnings
from pathlib import Path

import pandas as pd
import pytest

from tests._docs_figures import NUMBER
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import sentence as _sentence
from tests._docs_figures import table as _table
from tests._docs_figures import value as _value
from tmhp import GroundSourceHeatPump, GroundSourceHeatPumpBoiler, OperatingLimitWarning
from tmhp.borehole import calc_effective_borehole_thermal_resistance, calc_local_borehole_thermal_resistance
from tmhp.constants import c_w, rho_w
from tmhp.g_function import precompute_gfunction
from tmhp.ground_loop import ground_flow_state
from tmhp.source_fluid import resolve_source_fluid
from tmhp.subsystems import SolarThermalCollector

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"
CONCEPTS = DOCS / "concepts" / "models"


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _read(path: Path) -> str:
    return path.read_text()


@pytest.fixture(scope="module")
def gshpb_page() -> str:
    return _read(CONCEPTS / "gshpb.rst")


@pytest.fixture(scope="module")
def gshp_page() -> str:
    return _read(CONCEPTS / "gshp.rst")


@pytest.fixture(scope="module")
def tank_page() -> str:
    return _read(DOCS / "concepts" / "shared" / "tank.rst")


@pytest.fixture(scope="module")
def boiler() -> GroundSourceHeatPumpBoiler:
    return GroundSourceHeatPumpBoiler()


@pytest.fixture(scope="module")
def gshp() -> GroundSourceHeatPump:
    return GroundSourceHeatPump()


def _comment_figures(page: str, call: str) -> list[str]:
    """The figures in the ``#`` comment of the one code line that holds ``call``."""
    lines = [line for line in page.splitlines() if call in line]
    assert len(lines) == 1, (call, len(lines))
    comment = lines[0].split("#", 1)[1]
    return [m[0] if isinstance(m, tuple) else m for m in re.findall(NUMBER, comment)]


# ---------------------------------------------------------------------------
# gshpb.rst: the compressor envelope and the tank set points
# ---------------------------------------------------------------------------


def test_envelope_stop_temperatures_by_refrigerant(
    gshpb_page: str, tank_page: str, boiler: GroundSourceHeatPumpBoiler
) -> None:
    (approach,) = _sentence(gshpb_page, "``hp_capacity / K_tank_hx`` ({} K for the default machine): ")
    _quotes(approach, boiler.hp_capacity / boiler.K_tank_hx, "gshpb.rst, tank heat-exchanger approach")
    r410a, r32, r407c, lower = _sentence(
        gshpb_page, "{} °C for R410A, {} °C for R32 and {} °C for R407C, whose lower bound then moves from 55 to {} °C"
    )
    built = {ref: GroundSourceHeatPumpBoiler(ref=ref) for ref in ("R410A", "R32", "R407C")}
    _quotes(r410a, built["R410A"].T_tank_w_upper_bound, "gshpb.rst, R410A stop temperature")
    _quotes(r32, built["R32"].T_tank_w_upper_bound, "gshpb.rst, R32 stop temperature")
    _quotes(r407c, built["R407C"].T_tank_w_upper_bound, "gshpb.rst, R407C stop temperature")
    _quotes(lower, built["R407C"].T_tank_w_lower_bound, "gshpb.rst, R407C lower bound")
    for ref in ("R410A", "R32"):
        assert built[ref].T_tank_w_lower_bound == 55.0
    (capped,) = _sentence(tank_page, "(R32: 65 to {} °C)")
    _quotes(capped, built["R32"].T_tank_w_upper_bound, "tank.rst, R32 set point cap")


def test_default_machine_condenses_inside_the_limit_at_the_default_set_point(
    gshpb_page: str, boiler: GroundSourceHeatPumpBoiler
) -> None:
    condensing, margin = _sentence(gshpb_page, "condensing at {} °C at the nameplate duty, {} K inside the 75 °C limit")
    row = boiler.analyze_steady(T_tank_w=65.0, T_source=0.0, Q_ref_tank=boiler.hp_capacity)
    assert row["failure_reason"] == "none" and row["capacity_clamped"] is None
    assert boiler.T_cond_max == 75.0
    _quotes(condensing, row["T_ref_cond_sat_l [°C]"], "gshpb.rst, condensing temperature at 65 °C")
    _quotes(margin, boiler.T_cond_max - row["T_ref_cond_sat_l [°C]"], "gshpb.rst, margin to the limit")


def test_r410a_advice_does_not_trigger_the_cut(gshpb_page: str) -> None:
    advised, cut = _sentence(
        gshpb_page,
        'With ``ref="R410A"`` give ``T_tank_w_upper_bound={}`` or lower; 60 is cut back to {} °C with an',
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        kept = GroundSourceHeatPumpBoiler(ref="R410A", T_tank_w_upper_bound=_value(advised))
    assert kept.T_tank_w_upper_bound == _value(advised)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        asked = GroundSourceHeatPumpBoiler(ref="R410A", T_tank_w_upper_bound=60.0)
    assert any(issubclass(w.category, OperatingLimitWarning) for w in caught)
    _quotes(cut, asked.T_tank_w_upper_bound, "gshpb.rst, R410A set point cut back from 60 °C")


def test_tank_coil_conductance_of_the_multinode_tanks(tank_page: str, boiler: GroundSourceHeatPumpBoiler) -> None:
    k_tank, ua_tank = _sentence(
        tank_page,
        "``K_tank_hx`` is the conductance of the tank heat exchanger at the circulation flow "
        "({} W/K for the default machine); it equals ``UA_tank_hx`` ({} W/K) only",
    )
    _quotes(k_tank, boiler.K_tank_hx, "tank.rst, K_tank_hx")
    _quotes(ua_tank, boiler.UA_tank_hx, "tank.rst, UA_tank_hx")
    coil = GroundSourceHeatPumpBoiler(m_dot_w_rated=0, UA_tank_hx=1500.0)  # "only for a coil without circulating water"
    assert coil.K_tank_hx == pytest.approx(coil.UA_tank_hx)
    assert boiler.K_tank_hx < boiler.UA_tank_hx


def test_multinode_coil_spreads_k_tank_hx_over_the_nodes() -> None:
    """``_condenser_ua`` is what the page says: ``K_tank_hx`` evenly, or all of it at ``condenser_node``."""
    even = GroundSourceHeatPumpBoiler(tank_model="stratified", n_tank_nodes=4)
    assert even._condenser_ua().sum() == pytest.approx(even.K_tank_hx)
    assert even._condenser_ua() == pytest.approx([even.K_tank_hx / 4] * 4)
    top = GroundSourceHeatPumpBoiler(tank_model="stratified", n_tank_nodes=4, condenser_node=0)
    assert top._condenser_ua().tolist() == pytest.approx([top.K_tank_hx, 0.0, 0.0, 0.0])


# ---------------------------------------------------------------------------
# tank.rst: a multi-node tank at 60 s and 600 s steps
# ---------------------------------------------------------------------------

#: The tank's start temperature and the outdoor temperature of the runs the page quotes.
_T_START_C, _T0_C = 55.0, 7.0


def _tank_frame(dt: float, hours: float, draw_m3s: float, **kw) -> tuple[GroundSourceHeatPumpBoiler, pd.DataFrame]:
    """The default R290 GSHPB from 55 degC: ``(model, rows)`` of ``hours`` at ``dt`` steps, mixed water drawn at
    ``draw_m3s``."""
    model = GroundSourceHeatPumpBoiler(dt_s=dt, t_max_s=86400.0, **kw)
    n = int(round(hours * 3600.0 / dt))
    df = model.analyze_dynamic(n * dt, dt, _T_START_C, [draw_m3s] * n, [_T0_C] * n)
    assert (df["failure_reason"] == "none").all(), dt
    return model, df


def _tank_run(dt: float, hours: float, draw_m3s: float, **kw) -> tuple[GroundSourceHeatPumpBoiler, float, float]:
    """The default R290 GSHPB from 55 degC: ``(model, heat [kWh], electricity [kWh])`` of ``hours`` at ``dt`` steps."""
    model, df = _tank_frame(dt, hours, draw_m3s, **kw)
    return model, float(df["Q_ref_tank [W]"].sum() * dt / 3.6e6), float(df["E_tot [W]"].sum() * dt / 3.6e6)


def test_whole_tank_coil_pays_for_the_condenser_its_run_had(tank_page: str) -> None:
    """'a coil over the whole tank, 55 to 65 °C without a draw, takes 0.403 kWh at 60 s steps and 0.402 kWh at
    600 s, as the lumped tank does': the default set points, one hour from the lower one. The charge ends at the
    upper one in the first step at 600 s and in the ninth at 60 s; the hour holds the whole charge at both."""
    low, high, e_short, dt_short, e_long, dt_long = _sentence(
        tank_page,
        "a coil over the whole tank, {} to {} °C without a draw, takes {} kWh at {} s steps and {} kWh at {} s, "
        "as the lumped tank does",
    )
    for dt, quoted, steps_on in ((_value(dt_short), e_short, 9), (_value(dt_long), e_long, 1)):
        model, df = _tank_frame(dt, 1.0, 0.0, tank_model="stratified")
        running = (df["E_tot [W]"] > 0.0).to_numpy()
        assert running[:steps_on].all() and not running[steps_on:].any(), f"{dt:.0f} s: charge ends in step {steps_on}"
        coil = float(df["E_tot [W]"].sum() * dt / 3.6e6)
        assert (model.T_tank_w_lower_bound, model.T_tank_w_upper_bound) == (_value(low), _value(high))
        assert _value(low) == _T_START_C
        _quotes(quoted, coil, f"tank.rst, whole-tank coil electricity at {dt:.0f} s")
        _, _, lumped = _tank_run(dt, 1.0, 0.0)
        _quotes(quoted, lumped, f"tank.rst, lumped tank electricity at {dt:.0f} s")


def test_top_coil_held_at_the_envelope_stop_does_not_depend_on_the_step(tank_page: str) -> None:
    """'With a top coil, R290, over 6 h the heat delivered agrees from 60 s to 600 s steps (0.240 kWh), and so
    does the electricity (0.0888 and 0.0887 kWh)': from 55 degC, without a draw."""
    hours, dt_short, dt_long, heat, e_short, e_long = _sentence(
        tank_page,
        "With a top coil, R290, over {} h the heat delivered agrees from {} s to {} s steps ({} kWh), "
        "and so does the electricity ({} and {} kWh)",
    )
    for dt, quoted in ((_value(dt_short), e_short), (_value(dt_long), e_long)):
        model, q, e = _tank_run(dt, _value(hours), 0.0, tank_model="stratified", condenser_node=0)
        assert model.ref == "R290"
        _quotes(heat, q, f"tank.rst, top-coil heat at {dt:.0f} s")
        _quotes(quoted, e, f"tank.rst, top-coil electricity at {dt:.0f} s")


def test_draining_top_coil_agrees_between_the_steps(tank_page: str) -> None:
    """'Results of a multi-node tank agree between 60 s and 600 s steps within about 2 % of heat and 5 % of
    electricity ... (``tank_model="stratified"`` with a top coil, R290, mixed water drawn at 6 L/min for an hour: the
    tank gives 206 and 210 L of it and is refilled with as much as it gives; 5.85 and 5.98 kWh of heat, 2.06 and
    2.13 kWh of electricity)': one hour from 55 degC. The draw is of mixed water (``dV_mix_w_out [m3/s]``); the tank
    gives part of it (``dV_tank_w_out [m3/s]``) and takes in the same flow in every step (``dV_tank_w_in [m3/s]``)."""
    figures = _sentence(
        tank_page,
        "Results of a multi-node tank agree between {} s and {} s steps within about {} % of heat and {} % of "
        'electricity, the lumped tank\'s own margin (``tank_model="stratified"`` with a top coil, R290, mixed water '
        "drawn at {} L/min for an hour: the tank gives {} and {} L of it and is refilled with as much as it gives; "
        "{} and {} kWh of heat, {} and {} kWh of electricity)",
    )
    dt_short, dt_long, heat_pct, power_pct, draw_lpm, v_short, v_long, q_short, q_long, e_short, e_long = figures
    draw = _value(draw_lpm) / 60_000.0  # m3/s
    runs = {}
    for dt, v_quoted, q_quoted, e_quoted in (
        (_value(dt_short), v_short, q_short, e_short),
        (_value(dt_long), v_long, q_long, e_long),
    ):
        model, df = _tank_frame(dt, 1.0, draw, tank_model="stratified", condenser_node=0)
        q = float(df["Q_ref_tank [W]"].sum() * dt / 3.6e6)
        e = float(df["E_tot [W]"].sum() * dt / 3.6e6)
        assert model.ref == "R290"
        assert df["dV_mix_w_out [m3/s]"].to_numpy() == pytest.approx(draw, rel=1e-9)  # mixed water at 6 L/min
        tank_out = df["dV_tank_w_out [m3/s]"].to_numpy()
        assert df["dV_tank_w_in [m3/s]"].to_numpy() == pytest.approx(tank_out, rel=1e-12, abs=1e-15)
        given_L = float(tank_out.sum() * dt * 1000.0)
        _quotes(v_quoted, given_L, f"tank.rst, tank water drawn at {dt:.0f} s")
        assert given_L < draw * 3600.0 * 1000.0  # part of the mixed water
        _quotes(q_quoted, q, f"tank.rst, draining top-coil heat at {dt:.0f} s")
        _quotes(e_quoted, e, f"tank.rst, draining top-coil electricity at {dt:.0f} s")
        runs[dt] = (q, e)
    (q60, e60), (q600, e600) = runs[_value(dt_short)], runs[_value(dt_long)]
    assert round(100.0 * abs(q600 - q60) / q60) == _value(heat_pct)
    assert 100.0 * abs(e600 - e60) / e60 <= _value(power_pct)


# ---------------------------------------------------------------------------
# gshpb.rst: examples and the loop liquid
# ---------------------------------------------------------------------------


def test_source_fluid_freezing_examples(gshpb_page: str) -> None:
    glycol = GroundSourceHeatPumpBoiler()
    water = GroundSourceHeatPumpBoiler(source_fluid="water")
    cases = (
        (glycol, "gshpb.analyze_steady(T_tank_w=35, T_source=0, Q_ref_tank=8000)", 35.0, 0.0),
        (glycol, "gshpb.analyze_steady(T_tank_w=35, T_source=-6, Q_ref_tank=8000)", 35.0, -6.0),
        (water, "water.analyze_steady(T_tank_w=45, T_source=10, Q_ref_tank=8000)", 45.0, 10.0),
        (water, "water.analyze_steady(T_tank_w=45, T_source=5, Q_ref_tank=8000)", 45.0, 5.0),
    )
    for model, call, tank, source in cases:
        heat, leaves = _comment_figures(gshpb_page, call)
        row = model.analyze_steady(T_tank_w=tank, T_source=source, Q_ref_tank=8000.0)
        assert row["failure_reason"] == "none"
        _quotes(heat, row["Q_ref_tank [W]"] / 1000.0, f"gshpb.rst, heat of {call}")
        _quotes(leaves, row["T_bhe_f_in [°C]"], f"gshpb.rst, liquid leaving at {call}")
    for model, tank, source in ((glycol, 35.0, -10.0), (water, 45.0, 0.0)):
        row = model.analyze_steady(T_tank_w=tank, T_source=source, Q_ref_tank=8000.0)
        assert row["failure_reason"] == "source_fluid_freezing"


def test_the_coupled_solver_reports_the_borehole_wall_too_low_with_glycol(gshpb_page: str) -> None:
    """The loop balance takes the heat capacity of water: exact with water, 0.05 to 0.2 K low with the default glycol."""
    share, given, four, one = _sentence(
        gshpb_page,
        "is then too low by {} % of the loop temperature difference. A wall given as {} °C comes back as {} °C from "
        "the four boreholes of the example in :doc:`/concepts/shared/ground-flow`, and as {} °C from this boiler",
    )
    wall = _value(given)

    def field(fluid: str) -> dict:
        model = GroundSourceHeatPump(
            hp_capacity=8000.0,
            N_1=2,
            N_2=2,
            H_b=100.0,
            source_fluid=fluid,
            ground_flow_ref_lpm=80.0,
            ground_flow_control="optimal_power",
            variable_Rb=True,
            variable_ground_hx_UA=True,
        )
        return model.analyze_steady(Q_r_iu=-5000.0, T0=7.0, T_a_room=20.0, T_bhe_wall=wall)

    def single(fluid: str) -> dict:
        model = GroundSourceHeatPumpBoiler(source_fluid=fluid, ground_flow_control="optimal_power")
        return model.analyze_steady(T_tank_w=45.0, T_source=wall, Q_ref_tank=8000.0, T_bhe_wall=wall)

    for cell, run in ((four, field), (one, single)):
        row = run("MEG-25%")
        _quotes(cell, row["T_bhe [°C]"], "gshpb.rst, borehole wall of the coupled solver")
        difference = row["T_bhe_f_out [°C]"] - row["T_bhe_f_in [°C]"]
        _quotes(share, 100.0 * (wall - row["T_bhe [°C]"]) / difference, "gshpb.rst, share of the loop difference")
        assert run("water")["T_bhe [°C]"] == pytest.approx(wall, abs=1e-3)


def test_mixtures_are_two_to_four_times_as_viscous_as_water(gshpb_page: str) -> None:
    listed = re.findall(r"\* - ``\"([\w-]+%)\"``", gshpb_page)
    water = resolve_source_fluid("water").viscosity(0.0)
    ratios = [resolve_source_fluid(name).viscosity(0.0) / water for name in listed]
    assert len(ratios) == 6 and (round(min(ratios)), round(max(ratios))) == (2, 4), ratios
    assert "At 0 °C the mixtures of the table are two to four times as viscous as water." in _flat(gshpb_page)


def test_the_g_function_is_a_resistance(gshpb_page: str) -> None:
    """[m·K/W]: twice the ground conductivity (and diffusivity, at the same time scale) halves it."""
    assert "of steady extraction [m·K/W]" in _flat(gshpb_page) and "dimensionless thermal response" not in gshpb_page
    base, double = (
        precompute_gfunction(1, 1, 6.0, 150.0, 4.0, 0.08, 1e-6, k_s, 30 * 86400.0, 3600.0) for k_s in (2.0, 4.0)
    )
    assert base(86400.0) == pytest.approx(2.0 * double(86400.0))


def test_the_ground_loop_collector_starts_and_stops_as_the_page_says(gshpb_page: str) -> None:
    start, stop = _sentence(
        gshpb_page,
        "collector is at least ``dT_stc_on`` ({} K) above the borehole wall and the water it would return at least "
        "``dT_stc_off`` ({} K) above it",
    )
    collector = SolarThermalCollector()
    assert (collector.dT_stc_on, collector.dT_stc_off) == (_value(start), _value(stop))


def test_evaporator_margin_to_the_leaving_liquid(gshpb_page: str, boiler: GroundSourceHeatPumpBoiler) -> None:
    w55, w35 = _sentence(
        gshpb_page,
        "the refrigerant evaporates {} K below the leaving liquid at the B0/W55 rating ({} K at B0/W35)",
    )
    rows = boiler.operating_range().set_index("condition")
    for cell, condition in ((w55, "B0/W55"), (w35, "B0/W35")):
        row = boiler.analyze_steady(**rows.loc[condition, "inputs"])
        _quotes(
            cell, row["T_bhe_f_in [°C]"] - row["T_ref_evap_sat [°C]"], f"gshpb.rst, evaporator margin at {condition}"
        )


def test_b0_w35_example_of_the_default_sizing(gshpb_page: str, boiler: GroundSourceHeatPumpBoiler) -> None:
    row = boiler.analyze_steady(**boiler.operating_range().set_index("condition").loc["B0/W35", "inputs"])
    (above,) = _sentence(gshpb_page, "the condensing temperature is {} K above the water outlet")
    _quotes(above, row["T_ref_cond_sat_l [°C]"] - 35.0, "gshpb.rst, condensing above the water outlet at B0/W35")
    evap, cop = _sentence(gshpb_page, "the evaporating temperature is {} °C and the cycle COP is {}.")
    _quotes(evap, row["T_ref_evap_sat [°C]"], "gshpb.rst, evaporating temperature at B0/W35")
    _quotes(cop, row["cop_ref [-]"], "gshpb.rst, cycle COP at B0/W35")


def test_system_cops_of_the_default_machines(
    gshpb_page: str, boiler: GroundSourceHeatPumpBoiler, gshp: GroundSourceHeatPump
) -> None:
    gshp_cop, w35, w55 = _sentence(
        gshpb_page,
        "against a 0 °C borehole wall is {}, and that of this boiler (R290) is {} at B0/W35 and {} at B0/W55",
    )
    assert boiler.ref == "R290"
    row = gshp.analyze_steady(Q_r_iu=-4000.0, T0=0.0, T_a_room=20.0, T_bhe_wall=0.0)
    _quotes(gshp_cop, row["cop_sys [-]"], "gshpb.rst, GSHP system COP against a 0 °C wall")
    rows = boiler.operating_range().set_index("condition")
    _quotes(w35, rows.loc["B0/W35", "cop_sys [-]"], "gshpb.rst, boiler B0/W35 system COP")
    _quotes(w55, rows.loc["B0/W55", "cop_sys [-]"], "gshpb.rst, boiler B0/W55 system COP")


def test_g_function_lag_time_does_not_depend_on_the_constructor_step(gshpb_page: str) -> None:
    """The page: the g-function is tabulated from one hour whatever ``dt_s`` is, linear from zero below."""
    words = {"one": 1, "two": 2, "three": 3}
    (word,) = re.findall(r"tabulated from a lag time of (\w+) hour", _flat(gshpb_page))
    lag = words[word] * 3600.0
    grids = []
    for dt_s in (600.0, 3600.0):
        model = GroundSourceHeatPumpBoiler(H_b=100.0, dt_s=dt_s, t_max_s=48 * 3600.0, borehole_dynamics=False)
        g = model._gfunc_interp
        assert g.x[0] == 0.0 and g.x[1] == lag, (
            f"dt_s={dt_s}: the first tabulated lag is {g.x[1]} s, the page says {lag} s"
        )
        assert g(0.25 * lag) == pytest.approx(0.25 * g.y[1])  # linear from zero below the first node
        grids.append((g.x[:5].copy(), g.y[:5].copy()))
    assert grids[0][0] == pytest.approx(grids[1][0])
    assert grids[0][1] == pytest.approx(grids[1][1])


# ---------------------------------------------------------------------------
# gshp.rst and the models index
# ---------------------------------------------------------------------------


def test_gshp_heating_example_comment(gshp_page: str, gshp: GroundSourceHeatPump) -> None:
    leaves, cop = _comment_figures(gshp_page, "gshp.analyze_steady(Q_r_iu=-4000, T0=0, T_a_room=20, T_bhe_wall=0)")
    row = gshp.analyze_steady(Q_r_iu=-4000.0, T0=0.0, T_a_room=20.0, T_bhe_wall=0.0)
    _quotes(leaves, row["T_bhe_f_in [°C]"], "gshp.rst, liquid leaving at 4 kW")
    _quotes(cop, row["cop_sys [-]"], "gshp.rst, system COP at 4 kW")
    (nameplate,) = _sentence(gshp_page, "has a system COP of {} at nameplate.")
    _quotes(nameplate, row["cop_sys [-]"], "gshp.rst, system COP at nameplate")


def test_gshp_speed_floor_table(gshp_page: str, gshp: GroundSourceHeatPump) -> None:
    rows = _table(gshp_page, "4 kW R32 unit, heating at 20 °C room and 0 °C borehole wall")
    keys = {
        "Q_ref_iu": "Q_ref_iu [W]",
        "E_tot": "E_tot [W]",
        "cop_sys": "cop_sys [-]",
        "Q_bhe": "Q_bhe [W]",
        "Q_unmet": "Q_unmet [W]",
    }
    header = [cell.strip("`") for cell in rows["Request"]]
    assert header == list(keys)
    requests = {"200 W": 200.0, "1 000 W": 1000.0, "1 065 W (just above ``Q_min``)": 1065.0, "2 000 W": 2000.0}
    assert list(rows)[1:] == list(requests)
    for label, request in requests.items():
        row = gshp.analyze_steady(Q_r_iu=-request, T0=0.0, T_a_room=20.0, T_bhe_wall=0.0)
        for name, cell in zip(header, rows[label], strict=True):
            number = row[keys[name]]
            if cell == "NaN":
                assert math.isnan(number), f"gshp.rst, {label}, {name}: the page says NaN, the model gives {number}"
            elif cell.endswith("(off)"):
                assert row["failure_reason"] == "compressor_min_speed", f"gshp.rst, {label}: the page says off"
                _quotes(re.sub(r"[ W]|\(off\)", "", cell), number, f"gshp.rst, off row, {label}, {name}")
            else:
                _quotes(re.sub(r"[ W]", "", cell), number, f"gshp.rst, speed-floor table, {label}, {name}")
        if request < 1065.0:
            assert row["failure_reason"] == "compressor_min_speed" and row["Q_unmet [W]"] == request
    (floor,) = _sentence(gshp_page, "The least the speed floor delivers is about {} kW in heating from a 0 °C")
    off = gshp.analyze_steady(Q_r_iu=-200.0, T0=0.0, T_a_room=20.0, T_bhe_wall=0.0)
    _quotes(floor, off["Q_min [W]"] / 1000.0, "gshp.rst, least delivery of the speed floor")


def test_gshp_t0_is_the_reference_temperature(gshp_page: str, gshp: GroundSourceHeatPump) -> None:
    """``T0`` moves the exergy and the reported air energy flows, not ``cop_sys`` or ``E_tot``."""
    rows = [
        gshp.analyze_steady(Q_r_iu=-4000.0, T0=T0, T_a_room=20.0, T_bhe_wall=0.0, return_dict=True)
        for T0 in (0.0, 10.0, 30.0)
    ]
    assert all(row["cop_sys [-]"] == pytest.approx(rows[0]["cop_sys [-]"], rel=1e-9) for row in rows)
    assert all(row["E_tot [W]"] == pytest.approx(rows[0]["E_tot [W]"], rel=1e-9) for row in rows)
    assert rows[1]["Q_a_iu_in [W]"] != pytest.approx(rows[0]["Q_a_iu_in [W]"])  # the air energy flows follow T0
    reference = (
        "``T0`` is the reference (dead-state) temperature in °C for exergy and for the reported air energy flows; "
        "it does not change ``cop_sys`` or ``E_tot``."
    )
    assert reference in _flat(gshp_page)
    assert "``T0`` is the outdoor air temperature" not in gshp_page
    index = _flat(_read(DOCS / "models" / "index.rst"))
    assert (
        index.count(
            "``T0`` is the reference (dead-state) temperature for exergy and for the reported air energy flows; it does not change ``cop_sys`` or ``E_tot``."
        )
        == 2
    )
    assert "only the exergy reference" not in index
    guide = _flat(_read(DOCS / "models" / "gshp.rst"))
    assert (
        "``T0`` sets the reference (dead-state) temperature in °C for exergy and for the reported air energy flows; "
        "it does not change ``cop_sys`` or ``E_tot``."
    ) in guide


# ---------------------------------------------------------------------------
# concepts/shared/ground-flow.rst and concepts/shared/ground-response.rst
# ---------------------------------------------------------------------------


def test_ground_exchanger_default_is_the_approach_temperature_method() -> None:
    page = _flat(_read(DOCS / "concepts" / "shared" / "ground-flow.rst"))
    default = inspect.signature(GroundSourceHeatPump).parameters["ground_hx_ua_per_capacity"].default
    assert default is None
    assert "``ground_hx_ua_per_capacity`` is ``None`` by default" in page
    assert "The rounded default requires" not in page
    cond, evap = _sentence(page, "{} and {} W/K for an 8 kW unit")
    model = GroundSourceHeatPump(hp_capacity=8000.0)
    _quotes(cond, model.UA_ground_rated, "ground-flow.rst, condenser UA at 8 kW")
    _quotes(evap, model.UA_ground_evap_rated, "ground-flow.rst, evaporator UA at 8 kW")
    (indoor,) = _sentence(page, "airflow, {} W/K at 8 kW.")
    _quotes(indoor, model.UA_iu_rated, "ground-flow.rst, indoor coil UA at 8 kW")
    (proportional,) = _sentence(page, "(0.18 K^-1 gives {} W/K at 8 kW)")
    rule = GroundSourceHeatPump(hp_capacity=8000.0, ground_hx_ua_per_capacity=0.18)
    _quotes(proportional, rule.UA_ground_rated, "ground-flow.rst, proportional rule at 8 kW")


#: Borehole wall temperature of the GSHP cases [°C]; their exergy reference ``T0`` is the same.
WALL_C = 10.0


def _gshp_short(ua: float = 100.0, **control):
    # 4 kW of heating at a 10 °C wall; at 100 W/K the evaporator conductance is the default's sixth.
    model = GroundSourceHeatPump(UA_ground_evap_rated=ua, **control)
    return model, lambda **kw: model.analyze_steady(-4000.0, WALL_C, 20.0, return_dict=True, T_bhe_wall=WALL_C, **kw)


def _gshpb_short(**control):
    # 8 kW into a 35 °C tank from 10 °C brine through a ground exchanger of 200 W/K.
    model = GroundSourceHeatPumpBoiler(UA_ground=200.0, **control)
    return model, lambda **kw: model.analyze_steady(35.0, 10.0, 8000.0, **kw)


DIAGNOSTICS = ("Q_HX_available [W]", "Q_ref_required [W]", "hx_capacity_margin [W]")


def _off(row: dict, delivered: str) -> None:
    assert row["failure_reason"] == "ground_hx_capacity_insufficient"
    assert row[delivered] == 0.0 and row["E_tot [W]"] == 0.0 and math.isnan(row["cop_sys [-]"])


@pytest.mark.parametrize(
    ("build", "delivered"),
    [
        (_gshp_short, "Q_ref_iu [W]"),
        (lambda **control: _gshp_short(40.0, **control), "Q_ref_iu [W]"),
        (_gshpb_short, "Q_ref_tank [W]"),
    ],
    ids=["GSHP-100W/K", "GSHP-40W/K", "GSHPB-200W/K"],
)
def test_coupled_and_prescribed_flow_stop_on_an_undersized_ground_exchanger(build, delivered) -> None:
    """ground-flow.rst, *Feasibility and reporting*, first item: no reduced duty, the attempt kept."""
    page = _flat(_read(DOCS / "concepts" / "shared" / "ground-flow.rst"))
    assert "In the coupled mode, and with a prescribed ``ground_flow_lpm``, neither model reduces the duty." in page
    assert "The row is off with ``ground_hx_capacity_insufficient``" in page
    _, coupled = build(ground_flow_control="optimal_power")
    model, constant = build()
    for row in (coupled(), constant(ground_flow_lpm=model.ground_flow_ref_lpm)):
        _off(row, delivered)
        assert row["hx_feasible"] is False and math.isnan(row["ground_flow_ratio"])
        assert all(row[key] != 0.0 for key in DIAGNOSTICS) and 0.0 < row["hx_capacity_ratio"] < 1.0
        assert row["Q_HX_available [W]"] < row["Q_ref_required [W]"]


def test_default_mode_reduces_the_duty_on_an_undersized_ground_exchanger() -> None:
    """ground-flow.rst, *Feasibility and reporting*, second item: the duty the search finds, each model's binding,
    and the off row of each model where the search finds none."""
    page = _flat(_read(DOCS / "concepts" / "shared" / "ground-flow.rst"))
    assert "In the default mode both models search for a smaller duty the exchanger carries." in page
    assert "Where the search finds one, the row runs at it" in page
    assert "the duty need not be the largest one that runs." in page
    (gshpb_binding,) = re.findall(r'GSHPB names the limit as ``capacity_binding="(\w+)"``', page)
    (gshp_binding,) = re.findall(r'GSHP reports ``capacity_binding="(\w+)"``', page)
    for (_, run), delivered, binding, request in (
        (_gshp_short(), "Q_ref_iu [W]", gshp_binding, 4000.0),
        (_gshpb_short(), "Q_ref_tank [W]", gshpb_binding, 8000.0),
    ):
        row = run()
        assert row["failure_reason"] == "none" and row["capacity_clamped"] == "max"
        assert row["capacity_binding"] == binding
        assert 0.0 < abs(row[delivered]) < request
        assert abs(row[delivered]) == pytest.approx(row["Q_max [W]"])
    # The search need not reach the largest duty that runs: GSHPB with a 15 rev/s floor through 100 W/K
    # is asked for 3 kW and runs at the duty its search finds, below a smaller request that runs as asked.
    small = GroundSourceHeatPumpBoiler(UA_ground=100.0, rps_min=15.0)
    found = small.analyze_steady(35.0, 10.0, 3000.0)
    asked = small.analyze_steady(35.0, 10.0, 2600.0)
    assert found["failure_reason"] == "none" and found["capacity_clamped"] == "max"
    assert asked["failure_reason"] == "none" and asked["capacity_clamped"] is None
    assert found["Q_ref_tank [W]"] < asked["Q_ref_tank [W]"] == pytest.approx(2600.0)
    # Off where the search finds no smaller duty that runs.
    (gshp_reason,) = re.findall(r"GSHP reports ``(\w+)`` and GSHPB ``\w+``", page)
    (gshpb_reason,) = re.findall(r"GSHP reports ``\w+`` and GSHPB ``(\w+)``", page)
    assert gshp_reason == "ground_hx_capacity_insufficient"
    assert (
        "Both then report ``hx_feasible`` true, the flow ratio zero, those heats zero and the capacity ratio NaN."
        in page
    )
    # GSHP: 4 kW through 40 W/K. GSHPB: 8 kW through 100 W/K with a 35 rev/s floor, at which no duty runs.
    gshp_off = _gshp_short(40.0)[1]()
    gshpb_off = GroundSourceHeatPumpBoiler(UA_ground=100.0, rps_min=35.0).analyze_steady(35.0, 10.0, 8000.0)
    for row, reason, delivered in (
        (gshp_off, gshp_reason, "Q_ref_iu [W]"),
        (gshpb_off, gshpb_reason, "Q_ref_tank [W]"),
    ):
        assert row["failure_reason"] == reason
        assert row[delivered] == 0.0 and row["E_tot [W]"] == 0.0 and math.isnan(row["cop_sys [-]"])
        assert row["hx_feasible"] is True and row["ground_flow_ratio"] == 0.0
        assert all(row[key] == 0.0 for key in DIAGNOSTICS) and math.isnan(row["hx_capacity_ratio"])


def test_ground_response_example_runs() -> None:
    page = _read(DOCS / "concepts" / "shared" / "ground-response.rst")
    start = page.index("   import numpy as np\n\n   from tmhp import GroundSourceHeatPumpBoiler")
    end = page.index("The heat capacities of fluid", start)
    scope: dict = {}
    exec(textwrap.dedent(page[start:end]), scope)  # the copied example must run as printed
    df = scope["df"]
    # The conditions the page states: one hour in 10-minute steps, no draw, outdoor 5 °C.
    text = _flat(page[start:end])
    (outdoor,) = re.findall(r"# outdoor ([\d.]+) °C", text)
    assert "# one hour in 10-minute steps, no draw" in text
    assert len(df) == 6
    assert df["time [s]"].diff().dropna().eq(600.0).all()
    assert df["time [s]"].iloc[-1] - df["time [s]"].iloc[0] == pytest.approx(5 * 600.0)
    assert (df["dV_tank_w_out [m3/s]"].fillna(0.0) == 0.0).all()
    assert (df["T0 [°C]"] == float(outdoor)).all()
    assert scope["model"].borehole_dynamics == "transit"


#: Loop liquids of the ``variable_Rb`` check.
FLUIDS = ("water", "MEG-25%")


@pytest.mark.parametrize("model", [GroundSourceHeatPump, GroundSourceHeatPumpBoiler])
def test_the_loop_liquid_enters_the_balance_and_water_the_flow_side_closures(model) -> None:
    """ground-flow.rst, *Module boundaries and assumptions*: which parts use ``source_fluid`` and which use water."""
    page = _flat(_read(DOCS / "concepts" / "shared" / "ground-flow.rst"))
    assert (
        "The loop liquid is the model's ``source_fluid``: its properties enter the source-side heat balance and the "
        "computed borehole resistance, while the pump pressure loss and the loop-temperature closure of the coupled "
        "mode use the properties of water. ``variable_Rb`` uses both: it converts the loop flow to a mass flow with "
        "the density of water and uses the heat capacity of water, and it computes the convection inside the pipe "
        "with the density, viscosity and thermal conductivity of the loop liquid. A liquid other than water given "
        "with ``variable_Rb`` issues a ``UserWarning``."
    ) in page
    # The computed borehole resistance follows the liquid.
    assert model(source_fluid="MEG-25%").R_b != pytest.approx(model(source_fluid="water").R_b, rel=1e-3)
    with pytest.warns(UserWarning, match="source_fluid='MEG-25%'"):
        model(source_fluid="MEG-25%", variable_Rb=True)

    # variable_Rb at a fixed loop flow of 20 L/min (its reference flow, which the resistance grid passes through).
    lpm = 20.0
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        built = {fluid: model(source_fluid=fluid, variable_Rb=True, ground_flow_ref_lpm=lpm) for fluid in FLUIDS}

    def variable(fluid: str) -> float:
        return ground_flow_state(built[fluid]._ground_settings, volume_flow=lpm / 60000.0)["R_b"]

    def resistance(fluid: str, rho_flow: float, cp: float) -> float:
        """R_b* at the loop flow, the mass flow from ``rho_flow`` and the heat capacity ``cp``."""
        m = built[fluid]
        geometry = m._ground_settings["geometry"]
        branch = lpm / 60000.0 * rho_flow / m.n_boreholes
        local, internal = calc_local_borehole_thermal_resistance(m_flow_pipe=branch, cp_f=cp, **geometry)
        return calc_effective_borehole_thermal_resistance(local, internal, m.H_b, branch, cp, "uniform_temperature")

    meg = built["MEG-25%"]
    # The convection inside the pipe takes the loop liquid's density, viscosity and conductivity ...
    geometry = meg._ground_settings["geometry"]
    assert (geometry["rho_f"], geometry["mu_f"], geometry["k_f"]) == (
        meg.source_fluid.rho,
        meg.mu_bhe_f_design,
        meg.source_fluid.k,
    )
    # ... and the mass flow and heat capacity are water's.
    for fluid in FLUIDS:
        assert variable(fluid) == pytest.approx(resistance(fluid, rho_w, c_w), rel=1e-9)
    # So the variable resistance differs between the liquids, and for the mixture from the computed (fixed) one,
    # which takes the mixture's density and heat capacity throughout.
    assert variable("MEG-25%") > variable("water") * (1.0 + 1e-3)
    assert meg.R_b == pytest.approx(resistance("MEG-25%", meg.source_fluid.rho, meg.source_fluid.cp), rel=1e-9)
    assert abs(meg.R_b - variable("MEG-25%")) > 1e-3 * meg.R_b
