"""*Compare refrigerants*, *Refrigerants and CoolProp* and *Plot the refrigerant cycle* state what the library gives.

The fluids the pages recommend have to run, the ones they call unavailable have to fail, and the tables and the
sentences quote the default machines.
"""

from __future__ import annotations

import json
import re
import warnings

import CoolProp.CoolProp as CP
import pytest
from scripts.data.figures.refrigerant_limits import REFRIGERANTS

import tmhp
from tmhp.compressor_envelope import CONDENSING_TEMP_MAX_C, condensing_tank_cutout, condensing_tank_reach

from ._docs_figures import quotes, sentence, states, table
from .test_docs_examples import REPO_ROOT, _find_block, _rst_python_blocks

DOCS = REPO_ROOT / "docs/source"
GUIDE = DOCS / "tutorials/swap-refrigerant.rst"
GUIDE_TEXT = GUIDE.read_text(encoding="utf-8")
THEORY_TEXT = (DOCS / "concepts/refrigerant-and-coolprop.rst").read_text(encoding="utf-8")
#: 100-year GWP in Regulation (EU) 2024/573: Annex I (HFC), Annex II (HFO), Annex VI (others).
GWP = {
    "R32": 675,
    "R125": 3500,
    "R134a": 1430,
    "R1234yf": 0.501,
    "R1234ze(E)": 1.37,
    "R290": 0.02,
    "R600a": 0,
    "R717": 0,
}
BLENDS = {"R410A": {"R32": 0.5, "R125": 0.5}, "R407C": {"R32": 0.23, "R125": 0.25, "R134a": 0.52}}


def _boiler(ref: str, **options: float) -> tmhp.AirSourceHeatPumpBoiler:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)
        return tmhp.AirSourceHeatPumpBoiler(ref=ref, **options)


def test_the_table_lists_each_refrigerant_of_the_chart_with_its_compressor_and_its_gwp() -> None:
    rows = table(GUIDE_TEXT, "Size of the compressor, climate effect and safety")
    del rows["Refrigerant"]
    assert list(rows) == REFRIGERANTS
    for ref, (displacement, gwp, _safety) in rows.items():
        boiler = _boiler(ref)
        quotes(displacement, boiler.V_cmp_ref * 1e6 / (boiler.hp_capacity / 1000), f"{ref} displacement per kW")
        parts = BLENDS.get(ref, {ref: 1.0})
        # A half rounds up, as the 2,087.5 of R410A is always given.
        states(gwp, sum(share * GWP[part] for part, share in parts.items()) + 1e-6, f"{ref} GWP")
    (larger,) = sentence(GUIDE_TEXT, "R600a needs a compressor {} times as large as R290 for the same duty.")
    quotes(larger, _boiler("R600a").V_cmp_ref / _boiler("R290").V_cmp_ref, "displacement of R600a over R290")


@pytest.mark.parametrize("ref", REFRIGERANTS)
def test_a_tank_at_the_set_point_of_the_chart_is_heated_and_one_at_the_limit_is_not(ref: str) -> None:
    drawn = json.loads((DOCS / "_static/data/figures/refrigerant-limits.json").read_text(encoding="utf-8"))
    ((limit, water),) = [row[1:3] for row in drawn["table"]["rows"] if row[0] == ref]
    assert limit == CONDENSING_TEMP_MAX_C[ref] == _boiler(ref).T_cond_max
    # The hot discharge gas of ammonia stops it earlier, unless its suction is cooled (the next test).
    boiler = _boiler(ref, **({"x_suction_min": 0.9} if ref == "R717" else {}))
    # The set point is that of the rating point's outdoor air.
    point = dict(T0=boiler.charge_limit_reference_C, Q_ref_tank=boiler.hp_capacity)
    row = boiler.analyze_steady(T_tank_w=water - 0.1, **point)
    assert row["failure_reason"] == "none" and row["Q_ref_tank [W]"] > 0.0
    # Warmer air, where no other limit refuses the hotter tank first.
    row = boiler.analyze_steady(T_tank_w=limit, T0=20.0, Q_ref_tank=8000.0)
    assert row["failure_reason"] == "condensing_temp_above_max"


