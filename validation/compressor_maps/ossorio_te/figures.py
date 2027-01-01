"""Figures of the default maps, their data and the polynomials they replace (#442).

Reads   the archive (points.csv, coefficients.json, comparison.json)
Writes  figures/<name>.png and .pdf (dartwork-mpl ``scientific`` preset, 17 cm wide):

        map_slices         the maps at 30 / 70 / 110 rev/s against the measured points
        parity             measured against map, for the maps before and the adopted ones
        other_compressors  error of the eta_ov map on eleven other compressors, before and adopted

The captions are in the archive README; the figures carry no titles of their own.

    uv run python -m validation.compressor_maps.ossorio_te.figures
"""

from __future__ import annotations

import json

import CoolProp.CoolProp as CP
import dartwork_mpl as dm
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, Normalize  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from scripts.visualization._dmpl_common import HAIRLINE, apply_style, finalize, ticks  # noqa: E402

from validation.compressor_maps.ossorio_te.compare import FORMS  # noqa: E402
from validation.compressor_maps.ossorio_te.fit import ARCHIVE, FLUID, QUANTITIES, evaluate  # noqa: E402

apply_style("scientific", svg_fonttype=None)

# ╔══════════════════════════════════════════════════════════════════╗
# ║  커스텀 계수 설정 (이곳만 수정하면 그림 전체에 반영됨)           ║
# ╚══════════════════════════════════════════════════════════════════╝

# ── 크기 ──────────────────────────────────────────────────────────
WIDTH = "17cm"  # 2단 폭
H_GRID = "15cm"  # 3x3 패널 그림 높이
H_PARITY = "11.5cm"  # 2x3 정사각 패널 그림 높이
H_ROW = "6.2cm"  # 1x2·1x3 패널 그림 높이
FORMATS = ("png", "pdf")  # PNG(확인·이슈용) + PDF(벡터)

# ── 색: figure-design-language Semantic Palette ───────────────────
C_BASELINE = "#475569"  # slate-600: 교체되는 다항식 맵
C_SECONDARY = "#2563EB"  # blue-600
C_HIGHLIGHT = "#F97316"  # orange-500: 채택한 맵 (그림당 강조색 하나)
C_BACKGROUND = "#CBD5E1"  # slate-300
C_INK = "#1F2937"  # 실측점·0선
TE_CMAP = LinearSegmentedColormap.from_list(
    "te", plt.get_cmap("cividis")(np.linspace(0.0, 0.88, 256))
)  # 증발 온도(연속, 명도 단조; 가장 밝은 끝은 흰 배경에서 안 보여 잘라 냄)
TE_NORM = Normalize(-30.0, 25.0)

# ── 표식 ──────────────────────────────────────────────────────────
S_POINT = 14  # 실측점 크기 (points^2)
LW_MAP = 1.4  # 맵 선 두께 (자료 안)
LW_OUTSIDE = 0.8  # 맵 선 두께 (자료 밖, 점선)

# ── 축 범위·눈금 ──────────────────────────────────────────────────
PR_TICKS = ticks(2, 12, 2)
PR_LIM_PTS = (1.2, 13.2)  # slices: room for the markers at PR 1.44 and 12.67
LEGEND_FS = 7.0  # 범례·값 글자 (Elsevier 7 pt 바닥; preset 기본 6 pt 대신)
Y_LIM = {"eta_v": (0.76, 1.02), "eta_ov": (0.30, 0.78), "f_loss": (0.04, 0.30)}
Y_STEP = {"eta_v": 0.05, "eta_ov": 0.10, "f_loss": 0.05}
LIMS = {"eta_v": (0.70, 1.10, 0.10), "eta_ov": (0.35, 0.75, 0.10), "f_loss": (0.05, 0.30, 0.05)}  # parity axes
T_E_LINES = (-20.0, 0.0, 20.0)  # 맵 선을 그리는 증발 온도
SUPERHEAT_K = 10.0  # 실측 과열도(약 10 K): 맵 선의 w 를 이 과열도에서 계산
# ═════════════════════════════════════════════════════════════════

FIGURES = ARCHIVE / "figures"
SYMBOL = {"eta_v": r"$\eta_v$", "eta_ov": r"$\eta_{ov}$", "f_loss": r"$f_{loss}$"}


def _archive() -> dict:
    return json.loads((ARCHIVE / "coefficients.json").read_text())


