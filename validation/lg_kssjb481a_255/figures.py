"""The fixed figures of #256 for the LG KSSJB481A fit (#255), from ``results/``.

    PYTHONPATH=. uv run python -m validation.lg_kssjb481a_255.figures

For each fit (``all``: compressor maps on all 246 points; ``clean``: on the 168
points outside cooling < 21.1 degC; ``head``: maps + pressure-ratio floor on all
246 points):

* ``<fit>_map.png``: eta_ov map, default (top) vs the fitted maps (bottom), with
  the fitted model's operating points;
* ``<fit>_stages.png``: COP RMSE / MAPE after each stage (fit and 5-fold CV);
* ``<fit>_parity_<segment>.png``: default vs fitted COP parity, one figure per
  segment (cooling >= 21.1 degC, cooling < 21.1 degC, heating).
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import dartwork_mpl  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from tmhp.compressor_plots import (  # noqa: E402
    OperatingPoints,
    StageScore,
    plot_calibration_stages,
    plot_compressor_map,
    plot_cop_parity,
)

from .maps import Params, scale  # noqa: E402

# Not imported from .run: that module loads the catalogue, which these figures do not need.
OUT = Path(__file__).resolve().parent / "results"
FIG = OUT / "figures"
FITS = {
    "all": "compressor maps, all 246 points",
    "clean": "compressor maps, 168 points (cooling < 21.1 °C left out)",
    "head": "compressor maps + pressure-ratio floor, all 246 points",
}
SEGMENTS = {
    "cooling_high": "Cooling, outdoor ≥ 21.1 °C",
    "cooling_low": "Cooling, outdoor < 21.1 °C",
    "heating": "Heating",
}


STAGE_LABEL = {
    "Default": "Default",
    "L0": "κ_ov",
    "L1": "+λ_f",
    "M1": "+ΔN",
    "M2": "+s_N",
    "M3": "+Δr_p, s_rp",
    "H0": "κ_ov + r_p,min",
    "H1": "+λ_f",
    "M1h": "+ΔN",
    "M2h": "+s_N",
    "M3h": "+Δr_p, s_rp",
}


def _stage_scores(d: dict) -> list[StageScore]:
    """Fit and CV scores per stage over the fitted points (``extra.mape_fit`` set by :func:`main`)."""
    idx = np.asarray(d["points"])
    out = []
    for s in d["stages"]:
        held = s["extra"].get("held_out")
        if s["stage"] == "Default":  # nothing fitted: CV = fit
            rmse_cv, mape_cv = s["rmse_fit"], s["extra"]["mape_fit"]
        elif held is not None:
            h = np.asarray(held, float)[idx]
            rmse_cv, mape_cv = float(np.sqrt(np.mean(h**2))), float(np.mean(np.abs(np.expm1(h))))
        else:
            rmse_cv = mape_cv = None
        out.append(
            StageScore(STAGE_LABEL[s["stage"]], s["rmse_fit"], s["extra"]["mape_fit"], rmse_cv, mape_cv, s["adopted"])
        )
    return out


def main() -> None:
    dartwork_mpl.style.use("report")
    FIG.mkdir(parents=True, exist_ok=True)
    pts = pd.read_csv(OUT / "points.csv")
    target = pts["COP_cat"].to_numpy()
    seg = pts["segment"].to_numpy()
    written = []
    for fit, title in FITS.items():
        d = json.loads((OUT / f"{fit}.json").read_text())
        p = Params(**d["chosen_params"])
        tag = f"{fit}_chosen"
        ops = OperatingPoints(
            pts[f"{tag}_pr"].to_numpy(), pts[f"{tag}_rps"].to_numpy(), pts[f"{tag}_T_evap_C"].to_numpy()
        )
        fig = plot_compressor_map(
            None,
            scale(p),
            points=ops,
            refrigerant="R32",
            labels=("Default maps", f"Fitted ({d['chosen_stage']})"),
            title=f"LG KSSJB481A, {title}: η_ov default (top) vs fitted {d['chosen_stage']} (bottom)",
        )
        written.append(FIG / f"{fit}_map.png")
        fig.savefig(written[-1], dpi=200)
        plt.close(fig)

        # MAPE of each stage over the fitted points, from the per-segment metrics (all scored here).
        for s in d["stages"]:
            m = d["metrics_stages"][s["stage"]]
            segs = ["total"] if len(d["points"]) == len(target) else ["heating", "cooling_high"]
            n = sum(m[g]["scored"] for g in segs)
            s["extra"]["mape_fit"] = sum(m[g]["cop_mape_pct"] * m[g]["scored"] for g in segs) / n / 100.0
        fig = plot_calibration_stages(
            _stage_scores(d), title=f"LG KSSJB481A, {title} ({len(d['points'])} points, 5-fold CV)"
        )
        written.append(FIG / f"{fit}_stages.png")
        fig.savefig(written[-1], dpi=200)
        plt.close(fig)

        for s, label in SEGMENTS.items():
            m = seg == s
            fig = plot_cop_parity(
                target[m],
                pts["default_cop"].to_numpy()[m],
                pts[f"{tag}_cop"].to_numpy()[m],
                mode=pts["mode"].to_numpy()[m],
                labels=("Default maps", f"Fitted ({d['chosen_stage']})"),
                title=f"LG KSSJB481A, {label} ({int(m.sum())} points); {title}; dashed ±10 %",
            )
            written.append(FIG / f"{fit}_parity_{s}.png")
            fig.savefig(written[-1], dpi=200)
            plt.close(fig)
    for w in written:
        print(w.relative_to(OUT.parents[2]))


if __name__ == "__main__":
    main()
