"""Fit of ``k_ov`` to a catalogue (#189, #441): the factor found, the rows left out, the messages, the records.

Two kinds of catalogue are used. One is solved by a boiler whose ``k_ov`` is known, so the fit has to give that
number back. The other belongs to :class:`Lines`, a machine whose COP is a formula of ``k_ov``: it needs no cycle,
so a test can choose where a row has no result and what the fit then does. The committed calibrations of the ten
validation catalogues are checked at the end, and against a search with the full cycle alone in
``test_calibration_method_study.py``.
"""

from __future__ import annotations

import functools
import json
import math
import warnings
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from tmhp import (
    AirSourceHeatPumpBoiler,
    CompressorCalibration,
    CompressorMapScale,
    OperatingLimitWarning,
    calibrate_compressor,
)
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
    (12.0, 35.0, 4000.0),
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
    """The fit returns the factor behind the catalogue, changes no other factor, and solves few values on the way.

    The fits without one of the rows share these values, and solve a few more next to them.
    """
    built: list[float] = []

    def counted(scale: CompressorMapScale) -> AirSourceHeatPumpBoiler:
        """The boiler under ``scale``, noting its ``k_ov``."""
        built.append(scale.k_ov)
        return make_model(scale)

    cal = calibrate_compressor(counted, catalogue(k_ov), columns=COLUMNS)
    assert cal.scale == CompressorMapScale(k_ov=k_ov)
    assert cal.excluded == [] and cal.points["fitted"].all()
    assert (cal.points["error_cal"] == 0.0).all() and cal.points["error_held_out"].abs().max() < 1e-3
    assert cal.passes[0] == 1.0 and cal.passes[-1] == k_ov and len(cal.passes) <= 6
    assert tuple(built[: len(cal.passes)]) == cal.passes and len(built) <= len(cal.passes) + 3
    assert cal.cycle_evaluations == len(built) * len(GRID)


def test_one_cycle_tells_the_cop_at_a_nearby_k_ov() -> None:
    """From the cycle at 1 the COP at 1.1 follows the full cycle to an eighth of the change, at every row.

    It is furthest off at the slowest rows, where the overall efficiency depends most on the speed, which the curve
    holds fixed. The heat that comes with the additional electricity is part of it: without ``heat_share`` the COP is
    further off.
    """
    points = [CataloguePoint(*row, 1.0) for row in GRID]
    at_1, at_2 = (
        [BoilerCatalogue().solve(make_model(CompressorMapScale(k_ov=k)), point) for point in points] for k in (1.0, 1.1)
    )
    start, full = (np.array([o.cop for o in outcomes]) for outcomes in (at_1, at_2))
    off = np.abs(cop_at(at_1, 1.0, 1.1)[0] - full)
    assert (off < 0.125 * (start - full)).all() and np.median(off / (start - full)) < 0.05
    heatless = [PointOutcome(True, cop=o.cop, power_share=o.power_share, heat_share=0.0) for o in at_1]
    further = np.abs(cop_at(heatless, 1.0, 1.1)[0] - full) / off
    assert (further > 1.2).all() and np.median(further) > 5.0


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
    for which in ("default", "cal"):
        relative = cal.points[f"cop_{which}"] / table["COP"] - 1.0
        assert cal.points[f"error_{which}"].tolist() == relative.tolist()
    assert (cal.points["error_cal"].abs() > 0.01).sum() >= 7


#: Columns of ``points`` and the results of ``analyze_steady`` they hold, next to ``rps``.
REPORTED = {
    "cop": "cop_sys [-]",
    "Q": "Q_ref_tank [W]",
    "T_dis": "T_ref_cmp_out [°C]",
    "pr": "pr_cmp [-]",
    "T_evap": "T_ref_evap_sat [°C]",
    "eta_v": "eta_v [-]",
    "eta_ov": "eta_ov [-]",
    "f_loss": "f_loss [-]",
    "Q_cmp_loss": "Q_cmp_loss [W]",
}


def steady(k_ov: float, T0: float, T_w_out: float, Q: float) -> dict:
    """The boiler's own result at a catalogue row, at the EN 14511 water boundary."""
    water, flow = en14511_condenser_water(T_w_out, Q)
    return make_model(CompressorMapScale(k_ov=k_ov)).analyze_steady(
        T_tank_w=water, T0=T0, Q_ref_tank=Q, m_dot_w=flow, return_dict=True
    )


