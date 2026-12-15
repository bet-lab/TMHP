"""Draw fig_te_vs_correlation_280.png from te.json (written by te_catalogue_280.py). Usage: python fig_te_vs_correlation_280.py <dir>"""
import json, statistics as st, sys
import numpy as np, matplotlib.pyplot as plt, dartwork_mpl as dm
sys.path.insert(0, '/home/habin/TMHP')
D = sys.argv[1]
dm.style.use('presentation')
LAB = dict(fontsize=dm.fs(-2))
TICK = dm.fs(-3)
def style(ax):
    ax.tick_params(labelsize=TICK)

# ---- A: catalogue T_e vs correlation
d = json.load(open(f'{D}/te.json'))
sinks = sorted(set(o['sink'] for o in d)); cm = plt.get_cmap('viridis')
col = {s: cm(0.05 + 0.85 * i / (len(sinks) - 1)) for i, s in enumerate(sinks)}
fig, ax = plt.subplots(figsize=dm.figsize('24cm', '16:9'))
T = np.linspace(-9, 9, 50)
ax.plot(T, 0.82 * T - 8.589, color='0.35', ls='--', label='EnergyPlus coil correlation')
rng = np.random.default_rng(0)
for i, s in enumerate(sinks):
    xs = [o for o in d if o['sink'] == s]
    ax.scatter([o['T0'] + (i - 2.5) * 0.22 + rng.uniform(-.05, .05) for o in xs], [o['Te'] for o in xs],
               s=45, color=col[s], edgecolor='white', lw=0.6, label=f'TMHP, leaving water {s:g} °C', zorder=3)
for T0, dy in ((7, 1.4), (2, 1.8), (-7, 1.8)):
    te = [o['Te'] for o in d if o['T0'] == T0]; c = 0.82 * T0 - 8.589; m = st.mean(te)
    ax.plot([T0 - 0.8, T0 + 0.8], [m, m], color='k', lw=2.5, zorder=4)
    ax.annotate(f'A{T0:g}: mean {m:.2f} °C\ncorrelation {c:.2f} °C', (T0, max(te)), xytext=(T0, max(te) + dy),
                ha='center', va='bottom', fontsize=dm.fs(-4), arrowprops=dict(arrowstyle='-', color='0.5', lw=0.8))
ax.set_xlabel('Outdoor air temperature (T_out) [°C]', **LAB); ax.set_ylabel('Evaporating temperature (T_e) [°C]', **LAB)
ax.set_xlim(-10, 10); ax.set_ylim(-19, 7); ax.set_xticks(range(-10, 11, 2)); style(ax)
ax.legend(loc='lower right', fontsize=dm.fs(-4), ncol=2, markerscale=1.0)
dm.simple_layout(fig); dm.save_formats(fig, f'{D}/fig_te_vs_correlation_280', formats=('png',)); plt.close(fig)

