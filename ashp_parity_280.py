"""ASHP heating parity: main (5 -> 2 degC ramp, 3 K band) vs EnergyPlus switch at 5 degC (no ramp, no band)."""
import json, math, sys, warnings
from multiprocessing import Pool
sys.path.insert(0, '/home/habin/TMHP'); warnings.filterwarnings('ignore')
from validation.parity.run import _build_model, _run_point, _cycling_mean, CAPACITY_SHORT_TOL
from validation.parity.spec import load_all
from tmhp.defrost import DefrostModel
CFG = {'main': None, 'switch': dict(transition_K=0.0, frost_point_band_K=None)}
cats = [c for c in load_all() if c.model_class == 'ASHP' and c.status == 'hold']
def job(a):
    ci, pi, cfg = a
    c = cats[ci]; p = c.points[pi]
    m = _build_model(c, None if CFG[cfg] is None else {'defrost': DefrostModel(**CFG[cfg])}, mode='heating')
    r = _run_point(m, c, p)
    q = abs(float(r.get('Q_ref_iu [W]', math.nan))); fail = r.get('failure_reason', 'none')
    if fail == 'none' and q < p.q_kW * 1000 * (1 - CAPACITY_SHORT_TOL): fail = 'capacity_short'
    elif fail == 'none' and _cycling_mean(r): fail = 'cycling_mean'
    return dict(status=c.status, slug=c.slug, maker=c.manufacturer, T0=p.t_source_C, cfg=cfg, target=p.target_cop(),
                pred=float(r.get('cop_sys [-]', math.nan)), fail=fail, cap=r.get('frost_capacity_factor [-]'))
if __name__ == '__main__':
    tasks = [(ci, pi, cfg) for ci, c in enumerate(cats) for pi, p in enumerate(c.points) if p.mode == 'heating' for cfg in CFG]
    with Pool(4) as pool:
        out = pool.map(job, tasks)
    json.dump(out, open(sys.argv[1], 'w'))
    print(len(out), sum(o['fail'] == 'none' for o in out))