def test_the_table_reports_the_results_of_the_two_models() -> None:
    """Every diagnostic of ``points`` is that of the default or of the calibrated model at the row."""
    points = calibrate_compressor(make_model, catalogue(0.8), columns=COLUMNS).points
    for which, k_ov, names in (("default", 1.0, ("cop", "Q", "T_dis")), ("cal", 0.8, tuple(REPORTED))):
        results = [steady(k_ov, *row) for row in GRID]
        for name in names:
            assert points[f"{name}_{which}"].tolist() == [result[REPORTED[name]] for result in results], name
        assert points[f"rps_{which}"].tolist() == [result["cmp_rpm [rpm]"] / 60.0 for result in results]
    outside = [bool(result["efficiency_extrapolated"]) for result in results]
    assert points["extrapolated"].tolist() == outside and True in outside and False in outside


def test_a_row_counts_down_to_one_percent_short() -> None:
    """With 99 % of the published capacity a row has a result, and reports what is delivered; with less it has none."""
    short = {}
    for duty in (19500.0, 20000.0, 20200.0):  # the boiler delivers 19.87 kW at most
        delivered = steady(1.0, 7.0, 35.0, duty)["Q_ref_tank [W]"]
        out = BoilerCatalogue().solve(make_model(CompressorMapScale()), CataloguePoint(7.0, 35.0, duty, 4.0))
        assert (out.feasible, out.reason) == ((True, "none") if delivered >= 0.99 * duty else (False, "capacity_short"))
        assert not out.feasible or delivered == out.Q
        short[duty] = 1.0 - delivered / duty
    assert abs(short[19500.0]) < 1e-9 and 0.005 < short[20000.0] < 0.01 < short[20200.0] < 0.02


def test_a_row_at_which_the_model_raises_is_left_out_with_its_words() -> None:
    """An outdoor temperature in kelvin is an error of the model, which says so; the other rows are fitted."""
    table = catalogue(0.8)
    table.loc[len(table)] = {"air": 280.15, "water": 45.0, "duty": 5000.0, "COP": 2.0}
    cal = calibrate_compressor(make_model, table, columns=COLUMNS)
    with pytest.raises(ValueError, match="a kelvin value") as raised:
        steady(1.0, 280.15, 45.0, 5000.0)
    assert cal.excluded == [{"row": len(GRID), "k_ov": 1.0, "reason": f"error: ValueError: {raised.value}"}]
    assert cal.k_ov == 0.8


def test_the_fit_keeps_the_limit_warnings_of_its_models_to_itself() -> None:
    """A row above the boiler warns when it is solved by hand; the fit lists it instead."""
    table = catalogue(0.8).iloc[:3]
    table.loc[3] = {"air": -7.0, "water": 45.0, "duty": 60000.0, "COP": 2.0}
    with pytest.warns(OperatingLimitWarning):
        steady(1.0, -7.0, 45.0, 60000.0)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        cal = calibrate_compressor(make_model, table, columns=COLUMNS)
    assert [lost["row"] for lost in cal.excluded] == [3]


def test_the_fit_passes_on_every_other_warning_of_a_model() -> None:
    """Only the limit warnings are held back: what else ``make_model`` warns of reaches the caller."""

    def outdated(scale: CompressorMapScale) -> CompressorMapScale:
        """The scale, with a warning that is not one of the operating limits."""
        warnings.warn("an old argument", DeprecationWarning, stacklevel=2)
        return scale

    with pytest.warns(DeprecationWarning, match="an old argument"):
        calibrate_compressor(outdated, lines_catalogue(1.2), adapter=Lines())


def test_a_model_that_ignores_its_scale_is_refused() -> None:
    """A ``make_model`` that forgets its argument would end at ``k_ov`` = 1 whatever the catalogue says."""
    with pytest.raises(ValueError, match="do not change with k_ov: make_model"):
        calibrate_compressor(lambda scale: make_model(CompressorMapScale()), catalogue(1.6), columns=COLUMNS)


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


def random_machine(seed: int, table: pd.DataFrame) -> Lines:
    """A machine up to 3 % off the straight lines on which some rows of ``table`` have no result above a ``k_ov`` of
    their own; the first row always has one."""
    rng = np.random.default_rng([seed, 1])
    limited = table["T0"][1:][rng.uniform(size=len(table) - 1) < 0.5]
    phase = rng.uniform(0.0, 6.0)
    return Lines(
        highest=dict(zip(limited, rng.uniform(0.9, 2.5, len(limited)), strict=True)),
        factor=lambda k_ov: 1.0 + 0.03 * math.sin(4.0 * k_ov + phase),
    )


