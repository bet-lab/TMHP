"""Catalogue COP with UA = Q_design / LMTD candidates (ASHPB, ASHP) vs the current defaults."""
import sys, math, warnings, itertools
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, "/home/habin/TMHP")
import pandas as pd
from validation.parity.spec import load_all
from validation.parity.run import _build_model, _run_point, CAPACITY_SHORT_TOL
from tmhp.default_inputs import hx_duty_per_nameplate as r

def configs(cat):
    hp = cat.nominal_capacity_kW * 1000
    out = [("current", {}, {})]
    if cat.model_class == "ASHPB":
        Qo, Qw = r("outdoor_coil|fin_tube|evaporating", "heating") * hp, hp
        for lo, lw in itertools.product([4.0, 5.0, 6.6], [2.0, 4.0, 7.2]):
            out.append((f"ou{lo}|w{lw}", {"UA_ou_rated": Qo / lo, "UA_tank_hx": Qw / lw}, dict(ou=lo, w=lw)))
    else:
        b = _build_model(cat); mode = b._rating_mode(None)
        Qc = r("outdoor_coil|fin_tube|condensing", mode) * hp
        Qe = r("outdoor_coil|fin_tube|evaporating", mode) * hp
        for li in (9.0, 6.25):
            out.append((f"lit|iu{li}", {"UA_ou_rated": Qc / 4.5, "UA_ou_evap_rated": Qe / 5.0, "UA_iu_rated": hp / li}, dict(iu=li)))
    return out

def run_unit(slug):
    warnings.filterwarnings("ignore")
    cat = load_all(slug)[0]; rows = []
    key = "Q_ref_tank [W]" if cat.model_class == "ASHPB" else "Q_ref_iu [W]"
    for name, ov, meta in configs(cat):
        models = {"cooling": _build_model(cat, ov, "cooling")}
        if cat.published_inputs.get("rated_indoor_air_flow_heating_m3_s"):
            models["heating"] = _build_model(cat, ov, "heating")
        for p in cat.points:
            m = models.get(p.mode, models["cooling"])
            try: res = _run_point(m, cat, p)
            except Exception as e: res = {"failure_reason": "exc"}
            q = abs(float(res.get(key, float("nan")) or float("nan")))
            ok = res.get("failure_reason", "none") == "none" and math.isfinite(q) and q >= p.q_kW * 1000 * (1 - CAPACITY_SHORT_TOL)
            cop = float(res.get("cop_sys [-]", float("nan")) or float("nan"))
            rows.append(dict(slug=slug, cls=cat.model_class, cfg=name, pid=p.id, mode=p.mode, cop_t=p.target_cop(), cop=cop if ok else float("nan")))
    return rows

if __name__ == "__main__":
    slugs = [c.slug for c in load_all() if c.model_class in ("ASHPB", "ASHP")]
    with ProcessPoolExecutor(max_workers=len(slugs)) as ex:
        rows = [x for rs in ex.map(run_unit, slugs) for x in rs]
    d = pd.DataFrame(rows); d.to_csv(sys.argv[1], index=False)
    d["ape"] = (d.cop - d.cop_t).abs() / d.cop_t * 100; d["pe"] = (d.cop - d.cop_t) / d.cop_t * 100
    for cls, g in d.groupby("cls"):
        base_ok = g[g.cfg == "current"].set_index(["slug", "pid"]).cop.notna()
        print(f"== {cls}: units {g.slug.nunique()}, points {base_ok.size}")
        s = g.groupby("cfg").agg(n=("cop", lambda x: int(x.notna().sum())), MAPE=("ape", "mean"), bias=("pe", "mean"))
        print(s.round(2).to_string())
