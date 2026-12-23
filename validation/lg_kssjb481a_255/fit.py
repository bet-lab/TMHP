"""Fit the calibrated maps to the LG KSSJB481A rated tables (#255).

Adapted from the calibration-study prototype (local branch
``feat/compressor-calibration-189``, commit e23aa411,
``validation/calibration_study/fit.py``): same objective, parameters, bounds,
internal coordinates, stages and adoption gates. What differs:

* the points are the catalogue rows of :mod:`.unit`, run exactly as the
  manuscript benchmark runs them (one model for both modes);
* a point evaluation runs in a process pool (``JOBS`` workers, chunks of the
  points), so one pass over the 246 points takes ~2 s instead of ~8 s;
* a :class:`Setting` carries what is not a map parameter -- the displacement,
  the pressure-ratio floor, an analysis-only outdoor-temperature floor for
  cooling (head-pressure emulation) and the indoor-fan pressure rise -- so the
  same fit runs under each hypothesis;
* ``lambda_v`` can be freed (displacement study only).

Objective: r_i = ln(COP_model / COP_catalogue), equal weights; a point a
candidate cannot score gets ``FAIL_RESIDUAL``.
Adoption (draft rule): 5-fold CV RMSE drops >= 10 % against the last adopted
stage, every new parameter's 95 % interval excludes identity, max |rho| <= 0.95,
no new parameter on its bound. The sequence stops at the first rejected shape
stage (a rejected L1 only fixes lambda_f = 1).
"""

from __future__ import annotations

import math
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field, replace

import numpy as np
from scipy.optimize import least_squares

from .maps import IDENTITY, Params, efficiencies

FAIL_RESIDUAL = 0.5
MIN_CV_GAIN = 0.10
MAX_CORR = 0.95
N_FOLDS = 5
BOUND_TOL = 0.01
JOBS = 4

TO_PARAM = {
    "kappa_ov": math.exp,
    "lambda_f": math.exp,
    "lambda_v": math.exp,
    "dN": lambda z: 10.0 * z,
    "sN": math.exp,
    "dl": lambda z: 0.2 * z,
    "sl": math.exp,
    # Head-pressure hypotheses (model settings, not map parameters).
    "PR_cycle_min": lambda z: 1.5 + 0.5 * z,
    "T0_floor_cooling": lambda z: 10.0 * z,
}
TO_Z = {
    "kappa_ov": math.log,
    "lambda_f": math.log,
    "lambda_v": math.log,
    "dN": lambda p: p / 10.0,
    "sN": math.log,
    "dl": lambda p: p / 0.2,
    "sl": math.log,
    "PR_cycle_min": lambda p: (p - 1.5) / 0.5,
    "T0_floor_cooling": lambda p: p / 10.0,
}
BOUNDS = {
    "kappa_ov": (0.3, 3.0),
    "lambda_f": (0.2, 4.0),
    "lambda_v": (0.7, 1.3),
    "dN": (-35.0, 35.0),
    "sN": (0.4, 2.5),
    "dl": (-0.6, 0.6),
    "sl": (0.4, 2.5),
    "PR_cycle_min": (1.5, 3.0),
    "T0_floor_cooling": (-15.0, 30.0),
}
#: Names that live on :class:`Setting`, not on :class:`Params`.
SETTING_NAMES = ("PR_cycle_min", "T0_floor_cooling")
#: "Identity" of the setting names: the library default (1.5) / no floor (the lowest catalogue point).
IDENTITY_VALUE = {**IDENTITY.as_dict(), "PR_cycle_min": 1.5, "T0_floor_cooling": -15.0}

STAGES = (
    ("L0", ("kappa_ov",)),
    ("L1", ("kappa_ov", "lambda_f")),
    ("M1", ("kappa_ov", "lambda_f", "dN")),
    ("M2", ("kappa_ov", "lambda_f", "dN", "sN")),
    ("M3", ("kappa_ov", "lambda_f", "dN", "sN", "dl", "sl")),
)


