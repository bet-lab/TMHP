"""Emit the compressor-efficiency-map widget's data from the library (#253).

Every number comes from ``tmhp.compressor_efficiency`` (coefficients, version, data domain, map
functions), from ``tmhp.refrigerant.compression_state`` (the discharge pressure and the compression
work the overall efficiency is evaluated at) or from the measured ``points.csv`` of that coefficient
version; nothing is retyped here. The widget evaluates the maps in JavaScript from the same
coefficients, so the file also carries ``check_points`` the library evaluated:
``tests/test_docs_compressor_map_data.py`` makes the JS evaluator reproduce them. The data and
evaluation contract is ``docs/notes/compressor-map-widget-contract.md``.

The output is deterministic (no timestamps, no commit hashes) so the tracked JSON can be diffed.
Numbers that come out of CoolProp are written with ten significant digits, so the file does not
depend on the last bits of the mathematics library of the machine.
"""

from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Any

import CoolProp.CoolProp as CP
import numpy as np
from scipy.optimize import minimize_scalar

from scripts.data._common import write_json
from tmhp.compressor_efficiency import (
    COEFFICIENT_VERSION,
    DOMAIN,
    MAP_COEFFICIENTS,
    MAP_TERMS,
    N_REF_RPS,
    map_eta_ov,
    map_eta_v,
    map_f_loss,
)
from tmhp.refrigerant import compression_state

REPO_ROOT = Path(__file__).resolve().parents[2]
POINTS_CSV = REPO_ROOT / "validation" / "coefficients" / COEFFICIENT_VERSION / "points.csv"
OUTPUT = "compressor-maps.json"

SCHEMA = 3

VARIABLES = {
    "PR": "pressure ratio r_p = P_cmp,out / P_cmp,in",
    "n": "shaft speed over N_ref_rps",
    "p_c": "discharge pressure [bar]",
    "w": "isentropic compression work of 1 m3 of suction gas, rho_1 (h_2s - h_1) [bar; 1 bar = 100 kJ/m3]",
}
#: What each map does with the sum ``S`` of its coefficients times its terms.
FORMS = {"eta_ov": "w / S", "eta_v": "S", "f_loss": "S"}

SOURCES = {
    "data": "ossorio_thesis_appendix1",
    "same_tests": "ossorio_navarro_2023",
    "published_correlations": "ossorio_2024",
}

#: The refrigerants the widget offers: the one of the tests, and the one of most catalogue machines.
REFRIGERANTS = ("R290", "R32")
MEASURED_REFRIGERANT = "R290"
#: Suction superheat [K] of the states, the default of the heat-pump models.
SUPERHEAT_K = 5.0
#: The whole degrees of the widget's slider: the states are given at these, with nothing between them.
T_EVAP_C = tuple(range(-30, 26))
#: The highest pressure ratio the work is given at; less where the discharge pressure would reach the critical one.
PR_MAX = 14.0
#: Number of Chebyshev points in ln r_p, from 1 to that ratio, the work is given at.
WORK_NODES = 16

# The cases the contract names, in its order: (refrigerant, PR, N [rev/s], T_evap [degC]).
NAMED_CHECK_POINTS = [
    ("R290", 3.0, 70.0, 0.0),  # a common heating point
    ("R32", 3.0, 70.0, 0.0),  # the same for another refrigerant: only eta_ov differs
    ("R290", 1.0, 70.0, 0.0),  # no compression: eta_ov has no value
    ("R290", 1.2, 70.0, 0.0),  # inside the speed range, outside the hull
    ("R290", 3.0, 15.0, 0.0),  # below 30 rev/s
    ("R290", 3.0, 120.0, 0.0),  # above 110 rev/s
    ("R290", 12.0, 70.0, -30.0),  # high lift near the hull edge
    ("R290", 3.0, 70.0, -10.0),  # the T_evap effect the page quotes
    ("R290", 3.0, 70.0, 15.0),
]
# The further grid, across PR 1.3-12, N 15-120, T_evap -30...25.
GRID_PR = (1.3, 2.5, 4.0, 7.0, 12.0)
GRID_N = (15.0, 40.0, 70.0, 120.0)
GRID_T = (-30.0, -5.0, 25.0)


def _ten_digits(value: float) -> float:
    """``value`` with ten significant digits."""
    return float(f"{value:.10g}")


def saturation_pressure(refrigerant: str, T_evap_C: float) -> float:
    """Evaporating pressure [Pa]."""
    return float(CP.PropsSI("P", "T", T_evap_C + 273.15, "Q", 1, refrigerant))


def critical_pressure(refrigerant: str) -> float:
    """Critical pressure [Pa]: above it there is no condensing temperature."""
    return float(CP.PropsSI("Pcrit", refrigerant))


def _hull_vertices() -> list[list[float]]:
    return [[float(pr), float(t)] for pr, t in DOMAIN.hull_PR_Te.vertices]


def _eta_ov(refrigerant: str, PR: float, N_rps: float, T_evap_C: float) -> float | None:
    """The library's overall efficiency, or None without a compression or at a discharge pressure above critical."""
    if not 1.0 < PR <= highest_ratio(refrigerant, T_evap_C):
        return None
    P_discharge, work = compression_state(refrigerant, T_evap_C, PR, SUPERHEAT_K)
    return map_eta_ov(work, P_discharge, N_rps)


def check_point(refrigerant: str, PR: float, N_rps: float, T_evap_C: float) -> dict[str, Any]:
    """One point evaluated by the library: the raw map values, before the range rule."""
    eta_ov = _eta_ov(refrigerant, PR, N_rps, T_evap_C)
    return {
        "refrigerant": refrigerant,
        "PR": PR,
        "N_rps": N_rps,
        "T_evap_C": T_evap_C,
        "eta_v": map_eta_v(PR, N_rps),
        "eta_ov": None if eta_ov is None else _ten_digits(eta_ov),
        "f_loss": map_f_loss(PR, N_rps),
        "in_domain": DOMAIN.contains(PR, N_rps, T_evap_C),
    }


