"""Fit ``k_ov`` of the default compressor maps to each adopted air-to-water catalogue (#189, #441).

    PYTHONPATH=. uv run python -m validation.calibration.run [--unit SLUG ...] [--jobs 4]

For every adopted ``ASHPB`` catalogue of the parity set this runs
:func:`tmhp.calibrate_compressor` on the model the parity harness builds
(:func:`validation.parity.run._build_model`, ``compressor_scale`` its only
override), and writes to ``validation/results/calibration/``:

``<slug>.json``
    The calibration record (:meth:`tmhp.CompressorCalibration.to_dict`).
``summary.csv``
    Per unit: rows, rows fitted, the rows left out (``row:reason at k_ov``) and
    the fitted ``k_ov``. Over the fitted rows, the COP errors [%] of the default
    maps (``default``) and of the fitted ones (``cal``): mean absolute
    (``mape``), mean (``bias``) and largest (``max``); ``held_out_mape_pct`` is
    the mean absolute error of the rows, each at the ``k_ov`` of a fit to all
    others. Then how many rows ended closer to the catalogue and how many further
    off, how many values of ``k_ov`` the fit solved (``passes``), how many full
    cycles with those for the rows held out, and the seconds of both.
``figures/``
    The fixed figures of :mod:`tmhp.compressor_plots`: per unit the COP parity
    and the ``eta_ov`` map before and after the fit, and the parity of all units.
``provenance.json``
    What produced the folder (:mod:`validation.study_provenance`).

Out of scope here: the air-to-air catalogues (the adapter is #193) and the
held Fujitsu units.
"""

from __future__ import annotations

import argparse
import json
import time
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import pandas as pd

from tmhp import CompressorCalibration, calibrate_compressor
from validation.parity.run import _build_model
from validation.parity.spec import Catalog, load_all

SCRIPT = "validation/calibration/run.py"
OUT = Path(__file__).resolve().parents[1] / "results" / "calibration"
FIGURES = OUT / "figures"


def catalogues(slugs: list[str] | None = None) -> list[Catalog]:
    """The adopted air-to-water catalogues, or those of them named by ``slugs``; ``ValueError`` for an unknown name."""
    cats = [c for c in load_all(include_hold=False) if c.model_class == "ASHPB"]
    unknown = set(slugs or ()) - {c.slug for c in cats}
    if unknown:
        raise ValueError(f"no adopted air-to-water catalogue {sorted(unknown)}; known: {[c.slug for c in cats]}")
    return [c for c in cats if not slugs or c.slug in slugs]


def table(catalog: Catalog) -> pd.DataFrame:
    """The catalogue rows as ``calibrate_compressor`` reads them (heating capacity in W)."""
    return pd.DataFrame(
        [
            {"T0": p.t_source_C, "T_w_out": p.t_sink_C, "Q": p.q_kW * 1000.0, "cop": p.target_cop(), "point_id": p.id}
            for p in catalog.points
        ]
    )


def read(slug: str) -> CompressorCalibration:
    """The committed calibration of one catalogue."""
    return CompressorCalibration.from_dict(json.loads((OUT / f"{slug}.json").read_text(encoding="utf-8")))


def _left_out(row: dict[str, Any]) -> str:
    """One left-out row as ``summary.csv`` names it: ``row:reason at k_ov``."""
    return f"{row['row']}:{row['reason']} at {row['k_ov']:.3f}"


def summarise(catalog: Catalog, cal: CompressorCalibration) -> dict[str, Any]:
    """The row of ``summary.csv`` for one calibration, without the seconds it took."""
    fitted = cal.points[cal.points["fitted"].astype(bool)]
    before, after = (100.0 * fitted[f"error_{which}"] for which in ("default", "cal"))
    return {
        "slug": catalog.slug,
        "unit": catalog.name,
        "refrigerant": catalog.refrigerant,
        "rows": len(cal.points),
        "fitted": len(fitted),
        "excluded": "; ".join(_left_out(e) for e in cal.excluded),
        "k_ov": cal.k_ov,
        "default_mape_pct": before.abs().mean(),
        "cal_mape_pct": after.abs().mean(),
        "held_out_mape_pct": 100.0 * cal.mean_abs_error["held_out"],
        "default_bias_pct": before.mean(),
        "cal_bias_pct": after.mean(),
        "default_max_pct": before.abs().max(),
        "cal_max_pct": after.abs().max(),
        "rows_closer": int((after.abs() < before.abs()).sum()),
        "rows_further": int((after.abs() > before.abs()).sum()),
        "below_isentropic_rows": int(cal.points["below_isentropic"].sum()),
        "extrapolated_rows": int(cal.points["extrapolated"].sum()),
        "passes": len(cal.passes),
        "cycle_evaluations": cal.cycle_evaluations,
    }


