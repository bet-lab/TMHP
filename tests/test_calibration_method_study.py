"""The fit of ``k_ov`` against a search with the full cycle alone (``validation/calibration/method.py``, #441).

The study solves the ten air-to-water catalogues with the full cycle at 16 values of ``k_ov`` and searches these COPs
for the ``k_ov`` with the smallest error (``validation/results/calibration_method/``). Checked here:

- a sample of the full cycles, solved again, and the COPs of the default maps against the parity results;
- the search, against a loop over every ``k_ov``, and the committed table against the committed COPs;
- that :func:`tmhp.calibrate_compressor`, which computes the COPs from one cycle, finds the same ``k_ov``;
- the table and the sentences ``docs/source/validation/calibrated.rst`` takes from it.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from validation.calibration import method as study

from ._docs_figures import flat, quotes, sentence, table

HINT = "rerun `python -m validation.calibration.method`"
PAGE = Path(__file__).resolve().parents[1] / "docs/source/validation/calibrated.rst"


@pytest.fixture(scope="module")
def cops() -> pd.DataFrame:
    """The committed COPs of the full cycle."""
    return pd.read_csv(study.OUT / "cop_by_k_ov.csv")


@pytest.fixture(scope="module")
def measures() -> pd.DataFrame:
    """The committed fits, by error made small and unit."""
    return pd.read_csv(study.OUT / "error_measures.csv").set_index(["measure", "slug"])


@pytest.fixture(scope="module")
def summary() -> pd.DataFrame:
    """The committed calibrations of the library, by unit."""
    return pd.read_csv(study.OUT.parent / "calibration" / "summary.csv").set_index("slug")


def test_a_sample_of_the_full_cycles_reproduces(cops: pd.DataFrame) -> None:
    """One unit solved again at three values of ``k_ov`` gives its committed lines."""
    unit, values = "panasonic_wh_wxg12me8", (0.5, 1.0, 1.6)
    fresh = study.unit_table(unit, {k_ov: study.solve_unit(unit, k_ov) for k_ov in values})
    committed = cops[cops["slug"] == unit].reset_index(drop=True)
    assert len(fresh) == 15 and fresh.notna().all(axis=None)
    pd.testing.assert_frame_equal(fresh, committed[fresh.columns], rtol=1e-6, obj=f"{unit}: {HINT}")


def test_the_cops_of_the_default_maps_are_the_parity_results(cops: pd.DataFrame, summary: pd.DataFrame) -> None:
    """The column of ``k_ov`` = 1 is the parity result of every row of the ten catalogues."""
    assert cops["slug"].unique().tolist() == summary.index.tolist() and len(summary) == 10
    for slug, unit in cops.groupby("slug"):
        parity = pd.read_csv(study.OUT.parent / f"{slug}.csv")["cop_pred"].to_numpy(float)
        np.testing.assert_allclose(unit["1"], parity, rtol=1e-9, err_msg=f"{slug}: {HINT}")


@pytest.mark.parametrize(
    ("name", "error"),
    [
        ("MAPE", lambda model, catalogue: np.mean(np.abs(model - catalogue) / catalogue)),
        ("RMSE", lambda model, catalogue: np.sqrt(np.mean((model - catalogue) ** 2))),
    ],
)
def test_the_search_is_that_of_a_loop(name: str, error: Callable[[np.ndarray, np.ndarray], float]) -> None:
    """On a made-up unit the search takes the ``k_ov`` a loop over every value from 0.5 to 2 takes, without each row too.

    The COPs are straight lines in ``k_ov``, so those between the 16 values are known. A line of the table that the fit
    does not use, and the last values, at which a row has no result, must not enter.
    """
    rng = np.random.default_rng(3)
    at_0, fall = rng.uniform(4.0, 9.0, 8), rng.uniform(0.5, 2.0, 8)
    table = (at_0[:, None] - fall[:, None] * np.array(study.K_OV)) * np.where(np.array(study.K_OV) > 1.85, np.nan, 1.0)
    published = (at_0 - 1.2 * fall) * rng.uniform(0.9, 1.1, 8)
    cops = pd.DataFrame(table, columns=[f"{k:g}" for k in study.K_OV]).assign(slug="unit", cop_catalogue=published)
    rows = [0, 1, 2, 4, 5, 6, 7]
    found = study.error_measures(cops, {"unit": np.array(rows)}).set_index("measure").loc[name]

    def best(used: list[int]) -> float:
        """The ``k_ov`` from 0.5 to 1.8 with the smallest error of the rows ``used``."""
        return min(np.arange(500, 1801) / 1000, key=lambda k: error((at_0 - k * fall)[used], published[used]))

    def off(k_ov: float, used: list[int]) -> float:
        """The mean absolute error of the rows ``used`` at ``k_ov`` [%]."""
        return float(100.0 * np.mean(np.abs((at_0 - k_ov * fall)[used] / published[used] - 1.0)))

    left_out = [best([other for other in rows if other != row]) for row in rows]
    assert found["k_ov"] == best(rows) and len(set(left_out)) > 2
    assert found["mape_default_pct"] == pytest.approx(off(1.0, rows))
    assert found["mape_fitted_pct"] == pytest.approx(off(best(rows), rows))
    assert found["mape_left_out_pct"] == pytest.approx(
        np.mean([off(k_ov, [row]) for k_ov, row in zip(left_out, rows, strict=True)])
    )
    assert found["k_ov_left_out_sd_pct"] == pytest.approx(100.0 * np.std(left_out) / best(rows))


def test_the_table_follows_from_the_committed_cops(cops: pd.DataFrame, measures: pd.DataFrame) -> None:
    """``error_measures.csv`` is what the script computes from ``cop_by_k_ov.csv`` and the rows the library fits."""
    fresh = study.error_measures(cops, study.rows_fitted()).set_index(["measure", "slug"])
    pd.testing.assert_frame_equal(fresh, measures, rtol=1e-5, obj=HINT)


def test_the_fit_finds_what_the_full_cycle_gives(measures: pd.DataFrame, summary: pd.DataFrame) -> None:
    """The library computes the COPs from one cycle; the search with full cycles ends at the same ``k_ov`` and error.

    The widest two are WH-UQ12HE8, whose error is flat there, and WH-UQ16HE8, whose search ends at 1.4, the last of the
    16 values at which every fitted row has a result.
    """
    full = measures.loc["MAPE"].loc[summary.index]
    off = (full["k_ov"] - summary["k_ov"]).abs().sort_values()
    assert off.iloc[-1] < 0.0085 and off.iloc[:-2].max() < 0.0015
    assert set(off.index[-2:]) == {"panasonic_wh_uq12he8", "panasonic_wh_uq16he8"}
    np.testing.assert_allclose(full["mape_fitted_pct"], summary["cal_mape_pct"], rtol=0, atol=0.0075)
    np.testing.assert_allclose(full["mape_default_pct"], summary["default_mape_pct"], rtol=1e-5)


def test_the_page_describes_the_check(cops: pd.DataFrame, measures: pd.DataFrame, summary: pd.DataFrame) -> None:
    """validation/calibrated.rst: the size of the study, how far the curve from one cycle is off, and the ``k_ov``."""
    page = PAGE.read_text(encoding="utf-8")
    count, low, high = sentence(page, "with the full cycle at {} values of ``k_ov`` from {} to {}")
    assert (int(count), float(low), float(high)) == (len(study.K_OV), study.K_OV[0], study.K_OV[-1])
    off = 100.0 * np.abs(study.from_one_cycle(cops, np.array(study.K_OV)) / study.full_cycle(cops) - 1.0)
    mean, largest = sentence(
        page, "The COPs computed from the cycle at 1 differ from these by {} % on average and {} % at most."
    )
    quotes(mean, np.nanmean(off[:, [k != 1.0 for k in study.K_OV]]), "mean difference of the curve")
    quotes(largest, np.nanmax(off), "largest difference of the curve")
    within, error = sentence(
        page,
        "the ``k_ov`` of the table above within {} on every unit, and at its error within {} percentage points.",
    )
    full = measures.loc["MAPE"]
    quotes(within, (full["k_ov"] - summary["k_ov"]).abs().max(), "difference of k_ov")
    assert 0.5 * float(error) < (full["mape_fitted_pct"] - summary["cal_mape_pct"]).abs().max() < float(error)


def test_the_page_prints_the_error_measures(cops: pd.DataFrame, measures: pd.DataFrame, summary: pd.DataFrame) -> None:
    """validation/calibrated.rst: every cell of the table of the two errors, and what the text reads from it."""
    page = PAGE.read_text(encoding="utf-8")
    shown = table(page, "Fits to the COPs of the full cycle, means of the ten units")
    assert shown.pop("Error made small") == [
        "MAPE, rows fitted [%]",
        "MAPE, rows held out [%]",
        "Spread of ``k_ov`` [%]",
    ]
    means = measures.groupby(level="measure").mean()
    assert list(shown) == list(study.MEASURES)
    for name, cells in shown.items():
        row = means.loc[name]
        assert cells == [
            f"{row['mape_fitted_pct']:.2f}",
            f"{row['mape_left_out_pct']:.2f}",
            f"{row['k_ov_left_out_sd_pct']:.1f}",
        ], name
    # "cannot end above that of the default maps; with the RMSE it does on two of the ten units."
    above = {
        name: (rows["mape_fitted_pct"] > rows["mape_default_pct"]).sum() for name, rows in measures.groupby("measure")
    }
    assert above == {"MAPE": 0, "RMSE": 2} and "with the RMSE it does on two of the ten units" in flat(page)
    # The unit whose k_ov depends most on single rows, and the two means of the rows held out.
    mape = measures.loc["MAPE"]
    slug = mape["k_ov_left_out_sd_pct"].idxmax()
    spread, low, high, width = sentence(
        page,
        f"The spread is largest, {{}} %, for {summary.loc[slug, 'unit']}: from {{}} to {{}} its MAPE changes by less than "
        "{} percentage points.",
    )
    quotes(spread, mape.loc[slug, "k_ov_left_out_sd_pct"], "largest spread")
    unit = cops[cops["slug"] == slug]
    k_ov = np.linspace(float(low), float(high), 50)
    model = np.array([np.interp(k_ov, study.K_OV, cop) for cop in study.full_cycle(unit)])
    errors = 100.0 * np.abs(model / unit[["cop_catalogue"]].to_numpy() - 1.0).mean(axis=0)
    assert 0.9 * float(width) < np.ptp(errors) < float(width)
    difference = mape["mape_left_out_pct"] - summary["held_out_mape_pct"]
    first, second, third = difference.abs().sort_values(ascending=False).index[:3]
    here, above_it = sentence(
        page,
        "The errors of the rows held out, {} % here and {} % in the table above, differ mainly on this unit and on "
        f"{summary.loc[second, 'unit']}.",
    )
    quotes(here, mape["mape_left_out_pct"].mean(), "held out, full cycles")
    quotes(above_it, summary["held_out_mape_pct"].mean(), "held out, library")
    assert first == slug and difference[second] > 1.0 > 2.0 * abs(difference[third])
