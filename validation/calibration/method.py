"""Test two choices of the calibration fit: the values of ``k_ov`` it starts from, and the error it makes small (#441).

    PYTHONPATH=. uv run python -m validation.calibration.method [--jobs 8]

:func:`tmhp.calibrate_compressor` solves every catalogue row at three values of
``k_ov`` (:data:`~tmhp.compressor_calibration.START_VALUES`), reads the COP at
any other value from the curve through the three, and takes the ``k_ov`` with
the smallest sum of ``ln(COP_model / COP_catalogue)**2``. This study solves the
ten adopted air-to-water catalogues with the full cycle at many values of
``k_ov`` and writes to ``validation/results/calibration_method/``:

``cop_by_k_ov.csv``
    COP of the full cycle: a line per catalogue row, a column per ``k_ov``
    (empty where the row has no result).
``start_values.csv``
    For each distance ``S`` of the three values ``1/S, 1, S``: the rows with a
    result at ``k_ov = 1`` that get no curve, and how far the curves lie from
    the full cycle at the 15 values of :data:`REFERENCE`, in % of the COP
    (mean, 99th percentile, largest).
``error_measures.csv``
    For each of :data:`MEASURES`: the mean absolute COP error [%] of the rows
    ``k_ov`` is fitted to, the same of rows left out (:data:`SPLITS` random
    five-fold splits), both as means of the ten units, and the fitted ``k_ov``
    relative to the one of the squared logarithm [%] (mean, lowest, highest).
``provenance.json``
    What produced the folder (:mod:`validation.study_provenance`).

:func:`start_values` and :func:`error_measures` compute the two tables from
``cop_by_k_ov.csv`` alone, in under a second.
"""

from __future__ import annotations

import argparse
import warnings
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from tmhp import CompressorMapScale
from tmhp.compressor_calibration import (
    K_OV_LIMITS,
    BoilerCatalogue,
    CataloguePoint,
    cop_curves,
    curve_cop,
    positive_curves,
)
from validation.calibration.run import catalogues
from validation.parity.run import _build_model

SCRIPT = "validation/calibration/method.py"
OUT = Path(__file__).resolve().parents[1] / "results" / "calibration_method"

#: Distances ``S`` tried for the start values ``1/S, 1, S``.
SPACINGS = (1.05, 1.1, 1.15, 1.2, 1.25, 1.3, 1.35, 1.4, 1.5, 1.6, 1.7, 1.8, 2.0)
#: The distance the library uses; the error measures are compared on its curves.
LIBRARY_SPACING = 1.35
#: Values of ``k_ov`` at which a curve is compared with the full cycle.
REFERENCE = tuple(round(float(k), 6) for k in np.geomspace(1 / 1.7, 1.7, 15))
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


def three_values(spacing: float) -> tuple[float, float, float]:
    """``1/S, 1, S`` as the columns of ``cop_by_k_ov.csv`` name them (six decimals)."""
    return round(1.0 / spacing, 6), 1.0, spacing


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


def curves_of(cops: pd.DataFrame, spacing: float) -> tuple[np.ndarray, np.ndarray]:
    """The curves through ``1/S, 1, S`` and which rows have one that stays positive over :data:`K_OV_LIMITS`."""
    k = three_values(spacing)
    curves = cop_curves(k, cops[[column(v) for v in k]].to_numpy(float))
    return curves, positive_curves(curves)


def start_values(cops: pd.DataFrame) -> pd.DataFrame:
    """``start_values.csv`` from ``cop_by_k_ov.csv``."""
    solved_at_1 = cops[column(1.0)].notna().to_numpy()
    reference = cops[[column(k) for k in REFERENCE]].to_numpy(float)
    rows = []
    for spacing in SPACINGS:
        curves, ok = curves_of(cops, spacing)
        curve = np.column_stack([curve_cop(curves[ok], k) for k in REFERENCE])
        difference = 100.0 * np.abs(curve / reference[ok] - 1.0)
        difference = difference[np.isfinite(difference)]
        rows.append(
            {
                "spacing": spacing,
                "rows": int(solved_at_1.sum()),
                "rows_lost": int((solved_at_1 & ~ok).sum()),
                "difference_mean_pct": difference.mean(),
                "difference_p99_pct": np.percentile(difference, 99),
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
    """``error_measures.csv`` from ``cop_by_k_ov.csv``, on the curves of :data:`LIBRARY_SPACING`."""
    curves, ok = curves_of(cops, LIBRARY_SPACING)
    grid = np.geomspace(*K_OV_LIMITS, 4001)  # 0.06 % apart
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
    table = []
    for name, fit in fits.items():
        change = 100.0 * (k_ov[name] / k_ov[logarithm] - 1.0)
        table.append(
            {
                "measure": name,
                "error_fitted_pct": np.mean([fitted for _, fitted, _ in fit]),
                "error_left_out_pct": np.mean([left_out for _, _, left_out in fit]),
                "k_ov_change_mean_pct": change.mean(),
                "k_ov_change_min_pct": change.min(),
                "k_ov_change_max_pct": change.max(),
            }
        )
    return pd.DataFrame(table)


def main(argv: list[str] | None = None) -> None:
    """Solve the catalogues at every value of ``k_ov`` needed and write the folder."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args(argv)
    values = tuple(sorted({*REFERENCE, *(k for spacing in SPACINGS for k in three_values(spacing))}))
    slugs = [c.slug for c in catalogues()]
    # one task per unit and value: the units differ in rows and in cost per row
    tasks = [(slug, (k,)) for slug in slugs for k in values]
    with ProcessPoolExecutor(max_workers=max(1, a.jobs)) as pool:
        solved = list(pool.map(solve_unit, *zip(*tasks, strict=True), chunksize=4))
    units = [solved[i * len(values) : (i + 1) * len(values)] for i in range(len(slugs))]
    cops = pd.concat(
        [pd.concat([parts[0], *(part.iloc[:, 3:] for part in parts[1:])], axis=1) for parts in units],
        ignore_index=True,
    )
    OUT.mkdir(parents=True, exist_ok=True)
    cops.to_csv(OUT / "cop_by_k_ov.csv", index=False, float_format="%.10g")
    cops = pd.read_csv(OUT / "cop_by_k_ov.csv")  # the tables follow from the file as written
    written = [OUT / "cop_by_k_ov.csv"]
    for name, table in (("start_values.csv", start_values(cops)), ("error_measures.csv", error_measures(cops))):
        table.to_csv(OUT / name, index=False, float_format="%.6g")
        written.append(OUT / name)
        print(table.round(3).to_string(index=False), flush=True)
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
        },
        "Which start values and which error measure suit the one-factor calibration? (#441)",
        command="PYTHONPATH=. python -m validation.calibration.method --jobs 8",
    )
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