def run_unit(slug: str) -> dict[str, Any]:
    """Fit one catalogue, write its record and return its row of ``summary.csv``."""
    warnings.simplefilter("ignore")
    (catalog,) = catalogues([slug])
    start = time.perf_counter()
    cal = calibrate_compressor(lambda scale: _build_model(catalog, {"compressor_scale": scale}), table(catalog))
    seconds = time.perf_counter() - start
    (OUT / f"{slug}.json").write_text(json.dumps(cal.to_dict(), indent=1) + "\n", encoding="utf-8")
    return {**summarise(catalog, cal), "seconds": round(seconds, 1)}


def _save(fig: Any, name: str) -> Path:
    """Write one figure into ``figures/``, close it and return its path."""
    import matplotlib.pyplot as plt

    FIGURES.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES / name, dpi=150)
    plt.close(fig)
    return FIGURES / name


def draw_unit(slug: str, title: str) -> list[Path]:
    """The COP parity and the ``eta_ov`` map of one unit, from its record; the files written."""
    import matplotlib

    matplotlib.use("Agg")
    cal = read(slug)
    return [
        _save(cal.plot_parity(title=title), f"{slug}_parity.png"),
        _save(cal.plot_map("eta_ov", title=title), f"{slug}_eta_ov.png"),
    ]


def draw_all(slugs: list[str]) -> Path:
    """The COP parity of the fitted rows of all units, from their records; the file written."""
    import matplotlib

    matplotlib.use("Agg")
    from tmhp.compressor_plots import plot_cop_parity

    points = pd.concat([read(slug).points for slug in slugs])
    rows = points[points["fitted"].astype(bool)]
    fig = plot_cop_parity(
        rows["cop"],
        rows["cop_default"],
        rows["cop_cal"],
        mode=["heating"] * len(rows),
        title=f"Air-to-water catalogues ({len(slugs)} units)",
    )
    return _save(fig, "parity_air_to_water.png")


def main(argv: list[str] | None = None) -> None:
    """Fit the catalogues and write the folder."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--unit", nargs="*")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args(argv)
    slugs = [c.slug for c in catalogues(a.unit)]
    start = time.perf_counter()
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=max(1, a.jobs)) as pool:
        rows = list(pool.map(run_unit, slugs))
        drawn = pool.map(draw_unit, slugs, [r["unit"] for r in rows])
        figures = [draw_all(slugs), *(path for paths in drawn for path in paths)]
    for r in rows:
        print(
            f"{r['slug']}: k_ov {r['k_ov']:.3f}, mean |COP error| {r['default_mape_pct']:.2f} -> "
            f"{r['cal_mape_pct']:.2f} % ({r['held_out_mape_pct']:.2f} % held out), {r['seconds']:.1f} s",
            flush=True,
        )
    pd.DataFrame(rows).to_csv(OUT / "summary.csv", index=False, float_format="%.6g")
    written = [*(OUT / f"{slug}.json" for slug in slugs), OUT / "summary.csv", *figures]
    from validation import study_provenance

    study_provenance.write(
        OUT / "provenance.json",
        SCRIPT,
        written,
        {
            "model": "validation.parity.run._build_model(catalog, {'compressor_scale': scale}): the parity construction",
            "fit": "tmhp.calibrate_compressor(make_model, table) with its defaults: k_ov alone, BoilerCatalogue "
            "(EN 14511 water boundary)",
            "catalogues": slugs,
        },
        "How far does one factor k_ov take the default maps towards each adopted air-to-water catalogue? (#189, #441)",
        command="PYTHONPATH=. python -m validation.calibration.run"
        + (f" --unit {' '.join(a.unit)}" if a.unit else "")
        + f" --jobs {a.jobs}",
        extra={"wall_seconds": round(time.perf_counter() - start, 1)},
    )
    print(f"wrote {OUT} in {time.perf_counter() - start:.0f} s")


if __name__ == "__main__":
    main()
