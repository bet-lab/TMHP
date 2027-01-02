"""The maps of ten constants against the polynomials of 21 constants they replace (#442).

Reads   points.csv of the archive (134 measured points of one R290 scroll)
        validation/data/compressor_maps/points_*.csv (other compressors, published measurements)
Writes  comparison.json  of the archive: every form's errors on both data sets

Each form is fitted to the 134 points alone and then judged twice:

* **left-out condition** -- the RMSE at a test condition (evaporating and condensing temperature) whose points
  were left out of the fit (``fit.conditions``);
* **other compressors** -- the error on other compressors and refrigerants after one level factor per compressor
  and refrigerant is fitted to it (``k_ov``, ``k_v``, ``k_f`` of ``CompressorMapScale``), so that only the shape of
  the map is judged. ``eta_ov`` and ``eta_v``: RMS of the ln error [%]; ``f_loss``: RMSE [percentage points].

The other compressors are those of AHRI AREP reports 11, 21, 26 and 39, Cuevas & Lebrun (2009), Ossorio et al.
(2019) and Shao et al. (2004); a set is one compressor with one refrigerant and at least ten points. Compressors
with vapour injection are left out (all of Dardenne et al. (2015) and Tello-Oquendo et al. (2017)). The R410A points of
the compressor of AREP report 11 are also in an ORNL report of the same tests and count once.

    uv run python -m validation.compressor_maps.ossorio_te.compare
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass

import CoolProp.CoolProp as CP
import numpy as np
import pandas as pd

from validation.compressor_maps.ossorio_te.fit import ARCHIVE, N_REF_RPS, REPO_ROOT, conditions, system

DATA = REPO_ROOT / "validation" / "data" / "compressor_maps"
FILES = ("arep", "arep_rowlist", "arep26_rotary", "cuevas2009", "ossorio2019_rotary", "shao2004")
#: Source whose R410A points repeat those of ``arep_rpt11_ornl2013`` (the same tests, in two reports).
REPEATED = ("ornl_tm_2013_414", "R410A")
MIN_POINTS = 10
#: CoolProp names where they differ from the tables'. Blends the tables do not give as pure or predefined are left out.
FLUIDS = {"R290": "Propane"} | {name: name for name in ("R410A", "R32", "R404A", "R134a", "R22")}
#: Range ``eta_ov`` of a candidate is held in before its level is fitted (a polynomial leaves (0, 1) on other data).
ETA_OV_RANGE = (0.03, 0.985)

Design = Callable[[pd.DataFrame], np.ndarray]


@dataclass(frozen=True)
class Form:
    """One candidate map: its columns, and whether they give ``w / eta_ov`` instead of the quantity itself."""

    columns: Design
    per_suction_volume: bool = False

    def fit(self, points: pd.DataFrame, y: np.ndarray) -> np.ndarray:
        """Least-squares constants, with the target and the row weights of :func:`fit.system`."""
        a, weight = self.columns(points), np.ones_like(y)
        if self.per_suction_volume:
            w = points.w_bar.to_numpy(dtype=float)
            y, weight = w / y, y**2 / w
        return np.linalg.lstsq(a * weight[:, None], y * weight, rcond=None)[0]

    def __call__(self, points: pd.DataFrame, coefficients: np.ndarray) -> np.ndarray:
        value = self.columns(points) @ coefficients
        return points.w_bar.to_numpy(dtype=float) / value if self.per_suction_volume else value


def _pr_quadratic(points: pd.DataFrame) -> np.ndarray:
    pr, n = points.PR.to_numpy(), points.N_rps.to_numpy() / N_REF_RPS
    return np.column_stack([np.ones_like(pr), pr, pr**2, n, n**2, pr * n])


def _ln_pr_cubic(points: pd.DataFrame) -> np.ndarray:
    log_pr, n = np.log(points.PR.to_numpy()), points.N_rps.to_numpy() / N_REF_RPS
    return np.column_stack([np.ones_like(n), log_pr, log_pr**2, log_pr**3, n, n**2, log_pr * n])


def _with(columns: Design, extra: Design) -> Design:
    return lambda points: np.column_stack([columns(points), extra(points)])


def _t_evap(points: pd.DataFrame) -> np.ndarray:
    return points.T_evap_C.to_numpy() / 10.0


def _library(quantity: str) -> Design:
    return lambda points: system(points.assign(**{quantity: 1.0}), quantity)[0]


#: quantity -> name -> form. ``before`` are the maps of ossorio-r290-2026-11-30, ``adopted`` those of this archive.
FORMS: dict[str, dict[str, Form]] = {
    "eta_ov": {
        "before": Form(_with(_ln_pr_cubic, _t_evap)),
        "before, without T_evap": Form(_ln_pr_cubic),
        "adopted": Form(_library("eta_ov"), per_suction_volume=True),
        # the term in 1/eta_ov, so T_evap times w in w / eta_ov
        "adopted, with T_evap": Form(
            _with(_library("eta_ov"), lambda p: p.w_bar.to_numpy() * _t_evap(p)), per_suction_volume=True
        ),
    },
    "eta_v": {"before": Form(_with(_pr_quadratic, _t_evap)), "adopted": Form(_library("eta_v"))},
    "f_loss": {"before": Form(_pr_quadratic), "adopted": Form(_library("f_loss"))},
}


def other_compressors() -> dict[str, pd.DataFrame]:
    """The published points of other compressors, by compressor and refrigerant, with the columns of ``points.csv``."""
    rows = []
    for name in FILES:
        for r in pd.read_csv(DATA / f"points_{name}.csv").itertuples(index=False):
            if r.refrigerant not in FLUIDS or getattr(r, "injection_compressor", False) is True:
                continue
            if (r.source_id, r.refrigerant) == REPEATED:
                continue
            fluid = FLUIDS[r.refrigerant]
            if np.isfinite(r.T_evap_C) and r.sat_convention != "pressure":
                t_evap = r.T_evap_C
                p_e = CP.PropsSI("P", "T", t_evap + 273.15, "Q", 1, fluid)
                p_c = CP.PropsSI("P", "T", r.T_cond_C + 273.15, "Q", 1, fluid)
            else:
                p_e, p_c = r.p_suc_Pa, r.p_dis_Pa
                t_evap = CP.PropsSI("T", "P", p_e, "Q", 1, fluid) - 273.15
            t_suc = r.T_suc_C + 273.15 if np.isfinite(r.T_suc_C) else t_evap + 273.15 + r.dT_sh_K
            if not np.isfinite([p_e, p_c, t_suc, r.m_dot_kg_s, r.P_el_W]).all():
                continue  # two rows of the tables have no suction temperature
            rho1, h1, s1 = (CP.PropsSI(k, "P", p_e, "T", t_suc, fluid) for k in "DHS")
            h2s = CP.PropsSI("H", "P", p_c, "S", s1, fluid)
            f_loss = np.nan
            if np.isfinite(r.T_dis_C):
                h2 = CP.PropsSI("H", "P", p_c, "T", r.T_dis_C + 273.15, fluid)
                f_loss = 1.0 - r.m_dot_kg_s * (h2 - h1) / r.P_el_W
            rows.append(
                dict(
                    compressor=f"{r.source_id}: {r.model}, {r.refrigerant}",
                    T_evap_C=t_evap,
                    N_rps=float(r.N_rps),
                    PR=p_c / p_e,
                    p_cond_bar=p_c / 1e5,
                    w_bar=rho1 * (h2s - h1) / 1e5,
                    eta_v=r.m_dot_kg_s / (rho1 * r.V_disp_cm3 * 1e-6 * r.N_rps),
                    eta_ov=r.m_dot_kg_s * (h2s - h1) / r.P_el_W,
                    f_loss=f_loss,
                )
            )
    frame = pd.DataFrame(rows)
    return {str(k): g.reset_index(drop=True) for k, g in frame.groupby("compressor") if len(g) >= MIN_POINTS}


def level_error(quantity: str, value: np.ndarray, measured: np.ndarray) -> float:
    """Error of ``value`` after its level factor is fitted to ``measured`` [% or percentage points]."""
    if quantity == "f_loss":
        factor = (value @ measured) / (value @ value)
        return 100.0 * float(np.sqrt(np.mean((factor * value - measured) ** 2)))
    if quantity == "eta_v":
        return 100.0 * float(np.std(np.log(value) - np.log(measured)))
    excess = 1.0 / np.clip(value, *ETA_OV_RANGE) - 1.0
    log_k = float(np.log(np.median((1.0 / measured - 1.0) / excess)))
    residual = np.empty_like(measured)
    for _ in range(50):  # Gauss-Newton on ln k_ov
        scaled = np.exp(log_k) * excess
        residual = -np.log1p(scaled) - np.log(measured)
        slope = -scaled / (1.0 + scaled)
        step = float(np.clip(-(slope @ residual) / (slope @ slope), -1.0, 1.0))
        if abs(step) < 1e-10:
            break
        log_k += step
    return 100.0 * float(np.sqrt(np.mean(residual**2)))


def score(points: pd.DataFrame, others: dict[str, pd.DataFrame]) -> dict:
    """Errors of every form of :data:`FORMS`."""
    condition = conditions(points)
    out: dict[str, dict] = {}
    for quantity, forms in FORMS.items():
        y = points[quantity].to_numpy()
        measured = {name: g[g[quantity].notna()] for name, g in others.items()}
        measured = {name: g for name, g in measured.items() if len(g) >= MIN_POINTS}
        out[quantity] = {}
        for name, form in forms.items():
            coefficients = form.fit(points, y)
            left_out = np.empty_like(y)
            for c in np.unique(condition):
                out_ = condition == c
                left_out[out_] = form(points[out_], form.fit(points[~out_], y[~out_]))
            errors = {
                key: level_error(quantity, form(g, coefficients), g[quantity].to_numpy()) for key, g in measured.items()
            }
            out[quantity][name] = dict(
                constants=len(coefficients),
                rmse=float(np.sqrt(np.mean((form(points, coefficients) - y) ** 2))),
                left_out_rmse=float(np.sqrt(np.mean((left_out - y) ** 2))),
                other_compressors_mean=float(np.mean(list(errors.values()))),
                other_compressors=errors,
            )
    return out


def main() -> None:
    others = other_compressors()
    scores = score(pd.read_csv(ARCHIVE / "points.csv"), others)
    payload = dict(
        units=dict(
            rmse="efficiency",
            left_out_rmse="efficiency; one (T_evap, T_cond) test condition left out at a time",
            other_compressors="% (eta_ov, eta_v: RMS of the ln error) or percentage points (f_loss: RMSE), one level "
            "factor fitted per compressor and refrigerant",
        ),
        other_compressors={name: len(g) for name, g in others.items()},
        scores=scores,
    )
    (ARCHIVE / "comparison.json").write_text(json.dumps(payload, indent=1) + "\n")
    for quantity, forms in scores.items():
        for name, s in forms.items():
            print(
                f"{quantity:7s} {name:24s} {s['constants']} constants: fit {100 * s['rmse']:.2f} %p, left-out condition "
                f"{100 * s['left_out_rmse']:.2f} %p, {len(s['other_compressors'])} other compressors "
                f"{s['other_compressors_mean']:.2f}"
            )
    before, adopted = (scores["eta_ov"][k]["other_compressors"] for k in ("before", "adopted"))
    print("eta_ov: the adopted form has the smaller error on", sum(adopted[k] < before[k] for k in before), "of these")


if __name__ == "__main__":
    main()
