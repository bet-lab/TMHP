"""Fit of ``k_ov`` to a catalogue (#189, #441): the factor found, the rows left out, the messages, the records.

Two kinds of catalogue are used. One is solved by a boiler whose ``k_ov`` is known, so the fit has to give that
number back. The other belongs to :class:`Lines`, a machine whose COP is a formula of ``k_ov``: it needs no cycle,
so a test can choose where a row has no result and what the fit then does. The committed calibrations of the ten
validation catalogues are checked at the end, and against a search with the full cycle alone in
``test_calibration_method_study.py``.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tmhp import AirSourceHeatPumpBoiler, CompressorCalibration, CompressorMapScale, calibrate_compressor
from tmhp.compressor_calibration import (
    K_OV_LIMITS,
    BoilerCatalogue,
    CalibrationVersionError,
    CataloguePoint,
    PointOutcome,
    cop_at,
)
from tmhp.standard_conditions import en14511_condenser_water

from ._docs_figures import flat, table

pytestmark = pytest.mark.filterwarnings("ignore::tmhp.OperatingLimitWarning")

#: Outdoor air [°C], leaving water [°C], capacity [W]: a spread of lift and speed for a 9 kW boiler. With R290 its
#: discharge gas stays below the limit at every ``k_ov`` used here.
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
    return AirSourceHeatPumpBoiler(ref="R290", hp_capacity=9000.0, compressor_scale=scale)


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
def test_a_known_k_ov_is_found(k_ov: float) -> None:
    """The fit returns the factor behind the catalogue, changes no other factor, and solves few values on the way."""
    cal = calibrate_compressor(make_model, catalogue(k_ov), columns=COLUMNS)
    assert cal.scale == CompressorMapScale(k_ov=k_ov)
    assert cal.excluded == [] and cal.points["fitted"].all()
    assert (cal.points["error_cal"] == 0.0).all() and cal.points["error_held_out"].abs().max() < 1e-3
    assert cal.passes[0] == 1.0 and cal.passes[-1] == k_ov and len(cal.passes) <= 5
    assert cal.cycle_evaluations == len(cal.passes) * len(GRID)


def test_one_cycle_tells_the_cop_at_a_nearby_k_ov() -> None:
    """From the cycle at 1 the COP at 1.1 follows the full cycle to a tenth of the change, at every row.

    The heat that comes with the additional electricity is part of it: without ``heat_share`` the COP is further off.
    """
    points = [CataloguePoint(*row, 1.0) for row in GRID]
    at_1, at_2 = (
        [BoilerCatalogue().solve(make_model(CompressorMapScale(k_ov=k)), point) for point in points] for k in (1.0, 1.1)
    )
    start, full = (np.array([o.cop for o in outcomes]) for outcomes in (at_1, at_2))
    off = np.abs(cop_at(at_1, 1.0, 1.1)[0] - full)
    assert (off < 0.1 * (start - full)).all()
    heatless = [PointOutcome(True, cop=o.cop, power_share=o.power_share, heat_share=0.0) for o in at_1]
    assert (np.abs(cop_at(heatless, 1.0, 1.1)[0] - full) > 2.0 * off).all()


def test_the_shares_are_those_of_the_energies() -> None:
    """Without frost the heat of the additional electricity is that electricity less the shell loss.

    ``heat_share`` comes from the enthalpies; the same share follows from the powers, ``f_loss`` and the COP.
    """
    solved = [BoilerCatalogue().solve(make_model(CompressorMapScale()), CataloguePoint(*row, 1.0)) for row in GRID[4:]]
    for out in solved:
        assert 0.0 < out.heat_share < out.power_share < 1.0 - out.eta_ov
        assert out.heat_share == pytest.approx(out.power_share * (1.0 - out.f_loss) / out.cop, rel=1e-9)


def test_a_catalogue_of_the_default_maps_shows_no_error_before_the_fit() -> None:
    """``cop_default`` is the COP of the model without a scale, to the last bit."""
    points = calibrate_compressor(make_model, catalogue(), columns=COLUMNS).points
    assert (points["error_default"] == 0.0).all()


def test_the_model_of_the_fitted_scale_gives_the_reported_cops() -> None:
    """``make_model(cal.scale)`` is the machine behind ``cop_cal``, also where the catalogue is not met.

    The rows are moved off the boiler's own COPs by turns, so no single factor meets them all.
    """
    table = catalogue(0.8)
    table["COP"] *= [1.06, 0.94] * 4
    cal = calibrate_compressor(make_model, table, columns=COLUMNS)
    model = make_model(cal.scale)
    cops = [BoilerCatalogue().solve(model, CataloguePoint(*row, 1.0)).cop for row in GRID]
    assert cal.points["cop_cal"].tolist() == cops
    assert cal.points["error_cal"].tolist() == (np.array(cops) / table["COP"] - 1.0).tolist()
    assert (cal.points["error_cal"].abs() > 0.01).sum() >= 7


def test_a_row_above_the_unit_is_listed_and_not_fitted() -> None:
    """A capacity the boiler does not reach leaves the fit with its reason and does not move the factor."""
    table = catalogue(0.8)
    table.loc[len(table)] = {"air": -7.0, "water": 45.0, "duty": 60000.0, "COP": 2.0}
    cal = calibrate_compressor(make_model, table, columns=COLUMNS)
    assert cal.excluded == [{"row": len(GRID), "k_ov": 1.0, "reason": "capacity_short"}]
    assert cal.points["fitted"].tolist() == [True] * len(GRID) + [False]
    assert cal.k_ov == 0.8
    left_out = cal.points.iloc[-1]
    assert left_out["reason_default"] == left_out["reason_cal"] == "capacity_short"
    assert math.isnan(left_out["cop_cal"]) and math.isnan(left_out["error_held_out"])


# ---------------------------------------------------------------------------
# A machine whose COP is a formula
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Lines:
    """A catalogue adapter for a machine whose COP is a formula of ``k_ov``; the model is the scale itself.

    For 1 kW of electricity at ``k_ov`` = 0 the row at outdoor temperature ``T0`` takes ``1 + 0.5 k_ov`` and gives
    ``4 + 0.05 T0 + 0.4 k_ov``: straight lines, as the fit takes them. ``factor(k_ov)`` multiplies the COP of a machine
    that does not keep to them. ``highest`` gives the ``k_ov`` above which the row at a ``T0`` has no result, and
    ``diagnostics`` what else an outcome reports.
    """

    highest: Mapping[float, float] = field(default_factory=dict)
    factor: Callable[[float], float] = lambda k_ov: 1.0
    diagnostics: Mapping[str, float] = field(default_factory=dict)
    name: str = "lines"

    def solve(self, model: CompressorMapScale, point: CataloguePoint) -> PointOutcome:
        """The COP of the formula and its two shares, at the published capacity."""
        k = model.k_ov
        if k > self.highest.get(point.T0, math.inf):
            return PointOutcome(False, "capacity_short")
        heat, power = 4.0 + 0.05 * point.T0 + 0.4 * k, 1.0 + 0.5 * k
        return PointOutcome(
            True,
            cop=heat / power * self.factor(k),
            power_share=0.5 * k / power,
            heat_share=0.4 * k / heat,
            Q=point.Q,
            **self.diagnostics,
        )


def lines_catalogue(
    k_ov: float | tuple[float, ...], T0: tuple[float, ...] = (-15.0, -7.0, 2.0, 7.0, 12.0)
) -> pd.DataFrame:
    """The rows of :class:`Lines` at ``k_ov``: one value for all rows, or one for each."""
    values = k_ov if isinstance(k_ov, tuple) else (k_ov,) * len(T0)
    rows = [CataloguePoint(T, 35.0, 5000.0, 1.0) for T in T0]
    cops = [Lines().solve(CompressorMapScale(k_ov=k), p).cop for k, p in zip(values, rows, strict=True)]
    return pd.DataFrame([{**vars(p), "cop": cop} for p, cop in zip(rows, cops, strict=True)])


def fit_lines(table: pd.DataFrame, machine: Lines | None = None) -> CompressorCalibration:
    """:func:`calibrate_compressor` on a machine of :class:`Lines`."""
    return calibrate_compressor(lambda scale: scale, table, adapter=machine or Lines())


def test_two_values_are_enough_where_the_energies_are_straight_lines() -> None:
    """The cycle at 1 gives the COP at every other ``k_ov``, so the fit solves 1 and the answer, and no more."""
    for k_ov in (0.4, 1.1, 2.7):
        cal = fit_lines(lines_catalogue(k_ov))
        assert cal.k_ov == k_ov and cal.passes == (1.0, k_ov) and cal.cycle_evaluations == 2 * 5
    assert fit_lines(lines_catalogue(1.0)).passes == (1.0,)


def random_catalogue(seed: int) -> pd.DataFrame:
    """A table of 2 to 20 rows of :class:`Lines` whose published COPs scatter by 8 % about some ``k_ov``."""
    rng = np.random.default_rng(seed)
    n = int(rng.integers(2, 21))
    table = lines_catalogue(float(rng.uniform(0.35, 2.8)), T0=tuple(rng.uniform(-20.0, 25.0, n)))
    table["cop"] *= np.exp(rng.normal(0.0, 0.08, n))
    return table


def errors_at(table: pd.DataFrame, k_ov: np.ndarray) -> np.ndarray:
    """The relative COP error of :class:`Lines`, written out: a line per value of ``k_ov``, a column per row."""
    k = k_ov[:, None]
    return (4.0 + 0.05 * table["T0"].to_numpy() + 0.4 * k) / (1.0 + 0.5 * k) / table["cop"].to_numpy() - 1.0


#: Every ``k_ov`` the fit may return: 0.3 to 3 in steps of 0.001.
ALL_K_OV = np.arange(300, 3001) / 1000


@pytest.mark.filterwarnings("ignore:k_ov ends on its search limit")
@pytest.mark.parametrize("seed", range(40))
def test_no_other_k_ov_has_a_smaller_mean_error(seed: int) -> None:
    """Of all values from 0.3 to 3 the fit returns the one with the smallest mean absolute error of its rows."""
    table = random_catalogue(seed)
    cal = fit_lines(table)
    mean = np.abs(errors_at(table, ALL_K_OV)).mean(axis=1)
    assert cal.k_ov == ALL_K_OV[mean.argmin()]
    assert cal.mean_abs_error["cal"] == pytest.approx(mean.min(), rel=1e-9)
    assert cal.mean_abs_error["cal"] <= cal.mean_abs_error["default"]


@pytest.mark.filterwarnings("ignore:k_ov ends on its search limit")
@pytest.mark.parametrize("seed", range(20))
def test_a_held_out_error_is_that_of_a_fit_without_the_row(seed: int) -> None:
    """``error_held_out`` of a row is its error at the ``k_ov`` that its table gives without it."""
    table = random_catalogue(seed)
    points = fit_lines(table).points
    for i in table.index:
        rest = fit_lines(table.drop(index=i))
        assert points.loc[i, "error_held_out"] == pytest.approx(errors_at(table, np.array([rest.k_ov]))[0, i], rel=1e-9)
    assert (points["error_held_out"].abs() >= points["error_cal"].abs() - 1e-12).all()


def test_a_row_lost_on_the_way_stays_out_of_the_fit() -> None:
    """A row without a result at the first fitted ``k_ov`` is left out with that ``k_ov``, and does not come back.

    Three of the five rows ask for 2.2 and have no result above 2.05; the other two then ask for 2, where the three
    would solve again.
    """
    table = lines_catalogue((2.2, 2.2, 2.2, 2.0, 2.0))
    cal = fit_lines(table, Lines(highest={-15.0: 2.05, -7.0: 2.05, 2.0: 2.05}))
    assert cal.passes == (1.0, 2.2, 2.0) and cal.k_ov == 2.0
    assert cal.excluded == [{"row": row, "k_ov": 2.2, "reason": "capacity_short"} for row in range(3)]
    assert cal.points["fitted"].tolist() == [False, False, False, True, True]
    assert cal.points[["cop_default", "cop_cal"]].notna().all(axis=None)  # what the two models give is still listed


def test_a_left_out_row_names_the_first_value_without_a_result() -> None:
    """The ``k_ov`` of a left-out row is 1 if the default model has no result, otherwise the one that has none."""
    cal = fit_lines(lines_catalogue(1.2), Lines(highest={-15.0: 0.9, -7.0: 1.1}))
    assert cal.excluded == [
        {"row": 0, "k_ov": 1.0, "reason": "capacity_short"},
        {"row": 1, "k_ov": 1.2, "reason": "capacity_short"},
    ]
    assert cal.k_ov == 1.2


def test_a_row_with_a_result_needs_its_cop_and_its_shares() -> None:
    """An adapter that leaves one of the three out is told so; a row without a result needs none."""
    whole = {"cop": 3.0, "power_share": 0.3, "heat_share": 0.1}
    assert PointOutcome(True, **whole).feasible and not PointOutcome(False, "capacity_short").feasible
    for name in whole:
        with pytest.raises(ValueError, match="needs cop, power_share and heat_share"):
            PointOutcome(True, **{key: value for key, value in whole.items() if key != name})


def test_diagnostics_reject_no_row() -> None:
    """A discharge below the isentropic one (#275) and maps read outside their data are flagged; the rows count."""
    flagged = {"eta_ov": 0.9, "f_loss": 0.15, "Q_cmp_loss": 200.0, "extrapolated": True}
    cal = fit_lines(lines_catalogue(1.2), Lines(diagnostics=flagged))
    assert cal.points[["below_isentropic", "extrapolated", "fitted"]].all(axis=None) and cal.excluded == []
    usual = fit_lines(lines_catalogue(1.2), Lines(diagnostics={**flagged, "eta_ov": 0.8, "extrapolated": False}))
    assert not usual.points[["below_isentropic", "extrapolated"]].any(axis=None)
    assert usual.k_ov == cal.k_ov


def test_a_factor_beyond_the_limits_warns() -> None:
    """A catalogue no ``k_ov`` of the range meets ends on the nearest limit, and says so."""
    for k_ov, limit in ((0.1, K_OV_LIMITS[0]), (6.0, K_OV_LIMITS[1])):
        with pytest.warns(UserWarning, match=r"k_ov ends on its search limit") as told:
            cal = fit_lines(lines_catalogue(k_ov))
        assert len(told) == 1 and cal.at_limit and cal.k_ov == limit
    assert not fit_lines(lines_catalogue(2.9)).at_limit


def test_a_machine_that_does_not_settle_ends_at_the_best_value_solved() -> None:
    """The fit stops when it asks for a value again, and takes the solved value with the smallest mean error.

    The COP is 5 % low at the first value solved, 3 % low at the second and as the formula at the third, from which the
    fit asks for the first again. The second is the one closest to the catalogue.
    """
    asked: list[float] = []

    def unsettled(k_ov: float) -> float:
        if k_ov not in asked:
            asked.append(k_ov)
        return (0.95, 0.97, 1.0)[asked.index(k_ov)]

    cal = fit_lines(lines_catalogue(1.0), Lines(factor=unsettled))
    first, second, third = cal.passes
    assert first == 1.0 and second < third < first and cal.k_ov == second
    assert cal.mean_abs_error["cal"] < 0.03 < cal.mean_abs_error["default"]


def test_mean_errors_are_those_of_the_fitted_rows() -> None:
    """``mean_abs_error`` averages the absolute error over the fitted rows; the rows left out do not enter."""
    table = lines_catalogue(1.3)
    table["cop"] *= [1.5, 1.04, 0.97, 1.02, 0.96]
    cal = fit_lines(table, Lines(highest={-15.0: 1.1}))
    fitted = cal.points.iloc[1:]
    assert cal.points["fitted"].tolist() == [False, True, True, True, True]
    for name in ("default", "cal", "held_out"):
        assert cal.mean_abs_error[name] == pytest.approx(fitted[f"error_{name}"].abs().mean())
    assert cal.mean_abs_error["cal"] < cal.mean_abs_error["held_out"] < cal.mean_abs_error["default"]
    # every row is listed before and after, also the ones the factor takes further off
    further = fitted["error_cal"].abs() > fitted["error_default"].abs()
    assert further.any() and not further.all()


def test_a_table_of_one_row_has_no_held_out_error() -> None:
    """One row is fitted exactly; there is no other row to predict it from."""
    cal = fit_lines(lines_catalogue(1.2, T0=(7.0,)))
    assert cal.k_ov == 1.2
    assert math.isnan(cal.mean_abs_error["held_out"]) and cal.mean_abs_error["cal"] < 1e-12


# ---------------------------------------------------------------------------
# Tables that cannot be fitted
# ---------------------------------------------------------------------------
def test_a_catalogue_in_kilowatts_is_refused_with_the_reasons() -> None:
    """Capacities in kilowatts leave no row with a result; the message counts the reasons and names the unit."""
    table = catalogue()
    table["duty"] /= 1000.0
    with pytest.raises(ValueError, match=rf"none of the {len(GRID)} catalogue rows .*looks like kilowatts") as told:
        calibrate_compressor(make_model, table, columns=COLUMNS)
    # Two of the rows ask so little water that the least duty would boil it, and one ends without a named limit.
    assert "compressor_min_speed (5), condensing_temp_above_max (2), cycle_invalid (1)." in str(told.value)


def test_a_catalogue_above_the_unit_is_refused_without_a_word_on_units() -> None:
    """Capacities the unit does not reach are no slip of the unit: the message gives the reason and the ``k_ov``."""
    table = catalogue().iloc[:2].assign(duty=60000.0)
    with pytest.raises(ValueError, match=r"none of the 2 catalogue rows at k_ov 1: capacity_short \(2\)$"):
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
    assert len(told) == 1 and cal.k_ov == 1.2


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
    assert back.cycle_evaluations == a.cycle_evaluations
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

    table = lines_catalogue((1.3, 1.3, 1.3, 1.2, 1.2))
    cal = fit_lines(table, Lines(highest={-15.0: 1.25}))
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
    """The catalogue whose fit loses rows on the way (WH-MXC16J9E8) is fitted again and gives its record."""
    from validation.calibration import run as study
    from validation.parity.run import _build_model

    (catalog,) = study.catalogues(["panasonic_wh_mxc16j9e8"])
    committed = study.read(catalog.slug)
    cal = calibrate_compressor(lambda s: _build_model(catalog, {"compressor_scale": s}), study.table(catalog))
    assert cal.passes == committed.passes and cal.k_ov == committed.k_ov, HINT
    assert [(e["row"], e["reason"]) for e in cal.excluded] == [(e["row"], e["reason"]) for e in committed.excluded]
    np.testing.assert_allclose(cal.points["cop_cal"], committed.points["cop_cal"], rtol=1e-4, err_msg=HINT)
    assert {lost["k_ov"] for lost in committed.excluded} == {1.0, committed.passes[1]}


def test_the_rows_a_larger_k_ov_loses_are_at_the_discharge_limit() -> None:
    """Each committed row that the default maps solve and the fit loses is held back or refused by ``T_dis_max``."""
    from validation.calibration import run as study
    from validation.parity.run import _build_model

    limits = []
    for catalog in study.catalogues():
        for lost in study.read(catalog.slug).excluded:
            if lost["k_ov"] > 1.0:
                point = catalog.points[lost["row"]]
                water, flow = en14511_condenser_water(point.t_sink_C, 1000.0 * point.q_kW)
                model = _build_model(catalog, {"compressor_scale": CompressorMapScale(k_ov=lost["k_ov"])})
                result = model.analyze_steady(
                    T_tank_w=water, T0=point.t_source_C, Q_ref_tank=1000.0 * point.q_kW, m_dot_w=flow, return_dict=True
                )
                limits.append((lost["reason"], result["capacity_binding"] or result["failure_reason"]))
    assert sorted(limits) == [
        *[("capacity_short", "discharge_temperature")] * 4,
        *[("discharge_temp_above_max", "discharge_temp_above_max")] * 2,
    ]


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
        f"{summary.cal_mape_pct.mean():.2f} % on average. It rises for no unit, since it is the error the fit makes "
        "small. At rows held out, each predicted with the factor fitted to all other rows of its table, it is "
        f"{summary.held_out_mape_pct.mean():.2f} %."
    ) in text
    assert (summary.cal_mape_pct < summary.default_mape_pct).all()
    *panasonic, samsung = summary.index[summary.held_out_mape_pct > summary.default_mape_pct]
    assert len(panasonic) == 2 and samsung.startswith("Samsung")
    assert (
        f"There it is larger than with the default maps on three units: {', '.join(panasonic)} and the Samsung unit."
    ) in text

    points = {unit: study.read(slug).points for unit, slug in summary["slug"].items()}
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

    # The rows left out: those without a result on the default maps, and six that only a larger k_ov loses.
    left_out = [(unit, e) for unit, slug in summary["slug"].items() for e in study.read(slug).excluded]
    lost: dict[str, list[dict]] = {}
    for unit, e in left_out:
        if e["k_ov"] != 1.0:
            lost.setdefault(unit, []).append(e)
    on_default = (~everything["feasible_default"].astype(bool)).sum()
    assert (len(left_out), on_default, sum(map(len, lost.values()))) == (30, 24, 6)
    assert (
        f"Of the {len(everything)} rows {len(left_out)} are left out. The default maps give no result for {on_default} "
        "of them, as in the parity tables. The other six have a result there and lose it at the larger ``k_ov`` of "
        "their unit: the discharge gas is hotter and reaches ``T_dis_max``, so the model delivers less than the "
        "published capacity (``capacity_short``) or does not run (``discharge_temp_above_max``)."
    ) in text
    named = []
    for unit, rows_lost in lost.items():
        rows = points[unit].loc[[e["row"] for e in rows_lost]]
        assert rows["feasible_default"].all() and not rows["feasible_cal"].any() and summary.loc[unit, "k_ov"] > 1.0
        *most, last = (f"A{row.T0:.0f}/W{row.T_w_out:.0f}".replace("-", "−") for row in rows.itertuples())
        named.append(f"the {', '.join(most) + ' and ' if most else ''}{last} {'rows' if most else 'row'} of {unit}")
    assert f"They are {', '.join(named[:-1])} and {named[-1]}." in text
