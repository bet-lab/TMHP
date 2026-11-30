"""Tables and figures of the wet-coil study (:mod:`.wet`), from ``results/wet/points.csv``.

    uv run --project /home/habin/TMHP python validation/lg_kssjb481a_255/wet_figures.py WET_TAG OUT_DIR

Standalone (reads CSVs only), so it can run against main's ``tmhp.compressor_plots``
(the #258 style). ``WET_TAG``: the wet configuration to show (``wet_A``, ``wet_C`` ...).
Writes to ``results/wet/``: ``trend_low_by_wb.csv``, ``trend_low_by_odb.csv``,
``shr.csv``; to ``OUT_DIR``: ``parity_cooling_high.png``, ``parity_cooling_low.png``,
``low_cop_vs_wb.png`` (catalogue, dry C, ``WET_TAG`` and wet C′; cooling < 21.1 °C).
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import dartwork_mpl as dm  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from tmhp.compressor_plots import FIGURE_STYLE, plot_cop_parity  # noqa: E402

RES = Path(__file__).resolve().parent / "results" / "wet"
TAGS = ("dry_default", "dry_C", "wet_default", "wet_dryC", "wet_A", "wet_B", "wet_C", "wet_Cp")
WET_LABEL = {
    "wet_A": "Wet coil, fit A",
    "wet_B": "Wet coil, fit B",
    "wet_C": "Wet coil, fit C",
    "wet_Cp": "Wet coil, fit C′",
}


def tables(pts: pd.DataFrame) -> None:
    low = pts[pts["segment"] == "cooling_low"]
    cols = {"COP_cat": "catalogue"} | {f"{t}_cop": t for t in TAGS}
    by_wb = low.groupby("T_in_WB_C")[list(cols)].mean().rename(columns=cols)
    by_wb.insert(0, "T_in_DB_C", low.groupby("T_in_WB_C")["T_in_DB_C"].first())
    by_wb.to_csv(RES / "trend_low_by_wb.csv", float_format="%.4f")
    low.groupby("T_out_DB_C")[list(cols)].mean().rename(columns=cols).to_csv(
        RES / "trend_low_by_odb.csv", float_format="%.4f"
    )
    cool = pts[pts["mode"] == "cooling"]
    shr_cat = (cool["SHC_kW"] / cool["TC_kW"]).to_numpy()
    rows = []
    for t in ("wet_default", "wet_A", "wet_C", "wet_Cp", "wet_dryC"):
        shr = cool[f"{t}_SHR_iu"].to_numpy()
        # Net of the indoor-fan heat, as the catalogue's sensible capacity is (the fan heats the air after the coil).
        fan = cool[f"{t}_E_iu_fan_kW"].to_numpy()
        tot = cool[f"{t}_Q_iu_sensible_kW"].to_numpy() + cool[f"{t}_Q_iu_latent_kW"].to_numpy()
        shr_net = (cool[f"{t}_Q_iu_sensible_kW"].to_numpy() - fan) / (tot - fan)
        for seg in ("cooling_high", "cooling_low", "cooling"):
            m = np.ones(len(cool), bool) if seg == "cooling" else (cool["segment"] == seg).to_numpy()
            for name, s in (("coil", shr), ("net_of_fan", shr_net)):
                e = s[m] / shr_cat[m] - 1.0
                rows.append(
                    {
                        "config": t,
                        "segment": seg,
                        "shr": name,
                        "n": int(m.sum()),
                        "mape_pct": 100 * np.nanmean(np.abs(e)),
                        "bias_pct": 100 * np.nanmean(e),
                        "model_mean": np.nanmean(s[m]),
                        "catalogue_mean": shr_cat[m].mean(),
                        "dry_points": int(np.sum(cool[f"{t}_Q_iu_latent_kW"].to_numpy()[m] <= 0)),
                    }
                )
    pd.DataFrame(rows).to_csv(RES / "shr.csv", index=False, float_format="%.4f")


def figures(pts: pd.DataFrame, wet: str, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for seg in ("cooling_high", "cooling_low"):
        m = (pts["segment"] == seg).to_numpy()
        fig = plot_cop_parity(
            pts["COP_cat"].to_numpy()[m],
            pts["dry_C_cop"].to_numpy()[m],
            pts[f"{wet}_cop"].to_numpy()[m],
            mode=pts["mode"].to_numpy()[m],
            labels=("Dry coil, fit C", WET_LABEL[wet]),
        )
        written.append(out / f"parity_{seg}.png")
        fig.savefig(written[-1], dpi=200)
        plt.close(fig)

    low = pts[pts["segment"] == "cooling_low"]
    g = low.groupby("T_in_WB_C")
    with dm.style.context(FIGURE_STYLE):
        fig, ax = plt.subplots(figsize=dm.figsize("8.5cm", "6.5cm"))
        for col, label, colour, marker in (
            ("COP_cat", "Catalogue", "oc.gray8", "o"),
            ("dry_C_cop", "Dry coil, fit C", "oc.gray5", "s"),
            (f"{wet}_cop", WET_LABEL[wet], "tw.violet600", "D"),
            ("wet_Cp_cop", WET_LABEL["wet_Cp"] + " (condenser held)", "tw.emerald600", "^"),
        ):
            y = g[col].mean()
            ax.plot(y.index, y.to_numpy(), color=colour, marker=marker, ms=3.5, lw=1.0, label=label)
        ax.set_xlabel(r"Indoor wet-bulb temperature ($\mathregular{T_{in,WB}}$) [°C]")
        ax.set_ylabel("Mean coefficient of performance (COP)")
        ax.set_xlim(13, 25)
        ax.set_xticks(np.arange(13, 25.1, 2))
        ax.legend(frameon=False, loc="upper left")
        fig.tight_layout()
        written.append(out / "low_cop_vs_wb.png")
        fig.savefig(written[-1], dpi=200)
        plt.close(fig)
    return written


def main() -> None:
    wet, out = sys.argv[1], Path(sys.argv[2])
    pts = pd.read_csv(RES / "points.csv")
    tables(pts)
    for w in figures(pts, wet, out):
        print(w)


if __name__ == "__main__":
    main()