@pytest.mark.filterwarnings("ignore:k_ov ends on its search limit")
@pytest.mark.parametrize("seed", range(40))
def test_a_held_out_error_is_that_of_a_fit_without_the_row(seed: int) -> None:
    """``error_held_out`` of a row is its error at the ``k_ov`` of a fit to the rest of the table.

    That fit may keep other rows than the fit to all. Where it has none left, or the row no result, there is no error.
    """
    table = random_catalogue(seed)
    machine = random_machine(seed, table)
    points = fit_lines(table, machine).points
    for i, row in table.iterrows():
        expected = math.nan
        if points.loc[i, "fitted"]:
            try:
                scale = fit_lines(table.drop(index=i), machine).scale
            except ValueError as none_left:
                assert "none of the" in str(none_left)
            else:
                expected = machine.solve(scale, CataloguePoint(**row)).cop / row["cop"] - 1.0
        assert points.loc[i, "error_held_out"] == pytest.approx(expected, rel=1e-12, nan_ok=True)


@pytest.mark.parametrize("n", [1, 3])
def test_a_fit_without_a_row_may_keep_a_row_that_the_fit_to_all_loses(n: int) -> None:
    """``n`` warm rows take the fit to 2, where the ``n`` cold rows have no result; without one of them it ends at 1.2.

    The errors of the warm rows held out are those at 1.2, not the zeros of the other warm rows at 2. They are there
    also when one warm row is all that the fit keeps.
    """
    cold, warm = (-15.0, -10.0, -5.0)[:n], (5.0, 10.0, 15.0)[:n]
    table = lines_catalogue((1.2,) * n + (2.0,) * n, T0=cold + warm)
    cal = fit_lines(table, Lines(highest=dict.fromkeys(cold, 1.9)))
    assert cal.k_ov == 2.0 and cal.points["fitted"].tolist() == [False] * n + [True] * n
    at_1_2 = errors_at(table, np.array([1.2]))[0, n:]
    assert at_1_2.min() > 0.13
    assert cal.points["error_held_out"].tolist()[n:] == pytest.approx(at_1_2.tolist())


def test_a_row_without_a_result_at_the_k_ov_of_the_others_has_no_held_out_error() -> None:
    """Without the coldest row the fit ends at 2, where that row has no result; the mean is over the other four."""
    table = lines_catalogue((1.2, 1.2, 1.2, 2.0, 2.0), T0=(-15.0, -10.0, -5.0, 5.0, 10.0))
    cal = fit_lines(table, Lines(highest={-15.0: 1.5}))
    assert cal.k_ov == 1.2 and cal.excluded == []
    held_out = cal.points["error_held_out"]
    assert held_out.isna().tolist() == [True, False, False, False, False]
    assert cal.mean_abs_error["held_out"] == pytest.approx(held_out[1:].abs().mean())


def test_no_row_is_solved_twice_at_a_k_ov() -> None:
    """The fits without a row take the cycles of the fit to all where they can; ``cycle_evaluations`` counts each once."""
    asked: Counter[tuple[float, float]] = Counter()

    class Counted(Lines):
        """:class:`Lines`, counting the rows it solves."""

        def solve(self, model: CompressorMapScale, point: CataloguePoint) -> PointOutcome:
            """The outcome of the formula, noted under its ``k_ov`` and row."""
            asked[model.k_ov, point.T0] += 1
            return super().solve(model, point)

    cal = fit_lines(lines_catalogue((1.2, 1.2, 1.3, 1.5, 1.5)), Counted())
    assert len({k_ov for k_ov, _ in asked}) > len(cal.passes) > 1  # some values only for a row held out
    assert set(asked.values()) == {1} and len(asked) == cal.cycle_evaluations


