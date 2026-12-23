"""LG KSSJB481A catalogue compressor-map fit (#255, steps 1-2): run the experiments.

    PYTHONPATH=. nice -n 19 uv run python -m validation.lg_kssjb481a_255.run [PART ...]

Parts (each writes ``results/<part>.json``; ``report`` assembles the rest):

baseline  default maps, the manuscript benchmark's setup (reproduces #255's table)
all       staged sequence (L0 kappa_ov -> L1 +lambda_f -> M1 +dN -> M2 +sN -> M3 +dl,sl) on all 246 points
clean     the same on the 168 points outside cooling < 21.1 degC; the 78 low-ambient points are predicted
head      the staged sequence with a pressure-ratio floor PR_cycle_min (library input) freed in every
          stage, on all 246 points; plus kappa_ov with an outdoor-temperature floor for cooling
          (analysis-only emulation of a held condenser)
disp      displacement: V and lambda_v enter only as a product (checked); profile of the fit over V
fan       sensitivity: indoor fan pressure rise such that the rated indoor fan draws the published 400 W motor
report    points CSV, metrics JSON, provenance

At most ``fit.JOBS`` (4) worker processes.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
import time
import warnings
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from . import fit as F
from .maps import IDENTITY, Params, efficiencies
from .unit import build_model, catalogue_csv, load_catalogue

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
CAT = load_catalogue()
MAX = load_catalogue("maximum")
SEG = CAT["segment"].to_numpy()
ALL = np.arange(len(CAT))
CLEAN = np.flatnonzero(SEG != "cooling_low")
SEGMENTS = ("cooling_high", "cooling_low", "cooling", "heating", "total")

#: The head-pressure stages: every map stage with the pressure-ratio floor freed alongside.
HEAD_STAGES = (
    ("H0", ("kappa_ov", "PR_cycle_min")),
    ("M1h", ("kappa_ov", "dN", "PR_cycle_min")),
    ("M2h", ("kappa_ov", "dN", "sN", "PR_cycle_min")),
    ("M3h", ("kappa_ov", "dN", "sN", "dl", "sl", "PR_cycle_min")),
)


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if not math.isfinite(float(o)) else float(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.ndarray):
        return _jsonable(o.tolist())
    if isinstance(o, (Params, F.Setting)):
        return asdict(o)
    return o


def save(part: str, payload: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{part}.json").write_text(json.dumps(_jsonable(payload), indent=1) + "\n")


def load(part: str) -> dict:
    return json.loads((OUT / f"{part}.json").read_text())


def mask(seg: str) -> np.ndarray:
    if seg == "total":
        return np.ones(len(CAT), bool)
    if seg == "cooling":
        return SEG != "heating"
    return SEG == seg  # noqa: SIM300 - elementwise over the array


def metrics(ev: F.Evaluation, held: np.ndarray | None = None) -> dict:
    """Per segment: COP MAPE / bias / RMSE(ln), PI MAPE / bias, scored count, CV RMSE (held-out)."""
    target = CAT["COP_cat"].to_numpy()
    pi_cat = CAT["PI_kW"].to_numpy()
    pi = np.array([r.get("pi_kW", math.nan) for r in ev.rows])
    fails = np.array([r.get("failure_reason", "none") for r in ev.rows])
    out = {}
    for s in SEGMENTS:
        m = mask(s)
        k = m & ev.ok
        rc = ev.cop[k] / target[k] - 1.0
        rp = pi[k] / pi_cat[k] - 1.0
        d = {
            "n": int(m.sum()),
            "scored": int(k.sum()),
            "not_scored": {
                str(a): int(b) for a, b in zip(*np.unique(fails[m & ~ev.ok], return_counts=True), strict=True)
            },
            "cop_mape_pct": float(np.mean(np.abs(rc)) * 100),
            "cop_bias_pct": float(np.mean(rc) * 100),
            "cop_rmse_ln_pct": float(np.sqrt(np.mean(np.log1p(rc) ** 2)) * 100),
            "cop_ape_max_pct": float(np.max(np.abs(rc)) * 100),
            "pi_mape_pct": float(np.mean(np.abs(rp)) * 100),
            "pi_bias_pct": float(np.mean(rp) * 100),
        }
        if held is not None:
            h = held[m]
            h = h[np.isfinite(h)]
            d["cv_rmse_ln_pct"] = float(np.sqrt(np.mean(h**2)) * 100) if h.size else None
            d["cv_n"] = int(h.size)
        out[s] = d
    return out


def max_table(params: Params, setting: F.Setting) -> dict:
    """Model ceiling (max_capacity) against the catalogue maximum tables (capacity check, not fitted)."""
    hp = build_model(efficiencies(params), **setting.ctor())
    out = {}
    ratios = []
    for _, r in MAX.iterrows():
        if r["mode"] != "cooling":
            kw = {"RH_out": r["RH_out"]}
        elif setting.wet_coil:  # the same coil hypothesis as the rated points (unit.run_point)
            kw = {"RH_room": float(r["RH_in"])}
        else:
            kw = {}
        try:
            q = hp.max_capacity(T0=r["T_out_DB_C"], T_a_room=r["T_in_DB_C"], mode=r["mode"], **kw)
            ratios.append((r["mode"], float(q.get("Q_max [W]", math.nan)) / 1000.0 / r["TC_kW"]))
        except Exception:  # noqa: BLE001
            ratios.append((r["mode"], math.nan))
    for mode in ("cooling", "heating"):
        v = np.array([x for m, x in ratios if m == mode])
        out[mode] = {
            "Qmax_over_catalogue_max_mean": float(np.nanmean(v)),
            "min": float(np.nanmin(v)),
            "max": float(np.nanmax(v)),
        }
    out["rps_rated"] = hp.rps_rated
    out["rps_max"] = hp.rps_max
    out["V_cmp_ref_cm3"] = hp.V_cmp_ref * 1e6
    return out


def stage_payload(ev: F.Evaluator, records, idx) -> dict:
    chosen = next(r for r in reversed(records) if r.adopted)
    st = F.Setting(**chosen.extra.get("setting", asdict(ev.setting)))
    e = ev(Params(**chosen.params), st)
    held = chosen.extra.get("held_out")
    return {
        "points": idx,
        "stages": [r.as_dict() for r in records],
        "chosen_stage": chosen.stage,
        "chosen_params": chosen.params,
        "chosen_setting": asdict(st),
        "metrics_chosen": metrics(e, None if held is None else np.array(held, float)),
        "metrics_stages": {
            r.stage: metrics(ev(Params(**r.params), F.Setting(**r.extra.get("setting", asdict(ev.setting)))))
            for r in records
        },
        "max_table_chosen": max_table(Params(**chosen.params), st),
    }


# --------------------------------------------------------------------------- parts
def part_baseline(ev: F.Evaluator) -> None:
    e = ev(IDENTITY)
    save(
        "baseline",
        {
            "metrics": metrics(e),
            "max_table": max_table(IDENTITY, F.BASE),
            "tmhp_V_cmp_ref_cm3": build_model().V_cmp_ref * 1e6,
        },
    )


def part_all(ev: F.Evaluator) -> None:
    rec = F.run_stages(ev, ALL)
    save("all", stage_payload(ev, rec, ALL))


def part_clean(ev: F.Evaluator) -> None:
    rec = F.run_stages(ev, CLEAN)
    save("clean", stage_payload(ev, rec, CLEAN))


#: First run of the head stages (2026-11-26, from its log; the process was stopped before it saved).
#: H1 is not rerun: lambda_f was rejected there as in ``all`` and ``clean``.
HEAD_FIRST_RUN = {
    "H0": {
        "names": ["kappa_ov", "PR_cycle_min"],
        "rmse_fit": 0.0706,
        "rmse_cv": 0.0709,
        "kappa_ov": 1.3542,
        "PR_cycle_min": 1.7959,
        "adopted": True,
    },
    "H1": {
        "names": ["kappa_ov", "lambda_f", "PR_cycle_min"],
        "rmse_fit": 0.0706,
        "rmse_cv": 0.0710,
        "cv_gain": -0.0020,
        "kappa_ov": 1.3509,
        "lambda_f": 1.0593,
        "PR_cycle_min": 1.7976,
        "adopted": False,
        "reason": "CV gain -0.2 % < 10 %; lambda_f fixed at 1",
    },
    "note": "M1h-M3h of the first run kept lambda_f free by mistake and were not cross-validated; "
    "record-only fits: M1h 0.0646, M2h 0.0595, M3h 0.0522 (ln COP RMSE).",
}


def part_head(ev: F.Evaluator) -> None:
    """Maps + pressure-ratio floor on all points: H0 (kappa_ov, PR_cycle_min) -> M1h +dN -> M2h +sN -> M3h +dl,sl.

    lambda_f stays 1 (H1 rejected in the first run, see HEAD_FIRST_RUN); no record-only fits after a rejection."""
    rec = F.run_stages(ev, ALL, stages=HEAD_STAGES, fit_after_reject=False)
    payload = stage_payload(ev, rec, ALL)
    payload["first_run"] = HEAD_FIRST_RUN
    # Alternative emulation: the condenser held at its state for T0 = floor (cooling only). Fit only (no CV).
    t0 = time.time()
    names = ("kappa_ov", "T0_floor_cooling")
    fr = F.fit(ev, names, IDENTITY, ALL, setting=F.Setting(T0_floor_cooling=18.0))
    payload["t0_floor"] = {
        "names": names,
        "params": fr.params,
        "setting": fr.setting,
        "rmse_fit": fr.rmse,
        "rmse_cv": None,
        "ident": F.identification(fr, names),
        "metrics": metrics(ev(fr.params, fr.setting)),
        "seconds": time.time() - t0,
    }
    print(f"  T0 floor: {fr.params.kappa_ov:.3f} {fr.setting.T0_floor_cooling:.2f} fit {fr.rmse:.4f}", flush=True)
    # The clean (compressor-only) fit with only the floor added on top, fitted on the 78 low-ambient points.
    clean = load("clean")
    p_clean = Params(**clean["chosen_params"])
    fr2 = F.fit(ev, ("PR_cycle_min",), p_clean, ALL[SEG == "cooling_low"], setting=F.Setting(PR_cycle_min=1.8))
    payload["clean_plus_floor"] = {
        "params": p_clean,
        "setting": fr2.setting,
        "rmse_fit_low": fr2.rmse,
        "metrics": metrics(ev(p_clean, fr2.setting)),
    }
    print(f"  clean + PR floor fitted on cooling<21.1 only: PR_min {fr2.setting.PR_cycle_min:.3f}", flush=True)
    save("head", payload)


def part_disp(ev: F.Evaluator) -> None:
    """Displacement: exact V x lambda_v equivalence and a profile of the head-pressure fit over V."""
    from .unit import run_point

    a = build_model(efficiencies(Params(kappa_ov=1.3)))
    b = build_model(efficiencies(Params(kappa_ov=1.3, lambda_v=0.8)), V_cmp_ref=a.V_cmp_ref / 0.8)
    d = []
    for i in range(0, len(CAT), 5):
        x, y = run_point(a, CAT.iloc[i]), run_point(b, CAT.iloc[i])
        if x["scored"] and y["scored"]:
            d.append(abs(x["cop"] - y["cop"]))
    equivalence = {"V x 1.25 with lambda_v = 0.8": {"points": len(d), "max_abs_dCOP": max(d)}}

    head = load("head")
    chosen = next(s for s in reversed(head["stages"]) if s["adopted"])
    names = tuple(chosen["names"])
    p0 = Params(**chosen["params"])
    st0 = F.Setting(**chosen["extra"]["setting"])
    v0 = build_model().V_cmp_ref
    profile = []
    for v_cm3 in (28.0, 34.0, v0 * 1e6, 50.0, 60.0):
        t0 = time.time()
        st = F.Setting(**{**asdict(st0), "V_cmp_ref": v_cm3 * 1e-6})
        fr = F.fit(ev, names, p0, ALL, setting=st)
        e = ev(fr.params, fr.setting)
        rps = np.array([r.get("rps", math.nan) for r in e.rows])
        row = {
            "V_cm3": v_cm3,
            "rmse_fit": fr.rmse,
            "params": fr.params,
            "setting": fr.setting,
            "metrics": metrics(e),
            "rps_range": [float(np.nanmin(rps)), float(np.nanmax(rps))],
            "max_table": max_table(fr.params, fr.setting),
            "seconds": time.time() - t0,
        }
        profile.append(row)
        print(
            f"  V {v_cm3:5.1f} cm3: fit {fr.rmse:.4f} {fr.params} {fr.setting} rps {row['rps_range']} "
            f"Qmax/cat cool {row['max_table']['cooling']['Qmax_over_catalogue_max_mean']:.2f}",
            flush=True,
        )
    save("disp", {"equivalence": equivalence, "names": names, "profile": profile})


def part_fan(ev: F.Evaluator) -> None:
    head = load("head")
    chosen = next(s for s in reversed(head["stages"]) if s["adopted"])
    names = tuple(chosen["names"])
    hp = build_model()
    # E_iu_fan_rated scales with the pressure rise (same flow and efficiency): 400 W published motor.
    dP = hp.dP_iu_fan_rated * 400.0 / hp.E_iu_fan_rated
    st = F.Setting(**{**chosen["extra"]["setting"], "dP_iu_fan_rated": dP})
    fr = F.fit(ev, names, Params(**chosen["params"]), ALL, setting=st)
    e = ev(fr.params, fr.setting)
    save(
        "fan",
        {
            "dP_iu_fan_rated_Pa": dP,
            "E_iu_fan_rated_W": build_model(dP_iu_fan_rated=dP).E_iu_fan_rated,
            "names": names,
            "params": fr.params,
            "setting": fr.setting,
            "rmse_fit": fr.rmse,
            "metrics": metrics(e),
            "default_maps_metrics": metrics(ev(IDENTITY, F.Setting(dP_iu_fan_rated=dP))),
        },
    )
    print(f"  fan 400 W: {fr.params} {fr.setting} fit {fr.rmse:.4f}", flush=True)


def _cols(prefix: str, e: F.Evaluation) -> dict:
    keys = (
        "cop",
        "pi_kW",
        "E_cmp_kW",
        "E_ou_fan_kW",
        "E_iu_fan_kW",
        "rps",
        "pr",
        "T_evap_C",
        "T_cond_C",
        "T_dis_C",
        "eta_v",
        "eta_ov",
        "f_loss",
        "failure_reason",
    )
    return {f"{prefix}_{k}": [r.get(k, math.nan) for r in e.rows] for k in keys}


def configurations() -> dict[str, tuple[Params, F.Setting]]:
    """The fitted configurations the CSV and the figures report."""
    out = {"default": (IDENTITY, F.BASE)}
    for part, key in (("all", "all"), ("clean", "clean"), ("head", "head")):
        d = load(part)
        for s in d["stages"]:
            if s["stage"] in ("L0", "H0") or s["stage"] == d["chosen_stage"]:
                tag = f"{key}_{s['stage']}"
                out[tag] = (Params(**s["params"]), F.Setting(**s["extra"]["setting"]))
        out[f"{key}_chosen"] = (Params(**d["chosen_params"]), F.Setting(**d["chosen_setting"]))
    return out


def part_report(ev: F.Evaluator) -> None:
    df = CAT[
        [
            "table",
            "mode",
            "segment",
            "T_out_DB_F",
            "T_out_DB_C",
            "T_out_WB_C",
            "T_in_DB_C",
            "T_in_WB_C",
            "RH_out",
            "TC_kW",
            "SHC_kW",
            "PI_kW",
            "COP_cat",
        ]
    ].copy()
    cols = {}
    for tag, (p, st) in configurations().items():
        e = ev(p, st)
        cols.update(_cols(tag, e))
        cols[f"{tag}_cop_err_pct"] = (e.cop / CAT["COP_cat"].to_numpy() - 1.0) * 100.0
    for part in ("all", "clean", "head"):
        d = load(part)
        chosen = next(s for s in d["stages"] if s["stage"] == d["chosen_stage"])
        held = chosen["extra"].get("held_out")
        if held is not None:
            cols[f"{part}_chosen_cv_resid_ln"] = held
    df = pd.concat([df, pd.DataFrame(cols)], axis=1)
    df.insert(0, "point", range(len(df)))
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / "points.csv", index=False)

    params = {}
    for part in ("all", "clean", "head"):
        d = load(part)
        params[part] = {
            "points": len(d["points"]),
            "chosen_stage": d["chosen_stage"],
            "chosen_params": d["chosen_params"],
            "chosen_setting": d["chosen_setting"],
            "stages": [
                {k: s[k] for k in ("stage", "names", "params", "rmse_fit", "rmse_cv", "cv_gain", "adopted", "reason")}
                | {
                    "ci95": s["ident"].get("ci"),
                    "max_corr": s["ident"].get("max_corr"),
                    "setting": s["extra"].get("setting"),
                }
                for s in d["stages"]
            ],
        }
    head = load("head")
    params["head_t0_floor"] = {k: head["t0_floor"][k] for k in ("params", "setting", "rmse_fit", "rmse_cv")} | {
        "ci95": head["t0_floor"]["ident"]["ci"],
        "max_corr": head["t0_floor"]["ident"]["max_corr"],
    }
    for extra in ("disp", "fan"):
        if (OUT / f"{extra}.json").exists():
            params[extra] = load(extra)
    catalogue = catalogue_csv()
    sha = hashlib.sha256(catalogue.read_bytes()).hexdigest()
    params["catalogue"] = {"path": str(catalogue), "sha256": sha, "rated_points": len(CAT)}
    save("fitted_parameters", params)

    from validation import study_provenance

    study_provenance.write(
        OUT / "provenance.json",
        script="validation/lg_kssjb481a_255/run.py",
        outputs=[OUT / "points.csv", OUT / "fitted_parameters.json"],
        model_settings={
            "unit": "LG KSSJB481A, manuscript benchmark spec (unit.EQUIPMENT_SPEC)",
            "catalogue_sha256": sha,
            "objective": "ln COP, equal weights, FAIL_RESIDUAL 0.5",
            "cv": "5-fold, seed 0",
            "jobs": F.JOBS,
        },
        question="#255 steps 1-2: catalogue fit of the compressor maps; low-ambient cooling diagnosis",
        command="PYTHONPATH=. nice -n 19 uv run python -m validation.lg_kssjb481a_255.run",
    )


PARTS = {
    "baseline": part_baseline,
    "all": part_all,
    "clean": part_clean,
    "head": part_head,
    "disp": part_disp,
    "fan": part_fan,
    "report": part_report,
}


def main() -> None:
    warnings.simplefilter("ignore")
    parts = sys.argv[1:] or list(PARTS)
    ev = F.Evaluator(CAT)
    for p in parts:
        t0 = time.time()
        print(f"[{p}]", flush=True)
        PARTS[p](ev)
        print(f"[{p}] {time.time() - t0:.0f} s, {ev.evals} evaluations so far", flush=True)


if __name__ == "__main__":
    main()
