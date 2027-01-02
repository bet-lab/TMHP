"""The study of the indoor coil's conductance with the wet coil (``validation/indoor_ua_wet_coil``, #220).

The study solves, from each catalogue cooling row's total capacity and sensible
heat ratio, the coil temperature and the conductance the model's wet coil needs
to print that row, runs the cooling and the heating rows with that conductance,
splits what is left of the COP bias along the axes of the efficiency map, tests
candidate rules, and runs each rule as the default
(``validation/results/indoor_ua_wet_coil_once/``). Checked here:

- the inversion: it is the inverse of the model's own coil;
- the committed coils and a sample of the model rows, rerun (``rel=1e-6``, as
  the other studies in ``tests/test_study_results_current.py``; saturation
  temperatures as ``tests/test_wet_coil_shr_study.py`` holds them), with the
  wet and the heating pass equal to the shipped parity results and the dry
  and the wet pass equal to the wet-coil study's;
- the tables and the manifest, recomputed from the committed rows;
- the record: made by the script as it is, from a commit, all of its files;
- what the study found, in the direction it is reported;
- the figures ``docs/source/validation/indoor-coil.rst`` quotes from it.

The pins of what the study found were re-recorded when the suction became dry at the set superheat (#357), and
on the ten-constant compressor maps (#442).
"""

from __future__ import annotations

import io
import json
import math
import re
from pathlib import Path

import pandas as pd
import pytest
from validation.indoor_ua_wet_coil import simulate as study
from validation.parity.spec import room_humidity

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS = REPO_ROOT / "validation" / "results"
OUT = RESULTS / "indoor_ua_wet_coil_once"

HINT = "모델 동작이 바뀌었다. `python -m validation.indoor_ua_wet_coil.simulate` 로 이 연구를 다시 만들어라"

TABLES = (
    study.UA_POINTS_NAME,
    study.UA_UNITS_NAME,
    study.COOLING_NAME,
    study.BY_UNIT_NAME,
    study.BY_PR_NAME,
    study.BY_SPEED_NAME,
    study.BY_TEVAP_NAME,
    study.BY_INDOOR_NAME,
    study.HEATING_NAME,
    study.HEATING_UNITS_NAME,
    study.RULES_NAME,
    study.SCAN_NAME,
    study.SCAN_SUMMARY_NAME,
    study.DEFAULT_NAME,
    study.DEFAULT_SUMMARY_NAME,
    study.HELD_UA_POINTS_NAME,
    study.HELD_UA_UNITS_NAME,
    study.HELD_COOLING_NAME,
    study.HELD_RULES_NAME,
)


def _read(name: str) -> pd.DataFrame:
    return pd.read_csv(OUT / name)


@pytest.fixture(scope="module")
def committed() -> dict[str, pd.DataFrame]:
    return {name: _read(name) for name in TABLES}


#: Saturation temperatures of a rerun row [K]: a Celsius value has no relative scale, so they are compared
#: in kelvin, to the tolerance ``tests/test_wet_coil_shr_study.py`` holds its rerun rows to
#: (``RERUN_T_EVAP_ABS_K``; the files are written on macOS, and a rerun on Linux differs by up to
#: 2.5e-5 K there).
RERUN_T_SAT_ABS_K = 1e-4


def _mismatches(fresh: pd.DataFrame, old: pd.DataFrame, *, rerun: bool = False) -> list[str]:
    """Cells of ``fresh`` that differ from ``old``: ``rel=1e-6`` for numbers, everything else exactly.

    ``rerun``: the rows were solved again, on a platform that need not be the one the files were written
    on; the evaporating and condensing temperatures are then held to :data:`RERUN_T_SAT_ABS_K`.
    """
    fresh = pd.read_csv(io.StringIO(fresh.to_csv(index=False)))
    old = pd.read_csv(io.StringIO(old.to_csv(index=False)))
    assert list(fresh.columns) == list(old.columns) and len(fresh) == len(old), f"shape changed. {HINT}."
    out = []
    for i in range(len(fresh)):
        for column in fresh.columns:
            new, was = fresh.at[i, column], old.at[i, column]
            if pd.isna(new) and pd.isna(was):
                continue
            numbers = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (new, was))
            saturation = rerun and (column.startswith(("T_evap_C_", "T_cond_C_")) or column == "T_sat_indoor_C")
            abs_ = RERUN_T_SAT_ABS_K if saturation else 1e-9
            same = new == pytest.approx(was, rel=1e-6, abs=abs_) if numbers else new == was
            if not same:
                out.append(f"row {i} {column}: committed {was!r}, now {new!r}")
    return out


# ---------------------------------------------------------------------------
# The inversion
# ---------------------------------------------------------------------------


def test_coil_from_ratio_is_the_inverse_of_the_models_coil():
    """FTXM35A at its rating point: 3.5 kW net at a ratio of 0.82, 27 / 19 degC, 0.2067 m3/s, a 20.67 W fan."""
    rh = room_humidity(27.0, 19.0)
    q_W, fan_W, airflow = 3500.0, 20.67, 0.2067
    coil = study._coil_of_published(27.0, rh, q_W, airflow, 0.82, fan_W)
    assert coil["solve"] == "ok"
    assert coil["T_adp_C"] == pytest.approx(12.80, abs=0.01)
    assert coil["contact_factor"] == pytest.approx(0.833, abs=1e-3) and coil["UA_W_K"] == pytest.approx(437.4, abs=0.1)
    assert coil["conductance_W_K"] == pytest.approx(coil["contact_factor"] * coil["C_air_W_K"], rel=1e-12)
    # The model's coil, given that conductance at that airflow and coil temperature, carries the heat at the ratio.
    on_coil = study.catalogue_ratio_on_the_coil(0.82, q_W, fan_W)
    assert study.coil_closure(27.0, rh, q_W + fan_W, airflow, coil) == pytest.approx(on_coil, abs=1e-9)
    # A higher ratio is a warmer coil and, for the same heat, a larger conductance.
    warmer = study._coil_of_published(27.0, rh, q_W, airflow, 0.82 + study.SHR_ROUNDING, fan_W)
    assert warmer["T_adp_C"] > coil["T_adp_C"] and warmer["UA_W_K"] > coil["UA_W_K"]
    # The fan heat on both capacities raises the ratio on the coil a little, and the conductance with it.
    assert study._coil_of_published(27.0, rh, q_W, airflow, 0.82, 0.0)["UA_W_K"] < coil["UA_W_K"]
    # Rows with no such coil say why.
    assert study._coil_of_published(27.0, rh, q_W, airflow, 1.0, 0.0)["solve"] == "ratio_one"
    assert study._coil_of_published(27.0, rh, q_W, airflow, 0.55, 0.0)["solve"] == "below_coil_line"
    starved = study._coil_of_published(27.0, rh, q_W, airflow / 2.0, 0.82, fan_W)
    assert starved["solve"] == "contact_factor_one" and math.isnan(starved["UA_W_K"])
    assert math.isnan(study.coil_closure(27.0, rh, q_W + fan_W, airflow / 2.0, starved))


def test_the_study_computes_with_nothing_outside_its_record():
    """What a run records is the model, the harness, the catalogues and this script: it imports nothing else that computes.

    The reading of a row is the harness's. The coil line is also in the wet-coil study; this study has its own,
    and the two give the same values.
    """
    import re

    from validation.wet_coil_shr import simulate as wet_study

    source = (REPO_ROOT / study.SCRIPT).read_text(encoding="utf-8")
    imported = set(re.findall(r"^\s*(?:from|import)\s+(validation[\w.]*)", source, flags=re.M))
    # The harness (within the recorded source state) and the helper that writes the record.
    assert imported == {"validation", "validation.parity.run", "validation.parity.spec"}, imported
    assert re.findall(r"^\s*from validation import (\w+)", source, flags=re.M) == ["study_provenance"]
    for t_db, t_wb, shr in ((27.0, 19.0, 0.74), (20.0, 14.0, 0.93), (32.0, 24.0, 0.59), (26.7, 19.4, 0.66)):
        rh = room_humidity(t_db, t_wb)
        assert study.apparatus_dew_point(t_db, rh, shr) == wet_study.apparatus_dew_point(t_db, rh, shr)
    assert math.isnan(study.apparatus_dew_point(27.0, room_humidity(27.0, 19.0), 0.55))
    assert study.catalogue_ratio_on_the_coil(0.74, 4200.0, 22.0) == wet_study.catalogue_ratio_on_the_coil(
        0.74, 4200.0, 22.0
    )


def test_rules_give_back_what_they_were_fitted_to():
    units = pd.DataFrame(
        {
            "slug": ["a", "b", "c"],
            "nominal_kW": [2.0, 3.0, 5.0],
            "airflow_m3_s": [0.15, 0.20, 0.25],
            "UA_W_K": [300.0, 400.0, 500.0],
        }
    )
    units["conductance_W_K"] = [
        study.conductance_at_rating(ua, v) for ua, v in zip(units.UA_W_K, units.airflow_m3_s, strict=True)
    ]
    # Proportional to the airflow, exactly: the airflow rules recover it, with an exponent of 1.
    assert study.fit_rule("airflow", units)["k"] == pytest.approx(2000.0, rel=1e-12)
    power = study.fit_rule("airflow_power", units)
    assert power["n"] == pytest.approx(1.0, abs=1e-12)
    assert study.rule_ua("airflow_power", power, 3000.0, 0.20) == pytest.approx(400.0, rel=1e-12)
    assert study.rule_ua("constant", study.fit_rule("constant", units), 3000.0, 0.20) == pytest.approx(
        (300.0 * 400.0 * 500.0) ** (1.0 / 3.0), rel=1e-12
    )
    # A conductance on the driving difference the airflow cannot carry has no coil.
    assert math.isnan(study.rule_ua("conductance", {"k": 1.0e4}, 3000.0, 0.20))
    conductance = study.rule_ua("conductance", {"k": 150.0}, 3000.0, 0.20)
    assert study.conductance_at_rating(conductance, 0.20) == pytest.approx(150.0, rel=1e-12)