@pytest.mark.parametrize(
    ("k_ov", "highest", "passes"),
    [((1.6,) * 5, {-15.0: 0.9}, (1.0, 1.6)), ((0.8, 0.9, 1.0, 1.1, 1.2), {}, (1.0,))],
    ids=["with a row left out", "with a fit that ends at 1"],
)
def test_an_ignored_scale_is_noticed_at_the_first_other_value(
    k_ov: tuple[float, ...], highest: dict[float, float], passes: tuple[float, ...]
) -> None:
    """A model that repeats every result at another ``k_ov`` is refused at once, also when a row is left out.

    Rows that ask for 1 together end the fit there. The first other value is then that of a fit without one of them.
    """
    table, built = lines_catalogue(k_ov), []
    assert fit_lines(table, Lines(highest=highest)).passes == passes

    def ignoring(scale: CompressorMapScale) -> CompressorMapScale:
        """The default scale whatever ``scale`` is."""
        built.append(scale.k_ov)
        return CompressorMapScale()

    with pytest.raises(ValueError, match="do not change with k_ov: make_model"):
        calibrate_compressor(ignoring, table, adapter=Lines(highest=highest))
    assert len(built) == 2


@pytest.mark.parametrize(("rounded", "second"), [("cop", 1.001), ("power_share", 0.997)])
def test_one_number_that_repeats_is_no_ignored_scale(rounded: str, second: float) -> None:
    """A COP of two decimals, or such a share of the electricity, can be the same at the second value as at 1.

    The other number differs, so the model does use its scale; the fit goes on and ends where it can.
    """
    seen: list[PointOutcome] = []

    class Printed(Lines):
        """:class:`Lines` with one number as a catalogue prints it."""

        def solve(self, model: CompressorMapScale, point: CataloguePoint) -> PointOutcome:
            """The outcome of the formula, its number ``rounded`` to two decimals."""
            outcome = super().solve(model, point)
            seen.append(replace(outcome, **{rounded: round(getattr(outcome, rounded), 2)}))
            return seen[-1]

    cal = fit_lines(lines_catalogue(1.0, T0=(7.0,)).assign(cop=3.169), Printed())
    assert cal.passes[:2] == (1.0, second) and abs(cal.k_ov - 1.0) < 0.02
    assert getattr(seen[0], rounded) == getattr(seen[1], rounded)


def test_one_row_that_does_not_move_is_no_ignored_scale() -> None:
    """The scale is ignored when no row changes with it; a single row that stays as it is does not stop the fit."""

    class OneFixed(Lines):
        """:class:`Lines` with the row at 7 °C on the default maps whatever the scale."""

        def solve(self, model: CompressorMapScale, point: CataloguePoint) -> PointOutcome:
            """The outcome of the formula, at 7 °C that of ``k_ov`` = 1."""
            return super().solve(CompressorMapScale() if point.T0 == 7.0 else model, point)

    cal = fit_lines(lines_catalogue((1.2, 1.2, 1.2, 1.0, 1.2)), OneFixed())
    assert cal.k_ov == 1.2 and cal.mean_abs_error["cal"] < 1e-12


def test_the_fit_goes_on_until_a_value_comes_again() -> None:
    """A machine whose COP falls half as fast as its shares say is approached in small steps, and reached."""
    machine = Lines(factor=lambda k_ov: math.exp(0.12 * k_ov))
    table = lines_catalogue(2.0)
    table["cop"] *= machine.factor(2.0)
    cal = fit_lines(table, machine)
    assert len(cal.passes) > 6 and cal.k_ov == pytest.approx(2.0, abs=0.0015)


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
    # what the two models give is still listed, and no part of the mean errors
    assert cal.points[["cop_default", "cop_cal"]].notna().all(axis=None)
    assert cal.points["error_cal"][:3].abs().min() > 0.01 > 1e-12 > cal.mean_abs_error["cal"]
    assert cal.mean_abs_error["default"] == pytest.approx(cal.points["error_default"][3:].abs().mean())


