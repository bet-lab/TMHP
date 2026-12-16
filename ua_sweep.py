"""COP sensitivity of ASHPB catalogue points to UA scaling (outdoor coil, water HX, both)."""
import math, sys, json, warnings
from concurrent.futures import ProcessPoolExecutor
import pandas as pd
sys.path.insert(0, "/home/habin/TMHP")
from validation.parity.spec import load_all
from validation.parity.run import _build_model, _run_point, CAPACITY_SHORT_TOL

FACTORS = [0.42, 0.6, 0.8, 1.0, 1.25, 1.71]
CASES = ["ou", "w", "both"]

def run_unit(slug):
    warnings.filterwarnings("ignore")
    cat = load_all(slug)[0]
    base = _build_model(cat)
    ua_ou, ua_w = base.UA_ou_rated, base.UA_tank_hx
    rows = []
    for case in CASES:
        for f in FACTORS:
            if f == 1.0 and case != "ou":
                continue
            ov = {}
            if case in ("ou", "both"): ov["UA_ou_rated"] = ua_ou * f
            if case in ("w", "both"): ov["UA_tank_hx"] = ua_w * f
            m = _build_model(cat, ov)
            for p in cat.points:
                try:
                    r = _run_point(m, cat, p)
                except Exception as e:
                    r = {"failure_reason": f"exc:{type(e).__name__}"}
                q = abs(float(r.get("Q_ref_tank [W]", float("nan")) or float("nan")))
                fail = r.get("failure_reason", "none")
                if fail == "none" and math.isfinite(q) and q < p.q_kW*1000*(1-CAPACITY_SHORT_TOL):
                    fail = "capacity_short"
                cop = float(r.get("cop_sys [-]", float("nan")) or float("nan"))
                rows.append(dict(slug=slug, case="base" if f == 1.0 else case, f=f, pid=p.id,
                    T0=p.t_source_C, Tw=p.t_sink_C, q=p.q_kW, cop_t=p.target_cop(),
                    cop=cop if fail == "none" else float("nan"), fail=fail,
                    Te=r.get("T_ref_evap_sat [°C]", float("nan")), Tc=r.get("T_ref_cond_sat_l [°C]", float("nan")),
                    rps=(r.get("cmp_rpm [rpm]") or float("nan"))/60, ua_ou=ua_ou, ua_w=ua_w))
    return rows

if __name__ == "__main__":
    slugs = [c.slug for c in load_all() if c.model_class == "ASHPB"]
    print(slugs, flush=True)
    with ProcessPoolExecutor(max_workers=min(len(slugs), 10)) as ex:
        out = [r for rows in ex.map(run_unit, slugs) for r in rows]
    pd.DataFrame(out).to_csv(sys.argv[1], index=False)