def test_map_position_is_the_data_domain_of_the_efficiency_map():
    """The chord of the map's (pressure ratio, evaporating temperature) hull, and the flag the model itself sets."""
    from tmhp.compressor_efficiency import DOMAIN, efficiency_extrapolated

    low, high = study.map_pressure_ratio_range(10.0)
    assert low == pytest.approx(1.631, abs=1e-3) and high == pytest.approx(5.07, abs=0.01)
    assert DOMAIN.hull_PR_Te.contains(low * 1.001, 10.0) and not DOMAIN.hull_PR_Te.contains(low * 0.999, 10.0)
    assert all(math.isnan(v) for v in study.map_pressure_ratio_range(40.0))  # no data that warm
    for pr, rps, t_evap in (
        (1.5, 42.0, 17.0),
        (1.9, 42.0, 14.0),
        (2.4, 48.0, 9.0),
        (2.4, 25.0, 9.0),
        (1.55, 45.0, 19.9),
    ):
        where = study.map_position("x", pr, rps, t_evap)
        assert (where["outside_map_pr_x"] or where["outside_map_speed_x"]) == efficiency_extrapolated(
            None, pr, rps, t_evap
        ), (pr, rps, t_evap)
    assert study.map_position("x", 1.5, 42.0, 17.0)["outside_map_pr_x"]  # the cycle's floor at a warm evaporator
    assert not study.map_position("x", 1.5, 42.0, 17.0)["outside_map_speed_x"]
    assert study.map_position("x", 2.4, 25.0, 9.0) == {
        "map_pr_min_x": pytest.approx(study.map_pressure_ratio_range(9.0)[0]),
        "outside_map_speed_x": True,
        "outside_map_pr_x": False,
    }
    # A row that was not scored is in neither.
    assert study.map_position("x", math.nan, math.nan, math.nan)["outside_map_pr_x"] is False


# ---------------------------------------------------------------------------
# The committed rows, rerun
# ---------------------------------------------------------------------------


def test_committed_coils_are_those_of_the_catalogues(committed):
    for slug, name in (("daikin_rxm35a", study.UA_POINTS_NAME), ("fujitsu_asuh12lpas", study.HELD_UA_POINTS_NAME)):
        old = committed[name]
        mismatches = _mismatches(study.catalogue_coils(slug), old[old.slug == slug].reset_index(drop=True))
        assert not mismatches, f"{name}: {HINT}.\n  " + "\n  ".join(mismatches[:15])
    # The unit tables are those of the committed rows.
    assert not _mismatches(study.ua_by_unit(committed[study.UA_POINTS_NAME]), committed[study.UA_UNITS_NAME])
    assert not _mismatches(study.ua_by_unit(committed[study.HELD_UA_POINTS_NAME]), committed[study.HELD_UA_UNITS_NAME])


def test_sample_rows_reproduce_and_the_shipped_passes_are_the_shipped_ones(committed):
    units, held_units = committed[study.UA_UNITS_NAME], committed[study.HELD_UA_UNITS_NAME]
    loo, for_held = study.leave_one_out(units), study.rules_for_held(units, held_units)
    mismatches = []
    # The rating point and the wettest row of the smallest and the largest unit; the rating point of a held unit.
    for slug, ids, table, of_units, rules in (
        ("daikin_rxm20a", (23, 36), study.COOLING_NAME, units, loo),
        ("daikin_rxm50a", (23, 36), study.COOLING_NAME, units, loo),
        ("fujitsu_asuh09lpas", (58,), study.HELD_COOLING_NAME, held_units, for_held),
    ):
        fresh = study.run_cooling(slug, study.cooling_conductances(slug, of_units, rules), point_ids=ids)
        old = committed[table]
        old = old[(old.slug == slug) & old.point_id.isin(ids)].reset_index(drop=True)
        mismatches += [f"{slug} {m}" for m in _mismatches(fresh, old, rerun=True)]
        assert study.parity_gate(fresh, "wet") <= 1e-6, slug
    # Two heating rows of the largest unit: the coldest, and 6 degC wet bulb outdoors at 20 degC indoors.
    fresh = study.run_heating(
        "daikin_rxm50a", study.heating_conductances("daikin_rxm50a", units, loo), point_ids=(37, 47)
    )
    old = committed[study.HEATING_NAME]
    old = old[(old.slug == "daikin_rxm50a") & old.point_id.isin((37, 47))].reset_index(drop=True)
    mismatches += [f"heating {m}" for m in _mismatches(fresh, old, rerun=True)]
    assert study.parity_gate(fresh, "heat") <= 1e-6
    # The rules as the default, the rating row and one heating row of the largest unit.
    as_default = study.default_conductances(units)
    fresh = study.run_defaults("daikin_rxm50a", as_default, point_ids={"cooling": (23,), "heating": (47,)})
    old = committed[study.DEFAULT_NAME]
    old = old[(old.slug == "daikin_rxm50a") & old.point_id.isin((23, 47))].reset_index(drop=True)
    mismatches += [f"default {m}" for m in _mismatches(fresh, old, rerun=True)]
    # The scan of the conductance, the same two rows.
    fresh = study.run_scan("daikin_rxm50a", point_ids={"cooling": (23,), "heating": (47,)})
    old = committed[study.SCAN_NAME]
    old = old[(old.slug == "daikin_rxm50a") & old.point_id.isin((23, 47))].reset_index(drop=True)
    mismatches += [f"scan {m}" for m in _mismatches(fresh, old, rerun=True)]
    assert not mismatches, f"validation/results/indoor_ua_wet_coil_once: {HINT}.\n  " + "\n  ".join(mismatches[:15])


def test_tables_and_manifest_are_those_of_the_committed_rows(committed):
    points, held, heating = (committed[n] for n in (study.COOLING_NAME, study.HELD_COOLING_NAME, study.HEATING_NAME))
    units, held_units = committed[study.UA_UNITS_NAME], committed[study.HELD_UA_UNITS_NAME]
    assert len(points) == len(heating) == 180 and list(dict.fromkeys(points.slug)) == list(study.UNITS)
    assert len(held) == 144 and list(dict.fromkeys(held.slug)) == list(study.HELD_UNITS)
    assert set(points.status) == {"adopted"} and set(held.status) == {"hold"}
    assert study.parity_gate(points, "wet") <= 1e-6 and study.parity_gate(held, "wet") <= 1e-6
    assert study.parity_gate(heating, "heat") <= 1e-6
    # The two passes are those of the study this one starts from, row for row.
    wet_study = pd.read_csv(RESULTS / "wet_coil_shr_once" / "wet_coil_shr_once.csv")
    cops = ["cop_dry", "cop_wet"]
    both = points.merge(wet_study[["slug", "point_id", *cops]], on=["slug", "point_id"], suffixes=("", "_other"))
    assert len(both) == 180
    for cop in cops:
        assert ((both[cop] - both[f"{cop}_other"]).abs() <= 1e-6 * both[f"{cop}_other"]).all(), cop
    loo = study.with_model_results(study.leave_one_out(units), points, heating)
    for_held = study.with_model_results(study.rules_for_held(units, held_units), held)
    defaults = committed[study.DEFAULT_NAME]
    assert len(defaults) == len(study.RULES) * len(study.DEFAULT_PATHS) * 180
    # The default passes run the conductances the rules give when fitted on the five units.
    as_default = study.default_conductances(units).set_index(["rule", "slug"]).sort_index().UA_rule_W_K
    run_with = defaults.groupby(["rule", "slug"]).UA_W_K.agg(["min", "max"])
    assert (run_with["min"] == run_with["max"]).all()
    assert run_with["min"].to_dict() == pytest.approx(as_default.to_dict(), rel=1e-12)
    for name, fresh in (
        (study.BY_UNIT_NAME, study.bias_by_unit(points)),
        (study.BY_PR_NAME, study.bias_by_pressure_ratio(points)),
        (study.BY_SPEED_NAME, study.bias_by_speed(points)),
        (study.BY_TEVAP_NAME, study.bias_by_evaporating_temperature(points)),
        (study.BY_INDOOR_NAME, study.bias_by_indoor_condition(points)),
        (study.HEATING_UNITS_NAME, study.heating_by_unit(heating)),
        (study.RULES_NAME, loo),
        (study.SCAN_SUMMARY_NAME, study.scan_summary(committed[study.SCAN_NAME])),
        (study.DEFAULT_SUMMARY_NAME, study.default_summary(defaults, points, heating)),
        (study.HELD_RULES_NAME, for_held),
    ):
        assert not _mismatches(fresh, committed[name]), name

    def strict(constant):
        raise AssertionError(f"{constant} in the manifest")

    manifest = json.loads((OUT / study.MANIFEST_NAME).read_text(encoding="utf-8"), parse_constant=strict)
    assert manifest["units"] == list(study.UNITS) and manifest["held_units"] == list(study.HELD_UNITS)
    assert manifest["cooling_rows"] == {**dict.fromkeys(study.UNITS, 36), **dict.fromkeys(study.HELD_UNITS, 72)}
    assert manifest["heating_rows"] == dict.fromkeys(study.UNITS, 36)
    assert manifest["shipped_passes_vs_committed_parity_max_rel_cop_difference"] <= 1e-6
    assert manifest["efficiency_map"] == study._json_ready(study.efficiency_map_data())
    recomputed = {
        "headline": study.headline(units, points, heating),
        "headline_held": study.headline(held_units, held),
        "rules_leave_one_out": study.rule_summary(loo),
        "rules_held": study.rule_summary(for_held),
        "rules_fitted_on_the_adopted_units": {rule: study.fit_rule(rule, units) for rule in study.RULES},
    }
    for key, numbers in recomputed.items():
        fresh, stored = _flat(study._json_ready(numbers)), _flat(manifest[key])
        assert set(fresh) == set(stored), key
        for name, value in fresh.items():
            if value is None:
                assert stored[name] is None, (key, name)  # undefined: null, not NaN
            else:
                assert value == pytest.approx(stored[name], rel=1e-6, abs=1e-9), (key, name)


