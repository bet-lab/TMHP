"""Rating-point LMTD evidence vs current-equivalent and proposed defaults, per TMHP exchanger."""
import dartwork_mpl as dm, matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from pathlib import Path
OUT = Path(__file__).parent
dm.style.use("scientific"); plt.rcParams["font.family"] = ["Noto Sans CJK KR", "DejaVu Sans"]; plt.rcParams["axes.unicode_minus"] = False
TEAL, VIOLET, INK, GREY, ORANGE = "tw.teal600", "tw.violet600", "oc.gray8", "oc.gray4", "tw.orange600"
# label, rated archive (p10,p50,p90) or None, table archive (p10,p50,p90) or None, other rated points [(lo,hi)],
# mixed-operating literature span or None, current-equivalent (lo,hi), proposed default or None
R = [
 ("실외 코일 · 증발\nASHPB, ASHP 난방", (3.55, 4.98, 6.85), None, [(4.0, 6.6)], None, (4.76, 5.26), 5.0),
 ("실외 코일 · 응축\nASHP 냉방", (4.05, 6.08, 8.48), None, [(2.48, 5.87)], None, (5.68, 6.19), 6.0),
 ("실내 코일 · 공기–공기\nASHP (냉난방 공용)", (9.55, 14.02, 18.32), None, [(6.0, 15.7)], None, (6.25, 6.25), 6.5),
 ("실내 코일 · 물–공기\nGSHP (냉난방 공용)", None, (5.95, 8.47, 12.93), [], None, (6.89, 7.94), 7.5),
 ("판형 응축기 (저탕조 순환)\nASHPB, GSHPB, WSHPB", (2.19, 3.39, 4.13), None, [(6.13, 6.89), (7.2, 7.2)], (2.0, 7.7), (4.0, 4.0), 4.0),
 ("이중관 · 응축\nGSHP 냉방", None, (5.15, 8.13, 12.45), [(3.6, 4.4)], None, (6.15, 6.15), 6.0),
 ("이중관 · 증발\nGSHP 난방, GSHPB, WSHPB", None, (3.61, 5.19, 7.61), [(5.1, 7.2)], (1.7, 11.2), (4.83, 4.91), 5.0),
 ("저탕조 코일 (펌프 없음)\n감싸기형·침수형", None, None, [], (3.2, 22.3), None, None),
]
fig, ax = plt.subplots(figsize=dm.figsize("17cm", "11.5cm"))
ticks, labels = [], []
for i, (lab, rated, table, pts, mixed, cur, dflt) in enumerate(R):
    y = -i
    if mixed: ax.plot(mixed, [y + 0.27] * 2, color=GREY, lw=1.0, ls=(0, (3, 2)))
    if rated:
        ax.plot([rated[0], rated[2]], [y] * 2, color=TEAL, lw=6, alpha=0.6, solid_capstyle="butt")
        ax.plot([rated[1]], [y], "|", color=TEAL, ms=11, mew=2)
    if table:
        ax.plot([table[0], table[2]], [y] * 2, color=VIOLET, lw=6, alpha=0.45, solid_capstyle="butt")
        ax.plot([table[1]], [y], "|", color=VIOLET, ms=11, mew=2)
    for lo, hi in pts:
        if hi > lo: ax.plot([lo, hi], [y - 0.25] * 2, color=INK, lw=1.6)
        else: ax.plot([lo], [y - 0.25], "s", color=INK, ms=4)
    if cur:
        if cur[1] > cur[0]: ax.plot(list(cur), [y] * 2, color=ORANGE, lw=2.2, zorder=6)
        ax.plot(list(cur), [y] * 2, "D", color=ORANGE, ms=5, zorder=6)
    if dflt is not None: ax.plot([dflt], [y], "o", color=INK, mfc="white", mew=1.6, ms=8, zorder=7)
    else: ax.text(22.6, y, "기본값 없음 (입력 필수)", ha="right", va="center", fontsize=dm.fs(-1.5), color=INK)
    ticks.append(y); labels.append(lab)
ax.set_yticks(ticks); ax.set_yticklabels(labels, fontsize=dm.fs(-1.5)); ax.tick_params(axis="y", length=0)
ax.set_ylim(-len(R) + 0.4, 0.75)
ax.set_xlim(0, 23); ax.set_xlabel("정격점 냉매–유체 대수평균 온도차, ΔT_lm [K]  (펌프 없는 저탕조 코일: 응축온도 − 탱크 온도)")
ax.grid(axis="x", color="oc.gray2", lw=0.6); ax.set_axisbelow(True)
h = [Line2D([], [], color=TEAL, lw=6, alpha=0.6, marker="|", ms=11, mew=2, label="아카이브 정격점 행 10–50–90 %"),
     Line2D([], [], color=VIOLET, lw=6, alpha=0.45, marker="|", ms=11, mew=2, label="아카이브 성능표 행 10–50–90 % (여러 운전점)"),
     Line2D([], [], color=INK, lw=1.6, label="문헌·제조사 정격점 값 (KTH는 UA로 환산)"),
     Line2D([], [], color=GREY, lw=1.0, ls=(0, (3, 2)), label="문헌 범위, 여러 운전점 섞임"),
     Line2D([], [], color=ORANGE, lw=2.2, marker="D", ms=5, label="현재 기본 UA의 정격점 등가값 (5–16 kW)"),
     Line2D([], [], ls="", marker="o", mfc="white", mec=INK, mew=1.6, ms=8, label="제안 기본값")]
ax.legend(handles=h, loc="upper right", fontsize=dm.fs(-1.8), frameon=True)
dm.simple_layout(fig, margin=dm.pt(4)); fig.savefig(OUT / "fig_lmtd_defaults.png", dpi=220)
