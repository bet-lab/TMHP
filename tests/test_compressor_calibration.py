"""Compressor calibration fit (#189): identity, recovery of known factors, identification, diagnostics, records.

The catalogues here are synthetic: rows solved by a model whose scale is known,
so a fit must give that scale back. They are small (a few rows, the stages a
test needs) to keep the suite fast; the recovery tolerances hold for noise-free
rows, where the optimum is the truth.
"""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

from tmhp import AirSourceHeatPumpBoiler, CompressorCalibration, CompressorMapScale, calibrate_compressor
from tmhp.compressor_calibration import (
    DEFAULT_BOUNDS,
    DEFAULT_STAGES,
    FAIL_RESIDUAL,
    AdoptionRule,
    BoilerCatalogue,
    CalibrationVersionError,
    CataloguePoint,
    PointOutcome,
    _Evaluator,
    _Fit,
    _fit,
    _folds,
    _identification,
    _read_points,
)

#: Outdoor air [°C], leaving water [°C], duty [W]: a spread of lift and speed for a 9 kW R32 boiler.
GRID = (
    (-7.0, 35.0, 5000.0),
    (-7.0, 45.0, 4000.0),
    (2.0, 35.0, 7000.0),
    (2.0, 45.0, 5000.0),
    (7.0, 35.0, 9000.0),
    (7.0, 45.0, 6000.0),
    (7.0, 55.0, 4000.0),
    (12.0, 35.0, 3500.0),
)


def make_model(scale: CompressorMapScale) -> AirSourceHeatPumpBoiler:
    return AirSourceHeatPumpBoiler(ref="R32", hp_capacity=9000.0, compressor_scale=scale)


def catalogue(truth: CompressorMapScale, *, T_dis: bool = False, rps: bool = False, grid=GRID) -> pd.DataFrame:
    """The rows ``truth`` solves, with its COP (and discharge temperature, speed) as the published values."""
    model, adapter, rows = make_model(truth), BoilerCatalogue(), []
    for T0, T_w, Q in grid:
        out = adapter.solve(model, CataloguePoint(T0, T_w, Q, 1.0), "duty")
        assert out.feasible, (T0, T_w, Q, out.reason)
        row = {"air": T0, "water": T_w, "duty": Q, "COP": out.cop}
        if T_dis:
            row["Tdis"] = out.T_dis
        if rps:
            row["speed"] = out.rps
        rows.append(row)
    return pd.DataFrame(rows)


pytestmark = pytest.mark.filterwarnings("ignore::tmhp.OperatingLimitWarning")

COLUMNS = {"T0": "air", "T_w_out": "water", "Q": "duty", "cop": "COP", "T_dis": "Tdis", "rps": "speed"}
L0 = (("L0", ("k_v", "k_ov")),)


def stages(*labels: str):
    return tuple(s for s in DEFAULT_STAGES if s[0] in labels)


def test_identity_catalogue_keeps_the_default_maps_exactly() -> None:
    cal = calibrate_compressor(make_model, catalogue(CompressorMapScale()), columns=COLUMNS, stages=L0)
    assert cal.scale == CompressorMapScale() and cal.scale.is_identity
    assert cal.adopted_stage == "default"
    assert not cal.stages[-1].adopted and "already meets" in cal.stages[-1].reason
    # the calibrated predictions are the default model's, bit for bit
    pts = cal.points
    assert (pts["cop_cal"].to_numpy() == pts["cop_default"].to_numpy()).all()
    direct = catalogue(CompressorMapScale())["COP"].to_numpy()
    assert (pts["cop_default"].to_numpy() == direct).all()