def test_the_discharge_limit_stops_ammonia_below_the_set_point_of_the_chart() -> None:
    limit, warm, T_warm, cool, T_cool, drawn, quality, T_cooled = sentence(
        GUIDE_TEXT,
        "With the suction dry, as by default, its machine is stopped by the discharge limit ``T_dis_max`` ({} °C) before "
        "that: it heats a tank to {} °C in outdoor air of {} °C and to {} °C at {} °C, not to the {} °C of the chart. "
        "Cooling the suction with ``x_suction_min={}`` takes it there at {} °C",
    )
    boiler = _boiler("R717")
    assert boiler.T_dis_max == float(limit) and boiler.x_suction_min == 1.0
    quotes(drawn, boiler.T_tank_w_upper_bound, "highest set point with R717")
    for tank, T0 in ((warm, T_warm), (cool, T_cool)):
        heated, refused = (
            boiler.analyze_steady(T_tank_w=float(tank) + above, T0=float(T0), Q_ref_tank=8000.0) for above in (0.0, 1.0)
        )
        assert heated["Q_ref_tank [W]"] > 0.0, tank
        assert refused["Q_ref_tank [W]"] == 0.0 and refused["failure_reason"] == "discharge_temp_above_max", tank
    cooled = _boiler("R717", x_suction_min=float(quality))
    row = cooled.analyze_steady(T_tank_w=boiler.T_tank_w_upper_bound, T0=float(T_cooled), Q_ref_tank=8000.0)
    assert row["Q_ref_tank [W]"] == pytest.approx(8000.0) and row["quality_ref_cmp_in [-]"] < 1.0


def test_the_caption_says_how_far_the_water_stays_below_the_limit() -> None:
    least, most, glide, full = sentence(
        GUIDE_TEXT,
        "For most refrigerants it lies {} to {} K below the limit, the temperature difference its heat exchanger needs at "
        "the smallest duty. R407C condenses over a range of temperatures and loses another {} K. With R717 the discharge "
        "temperature and with R600a the pressure ratio rule out charging at a reduced duty, and {} K remain, the "
        "difference at full duty.",
    )
    at_full_duty = {"R717": "discharge_temp_above_max", "R600a": "pressure_ratio"}
    reduced = []
    for ref, limit in CONDENSING_TEMP_MAX_C.items():
        boiler = _boiler(ref, T_tank_w_upper_bound=limit)
        below = limit - boiler.T_tank_w_upper_bound
        # At the cut-out, asked for the nameplate duty in the rating point's outdoor air.
        cut_out = condensing_tank_cutout(boiler)
        row = boiler.analyze_steady(cut_out, boiler.charge_limit_reference_C, Q_ref_tank=boiler.hp_capacity)
        if ref in at_full_duty:
            quotes(full, below, ref)
            assert boiler.T_tank_w_upper_bound == pytest.approx(cut_out)
            assert at_full_duty[ref] in (row["failure_reason"], row["capacity_binding"]), ref
        elif ref != "IsoButane":  # another name of R600a
            assert row["Q_ref_tank [W]"] == pytest.approx(boiler.hp_capacity, rel=1e-3), ref
            reduced.append(below - (boiler.T_cond_max - condensing_tank_reach(boiler)))
            if ref == "R407C":
                quotes(glide, boiler.T_cond_max - condensing_tank_reach(boiler), "the glide of R407C")
    quotes(least, min(reduced), "least difference at the smallest duty")
    quotes(most, max(reduced), "largest difference at the smallest duty")


@pytest.mark.parametrize("ref", ["R454B", "R513A"])
@pytest.mark.parametrize("model", [tmhp.AirSourceHeatPump, tmhp.AirSourceHeatPumpBoiler])
def test_the_blends_named_as_unavailable_are_refused(model: type, ref: str) -> None:
    assert "- **R454B** and **R513A** raise a ``ValueError``: CoolProp has no fluid of these names" in re.sub(
        r"\s+", " ", GUIDE_TEXT
    )
    with pytest.raises(ValueError, match="is a valid fluid"):
        model(ref=ref)