@dataclass(frozen=True)
class Setting:
    """Model settings that are not map parameters (None = the benchmark's default)."""

    V_cmp_ref: float | None = None  # [m3/rev]; None = TMHP estimate (41.06 cm3/rev)
    PR_cycle_min: float | None = None  # None = library default 1.5
    T0_floor_cooling: float | None = None  # analysis-only head-pressure emulation [degC]
    dP_iu_fan_rated: float | None = None  # [Pa]; None = library default 60 Pa
    E_iu_fan_rated: float | None = None  # [W] rated indoor fan power (#266); None = flow x dP / eta
    rps_min: float | None = None  # [rev/s]; None = unit.py's 10 (LG manual). Records before 2026-11-29 ran at 15
    wet_coil: bool = False  # cooling with RH_room from the catalogue indoor DB/WB (else RH_room=0); not a ctor input

    def ctor(self) -> dict:
        out = {}
        if self.V_cmp_ref is not None:
            out["V_cmp_ref"] = self.V_cmp_ref
        if self.PR_cycle_min is not None:
            out["PR_cycle_min"] = self.PR_cycle_min
        if self.dP_iu_fan_rated is not None:
            out["dP_iu_fan_rated"] = self.dP_iu_fan_rated
        if self.E_iu_fan_rated is not None:
            out["E_iu_fan_rated"] = self.E_iu_fan_rated
        if self.rps_min is not None:
            out["rps_min"] = self.rps_min
        return out


BASE = Setting()

# --------------------------------------------------------------------------- workers
_CAT = None


def _init_worker() -> None:
    import warnings

    warnings.simplefilter("ignore")
    global _CAT
    from .unit import load_catalogue

    _CAT = load_catalogue()


def _run_chunk(params: Params, setting: Setting, idx: list[int]) -> list[dict]:
    from .unit import build_model, run_point

    try:
        hp = build_model(efficiencies(params), **setting.ctor())
    except Exception as exc:  # noqa: BLE001 - no rated point for this candidate
        return [{"failure_reason": f"build:{type(exc).__name__}", "scored": False} for _ in idx]
    return [run_point(hp, _CAT.iloc[i], setting.T0_floor_cooling, setting.wet_coil) for i in idx]


_POOL: ProcessPoolExecutor | None = None


def pool() -> ProcessPoolExecutor:
    global _POOL
    if _POOL is None:
        _POOL = ProcessPoolExecutor(max_workers=JOBS, initializer=_init_worker)
    return _POOL


# --------------------------------------------------------------------------- evaluator
@dataclass
class Evaluation:
    params: Params
    setting: Setting
    rows: list[dict]
    cop: np.ndarray
    ok: np.ndarray


class Evaluator:
    """All rated points for a parameter set under one :class:`Setting` (cached)."""

    def __init__(self, catalogue, setting: Setting = BASE) -> None:
        self.cat = catalogue
        self.target = catalogue["COP_cat"].to_numpy(float)
        self.n = len(catalogue)
        self.setting = setting
        self.cache: dict = {}
        self.evals = 0

    def __call__(self, params: Params, setting: Setting | None = None) -> Evaluation:
        setting = self.setting if setting is None else setting
        key = (tuple(round(v, 12) for v in params.as_dict().values()), setting)
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        chunks = [list(range(k, self.n, JOBS)) for k in range(JOBS)]
        futs = [pool().submit(_run_chunk, params, setting, c) for c in chunks]
        rows: list[dict] = [{}] * self.n
        for c, f in zip(chunks, futs, strict=True):
            for i, r in zip(c, f.result(), strict=True):
                rows[i] = r
        cop = np.array([r.get("cop", math.nan) for r in rows], float)
        ok = np.array([bool(r.get("scored", False)) for r in rows])
        ev = Evaluation(params, setting, rows, cop, ok)
        self.cache[key] = ev
        self.evals += 1
        return ev

    def residuals(self, ev: Evaluation, idx: np.ndarray) -> np.ndarray:
        r = np.log(ev.cop[idx] / self.target[idx])
        return np.where(ev.ok[idx], r, FAIL_RESIDUAL)


def params_from(names, z, base: Params) -> Params:
    return replace(base, **{n: TO_PARAM[n](float(v)) for n, v in zip(names, z, strict=True) if n not in SETTING_NAMES})


def setting_from(names, z, base: Setting) -> Setting:
    return replace(base, **{n: TO_PARAM[n](float(v)) for n, v in zip(names, z, strict=True) if n in SETTING_NAMES})


def value_of(name: str, params: Params, setting: Setting) -> float:
    if name in SETTING_NAMES:
        v = getattr(setting, name)
        return IDENTITY_VALUE[name] if v is None else v
    return getattr(params, name)


def z_from(names, params: Params, setting: Setting = BASE) -> np.ndarray:
    return np.array([TO_Z[n](value_of(n, params, setting)) for n in names])


