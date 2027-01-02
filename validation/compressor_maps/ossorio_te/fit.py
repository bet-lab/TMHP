"""Fit the default compressor efficiency maps to the Ossorio R290 scroll measurements (#217, #218, #442).

Reads   validation/coefficients/ossorio-r290-2027-01-01/ossorio_thesis_r290_134.csv
        (134 measured points, Ossorio PhD thesis Appendix 1, PDF pp. 244-252; the same tests as
        Compressor A of Ossorio & Navarro-Peris 2023, ATE 230:120725: 46 cm3 R290 scroll, 30-110 rev/s)
Writes  points.csv         efficiencies, discharge pressure and compression work of each measured point
        coefficients.json  the three maps, their scores (fit and left-out test condition) and data domain

Quantities of a measured point (CoolProp HEOS, Propane), power = compressor + inverter input::

    eta_v  = m_dot / (rho_1 V N)                  V = 46 cm3/rev
    eta_ov = m_dot (h_2s - h_1) / W_total
    f_loss = 1 - m_dot (h_2 - h_1) / W_total       h_2 from the measured discharge temperature
    w      = rho_1 (h_2s - h_1)                    isentropic work of 1 m3 of suction gas [bar]

Maps (ten constants, #442), with n = N / 60 rev/s and the discharge pressure p_c [bar]::

    w / eta_ov = c . [w, p_c, p_c / n, n^2]
    eta_v      = c . [1, PR, PR / n]
    f_loss     = c . [1, PR, PR / n]

``w / eta_ov`` is the electrical input per 1 m3 of suction gas. Each map is a linear least-squares fit. The
rows of ``eta_ov`` are weighted with ``eta_ov^2 / w``, which makes the fitted error that of ``eta_ov`` itself to
first order, so that the three maps are all fitted to their own values.

``compare.py`` scores these forms against the polynomials of 21 constants they replace.

    uv run python -m validation.compressor_maps.ossorio_te.fit
"""

from __future__ import annotations

import json
from pathlib import Path

import CoolProp
import CoolProp.CoolProp as CP
import numpy as np
import pandas as pd
from scipy.spatial import ConvexHull

REPO_ROOT = Path(__file__).resolve().parents[3]
VERSION = "ossorio-r290-2027-01-01"
ARCHIVE = REPO_ROOT / "validation" / "coefficients" / VERSION
DATA = ARCHIVE / "ossorio_thesis_r290_134.csv"
FLUID = "Propane"
DISPLACEMENT_M3 = 46e-6
#: Speed [rev/s] the maps divide by, n = N / N_REF_RPS.
N_REF_RPS = 60.0
#: The measured saturation temperatures scatter by less than this about the test matrix [K].
CONDITION_STEP_K = 5.0

QUANTITIES = ("eta_v", "eta_ov", "f_loss")
TERMS = {
    "eta_v": ["1", "PR", "PR/n"],
    "eta_ov": ["w", "p_c", "p_c/n", "n^2"],
    "f_loss": ["1", "PR", "PR/n"],
}


def derive(frame: pd.DataFrame) -> pd.DataFrame:
    """Efficiencies, discharge pressure [bar] and compression work [bar] of each measured point."""
    rows = []
    for r in frame.itertuples(index=False):
        te_k, tc_k = r.Tevap_C + 273.15, r.Tcond_C + 273.15
        p_e = CP.PropsSI("P", "T", te_k, "Q", 1, FLUID)
        p_c = CP.PropsSI("P", "T", tc_k, "Q", 1, FLUID)
        t_suc = r.Tsuc_C + 273.15
        h1 = CP.PropsSI("H", "P", p_e, "T", t_suc, FLUID)
        s1 = CP.PropsSI("S", "P", p_e, "T", t_suc, FLUID)
        rho1 = CP.PropsSI("D", "P", p_e, "T", t_suc, FLUID)
        h2s = CP.PropsSI("H", "P", p_c, "S", s1, FLUID)
        h2 = CP.PropsSI("H", "P", p_c, "T", r.Tdis_C + 273.15, FLUID)
        m_dot = r.mdot_g_s / 1000.0
        w_total = float(r.compressor_plus_inverter_power_W)
        rows.append(
            dict(
                point_id=r.point_id,
                T_evap_C=r.Tevap_C,
                T_cond_C=r.Tcond_C,
                N_rps=float(r.speed_rps),
                PR=p_c / p_e,
                p_cond_bar=p_c / 1e5,
                w_bar=rho1 * (h2s - h1) / 1e5,
                eta_v=m_dot / (rho1 * DISPLACEMENT_M3 * r.speed_rps),
                eta_ov=m_dot * (h2s - h1) / w_total,
                f_loss=1.0 - m_dot * (h2 - h1) / w_total,
                author_eta_v=r.author_eta_v,
                author_eta_comp=r.author_eta_comp,
            )
        )
    return pd.DataFrame(rows)


