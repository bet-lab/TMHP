"""Test two choices of the calibration fit: the values of ``k_ov`` it starts from, and the error it makes small (#441).

    PYTHONPATH=. uv run python -m validation.calibration.method [--jobs 8]

:func:`tmhp.calibrate_compressor` solves every catalogue row at three values of
``k_ov`` (:data:`~tmhp.compressor_calibration.START_VALUES`), reads the COP at
any other value from the curve through the three, and takes the ``k_ov`` with
the smallest sum of ``ln(COP_model / COP_catalogue)**2``. This study solves the
ten adopted air-to-water catalogues with the full cycle at many values of
``k_ov``, repeats their fits from other start values, and writes to
``validation/results/calibration_method/``:

``cop_by_k_ov.csv``
    COP of the full cycle: a line per catalogue row, a column per ``k_ov``
    (empty where the row has no result).
``k_ov_by_step.csv``
    The library's whole fit from the start values ``1 - d, 1, 1 + d``: the
    ``k_ov`` it ends at and the rows it fits, a line per unit and step ``d``.
``start_values.csv``
    For each step ``d``: the rows fitted in the ten units together, the largest
    change of a unit's ``k_ov`` from that of :data:`LIBRARY_STEP` [%], and how
    far the curves through the three start values lie from the full cycle at
    the 15 values of :data:`REFERENCE`, in % of the COP (mean, largest).
``error_measures.csv``
    For each of :data:`MEASURES`: the mean absolute COP error [%] of the rows
    ``k_ov`` is fitted to, the same of rows left out (:data:`SPLITS` random
    five-fold splits), both as means of the ten units, and the fitted ``k_ov``
    relative to the one of the squared logarithm [%] (mean, lowest, highest).
``provenance.json``
    What produced the folder (:mod:`validation.study_provenance`).

:func:`start_values` and :func:`error_measures` compute the last two tables from
the first two, in about a second.
"""

from __future__ import annotations

import argparse
import warnings
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

from tmhp import CompressorMapScale, calibrate_compressor, compressor_calibration
from tmhp.compressor_calibration import (
    K_OV_LIMITS,
    BoilerCatalogue,
    CataloguePoint,
    cop_curves,
    curve_cop,
    positive_curves,
)
from validation.calibration.run import catalogues, table
from validation.parity.run import _build_model

SCRIPT = "validation/calibration/method.py"
OUT = Path(__file__).resolve().parents[1] / "results" / "calibration_method"

#: Steps ``d`` tried for the start values ``1 - d, 1, 1 + d``.
STEPS = (0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5)
#: The step the library uses; the error measures are compared on its curves.
LIBRARY_STEP = 0.3
#: Values of ``k_ov`` at which a curve is compared with the full cycle.
REFERENCE = tuple(round(float(k), 6) for k in np.geomspace(1 / 1.7, 1.7, 15))
#: Two values further out, for the chart of the calibration tutorial.
FURTHER = (1.6, 2.0)
#: Random five-fold splits behind each held-out error.
SPLITS = 10

#: What a fit can make small: a function of the model's and the catalogue's COP, summed over the rows.
MEASURES: dict[str, Callable[[np.ndarray, np.ndarray], np.ndarray]] = {
    "ln(COP ratio), squared": lambda model, catalogue: np.log(model / catalogue) ** 2,
    "relative COP error, squared": lambda model, catalogue: (model / catalogue - 1.0) ** 2,
    "relative COP error, absolute": lambda model, catalogue: np.abs(model / catalogue - 1.0),
    "COP difference, squared": lambda model, catalogue: (model - catalogue) ** 2,
    "relative power error, squared": lambda model, catalogue: (catalogue / model - 1.0) ** 2,
}


def three_values(step: float) -> tuple[float, float, float]:
    """The start values ``1 - step, 1, 1 + step``, rounded as the columns of ``cop_by_k_ov.csv`` are named."""
    return round(1.0 - step, 6), 1.0, round(1.0 + step, 6)


