import json, statistics as st, sys
import numpy as np, matplotlib.pyplot as plt, dartwork_mpl as dm
D = sys.argv[1]
dm.style.use('presentation')
d = json.load(open(f'{D}/te.json'))
sinks = sorted(set(o['sink'] for o in d))
cm = plt.get_cmap('viridis')
col = {s: cm(0.05 + 0.85 * i / (len(sinks) - 1)) for i, s in enumerate(sinks)}
fig, ax = plt.subplots(figsize=dm.figsize('24cm', '16:9'))
T = np.linspace(-9, 9, 50)
ax.plot(T, 0.82 * T - 8.589, color='0.35', ls='--', label='EnergyPlus coil correlation')
rng = np.random.default_rng(0)
for i, s in enumerate(sinks):
    xs = [o for o in d if o['sink'] == s]
    ax.scatter([o['T0'] + (i - 2.5) * 0.22 + rng.uniform(-.05, .05) for o in xs], [o['Te'] for o in xs],
               s=40, color=col[s], edgecolor='white', lw=0.6, label=f'Leaving water {s:g} °C', zorder=3)
for T0, dy in ((7, 1.6), (2, 2.0), (-7, 2.0)):
    te = [o['Te'] for o in d if o['T0'] == T0]; c = 0.82 * T0 - 8.589; m = st.mean(te)
    ax.plot([T0 - 0.8, T0 + 0.8], [m, m], color='k', lw=2.5, zorder=4)
    ax.annotate(f'A{T0:g}: {m:.1f} vs {c:.1f} °C\n(Δ {m - c:+.1f} K)', (T0, max(te)), xytext=(T0, max(te) + dy),
                ha='center', va='bottom', fontsize=dm.fs(-3), arrowprops=dict(arrowstyle='-', color='0.5', lw=0.8))
ax.set_xlabel('Outdoor air temperature (T_out) [°C]')
ax.set_ylabel('Evaporating temperature (T_e) [°C]')
ax.set_xlim(-10, 10); ax.set_ylim(-19, 7)
ax.legend(loc='lower right', fontsize=dm.fs(-4), ncol=2)
dm.simple_layout(fig)
dm.save_formats(fig, f'{D}/fig_te_vs_correlation_280_v2', formats=('png',))
print(dm.validate_figure(fig, quiet=True))