def _flat(numbers: dict, prefix: str = "") -> dict:
    out: dict = {}
    for key, value in numbers.items():
        if isinstance(value, dict):
            out.update(_flat(value, f"{prefix}{key}."))
        else:
            out[f"{prefix}{key}"] = value
    return out


def test_record_vouches_for_the_script_that_made_the_files():
    """The record names a commit that holds the script as it is now, run with nothing uncommitted."""
    from validation.parity.run import _git

    record = json.loads((OUT / "provenance.json").read_text(encoding="utf-8"))
    assert record["dirty"] is False and record["script"] == study.SCRIPT
    assert record["command"] == study.COMMAND  # the whole study, into its own folder
    assert record["study_script_uncommitted"] is False, f"made with an uncommitted script. {HINT}."
    names = (*TABLES, study.MANIFEST_NAME)
    assert record["outputs"] == sorted(f"validation/results/indoor_ua_wet_coil_once/{name}" for name in names)
    assert sorted(p.name for p in OUT.iterdir()) == sorted((*names, "provenance.json"))
    blob = _git("hash-object", study.SCRIPT)
    if not blob:
        pytest.skip("git is not available")
    assert record["study_script_blob"] == blob, f"the study script changed after the files were made. {HINT}."
    # Where the recorded commit is in this clone (not in a shallow one), it holds that same script.
    at_commit = _git("rev-parse", f"{record['git_head']}:{study.SCRIPT}")
    assert at_commit in ("", blob), "the record's commit holds another version of the study script"


def test_a_module_loaded_by_the_import_system_records_nothing(tmp_path):
    """Its source bytes are not known, so ``run`` called on it directly refuses before computing."""
    assert study._SOURCE is None
    out = tmp_path / "out"
    with pytest.raises(SystemExit, match="has to be run through main"):
        study.run(["--out-dir", str(out)])
    assert not out.exists()


def test_the_command_line_runs_the_whole_study_only(capsys):
    with pytest.raises(SystemExit):
        study.main(["--unit", "daikin_rxm20a"])
    assert "unrecognized arguments" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# What the study found
# ---------------------------------------------------------------------------

SMALL, LARGE = "daikin_rxm20a", "daikin_rxm50a"


def _numbers(committed) -> dict:
    return study.headline(committed[study.UA_UNITS_NAME], committed[study.COOLING_NAME], committed[study.HEATING_NAME])


def test_the_published_ratio_fixes_one_conductance_per_unit(committed):
    """Step 1 involves no compressor: these are the values of the first run of the study, to the digit."""
    units = committed[study.UA_UNITS_NAME].set_index("slug")
    coils = committed[study.UA_POINTS_NAME]
    # 172 of the 180 rows publish a ratio below 1 and all of those have a coil; the model's coil gives it back.
    assert units.rows_solved.sum() == 172 and units.rows_ratio_one.sum() == 8
    assert units.rows_below_coil_line.sum() == units.rows_contact_factor_one.sum() == 0
    assert units.shr_closure_abs_error_max.max() < 1e-9
    # One value per unit, to the two decimals of the ratio: the spread is that of the rounding, most rows'
    # rounding band holds the unit's value, and the value does not move with the outdoor temperature.
    assert (units.UA_spread_pct < units.rounding_half_width_pct).all() and units.UA_spread_pct.max() < 3.5
    assert units.rows_rounding_band_holds_UA.sum() == 156
    assert (units.UA_slope_pct_per_K_outdoor.abs() < 2.0 * units.UA_slope_se_pct_per_K_outdoor).all()
    assert units.UA_slope_pct_per_K_outdoor.abs().max() < 0.1
    # ... and for the largest unit falls a little with the indoor temperature (5 % over the 12 K of the table).
    assert units.UA_slope_pct_per_K_indoor[LARGE] == pytest.approx(-0.39, abs=0.01)
    # The values, 2.0 to 5.0 kW: not proportional to the nameplate, nor to the airflow.
    assert [round(v) for v in units.UA_W_K] == [382, 444, 432, 359, 337]
    assert [round(v, 3) for v in units.UA_per_W_nameplate] == [0.191, 0.178, 0.124, 0.086, 0.067]
    assert units.UA_per_m3_s.iloc[0] / units.UA_per_m3_s.iloc[-1] > 1.5
    # The default is the nameplate over the rating-point LMTD of 6.5 K (0.84 to 2.37 with the rule of 0.16 W/K
    # per W before the rating-point LMTD defaults, #311).
    assert [round(v, 2) for v in units.UA_shipped_over_solved] == [0.81, 0.87, 1.25, 1.80, 2.28]
    # The heat per kelvin of driving difference is within 2 % of 198 W/K for the four larger units.
    assert [round(v) for v in units.conductance_W_K] == [172, 199, 203, 196, 195]
    # The fan heat (the model's rated indoor fan power) is a small part of it.
    assert ((units.UA_W_K / units.UA_no_fan_W_K - 1.0).between(0.02, 0.03)).all()
    assert coils.fan_W.between(17.0, 23.5).all()


def test_what_the_conductance_of_the_ratio_does_in_cooling(committed):
    numbers = _numbers(committed)
    by_unit = committed[study.BY_UNIT_NAME].set_index("slug")
    slugs = list(study.UNITS)
    # The two coils with the shipped conductance: the dry one, and the wet one of the parity results (-15.60 and
    # -5.81 % before #442; -12.85 and -3.10 % before the rating-point LMTD defaults, #311, whose outdoor coil is
    # smaller for these 2-5 kW units).
    assert numbers["cop_bias_pct_dry"] == pytest.approx(-7.78, abs=0.01)
    assert numbers["cop_bias_pct_wet"] == pytest.approx(1.60, abs=0.01)
    assert numbers["scored_dry"] == numbers["scored_wet"] == numbers["scored_wet_ua_shr"] == 180
    # With the conductance of the published ratio the ratio is reproduced; the COP is lower, and closer to the
    # catalogue on average as well as row by row (row by row only before #442, when the mean was low already).
    assert numbers["shr_abs_error_wet"] == pytest.approx(0.051, abs=1e-3)
    assert numbers["shr_abs_error_wet_ua_shr"] == pytest.approx(0.008, abs=1e-3)
    assert numbers["cop_bias_pct_wet_ua_shr"] == pytest.approx(-1.11, abs=0.01)
    assert abs(numbers["cop_bias_pct_wet_ua_shr"]) < abs(numbers["cop_bias_pct_wet"])
    assert numbers["cop_bias_pct_points_moved_by_UA_of_shr"] == pytest.approx(-2.71, abs=0.01)
    assert numbers["cop_MAPE_pct_wet_ua_shr"] == pytest.approx(7.49, abs=0.01)
    assert numbers["cop_MAPE_pct_wet_ua_shr"] < numbers["cop_MAPE_pct_wet"]
    # The run of the bias with the size of the unit closes by a third, not wholly (38.5 % before #442, 41 % before
    # the rating-point LMTD defaults, #311; the unit biases were -17.0 to +10.5 % and -15.8 to +1.0 %, and -13.4 to
    # +12.6 % and -12.5 to +2.9 %).
    assert [round(v, 1) for v in by_unit.cop_bias_pct_wet[slugs]] == [-10.9, -9.0, -0.2, 8.4, 19.6]
    assert [round(v, 1) for v in by_unit.cop_bias_pct_wet_ua_shr[slugs]] == [-9.8, -8.3, -1.5, 3.4, 10.6]
    assert by_unit.cop_bias_pct_wet_ua_shr[slugs].is_monotonic_increasing
    assert numbers["cop_bias_pct_spread_of_units_wet"] == pytest.approx(30.47, abs=0.01)
    assert numbers["cop_bias_pct_spread_of_units_wet_ua_shr"] == pytest.approx(20.46, abs=0.01)
    assert numbers["cop_bias_spread_of_units_closed_by_UA_of_shr_pct"] == pytest.approx(32.9, abs=0.1)
    # It moves the two smaller units by about a point: their conductance rises by a quarter and a sixth.
    assert (by_unit.cop_bias_pct_wet_ua_shr[slugs[:2]] - by_unit.cop_bias_pct_wet[slugs[:2]]).between(0.4, 1.2).all()
    assert by_unit.cop_bias_pct_wet_ua_shr_x200[slugs[:2]].between(-8.0, -6.0).all()
    assert by_unit.shr_error_wet_ua_shr_x200[slugs[:2]].between(0.02, 0.06).all()
    assert numbers["cop_bias_pct_wet_ua_shr_x70"] < numbers["cop_bias_pct_wet_ua_shr"] < 0.0
    assert numbers["cop_bias_pct_wet_ua_shr"] < 0.0 < numbers["cop_bias_pct_wet_ua_shr_x140"]
    assert numbers["shr_error_wet_ua_shr_x70"] == pytest.approx(-0.055, abs=1e-3)
    # Only the 3.5 and the 4.2 kW unit cross zero within the scales run: at 1.3 and 0.8 times their conductance. The
    # two smaller ones are low and the largest high at every scale (before #442 the 4.2 and the 5.0 kW unit crossed
    # it, at 1.78 and 0.96; at 1.33 and 0.89 before the rating-point LMTD defaults, #311).
    assert by_unit.UA_scale_for_zero_cop_bias[[*slugs[:2], LARGE]].isna().all()
    assert (by_unit.cop_bias_pct_wet_ua_shr_x200[slugs[:2]] < 0.0).all()
    assert by_unit.cop_bias_pct_wet_ua_shr_x70[LARGE] > 0.0
    assert by_unit.UA_scale_for_zero_cop_bias["daikin_rxm35a"] == pytest.approx(1.33, abs=0.01)
    assert by_unit.UA_scale_for_zero_cop_bias["daikin_rxm42a"] == pytest.approx(0.81, abs=0.01)
    # Passing the conductance alone re-solves the rated speed (the rating point is solved on a dry coil) and
    # leaves every operating point where it was: the efficiency map takes the speed in rev/s.
    assert by_unit.rps_rated[LARGE] == pytest.approx(52.3, abs=0.05)  # 52.1 before #442, 51.5 before #311
    assert by_unit.rps_rated_wet_ua_shr_rerated[LARGE] == pytest.approx(
        64.7, abs=0.05
    )  # 64.6 before #442, 64.1 before #311
    assert by_unit.T_evap_rated_C_wet_ua_shr_rerated[LARGE] == pytest.approx(1.3, abs=0.05)
    assert numbers["cop_max_abs_difference_rerated"] <= 1e-9
    assert numbers["T_evap_K_max_abs_difference_rerated"] <= 1e-9 and numbers["pr_max_abs_difference_rerated"] <= 1e-9
    assert numbers["cop_bias_pct_wet_ua_shr_rerated"] == pytest.approx(numbers["cop_bias_pct_wet_ua_shr"], abs=1e-9)