def z_bounds(names):
    return (np.array([TO_Z[n](BOUNDS[n][0]) for n in names]), np.array([TO_Z[n](BOUNDS[n][1]) for n in names]))


@dataclass
class FitResult:
    names: tuple[str, ...]
    params: Params
    setting: Setting
    rmse: float
    jac: np.ndarray
    residuals: np.ndarray
    nfev: int


def fit(
    ev: Evaluator,
    names,
    start: Params,
    idx: np.ndarray,
    starts=None,
    max_nfev: int = 40,
    setting: Setting | None = None,
) -> FitResult:
    """Bounded TRF least squares from ``start`` (and any extra ``starts``); best optimum wins.

    Names in :data:`SETTING_NAMES` are fitted on the :class:`Setting` (start: ``setting``,
    default the evaluator's)."""
    st0 = ev.setting if setting is None else setting
    lo, hi = z_bounds(names)
    best = None
    for s in [start, *(starts or [])]:
        z0 = np.clip(z_from(names, s, st0), lo + 1e-9, hi - 1e-9)

        def fun(z, s=s):
            return ev.residuals(ev(params_from(names, z, s), setting_from(names, z, st0)), idx)

        sol = least_squares(
            fun, z0, bounds=(lo, hi), method="trf", diff_step=0.02, x_scale=1.0, max_nfev=max_nfev, xtol=1e-4, ftol=1e-5
        )
        p = params_from(names, sol.x, s)
        st = setting_from(names, sol.x, st0)
        r = fun(sol.x)
        cand = FitResult(tuple(names), p, st, float(np.sqrt(np.mean(r**2))), sol.jac, r, sol.nfev)
        if best is None or cand.rmse < best.rmse:
            best = cand
    return best


def folds(idx: np.ndarray, k: int = N_FOLDS, seed: int = 0) -> list[np.ndarray]:
    order = np.random.default_rng(seed).permutation(idx)
    return [np.sort(order[i::k]) for i in range(k)]


def cv_rmse(
    ev: Evaluator, names, full: Params, idx: np.ndarray, k: int = N_FOLDS, setting: Setting | None = None
) -> tuple[float, np.ndarray]:
    """k-fold CV over ``idx`` (seed 0), each fold warm-started from the full-data optimum.

    Returns the CV RMSE and the held-out residual per catalogue point (NaN outside ``idx``)."""
    held = np.full(ev.n, np.nan)
    for test in folds(idx, k):
        train = np.setdiff1d(idx, test)
        f = fit(ev, names, full, train, setting=setting)
        held[test] = ev.residuals(ev(f.params, f.setting), test)
    return float(np.sqrt(np.nanmean(held[idx] ** 2))), held


def identification(fr: FitResult, new) -> dict:
    """95 % intervals and the largest parameter correlation, from J at the optimum."""
    J = fr.jac
    m, p = J.shape
    s2 = float(fr.residuals @ fr.residuals) / max(m - p, 1)
    try:
        cov = np.linalg.inv(J.T @ J) * s2
    except np.linalg.LinAlgError:
        return {"ok": False, "reason": "singular J^T J", "max_corr": 1.0, "ci": {}, "at_bound": []}
    sd = np.sqrt(np.clip(np.diag(cov), 0, None))
    corr = cov / np.outer(sd, sd) if np.all(sd > 0) else np.ones((p, p))
    max_corr = float(np.abs(corr - np.eye(p)).max()) if p > 1 else 0.0
    ok = max_corr <= MAX_CORR
    ci, at_bound = {}, []
    zlo, zhi = z_bounds(fr.names)
    for j, n in enumerate(fr.names):
        z = TO_Z[n](value_of(n, fr.params, fr.setting))
        lo, hi = TO_PARAM[n](z - 1.96 * sd[j]), TO_PARAM[n](z + 1.96 * sd[j])
        ci[n] = (lo, hi)
        if n in new:
            ok &= not (lo <= IDENTITY_VALUE[n] <= hi)
            if min(z - zlo[j], zhi[j] - z) <= BOUND_TOL * (zhi[j] - zlo[j]):
                at_bound.append(n)
    ok &= not at_bound
    return {
        "ok": bool(ok),
        "max_corr": max_corr,
        "corr": corr.tolist(),
        "ci": ci,
        "at_bound": at_bound,
        "cond": float(np.linalg.cond(J)),
    }


