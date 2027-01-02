"""Final LG KSSJB481A fit on the 168 points (#255, decisions of 2026-11-27 and 2026-11-29).

    PYTHONPATH=. nice -n 19 uv run python -m validation.lg_kssjb481a_255.final [CASE ...]

The points are those outside cooling below 21.1 degC (66 cooling + 102 heating;
the 78 low-ambient cooling points are predicted only, "outside the validated
range", #268). The stages are L0 (kappa_ov) and L1 (+lambda_f), with the
objective, 5-fold CV (seed 0) and adoption rule of :mod:`.run`. The indoor fan
is given as its rated power (#266): 400 W, the LG "Fan Motor (W) 400 x 1",
for the main result, and 83 W, the library's 0.833 m3/s x 60 Pa / 0.6, as the
lower bound. Each is run with the dry and the wet indoor coil (PR #233).
Writes ``results/final/<case>.json``.
"""

from __future__ import annotations

import sys
import time
import warnings

from . import fit as F
from .run import CAT, CLEAN, OUT, _jsonable, stage_payload  # noqa: F401

OUT_FINAL = OUT / "final"
E_FAN_MAIN_W = 400.0
E_FAN_LOWER_W = 0.833 * 60.0 / 0.6  # the library default at the LG airflow, ~83 W

CASES = {
    "dry_400": F.Setting(E_iu_fan_rated=E_FAN_MAIN_W),
    "dry_83": F.Setting(),
    "wet_400": F.Setting(E_iu_fan_rated=E_FAN_MAIN_W, wet_coil=True),
    "wet_83": F.Setting(wet_coil=True),
}


def save(case: str, payload: dict) -> None:
    import json

    OUT_FINAL.mkdir(parents=True, exist_ok=True)
    (OUT_FINAL / f"{case}.json").write_text(json.dumps(_jsonable(payload), indent=1))


def displacement_profile(case: str = "dry_400") -> None:
    """kappa_ov refitted on the 168 points at each displacement (the main case's setting)."""
    import math
    from dataclasses import asdict

    import numpy as np

    from .maps import IDENTITY
    from .run import max_table, metrics
    from .unit import build_model

    st0 = CASES[case]
    ev = F.Evaluator(CAT, st0)
    v0 = build_model().V_cmp_ref
    profile = []
    for v_cm3 in (28.0, 34.0, v0 * 1e6, 50.0, 60.0):
        st = F.Setting(**{**asdict(st0), "V_cmp_ref": v_cm3 * 1e-6})
        base = ev(IDENTITY, st)
        r0 = ev.residuals(base, CLEAN)
        fr = F.fit(ev, ("kappa_ov",), IDENTITY, CLEAN, setting=st)
        e = ev(fr.params, fr.setting)
        rps = np.array([r.get("rps", math.nan) for r in e.rows])[CLEAN]
        mt = max_table(fr.params, fr.setting)
        row = {
            "V_cm3": v_cm3,
            "rmse_default_maps": float(np.sqrt(np.mean(r0**2))),
            "rmse_fit": fr.rmse,
            "kappa_ov": fr.params.kappa_ov,
            "metrics": metrics(e),
            "rps_range": [float(np.nanmin(rps)), float(np.nanmax(rps))],
            "max_table": mt,
        }
        profile.append(row)
        print(
            f"  V {v_cm3:5.1f}: default {row['rmse_default_maps']:.4f} fit {fr.rmse:.4f} kappa {fr.params.kappa_ov:.3f} "
            f"rps {row['rps_range'][0]:.0f}-{row['rps_range'][1]:.0f} "
            f"Qmax/cat {mt['cooling']['Qmax_over_catalogue_max_mean']:.2f}/{mt['heating']['Qmax_over_catalogue_max_mean']:.2f}",
            flush=True,
        )
    save(f"disp_{case}", {"case": case, "profile": profile})


#: Every map stage fitted and cross-validated whatever the adoption rule says (record only),
#: plus the shape transform without kappa_ov.
ALL_STAGES = (
    *F.STAGES,
    ("S1", ("dN",)),
    ("S2", ("dN", "sN")),
    ("S3", ("dN", "sN", "dl", "sl")),
)


def every_stage(case: str = "dry_400") -> None:
    """Fit and cross-validate every stage on the 168 points regardless of adoption (what the rule leaves out).

    The speed floor is written into each record's setting, so :func:`stage_scores` reruns at the same floor.
    """
    from dataclasses import asdict

    from .unit import EQUIPMENT_SPEC

    ev = F.Evaluator(CAT, F.Setting(**{**asdict(CASES[case]), "rps_min": EQUIPMENT_SPEC["rps_min"]}))
    rec = F.run_stages(ev, CLEAN, stages=ALL_STAGES, fit_after_reject=True, cv_after_reject=True)
    save(f"every_stage_{case}", {"case": case, "stages": [r.as_dict() for r in rec]})


#: Speed floor of an every-stage record without one: the committed record (``every``) was run
#: before ``rps_min`` became 10 in unit.py, at the library default 15 rev/s, and its setting does
#: not name the floor. Its scores are reproduced at that speed: the default map gives the
#: same 168 results at 10 and 15, but with M2's map the lower floor changes the solver's
#: optimum at 5 heating points (-20 / -17.8 degC) and leaves them short of the requested
#: capacity (``capacity_short``); at 15 all 168 points solve.
RECORD_RPS_MIN = 15.0