def column(k_ov: float) -> str:
    """The column of ``cop_by_k_ov.csv`` with the COPs at ``k_ov``."""
    return f"{k_ov:.6f}"


def solve_unit(slug: str, k_ov: tuple[float, ...], rows: list[int] | None = None) -> pd.DataFrame:
    """The full cycle at every row of one catalogue (or the given ``rows``) and every ``k_ov``: one line per row."""
    warnings.simplefilter("ignore")
    (catalog,) = catalogues([slug])
    points = [CataloguePoint(p.t_source_C, p.t_sink_C, p.q_kW * 1000.0, p.target_cop()) for p in catalog.points]
    chosen = range(len(points)) if rows is None else rows
    frame = pd.DataFrame({"slug": slug, "row": list(chosen), "cop_catalogue": [points[i].cop for i in chosen]})
    for k in k_ov:
        model = _build_model(catalog, {"compressor_scale": CompressorMapScale(k_ov=k)})
        frame[column(k)] = [BoilerCatalogue().solve(model, points[i]).cop for i in chosen]
    return frame


def fit_from(slug: str, step: float) -> dict[str, str | float | int]:
    """The line of ``k_ov_by_step.csv`` for one unit: :func:`tmhp.calibrate_compressor` started from ``step``.

    The library has no argument for the start values, so its constant is replaced for this one fit.
    """
    warnings.simplefilter("ignore")
    (catalog,) = catalogues([slug])
    with mock.patch.object(compressor_calibration, "START_VALUES", three_values(step)):
        cal = calibrate_compressor(lambda scale: _build_model(catalog, {"compressor_scale": scale}), table(catalog))
    return {"slug": slug, "step": step, "k_ov": cal.k_ov, "rows_fitted": int(cal.points["fitted"].sum())}


def curves_of(cops: pd.DataFrame, step: float) -> tuple[np.ndarray, np.ndarray]:
    """The curves through ``1 - step, 1, 1 + step`` and which rows have one, positive all over :data:`K_OV_LIMITS`."""
    k = three_values(step)
    curves = cop_curves(k, cops[[column(v) for v in k]].to_numpy(float))
    return curves, positive_curves(curves)


def start_values(cops: pd.DataFrame, fits: pd.DataFrame) -> pd.DataFrame:
    """``start_values.csv`` from ``cop_by_k_ov.csv`` and ``k_ov_by_step.csv``."""
    reference = cops[[column(k) for k in REFERENCE]].to_numpy(float)
    k_ov = fits.pivot(index="slug", columns="step", values="k_ov")
    rows = []
    for step in STEPS:
        curves, ok = curves_of(cops, step)
        curve = np.column_stack([curve_cop(curves[ok], k) for k in REFERENCE])
        difference = 100.0 * np.abs(curve / reference[ok] - 1.0)
        difference = difference[np.isfinite(difference)]
        rows.append(
            {
                "step": step,
                "rows_fitted": int(fits.loc[fits["step"] == step, "rows_fitted"].sum()),
                "k_ov_change_max_pct": 100.0 * (k_ov[step] / k_ov[LIBRARY_STEP] - 1.0).abs().max(),
                "difference_mean_pct": difference.mean(),
                "difference_max_pct": difference.max(),
            }
        )
    return pd.DataFrame(rows)


def _fit(cost: np.ndarray, error: np.ndarray) -> tuple[int, float, float]:
    """The best ``k_ov`` of one unit and its errors; ``cost`` and ``error`` have a line per ``k_ov``, a column per row.

    Returns the line with the smallest summed cost, the mean error there, and
    the mean error of rows left out of the fit over :data:`SPLITS` random
    five-fold splits.
    """
    n = cost.shape[1]
    best = int(np.argmin(cost.sum(axis=1)))
    left_out = []
    for seed in range(SPLITS):
        order = np.random.default_rng(seed).permutation(n)
        for test in (order[fold::5] for fold in range(5)):
            rest = np.delete(np.arange(n), test)
            left_out.extend(error[int(np.argmin(cost[:, rest].sum(axis=1))), test])
    return best, float(error[best].mean()), float(np.mean(left_out))