@pytest.mark.parametrize(
    ("warm", "asked", "passes", "k_ov"),
    [
        (1.25, {2.5: (7.0, 1.0)}, (1.0, 2.5, 1.25), 1.25),
        (1.25, {2.5: (7.0, 1.8), 1.8: (7.0, 1.0)}, (1.0, 2.5, 1.8, 1.25), 1.25),
        (1.25, {1.0: (-15.0, 1.8), 2.5: (7.0, 1.8)}, (1.0, 1.8, 2.5, 1.25), 1.25),
        (1.01, {2.5: (7.0, 1.5), 1.5: (7.0, 2.5)}, (1.0, 2.5, 1.5), 1.0),
    ],
    ids=["1 comes again at once", "1 comes again later", "another value comes again", "no value is better than 1"],
)
def test_the_rows_left_are_fitted_again_from_a_value_solved_before_the_loss(
    warm: float, asked: dict[float, tuple[float, float]], passes: tuple[float, ...], k_ov: float
) -> None:
    """Three cold rows take the fit to 2.5, their own value, and have no result there; only the row at 7 °C is left.

    ``asked`` gives, for a ``k_ov``, the row and the value it asks for from there; from every other ``k_ov`` a row asks
    for its own value. So the row left can ask for a value that was solved for all four rows, and the fit goes on from
    it to the row's own, ``warm``. The result is the best of all values solved, those before the loss included.
    """
    own = {-15.0: 2.5, 7.0: warm}

    def cop(T0: float, k: float) -> float:
        """The COP of the formula at ``T0``."""
        return Lines().solve(CompressorMapScale(k_ov=k), CataloguePoint(T0, 35.0, 5000.0, 1.0)).cop

    factor = {k: cop(T0, own[T0]) / cop(T0, value) for k, (T0, value) in asked.items()}
    machine = Lines(highest={-15.0: 2.0}, factor=lambda k: factor.get(k, 1.0))
    cal = fit_lines(lines_catalogue((2.5, 2.5, 2.5, warm), T0=(-15.0, -15.0, -15.0, 7.0)), machine)
    assert cal.passes == passes and cal.k_ov == k_ov
    assert cal.points["fitted"].tolist() == [False, False, False, True]


def test_a_left_out_row_names_the_first_value_without_a_result() -> None:
    """The ``k_ov`` of a left-out row is 1 if the default model has no result, otherwise the one that has none."""
    cal = fit_lines(lines_catalogue(1.2), Lines(highest={-15.0: 0.9, -7.0: 1.1}))
    assert cal.excluded == [
        {"row": 0, "k_ov": 1.0, "reason": "capacity_short"},
        {"row": 1, "k_ov": 1.2, "reason": "capacity_short"},
    ]
    assert cal.k_ov == 1.2


def test_a_row_with_a_result_needs_its_cop_and_its_shares() -> None:
    """An adapter that leaves one of the three out, or gives one that no cycle has, is told so.

    A share outside 0 to 1 would put a pole into the curve of the COP. A row without a result needs none of the three,
    and has no COP: that of a smaller capacity is not the catalogue's.
    """
    whole = {"cop": 3.0, "power_share": 0.3, "heat_share": 0.1}
    assert PointOutcome(True, **whole).feasible and not PointOutcome(False, "capacity_short", Q=3200.0).feasible
    for shares in ((0.0, 0.0), (1.0, 1.0)):
        assert PointOutcome(True, cop=3.0, power_share=shares[0], heat_share=shares[1]).feasible
    wrong = {"cop": (0.0, -3.0, math.inf), "power_share": (-0.01, 1.01), "heat_share": (-0.01, 1.01)}
    for name, values in wrong.items():
        for value in (math.nan, *values):
            with pytest.raises(ValueError, match="needs a positive cop, and power_share and heat_share from 0 to 1"):
                PointOutcome(True, **{**whole, name: value})
    for cop in (3.0, 0.0, -3.0, math.inf):
        with pytest.raises(ValueError, match="a row without a result has no cop"):
            PointOutcome(False, "capacity_short", Q=3200.0, cop=cop)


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
    for k_ov, limit, text in ((0.1, K_OV_LIMITS[0], "0.3"), (6.0, K_OV_LIMITS[1], "3")):
        message = rf"k_ov ends on its search limit {text}: a value outside 0\.3 to 3 may fit the catalogue better$"
        for machine in (Lines(), Lines(highest={-15.0: 0.2})):  # the second leaves the first row out
            with pytest.warns(UserWarning, match=message) as told:
                cal = fit_lines(lines_catalogue(k_ov), machine)
            assert len(told) == 1 and cal.at_limit and cal.k_ov == limit
    assert not fit_lines(lines_catalogue(2.9)).at_limit