def test_where_the_bias_that_is_left_lies(committed):
    numbers = _numbers(committed)
    by_unit = committed[study.BY_UNIT_NAME].set_index("slug")
    slugs = list(study.UNITS)
    # Against the data of the efficiency maps: every speed inside, 10 rows below their lowest pressure ratio at
    # the row's evaporating temperature (5 of them on the cycle's floor), and the model's own flag says the same
    # (12 and 6 before #442, 13 and 9 before the rating-point LMTD defaults, #311).
    assert numbers["rows_outside_map_speed"] == 0 and 38.0 < numbers["rps_min"] < numbers["rps_max"] < 54.0
    assert numbers["rows_outside_map"] == numbers["rows_outside_map_pressure_ratio"] == 10
    assert numbers["rows_flagged_extrapolated"] == 10 and numbers["rows_on_floor"] == 5
    points = committed[study.COOLING_NAME]
    outside = points[points.outside_map_pr_wet_ua_shr]
    assert (outside.pr_wet_ua_shr < outside.map_pr_min_wet_ua_shr).all()
    # Those rows are high where the rows inside are low: they add 0.2 points to the mean of -1.1 % (before #442 they
    # were less low than the rows inside, 0.4 of the 8.7 points; 0.2 of the 6.2 points before the rating-point LMTD
    # defaults, #311).
    assert numbers["cop_bias_pct_outside_map"] == pytest.approx(2.99, abs=0.01)
    assert numbers["cop_bias_pct_inside_map"] == pytest.approx(-1.35, abs=0.01)
    assert numbers["cop_bias_pct_points_outside_map"] == pytest.approx(0.17, abs=0.01)
    assert numbers["cop_bias_pct_points_inside_map"] == pytest.approx(-1.28, abs=0.01)
    # Along the pressure ratio the bias is nearly level: between -2.5 and +3.5 % in every band, highest on the floor
    # (-5.5 to -9.5 % before #442, -2.5 to -7.5 % before the rating-point LMTD defaults, #311).
    bands = committed[study.BY_PR_NAME].set_index(["pass", "pressure_ratio_band"]).sort_index()
    five = ["on the floor", "floor to 1.7", "1.7 to 1.94", "1.94 to 2.3", "2.3 and above"]
    assert bands.rows["wet_ua_shr"][five].tolist() == [5, 17, 37, 60, 61]
    assert bands.cop_bias_pct["wet_ua_shr"][five].between(-2.5, 3.5).all()
    assert bands.cop_bias_pct["wet_ua_shr"][five].idxmax() == "on the floor"
    assert bands.cop_bias_pct["wet_ua_shr", "below 1.94"] == pytest.approx(0.95, abs=0.05)
    assert bands.cop_bias_pct["wet_ua_shr", "1.94 and above"] == pytest.approx(-2.1, abs=0.05)
    assert abs(numbers["bias_pr_correlation"]) < 0.1 and abs(numbers["bias_T_evap_correlation"]) < 0.15
    # The model's efficiency falls towards a low pressure ratio, and the input the published COP leaves for
    # the compressor follows it: the model draws within 4 % of it in every band (6 to 13 % more before #442, 3 to
    # 10 % more before the rating-point LMTD defaults, #311).
    assert bands.eta_overall["wet_ua_shr"][five].is_monotonic_increasing
    assert bands.eta_overall["wet_ua_shr", "on the floor"] == pytest.approx(0.536, abs=1e-3)
    assert bands.eta_overall["wet_ua_shr", "2.3 and above"] == pytest.approx(0.696, abs=1e-3)
    assert bands.compressor_input_over_needed["wet_ua_shr"][five].between(0.96, 1.04).all()
    # Along the speed in rev/s the low rows are the slow ones, which are the small units' ...
    speed = committed[study.BY_SPEED_NAME].set_index(["pass", "speed_scale", "speed_band"]).sort_index()
    by_speed = speed.loc[("wet_ua_shr", "rev/s")]
    assert by_speed.cop_bias_pct[["below 40", "40 to 44"]].max() < -6.0 < 1.0 < by_speed.cop_bias_pct["44 to 48"]
    assert by_speed.nominal_kW[["below 40", "40 to 44"]].max() < 2.7 < 4.5 < by_speed.nominal_kW["48 and above"]
    # ... and along the speed over the rated one the sign is the other way (rows above it are the low ones).
    relative = speed.loc[("wet_ua_shr", "over rated")].cop_bias_pct
    assert relative[["below 0.9", "0.9 to 0.95"]].min() > 4.0 > -2.0 > relative["0.95 to 1"] > relative["1 to 1.05"]
    assert numbers["bias_speed_correlation"] > 0.4 and numbers["bias_relative_speed_correlation"] < -0.4
    # The tables are at one compressor frequency; the model's speed stays within 21 % of its rating row's.
    assert 0.79 < numbers["speed_over_rating_row_min"] < numbers["speed_over_rating_row_max"] < 1.12
    # Along the evaporating temperature it is not ordered.
    by_te = (
        committed[study.BY_TEVAP_NAME].set_index(["pass", "evaporating_temperature_band_C"]).sort_index().cop_bias_pct
    )
    six = by_te["wet_ua_shr"][["below 8", "8 to 10", "10 to 12", "12 to 14", "14 to 16", "16 and above"]]
    assert not six.is_monotonic_increasing and not six.is_monotonic_decreasing
    assert six.between(-4.0, 2.5).all()
    # What it follows is the unit, and within a unit the indoor condition: low in a dry room, above the
    # catalogue in the wettest one (-2.6 % before #442, +0.2 % before the rating-point LMTD defaults, #311), where
    # the dry coil's rows are level.
    indoor = committed[study.BY_INDOOR_NAME].set_index(["pass", "slug", "t_sink_C"]).sort_index().cop_bias_pct
    all_units = indoor["wet_ua_shr", "all"]
    assert all_units.is_monotonic_increasing
    assert all_units[20.0] == pytest.approx(-6.0, abs=0.05)
    assert all_units[32.0] == pytest.approx(4.3, abs=0.05)
    assert indoor["dry", "all"].between(-9.5, -5.5).all()
    for slug in slugs:
        assert indoor["wet_ua_shr", slug].is_monotonic_increasing, slug
        assert indoor["wet_ua_shr", slug][32.0] - indoor["wet_ua_shr", slug][20.0] > 7.5, slug
    assert numbers["bias_shr_correlation"] == pytest.approx(-0.92, abs=0.01)
    assert numbers["bias_variance_explained_by_unit"] == pytest.approx(0.70, abs=0.01)
    assert numbers["bias_variance_explained_by_unit_and_indoor_condition"] == pytest.approx(0.85, abs=0.01)
    assert numbers["bias_variance_explained_by_map_axes"] == pytest.approx(0.70, abs=0.01)
    # By unit the compressor's input is 13 % above what the published COP leaves for it (2.0 kW) to 10 % below
    # (5.0 kW), at efficiencies of the maps within 0.06 of each other (22 % above to 1 % below before #442, 17 %
    # above to 3 % below before the rating-point LMTD defaults, #311).
    needed = by_unit.compressor_input_over_needed_wet_ua_shr[slugs]
    assert needed.is_monotonic_decreasing and needed.iloc[0] == pytest.approx(1.13, abs=0.01)
    assert needed.iloc[-1] == pytest.approx(0.90, abs=0.01)
    assert by_unit.eta_overall_wet_ua_shr[slugs].between(0.63, 0.69).all()
    # The dry coil's bias runs with the size of the unit as well: the run is not the wet coil's alone.
    assert by_unit.cop_bias_pct_dry[slugs].is_monotonic_increasing
    assert numbers["cop_bias_pct_spread_of_units_dry"] == pytest.approx(
        16.80, abs=0.01
    )  # 13.52 before #442, 11.84 before #311


