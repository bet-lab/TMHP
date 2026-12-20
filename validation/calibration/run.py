"""Calibrate the default compressor maps to each adopted air-to-water catalogue (#189).

    PYTHONPATH=. uv run python -m validation.calibration.run [--unit SLUG ...] [--jobs 4]

For every adopted ``ASHPB`` catalogue of the parity set this fits the scale
factors with :func:`tmhp.calibrate_compressor` (default stages and the
provisional adoption rule of #272) on the model the parity harness builds
(:func:`validation.parity.run._build_model`, ``compressor_scale`` its only
override), and writes to ``validation/results/calibration/``:

``<slug>.json``
    The calibration record (:meth:`tmhp.CompressorCalibration.to_dict`).
``summary.csv``
    Per unit: rows, rows fitted, adopted stage, the seven factors and their
    status, COP MAPE / bias / ln-RMSE of the default maps and of the
    calibration on the fitted rows, the cross-validated ln-RMSE of each, the
    number of candidates and cycle evaluations, and the seconds the fit took.
``figures/``
    The fixed figures of :mod:`tmhp.compressor_plots`: the pooled COP parity
    before/after, and per unit the stage scores and the ``eta_ov`` map.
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

import numpy as np
import pandas as pd

from tmhp import CompressorCalibration, calibrate_compressor
from validation.parity.run import _build_model
from validation.parity.spec import Catalog, load_all

SCRIPT = "validation/calibration/run.py"
OUT = Path(__file__).resolve().parents[1] / "results" / "calibration"
FIGURES = OUT / "figures"


def catalogues(slugs: list[str] | None = None) -> list[Catalog]:
    cats = [c for c in load_all(include_hold=False) if c.model_class == "ASHPB"]
    return [c for c in cats if not slugs or c.slug in slugs]


def table(catalog: Catalog) -> pd.DataFrame:
    """The catalogue rows as ``calibrate_compressor`` reads them (heating duty in W)."""
    return pd.DataFrame(
        [
            {"T0": p.t_source_C, "T_w_out": p.t_sink_C, "Q": p.q_kW * 1000.0, "cop": p.target_cop(), "point_id": p.id}
            for p in catalog.points
        ]
    )


def _scores(cop: np.ndarray, ref: np.ndarray) -> dict[str, float]:
    ok = np.isfinite(cop) & (cop > 0)
    rel = cop[ok] / ref[ok] - 1.0
    return {
        "mape_pct": float(np.mean(np.abs(rel)) * 100.0),
        "bias_pct": float(np.mean(rel) * 100.0),
        "ln_rmse": float(np.sqrt(np.mean(np.log(cop[ok] / ref[ok]) ** 2))),
        "solved": int(ok.sum()),
    }


def run_unit(slug: str) -> dict:
    warnings.simplefilter("ignore")
    catalog = catalogues([slug])[0]
    t0 = time.time()

    def make_model(scale):
        return _build_model(catalog, {"compressor_scale": scale})

    cal = calibrate_compressor(make_model, table(catalog))
    seconds = time.time() - t0
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{slug}.json").write_text(json.dumps(cal.to_dict(), indent=1) + "\n", encoding="utf-8")
    pts = cal.points[cal.points["fitted"]]
    ref = pts["cop"].to_numpy()
    before, after = _scores(pts["cop_default"].to_numpy(), ref), _scores(pts["cop_cal"].to_numpy(), ref)
    default_stage = cal.stages[0]
    chosen = next(s for s in reversed(cal.stages) if s.adopted)
    row = {
        "slug": slug,
        "unit": catalog.name,
        "refrigerant": catalog.refrigerant,
        "rows": len(cal.points),
        "fitted": int(cal.points["fitted"].sum()),
        "excluded": "; ".join(f"{e['row']}:{e['reason']}" for e in cal.excluded),
        "adopted_stage": cal.adopted_stage,
        **{k: v.value for k, v in cal.factors.items()},
        **{f"{k}_status": v.status for k, v in cal.factors.items()},
        **{f"default_{k}": v for k, v in before.items()},
        **{f"cal_{k}": v for k, v in after.items()},
        "default_cv_ln_rmse": default_stage.rmse_cv,
        "cal_cv_ln_rmse": chosen.rmse_cv,
        "stages": " | ".join(
            f"{s.label}:{'A' if s.adopted else '-'}:{s.reason.split(';')[0][:60]}" for s in cal.stages[1:]
        ),
        "below_isentropic_rows": int(cal.points["below_isentropic"].sum()),
        "extrapolated_rows": int(cal.points["extrapolated"].sum()),
        "candidates": cal.trace["candidates"],
        "cycle_evaluations": cal.trace["cycle_evaluations"],
        "seconds": round(seconds, 1),
    }
    return row


def figures(rows: list[dict]) -> list[Path]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from tmhp.compressor_plots import plot_cop_parity

    FIGURES.mkdir(parents=True, exist_ok=True)
    written = []
    cat, before, after = [], [], []
    for row in rows:
        cal = CompressorCalibration.from_dict(json.loads((OUT / f"{row['slug']}.json").read_text(encoding="utf-8")))
        pts = cal.points[cal.points["fitted"]]
        cat += list(pts["cop"])
        before += list(pts["cop_default"])
        after += list(pts["cop_cal"])
        for name, fig in (
            (f"{row['slug']}_stages.png", cal.plot_stages(title=row["unit"])),
            (f"{row['slug']}_eta_ov.png", cal.plot_map("eta_ov", title=row["unit"])),
        ):
            fig.savefig(FIGURES / name, dpi=150)
            plt.close(fig)
            written.append(FIGURES / name)
    fig = plot_cop_parity(cat, before, after, mode=["heating"] * len(cat), title="Air-to-water catalogues (10 units)")
    fig.savefig(FIGURES / "parity_air_to_water.png", dpi=150)
    plt.close(fig)
    written.append(FIGURES / "parity_air_to_water.png")
    return written


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--unit", nargs="*")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args(argv)
    slugs = [c.slug for c in catalogues(a.unit)]
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=max(1, min(a.jobs, 4))) as pool:
        rows = list(pool.map(run_unit, slugs))
    for r in rows:
        print(
            f"{r['slug']}: {r['adopted_stage']} k_ov={r['k_ov']:.3f} MAPE {r['default_mape_pct']:.2f} -> "
            f"{r['cal_mape_pct']:.2f} % ({r['seconds']:.0f} s)",
            flush=True,
        )
    summary = pd.DataFrame(rows)
    summary.to_csv(OUT / "summary.csv", index=False, float_format="%.6g")
    written = [OUT / f"{s}.json" for s in slugs] + [OUT / "summary.csv"] + figures(rows)
    from validation import study_provenance

    study_provenance.write(
        OUT / "provenance.json",
        SCRIPT,
        written,
        {
            "model": "validation.parity.run._build_model(catalog, {'compressor_scale': scale}): the parity construction",
            "fit": "tmhp.calibrate_compressor(make_model, table) with its defaults: table='duty', BoilerCatalogue "
            "(EN 14511 water boundary), DEFAULT_STAGES, AdoptionRule() (provisional, #272), DEFAULT_BOUNDS",
            "catalogues": slugs,
        },
        "calibrated parity of the adopted air-to-water catalogues with the library fit (#189)",
        command="PYTHONPATH=. python -m validation.calibration.run --jobs 4",
        extra={"wall_seconds": round(time.time() - t0, 1)},
    )
    print(f"wrote {OUT} in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