@dataclass
class StageRecord:
    stage: str
    names: tuple[str, ...]
    params: dict
    rmse_fit: float
    rmse_cv: float
    cv_gain: float | None
    ident: dict
    adopted: bool
    reason: str
    seconds: float
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


def run_stages(
    ev: Evaluator,
    idx: np.ndarray,
    stages=STAGES,
    cv_after_reject: bool = False,
    log=print,
    resume: list | None = None,
    fit_after_reject: bool = True,
):
    """The staged sequence on the points ``idx``; returns records (first = default maps).

    A stage may free setting names (:data:`SETTING_NAMES`); they are carried
    from stage to stage like the map parameters. ``resume``: records of the
    first stages from an earlier run (``StageRecord``, first = default maps);
    their adoption decisions are replayed and those stages are not refitted.
    ``fit_after_reject=False`` skips the record-only fits after a rejection."""
    base = ev(IDENTITY)
    r0 = ev.residuals(base, idx)
    cv0 = float(np.sqrt(np.mean(r0**2)))
    records = [
        StageRecord(
            "Default",
            (),
            IDENTITY.as_dict(),
            cv0,
            cv0,
            None,
            {},
            True,
            "default maps",
            0.0,
            {"setting": asdict(ev.setting), "failed_points": int((~base.ok[idx]).sum())},
        )
    ]
    last_cv, last_params, last_names = cv0, IDENTITY, ()
    last_setting = ev.setting
    stopped = False
    dropped: set[str] = set()
    seen: set = set()
    if resume:
        records = list(resume)
        for rec in records[1:]:
            new = tuple(x for x in rec.names if x not in last_names)
            seen.add(tuple(rec.names))
            if rec.adopted:
                last_cv, last_params, last_names = rec.rmse_cv, Params(**rec.params), tuple(rec.names)
                last_setting = Setting(**rec.extra["setting"])
            elif "lambda_f" in new:
                dropped.add("lambda_f")
            else:
                stopped = True
    done = {r.stage for r in records}
    for stage, wanted in stages:
        if stage in done:
            continue
        if stopped and not fit_after_reject:
            break
        names = tuple(x for x in wanted if x not in dropped)
        if names in seen:
            continue
        seen.add(names)
        t0 = time.time()
        new = tuple(x for x in names if x not in last_names)
        starts = []
        if "dN" in new:
            starts = [replace(last_params, dN=-12.0), replace(last_params, dN=12.0)]
        if "dl" in new:
            starts = [replace(last_params, dl=-0.2), replace(last_params, dl=0.2)]
        fr = fit(ev, names, last_params, idx, starts, setting=last_setting)
        do_cv = (not stopped) or cv_after_reject
        cv, held = cv_rmse(ev, names, fr.params, idx, setting=fr.setting) if do_cv else (math.nan, None)
        ident = identification(fr, new)
        gain = (last_cv - cv) / last_cv if (last_cv > 0 and math.isfinite(cv)) else None
        adopted = (not stopped) and gain is not None and gain >= MIN_CV_GAIN and ident["ok"]
        if stopped:
            reason = "after a rejected stage (record only)"
        elif gain is None or gain < MIN_CV_GAIN:
            reason = f"CV gain {gain if gain is not None else float('nan'):+.1%} < {MIN_CV_GAIN:.0%}"
        elif not ident["ok"]:
            reason = f"not identified (at bound {ident.get('at_bound')}, max |rho| {ident['max_corr']:.2f})"
        else:
            reason = "adopted"
        rec = StageRecord(
            stage,
            names,
            fr.params.as_dict(),
            fr.rmse,
            cv,
            gain,
            ident,
            adopted,
            reason,
            time.time() - t0,
            {
                "nfev": fr.nfev,
                "failed_points": int((~ev(fr.params, fr.setting).ok[idx]).sum()),
                "setting": asdict(fr.setting),
                "held_out": None if held is None else held.tolist(),
            },
        )
        records.append(rec)
        log(
            f"  {stage:3s} {names} fit {fr.rmse:.4f} cv {cv:.4f} gain {gain} -> {reason} "
            f"[{rec.seconds:.0f} s] {fr.params} {fr.setting}",
            flush=True,
        )
        if adopted:
            last_cv, last_params, last_names, last_setting = cv, fr.params, names, fr.setting
        elif "lambda_f" in new and not stopped:
            dropped.add("lambda_f")
            rec.reason += "; lambda_f fixed at 1, the sequence continues"
        else:
            stopped = True
    return records
