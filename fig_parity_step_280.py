import json, sys, numpy as np, matplotlib.pyplot as plt, dartwork_mpl as dm
D = sys.argv[1]; dm.style.use('presentation')
A = json.load(open(f'{D}/ashp_parity.json')); H = json.load(open(f'{D}/ashp_parity_hold.json'))
fig, axs = plt.subplots(1, 2, figsize=dm.figsize('30cm', '2:1'), sharex=True, sharey=True)
TITLE = {'main': '(a) main: 5 → 2 °C ramp (no frost at 5 °C)', 'switch': '(b) Switch: frost at T_out ≤ 5 °C'}
for ax, cfg in zip(axs, ('main', 'switch')):
    ok = lambda o: o['cfg'] == cfg and o['fail'] == 'none'
    a = [o for o in A if ok(o)]
    ax.scatter([o['target'] for o in a], [o['pred'] for o in a], s=22, color='0.75', label='Daikin (adopted, no 2–5 °C rows)', zorder=2)
    h = [o for o in H if ok(o)]
    for name, sel, col, mk, sz in (('Fujitsu (hold), T_out ≤ 0 °C', lambda o: o['T0'] <= 0, 'dc.blue6', 'o', 40),
                                   ('Fujitsu (hold), T_out ≥ 8.3 °C', lambda o: o['T0'] > 5, 'dc.teal5', 'o', 40),
                                   ('Fujitsu (hold), T_out = 5 °C', lambda o: o['T0'] == 5.0, 'dc.red6', 'D', 70)):
        s = [o for o in h if sel(o)]
        ax.scatter([o['target'] for o in s], [o['pred'] for o in s], s=sz, marker=mk, color=col, edgecolor='white', lw=0.6, label=name, zorder=4)
    five = [o['pred'] / o['target'] - 1 for o in h if o['T0'] == 5.0]
    ax.text(0.97, 0.05, f'5 °C rows: mean {100 * np.mean(five):+.0f} %', transform=ax.transAxes, ha='right', fontsize=dm.fs(-3), color=plt.matplotlib.colors.to_hex('dc.red6') if False else '#c92a2a')
    lim = (1.5, 6.5); ax.plot(lim, lim, color='0.3', lw=1.2); ax.set_xlim(lim); ax.set_ylim(lim); ax.set_aspect('equal')
    ax.set_title(TITLE[cfg], loc='left', fontsize=dm.fs(-2)); ax.tick_params(labelsize=dm.fs(-3))
    ax.set_xlabel('Catalogue COP', fontsize=dm.fs(-2))
axs[0].set_ylabel('Model COP', fontsize=dm.fs(-2))
axs[0].legend(loc='upper left', fontsize=dm.fs(-5))
dm.simple_layout(fig)
dm.save_formats(fig, f'{D}/fig_parity_step', formats=('png',))