def stage_scores(case: str = "dry_400", only: tuple[str, ...] = ()) -> None:
    """COP RMSE and MAPE (fit and 5-fold CV) of every stage in ``every_stage_<case>.json``.

    ``only``: recompute these stages and keep the other rows of an earlier run.

    The record keeps each stage's full-data optimum but not its held-out
    residuals, so the CV is run again from that optimum (the same folds, seed
    0, and warm start as :func:`.fit.cv_rmse`, hence the same CV RMSE). MAPE is
    over the scored points: ``|COP_model / COP_cat - 1|``.
    """
    import json

    import numpy as np

    from .maps import Params

    rec = json.loads((OUT_FINAL / f"every_stage_{case}.json").read_text())["stages"]
    ev = F.Evaluator(CAT, CASES[case])
    target = CAT["COP_cat"].to_numpy()
    path = OUT_FINAL / f"stage_scores_{case}.json"
    earlier = {r["stage"]: r for r in json.loads(path.read_text())["stages"]} if only and path.exists() else {}
    out = []
    for r in rec:
        if only and r["stage"] not in only and r["stage"] in earlier:
            out.append(earlier[r["stage"]])
            continue
        params = Params(**r["params"])
        recorded = r["extra"]["setting"]
        st = F.Setting(**{**recorded, "rps_min": recorded.get("rps_min") or RECORD_RPS_MIN})
        e = ev(params, st)
        ok = e.ok[CLEAN]
        rel = e.cop[CLEAN] / target[CLEAN] - 1.0
        rmse_fit = float(np.sqrt(np.mean(ev.residuals(e, CLEAN) ** 2)))
        mape_fit = float(np.mean(np.abs(rel[ok])))
        if r["names"]:
            rmse_cv, held = F.cv_rmse(ev, tuple(r["names"]), params, CLEAN, setting=st)
            h = held[CLEAN]
            # failed held-out points carry the 0.5 penalty residual; MAPE counts solved ones only
            mape_cv = float(np.mean(np.abs(np.expm1(h[np.abs(h) < F.FAIL_RESIDUAL]))))
        else:
            rmse_cv, mape_cv = rmse_fit, mape_fit
        row = {
            "stage": r["stage"],
            "adopted": r["adopted"],
            "rmse_fit": rmse_fit,
            "mape_fit": mape_fit,
            "rmse_cv": rmse_cv,
            "mape_cv": mape_cv,
            "rmse_cv_recorded": r["rmse_cv"],
            "rps_min": st.rps_min,
            "failed_fit": int((~ok).sum()),
        }
        out.append(row)
        print(
            f"  {r['stage']:8s} fit {rmse_fit:.4f}/{mape_fit:.4f} cv {rmse_cv:.4f}/{mape_cv:.4f} "
            f"(recorded {r['rmse_cv']:.4f}) failed {row['failed_fit']}",
            flush=True,
        )
    save(f"stage_scores_{case}", {"case": case, "stages": out})


def figures(case: str = "dry_400") -> None:
    """The three fixed figures (#256) for ``case``: map, stages, parity -> ``results/final/fig_*.png``."""
    import json

    import numpy as np

    from tmhp.compressor_plots import (
        OperatingPoints,
        StageScore,
        plot_calibration_stages,
        plot_compressor_map,
        plot_cop_parity,
    )

    from .maps import IDENTITY, Params, scale

    payload = json.loads((OUT_FINAL / f"{case}.json").read_text())
    chosen = Params(**payload["chosen_params"])
    ev = F.Evaluator(CAT, CASES[case])
    before, after = ev(IDENTITY), ev(chosen, F.Setting(**payload["chosen_setting"]))
    after_label = "No calibration" if chosen == IDENTITY else f"Adopted ({payload['chosen_stage']})"
    rows = [after.rows[i] for i in CLEAN]
    pts = OperatingPoints(
        np.array([r["pr_cmp"] for r in rows]),
        np.array([r["rps"] for r in rows]),
        np.array([r["T_evap_C"] for r in rows]),
    )
    fig = plot_compressor_map(None, scale(chosen), points=pts, labels=("Default maps", after_label), refrigerant="R32")
    fig.savefig(OUT_FINAL / f"fig_map_{case}.png", dpi=200)

    scores = json.loads((OUT_FINAL / f"stage_scores_{case}.json").read_text())["stages"]
    stages = [
        StageScore(s["stage"], s["rmse_fit"], s["mape_fit"], s["rmse_cv"], s["mape_cv"], s["adopted"]) for s in scores
    ]
    fig = plot_calibration_stages(stages)
    fig.savefig(OUT_FINAL / f"fig_stages_{case}.png", dpi=200)

    cat = CAT["COP_cat"].to_numpy()[CLEAN]
    fig = plot_cop_parity(
        cat,
        before.cop[CLEAN],
        after.cop[CLEAN],
        mode=CAT["mode"].to_numpy()[CLEAN],
        labels=("Default maps", after_label),
    )
    fig.savefig(OUT_FINAL / f"fig_parity_{case}.png", dpi=200)


def main() -> None:
    warnings.simplefilter("ignore")
    cases = sys.argv[1:] or list(CASES)
    if cases == ["disp"]:
        displacement_profile()
        return
    if cases == ["every"]:
        every_stage()
        return
    if cases[:1] == ["scores"]:
        stage_scores(only=tuple(cases[1:]))
        return
    if cases == ["figures"]:
        figures()
        return
    for case in cases:
        t0 = time.time()
        print(f"[{case}]", flush=True)
        ev = F.Evaluator(CAT, CASES[case])
        rec = F.run_stages(ev, CLEAN, stages=F.STAGES[:2], fit_after_reject=False)
        save(case, stage_payload(ev, rec, CLEAN))
        print(f"[{case}] {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
