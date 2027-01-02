"""Committed one-off studies and docs figures must still show what the model does.

``tests/test_validation_results_current.py`` keeps the adopted parity results
honest. The other committed outputs of a model run -- the study CSVs under
``validation/data/`` and ``validation/results/<study>/`` and the figures under
``docs/source/_static/`` -- were each made by running a script once, and went
stale silently when a default moved: below the minimum capacity the library
now reports the mean over an on-off period, the condensing-temperature cap is
on, frost and defrost are on (#134, #136, #154), and studies of the running
cycle drawn with the defaults turned into something else.

Each study now chooses its model settings explicitly and writes a provenance
record (:mod:`validation.study_provenance`). Here a few points of each cheap
study are recomputed and compared with the committed numbers (``rel=1e-6``,
as the parity check), so a change to the model that moves them fails until
the study is rerun. Studies that are expensive, or dated on purpose, carry a
record that says so; the last test checks that every one has a record.
"""

from __future__ import annotations

import importlib
import io
import json
import math
import sys
from pathlib import Path

import pandas as pd
import pytest

from ._expected_warnings import (
    BEAM_BELOW_HORIZON,
    DYNAMIC_BELOW_DUTY,
    DYNAMIC_OFF_AND_BELOW_DUTY,
    ENVELOPE_BELOW_SET_POINT,
    STEADY_COMPRESSOR_OFF,
)