def test_heating_does_not_agree_with_the_conductance_of_the_ratio(committed):
    numbers = _numbers(committed)
    by_unit = committed[study.HEATING_UNITS_NAME].set_index("slug")
    # (-5.85 % before the rating-point LMTD defaults, #311; -7.99 % before the superheat was held, #373; -8.29 %
    # before #442.)
    assert numbers["cop_bias_pct_heat"] == pytest.approx(0.27, abs=0.01)
    assert numbers["scored_heat"] == 180
    # The shipped conductance has the mean at the catalogue; a smaller one takes it below, a larger one above ...
    assert numbers["cop_bias_pct_common_heat_ua_x50"] < -10.0 < 0.0 < numbers["cop_bias_pct_common_heat"] < 0.5
    assert numbers["cop_bias_pct_common_heat_ua_x200"] > 3.5
    assert numbers["cop_bias_pct_heat_ua_x200"] == pytest.approx(4.08, abs=0.01)
    # ... so the conductance of the ratio raises the two units it enlarges, which are low, and lowers the three it
    # reduces, which are high: the 3.5 kW unit to about the same distance below the catalogue, the two largest far
    # below it. Seven rows of those two fall short of the published capacity with it.
    assert numbers["cop_bias_pct_heat_ua_shr"] == pytest.approx(-3.18, abs=0.01)
    assert numbers["cop_MAPE_pct_heat"] == pytest.approx(5.98, abs=0.01)
    assert numbers["cop_MAPE_pct_heat_ua_shr"] == pytest.approx(7.50, abs=0.01)
    assert numbers["scored_heat_ua_shr"] == 173
    assert by_unit.scored_heat_ua_shr[["daikin_rxm42a", LARGE]].tolist() == [35, 30]
    change = by_unit.cop_bias_pct_heat_ua_shr - by_unit.cop_bias_pct_heat
    assert (change[[SMALL, "daikin_rxm25a"]] > 0.0).all()
    assert (change[["daikin_rxm35a", "daikin_rxm42a", LARGE]] < 0.0).all()
    # The heating bias rises with the size of the unit; with the conductance of the ratio the larger units run lower.
    # (Before #442 -11.6 to -5.8 % and -9.7 to -15.9 %. Before the rating-point LMTD defaults, #311, the shipped
    # conductance gave -8.5 to -3.8 % and the solved one -6.9 to -14.1 %, and with the estimated coil temperature
    # before the frost correction at the evaporating temperature, #280, -10.1 to -5.8 % and -8.5 to -16.6 %. Before
    # the superheat was held, #373, -11.3 to -5.3 % and -9.4 to -15.2 %.)
    assert [round(v, 1) for v in by_unit.cop_bias_pct_heat[list(study.UNITS)]] == [-3.1, -1.7, 1.3, 2.0, 2.8]
    assert [round(v, 1) for v in by_unit.cop_bias_pct_heat_ua_shr[list(study.UNITS)]] == [
        -0.9,
        -0.3,
        -1.1,
        -6.3,
        -8.3,
    ]


def test_what_a_scan_of_the_conductance_reaches(committed):
    """Ten conductances from half to a hundred times the shipped one, on the three paths, and each row's best."""
    scan, summary = committed[study.SCAN_NAME], committed[study.SCAN_SUMMARY_NAME]
    slugs = list(study.UNITS)
    assert len(scan) == len(study.DEFAULT_PATHS) * len(study.SCAN_SCALES) * 180
    assert sorted(set(scan.scale)) == sorted(study.SCAN_SCALES) and max(study.SCAN_SCALES) == 100.0
    # At the largest scale the coil's contact factor is 1: the conductance is more than 100 times the air's
    # heat capacity rate.
    coils = committed[study.UA_POINTS_NAME].drop_duplicates("slug").set_index("slug")
    largest = scan[scan.scale == 100.0].drop_duplicates("slug").set_index("slug")
    assert (largest.UA_W_K / coils.C_air_W_K).min() > 100.0
    # At scale 1 the scan is the shipped passes.
    at_one = scan[scan.scale == 1.0]
    for path, table, name in (
        ("dry", study.COOLING_NAME, "dry"),
        ("wet", study.COOLING_NAME, "wet"),
        ("heat", study.HEATING_NAME, "heat"),
    ):
        both = at_one[at_one.path == path].merge(
            committed[table][["slug", "point_id", f"cop_{name}"]], on=["slug", "point_id"]
        )
        assert len(both) == 180 and both.usable.all()
        assert ((both.cop - both[f"cop_{name}"]).abs() <= 1e-6 * both.cop).all(), path
    best = summary[summary.which == "best"].set_index(["path", "slug"]).sort_index()
    by_scale = summary[summary.which == "scale"].set_index(["path", "slug", "scale"]).sort_index()
    # Every row is scored at some conductance of the scan, on every path.
    assert (best.scored == best.points).all()
    # A row's COP is not always highest at the largest conductance, so that scale alone is no bound: 7 rows in dry
    # cooling, 1 in wet cooling and 3 in heating, all of the 4.2 kW unit there (none in heating between #373, when the
    # superheat was held, and #442) ...
    assert {path: 180 - best.rows_highest_at_the_largest_scale[path, "all"] for path in study.DEFAULT_PATHS} == {
        "dry": 7,
        "wet": 1,
        "heat": 3,
    }
    assert best.rows_highest_at_the_largest_scale["heat", "daikin_rxm42a"] == 33
    for path in study.DEFAULT_PATHS:
        assert best.rows_cop_never_falls[path, "all"] == best.rows_highest_at_the_largest_scale[path, "all"], path
        # ... though it is short of a row's highest by less than three thousandths of a percent in cooling and two
        # hundredths in heating, where the operating-point search ends (0.053 % at most in cooling with the
        # rating-point LMTD defaults of #311; up to 0.07 % in heating before #373),
        assert 0.0 <= best.largest_scale_below_highest_pct_max[path, "all"] < (0.02 if path == "heat" else 0.003), path
        # and the bias with every row at its best conductance is not below the bias at any one scale,
        assert (by_scale.cop_bias_pct[path, "all"] <= best.cop_bias_pct[path, "all"] + 1e-9).all(), path
        # nor more than 0.02 point above it from five times the shipped conductance up.
        assert 0.0 <= best.best_minus_scale_5_and_above_pct_points_max[path, "all"] < 0.02, path
    # With every row at its best conductance of the scan (the two smaller units 12 % low, -10.09 % and -4.47 % before
    # #442; 9 % low, -7.67 % and -2.25 % before the rating-point LMTD defaults, #311): the wet coil of the parity path
    # leaves the two smaller units 6 to 7 % low,
    assert [round(v, 1) for v in best.cop_bias_pct["wet"][slugs]] == [-7.2, -6.0, 1.7, 10.3, 21.2]
    assert best.cop_bias_pct["wet", "all"] == pytest.approx(4.01, abs=0.01)
    # the dry coil is low for the three smaller units (for every unit before #442),
    assert [round(v, 1) for v in best.cop_bias_pct["dry"][slugs]] == [-7.5, -6.9, -5.0, 0.1, 6.2]
    assert best.cop_bias_pct["dry", "all"] == pytest.approx(-2.61, abs=0.01)
    # and heating is high for every unit (low for every unit before #442: -4.0 % over all units with the estimated
    # coil temperature, before #280; -4.20 % before #373).
    assert [round(v, 1) for v in best.cop_bias_pct["heat"][slugs]] == [3.3, 3.9, 5.3, 5.6, 5.4]
    assert best.cop_bias_pct["heat", "all"] == pytest.approx(4.69, abs=0.01)
    # No conductance brings the units together: the run of the bias from the smallest to the largest unit is 28 points
    # or more at every scale, 30 at the shipped conductance.
    by_unit = by_scale.cop_bias_pct["wet"].unstack("slug")[slugs]
    assert by_unit.idxmax(axis=1).eq(LARGE).all() and by_unit.idxmin(axis=1).eq(SMALL).all()
    assert (by_unit[LARGE] - by_unit[SMALL]).between(28.0, 30.5).all()