def _pr_range(te: float) -> tuple[float, float]:
    """Pressure ratios inside the data's (PR, T_e) hull at one evaporating temperature."""
    hull = _archive()["domain"]["hull_PR_Te"]
    xs = []
    for (x1, y1), (x2, y2) in zip(hull, hull[1:] + hull[:1], strict=True):
        if (y1 - te) * (y2 - te) <= 0 and y1 != y2:
            xs.append(x1 + (te - y1) * (x2 - x1) / (y2 - y1))
    return (min(xs), max(xs)) if xs else (np.nan, np.nan)


def _states(pr: np.ndarray, te_c: float, rps: float) -> pd.DataFrame:
    """The columns the maps read, for R290 at one evaporating temperature and the superheat of the tests."""
    t = te_c + 273.15
    p_e = CP.PropsSI("P", "T", t, "Q", 1, FLUID)
    rho1, h1, s1 = (CP.PropsSI(k, "P", p_e, "T", t + SUPERHEAT_K, FLUID) for k in "DHS")
    h2s = np.array([CP.PropsSI("H", "P", p_e * x, "S", s1, FLUID) for x in pr])
    columns = dict(PR=pr, N_rps=rps, p_cond_bar=p_e * pr / 1e5, w_bar=rho1 * (h2s - h1) / 1e5)
    return pd.DataFrame(columns | dict.fromkeys(QUANTITIES, 1.0))


def _te_colorbar(fig, cax) -> None:
    bar = fig.colorbar(matplotlib.cm.ScalarMappable(norm=TE_NORM, cmap=TE_CMAP), cax=cax)
    bar.set_ticks(ticks(-30, 20, 10))
    bar.set_label(r"evaporating temperature $T_e$ [°C]")


def _value_axes(ax, quantity: str) -> None:
    lo, hi = Y_LIM[quantity]
    ax.set_ylim(lo, hi)
    step = Y_STEP[quantity]
    ax.set_yticks(ticks(np.ceil(lo / step) * step, np.floor(hi / step) * step, step))


def _points(ax, x, y, te) -> None:
    ax.scatter(x, y, c=te, cmap=TE_CMAP, norm=TE_NORM, s=S_POINT, edgecolors="white", linewidths=HAIRLINE, zorder=3)


def map_slices(points: pd.DataFrame, maps: dict) -> None:
    """Each map over the pressure ratio at three speeds, with the measured points."""
    speeds = (30.0, 70.0, 110.0)
    pr = np.linspace(1.3, PR_LIM_PTS[1], 240)
    fig = plt.figure(figsize=dm.figsize(WIDTH, H_GRID))
    gs = fig.add_gridspec(3, 4, width_ratios=[1, 1, 1, 0.05], wspace=0.10, hspace=0.32)
    axes = []
    for i, quantity in enumerate(("eta_ov", "eta_v", "f_loss")):
        coefficients = np.asarray(maps[quantity]["coefficients"])
        for j, n in enumerate(speeds):
            ax = fig.add_subplot(gs[i, j])
            axes.append(ax)
            at = points[points.N_rps == n]
            _points(ax, at.PR, at[quantity], at.T_evap_C)
            if quantity == "eta_ov":
                for te in T_E_LINES:
                    y = evaluate(_states(pr, te, n), quantity, coefficients)
                    lo_pr, hi_pr = _pr_range(te)
                    inside = (pr >= lo_pr) & (pr <= hi_pr)
                    color = TE_CMAP(TE_NORM(te))
                    ax.plot(pr, np.where(inside, y, np.nan), color=color, lw=LW_MAP)
                    ax.plot(pr, np.where(inside, np.nan, y), color=color, lw=LW_OUTSIDE, ls=":")
            else:
                ax.plot(pr, evaluate(_states(pr, 0.0, n), quantity, coefficients), color=C_INK, lw=LW_MAP)
            ax.set_xlim(*PR_LIM_PTS)
            ax.set_xticks(PR_TICKS)
            _value_axes(ax, quantity)
            if j:
                ax.tick_params(labelleft=False)
            else:
                ax.set_ylabel(SYMBOL[quantity])
            ax.set_title(f"{SYMBOL[quantity]},  N = {n:g} rev/s", loc="left")
            if i == 2:
                ax.set_xlabel("pressure ratio PR")
            else:
                ax.tick_params(labelbottom=False)
    color = TE_CMAP(TE_NORM(0.0))
    marker = dict(color="none", marker="o", markerfacecolor=color, markeredgecolor="white", markersize=6)
    handles = [
        Line2D([], [], color=color, lw=LW_MAP, label=r"map at $T_e$ = −20, 0, 20 °C"),
        Line2D([], [], color=color, lw=LW_OUTSIDE, ls=":", label="map outside the data"),
        Line2D([], [], color=C_INK, lw=LW_MAP, label=r"map (no $T_e$)"),
        Line2D([], [], label="measured", **marker),
    ]
    axes[7].legend(handles=handles, loc="upper left", handlelength=1.8, fontsize=LEGEND_FS)
    _te_colorbar(fig, fig.add_subplot(gs[:, 3]))
    dm.label_axes(axes)
    finalize(fig, FIGURES / "map_slices", formats=FORMATS)
    plt.close(fig)


