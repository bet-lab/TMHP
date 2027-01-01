"""The choices behind the fit of ``k_ov`` (``validation/calibration/method.py``, #441).

The study solves the ten air-to-water catalogues with the full cycle at many values of ``k_ov``, repeats their fits
from other start values, and compares the errors a fit can make small (``validation/results/calibration_method/``).
Checked here:

- a sample of the full cycles and of the fits, rerun;
- the default maps' COPs against the parity results, and the library's own fits against the committed calibrations;
- both tables, recomputed from the committed COPs and fits;
- that the start values do not decide what :func:`tmhp.calibrate_compressor` returns;
- the tables and sentences ``docs/source/validation/calibrated.rst`` takes from it.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from validation.calibration import method as study

from tmhp.compressor_calibration import K_OV_TOLERANCE, START_VALUES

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
def fits() -> pd.DataFrame:
    """The committed fits, by unit and step of the start values."""
    return pd.read_csv(study.OUT / "k_ov_by_step.csv")


@pytest.fixture(scope="module")
def start() -> pd.DataFrame:
    """The committed table of the start values, by their step."""
    return pd.read_csv(study.OUT / "start_values.csv").set_index("step")


@pytest.fixture(scope="module")
def measures() -> pd.DataFrame:
    """The committed table of the error measures, by name."""
    return pd.read_csv(study.OUT / "error_measures.csv").set_index("measure")


def signed(number: float) -> str:
    """A change as the page prints it: one decimal with its sign (U+2212 minus)."""
    return f"{number:+.1f}".replace("-", "−")


def test_a_sample_of_the_full_cycles_reproduces(cops: pd.DataFrame) -> None:
    """Three rows of one unit at the three start values give the committed COPs."""
    values, rows = study.three_values(study.LIBRARY_STEP), [0, 7, 14]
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


def test_a_sample_of_the_fits_reproduces(fits: pd.DataFrame) -> None:
    """One unit fitted again from a narrow step, and from the widest, where it loses a row."""
    unit = "panasonic_wh_mxc12j9e8"
    committed = fits[fits["slug"] == unit].set_index("step")
    assert committed.loc[0.1, "rows_fitted"] == 15 and committed.loc[0.5, "rows_fitted"] == 14
    for step in (0.1, 0.5):
        fresh = study.fit_from(unit, step)
        assert fresh["k_ov"] == pytest.approx(committed.loc[step, "k_ov"], rel=1e-5), HINT
        assert fresh["rows_fitted"] == committed.loc[step, "rows_fitted"], HINT


def test_the_fits_from_the_library_step_are_the_committed_calibrations(fits: pd.DataFrame) -> None:
    """From the library's own start values every unit ends at the ``k_ov`` of ``validation/results/calibration/``."""
    summary = pd.read_csv(study.OUT.parent / "calibration" / "summary.csv").set_index("slug")
    own = fits[fits["step"] == study.LIBRARY_STEP].set_index("slug")
    assert own.index.tolist() == summary.index.tolist()
    np.testing.assert_allclose(own["k_ov"], summary["k_ov"], rtol=1e-5, err_msg=HINT)
    assert (own["rows_fitted"] == summary["fitted"]).all()


def test_both_tables_follow_from_the_committed_cops_and_fits(
    cops: pd.DataFrame, fits: pd.DataFrame, start: pd.DataFrame, measures: pd.DataFrame
) -> None:
    """``start_values.csv`` and ``error_measures.csv`` are what the script computes from the other two files."""
    for fresh, committed in ((study.start_values(cops, fits), start), (study.error_measures(cops), measures)):
        pd.testing.assert_frame_equal(fresh.set_index(committed.index.name), committed, check_dtype=False, rtol=1e-5)


def test_the_start_values_do_not_decide_the_result(fits: pd.DataFrame) -> None:
    """From every step that leaves a unit the same rows its fit ends at the same ``k_ov``, within the tolerance of the
    fit: :data:`START_VALUES`, the library's step, are one choice of many. ``k_ov`` moves only where a row drops out."""
    assert study.three_values(study.LIBRARY_STEP) == START_VALUES
    own = fits[fits["step"] == study.LIBRARY_STEP].set_index("slug")
    change = (fits["k_ov"] / fits["slug"].map(own["k_ov"]) - 1.0).abs()
    same_rows = fits["rows_fitted"] == fits["slug"].map(own["rows_fitted"])
    assert (change[same_rows] < K_OV_TOLERANCE).all() and (change[~same_rows] > K_OV_TOLERANCE).all()
    assert sorted(fits.loc[~same_rows, "step"].unique()) == [step for step in study.STEPS if step > 0.35]


