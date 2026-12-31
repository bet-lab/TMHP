"""The choices behind the fit of ``k_ov`` (``validation/calibration/method.py``, #441).

The study solves the ten air-to-water catalogues with the full cycle at 39 values of ``k_ov`` and compares, on
those COPs, how far apart the three start values of the fit lie and which error it makes small
(``validation/results/calibration_method/``). Checked here:

- a sample of the full cycles, rerun, and the default maps' COPs against the parity results;
- both tables, recomputed from the committed COPs;
- that :func:`tmhp.calibrate_compressor` uses what the study found;
- the tables and sentences ``docs/source/validation/calibrated.rst`` takes from it.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from validation.calibration import method as study

from tmhp.compressor_calibration import START_VALUES

from ._docs_figures import flat, quotes, sentence, table

HINT = "rerun `python -m validation.calibration.method`"
PAGE = Path(__file__).resolve().parents[1] / "docs/source/validation/calibrated.rst"
#: The columns of ``cop_by_k_ov.csv`` that name the catalogue row; every other one holds the COPs at a ``k_ov``.
KEYS = ["slug", "row", "cop_catalogue"]


@pytest.fixture(scope="module")
def cops() -> pd.DataFrame:
    """The committed COPs of the full cycle."""
    return pd.read_csv(study.OUT / "cop_by_k_ov.csv")


@pytest.fixture(scope="module")
def start() -> pd.DataFrame:
    """The committed table of the start values, by the distance ``S``."""
    return pd.read_csv(study.OUT / "start_values.csv").set_index("spacing")


@pytest.fixture(scope="module")
def measures() -> pd.DataFrame:
    """The committed table of the error measures, by name."""
    return pd.read_csv(study.OUT / "error_measures.csv").set_index("measure")


def signed(number: float) -> str:
    """A change as the page prints it: one decimal with its sign (U+2212 minus)."""
    return f"{number:+.1f}".replace("-", "−")


def test_a_sample_of_the_full_cycles_reproduces(cops: pd.DataFrame) -> None:
    """Three rows of one unit at the three start values give the committed COPs."""
    values, rows = study.three_values(study.LIBRARY_SPACING), [0, 7, 14]
    fresh = study.solve_unit("panasonic_wh_uq09he8", values, rows)
    committed = cops[cops["slug"] == "panasonic_wh_uq09he8"].set_index("row").loc[rows]
    for name in ("cop_catalogue", *(study.column(k) for k in values)):
        np.testing.assert_allclose(fresh[name], committed[name], rtol=1e-6, err_msg=f"{name}: {HINT}")


def test_the_cops_of_the_default_maps_are_the_parity_results(cops: pd.DataFrame) -> None:
    """The column of ``k_ov`` = 1 is the parity result of every row of the ten catalogues."""
    slugs = [c.slug for c in study.catalogues()]
    assert cops["slug"].unique().tolist() == slugs and len(slugs) == 10
    for slug in slugs:
        parity = pd.read_csv(study.OUT.parent / f"{slug}.csv")["cop_pred"].to_numpy(float)
        ours = cops.loc[cops["slug"] == slug, study.column(1.0)].to_numpy(float)
        np.testing.assert_allclose(ours, parity, rtol=1e-9, err_msg=f"{slug}: {HINT}")


def test_both_tables_follow_from_the_committed_cops(
    cops: pd.DataFrame, start: pd.DataFrame, measures: pd.DataFrame
) -> None:
    """``start_values.csv`` and ``error_measures.csv`` are what the script computes from ``cop_by_k_ov.csv``."""
    for fresh, committed in ((study.start_values(cops), start), (study.error_measures(cops), measures)):
        pd.testing.assert_frame_equal(fresh.set_index(committed.index.name), committed, check_dtype=False, rtol=1e-5)


def test_the_library_starts_from_the_widest_values_that_lose_no_row(start: pd.DataFrame) -> None:
    """:data:`START_VALUES` are 1/S, 1, S of the widest distance with a curve for every row; of the distances that
    keep every row it also has the smallest differences from the full cycle."""
    kept = start[start["rows_lost"] == 0]
    assert kept.index.max() == study.LIBRARY_SPACING
    np.testing.assert_allclose(START_VALUES, study.three_values(study.LIBRARY_SPACING), atol=1e-6)
    differences = [f"difference_{which}_pct" for which in ("mean", "p99", "max")]
    assert (kept[differences].idxmin() == study.LIBRARY_SPACING).all()


def test_the_logarithm_lies_between_the_relative_errors_of_cop_and_power(measures: pd.DataFrame) -> None:
    """On every unit the squared relative COP error asks for a larger ``k_ov`` than the logarithm, and that of the
    power for a smaller one: a fit to either would depend on whether a table prints the COP or the power."""
    assert measures.loc["relative COP error, squared", "k_ov_change_min_pct"] > 0
    assert measures.loc["relative power error, squared", "k_ov_change_max_pct"] < 0


def test_the_page_prints_the_start_values(cops: pd.DataFrame, start: pd.DataFrame) -> None:
    """validation/calibrated.rst: the distances it shows, and what it says about them and about the study's size."""
    page = PAGE.read_text(encoding="utf-8")
    shown = table(page, "Difference between the curve and the full cycle [%], by the distance of the start values")
    assert shown.pop("S") == ["Mean", "99th percentile", "Largest", "Rows without a curve"]
    assert len(shown) == 7 and f"{study.LIBRARY_SPACING:.2f}" in shown
    for distance, cells in shown.items():
        row = start.loc[float(distance)]
        assert cells == [
            f"{row['difference_mean_pct']:.3f}",
            f"{row['difference_p99_pct']:.2f}",
            f"{row['difference_max_pct']:.2f}",
            f"{row['rows_lost']:.0f}",
        ], distance
    text = flat(page)
    assert f"solves the rows of the same ten catalogues at {len(cops.columns) - len(KEYS)} values" in text
    solved = int(cops[study.column(1.0)].notna().sum())
    assert (start["rows"] == solved).all()
    low, high = sentence(page, f"full cycle at {len(study.REFERENCE)} values of ``k_ov`` from {{}} to {{}}, in %")
    quotes(low, study.REFERENCE[0], "lowest reference value")
    quotes(high, study.REFERENCE[-1], "highest reference value")
    assert f"how many of the {solved} rows the default maps solve get no curve" in text
    assert (
        f"The library uses S = {study.LIBRARY_SPACING}. Of the {len(study.SPACINGS)} distances tried it is the widest "
        "that gives every row a curve, and of those that do it has the smallest differences."
    ) in text
    # "With values far apart the model falls short of the published capacity of more rows at the largest of them."
    wide = start.loc[study.LIBRARY_SPACING :, "rows_lost"]
    assert wide.is_monotonic_increasing and wide.iloc[-1] > 0
    solved_at_1 = cops[study.column(1.0)].notna()
    assert (solved_at_1 & cops[study.column(2.0)].isna()).sum() == wide.iloc[-1]


def test_the_page_prints_the_error_measures(measures: pd.DataFrame) -> None:
    """validation/calibrated.rst: every cell of the table of measures, and what the text reads from it."""
    page = PAGE.read_text(encoding="utf-8")
    shown = table(page, "The fit with other measures of the error")
    assert shown.pop("Measure made small") == [
        "Rows fitted [%]",
        "Rows held out [%]",
        "Change of ``k_ov``, mean (range) [%]",
    ]
    assert [name[0].lower() + name[1:] if name[:2] != "CO" else name for name in shown] == measures.index.tolist()
    for (name, row), cells in zip(measures.iterrows(), shown.values(), strict=True):
        mean, low, high = (signed(row[f"k_ov_change_{which}_pct"]) for which in ("mean", "min", "max"))
        change = "--" if name == measures.index[0] else f"{mean} ({low} to {high})"
        assert cells == [f"{row['error_fitted_pct']:.2f}", f"{row['error_left_out_pct']:.2f}", change], name
    assert "at rows held out (ten random splits into five parts)" in flat(page) and study.SPLITS == 10
    # "The squared COP difference ... leaves the largest error."
    assert (measures[["error_fitted_pct", "error_left_out_pct"]].idxmax() == "COP difference, squared").all()