def parity(points: pd.DataFrame) -> None:
    """Measured against map value of the 134 points: the polynomials before (top), the adopted maps (bottom)."""
    fig = plt.figure(figsize=dm.figsize(WIDTH, H_PARITY))
    gs = fig.add_gridspec(2, 4, width_ratios=[1, 1, 1, 0.05], wspace=0.32, hspace=0.42)
    axes = []
    for i, name in enumerate(("before", "adopted")):
        for j, quantity in enumerate(("eta_ov", "eta_v", "f_loss")):
            ax = fig.add_subplot(gs[i, j])
            axes.append(ax)
            form, y = FORMS[quantity][name], points[quantity].to_numpy()
            coefficients = form.fit(points, y)
            value = form(points, coefficients)
            lo, hi, step = LIMS[quantity]
            ax.plot([lo, hi], [lo, hi], color=C_INK, lw=HAIRLINE)
            _points(ax, y, value, points.T_evap_C)
            ax.set_xlim(lo, hi)
            ax.set_ylim(lo, hi)
            ax.set_xticks(ticks(lo, hi, step))
            ax.set_yticks(ticks(lo, hi, step))
            ax.set_aspect("equal")
            rmse = 100.0 * float(np.sqrt(np.mean((value - y) ** 2)))
            ax.set_title(f"{SYMBOL[quantity]},  {len(coefficients)} constants", loc="left")
            ax.text(0.05, 0.84, f"RMSE {rmse:.1f} %p", transform=ax.transAxes, fontsize=LEGEND_FS, color=C_INK)
            if i == 1:
                ax.set_xlabel("measured")
            if j == 0:
                ax.set_ylabel(f"map {name}" if name == "before" else "adopted map")
    _te_colorbar(fig, fig.add_subplot(gs[:, 3]))
    dm.label_axes(axes)
    finalize(fig, FIGURES / "parity", formats=FORMATS)
    plt.close(fig)


def _compressor_label(key: str) -> str:
    """``model, refrigerant`` of a key of ``comparison.json`` (``source: model (details), refrigerant``)."""
    model, refrigerant = key.split(": ", 1)[1].rsplit(", ", 1)
    return f"{model.split(' (')[0].split(', ')[0].removesuffix(' ' + refrigerant)}, {refrigerant}"


def other_compressors() -> None:
    """Error of the eta_ov map on each other compressor once its level is fitted, before and adopted."""
    scores = json.loads((ARCHIVE / "comparison.json").read_text())["scores"]["eta_ov"]
    before, adopted = (scores[k]["other_compressors"] for k in ("before", "adopted"))
    names = sorted(before, key=lambda k: adopted[k])
    fig, ax = plt.subplots(figsize=dm.figsize(WIDTH, H_ROW))
    y = np.arange(len(names))
    a, b = (np.array([s[k] for k in names]) for s in (before, adopted))
    ax.hlines(y, np.minimum(a, b), np.maximum(a, b), color=C_BACKGROUND, lw=2.0, zorder=1)
    for values, color, label in ((a, C_BASELINE, "before (8 constants)"), (b, C_HIGHLIGHT, "adopted (4 constants)")):
        mark = f"{label}, mean {values.mean():.1f} %"
        ax.scatter(values, y, s=2 * S_POINT, color=color, edgecolors="white", linewidths=HAIRLINE, label=mark, zorder=3)
    ax.set_yticks(y, [_compressor_label(k) for k in names])
    ax.set_xlim(0, 15)
    ax.set_xticks(ticks(0, 15, 5))
    ax.set_xlabel(r"RMS error of $\eta_{ov}$ with the level fitted to each compressor [%]")
    ax.legend(loc="lower right", fontsize=LEGEND_FS)
    finalize(fig, FIGURES / "other_compressors", formats=FORMATS)
    plt.close(fig)


def main() -> None:
    FIGURES.mkdir(exist_ok=True)
    points = pd.read_csv(ARCHIVE / "points.csv")
    map_slices(points, _archive()["maps"])
    parity(points)
    other_compressors()


if __name__ == "__main__":
    main()