@pytest.mark.parametrize(
    ("low", "best"), [((0.95, 0.97), 1), ((0.97, 0.9), 0)], ids=["the second value", "the default maps"]
)
def test_a_machine_that_does_not_settle_ends_at_the_best_value_solved(low: tuple[float, float], best: int) -> None:
    """The fit stops when it asks for a value again, and takes the solved value with the smallest mean error.

    The COP is the formula's times ``low`` at the first two values solved and as the formula at the third, from which
    the fit asks for the first again. That one, the default maps, can be the closest to the catalogue.
    """
    asked: list[float] = []

    def unsettled(k_ov: float) -> float:
        """What multiplies the COP at ``k_ov``, by its place among the values asked for."""
        if k_ov not in asked:
            asked.append(k_ov)
        return dict(enumerate(low)).get(asked.index(k_ov), 1.0)

    table = lines_catalogue(1.0)
    cal = fit_lines(table, Lines(factor=unsettled))
    assert cal.passes == tuple(asked[:3])  # the fits without a row ask for more
    at = errors_at(table, np.array(cal.passes))
    errors = np.abs(np.reshape((*low, 1.0), (3, 1)) * (1.0 + at) - 1.0).mean(axis=1)
    assert cal.k_ov == cal.passes[best] and errors.argmin() == best
    assert cal.mean_abs_error["cal"] == pytest.approx(errors[best])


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
    reasons = {"compressor_min_speed": 5, "condensing_temp_above_max": 2, "cycle_invalid": 1}
    assert ", ".join(f"{reason} at k_ov 1 ({n})" for reason, n in reasons.items()) + ". Q is" in str(told.value)


def test_a_catalogue_above_the_unit_is_refused_without_a_word_on_units() -> None:
    """Capacities the unit does not reach are no slip of the unit: the message gives the reason and the ``k_ov``."""
    table = catalogue().iloc[:2].assign(duty=60000.0)
    with pytest.raises(
        ValueError, match=r"none of the 2 catalogue rows is left to fit: capacity_short at k_ov 1 \(2\)$"
    ):
        calibrate_compressor(make_model, table, columns=COLUMNS)


def test_a_table_that_loses_every_row_on_the_way_names_the_value() -> None:
    """Rows that the default maps solve and a larger ``k_ov`` loses are reported at that ``k_ov``, each once."""
    machine = Lines(highest={-15.0: 0.9, **dict.fromkeys((-7.0, 2.0, 7.0, 12.0), 2.0)})
    with pytest.raises(ValueError, match=r": capacity_short at k_ov 2\.5 \(4\), capacity_short at k_ov 1 \(1\)$"):
        fit_lines(lines_catalogue(2.5), machine)


def test_duties_of_the_other_sign_are_refused_without_a_word_on_units() -> None:
    """Negative or zero capacities are reported as such, not as kilowatts."""
    table = catalogue().iloc[:2]
    for duties in (-table["duty"], [-8000.0, 0.0], [-8.0, -5.0]):
        with pytest.raises(ValueError, match=r"none of the 2 catalogue rows .*invalid_duty at k_ov 1 \(2\)$"):
            calibrate_compressor(make_model, table.assign(duty=duties), columns=COLUMNS)


def test_a_model_that_cannot_be_built_says_why() -> None:
    """The reason of the constructor reaches the message."""

    def unbuildable(scale: CompressorMapScale) -> None:
        raise ValueError("no refrigerant R999")

    with pytest.raises(ValueError, match=r"no_model: ValueError: no refrigerant R999 at k_ov 1 \(5\)$"):
        calibrate_compressor(unbuildable, lines_catalogue(1.0), adapter=Lines())


def test_solved_rows_that_look_like_kilowatts_warn() -> None:
    """A table whose rows have results is fitted; capacities all below 300 W still get a word on the unit."""
    with pytest.warns(UserWarning, match="Q is in watts, and the largest in the catalogue is 9: it looks") as told:
        cal = fit_lines(lines_catalogue(1.2).assign(Q=[5.0, 6.0, 9.0, 8.0, 7.0]))
    assert len(told) == 1 and cal.k_ov == 1.2


