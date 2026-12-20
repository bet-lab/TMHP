"""Wet indoor coil (PR #233) under the LG KSSJB481A catalogue fit (#255).

    PYTHONPATH=. nice -n 19 uv run python -m validation.lg_kssjb481a_255.wet [PART ...]

Same points, objective, stages, CV (5-fold, seed 0) and adoption rule as
:mod:`.run`; the only change is ``Setting(wet_coil=True)``: cooling requests
carry ``RH_room`` from the catalogue indoor dry and wet bulb (heating unchanged).
Writes ``results/wet/<part>.json``; the dry results in ``results/`` are not touched.

Parts:

default  default maps, wet coil
all      A: L0 kappa_ov -> L1 +lambda_f on all 246 points (no shape stages)
clean    B: L0 kappa_ov on the 168 points outside cooling < 21.1 degC (low-ambient predicted)
head     C: H0 kappa_ov + PR_cycle_min on all 246 points; plus the floor judged against wet A L0
t0floor  C': kappa_ov + T0_floor_cooling (analysis-only held condenser, as dry C'), fit only, no CV
report   points CSV (wet configurations + dry default / C for comparison), trend and SHR tables
"""

from __future__ import annotations

import json
import math
import sys
import time
import warnings
from dataclasses import asdict

import numpy as np
import pandas as pd

from . import fit as F
from .maps import IDENTITY, Params
from .run import ALL, CAT, CLEAN, HEAD_STAGES, OUT, SEG, _cols, _jsonable, metrics, stage_payload

WET = F.Setting(wet_coil=True)
OUT_WET = OUT / "wet"
PR_DEFAULT_FLOOR = 1.5


def save(part: str, payload: dict) -> None:
    OUT_WET.mkdir(parents=True, exist_ok=True)
    (OUT_WET / f"{part}.json").write_text(json.dumps(_jsonable(payload), indent=1) + "\n")


def load(part: str) -> dict:
    return json.loads((OUT_WET / f"{part}.json").read_text())


def at_floor(e: F.Evaluation, floor: float, seg: str = "cooling_low") -> int:
    pr = np.array([r.get("pr", math.nan) for r in e.rows])
    return int(np.sum(np.equal(SEG, seg) & (pr <= floor * (1 + 1e-3))))


def part_default(ev: F.Evaluator) -> None:
    e = ev(IDENTITY, WET)
    save("default", {"metrics": metrics(e), "cooling_low_at_PR_1.5": at_floor(e, PR_DEFAULT_FLOOR)})
    print(f"  wet default: {at_floor(e, PR_DEFAULT_FLOOR)} of 78 low-ambient points at PR 1.5", flush=True)


def part_all(ev: F.Evaluator) -> None:
    rec = F.run_stages(ev, ALL, stages=F.STAGES[:2], fit_after_reject=False)
    save("all", stage_payload(ev, rec, ALL))


def part_clean(ev: F.Evaluator) -> None:
    rec = F.run_stages(ev, CLEAN, stages=F.STAGES[:1], fit_after_reject=False)
    save("clean", stage_payload(ev, rec, CLEAN))


def part_head(ev: F.Evaluator) -> None:
    rec = F.run_stages(ev, ALL, stages=HEAD_STAGES[:1], fit_after_reject=False)
    payload = stage_payload(ev, rec, ALL)
    # The floor judged against kappa_ov alone (wet A L0), by the same rule: CV gain >= 10 %,
    # r_p,min's 95 % interval excludes 1.5, |rho| <= 0.95, not on its bound.
    a = load("all")
    a_l0 = next(s for s in a["stages"] if s["stage"] == "L0")
    h0 = next(r for r in rec if r.stage == "H0")
    gain = (a_l0["rmse_cv"] - h0.rmse_cv) / a_l0["rmse_cv"]
    lo, hi = h0.ident["ci"]["PR_cycle_min"]
    ok = gain >= F.MIN_CV_GAIN and not (lo <= 1.5 <= hi) and h0.ident["max_corr"] <= F.MAX_CORR
    ok &= "PR_cycle_min" not in h0.ident["at_bound"]
    payload["floor_vs_L0"] = {
        "cv_L0": a_l0["rmse_cv"],
        "cv_H0": h0.rmse_cv,
        "cv_gain": gain,
        "PR_cycle_min_ci95": [lo, hi],
        "max_corr": h0.ident["max_corr"],
        "at_bound": h0.ident["at_bound"],
        "adopted": bool(ok),
    }
    st = F.Setting(**h0.extra["setting"])
    payload["cooling_low_at_floor"] = at_floor(ev(Params(**h0.params), st), st.PR_cycle_min)
    print(f"  H0 vs wet L0: CV gain {gain:+.1%}, PR_min CI [{lo:.3f}, {hi:.3f}] -> adopted {ok}", flush=True)
    save("head", payload)


