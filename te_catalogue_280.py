import json, math, sys, warnings
from multiprocessing import Pool
sys.path.insert(0, '/home/habin/TMHP')
warnings.filterwarnings('ignore')
from validation.parity.run import _build_model, _run_point
from validation.parity.spec import load_all
RH = {7.0: 0.868, 2.0: 0.839, -7.0: 0.747}
cats = [c for c in load_all(include_hold=False) if c.model_class == 'ASHPB']
def job(args):
    ci, pi = args
    c = cats[ci]; p = c.points[pi]
    m = _build_model(c)
    orig = m.analyze_steady
    m.analyze_steady = lambda **kw: orig(RH_out=RH[p.t_source_C], **kw)
    try:
        r = _run_point(m, c, p)
    except Exception as e:
        return dict(slug=c.slug, err=str(e)[:80])
    return dict(slug=c.slug, maker=c.manufacturer, T0=p.t_source_C, sink=p.t_sink_C, q=p.q_kW,
                Te=r.get('T_ref_evap_sat [°C]'), fail=r.get('failure_reason'),
                cap=r.get('frost_capacity_factor [-]'), cop_t=p.target_cop())
tasks = [(ci, pi) for ci, c in enumerate(cats) for pi, p in enumerate(c.points) if p.t_source_C in RH]
with Pool(4) as pool:
    out = pool.map(job, tasks)
json.dump(out, open('te.json', 'w'), indent=0)
print(len(cats), len(out), sum(1 for o in out if o.get('Te') is not None))