pytestmark = pytest.mark.filterwarnings(
    BEAM_BELOW_HORIZON,
    DYNAMIC_BELOW_DUTY,
    DYNAMIC_OFF_AND_BELOW_DUTY,
    ENVELOPE_BELOW_SET_POINT,
    STEADY_COMPRESSOR_OFF,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA = REPO_ROOT / "validation" / "data"
RESULTS = REPO_ROOT / "validation" / "results"
FIGURE_RECORDS = REPO_ROOT / "docs" / "source" / "_static" / "provenance"

HINT = "모델 동작이 바뀌었다. 기록에 적힌 명령으로 이 산출물을 다시 만들어라"


def _same(a, b) -> bool:
    if a is None or b is None or (isinstance(a, float) and math.isnan(a)) or (isinstance(b, float) and math.isnan(b)):
        return (a is None or (isinstance(a, float) and math.isnan(a))) and (
            b is None or (isinstance(b, float) and math.isnan(b))
        )
    if isinstance(a, bool) or isinstance(b, bool) or isinstance(a, str) or isinstance(b, str):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == pytest.approx(b, rel=1e-6, abs=1e-9)
    return a == b


def _frame_mismatches(fresh: pd.DataFrame, committed: pd.DataFrame, label: str) -> list[str]:
    """Column-by-column comparison of two frames with the same rows, through a CSV round trip."""
    fresh = pd.read_csv(io.StringIO(fresh.to_csv(index=False)))
    committed = pd.read_csv(io.StringIO(committed.to_csv(index=False)))
    assert list(fresh.columns) == list(committed.columns), f"{label}: columns changed. {HINT}."
    assert len(fresh) == len(committed), f"{label}: {len(fresh)} rows now, {len(committed)} committed. {HINT}."
    out = []
    for i in range(len(fresh)):
        for column in fresh.columns:
            new, old = fresh.at[i, column], committed.at[i, column]
            if pd.isna(new) and pd.isna(old):
                continue
            if not _same(new, old):
                out.append(f"{label} row {i} {column}: committed {old!r}, now {new!r}")
    return out


# ---------------------------------------------------------------------------
# Gate A: computed from the committed unit CSVs alone
# ---------------------------------------------------------------------------
def test_gate_a_is_computed_from_the_committed_results() -> None:
    from validation.parity import rated_point

    points = rated_point.load_points()
    mismatches = []
    for name, fresh in (
        ("rated_points.csv", rated_point.rated_rows(points)),
        ("residual_bins.csv", rated_point.residual_bins(points)),
    ):
        committed = pd.read_csv(RESULTS / "gate_a" / name)
        mismatches += _frame_mismatches(fresh, committed, f"gate_a/{name}")
    summary = json.loads((RESULTS / "gate_a" / "gate_a_summary.json").read_text(encoding="utf-8"))
    headline = rated_point.headline(points).to_dict(orient="records")
    assert summary["coefficient_version"] == points.coefficient_version.iat[0]
    for got, want in zip(headline, summary["headline"], strict=True):
        mismatches += [
            f"headline {k}: committed {want[k]!r}, now {v!r}" for k, v in got.items() if not _same(v, want[k])
        ]
    assert not mismatches, "validation/results/gate_a is not the Gate A of the committed results; run " + (
        "`python -m validation.parity.rated_point` (scripts/regen-validation.sh does).\n  "
        + "\n  ".join(mismatches[:15])
    )


# ---------------------------------------------------------------------------
# Studies: a sample of each, rerun
# ---------------------------------------------------------------------------
def test_fixed_boundary_sweep_reproduces() -> None:
    """Rated, modulating and sub-floor rows of one air-to-water and one air-to-air case."""
    from validation.fixed_boundary_plr import sweep

    mismatches = []
    for name, run, case, fractions in (
        ("ashpb_sweep.csv", sweep.sweep_ashpb, sweep.ASHPB_CASES[0], (1.0, 0.6, 0.2)),
        ("ashp_sweep.csv", sweep.sweep_ashp, sweep.ASHP_CASES[0], (1.0, 0.6, 0.12)),
    ):
        fresh = run(cases=(case,), fractions=fractions)
        committed = pd.read_csv(DATA / "fixed_boundary_plr" / name)
        keys = ["refrigerant", "t_outdoor_C", "t_sink_C", "plr_request"]
        committed = fresh[keys].merge(committed, on=keys, how="left")[committed.columns]
        mismatches += _frame_mismatches(fresh, committed, name)
    assert not mismatches, f"validation/data/fixed_boundary_plr: {HINT}.\n  " + "\n  ".join(mismatches[:15])


def test_fixed_boundary_sub_floor_rows_are_the_unit_off() -> None:
    """A request below the floor is the unit off (tmhp.min_capacity): nothing delivered, nothing drawn."""
    committed = pd.read_csv(DATA / "fixed_boundary_plr" / "ashpb_sweep.csv")
    floor = committed[committed.capacity_clamped == "min"]
    assert len(floor) > 0
    assert (floor.failure_reason == "compressor_min_speed").all()
    assert (floor.q_delivered_W == 0.0).all() and (floor.E_tot == 0.0).all() and floor.cop_sys.isna().all()
    # Each condition's curve runs down to some request and is off below it.
    for _, rows in committed.groupby(["refrigerant", "t_outdoor_C", "t_sink_C"]):
        rows = rows.sort_values("plr_request", ascending=False)
        off = (rows.capacity_clamped == "min").to_numpy()
        assert not off[0] and (off == off.cumsum().astype(bool)).all()


def test_ashp_trend_sample_reproduces() -> None:
    from validation.analysis import ashp_trend as at

    from tmhp import AirSourceHeatPump

    capacity, ref = at.CONFIGURATIONS[1]
    mismatches = []
    sweep = pd.read_csv(DATA / "ashp_part_load_sweep.csv")
    model = AirSourceHeatPump(hp_capacity=capacity, ref=ref, **at.SWEEP_SETTINGS)
    # Rows from the speed floor (0.4 is above it, 0.12 below), the nameplate, and above it up to the top speed: the
    # first request at or above the maximum capacity is the last row of the curve, answered at the top speed.
    q_max = float(model.max_capacity(7.0, at.HEATING.t_room_C, mode="heating")["Q_max [W]"])
    top = at._above_nameplate(q_max, capacity)[-1]
    curve = sweep[
        (sweep.duty == "heating")
        & (sweep.capacity_kW == capacity / 1000.0)
        & (sweep.refrigerant == ref)
        & (sweep.t_outdoor_C == 7.0)
    ]
    floor_fraction = float(curve[curve.capacity_clamped == "min"].plr_nameplate.iat[0])
    # 0.12 is below the floor: the unit is off there, and the curve's floor row is the machine at the floor.
    assert at._run(model, at.HEATING, capacity * 0.12, 7.0, sweep_columns=True) is None
    for fraction in (top, 1.0, 0.4, 0.12):
        at_floor = fraction == 0.12
        fresh = at._run(model, at.HEATING, capacity * fraction, 7.0, sweep_columns=True, at_floor=at_floor)
        committed_fraction = floor_fraction if at_floor else fraction
        row = curve[curve.plr_nameplate == committed_fraction]
        assert fresh is not None and len(row) == 1
        mismatches += [
            f"sweep {fraction} {k}: committed {row[k].iat[0]!r}, now {v!r}"
            for k, v in fresh.items()
            if not _same(v, row[k].iat[0])
        ]
        # The axis columns: the maximum at the condition, the request over it, the delivery over it.
        fresh_axis = {
            "q_max_W": q_max,
            "plr_max": fresh["q_delivered_W"] / q_max if at_floor else capacity * fraction / q_max,
            "delivered_fraction_of_max": fresh["q_delivered_W"] / q_max,
        }
        mismatches += [
            f"sweep {fraction} {k}: committed {row[k].iat[0]!r}, now {v!r}"
            for k, v in fresh_axis.items()
            if not _same(v, row[k].iat[0])
        ]
    assert row.capacity_clamped.iat[0] == "min"
    assert (curve[curve.plr_nameplate == top].capacity_clamped == "max").all()
    points = pd.read_csv(DATA / "ashp_en14825_points.csv")
    oversizing = at.HEATING.oversizing[1]
    model = AirSourceHeatPump(hp_capacity=capacity, ref=ref, **at.TRAJECTORY_SETTINGS)
    for label, t_outdoor, plr in at.HEATING.points[:2]:
        fresh = at._run(model, at.HEATING, capacity * oversizing * plr, t_outdoor)
        row = points[
            (points.duty == "heating")
            & (points.capacity_kW == capacity / 1000.0)
            & (points.refrigerant == ref)
            & (points.oversizing == oversizing)
            & (points.point == label)
        ]
        assert fresh is not None and len(row) == 1
        mismatches += [
            f"EN 14825 {label} {k}: committed {row[k].iat[0]!r}, now {v!r}"
            for k, v in fresh.items()
            if not _same(v, row[k].iat[0])
        ]
    assert not mismatches, f"validation/data/ashp_*: {HINT}.\n  " + "\n  ".join(mismatches[:15])


def _figure_record(name: str) -> dict:
    path = FIGURE_RECORDS / f"{name}.json"
    assert path.exists(), f"{name}: no provenance record at {path.relative_to(REPO_ROOT)}"
    return json.loads(path.read_text(encoding="utf-8"))


def _figure_script(name: str):
    folder = str(REPO_ROOT / "scripts" / "visualization")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    return importlib.import_module(name)


def _compare_values(fresh: dict, recorded: dict, label: str) -> list[str]:
    return [f"{label} {k}: recorded {recorded[k]!r}, now {v!r}" for k, v in fresh.items() if not _same(v, recorded[k])]


def test_cycle_figures_reproduce() -> None:
    """The R32 cycle diagrams and the refrigerant comparison."""
    from tmhp import AirSourceHeatPumpBoiler

    mollier = _figure_script("mollier_cycle_R32")
    recorded = _figure_record("mollier_cycle_R32")["data"]
    res = AirSourceHeatPumpBoiler(ref=mollier.REF, **mollier.CYCLE_SETTINGS).analyze_steady(
        T_tank_w=mollier.T_TANK_W, T0=mollier.T0, Q_ref_tank=mollier.Q_COND
    )
    mismatches = _compare_values({k: res.get(k) for k in recorded}, recorded, "mollier R32")

    compare = _figure_script("refrigerant_compare_ph")
    recorded = _figure_record("refrigerant_compare_ph")["data"]
    for ref in compare.REFRIGERANTS:
        res = AirSourceHeatPumpBoiler(ref=ref, **compare.CYCLE_SETTINGS).analyze_steady(
            T_tank_w=compare.T_TANK_W, T0=compare.T0, Q_ref_tank=compare.Q_COND
        )
        mismatches += _compare_values({k: res.get(k) for k in recorded[ref]}, recorded[ref], ref)
    assert not mismatches, f"docs/source/_static cycle figures: {HINT}.\n  " + "\n  ".join(mismatches)


def test_dynamic_docs_figure_reproduces() -> None:
    """The 24 h figure shows the documented call with the defaults; its daily totals must hold."""
    name = "dynamic_24h_timeseries"
    fig = _figure_script(name)
    out = fig.simulate()
    df = out[1] if isinstance(out, tuple) else out
    recorded = _figure_record(name)["data"]
    mismatches = _compare_values(fig.daily_totals(df), recorded, name)
    assert not mismatches, f"docs/source/_static/{name}.svg: {HINT}.\n  " + "\n  ".join(mismatches)


def test_source_cop_timeseries_figure_reproduces() -> None:
    """The ASHP/GSHP figure: the ground-loop run in full, the hourly COP at a sample of hours."""
    import numpy as np

    fig = _figure_script("source_cop_timeseries")
    recorded = _figure_record("source_cop_timeseries")["data"]
    t_h, t0, t_loop = fig.source_temperatures()
    sample = [0, 7, 18, 30, 42, 66]  # night, a draw dip, afternoon, the coldest night, the frost band, the warmest
    idx = fig.hour_index(np.array(sample), len(t_h))
    cop_a, cop_g = fig.hourly_cop(t0[idx], t_loop[idx])
    mismatches = []
    for j, h in enumerate(sample):
        i = recorded["hours"].index(h)
        fresh = {
            "T0_at_hour_C": float(t0[idx[j]]),
            "T_loop_at_hour_C": float(t_loop[idx[j]]),
            "cop_ashp": float(cop_a[j]),
            "cop_gshp": float(cop_g[j]),
        }
        mismatches += _compare_values(fresh, {k: recorded[k][i] for k in fresh}, f"source_cop_timeseries h={h}")
    assert not mismatches, f"docs/source/_static/source_cop_timeseries.svg: {HINT}.\n  " + "\n  ".join(mismatches)


def test_refrigerant_matched_point_is_the_catalogue_row_of_each_machine() -> None:
    """Nameplate, indoor airflow, room air, duty and declared COP are the catalogue's, so the matched point gives the
    COP of the parity run at the same row."""
    from validation.analysis import refrigerant_diagnosis as study

    committed = pd.read_csv(study.OUT_MATCHED)
    mismatches = _frame_mismatches(study.matched_point(), committed, "refrigerant_matched_point.csv")
    assert not mismatches, f"{HINT}.\n  " + "\n  ".join(mismatches)
    assert len(committed) == len(study.MATCHED) == 2
    for (unit, slug, point_id), row in zip(study.MATCHED, committed.itertuples(), strict=True):
        parity = pd.read_csv(RESULTS / f"{slug}.csv").set_index("point_id").loc[point_id]
        # One condition of both documents: the rating point in cooling, at the nameplate.
        assert (parity["mode"], parity.t_source_C, parity.q_kW) == ("cooling", 35.0, parity.nominal_kW), unit
        assert row.unit == unit and row.predicted_cop == pytest.approx(parity.cop_pred, rel=1e-6), unit
        assert row.declared_cop == pytest.approx(parity.cop_target, rel=1e-12), unit


# ---------------------------------------------------------------------------
# Every committed study says what it is
# ---------------------------------------------------------------------------
#: Study outputs made by running the model, and the record each one carries. (The one-off studies of the
#: textbook compressor efficiencies -- final_report, power_cop, professor_summary, hx_ua_sensitivity_once,
#: refrigerant_only_plr_cop, refrigerant_ua_sensitivity_once, compressor_group_fitting_once -- were removed
#: with them, #274; they are in the history before that change.)
STUDY_RECORDS = {
    "validation/data/fixed_boundary_plr/": "validation/data/provenance/fixed_boundary_plr.json",
    "validation/data/ashp_part_load_sweep.csv": "validation/data/provenance/ashp_trend.json",
    "validation/data/part_load_figure/": "validation/data/provenance/part_load_figure.json",
    "validation/data/refrigerant_nameplate_sweep.csv": "validation/data/provenance/refrigerant_diagnosis.json",
    "validation/data/refrigerant_matched_point.csv": "validation/data/provenance/refrigerant_diagnosis.json",
    "validation/data/compressor_maps/": "validation/data/provenance/compressor_maps.json",
    "validation/results/low_load_fixed_power_sh_sc_once/": "validation/results/low_load_fixed_power_sh_sc_once/provenance.json",
    "validation/results/auxiliary_power_pto_proxy/": "validation/results/auxiliary_power_pto_proxy/provenance.json",
    "validation/results/fan_model_sensitivity_once/": "validation/results/fan_model_sensitivity_once/provenance.json",
    "validation/results/frost_band_sensitivity/": "validation/results/frost_band_sensitivity/provenance.json",
    # Its sample rerun and its docs table are checked in tests/test_wet_coil_shr_study.py.
    "validation/results/wet_coil_shr_once/": "validation/results/wet_coil_shr_once/provenance.json",
    # Its sample rerun, its findings and its docs section are checked in tests/test_indoor_ua_wet_coil_study.py.
    "validation/results/indoor_ua_wet_coil_once/": "validation/results/indoor_ua_wet_coil_once/provenance.json",
    # Its records are read back and checked against the parity results in tests/test_compressor_calibration.py.
    "validation/results/calibration/": "validation/results/calibration/provenance.json",
    # Its sample rerun, its tables and its docs section are checked in tests/test_calibration_method_study.py.
    "validation/results/calibration_method/": "validation/results/calibration_method/provenance.json",
}


def test_every_study_has_a_provenance_record() -> None:
    covered = set()
    for output, record in STUDY_RECORDS.items():
        assert (REPO_ROOT / output).exists(), f"{output} is gone; drop it from STUDY_RECORDS"
        path = REPO_ROOT / record
        assert path.exists(), f"{output}: no provenance record at {record}"
        rec = json.loads(path.read_text(encoding="utf-8"))
        assert rec.get("script") and rec.get("command") and "model_settings" in rec, f"{record}: incomplete"
        if rec.get("status", "").startswith("dated"):
            assert rec.get("why_not_regenerated"), f"{record}: a dated study says why it is not rerun"
        else:
            assert rec["dirty"] is False, f"{record}: made from uncommitted model code; regenerate from a commit"
        covered.add(output.rstrip("/").split("/")[-1])
    # A new study folder under results/ has to be listed (the adopted unit CSVs sit at the top level).
    folders = {p.name for p in RESULTS.iterdir() if p.is_dir() and p.name not in ("provenance", "gate_a")}
    assert folders <= covered, f"study folders without a provenance record: {sorted(folders - covered)}"
    figures = {p.stem for p in FIGURE_RECORDS.glob("*.json")}
    assert {"mollier_cycle_R32", "refrigerant_compare_ph", "source_cop_timeseries"} <= figures


def test_low_load_study_holds_the_subcooling_of_its_second_mode() -> None:
    """Mode B runs every case with the superheat and the subcooling it names, at the lowest speed too: the search
    solves a request there without ``minimize``, and a floor set on ``minimize`` alone ran with 5.3 K instead of 8 K."""
    from validation.diagnostics.low_load_fixed_power_sh_sc_once import run_point

    case = {"condition": "heating_7", "duty": "heating", "T_outdoor": 7.0, "T_room": 20.0, "is_main_case": True}
    setpoint = {"sh_sc_mode": "mode_B", "SH_set": 5.0, "SC_set": 8.0, "plr_request": 0.28}
    row = run_point({**case, **setpoint})[0]
    assert row["converged"] and row["capacity_clamped"] == "min"  # the lowest speed
    assert (row["SH_actual"], row["SC_actual"]) == pytest.approx((5.0, 8.0), abs=1e-6)

    manifest = json.loads((RESULTS / "low_load_fixed_power_sh_sc_once" / "run_manifest.json").read_text("utf-8"))
    missed = ("SH_not_achieved", "SC_not_achieved", "bound_violation_evap", "bound_violation_cond")
    assert [manifest["checks"][f"mode_B_{name}"] for name in missed] == [0, 0, 0, 0]


def test_ashp_trend_sweep_stops_on_a_missing_ceiling(monkeypatch: pytest.MonkeyPatch) -> None:
    """An infeasible ceiling (``binding == "infeasible"``, ``Q_max`` 0) or a NaN one has no maximum to divide by:
    the sweep raises instead of dividing by zero or stepping up forever."""
    from validation.analysis import ashp_trend as at

    from tmhp import AirSourceHeatPump

    for bad in (0.0, float("nan"), float("inf"), -1.0):
        with pytest.raises(ValueError):
            at._above_nameplate(bad, 3500.0)
    for ceiling in ({"Q_max [W]": 0.0, "binding": "infeasible"}, {"Q_max [W]": float("nan"), "binding": "cycle"}):
        monkeypatch.setattr(AirSourceHeatPump, "max_capacity", lambda self, *a, _c=ceiling, **k: dict(_c))
        with pytest.raises(RuntimeError, match="no capacity ceiling"):
            at.sweep()
