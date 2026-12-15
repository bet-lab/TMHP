"""Sweeps for the step and output-sensitivity figures (main, panasonic_wh_mxc09j3e8, 45 degC leaving water)."""
import json, math, sys, warnings
from multiprocessing import Pool
import numpy as np
sys.path.insert(0, '/home/habin/TMHP')
warnings.filterwarnings('ignore')
from validation.parity.run import _build_model
from validation.parity.spec import load_all
from tmhp.defrost import DefrostModel
from tmhp.standard_conditions import en14511_condenser_water
OUT = sys.argv[1]
CAT = [c for c in load_all() if c.slug == 'panasonic_wh_mxc09j3e8'][0]
CFG = {
    'eplus': dict(transition_K=0.0, frost_point_band_K=None, load_weighted=False),
    'w': dict(transition_K=3.0, frost_point_band_K=None, load_weighted=False),
    'ws': dict(transition_K=3.0, frost_point_band_K=3.0, load_weighted=False),
    'main': None,
}
def solve(cfg, T0, RH, duty, sink=45.0):
    m = _build_model(CAT) if CFG[cfg] is None else _build_model(CAT, {'defrost': DefrostModel(**CFG[cfg])})
    T_in, mw = en14511_condenser_water(sink, duty)
    r = m.analyze_steady(T_tank_w=T_in, T0=T0, Q_ref_tank=duty, m_dot_w=mw, RH_out=RH, return_dict=True)
    E = r.get('E_tot [W]')
    return dict(cfg=cfg, T0=T0, RH=RH, duty=duty, Te=r.get('T_ref_evap_sat [°C]'), E=E,
                Q=r.get('Q_ref_tank [W]'), fail=r.get('failure_reason'), clamp=r.get('capacity_clamped'),
                cap=r.get('frost_capacity_factor [-]'), pw=r.get('frost_power_factor [-]'))
def job(a):
    try:
        return solve(*a)
    except Exception as e:
        return dict(zip(('cfg','T0','RH','duty'), a), err=repr(e)[:120])
RH_EN = {7.0: 0.868, 2.0: 0.839, -7.0: 0.747}
tasks = [('step', (c, float(T), 0.84, 6000.0)) for c in ('eplus','w','ws') for T in np.round(np.arange(8, -10.01, -0.25), 2)]
tasks += [('rh', (c, -5.0, float(rh), 6000.0)) for c in ('eplus','w','ws') for rh in np.round(np.arange(0.20, 0.96, 0.05), 2)]
tasks += [('duty', ('main', T, RH_EN[T], float(q))) for T in (7.0, 2.0, -7.0) for q in np.arange(500, 14001, 500)]
if __name__ == '__main__':
    with Pool(4) as p:
        res = p.map(job, [a for _, a in tasks])
    out = {}
    for (k, _), r in zip(tasks, res):
        out.setdefault(k, []).append(r)
    json.dump(out, open(OUT, 'w'), indent=0)
    print({k: (len(v), sum('err' in r for r in v)) for k, v in out.items()})