def build_check_points() -> list[dict[str, Any]]:
    cases = list(NAMED_CHECK_POINTS)
    # The hull vertex at a whole degree: the boundary counts as inside. N is mid-range so only the hull decides.
    pr_v, t_v = next(v for v in DOMAIN.hull_PR_Te.vertices if v[1] in T_EVAP_C)
    cases.append(("R290", float(pr_v), 70.0, float(t_v)))
    cases += [(ref, pr, n, t) for ref in REFRIGERANTS for pr in GRID_PR for n in GRID_N for t in GRID_T]
    return [check_point(*case) for case in cases]


def highest_ratio(refrigerant: str, T_evap_C: float) -> float:
    """The highest pressure ratio a state is given at: PR_MAX, or just below the critical pressure."""
    return _ten_digits(min(PR_MAX, 0.999 * critical_pressure(refrigerant) / saturation_pressure(refrigerant, T_evap_C)))


def work_ratios(top: float) -> list[float]:
    """The pressure ratios of the work table: Chebyshev points (second kind) in ln r_p on [0, ln ``top``]."""
    half = 0.5 * math.log(top)
    return [math.exp(half * (1.0 - math.cos(math.pi * k / (WORK_NODES - 1)))) for k in range(WORK_NODES - 1)] + [top]


def find_peak_eta_ov(refrigerant: str, T_evap_C: float) -> dict[str, float]:
    """The pressure ratio and speed of the highest overall efficiency at one evaporating temperature.

    At a given pressure ratio the map is highest where ``c_pn p_c / n + c_n n^2`` is lowest, which gives the
    speed in closed form; the pressure ratio is then searched up to :func:`highest_ratio`.
    """
    _, _, c_pn, c_n = MAP_COEFFICIENTS["eta_ov"]

    def best(PR: float) -> tuple[float, float]:
        P_discharge, work = compression_state(refrigerant, T_evap_C, PR, SUPERHEAT_K)
        N_rps = N_REF_RPS * (c_pn * P_discharge / 1e5 / (2.0 * c_n)) ** (1.0 / 3.0)
        return map_eta_ov(work, P_discharge, N_rps), N_rps

    grid = np.geomspace(1.05, highest_ratio(refrigerant, T_evap_C), 40)
    i = int(np.argmax([best(float(pr))[0] for pr in grid]))
    if not 0 < i < len(grid) - 1:
        raise SystemExit(f"peak of eta_ov at the edge of the search: {refrigerant}, T_evap={T_evap_C}")
    found = minimize_scalar(lambda pr: -best(pr)[0], bounds=(grid[i - 1], grid[i + 1]), method="bounded")
    return {"PR": round(float(found.x), 3), "N_rps": round(best(float(found.x))[1], 2)}


def refrigerant_states(refrigerant: str) -> dict[str, Any]:
    """What ``eta_ov`` needs of one refrigerant at each whole degree of the slider, and where its peak lies."""
    top, p_evap, work, peaks = [], [], [], []
    for T in map(float, T_EVAP_C):
        top.append(highest_ratio(refrigerant, T))
        p_evap.append(_ten_digits(saturation_pressure(refrigerant, T) / 1e5))
        states = [compression_state(refrigerant, T, pr, SUPERHEAT_K) for pr in work_ratios(top[-1])[1:]]
        work.append([0.0, *(_ten_digits(w / 1e5) for _, w in states)])
        peaks.append(find_peak_eta_ov(refrigerant, T))
    return {"p_evap_bar": p_evap, "PR_max": top, "w_bar": work, "peak_eta_ov": peaks}


def read_measured_points() -> list[dict[str, Any]]:
    with POINTS_CSV.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    numbers = ("T_evap_C", "T_cond_C", "N_rps", "PR", "p_cond_bar", "w_bar", "eta_v", "eta_ov", "f_loss")
    return [{"id": row["point_id"], **{key: float(row[key]) for key in numbers}} for row in rows]


def build_payload() -> dict[str, Any]:
    n_lo, n_hi = DOMAIN.rps_range
    return {
        "schema": SCHEMA,
        "coefficient_version": COEFFICIENT_VERSION,
        "variables": VARIABLES,
        "N_ref_rps": N_REF_RPS,
        "forms": FORMS,
        "terms": {name: list(terms) for name, terms in MAP_TERMS.items()},
        "coefficients": {name: list(values) for name, values in MAP_COEFFICIENTS.items()},
        "domain": {"N_rps": [float(n_lo), float(n_hi)], "hull_PR_Te": _hull_vertices()},
        "states": {
            "superheat_K": SUPERHEAT_K,
            "T_evap_C": list(T_EVAP_C),
            "refrigerants": {ref: refrigerant_states(ref) for ref in REFRIGERANTS},
        },
        "measured_refrigerant": MEASURED_REFRIGERANT,
        "measured_points": read_measured_points(),
        "check_points": build_check_points(),
        "sources": SOURCES,
    }


def main() -> None:
    payload = build_payload()
    path = write_json(OUTPUT, payload, compact=True)
    peaks = {ref: states["peak_eta_ov"][T_EVAP_C.index(0)] for ref, states in payload["states"]["refrigerants"].items()}
    print(
        f"wrote {path}: {len(payload['measured_points'])} measured points, "
        f"{len(payload['check_points'])} check points, peak eta_ov at T_evap 0 degC: {peaks}"
    )


if __name__ == "__main__":
    main()
