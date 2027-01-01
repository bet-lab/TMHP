"""Check the calibration fit against the full cycle, and compare its error measure with the RMSE (#441).

    PYTHONPATH=. uv run python -m validation.calibration.method [--jobs 8]

:func:`tmhp.calibrate_compressor` computes the COP of a catalogue row at any
``k_ov`` from one full cycle and takes the ``k_ov`` with the smallest mean
absolute COP error (MAPE). This study solves the rows of the ten adopted
air-to-water catalogues with the full cycle at every ``k_ov`` of :data:`K_OV`
and writes to ``validation/results/calibration_method/``:

``cop_by_k_ov.csv``
    A line per catalogue row: its COP in the catalogue, the two shares of the
    cycle at ``k_ov`` = 1 from which the fit computes other COPs
    (:class:`tmhp.compressor_calibration.PointOutcome`), and the COP of the full
    cycle in a column per ``k_ov`` (empty where the row has no result).
``error_measures.csv``
    A line per unit and error a fit can make small (:data:`MEASURES`), over the
    rows that ``validation/results/calibration/`` fits: the ``k_ov`` with the
    smallest error, searched in the COPs of the full cycle alone (linear between
    two values of :data:`K_OV`) where each of the rows has one, and the MAPE [%]
    with the default maps, with this ``k_ov`` (``fitted``) and of each row with
    the ``k_ov`` of the same search in all others (``left_out``).
    ``k_ov_left_out_sd_pct`` is the standard deviation of the latter ``k_ov``
    [%] and ``left_out_without_cop`` the number of rows whose last of the
    values :data:`K_OV` with a result lies below it: they have no COP there
    and no part in the mean.
``provenance.json``
    What produced the folder (:mod:`validation.study_provenance`).

Run ``validation.calibration.run`` first: this study reads which rows it fitted.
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
from tmhp.compressor_calibration import BoilerCatalogue, CataloguePoint, PointOutcome, cop_at
from validation.calibration.run import catalogues, read
from validation.parity.run import _build_model
from validation.parity.spec import load_all

SCRIPT = "validation/calibration/method.py"
OUT = Path(__file__).resolve().parents[1] / "results" / "calibration_method"

#: The values of ``k_ov`` solved with the full cycle: 0.5 to 2 in steps of 0.1.
K_OV = tuple(tenths / 10 for tenths in range(5, 21))

#: Errors a fit can make small: a function of the model's and the catalogue's COP, averaged over the rows.
MEASURES: dict[str, Callable[[np.ndarray, np.ndarray], np.ndarray]] = {
    "MAPE": lambda model, catalogue: np.abs(model / catalogue - 1.0),
    "RMSE": lambda model, catalogue: (model - catalogue) ** 2,
}


def solve_unit(slug: str, k_ov: float) -> list[PointOutcome]:
    """The full cycle at every row of one catalogue with ``k_ov``."""
    warnings.simplefilter("ignore")
    (catalog,) = load_all(slug)
    model = _build_model(catalog, {"compressor_scale": CompressorMapScale(k_ov=k_ov)})
    return [
        BoilerCatalogue().solve(model, CataloguePoint(p.t_source_C, p.t_sink_C, p.q_kW * 1000.0, p.target_cop()))
        for p in catalog.points
    ]


def unit_table(slug: str, solved: dict[float, list[PointOutcome]]) -> pd.DataFrame:
    """The lines of ``cop_by_k_ov.csv`` for one unit, from its full cycles at each ``k_ov``."""
    (catalog,) = load_all(slug)
    columns = {
        "slug": slug,
        "row": range(len(catalog.points)),
        "cop_catalogue": [p.target_cop() for p in catalog.points],
        "power_share": [o.power_share for o in solved[1.0]],
        "heat_share": [o.heat_share for o in solved[1.0]],
    }
    return pd.DataFrame(columns | {f"{k:g}": [o.cop for o in outcomes] for k, outcomes in solved.items()})


def full_cycle(cops: pd.DataFrame) -> np.ndarray:
    """The COPs of the full cycle in ``cop_by_k_ov.csv``: a line per catalogue row, a column per :data:`K_OV`."""
    return cops[[f"{k:g}" for k in K_OV]].to_numpy(float)


def from_one_cycle(cops: pd.DataFrame, k_ov: np.ndarray) -> np.ndarray:
    """The COPs at ``k_ov`` computed from the cycle at 1: a line per row of ``cop_by_k_ov.csv``, a column per value."""
    table = np.full((len(cops), len(k_ov)), np.nan)
    solved = cops["1"].notna().to_numpy()
    shares = cops.loc[solved, ["1", "power_share", "heat_share"]].to_numpy(float)
    at_1 = [PointOutcome(True, cop=cop, power_share=power, heat_share=heat) for cop, power, heat in shares]
    table[solved] = cop_at(at_1, 1.0, k_ov).T
    return table


def error_measures(cops: pd.DataFrame, fitted: dict[str, np.ndarray]) -> pd.DataFrame:
    """``error_measures.csv`` from ``cop_by_k_ov.csv`` and the rows fitted in each unit."""
    grid = np.arange(round(1000 * K_OV[0]), round(1000 * K_OV[-1]) + 1) / 1000
    lines = []
    for slug, rows in fitted.items():
        unit = cops[cops["slug"] == slug].iloc[rows]
        published = unit["cop_catalogue"].to_numpy(float)
        # NaN for a row next to a value at which it has no result
        model = np.array([np.interp(grid, K_OV, cop) for cop in full_cycle(unit)]).T
        error = 100.0 * np.abs(model / published - 1.0)
        for name, measure in MEASURES.items():
            cost = measure(model, published)
            best = np.nanargmin(cost.mean(axis=1))
            others = [np.nanargmin(np.delete(cost, i, axis=1).mean(axis=1)) for i in range(len(rows))]
            left_out = error[others, np.arange(len(rows))]
            lines.append(
                {
                    "slug": slug,
                    "measure": name,
                    "k_ov": grid[best],
                    "mape_default_pct": error[grid == 1.0].mean(),
                    "mape_fitted_pct": error[best].mean(),
                    "mape_left_out_pct": np.nanmean(left_out),
                    "k_ov_left_out_sd_pct": 100.0 * np.std(grid[others]) / grid[best],
                    "left_out_without_cop": np.isnan(left_out).sum(),
                }
            )
    return pd.DataFrame(lines)


def rows_fitted() -> dict[str, np.ndarray]:
    """The rows each committed calibration fits, by unit."""
    return {c.slug: np.flatnonzero(read(c.slug).points["fitted"].astype(bool)) for c in catalogues()}


def main(argv: list[str] | None = None) -> None:
    """Solve the catalogues at every ``k_ov`` of :data:`K_OV` and write the folder."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args(argv)
    slugs = [c.slug for c in catalogues()]
    tasks = [(slug, k) for slug in slugs for k in K_OV]
    with ProcessPoolExecutor(max_workers=max(1, a.jobs)) as pool:
        solved = dict(zip(tasks, pool.map(solve_unit, *zip(*tasks, strict=True)), strict=True))
    OUT.mkdir(parents=True, exist_ok=True)
    written = [OUT / "cop_by_k_ov.csv", OUT / "error_measures.csv"]
    tables = [unit_table(slug, {k: solved[slug, k] for k in K_OV}) for slug in slugs]
    pd.concat(tables).to_csv(written[0], index=False, float_format="%.10g")
    measures = error_measures(pd.read_csv(written[0]), rows_fitted())  # from the file as written
    measures.to_csv(written[1], index=False, float_format="%.6g")
    print(measures.round(3).to_string(index=False), flush=True)
    from validation import study_provenance

    study_provenance.write(
        OUT / "provenance.json",
        SCRIPT,
        written,
        {
            "model": "validation.parity.run._build_model(catalog, {'compressor_scale': CompressorMapScale(k_ov=k)})",
            "row": "tmhp.compressor_calibration.BoilerCatalogue: the published capacity at the EN 14511 water boundary",
            "catalogues": slugs,
            "k_ov": list(K_OV),
            "rows of error_measures.csv": "those fitted in validation/results/calibration/",
        },
        "Does the fit find the k_ov that the full cycle alone gives, and which error should it make small? (#441)",
        command=f"PYTHONPATH=. python -m validation.calibration.method --jobs {a.jobs}",
    )
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