def test_level_of_eta_ov_is_recovered_and_the_rest_reported_unidentified() -> None:
    truth = CompressorMapScale(k_ov=0.8)
    cal = calibrate_compressor(make_model, catalogue(truth), columns=COLUMNS, stages=L0)
    assert cal.scale.k_ov == pytest.approx(0.8, rel=1e-3)
    assert cal.adopted_stage == "L0"
    f = cal.factors
    assert f["k_ov"].status == "adopted" and f["k_ov"].stage == "L0"
    lo, hi = f["k_ov"].ci
    assert lo < cal.scale.k_ov < hi
    # at a fixed duty the COP does not locate eta_v, and a heating COP does not separate f_loss from eta_ov
    assert f["k_v"].status == "unidentified" and f["k_v"].value == 1.0
    assert f["k_f"].status == "unidentified" and f["k_f"].value == 1.0
    assert cal.stages[1].free == ("k_ov",)
    assert cal.trace["candidates"] > 1 and cal.trace["cycle_evaluations"] >= len(GRID)


def test_discharge_temperature_identifies_the_heat_loss_share() -> None:
    # The 9 kW row at +7 °C changes its operating point (the speed jumps by about
    # 0.7 rev/s) on a line through k_ov 0.85, k_f 1.475 (on main too). With k_f 1.5
    # the fit stayed at k_f 1 on the CI runners of PR #304 and not locally, so the
    # truth stays clear of that line.
    truth = CompressorMapScale(k_ov=0.85, k_f=1.25)
    cal = calibrate_compressor(make_model, catalogue(truth, T_dis=True), columns=COLUMNS, stages=stages("L0", "L1"))
    assert cal.adopted_stage == "L1", cal.stages
    assert cal.scale.k_ov == pytest.approx(0.85, rel=1e-3)
    assert cal.scale.k_f == pytest.approx(1.25, rel=1e-3)
    assert cal.factors["k_f"].status == "adopted"


def test_published_speed_identifies_the_volumetric_level() -> None:
    truth = CompressorMapScale(k_v=0.9, k_ov=0.85)
    cal = calibrate_compressor(make_model, catalogue(truth, rps=True), columns=COLUMNS, stages=L0)
    assert cal.stages[1].free == ("k_v", "k_ov")
    assert cal.scale.k_v == pytest.approx(0.9, rel=1e-3)
    assert cal.scale.k_ov == pytest.approx(0.85, rel=1e-3)


def test_a_shift_of_the_peak_speed_is_recovered() -> None:
    truth = CompressorMapScale(k_ov=0.85, delta_N=-10.0)
    cal = calibrate_compressor(make_model, catalogue(truth), columns=COLUMNS, stages=stages("L0", "M1"))
    assert cal.adopted_stage == "M1"
    assert cal.scale.delta_N == pytest.approx(-10.0, abs=0.5)
    assert cal.scale.k_ov == pytest.approx(0.85, rel=1e-2)
    assert cal.factors["delta_N"].status == "adopted"


def test_a_stage_the_data_cannot_improve_is_not_adopted_and_ends_the_sequence() -> None:
    truth = CompressorMapScale(k_ov=0.8)
    cal = calibrate_compressor(make_model, catalogue(truth), columns=COLUMNS, stages=stages("L0", "M1", "M2"))
    assert cal.adopted_stage == "L0"
    m1, m2 = cal.stages[2], cal.stages[3]
    assert not m1.adopted and not m2.adopted and "after a rejected stage" in m2.reason
    assert m2.rmse_cv is None
    assert cal.factors["delta_N"].status == "not_adopted" and cal.factors["delta_N"].value == 0.0
    assert cal.factors["delta_N"].stage == "M1"  # reported from the stage that tried it


def test_diagnostics_do_not_reject_rows_below_the_isentropic_discharge() -> None:
    # a high overall efficiency with a large heat loss: f_loss > 1 - eta_ov, the discharge below h2s (#275)
    truth = CompressorMapScale(k_ov=0.6, k_f=3.5)
    cal = calibrate_compressor(make_model, catalogue(truth, T_dis=True), columns=COLUMNS, stages=stages("L0", "L1"))
    pts = cal.points
    assert pts["below_isentropic"].any()
    assert pts.loc[pts["below_isentropic"], "feasible_cal"].all() and pts["fitted"].all()
    assert cal.excluded == []
    assert cal.scale.k_f == pytest.approx(3.5, rel=1e-3)
    assert (pts["Q_cmp_loss_cal"] > 0).all()


