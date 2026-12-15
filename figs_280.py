import json, statistics as st, sys
import numpy as np, matplotlib.pyplot as plt, dartwork_mpl as dm
sys.path.insert(0, '/home/habin/TMHP')
from tmhp.defrost import DefrostModel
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
dm.simple_layout(fig); dm.save_formats(fig, f'{D}/fig_te_vs_correlation_280_v4', formats=('png',)); plt.close(fig)

S = json.load(open(f'{D}/sweep.json'))
NAMES = {'eplus': 'EnergyPlus (switch at 5 °C, any humidity)', 'w': 'TMHP w only (5 → 2 °C ramp)', 'ws': 'TMHP w + s (frost-point band 3 K)'}
STY = {'eplus': dict(color='0.25', lw=2.2), 'w': dict(color='dc.blue6', lw=2.2, ls='--', zorder=5), 'ws': dict(color='dc.orange6', lw=2.6)}
# ---- B: step figure
fig, (a1, a2) = plt.subplots(1, 2, figsize=dm.figsize('30cm', '2:1'))
for c in ('eplus', 'w', 'ws'):
    rs = sorted([r for r in S['step'] if r['cfg'] == c and r['E']], key=lambda r: r['T0'])
    a1.plot([r['T0'] for r in rs], [r['Q'] / r['E'] for r in rs], label=NAMES[c], **STY[c])
    rs = sorted([r for r in S['rh'] if r['cfg'] == c and r['E']], key=lambda r: r['RH'])
    a2.plot([100 * r['RH'] for r in rs], [r['Q'] / r['E'] for r in rs], **STY[c])
a1.set_xlabel('Outdoor air temperature (T_out) [°C]', **LAB); a1.set_ylabel('COP (6 kW, 45 °C water)', **LAB)
a1.set_title('(a) RH 84 %', loc='left', fontsize=dm.fs(-2)); a1.invert_xaxis()
a2.set_xlabel('Outdoor relative humidity (RH) [%]', **LAB); a2.set_ylabel('COP (6 kW, 45 °C water)', **LAB)
a2.set_title('(b) T_out −5 °C', loc='left', fontsize=dm.fs(-2))
for a in (a1, a2): style(a)
a1.legend(loc='upper right', fontsize=dm.fs(-4))
dm.simple_layout(fig, margins=(0.05, 0.05, 0.16, 0.05)) if False else dm.simple_layout(fig)
dm.save_formats(fig, f'{D}/fig_frost_steps_v2', formats=('png',)); plt.close(fig)

# ---- C: output sensitivity
eplus = DefrostModel(transition_K=0.0, frost_point_band_K=None, load_weighted=False)
te280 = DefrostModel(load_weighted=False)
fig, axs = plt.subplots(1, 2, figsize=dm.figsize('30cm', '2:1'))
cols = {7.0: 'dc.red6', 2.0: 'dc.teal6', -7.0: 'dc.indigo6'}
rows = {}
for T0 in (7.0, 2.0, -7.0):
    rs = sorted([r for r in S['duty'] if r['T0'] == T0 and r['Te'] is not None], key=lambda r: r['duty'])
    q = np.array([r['duty'] / 1000 for r in rs]); te = np.array([r['Te'] for r in rs])
    axs[0].plot(q, te, color=cols[T0], lw=2.6, label=f'TMHP T_e, T_out {T0:g} °C')
    axs[0].axhline(0.82 * T0 - 8.589, color=cols[T0], ls='--', lw=1.6)
    if T0 != 7.0:
        RH = rs[0]['RH']
        axs[1].plot(q, [te280.frost_state(T0, RH, T_coil_C=t).capacity_multiplier for t in te], color=cols[T0], lw=2.6,
                    label=f'#280: coil = T_e, T_out {T0:g} °C')
        axs[1].plot(q, [r['cap'] for r in rs], color=cols[T0], lw=1.6, ls=':', label=f'main: correlation × φ, {T0:g} °C')
        axs[1].axhline(eplus.frost_state(T0, RH).capacity_multiplier, color=cols[T0], ls='--', lw=1.6)
    rows[T0] = [(round(a, 1), round(b, 2)) for a, b in zip(q, te)]
axs[0].plot([], [], color='0.4', ls='--', lw=1.6, label='EnergyPlus correlation (same colour)')
axs[1].plot([], [], color='0.4', ls='--', lw=1.6, label='EnergyPlus (load-independent)')
axs[0].set_xlabel('Heat output (Q) [kW]', **LAB); axs[0].set_ylabel('Evaporating temperature (T_e) [°C]', **LAB)
axs[1].set_xlabel('Heat output (Q) [kW]', **LAB); axs[1].set_ylabel('Frost capacity multiplier', **LAB)
axs[0].set_title('(a) Coil temperature', loc='left', fontsize=dm.fs(-2)); axs[1].set_title('(b) Frost correction', loc='left', fontsize=dm.fs(-2))
for a in axs:
    style(a); a.axvline(9.0, color='0.6', lw=1); a.legend(fontsize=dm.fs(-4), loc='lower left')
dm.simple_layout(fig)
dm.save_formats(fig, f'{D}/fig_te_vs_output_v2', formats=('png',)); plt.close(fig)
json.dump(rows, open(f'{D}/duty_rows.json', 'w'))