def system(points: pd.DataFrame, quantity: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Design matrix, target and row weight of the linear least-squares fit of one map.

    ``points`` needs ``PR``, ``N_rps`` and, for ``eta_ov``, ``p_cond_bar`` and ``w_bar``.
    """
    n = points.N_rps.to_numpy(dtype=float) / N_REF_RPS
    y = points[quantity].to_numpy(dtype=float)
    if quantity == "eta_ov":
        w, p_c = (points[name].to_numpy(dtype=float) for name in ("w_bar", "p_cond_bar"))
        return np.column_stack([w, p_c, p_c / n, n**2]), w / y, y**2 / w
    pr = points.PR.to_numpy(dtype=float)
    return np.column_stack([np.ones_like(pr), pr, pr / n]), y, np.ones_like(y)


def solve(points: pd.DataFrame, quantity: str) -> np.ndarray:
    """Least-squares constants of one map."""
    a, y, weight = system(points, quantity)
    return np.linalg.lstsq(a * weight[:, None], y * weight, rcond=None)[0]


def evaluate(points: pd.DataFrame, quantity: str, coefficients: np.ndarray) -> np.ndarray:
    """Values of ``quantity`` the map gives at ``points``."""
    value = system(points, quantity)[0] @ coefficients
    return points.w_bar.to_numpy(dtype=float) / value if quantity == "eta_ov" else value


def conditions(points: pd.DataFrame) -> np.ndarray:
    """Number of the test condition (evaporating and condensing temperature) of each point.

    One condition is measured at up to five speeds; its points are left out together.
    """
    step = CONDITION_STEP_K
    nominal = [(round(te / step), round(tc / step)) for te, tc in zip(points.T_evap_C, points.T_cond_C, strict=True)]
    order = {key: i for i, key in enumerate(sorted(set(nominal)))}
    return np.array([order[key] for key in nominal])


def _rmse(residual) -> float:
    return float(np.sqrt(np.mean(np.square(residual))))


def fit(points: pd.DataFrame) -> dict:
    """Constants of each map, with the RMSE of the fit and of the left-out test conditions."""
    condition = conditions(points)
    out = {}
    for quantity in QUANTITIES:
        y = points[quantity].to_numpy()
        coefficients = solve(points, quantity)
        residual = evaluate(points, quantity, coefficients) - y
        left_out = np.empty_like(y)
        for c in np.unique(condition):
            out_ = condition == c
            left_out[out_] = evaluate(points[out_], quantity, solve(points[~out_], quantity))
        out[quantity] = dict(
            terms=TERMS[quantity],
            coefficients=[float(v) for v in coefficients],
            rmse=_rmse(residual),
            left_out_rmse=_rmse(left_out - y),
            max_abs_error=float(np.max(np.abs(residual))),
        )
    return out


def hull(points: pd.DataFrame) -> list[list[float]]:
    """Convex (PR, T_e) hull of the data, counter-clockwise (every condition is tested at all five speeds)."""
    xy = points[["PR", "T_evap_C"]].to_numpy()
    return [[float(xy[i, 0]), float(xy[i, 1])] for i in ConvexHull(xy).vertices]


def main() -> None:
    points = derive(pd.read_csv(DATA))
    points.to_csv(ARCHIVE / "points.csv", index=False)
    maps = fit(points)
    payload = dict(
        version=VERSION,
        source=(
            "Ossorio Santiago R. J. (2024) Modelling of Heat Pumps Working with Variable-Speed Compressors, "
            "PhD thesis, Universitat Politecnica de Valencia, doi:10.4995/Thesis/10251/203104, "
            "Appendix 1 (PDF pp. 244-252); "
            "same tests as Compressor A in Ossorio & Navarro-Peris (2023) Appl. Therm. Eng. 230:120725"
        ),
        compressor="46 cm3/rev R290 scroll, superheat about 10 K, 30-110 rev/s",
        power_basis="compressor + inverter input (no separate inverter model, #217)",
        form=(
            "w / eta_ov = c . [w, p_c, p_c/n, n^2]; eta_v, f_loss = c . [1, PR, PR/n]; n = N / N_ref, N the speed "
            "in rev/s; p_c the discharge pressure in bar; w = rho_1 (h_2s - h_1) in bar (1 bar = 100 kJ/m3)"
        ),
        N_ref_rps=N_REF_RPS,
        points=len(points),
        left_out=dict(unit="one (T_evap, T_cond) test condition", conditions=int(conditions(points).max()) + 1),
        maps=maps,
        domain=dict(
            hull_PR_Te=hull(points),
            T_evap_C=[float(points.T_evap_C.min()), float(points.T_evap_C.max())],
            PR=[float(points.PR.min()), float(points.PR.max())],
            N_rps=[float(points.N_rps.min()), float(points.N_rps.max())],
        ),
        check=dict(
            eta_v_vs_author_max_abs=float((points.eta_v - points.author_eta_v).abs().max()),
            eta_ov_vs_author_max_abs=float((points.eta_ov - points.author_eta_comp).abs().max()),
        ),
        environment=dict(CoolProp=CoolProp.__version__, fluid=FLUID),
    )
    (ARCHIVE / "coefficients.json").write_text(json.dumps(payload, indent=2) + "\n")
    print(json.dumps(maps, indent=1))


if __name__ == "__main__":
    main()