def test_candidate_rules_out_of_sample(committed):
    manifest = json.loads((OUT / study.MANIFEST_NAME).read_text(encoding="utf-8"))
    loo, held = manifest["rules_leave_one_out"], manifest["rules_held"]
    fitted = manifest["rules_fitted_on_the_adopted_units"]
    # Fitted to all five: 0.119 W/K per W, 389 W/K, 193 W/K per kelvin of driving difference -- and an
    # exponent on the airflow that is negative.
    assert fitted["nameplate"]["k"] == pytest.approx(0.119, abs=1e-3)
    assert fitted["constant"]["k"] == pytest.approx(388.8, abs=0.1)
    assert fitted["conductance"]["k"] == pytest.approx(192.6, abs=0.1)
    assert fitted["airflow_power"]["n"] == pytest.approx(-0.45, abs=0.01)
    # Leaving one unit out: a rule proportional to the nameplate is no better than the shipped one; one
    # conductance for every size comes nearest to the solved values, and it, the power of the airflow and the
    # constant heat per kelvin reproduce the ratio about equally well.
    assert loo["nameplate"]["conductance_error_rms_pct"] > loo["shipped"]["conductance_error_rms_pct"] > 18.0
    assert loo["constant"]["conductance_error_rms_pct"] == pytest.approx(5.7, abs=0.05)
    assert loo["airflow_power"]["shr_abs_error_mean"] == pytest.approx(0.021, abs=1e-3)
    assert loo["constant"]["shr_abs_error_mean"] == pytest.approx(0.021, abs=1e-3)
    assert loo["conductance"]["shr_abs_error_mean"] == pytest.approx(0.019, abs=1e-3)
    assert loo["shipped"]["shr_abs_error_mean"] == pytest.approx(0.051, abs=1e-3)
    assert loo["nameplate"]["shr_abs_error_mean"] == pytest.approx(0.070, abs=1e-3)
    assert loo["own"]["shr_abs_error_mean"] < 0.01 < loo["constant"]["shr_abs_error_mean"]
    for rule in ("airflow", "airflow_power", "constant", "conductance"):
        assert loo[rule]["shr_abs_error_mean"] < loo["shipped"]["shr_abs_error_mean"], rule
    # Its failure cases: the constant is 19 % high for the largest unit, the constant heat per kelvin doubles
    # the conductance of the smallest.
    rules = committed[study.RULES_NAME].set_index(["rule", "slug"]).sort_index()
    assert rules.UA_error_pct["constant", LARGE] == pytest.approx(19.4, abs=0.1)
    assert rules.UA_error_pct["conductance", SMALL] == pytest.approx(98.9, abs=0.1)
    assert rules.n["airflow_power", SMALL] < -1.5 < rules.n["airflow_power", LARGE] < 0.0
    # Cooling COP: every rule but the nameplate one narrows the run of the bias with the size of the unit and lowers
    # the mean absolute error, and every rule lowers the mean and brings it nearer the catalogue than the shipped rule
    # has it (further from it before #442, when the shipped mean was low already).
    for rule in ("airflow", "airflow_power", "constant", "conductance"):
        assert loo[rule]["cop_bias_pct_spread_of_units"] < loo["shipped"]["cop_bias_pct_spread_of_units"], rule
    assert loo["nameplate"]["cop_bias_pct_spread_of_units"] > loo["shipped"]["cop_bias_pct_spread_of_units"]
    # (19.8 points, -8.17 % and 10.39 % before #442; 18.5 points, -5.71 % and 8.85 % before the rating-point LMTD
    # defaults, #311.)
    assert loo["constant"]["cop_bias_pct_spread_of_units"] == pytest.approx(23.3, abs=0.05)
    assert loo["constant"]["cop_bias_pct_mean_of_units"] == pytest.approx(-0.62, abs=0.01)
    assert loo["constant"]["cop_MAPE_pct_mean_of_units"] == pytest.approx(8.44, abs=0.01)
    shipped_cooling, shipped_error = (loo["shipped"][f"cop_{name}_pct_mean_of_units"] for name in ("bias", "MAPE"))
    for rule in study.RULES:
        assert loo[rule]["rows_scored"] == 180
        assert -shipped_cooling < loo[rule]["cop_bias_pct_mean_of_units"] < shipped_cooling, rule
        assert (loo[rule]["cop_MAPE_pct_mean_of_units"] < shipped_error) == (rule != "nameplate"), rule
    # Heating: every rule is three to four points lower than the shipped one (2.7 to 3.5 points before #442; 3 to 4
    # before the rating-point LMTD defaults, #311, when the shipped heating bias was -5.85 %), and some rows fall
    # short.
    shipped_heating = loo["shipped"]["heating_cop_bias_pct_mean_of_units"]
    assert shipped_heating == pytest.approx(0.27, abs=0.01)
    for rule in study.RULES:
        assert 3.0 < shipped_heating - loo[rule]["heating_cop_bias_pct_mean_of_units"] < 3.9, rule
    assert loo["constant"]["heating_cop_bias_pct_mean_of_units"] == pytest.approx(-3.14, abs=0.01)
    assert loo["constant"]["heating_rows_scored"] == 179 and loo["conductance"]["heating_rows_scored"] == 170
    # Out of family the rules do not hold: the two held units' tables imply 145 and 226 W/K, the rules 315 to
    # 420 W/K, and the ratio is 0.12 off with any of them (0.14 with the shipped rule, 0.06 at best).
    held_units = committed[study.HELD_UA_UNITS_NAME].set_index("slug")
    assert [round(v) for v in held_units.UA_W_K] == [145, 226]
    # Eight rows publish a ratio no coil line of the model reaches (20 before the latent heat of sublimation below
    # the triple point let a colder coil line reach lower ratios, #279).
    assert held_units.rows_below_coil_line.sum() == 8 and held_units.UA_spread_pct.min() > 20.0
    held_rules = committed[study.HELD_RULES_NAME]
    of_rules = held_rules[held_rules.rule.isin(study.RULES)]
    assert of_rules.UA_rule_W_K.between(314.0, 420.0).all()
    for rule in study.RULES:
        assert 0.10 < held[rule]["shr_abs_error_mean"] < held["shipped"]["shr_abs_error_mean"], rule
    assert held["shipped"]["shr_abs_error_mean"] == pytest.approx(
        0.135, abs=1e-3
    )  # 0.131 before #442, 0.133 before #311
    assert held["own"]["shr_abs_error_mean"] == pytest.approx(0.057, abs=1e-3)  # 0.053 before #442, 0.055 before #311