def error_measures(cops: pd.DataFrame) -> pd.DataFrame:
    """``error_measures.csv`` from ``cop_by_k_ov.csv``, on the curves of :data:`LIBRARY_STEP`."""
    curves, ok = curves_of(cops, LIBRARY_STEP)
    grid = np.geomspace(*K_OV_LIMITS, 20001)  # 0.01 % apart, for the one decimal the page prints
    units = []
    for slug in cops["slug"].unique():
        rows = np.flatnonzero(ok & (cops["slug"] == slug).to_numpy())
        model = np.array([curve_cop(curves[rows], k) for k in grid])
        units.append((model, cops["cop_catalogue"].to_numpy(float)[rows]))
    fits = {
        name: [_fit(measure(model, published), 100.0 * np.abs(model / published - 1.0)) for model, published in units]
        for name, measure in MEASURES.items()
    }
    k_ov = {name: grid[[best for best, _, _ in fit]] for name, fit in fits.items()}
    logarithm = next(iter(MEASURES))
    lines = []
    for name, fit in fits.items():
        change = 100.0 * (k_ov[name] / k_ov[logarithm] - 1.0)
        lines.append(
            {
                "measure": name,
                "error_fitted_pct": np.mean([fitted for _, fitted, _ in fit]),
                "error_left_out_pct": np.mean([left_out for _, _, left_out in fit]),
                "k_ov_change_mean_pct": change.mean(),
                "k_ov_change_min_pct": change.min(),
                "k_ov_change_max_pct": change.max(),
            }
        )
    return pd.DataFrame(lines)


def main(argv: list[str] | None = None) -> None:
    """Solve the catalogues at every value of ``k_ov`` needed, fit them from every step, and write the folder."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args(argv)
    values = tuple(sorted({*REFERENCE, *FURTHER, *(k for step in STEPS for k in three_values(step))}))
    slugs = [c.slug for c in catalogues()]
    # one task per unit and value: the units differ in rows and in cost per row
    tasks = [(slug, (k,)) for slug in slugs for k in values]
    with ProcessPoolExecutor(max_workers=max(1, a.jobs)) as pool:
        solved = list(pool.map(solve_unit, *zip(*tasks, strict=True), chunksize=4))
        fitted = list(pool.map(fit_from, *zip(*((slug, step) for slug in slugs for step in STEPS), strict=True)))
    units = [solved[i * len(values) : (i + 1) * len(values)] for i in range(len(slugs))]
    cops = pd.concat(
        [pd.concat([parts[0], *(part.iloc[:, 3:] for part in parts[1:])], axis=1) for parts in units],
        ignore_index=True,
    )
    OUT.mkdir(parents=True, exist_ok=True)
    written = [OUT / "cop_by_k_ov.csv", OUT / "k_ov_by_step.csv"]
    for path, solved_table in zip(written, (cops, pd.DataFrame(fitted)), strict=True):
        solved_table.to_csv(path, index=False, float_format="%.10g")
    cops, fits = (pd.read_csv(path) for path in written)  # the two tables follow from the files as written
    for name, result in (("start_values.csv", start_values(cops, fits)), ("error_measures.csv", error_measures(cops))):
        result.to_csv(OUT / name, index=False, float_format="%.6g")
        written.append(OUT / name)
        print(result.round(3).to_string(index=False), flush=True)
    from validation import study_provenance

    study_provenance.write(
        OUT / "provenance.json",
        SCRIPT,
        written,
        {
            "model": "validation.parity.run._build_model(catalog, {'compressor_scale': CompressorMapScale(k_ov=k)})",
            "row": "tmhp.compressor_calibration.BoilerCatalogue: the published capacity at the EN 14511 water boundary",
            "catalogues": slugs,
            "k_ov": list(values),
            "fits": "tmhp.calibrate_compressor with START_VALUES = 1 - step, 1, 1 + step",
            "steps": list(STEPS),
        },
        "Which start values and which error measure suit the one-factor calibration? (#441)",
        command="PYTHONPATH=. python -m validation.calibration.method --jobs 8",
    )
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