def part_t0floor(ev: F.Evaluator) -> None:
    t0 = time.time()
    names = ("kappa_ov", "T0_floor_cooling")
    fr = F.fit(ev, names, IDENTITY, ALL, setting=F.Setting(T0_floor_cooling=18.0, wet_coil=True))
    save(
        "t0floor",
        {
            "names": names,
            "params": fr.params,
            "setting": fr.setting,
            "rmse_fit": fr.rmse,
            "rmse_cv": None,
            "ident": F.identification(fr, names),
            "metrics": metrics(ev(fr.params, fr.setting)),
            "seconds": time.time() - t0,
        },
    )
    print(f"  T0 floor: {fr.params.kappa_ov:.3f} {fr.setting.T0_floor_cooling:.2f} fit {fr.rmse:.4f}", flush=True)


def configurations() -> dict[str, tuple[Params, F.Setting]]:
    dry = json.loads((OUT / "head.json").read_text())
    out = {
        "dry_default": (IDENTITY, F.BASE),
        "dry_C": (Params(**dry["chosen_params"]), F.Setting(**dry["chosen_setting"])),
        "wet_default": (IDENTITY, WET),
        "wet_dryC": (Params(**dry["chosen_params"]), F.Setting(**{**dry["chosen_setting"], "wet_coil": True})),
    }
    for part, key, stage in (("all", "wet_A", "L0"), ("clean", "wet_B", "L0"), ("head", "wet_C", "H0")):
        d = load(part)
        s = next(s for s in d["stages"] if s["stage"] == stage)
        out[key] = (Params(**s["params"]), F.Setting(**s["extra"]["setting"]))
    if (OUT_WET / "t0floor.json").exists():
        d = load("t0floor")
        out["wet_Cp"] = (Params(**d["params"]), F.Setting(**d["setting"]))
    return out


def part_report(ev: F.Evaluator) -> None:
    keep = ["table", "mode", "segment", "T_out_DB_F", "T_out_DB_C", "T_out_WB_C", "T_in_DB_C", "T_in_WB_C"]
    df = CAT[[*keep, "RH_out", "RH_in", "TC_kW", "SHC_kW", "PI_kW", "COP_cat"]].copy()
    cols, summary = {}, {}
    for tag, (p, st) in configurations().items():
        e = ev(p, st)
        cols.update(_cols(tag, e))
        for k in ("SHR_iu", "Q_iu_sensible_kW", "Q_iu_latent_kW"):
            cols[f"{tag}_{k}"] = [r.get(k, math.nan) for r in e.rows]
        cols[f"{tag}_cop_err_pct"] = (e.cop / CAT["COP_cat"].to_numpy() - 1.0) * 100.0
        summary[tag] = {"params": asdict(p), "setting": asdict(st), "metrics": metrics(e)}
    df = pd.concat([df, pd.DataFrame(cols)], axis=1)
    df.insert(0, "point", range(len(df)))
    OUT_WET.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_WET / "points.csv", index=False)
    save("summary", summary)


PARTS = {
    "default": part_default,
    "all": part_all,
    "clean": part_clean,
    "head": part_head,
    "t0floor": part_t0floor,
    "report": part_report,
}


def main() -> None:
    warnings.simplefilter("ignore")
    parts = sys.argv[1:] or list(PARTS)
    ev = F.Evaluator(CAT, WET)
    for p in parts:
        t0 = time.time()
        print(f"[{p}]", flush=True)
        PARTS[p](ev)
        print(f"[{p}] {time.time() - t0:.0f} s, {ev.evals} evaluations so far", flush=True)


if __name__ == "__main__":
    main()