def test_what_each_rule_does_to_the_parity_results_as_the_default(committed):
    summary = committed[study.DEFAULT_SUMMARY_NAME].set_index(["rule", "path", "slug"]).sort_index()
    # The shipped figures of the two parity paths of these units, cooling at each row's room humidity and heating,
    # and of the two together (-3.10, -5.85 and -4.47 %, mean absolute error 8.49 %, before the rating-point LMTD
    # defaults, #311, the fixed superheat, #373, and the maps of #442).
    before = summary.xs(("constant", "all"), level=("rule", "slug"))
    assert before.cop_bias_pct_shipped["wet"] == pytest.approx(1.60, abs=0.01)
    assert before.cop_bias_pct_shipped["heat"] == pytest.approx(0.27, abs=0.01)
    assert before.cop_bias_pct_shipped["parity"] == pytest.approx(0.93, abs=0.01)
    assert before.cop_MAPE_pct_shipped["parity"] == pytest.approx(8.20, abs=0.01)
    assert before.scored_shipped["parity"] == before.points["parity"] == 360
    # ... which are those of the committed per-unit results.
    shipped = pd.concat([pd.read_csv(RESULTS / f"{slug}.csv") for slug in study.UNITS])
    relative = (shipped.cop_pred - shipped.cop_target) / shipped.cop_target * 100.0
    assert len(shipped) == 360 and shipped.usable.all()
    assert before.cop_bias_pct_shipped["parity"] == pytest.approx(relative.mean(), rel=1e-9)
    assert before.cop_MAPE_pct_shipped["parity"] == pytest.approx(relative.abs().mean(), rel=1e-9)
    # Every rule lowers both paths, on the rows it still scores, and so it does with the dry coil: by 1.5 points at
    # least in wet cooling, 2.9 in heating, 2.2 over the two and 3.6 in dry cooling.
    for rule in study.RULES:
        of_rule = summary.xs((rule, "all"), level=("rule", "slug"))
        for path, lower in (("wet", 1.5), ("heat", 2.9), ("parity", 2.2), ("dry", 3.6)):
            assert of_rule.cop_bias_pct[path] < of_rule.cop_bias_pct_shipped[path] - lower, (rule, path)
            assert of_rule.cop_bias_pct_common[path] < of_rule.cop_bias_pct_shipped_common[path] - lower, (rule, path)
        assert -2.3 < of_rule.cop_bias_pct["parity"] < -1.3, rule
        assert of_rule.scored["dry"] <= 180 and of_rule.scored["wet"] == 180
        # The mean absolute error rises in heating and with the dry coil. In cooling it falls, but for the nameplate
        # rule: a smaller conductance brings the larger units, which run high, down.
        for path, more in (("heat", 0.4), ("dry", 2.7)):
            assert of_rule.cop_MAPE_pct[path] > of_rule.cop_MAPE_pct_shipped[path] + more, (rule, path)
        assert (of_rule.cop_MAPE_pct["wet"] < of_rule.cop_MAPE_pct_shipped["wet"]) == (rule != "nameplate"), rule
        # Over the two together the cooling outweighs the heating since the maps of #442, which put the shipped mean
        # of both paths near zero: the same four rules lower the error, by 0.4 to 0.6 points. Every rule raised it
        # when both paths ran low (by 0.8 points at least before #311).
        change_of_error = of_rule.cop_MAPE_pct["parity"] - of_rule.cop_MAPE_pct_shipped["parity"]
        if rule == "nameplate":
            assert change_of_error == pytest.approx(0.24, abs=0.01)
        else:
            assert -0.61 < change_of_error < -0.43, rule
    # Three rules leave heating rows of the two largest units short of the published capacity.
    short = {rule: int(180 - summary.scored[rule, "heat", "all"]) for rule in study.RULES}
    assert short == {"nameplate": 0, "airflow": 0, "airflow_power": 5, "constant": 1, "conductance": 9}
    # (Before the rating-point LMTD defaults, #311: -5.79 % and 8.70 % in cooling, -9.28 % in heating, -7.53 % and
    # 9.54 % over the two, -18.11 % with the dry coil.)
    one = summary.xs(("constant", "all"), level=("rule", "slug"))
    assert one.cop_bias_pct["wet"] == pytest.approx(-0.70, abs=0.01)
    assert one.cop_MAPE_pct["wet"] == pytest.approx(8.26, abs=0.01)
    assert one.cop_bias_pct["heat"] == pytest.approx(-3.19, abs=0.01) and one.scored["heat"] == 179
    assert one.cop_MAPE_pct["heat"] == pytest.approx(7.12, abs=0.01)
    assert one.cop_bias_pct["parity"] == pytest.approx(-1.94, abs=0.01) and one.scored["parity"] == 359
    assert one.cop_MAPE_pct["parity"] == pytest.approx(7.69, abs=0.01)
    assert one.cop_bias_pct["dry"] == pytest.approx(-12.63, abs=0.01) and one.scored["dry"] == 179
    # As the default the reference state is re-solved: the largest unit's rated speed rises from 52 to 61 rev/s
    # (51 to 60 rev/s before #311).
    assert summary.rps_rated["constant", "wet", LARGE] == pytest.approx(61.0, abs=0.05)
    # By unit, one conductance moves the smallest unit up and the three larger ones down, the largest by 8 points.
    change = summary.cop_bias_pct["constant", "parity"] - summary.cop_bias_pct_shipped["constant", "parity"]
    assert change[SMALL] == pytest.approx(1.76, abs=0.01) and change[LARGE] == pytest.approx(-7.67, abs=0.01)
    assert (change[["daikin_rxm35a", "daikin_rxm42a", LARGE]] < -3.0).all()
    # The two largest units come closer to the catalogue in cooling and go further from it in heating.
    for slug in ("daikin_rxm42a", LARGE):
        now, shipped_bias = summary.cop_bias_pct["constant"], summary.cop_bias_pct_shipped["constant"]
        assert abs(now["wet", slug]) < abs(shipped_bias["wet", slug]), slug
        assert abs(now["heat", slug]) > abs(shipped_bias["heat", slug]), slug


# ---------------------------------------------------------------------------
# docs/source/validation/indoor-coil.rst, "Indoor coil conductance"
# ---------------------------------------------------------------------------


def _signed(value: float, digits: int = 1) -> str:
    return f"{value:+.{digits}f}".replace("-", "−")


def _section() -> str:
    text = (REPO_ROOT / "docs" / "source" / "validation" / "indoor-coil.rst").read_text(encoding="utf-8")
    match = re.search(r"^Indoor coil conductance\n=+\n(.*?)(?=^[^\n]+\n=+\n)", text, flags=re.M | re.S)
    assert match, "indoor-coil.rst has no 'Indoor coil conductance' section"
    return match.group(1)


def test_docs_table_matches_the_study(committed):
    block = _section().split(".. list-table::")[1]
    body = block.split("\n\n", 2)[1]  # after the options, up to the first blank line that ends the table
    cells = [c.strip() for c in re.findall(r"^\s+(?:\* -|-) (.*)$", body, flags=re.M)]
    rows = [cells[i : i + 7] for i in range(7, len(cells), 7)]
    units = committed[study.UA_UNITS_NAME]
    assert [row[0] for row in rows] == list(units.unit)
    for row, unit in zip(rows, units.itertuples(), strict=True):
        expected = [
            unit.unit,
            f"{unit.nominal_kW:.1f} kW",
            f"{unit.airflow_m3_s:.3f} m³/s",
            f"{unit.rows_solved} of {unit.rows}",
            f"{unit.UA_W_K:.0f} W/K",
            f"{unit.UA_shipped_W_K:.0f} W/K",
            f"{unit.UA_shipped_over_solved:.2f}",
        ]
        assert row == expected, (row, expected)