def test_rows_the_default_model_cannot_solve_are_listed_not_dropped_silently() -> None:
    df = catalogue(CompressorMapScale(k_ov=0.8))
    df.loc[len(df)] = {"air": -7.0, "water": 45.0, "duty": 60000.0, "COP": 2.0}  # far above the unit's ceiling
    cal = calibrate_compressor(make_model, df, columns=COLUMNS, stages=L0)
    assert cal.excluded == [{"row": len(df) - 1, "reason": "capacity_short"}]
    assert not cal.points["fitted"].iloc[-1] and cal.points["fitted"].iloc[:-1].all()
    assert cal.scale.k_ov == pytest.approx(0.8, rel=1e-3)


def test_a_catalogue_in_kilowatts_is_refused_with_the_reasons() -> None:
    df = catalogue(CompressorMapScale())
    df["duty"] /= 1000.0
    with pytest.raises(ValueError, match=rf"none of the {len(df)} catalogue rows: .*looks like kilowatts") as told:
        calibrate_compressor(make_model, df, columns=COLUMNS, stages=L0)
    # Two of the rows ask so little water that the least duty would boil it, and one ends without a named limit.
    assert "compressor_min_speed (5)" in str(told.value)


def test_a_catalogue_above_the_unit_is_refused_without_a_word_on_units() -> None:
    df = catalogue(CompressorMapScale()).iloc[:2].assign(duty=60000.0)
    with pytest.raises(ValueError, match=r"none of the 2 catalogue rows: capacity_short \(2\)$"):
        calibrate_compressor(make_model, df, columns=COLUMNS, stages=L0)


def test_duties_of_the_other_sign_are_refused_without_a_word_on_units() -> None:
    df = catalogue(CompressorMapScale()).iloc[:2]
    for duties in (-df["duty"], [-8000.0, 0.0]):
        with pytest.raises(ValueError, match="none of the 2 catalogue rows") as told:
            calibrate_compressor(make_model, df.assign(duty=duties), columns=COLUMNS, stages=L0)
        assert "kilowatts" not in str(told.value)


def test_a_model_that_cannot_be_built_says_why() -> None:
    def unbuildable(scale: CompressorMapScale) -> None:
        raise ValueError("no refrigerant R999")

    with pytest.raises(ValueError, match=r"no_model: ValueError: no refrigerant R999 \(8\)$"):
        calibrate_compressor(unbuildable, catalogue(CompressorMapScale()).iloc[:8], columns=COLUMNS, stages=L0)


def test_solved_rows_that_look_like_kilowatts_warn() -> None:
    class Solved(BoilerCatalogue):
        def solve(self, model, point, table):
            return PointOutcome(True, cop=point.cop, Q=point.Q)

    df = catalogue(CompressorMapScale())
    df["duty"] /= 1000.0
    with pytest.warns(UserWarning, match="Q is in watts") as told:
        calibrate_compressor(make_model, df, columns=COLUMNS, stages=(), adapter=Solved())
    assert len(told) == 1


def test_an_infeasible_candidate_row_gets_the_fixed_residual() -> None:
    rows = [CataloguePoint(T0, T_w, Q, 3.0, T_dis=80.0) for T0, T_w, Q in GRID[:3]]
    ev = _Evaluator(make_model, BoilerCatalogue(), rows, "duty", 50.0)
    out = ev.outcome(CompressorMapScale(k_f=10.0), 0)  # f_loss >= 1: no enthalpy left for the gas
    assert not out.feasible
    assert (ev.row_residuals(CompressorMapScale(k_f=10.0), 0) == FAIL_RESIDUAL).all()
    assert ev.row_residuals(CompressorMapScale(), 0).shape == (2,)  # COP and discharge temperature