@pytest.mark.filterwarnings("ignore::tmhp.OperatingLimitWarning")
def test_the_sweep_gives_the_table_and_the_sentences_that_read_it() -> None:
    scope: dict = {}
    exec(_find_block(_rst_python_blocks(GUIDE), "refrigerants = ["), scope)
    df = scope["df"]
    rows = table(GUIDE_TEXT, "8 kW to a 55 °C tank at 5 °C outdoors")
    assert rows.pop("Result") == list(df.columns) == scope["refrigerants"]
    keys = {
        "Evaporating temperature [°C]": ("T_ref_evap_sat [°C]", 1.0),
        "Condensing temperature [°C]": ("T_ref_cond_sat_v [°C]", 1.0),
        "Evaporating pressure [MPa]": ("P_ref_evap_sat [Pa]", 1e6),
        "Condensing pressure [MPa]": ("P_ref_cond_sat_v [Pa]", 1e6),
        "Compressor power [kW]": ("E_cmp [W]", 1e3),
        "System COP [-]": ("cop_sys [-]", 1.0),
    }
    assert list(rows) == list(keys)
    for name, cells in rows.items():
        key, unit = keys[name]
        for ref, cell in zip(df.columns, cells, strict=True):
            quotes(cell, df.loc[key, ref] / unit, f"{ref}: {name}")
    assert (df.loc["failure_reason"] == "none").all()
    (spread,) = sentence(GUIDE_TEXT, "Evaporating and condensing temperature agree within {} K")
    for key in ("T_ref_evap_sat [°C]", "T_ref_cond_sat_v [°C]"):
        assert df.loc[key].max() - df.loc[key].min() < float(spread)
    pressure = df.loc["P_ref_cond_sat_v [Pa]"]
    assert 0.5 < pressure["R290"] / pressure["R32"] < 0.56 and pressure.astype(float).idxmin() == "R134a"
    (apart,) = sentence(GUIDE_TEXT, "The best and the worst are {} % apart here.")
    quotes(apart, 100 * (df.loc["cop_sys [-]"].max() / df.loc["cop_sys [-]"].min() - 1), "span of the system COP")


def test_the_theory_page_gives_the_default_compressors() -> None:
    rows = table(THEORY_TEXT, "Default compressor by refrigerant")
    fluids = rows.pop("Model")
    speeds = []
    for name, model in (("15 kW ASHPB", tmhp.AirSourceHeatPumpBoiler), ("8 kW GSHPB", tmhp.GroundSourceHeatPumpBoiler)):
        for ref, displacement, speed in zip(
            fluids, rows[f"{name}: displacement [cm³/rev]"], rows[f"{name}: rated speed [rev/s]"], strict=True
        ):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)
                machine = model(ref=ref)
            assert name.startswith(f"{machine.hp_capacity / 1000:g} kW ")
            quotes(displacement, machine.V_cmp_ref * 1e6, f"{name}, {ref}: displacement")
            quotes(speed, machine.rps_rated, f"{name}, {ref}: rated speed")
            speeds.append(machine.rps_rated)
    assert min(speeds) > 30 and max(speeds) < 110


def test_a_tank_above_the_limit_and_one_above_the_critical_temperature_fail_as_the_theory_page_says() -> None:
    boiler = _boiler("R32")
    critical = CP.PropsSI("Tcrit", "R32") - 273.15
    for tank, reason in ((critical - 5.0, "condensing_temp_above_max"), (critical + 2.0, "cycle_invalid")):
        assert boiler.analyze_steady(T_tank_w=tank, T0=7.0, Q_ref_tank=8000.0)["failure_reason"] == reason


def test_the_compression_of_the_plotted_cycle_loses_the_share_the_caption_gives() -> None:
    page = (DOCS / "tutorials/visualize-the-cycle.rst").read_text(encoding="utf-8")
    (share,) = sentence(page, "losses in the compressor raise the entropy, and they are {} % of the enthalpy rise.")
    row = _boiler("R32", defrost=False).analyze_steady(T_tank_w=60.0, T0=12.0, Q_ref_tank=8000.0)
    start, end = row["h_ref_cmp_in [J/kg]"], row["h_ref_cmp_out [J/kg]"]
    ideal = CP.PropsSI("H", "P", row["P_ref_cmp_out [Pa]"], "S", row["s_ref_cmp_in [J/(kg·K)]"], "R32")
    quotes(share, 100 * (end - ideal) / (end - start), "share of the enthalpy rise that is loss")