def test_docs_prose_quotes_the_study(committed):
    flat = " ".join(_section().split())
    numbers = _numbers(committed)
    units = committed[study.UA_UNITS_NAME].set_index("slug")
    by_unit = committed[study.BY_UNIT_NAME].set_index("slug")
    heat = committed[study.HEATING_UNITS_NAME].set_index("slug")
    indoor = committed[study.BY_INDOOR_NAME].set_index(["pass", "slug", "t_sink_C"]).sort_index().cop_bias_pct
    bands = committed[study.BY_PR_NAME].set_index(["pass", "pressure_ratio_band"]).sort_index().loc["wet_ua_shr"]
    summary = committed[study.DEFAULT_SUMMARY_NAME].set_index(["rule", "path", "slug"]).sort_index()
    one = summary.xs(("constant", "all"), level=("rule", "slug"))
    manifest = json.loads((OUT / study.MANIFEST_NAME).read_text(encoding="utf-8"))
    loo, held, fitted = (
        manifest["rules_leave_one_out"],
        manifest["rules_held"],
        manifest["rules_fitted_on_the_adopted_units"],
    )
    held_units = committed[study.HELD_UA_UNITS_NAME]
    held_rules = committed[study.HELD_RULES_NAME]
    of_rules = held_rules[held_rules.rule.isin(study.RULES)].UA_rule_W_K
    coils = committed[study.UA_POINTS_NAME]
    five = ["on the floor", "floor to 1.7", "1.7 to 1.94", "1.94 to 2.3", "2.3 and above"]
    parity = [summary.cop_bias_pct[rule, "parity", "all"] for rule in study.RULES]
    small, large = by_unit.loc[SMALL], by_unit.loc[LARGE]
    scan_summary = committed[study.SCAN_SUMMARY_NAME]
    best = scan_summary[scan_summary.which == "best"].set_index(["path", "slug"]).sort_index()
    assert best.best_minus_scale_5_and_above_pct_points_max.xs("all", level="slug").between(0.0, 0.01).all()
    # "the heating rows ..., high for every unit".
    assert (best.cop_bias_pct["heat"][list(study.UNITS)] > 0.0).all()
    # "every rule lowers both parity paths. Every rule raises the mean absolute error in heating; in cooling only the
    # nameplate rule does not lower it", and over the two together the same four lower it. In heating "every rule ...
    # takes the mean further from the catalogue".
    change_of_error = {}
    for rule in study.RULES:
        for path in ("wet", "heat"):
            row = summary.loc[(rule, path, "all")]
            assert row.cop_bias_pct < row.cop_bias_pct_shipped, (rule, path)
            if path == "heat":
                assert row.cop_MAPE_pct > row.cop_MAPE_pct_shipped and abs(row.cop_bias_pct) > row.cop_bias_pct_shipped
            else:
                assert (row.cop_MAPE_pct < row.cop_MAPE_pct_shipped) == (rule != "nameplate"), rule
        row = summary.loc[(rule, "parity", "all")]
        change_of_error[rule] = row.cop_MAPE_pct - row.cop_MAPE_pct_shipped
    raised = change_of_error.pop("nameplate")
    assert raised > 0.0 > max(change_of_error.values())
    short = [int(180 - summary.scored[rule, "heat", "all"]) for rule in study.RULES]
    short = [n for n in short if n]
    assert len(short) == 3
    # "the mean and the rows both move towards the catalogue" with the solved conductance in the wet coil.
    assert abs(numbers["cop_bias_pct_wet_ua_shr"]) < abs(numbers["cop_bias_pct_wet"])
    assert numbers["cop_MAPE_pct_wet_ua_shr"] < numbers["cop_MAPE_pct_wet"]
    # "highest on the floor".
    assert bands.cop_bias_pct[five].idxmax() == "on the floor"
    # The ratio on the held units is off by the same two decimals with any rule.
    (held_error,) = {f"{held[rule]['shr_abs_error_mean']:.2f}" for rule in study.RULES}
    # Rows of the pass with the solved conductance whose indoor airflow is below the published one.
    cooling = committed[study.COOLING_NAME].merge(
        units.airflow_m3_s.rename("published"), left_on="slug", right_index=True
    )
    low_airflow = int((cooling.airflow_m3_s_wet_ua_shr < 0.999 * cooling.published).sum())
    assert low_airflow == numbers["rows_indoor_airflow_below_published"]
    for sentence in (
        # What was measured.
        f"({coils.fan_W.min():.0f} to {coils.fan_W.max():.0f} W)",
        f"{numbers['rows_solved']} of the {numbers['cooling_rows']} rows publish a ratio below 1 and are solved; the "
        f"other {numbers['rows_ratio_one']} publish 1.00",
        f"its rows spread by {units.UA_spread_pct.min():.1f} to {units.UA_spread_pct.max():.1f} %, less than the "
        f"{units.rounding_half_width_pct.min():.1f} to {units.rounding_half_width_pct.max():.1f} % that half of the "
        f"ratio's last printed digit leaves",
        f"within {units.UA_slope_pct_per_K_outdoor.abs().max():.2f} % per kelvin",
        f"{units.UA_W_K.min():.0f} to {units.UA_W_K.max():.0f} W/K over 2.0 to 5.0 kW, where the default rule gives "
        f"{units.UA_shipped_W_K.min():.0f} to {units.UA_shipped_W_K.max():.0f} W/K",
        f"{units.UA_shipped_over_solved[SMALL]:.2f} of the solved value for the smallest unit and "
        f"{units.UA_shipped_over_solved[LARGE]:.2f} times it for the largest",
        # Cooling.
        f"falls from {numbers['shr_abs_error_wet']:.3f} to {numbers['shr_abs_error_wet_ua_shr']:.3f}",
        f"The COP bias goes from {_signed(numbers['cop_bias_pct_wet'])} % to "
        f"{_signed(numbers['cop_bias_pct_wet_ua_shr'])} % and the mean absolute error from "
        f"{numbers['cop_MAPE_pct_wet']:.1f} % to {numbers['cop_MAPE_pct_wet_ua_shr']:.1f} %",
        f"from {_signed(small.cop_bias_pct_wet)} % (2.0 kW) to {_signed(large.cop_bias_pct_wet)} % (5.0 kW) with the "
        f"default conductance and from {_signed(small.cop_bias_pct_wet_ua_shr)} % to "
        f"{_signed(large.cop_bias_pct_wet_ua_shr)} % with the solved one",
        f"the spread of the unit biases narrows from {numbers['cop_bias_pct_spread_of_units_wet']:.1f} to "
        f"{numbers['cop_bias_pct_spread_of_units_wet_ua_shr']:.1f} points, by "
        f"{numbers['cop_bias_spread_of_units_closed_by_UA_of_shr_pct']:.0f} %",
        f"The two smaller units stay {-by_unit.cop_bias_pct_wet_ua_shr['daikin_rxm25a']:.0f} to "
        f"{-small.cop_bias_pct_wet_ua_shr:.0f} % low",
        f"with every row at the conductance that gives it its highest COP, their bias is "
        f"{_signed(best.cop_bias_pct['wet', SMALL])} % and {_signed(best.cop_bias_pct['wet', 'daikin_rxm25a'])} %",
        f"{len(study.SCAN_SCALES)} conductances from half to a hundred times the default one",
        f"from {by_unit.rps_rated[LARGE]:.1f} to {by_unit.rps_rated_wet_ua_shr_rerated[LARGE]:.1f} rev/s",
        # Where the rest lies.
        f"{numbers['rows_outside_map']} of the {numbers['scored_wet_ua_shr']} rows lie outside the data of the "
        f"efficiency map",
        f"{numbers['rows_on_floor']} of them on the cycle's pressure-ratio floor",
        f"Their bias is {_signed(numbers['cop_bias_pct_outside_map'])} % against "
        f"{_signed(numbers['cop_bias_pct_inside_map'])} % for the rows inside, and they add "
        f"{_signed(numbers['cop_bias_pct_points_outside_map'])} points to the mean of "
        f"{_signed(numbers['cop_bias_pct_wet_ua_shr'])} %",
        f"between {_signed(bands.cop_bias_pct[five].max())} % and {_signed(bands.cop_bias_pct[five].min())} %",
        f"from {_signed(indoor['wet_ua_shr', 'all'][20.0])} % at 20 °C dry bulb / 14 °C wet bulb to "
        f"{_signed(indoor['wet_ua_shr', 'all'][32.0])} % at 32 °C / 24 °C",
        f"between {_signed(indoor['dry', 'all'].min())} % and {_signed(indoor['dry', 'all'].max())} %",
        f"accounts for {numbers['bias_variance_explained_by_unit_and_indoor_condition'] * 100:.0f} % of the variance "
        f"of the rows' bias, and a linear fit on the pressure ratio, the speed and the evaporating temperature for "
        f"{numbers['bias_variance_explained_by_map_axes'] * 100:.0f} %",
        f"{(small.compressor_input_over_needed_wet_ua_shr - 1) * 100:.0f} % more than the published COP leaves for it "
        f"for the 2.0 kW unit and {(1 - large.compressor_input_over_needed_wet_ua_shr) * 100:.0f} % less for the "
        f"5.0 kW unit",
        # Heating.
        f"from {_signed(numbers['cop_bias_pct_heat'])} % to {_signed(numbers['cop_bias_pct_heat_ua_shr'])} % and the "
        f"mean absolute error from {numbers['cop_MAPE_pct_heat']:.1f} % to {numbers['cop_MAPE_pct_heat_ua_shr']:.1f} %",
        f"{numbers['heating_rows'] - numbers['scored_heat_ua_shr']} rows of the two largest units fall short of the "
        f"published capacity",
        f"from {_signed(heat.cop_bias_pct_heat[SMALL])} % (2.0 kW) to {_signed(heat.cop_bias_pct_heat[LARGE])} % "
        f"(5.0 kW) with the default conductance, and from {_signed(heat.cop_bias_pct_heat_ua_shr[SMALL])} % to "
        f"{_signed(heat.cop_bias_pct_heat_ua_shr[LARGE])} % with the solved one",
        f"from {_signed(heat.cop_bias_pct_heat['daikin_rxm35a'])} % to "
        f"{_signed(heat.cop_bias_pct_heat_ua_shr['daikin_rxm35a'])} % for the 3.5 kW unit",
        f"the heating bias is {_signed(best.cop_bias_pct['heat', 'all'])} %, between "
        f"{_signed(best.cop_bias_pct['heat'][list(study.UNITS)].min())} % and "
        f"{_signed(best.cop_bias_pct['heat'][list(study.UNITS)].max())} % by unit",
        # Rules.
        f"within {loo['airflow_power']['shr_abs_error_mean']:.3f}, {loo['constant']['shr_abs_error_mean']:.3f} and "
        f"{loo['conductance']['shr_abs_error_mean']:.3f} on average, where the default rule has "
        f"{loo['shipped']['shr_abs_error_mean']:.3f} and a refitted nameplate rule "
        f"{loo['nameplate']['shr_abs_error_mean']:.3f}; one conductance for every size is "
        f"{fitted['constant']['k']:.0f} W/K when fitted on all five",
        f"{held_units.UA_W_K.iloc[0]:.0f} and {held_units.UA_W_K.iloc[1]:.0f} W/K, the rules give "
        f"{of_rules.min():.0f} to {of_rules.max():.0f} W/K",
        f"the ratio is {held_error} off with any rule",
        # As the default.
        f"the cooling rows go from {_signed(one.cop_bias_pct_shipped['wet'])} % to {_signed(one.cop_bias_pct['wet'])} % "
        f"(mean absolute error {one.cop_MAPE_pct_shipped['wet']:.1f} % to {one.cop_MAPE_pct['wet']:.1f} %) and the "
        f"heating rows from {_signed(one.cop_bias_pct_shipped['heat'])} % to {_signed(one.cop_bias_pct['heat'])} % "
        f"({one.cop_MAPE_pct_shipped['heat']:.1f} % to {one.cop_MAPE_pct['heat']:.1f} %)",
        f"the bias goes from {_signed(one.cop_bias_pct_shipped['parity'])} % to {_signed(one.cop_bias_pct['parity'])} % "
        f"and the mean absolute error from {one.cop_MAPE_pct_shipped['parity']:.1f} % to "
        f"{one.cop_MAPE_pct['parity']:.1f} %, with {one.scored['parity']} of the {one.points['parity']} rows scored",
        f"between {_signed(max(parity))} % and {_signed(min(parity))} %",
        f"With a dry indoor coil the same rule moves the cooling bias from {_signed(one.cop_bias_pct_shipped['dry'])} % "
        f"to {_signed(one.cop_bias_pct['dry'])} %",
        f"Over the two together the nameplate rule raises it, by {raised:.1f} points, and the other four lower it, by "
        f"{-max(change_of_error.values()):.1f} to {-min(change_of_error.values()):.1f} points",
        f"three of them leave {min(short)} to {max(short)} heating rows of the two largest units short of the "
        f"published capacity",
        f"the cooling rows are at {_signed(best.cop_bias_pct['wet', 'all'])} %, from "
        f"{_signed(best.cop_bias_pct['wet', SMALL])} % for the 2.0 kW unit to "
        f"{_signed(best.cop_bias_pct['wet', LARGE])} % for the 5.0 kW unit, and the heating rows at "
        f"{_signed(best.cop_bias_pct['heat', 'all'])} %, high for every unit",
        f"on {180 - int(best.rows_highest_at_the_largest_scale.xs('all', level='slug').min())} of the 180 rows of a path "
        f"at most",
        "within 0.01 point of the figure",
        # Limits.
        f"on {low_airflow} of the {numbers['cooling_rows']} rows the model runs its indoor fan below the published "
        f"airflow",
    ):
        assert sentence in flat, f"indoor-coil.rst lacks {sentence!r}"
