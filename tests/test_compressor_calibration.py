"""Fit of ``k_ov`` to a catalogue (#189, #441): the factor found, the rows left out, the messages, the records.

Two kinds of catalogue are used. One is solved by a boiler whose ``k_ov`` is known, so the fit has to give that
number back. The other belongs to :class:`Lines`, a machine whose COP is a formula of ``k_ov``: it needs no cycle,
so a test can choose where a row has no result and what the fit then does. The committed calibrations of the ten
validation catalogues are checked at the end, the choices behind the fit in ``test_calibration_method_study.py``.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tmhp import AirSourceHeatPumpBoiler, CompressorCalibration, CompressorMapScale, calibrate_compressor
from tmhp.compressor_calibration import (
    K_OV_LIMITS,
    K_OV_TOLERANCE,
    START_VALUES,
    BoilerCatalogue,
    CalibrationVersionError,
    CataloguePoint,
    PointOutcome,
    best_k_ov,
    cop_curves,
    curve_cop,
    held_out_cop,
    positive_curves,
)

from ._docs_figures import flat, table

pytestmark = pytest.mark.filterwarnings("ignore::tmhp.OperatingLimitWarning")

#: Outdoor air [°C], leaving water [°C], capacity [W]: a spread of lift and speed for a 9 kW R32 boiler.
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
COLUMNS = {"T0": "air", "T_w_out": "water", "Q": "duty", "cop": "COP"}


def make_model(scale: CompressorMapScale) -> AirSourceHeatPumpBoiler:
    """The boiler of these tests under ``scale``."""
    return AirSourceHeatPumpBoiler(ref="R32", hp_capacity=9000.0, compressor_scale=scale)


def catalogue(k_ov: float = 1.0) -> pd.DataFrame:
    """The rows of :data:`GRID` with the COPs of the boiler at ``k_ov``."""
    model, rows = make_model(CompressorMapScale(k_ov=k_ov)), []
    for T0, T_w, Q in GRID:
        out = BoilerCatalogue().solve(model, CataloguePoint(T0, T_w, Q, 1.0))
        assert out.feasible, (T0, T_w, Q, out.reason)
        rows.append({"air": T0, "water": T_w, "duty": Q, "COP": out.cop})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# A boiler of a known k_ov
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("k_ov", [0.35, 0.8, 1.0, 1.6, 2.5])
def test_a_known_k_ov_is_found_between_and_beyond_the_start_values(k_ov: float) -> None:
    """The fit returns the factor behind the catalogue within its tolerance, and changes no other factor."""
    cal = calibrate_compressor(make_model, catalogue(k_ov), columns=COLUMNS)
    assert cal.k_ov == pytest.approx(k_ov, rel=K_OV_TOLERANCE)
    assert cal.scale == CompressorMapScale(k_ov=cal.k_ov)
    assert cal.converged and cal.excluded == [] and cal.points["fitted"].all()
    assert cal.points["error_cal"].abs().max() < K_OV_TOLERANCE
    assert cal.passes[-1] == cal.k_ov and cal.cycle_evaluations == (3 + len(cal.passes)) * len(GRID)


def test_a_catalogue_of_the_default_maps_shows_no_error_before_the_fit() -> None:
    """``cop_default`` is the COP of the model without a scale, to the last bit."""
    points = calibrate_compressor(make_model, catalogue(), columns=COLUMNS).points
    assert (points["error_default"] == 0.0).all()


def test_the_model_of_the_fitted_scale_gives_the_reported_cops() -> None:
    """``make_model(cal.scale)`` is the machine behind ``cop_cal``, also where the catalogue is not met.

    The rows are moved off the boiler's own COPs by turns, so no single factor meets them.
    """
    table = catalogue(0.8)
    table["COP"] *= [1.06, 0.94] * 4
    cal = calibrate_compressor(make_model, table, columns=COLUMNS)
    model = make_model(cal.scale)
    cops = [BoilerCatalogue().solve(model, CataloguePoint(*row, 1.0)).cop for row in GRID]
    assert cal.points["cop_cal"].tolist() == cops
    assert cal.points["error_cal"].tolist() == (np.array(cops) / table["COP"] - 1.0).tolist()
    assert cal.points["error_cal"].abs().min() > 0.01


def test_a_row_above_the_unit_is_listed_and_not_fitted() -> None:
    """A capacity the boiler does not reach leaves the fit with its reason and does not move the factor."""
    table = catalogue(0.8)
    table.loc[len(table)] = {"air": -7.0, "water": 45.0, "duty": 60000.0, "COP": 2.0}
    cal = calibrate_compressor(make_model, table, columns=COLUMNS)
    assert cal.excluded == [{"row": len(GRID), "k_ov": 1.0, "reason": "capacity_short"}]
    assert cal.points["fitted"].tolist() == [True] * len(GRID) + [False]
    assert cal.k_ov == pytest.approx(0.8, rel=K_OV_TOLERANCE)
    left_out = cal.points.iloc[-1]
    assert left_out["reason_default"] == left_out["reason_cal"] == "capacity_short"
    assert math.isnan(left_out["cop_cal"]) and math.isnan(left_out["error_held_out"])


# ---------------------------------------------------------------------------
# A machine whose COP is a formula
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Lines:
    """A catalogue adapter for a machine whose COP is a formula of ``k_ov``; the model is the scale itself.

    The row at outdoor temperature ``T0`` has ``COP = (4 + 0.05 T0 + 0.4 k_ov) / (1 + 0.5 k_ov)``, times
    ``factor(k_ov)`` when that is given. ``highest`` gives the ``k_ov`` above which the row at a ``T0`` has no result.
    """

    highest: Mapping[float, float] = field(default_factory=dict)
    factor: Callable[[float], float] = lambda k_ov: 1.0
    outcome: PointOutcome = PointOutcome(True)
    name: str = "lines"

    def solve(self, model: CompressorMapScale, point: CataloguePoint) -> PointOutcome:
        """The COP of the formula at the published capacity."""
        k = model.k_ov
        if k > self.highest.get(point.T0, math.inf):
            return PointOutcome(False, "capacity_short")
        cop = (4.0 + 0.05 * point.T0 + 0.4 * k) / (1.0 + 0.5 * k) * self.factor(k)
        return replace(self.outcome, cop=cop, Q=point.Q)


def lines_catalogue(k_ov: float, T0: tuple[float, ...] = (-15.0, -7.0, 2.0, 7.0, 12.0)) -> pd.DataFrame:
    """The rows of :class:`Lines` at ``k_ov``."""
    model = CompressorMapScale(k_ov=k_ov)
    rows = [CataloguePoint(T, 35.0, 5000.0, 1.0) for T in T0]
    return pd.DataFrame([{**vars(p), "cop": Lines().solve(model, p).cop} for p in rows])


def fit_lines(table: pd.DataFrame, machine: Lines | None = None) -> CompressorCalibration:
    """:func:`calibrate_compressor` on a machine of :class:`Lines`."""
    return calibrate_compressor(lambda scale: scale, table, adapter=machine or Lines())


def test_one_pass_is_enough_where_the_cop_follows_the_curve() -> None:
    """Three start values and one check: four solutions per row, also beyond the start values."""
    for k_ov in (0.4, 1.1, 2.7):
        cal = fit_lines(lines_catalogue(k_ov))
        assert cal.k_ov == pytest.approx(k_ov, rel=1e-6)
        assert len(cal.passes) == 1 and cal.converged and cal.cycle_evaluations == 4 * 5


def test_a_row_lost_on_the_way_stays_out_of_the_fit() -> None:
    """A row without a result at the first fitted ``k_ov`` is left out with that ``k_ov``, and does not come back.

    Its published COP is 20 % low, which takes the first pass above the 2.05 up to which the row solves. Without it
    the factor is 2.0, where the row would solve again.
    """
    table = lines_catalogue(2.0)
    table.loc[0, "cop"] *= 0.8
    cal = fit_lines(table, Lines(highest={-15.0: 2.05}))
    assert cal.excluded == [{"row": 0, "k_ov": cal.passes[0], "reason": "capacity_short"}] and cal.passes[0] > 2.05
    assert len(cal.passes) == 2 and cal.converged and cal.k_ov == pytest.approx(2.0, rel=1e-6)
    assert cal.points["fitted"].tolist() == [False, True, True, True, True]
    assert cal.points[["cop_default", "cop_cal"]].notna().all(axis=None)  # what the two models give is still listed


def test_a_row_without_a_result_at_a_start_value_is_left_out_there() -> None:
    """The ``k_ov`` of a left-out row is 1 if the default model has no result, otherwise the one that has none."""
    cal = fit_lines(lines_catalogue(1.2), Lines(highest={-15.0: 0.9, -7.0: 1.1}))
    assert cal.excluded == [
        {"row": 0, "k_ov": 1.0, "reason": "capacity_short"},
        {"row": 1, "k_ov": START_VALUES[2], "reason": "capacity_short"},
    ]
    assert cal.k_ov == pytest.approx(1.2, rel=1e-6)


def test_a_row_whose_cops_follow_no_curve_is_left_out() -> None:
    """COPs that rise again with ``k_ov`` give a curve with a pole or a zero in the range: the row is not fitted."""

    class Kinked(Lines):
        def solve(self, model: CompressorMapScale, point: CataloguePoint) -> PointOutcome:
            out = super().solve(model, point)
            return replace(out, cop=2.0 * out.cop) if point.T0 == -15.0 and model.k_ov == START_VALUES[2] else out

    cal = fit_lines(lines_catalogue(1.1), Kinked())
    assert cal.excluded == [{"row": 0, "k_ov": None, "reason": "no_cop_curve"}]
    assert cal.k_ov == pytest.approx(1.1, rel=1e-6)


def test_diagnostics_reject_no_row() -> None:
    """A discharge below the isentropic one (#275) and maps read outside their data are flagged; the rows count."""
    flagged = PointOutcome(True, eta_ov=0.9, f_loss=0.15, Q_cmp_loss=200.0, extrapolated=True)
    cal = fit_lines(lines_catalogue(1.2), Lines(outcome=flagged))
    assert cal.points[["below_isentropic", "extrapolated", "fitted"]].all(axis=None) and cal.excluded == []
    usual = fit_lines(lines_catalogue(1.2), Lines(outcome=replace(flagged, eta_ov=0.8, extrapolated=False)))
    assert not usual.points[["below_isentropic", "extrapolated"]].any(axis=None)
    assert usual.k_ov == cal.k_ov


def test_a_factor_beyond_the_limits_warns() -> None:
    """A catalogue no ``k_ov`` of the range meets ends on the nearest limit, and says so."""
    for k_ov, limit in ((0.1, K_OV_LIMITS[0]), (6.0, K_OV_LIMITS[1])):
        with pytest.warns(UserWarning, match=r"k_ov ends on its search limit") as told:
            cal = fit_lines(lines_catalogue(k_ov))
        assert len(told) == 1 and cal.at_limit and cal.k_ov == pytest.approx(limit, rel=K_OV_TOLERANCE)
    assert not fit_lines(lines_catalogue(2.9)).at_limit


def test_a_factor_that_does_not_settle_warns() -> None:
    """A machine whose COP is by turns 0.5 % too high and too low after the start values stops after ten passes."""
    asked: list[float] = []

    def restless(k_ov: float) -> float:
        if k_ov not in asked:
            asked.append(k_ov)
        n = asked.index(k_ov)
        return 1.0 if n < 3 else 1.0 + 0.005 * (-1) ** n

    with pytest.warns(UserWarning, match=r"k_ov still moves after 10 passes") as told:
        cal = fit_lines(lines_catalogue(1.2), Lines(factor=restless))
    assert len(told) == 1 and not cal.converged and len(cal.passes) == 10 and len(asked) == 13
    assert not CompressorCalibration.from_dict(cal.to_dict()).converged


def test_mean_errors_are_those_of_the_fitted_rows() -> None:
    """``mean_abs_error`` averages the absolute error over the fitted rows; the rows left out do not enter."""
    table = lines_catalogue(1.2)
    table["cop"] *= [1.5, 1.04, 0.97, 1.02, 0.96]
    cal = fit_lines(table, Lines(highest={-15.0: 1.1}))
    fitted = cal.points.iloc[1:]
    for name in ("default", "cal", "held_out"):
        assert cal.mean_abs_error[name] == pytest.approx(fitted[f"error_{name}"].abs().mean())
    assert cal.mean_abs_error["cal"] < cal.mean_abs_error["default"] < cal.mean_abs_error["held_out"] + 0.2
    # every row is listed before and after, also the ones the factor takes further off
    further = fitted["error_cal"].abs() > fitted["error_default"].abs()
    assert further.any() and not further.all()


def test_a_table_of_one_row_has_no_held_out_error() -> None:
    """One row is fitted exactly; there is no other row to predict it from."""
    cal = fit_lines(lines_catalogue(1.2, T0=(7.0,)))
    assert cal.k_ov == pytest.approx(1.2, rel=1e-6)
    assert math.isnan(cal.mean_abs_error["held_out"]) and cal.mean_abs_error["cal"] < 1e-6


# ---------------------------------------------------------------------------
# The steps of the fit, on random rows
# ---------------------------------------------------------------------------
def random_curves(rng: np.random.Generator, n: int) -> np.ndarray:
    """``n`` rows of ``a, b, g`` with a COP that is positive and falls over every ``k_ov`` of the range."""
    a, g = rng.uniform(1.5, 9.0, n), rng.uniform(0.1, 1.5, n)
    return np.column_stack([a, a * g * rng.uniform(0.0, 0.9, n), g])


def test_a_curve_goes_through_the_cops_it_was_made_from() -> None:
    """Three COPs of ``(a + b k)/(1 + g k)`` at any three values give the same curve back, over the whole range."""
    rng = np.random.default_rng(1)
    for _ in range(200):
        truth = random_curves(rng, 5)
        k = np.sort(np.exp(rng.uniform(*np.log(K_OV_LIMITS), 3)))
        if min(k[1] / k[0], k[2] / k[1]) < 1.02:  # three values this close do not determine a curve
            continue
        found = cop_curves(k, np.column_stack([curve_cop(truth, v) for v in k]))
        assert positive_curves(found).all()
        for v in np.geomspace(*K_OV_LIMITS, 7):
            np.testing.assert_allclose(curve_cop(found, v), curve_cop(truth, v), rtol=1e-6)


def test_the_k_ov_found_has_the_smallest_sum_of_squared_logarithms() -> None:
    """:func:`best_k_ov` lies within a step of the best value of a fine grid, and its sum is not larger.

    The sums may differ by 1e-8: the search stops that far short of a limit.
    """
    rng, grid = np.random.default_rng(2), np.geomspace(*K_OV_LIMITS, 2001)
    for _ in range(100):
        n = int(rng.integers(1, 20))
        curves = random_curves(rng, n)
        cop = curve_cop(curves, float(np.exp(rng.uniform(*np.log(K_OV_LIMITS))))) * np.exp(rng.normal(0.0, 0.08, n))
        sums = [np.sum(np.log(curve_cop(curves, k) / cop) ** 2) for k in grid]
        found = best_k_ov(curves, cop)
        assert K_OV_LIMITS[0] <= found <= K_OV_LIMITS[1]
        assert np.sum(np.log(curve_cop(curves, found) / cop) ** 2) <= min(sums) + 1e-8
        assert abs(math.log(found / grid[int(np.argmin(sums))])) <= math.log(grid[1] / grid[0])


def test_the_power_gives_the_same_k_ov_as_the_cop() -> None:
    """At a given capacity the electricity is one over the COP; the squared logarithm does not tell them apart."""
    rng = np.random.default_rng(3)
    for _ in range(50):
        curves = random_curves(rng, 12)
        cop = curve_cop(curves, float(rng.uniform(0.6, 1.8))) * np.exp(rng.normal(0.0, 0.08, 12))
        a, b, g = curves.T
        power = np.column_stack([1.0 / a, g / a, b / a])  # (1 + g k)/(a + b k), written as a curve
        assert best_k_ov(power, 1.0 / cop) == pytest.approx(best_k_ov(curves, cop), rel=1e-6)


def test_a_held_out_cop_does_not_know_its_own_row() -> None:
    """Changing the published COP of a row changes the prediction of other rows and not its own."""
    rng = np.random.default_rng(4)
    curves = random_curves(rng, 13)
    cop = curve_cop(curves, 1.2) * np.exp(rng.normal(0.0, 0.05, 13))
    before = held_out_cop(curves, cop)
    assert np.isfinite(before).all()
    for i in range(13):
        moved = cop.copy()
        moved[i] *= 1.5
        after = held_out_cop(curves, moved)
        assert after[i] == before[i]
        assert (after != before).any()


# ---------------------------------------------------------------------------
# Tables that cannot be fitted
# ---------------------------------------------------------------------------
def test_a_catalogue_in_kilowatts_is_refused_with_the_reasons() -> None:
    """Capacities in kilowatts leave no row with a result; the message counts the reasons and names the unit."""
    table = catalogue()
    table["duty"] /= 1000.0
    with pytest.raises(ValueError, match=rf"none of the {len(GRID)} catalogue rows .*looks like kilowatts") as told:
        calibrate_compressor(make_model, table, columns=COLUMNS)
    assert f"compressor_min_speed ({len(GRID)})" in str(told.value)


def test_a_catalogue_above_the_unit_is_refused_without_a_word_on_units() -> None:
    """Capacities the unit does not reach are no slip of the unit: the message gives the reason and the ``k_ov``."""
    table = catalogue().iloc[:2].assign(duty=60000.0)
    values = ", ".join(f"{k:g}" for k in START_VALUES)
    message = rf"none of the 2 catalogue rows at every k_ov of {values}: capacity_short \(2\)$"
    with pytest.raises(ValueError, match=message):
        calibrate_compressor(make_model, table, columns=COLUMNS)


def test_duties_of_the_other_sign_are_refused_without_a_word_on_units() -> None:
    """Negative or zero capacities are reported as such, not as kilowatts."""
    table = catalogue().iloc[:2]
    for duties in (-table["duty"], [-8000.0, 0.0]):
        with pytest.raises(ValueError, match=r"none of the 2 catalogue rows .*invalid_duty \(2\)$"):
            calibrate_compressor(make_model, table.assign(duty=duties), columns=COLUMNS)


def test_a_model_that_cannot_be_built_says_why() -> None:
    """The reason of the constructor reaches the message."""

    def unbuildable(scale: CompressorMapScale) -> None:
        raise ValueError("no refrigerant R999")

    with pytest.raises(ValueError, match=r"no_model: ValueError: no refrigerant R999 \(5\)$"):
        calibrate_compressor(unbuildable, lines_catalogue(1.0), adapter=Lines())


def test_solved_rows_that_look_like_kilowatts_warn() -> None:
    """A table whose rows have results is fitted; capacities all below 300 W still get a word on the unit."""
    with pytest.warns(UserWarning, match="Q is in watts") as told:
        cal = fit_lines(lines_catalogue(1.2).assign(Q=5.0))
    assert len(told) == 1 and cal.k_ov == pytest.approx(1.2, rel=1e-6)


@pytest.mark.parametrize(
    ("table", "columns", "message"),
    [
        (lines_catalogue(1.0), {"T_dis": "Q"}, r"unknown catalogue quantities \['T_dis'\]"),
        (lines_catalogue(1.0).drop(columns="Q"), None, r"no column for \['Q'\]"),
        (lines_catalogue(1.0).assign(cop=0.0), None, "catalogue row 0: cop must be positive"),
        (lines_catalogue(1.0).iloc[:0], None, "the catalogue has no rows"),
    ],
    ids=["a quantity the fit does not use", "a missing column", "a COP of zero", "an empty table"],
)
def test_a_table_that_cannot_be_read_is_refused(table, columns, message) -> None:
    """A table the fit would misread is refused before anything is solved."""
    with pytest.raises(ValueError, match=message):
        calibrate_compressor(lambda scale: scale, table, columns=columns, adapter=Lines())


# ---------------------------------------------------------------------------
# Records and figures
# ---------------------------------------------------------------------------
def test_a_fit_is_deterministic_and_its_record_round_trips() -> None:
    """Two fits write the same record, and a record read back is the calibration, a left-out row included."""
    table = lines_catalogue(1.2)
    table["cop"] *= [1.0, 1.04, 0.97, 1.02, 0.96]
    a, b = (fit_lines(table, Lines(highest={-15.0: 0.9})) for _ in range(2))
    text = json.dumps(a.to_dict(), allow_nan=False)
    assert text == json.dumps(b.to_dict(), allow_nan=False)
    back = CompressorCalibration.from_dict(json.loads(text))
    assert (back.scale, back.passes, back.excluded, back.adapter) == (a.scale, a.passes, a.excluded, "lines")
    assert back.converged is True and back.cycle_evaluations == a.cycle_evaluations
    pd.testing.assert_frame_equal(back.points, a.points)


def test_a_record_of_other_default_maps_or_another_layout_is_refused() -> None:
    """The factor means something on its own maps only, and a record of 0.1.0 has another layout."""
    record = fit_lines(lines_catalogue(1.2)).to_dict()
    with pytest.raises(CalibrationVersionError, match="Fit the catalogue again"):
        CompressorCalibration.from_dict({**record, "coefficient_version": "ossorio-r290-te-2026-11-21"})
    with pytest.raises(ValueError, match=r"record of schema 1; the library reads 2\. Fit the catalogue again"):
        CompressorCalibration.from_dict({**record, "schema": 1})


def test_the_fixed_figures_draw_a_calibration() -> None:
    """The parity shows the fitted rows only; the map figure shows the default maps and the fitted scale."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cal = fit_lines(lines_catalogue(1.2), Lines(highest={-15.0: 1.25}))
    assert cal.points[["cop_default", "cop_cal"]].notna().all(axis=None) and len(cal.excluded) == 1
    parity = cal.plot_parity(title="Unit")
    assert [len(dots.get_offsets()) for ax in parity.axes for dots in ax.collections] == [4, 4]
    assert cal.plot_map("eta_ov").axes
    plt.close("all")


# ---------------------------------------------------------------------------
# The committed calibrations
# ---------------------------------------------------------------------------
HINT = "rerun `python -m validation.calibration.run`"


def test_the_committed_calibrations_are_of_the_present_model() -> None:
    """validation/results/calibration: each record reads back on the present maps, its default COPs are the parity
    results of the same rows, and ``summary.csv`` is the summary of the records."""
    from validation.calibration import run as study

    summary = pd.read_csv(study.OUT / "summary.csv")
    catalogs = study.catalogues()
    assert summary["slug"].tolist() == [c.slug for c in catalogs] and len(catalogs) == 10
    for catalog, (_, row) in zip(catalogs, summary.iterrows(), strict=True):
        cal = study.read(catalog.slug)
        parity = pd.read_csv(study.OUT.parent / f"{catalog.slug}.csv")["cop_pred"].to_numpy(float)
        ours = cal.points["cop_default"].to_numpy(float)
        assert (np.isfinite(ours) == np.isfinite(parity)).all(), f"{catalog.slug}: {HINT}"
        np.testing.assert_allclose(ours, parity, rtol=1e-12, err_msg=f"{catalog.slug}: {HINT}")
        fresh = study.summarise(catalog, cal)
        assert [*fresh, "seconds"] == list(summary.columns)
        for name, value in fresh.items():
            same = row[name] == pytest.approx(value, rel=1e-5) if isinstance(value, float) else row[name] == value
            assert same or (value == "" and pd.isna(row[name])), f"{catalog.slug} {name}: {HINT}"


def test_a_committed_calibration_is_what_the_fit_gives() -> None:
    """The catalogue whose fit loses a row on the way (WH-MXC16J9E8) is fitted again and gives its record."""
    from validation.calibration import run as study
    from validation.parity.run import _build_model

    (catalog,) = study.catalogues(["panasonic_wh_mxc16j9e8"])
    committed = study.read(catalog.slug)
    cal = calibrate_compressor(lambda s: _build_model(catalog, {"compressor_scale": s}), study.table(catalog))
    assert cal.passes == pytest.approx(committed.passes, rel=1e-4), HINT
    assert [(e["row"], e["reason"]) for e in cal.excluded] == [(e["row"], e["reason"]) for e in committed.excluded]
    np.testing.assert_allclose(cal.points["cop_cal"], committed.points["cop_cal"], rtol=1e-4, err_msg=HINT)
    assert len(committed.passes) == 2 and committed.k_ov > START_VALUES[2] and len(committed.excluded) == 1


def signed(number: float) -> str:
    """A mean error as the page prints it: two decimals with its sign (U+2212 minus), +0.00 for a vanishing one."""
    text = f"{number:+.2f}"
    return "+0.00" if text == "-0.00" else text.replace("-", "−")


def test_the_calibrated_page_prints_the_committed_calibrations() -> None:
    """validation/calibrated.rst: every cell of the table is its unit's row of the summary, and the sentences after
    it follow from the summary and the records."""
    from validation.calibration import run as study

    page = (Path(__file__).resolve().parents[1] / "docs/source/validation/calibrated.rst").read_text(encoding="utf-8")
    summary = pd.read_csv(study.OUT / "summary.csv").set_index("unit")
    cells = table(page, "Relative COP error before and after the fit, over the rows fitted [%]")
    assert cells.pop("Unit") == [
        "Rows fitted",
        "``k_ov``",
        "Mean absolute",
        "Mean absolute, held out",
        "Mean",
        "Largest",
    ]
    assert list(cells) == summary.index.tolist()
    for unit, r in summary.iterrows():
        assert cells[unit] == [
            f"{r.fitted}/{r.rows}",
            f"{r.k_ov:.3f}",
            f"{r.default_mape_pct:.2f} → {r.cal_mape_pct:.2f}",
            f"{r.held_out_mape_pct:.2f}",
            f"{signed(r.default_bias_pct)} → {signed(r.cal_bias_pct)}",
            f"{r.default_max_pct:.1f} → {r.cal_max_pct:.1f}",
        ], unit

    text = flat(page)
    assert (
        f"The mean absolute error of the ten units falls from {summary.default_mape_pct.mean():.2f} to "
        f"{summary.cal_mape_pct.mean():.2f} % on average. At rows held out of the fit, each predicted with the factor "
        f"fitted to the other four fifths of its table, it is {summary.held_out_mape_pct.mean():.2f} %."
    ) in text
    # "for the Samsung unit the mean absolute error rises": that unit alone, and its squared error falls
    (raised,) = summary.index[summary.cal_mape_pct > summary.default_mape_pct]
    r = summary.loc[raised]
    assert raised.startswith("Samsung")
    assert f"the mean absolute error rises, from {r.default_mape_pct:.2f} to {r.cal_mape_pct:.2f} %." in text
    points = {unit: study.read(slug).points for unit, slug in summary["slug"].items()}
    for unit, rows in points.items():
        rows = rows[rows["fitted"].astype(bool)]
        before, after = (np.sum(np.log(rows[name] / rows["cop"]) ** 2) for name in ("cop_default", "cop_cal"))
        assert after < before, unit

    everything = pd.concat(points)
    fitted = everything[everything["fitted"].astype(bool)]
    before, after = (100.0 * fitted[f"error_{which}"].abs() for which in ("default", "cal"))
    change = after - before
    closer, further = -change[change < 0], change[change > 0]
    assert (
        f"Of the {len(fitted)} rows fitted, {len(closer)} end closer to the catalogue, by {closer.mean():.1f} "
        f"percentage points on average, and {len(further)} further off, by {further.mean():.1f} on average and "
        f"{further.max():.1f} at most. The rows more than 10 % off fall from {(before > 10).sum()} to "
        f"{(after > 10).sum()}."
    ) in text

    # The rows left out: eight above the ceiling of the default maps, one that only the calibrated maps lose.
    left_out = [(unit, e) for unit, slug in summary["slug"].items() for e in study.read(slug).excluded]
    at_default = [e for _, e in left_out if e["k_ov"] == 1.0]
    ((unit, lost),) = [(unit, e) for unit, e in left_out if e["k_ov"] != 1.0]
    assert {e["reason"] for _, e in left_out} == {"capacity_short"}
    assert (len(left_out), len(at_default)) == (9, 8)
    assert f"Nine of the {len(everything)} rows are left out. Eight have no result on the default maps" in text
    row, first = points[unit].iloc[lost["row"]], study.read(summary.loc[unit, "slug"]).passes[0]
    assert bool(row["feasible_default"]) and not row["feasible_cal"] and lost["k_ov"] == first
    condition = f"A{row['T0']:.0f}/W{row['T_w_out']:.0f}".replace("-", "−")
    assert f"The ninth is the {condition} row of {unit}, which the default maps solve" in text
    assert f"at ``k_ov`` {first:.2f}, the first value fitted, the model falls short" in text