def test_a_fit_is_deterministic_and_its_record_round_trips() -> None:
    df = catalogue(CompressorMapScale(k_ov=0.8), T_dis=True)
    a = calibrate_compressor(make_model, df, columns=COLUMNS, stages=stages("L0", "L1"))
    b = calibrate_compressor(make_model, df, columns=COLUMNS, stages=stages("L0", "L1"))
    record = a.to_dict()
    assert json.dumps(record) == json.dumps(b.to_dict())
    back = CompressorCalibration.from_dict(json.loads(json.dumps(record)))
    assert back.scale == a.scale
    assert back.factors == a.factors
    assert back.stages == a.stages
    assert back.to_dict() == record
    assert record["coefficient_version"] == a.coefficient_version


def test_a_record_of_other_default_maps_is_refused() -> None:
    record = calibrate_compressor(
        make_model, catalogue(CompressorMapScale(k_ov=0.8)), columns=COLUMNS, stages=L0
    ).to_dict()
    record["coefficient_version"] = "ossorio-r290-te-2026-11-21"
    with pytest.raises(CalibrationVersionError, match="Fit the catalogue again"):
        CompressorCalibration.from_dict(record)


def test_the_calibrated_scale_builds_the_calibrated_model() -> None:
    truth = CompressorMapScale(k_ov=0.8)
    cal = calibrate_compressor(make_model, catalogue(truth), columns=COLUMNS, stages=L0)
    model = AirSourceHeatPumpBoiler(ref="R32", hp_capacity=9000.0, compressor_scale=cal.scale)
    out = BoilerCatalogue().solve(model, CataloguePoint(*GRID[0], 1.0), "duty")
    assert out.cop == cal.points["cop_cal"].iloc[0]


def test_a_maximum_capacity_table_frees_the_volumetric_level() -> None:
    # rows at the unit's ceiling: requested 1.5 Q, the model stops at its maximum
    model, adapter, rows = make_model(CompressorMapScale()), BoilerCatalogue(), []
    for T0, T_w, _ in GRID[:4]:
        Q = 12000.0
        for _ in range(3):  # the water flow follows the row's capacity: iterate to a consistent row
            out = adapter.solve(model, CataloguePoint(T0, T_w, Q, 1.0), "max_capacity")
            assert out.feasible, out.reason
            Q = out.Q
        rows.append({"air": T0, "water": T_w, "duty": Q, "COP": out.cop})
    cal = calibrate_compressor(make_model, pd.DataFrame(rows), columns=COLUMNS, table="max_capacity", stages=L0)
    assert cal.factors["k_v"].status != "unidentified"
    assert cal.stages[1].free == ("k_v", "k_ov")


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"table": "peak"}, "table must be"),
        ({"columns": {"Tout": "air"}}, "unknown catalogue quantities"),
        ({"bounds": {"k_ov": (1.2, 2.0)}}, "must enclose its identity"),
        ({"stages": (("X", ("k_x",)),)}, "unknown factors"),
        ({"discharge_scale_K": 0.0}, "discharge_scale_K"),
    ],
)
def test_arguments_are_checked(kwargs, message) -> None:
    kwargs = {"columns": COLUMNS, **kwargs}
    with pytest.raises(ValueError, match=message):
        calibrate_compressor(make_model, catalogue(CompressorMapScale(), grid=GRID[:2]), **kwargs)


def test_rule_defaults_are_the_provisional_rule() -> None:
    rule = AdoptionRule()
    assert (rule.min_cv_gain, rule.ci_level, rule.max_corr, rule.n_folds) == (0.10, 0.95, 0.95, 5)
    assert math.isclose(rule.bound_tol, 0.01)
    assert np.isfinite(rule.rmse_floor)