def test_the_logarithm_lies_between_the_relative_errors_of_cop_and_power(measures: pd.DataFrame) -> None:
    """On every unit the squared relative COP error asks for a larger ``k_ov`` than the logarithm, and that of the
    power for a smaller one: a fit to either would depend on whether a table prints the COP or the power."""
    assert measures.loc["relative COP error, squared", "k_ov_change_min_pct"] > 0
    assert measures.loc["relative power error, squared", "k_ov_change_max_pct"] < 0


def test_the_page_prints_the_start_values(cops: pd.DataFrame, fits: pd.DataFrame, start: pd.DataFrame) -> None:
    """validation/calibrated.rst: the start values it shows, and what it says about them and about the study's size."""
    page = PAGE.read_text(encoding="utf-8")
    shown = table(page, "The fit from other start values")
    assert shown.pop("Start values") == [
        "Rows fitted",
        "Largest change of ``k_ov`` [%]",
        "Curve, mean [%]",
        "Curve, largest [%]",
    ]
    steps = [round(float(values.split(", ")[-1]) - 1.0, 6) for values in shown]
    assert list(shown) == [", ".join(f"{k:g}" for k in study.three_values(step)) for step in steps]
    assert study.LIBRARY_STEP in steps and {0.1, 0.35, 0.4, 0.5} <= set(steps)
    for step, cells in zip(steps, shown.values(), strict=True):
        row = start.loc[step]
        assert cells == [
            f"{row['rows_fitted']:.0f}",
            "--" if step == study.LIBRARY_STEP else f"{row['k_ov_change_max_pct']:.2f}",
            f"{row['difference_mean_pct']:.3f}",
            f"{row['difference_max_pct']:.2f}",
        ], step
    text = flat(page)
    assert f"solves the rows of the same ten catalogues at {len(cops.columns) - len(KEYS)} values of ``k_ov``" in text
    assert f"The fit starts from {' and '.join(', '.join(f'{k:g}' for k in START_VALUES).rsplit(', ', 1))}." in text
    low, high = sentence(page, f"at {len(study.REFERENCE)} values of ``k_ov`` from {{}} to {{}}.")
    quotes(low, study.REFERENCE[0], "lowest reference value")
    quotes(high, study.REFERENCE[-1], "highest reference value")
    widest, within = sentence(page, "for steps up to {} either side of 1 it ends within {} % of the same one.")
    kept = start[start["rows_fitted"] == start.loc[study.LIBRARY_STEP, "rows_fitted"]]
    assert float(widest) == kept.index.max() and kept.index.tolist() == [
        s for s in study.STEPS if s <= kept.index.max()
    ]
    bound = kept["k_ov_change_max_pct"].max()
    assert bound <= float(within) < bound + 0.01
    # The rows that drop out: which units lose one, from which start value on, and that it is the row of the page.
    drops = sentence(
        page,
        "From {} on the model falls short of the capacity of the A−15/W60 row of WH-MXC09J3E8, and from {} on also of "
        "that of WH-MXC12J9E8:",
    )
    own = fits[fits["step"] == study.LIBRARY_STEP].set_index("slug")["rows_fitted"]
    first = fits[fits["rows_fitted"] < fits["slug"].map(own)].groupby("slug")["step"].min()
    assert first.index.tolist() == ["panasonic_wh_mxc09j3e8", "panasonic_wh_mxc12j9e8"]
    assert [float(k) for k in drops] == [round(1.0 + step, 6) for step in first]
    for slug, step in first.items():
        (catalog,) = study.catalogues([slug])
        (row,) = (i for i, p in enumerate(catalog.points) if (p.t_source_C, p.t_sink_C) == (-15, 60))
        cop = cops[(cops["slug"] == slug) & (cops["row"] == row)].iloc[0]
        assert np.isnan(cop[study.column(1.0 + step)]) and np.isfinite(cop[study.column(1.0 + step - 0.05)]), slug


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