@pytest.mark.parametrize(
    "capacities", [(250.0, 5000.0, 5000.0, 5000.0, 5000.0), (5.0, 6.0, -8000.0, 8.0, 7.0)], ids=["small", "negative"]
)
def test_one_capacity_that_is_no_kilowatt_keeps_the_word_back(capacities: tuple[float, ...]) -> None:
    """One small load in a table in watts is no slip of the unit, and -8000 is no kilowatt beside small numbers."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert fit_lines(lines_catalogue(1.2).assign(Q=capacities)).k_ov == 1.2


@pytest.mark.parametrize(
    ("table", "columns", "message"),
    [
        (lines_catalogue(1.0), {"T_dis": "Q"}, r"unknown catalogue quantities \['T_dis'\]"),
        (lines_catalogue(1.0).drop(columns="Q"), None, r"no column for \['Q'\]"),
        (lines_catalogue(1.0).assign(cop=0.0), None, "catalogue row 0: cop must be positive, got 0"),
        (lines_catalogue(1.0).assign(cop=-3.0), None, "catalogue row 0: cop must be positive, got -3"),
        (lines_catalogue(1.0).iloc[:0], None, "the catalogue has no rows"),
    ],
    ids=["a quantity the fit does not use", "a missing column", "a COP of zero", "a negative COP", "an empty table"],
)
def test_a_table_that_cannot_be_read_is_refused(table, columns, message) -> None:
    """A table the fit would misread is refused before anything is solved."""
    with pytest.raises(ValueError, match=message):
        calibrate_compressor(lambda scale: scale, table, columns=columns, adapter=Lines())


@pytest.mark.parametrize(
    "cell",
    [math.nan, math.inf, -math.inf, None, pd.NA, "n/a", 10**400, True, False, np.True_, np.False_],
    ids=["nan", "inf", "-inf", "None", "NA", "text", "10^400", "True", "False", "numpy True", "numpy False"],
)
@pytest.mark.parametrize("name", ["T0", "T_w_out", "Q", "cop"])
def test_a_cell_without_a_number_is_named(name: str, cell: object) -> None:
    """An empty cell of any column is refused with its row and quantity, not fitted around or passed to the model."""
    table = lines_catalogue(1.0).astype(object)
    table.loc[2, name] = cell
    for columns in (None, {name: "a name of its own"}):
        with pytest.raises(ValueError, match=rf"^catalogue row 2: no number for \['{name}'\]$"):
            calibrate_compressor(
                lambda scale: scale, table.rename(columns=columns or {}), columns=columns, adapter=Lines()
            )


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
    assert json.loads(text)["k_ov"] == a.k_ov
    back = CompressorCalibration.from_dict(json.loads(text))
    assert (back.scale, back.passes, back.excluded, back.adapter) == (a.scale, a.passes, a.excluded, "lines")
    assert back.cycle_evaluations == a.cycle_evaluations
    pd.testing.assert_frame_equal(back.points, a.points)


def test_a_record_of_other_default_maps_or_another_layout_is_refused() -> None:
    """The factor means something on its own maps only, and a record of 0.1.0 has another layout.

    A record without its ``k_ov`` is not read as the default maps, nor one whose ``k_ov`` is no number.
    """
    record = fit_lines(lines_catalogue(1.2)).to_dict()
    with pytest.raises(KeyError, match="k_ov"):
        CompressorCalibration.from_dict({name: value for name, value in record.items() if name != "k_ov"})
    with pytest.raises(TypeError, match="k_ov must be a real number, got True"):
        CompressorCalibration.from_dict({**record, "k_ov": True})
    with pytest.raises(CalibrationVersionError, match="Fit the catalogue again"):
        CompressorCalibration.from_dict({**record, "coefficient_version": "ossorio-r290-te-2026-11-21"})
    for schema in (1, 3, None):
        with pytest.raises(
            ValueError, match=rf"record of schema {schema}; the library reads 2\. Fit the catalogue again"
        ):
            CompressorCalibration.from_dict({**record, "schema": schema})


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
PAGE = Path(__file__).resolve().parents[1] / "docs/source/validation/calibrated.rst"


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


def test_the_summary_counts_only_the_fitted_rows() -> None:
    """Five left-out rows have a result of the fitted model, and no count of ``summary.csv`` takes them in.

    The first of them, a row of the default maps, ends further from the catalogue and the other four closer.
    """
    from validation.calibration import run as study

    cold = (-20.0, -15.0, -10.0, -7.0, 2.0)
    told = {"eta_ov": 0.6, "f_loss": 0.5, "extrapolated": True}
    table = lines_catalogue((1.0, 2.2, 2.2, 2.2, 2.2, 2.0, 2.0), T0=(*cold, 7.0, 12.0))
    cal = fit_lines(table, Lines(highest=dict.fromkeys(cold, 2.05), diagnostics=told))
    assert cal.points[["below_isentropic", "extrapolated"]].all(axis=None)
    assert (cal.points["error_cal"].abs() < cal.points["error_default"].abs()).tolist() == [False] + 6 * [True]
    row = study.summarise(SimpleNamespace(slug="unit", name="Unit", refrigerant="R32"), cal)
    counts = ("rows", "fitted", "rows_closer", "rows_further", "below_isentropic_rows", "extrapolated_rows")
    assert [row[name] for name in counts] == [7, 2, 2, 0, 2, 2]


class SolvedOnce(BoilerCatalogue):
    """The adapter of the library, keeping what it has solved: fits to parts of one table share their cycles."""

    solve = functools.cache(BoilerCatalogue.solve)


def test_a_committed_calibration_is_what_the_fit_gives() -> None:
    """The catalogue whose fit loses rows on the way (WH-MXC16J9E8) is fitted again and gives its record.

    So do fits to its table without each of the fitted rows: their ``k_ov`` give the errors held out, and some of them
    keep a row that the fit to the whole table loses.
    """
    from validation.calibration import run as study
    from validation.parity.run import _build_model
    from validation.parity.spec import load_all

    (catalog,) = load_all("panasonic_wh_mxc16j9e8")
    committed, table, adapter = study.read(catalog.slug), study.table(catalog), SolvedOnce()
    model = functools.cache(lambda scale: _build_model(catalog, {"compressor_scale": scale}))
    cal = calibrate_compressor(model, table, adapter=adapter)
    assert cal.passes == committed.passes and cal.k_ov == committed.k_ov, HINT
    assert cal.cycle_evaluations == committed.cycle_evaluations, HINT
    assert cal.excluded == committed.excluded, HINT
    for column in ("cop_cal", "error_held_out"):
        np.testing.assert_allclose(cal.points[column], committed.points[column], rtol=1e-4, atol=1e-6, err_msg=HINT)
    assert {lost["k_ov"] for lost in committed.excluded} == {1.0, committed.passes[1]}

    fitted = set(np.flatnonzero(cal.points["fitted"]))
    kept_more: list[tuple[float, str]] = []
    for i in fitted:
        rest = table.drop(index=i)
        without = calibrate_compressor(model, rest, adapter=adapter)
        row = CataloguePoint(**table.loc[i, ["T0", "T_w_out", "Q", "cop"]])
        cop = adapter.solve(model(without.scale), row).cop
        assert cal.points.loc[i, "error_held_out"] == cop / row.cop - 1.0
        for j in set(rest.index[without.points["fitted"]]) - fitted:
            kept_more.append((without.k_ov, f"A{table.T0[j]:.0f}/W{table.T_w_out[j]:.0f}"))
    assert kept_more == [(cal.k_ov, "A2/W60")] * 2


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

    page = PAGE.read_text(encoding="utf-8")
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
    first, second = summary.index[summary.held_out_mape_pct > summary.default_mape_pct]
    assert f"There it is larger than with the default maps on two units: {first} and {second}." in text

    points = {unit: study.read(slug).points for unit, slug in summary["slug"].items()}
    everything = pd.concat(points)
    fitted = everything[everything["fitted"].astype(bool)]
    assert fitted["error_held_out"].notna().all()  # "each predicted"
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
    assert (len(left_out), on_default, sum(map(len, lost.values()))) == (21, 15, 6)
    assert (
        f"Of the {len(everything)} rows {len(left_out)} are left out. The default maps give no result for {on_default} "
        "of them, as in the parity tables. The other six have a result there and lose it at a larger ``k_ov`` that the "
        "fit solves on its way: the discharge gas is hotter and reaches ``T_dis_max``, so the model delivers less than the "
        "published capacity (``capacity_short``) or does not run (``discharge_temp_above_max``)."
    ) in text
    named, back = [], []
    for unit, rows_lost in lost.items():
        rows = points[unit].loc[[e["row"] for e in rows_lost]]
        assert rows["feasible_default"].all() and not rows["fitted"].any() and summary.loc[unit, "k_ov"] > 1.0
        names = [f"A{row.T0:.0f}/W{row.T_w_out:.0f}".replace("-", "−") for row in rows.itertuples()]
        *most, last = names
        named.append(f"the {', '.join(most) + ' and ' if most else ''}{last} {'rows' if most else 'row'} of {unit}")
        for e, name, again in zip(rows_lost, names, rows["feasible_cal"], strict=True):
            if again:
                assert e["k_ov"] > summary.loc[unit, "k_ov"]
                back.append(f"the {name} row of {unit}")
    assert f"They are {', '.join(named[:-1])} and {named[-1]}." in text
    assert (
        "A row once left out stays out, also where the fit ends at a smaller ``k_ov`` at which it has a result again: "
        f"{' and '.join(back)}."
    ) in text