def test_the_fixed_figures_draw_a_calibration() -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cal = calibrate_compressor(make_model, catalogue(CompressorMapScale(k_ov=0.8)), columns=COLUMNS, stages=L0)
    scores = cal.stage_scores()
    assert [s.label for s in scores] == ["default", "L0"] and scores[1].adopted
    for fig in (cal.plot_stages(), cal.plot_parity(), cal.plot_map("eta_ov")):
        assert fig.axes
        plt.close(fig)


def test_the_committed_calibration_study_reads_back_on_the_present_maps() -> None:
    """validation/results/calibration: each record is of the present default maps, and its default predictions
    are the parity results of the same rows (rerun with ``python -m validation.calibration.run``)."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "validation" / "results"
    summary = pd.read_csv(root / "calibration" / "summary.csv")
    assert len(summary) == 10
    for slug in summary["slug"]:
        cal = CompressorCalibration.from_dict(json.loads((root / "calibration" / f"{slug}.json").read_text()))
        parity = pd.read_csv(root / f"{slug}.csv")
        ours = cal.points["cop_default"].to_numpy(float)
        theirs = parity["cop_pred"].to_numpy(float)
        assert (np.isfinite(ours) == np.isfinite(theirs)).all(), slug
        np.testing.assert_allclose(ours[np.isfinite(ours)], theirs[np.isfinite(theirs)], rtol=1e-12, err_msg=slug)
        assert cal.adopted_stage == summary.set_index("slug").loc[slug, "adopted_stage"]


def _signed2(value: float) -> str:
    """A bias as the calibrated page prints it: two decimals with its sign (U+2212 minus), +0.00 for a vanishing one."""
    text = f"{value:+.2f}"
    return "+0.00" if text == "-0.00" else text.replace("-", "−")


def test_the_calibrated_page_prints_the_calibration_study() -> None:
    """validation/calibrated.rst: every cell of the table is its unit's row of the summary, and the pooled
    figures and the outlier's refused stage after it are recomputed from the study's records."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "validation" / "results"
    summary = pd.read_csv(root / "calibration" / "summary.csv").set_index("unit")
    page = (root.parents[1] / "docs" / "source" / "validation" / "calibrated.rst").read_text(encoding="utf-8")
    table = page.split(":name: validation-calibrated-cop", 1)[1].split("\n\nPooled over", 1)[0]
    header, *rows = ([cell.strip() for cell in row.split("\n      - ")] for row in table.split("\n    * - ")[1:])
    assert header == ["Unit", "Rows fitted", "Stage", "Adopted factors", "MAPE", "Bias", "CV ln-RMSE"]
    cells = {row[0]: row[1:] for row in rows}
    assert len(cells) == len(rows) == len(summary) and set(cells) == set(summary.index)  # one row per unit
    factors = ("k_v", "k_ov", "k_f", "delta_N", "w_N", "delta_r", "w_r")
    printed = {"k_ov": "{:.3f}", "delta_N": "{:+.1f} rev/s"}  # the factors any unit adopts, as the page prints them
    for unit, r in summary.iterrows():
        names = [name for name in factors if r[f"{name}_status"] == "adopted"]
        assert set(names) <= set(printed), (unit, names)
        adopted = [f"``{name}`` " + printed[name].format(r[name]).replace("-", "−") for name in names]
        assert cells[unit] == [
            f"{r.fitted}/{r.rows}",
            r.adopted_stage,
            ", ".join(adopted) or "--",
            f"{r.default_mape_pct:.2f} → {r.cal_mape_pct:.2f}",
            f"{_signed2(r.default_bias_pct)} → {_signed2(r.cal_bias_pct)}",
            f"{r.default_cv_ln_rmse:.3f} → {r.cal_cv_ln_rmse:.3f}",
        ], unit

    # "Pooled over the 145 fitted rows, MAPE falls from 6.55 to 5.98 % and the bias goes from +1.30 to +0.75 %;
    # the cross-validated ln-RMSE from 0.084 to 0.076." The cross-validated figure pools each unit's by its rows.
    points = []
    for slug in summary["slug"]:
        cal = CompressorCalibration.from_dict(json.loads((root / "calibration" / f"{slug}.json").read_text()))
        points.append(cal.points[cal.points["fitted"].astype(bool) & np.isfinite(cal.points["cop_default"])])
    pooled = pd.concat(points)
    default_err = (pooled["cop_default"] - pooled["cop"]) / pooled["cop"] * 100.0
    cal_err = (pooled["cop_cal"] - pooled["cop"]) / pooled["cop"] * 100.0
    weights = summary["fitted"].astype(float)

    def cv(column: str) -> float:
        return float(np.sqrt((weights * summary[column] ** 2).sum() / weights.sum()))

    flat = " ".join(page.split())
    assert (
        f"Pooled over the {len(pooled)} fitted rows, MAPE falls from {default_err.abs().mean():.2f} to "
        f"{cal_err.abs().mean():.2f} % and the bias goes from {default_err.mean():+.2f} to {cal_err.mean():+.2f} %; "
        f"the cross-validated ln-RMSE from {cv('default_cv_ln_rmse'):.3f} to {cv('cal_cv_ln_rmse'):.3f}."
    ) in flat
    assert len(pooled) == summary["fitted"].sum()
    # "One unit adopts the level k_ov alone (WH-UQ09HE8); WH-WXG16ME8 adopts a shift of the peak speed as well; the
    # other eight keep the default maps", each unit named where the study puts it. (Three units adopted k_ov alone
    # before the dry suction of #357.)
    words = dict(enumerate(("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")))
    level_only = [u for u, r in summary.iterrows() if r.adopted_stage == "L0"]
    (shifted,) = (u for u, r in summary.iterrows() if r.delta_N_status == "adopted")
    assert summary.loc[shifted, "k_ov_status"] == "adopted"
    kept = int((summary["adopted_stage"] == "default").sum())
    assert len(level_only) + 1 + kept == len(summary)
    adopt = "unit adopts" if len(level_only) == 1 else "units adopt"
    assert (
        f"{words[len(level_only)].capitalize()} {adopt} the level ``k_ov`` alone ({', '.join(level_only)}); "
        f"{shifted} adopts a shift of the peak speed as well; the other {words[kept]} keep the default maps"
    ) in flat
    # "WH-MXC16J9E8, the outlier at +12.7 %, is among them": the unit furthest off on the default maps, kept on them.
    outlier_unit = summary["default_bias_pct"].abs().idxmax()
    outlier = summary.loc[outlier_unit]
    assert outlier.adopted_stage == "default"
    assert f"{outlier_unit}, the outlier at {outlier.default_bias_pct:+.1f} %, is among them" in flat
    # Its refused level stage: "A level k_ov of 1.37 fits its rows to 5.3 % MAPE, but its cross-validated
    # ln-RMSE is above the default maps' (0.139 against 0.130)".
    cal = CompressorCalibration.from_dict(json.loads((root / "calibration" / f"{outlier.slug}.json").read_text()))
    default, level = cal.stages[0], next(stage for stage in cal.stages if stage.label == "L0")
    assert not level.adopted and level.rmse_cv > default.rmse_cv
    assert f"A level ``k_ov`` of {level.scale['k_ov']:.2f} fits its rows to {100.0 * level.mape_fit:.1f} % MAPE" in flat
    # "Above", the side the records give (the assertion before this one).
    assert (
        f"but its cross-validated ln-RMSE is above the default maps' ({level.rmse_cv:.3f} against "
        f"{default.rmse_cv:.3f})."
    ) in flat
    # And why: the stage's cross-validation, rerun with the record's seed and fold count on the model the study
    # builds, gives the recorded score; exactly one fold leaves a held-out row unsolved, and that row's fixed
    # residual alone puts the score above the default maps'.
    from validation.calibration.run import catalogues
    from validation.calibration.run import table as catalogue_table
    from validation.parity.run import _build_model

    catalog = catalogues([outlier.slug])[0]
    rows = _read_points(catalogue_table(catalog), None)
    ev = _Evaluator(
        lambda scale: _build_model(catalog, {"compressor_scale": scale}), BoilerCatalogue(), rows, cal.table, 50.0
    )
    fitted = np.flatnonzero(cal.points["fitted"].astype(bool).to_numpy())
    held, order, failed = [], [], []
    for test in _folds(len(fitted), cal.rule.n_folds, cal.rule.seed):
        train = np.delete(fitted, test)
        scale = _fit(ev, level.free, CompressorMapScale(**level.scale), train, DEFAULT_BOUNDS).scale
        held.append(ev.residuals(scale, fitted[test]))
        order += [int(i) for i in fitted[test]]
        failed += [
            (int(i), len(test), len(train), scale) for i in fitted[test] if not ev.outcome(scale, int(i)).feasible
        ]
    residuals = np.concatenate(held)
    assert len(residuals) == len(order) == len(fitted)  # one residual per row: COP only, the table prints no more
    assert float(np.sqrt(np.mean(residuals**2))) == pytest.approx(level.rmse_cv, rel=1e-4)
    ((row, n_test, n_train, scale),) = failed
    point = rows[row]
    assert ev.outcome(scale, row).reason == "capacity_short"
    condition = f"A{point.T0:.0f}/W{point.T_w_out:.0f}".replace("-", "−")
    numbers = dict(enumerate(("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")))
    numbers |= {11: "eleven", 12: "twelve", 13: "thirteen", 14: "fourteen"}
    assert (
        f"One of the {numbers[cal.rule.n_folds]} folds holds out the {condition} row with {numbers[n_test - 1]} "
        f"{'other' if n_test == 2 else 'others'}; the factor fitted on the remaining {numbers[n_train]} rows is {scale.k_ov:.2f}, and with it the "
        "model falls short of the published duty on that row (``capacity_short``)."
    ) in flat
    failed_residual = ev.residuals(scale, [row])
    assert (failed_residual == FAIL_RESIDUAL).all() and FAIL_RESIDUAL == 0.5
    others = residuals[np.array(order) != row]
    without = float(np.sqrt(np.mean(others**2)))  # the score of the other rows
    alone = FAIL_RESIDUAL / math.sqrt(len(residuals))  # the score with every other residual zero
    # "On its own gives ... above the default maps' ...; the other rows score ... without it": the other rows score
    # below the default maps, and the failed row's share of the score alone is above them. (Just below them, with
    # the two together above, from the rating-point LMTD defaults, #311, to the dry suction, #357.)
    assert without < default.rmse_cv < alone <= level.rmse_cv
    assert (
        f"(``capacity_short``). The failed row takes the fixed residual of {FAIL_RESIDUAL:g}, which on its own gives "
        f"a cross-validated ln-RMSE of {alone:.3f}, above the default maps' {default.rmse_cv:.3f}; the other "
        f"{numbers[len(others)]} rows score {without:.3f} without it."
    ) in flat


@pytest.mark.parametrize("jac_entry", [1.0e-5, math.nan])
def test_an_unbounded_interval_is_not_identified_and_does_not_abort(jac_entry: float) -> None:
    """A standard error whose limit overflows ``exp`` (1e-5) or is undefined (NaN) gives an unbounded interval.

    Before the #277 review the upper limit of a weakly constrained log factor raised OverflowError and
    aborted the whole calibration; it must instead leave the factor unidentified.
    """
    m = 12
    fit = _Fit(
        names=("k_ov",),
        scale=CompressorMapScale(k_ov=0.6),
        rmse=0.1,
        residuals=np.full(m, 0.1),
        jac=np.full((m, 1), jac_entry),
    )
    out = _identification(fit, ["k_ov"], AdoptionRule(), {"k_ov": (0.3, 3.0)})
    lo, hi = out["ci"]["k_ov"]
    assert not out["ok"]
    assert lo <= 1.0 <= hi
    assert hi == math.inf
