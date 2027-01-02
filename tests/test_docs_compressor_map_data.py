"""Agreement tests for the compressor-map widget's data (#253).

Contract: ``docs/notes/compressor-map-widget-contract.md`` ("Agreement test").

1. The tracked JSON's version, coefficients, domain and measured points equal the library and ``points.csv``.
2. Regenerating the JSON reproduces the tracked file byte for byte.
3. ``node`` evaluates every check point through the widget's pure evaluator and matches the JSON. The edges the
   evaluator gives for the data domain lie in it, and a tick of the widget is written with all its digits.

Item 3 uses these exports of the widget's ES modules in ``docs/source/_static/js/widgets/``::

    compressor-map-model.js   stateAt(data, refrigerant, PR, T_evap_C) -> { p_c, w } or null
                              evaluate(data, PR, N_rps, T_evap_C, state)
                                  -> { eta_v, eta_ov, f_loss, in_domain }      // null for a value that does not exist
                              rpRangeAt(data, T_evap_C) -> [low, high] or null
    compressor-map.js         decimalsOf(value) -> number of decimals

``data`` is the parsed JSON. A missing module fails. A missing ``node`` skips locally and fails when ``CI`` is set
(GitHub-hosted Ubuntu runners ship ``node``). The modules are run from a copy beside a ``package.json`` that declares
them ES modules, so any ``node`` with ES modules reads the ``.js`` files.

``scripts/check_docs_ui.py`` looks at the drawn widget.
"""

from __future__ import annotations

import csv
import json
import math
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from scripts.data import _common, gen_compressor_map_data

from tmhp.compressor_efficiency import (
    COEFFICIENT_VERSION,
    DOMAIN,
    MAP_COEFFICIENTS,
    MAP_TERMS,
    N_REF_RPS,
    map_eta_ov,
)
from tmhp.refrigerant import compression_state

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_JSON = REPO_ROOT / "docs" / "source" / "_static" / "data" / "compressor-maps.json"
WIDGETS = REPO_ROOT / "docs" / "source" / "_static" / "js" / "widgets"
POINTS_CSV = REPO_ROOT / "validation" / "coefficients" / COEFFICIENT_VERSION / "points.csv"

REQUIRED_NAMED_POINTS = [
    ("R290", 3.0, 70.0, 0.0),
    ("R32", 3.0, 70.0, 0.0),
    ("R290", 1.0, 70.0, 0.0),
    ("R290", 1.2, 70.0, 0.0),
    ("R290", 3.0, 15.0, 0.0),
    ("R290", 3.0, 120.0, 0.0),
    ("R290", 12.0, 70.0, -30.0),
    ("R290", 3.0, 70.0, -10.0),
    ("R290", 3.0, 70.0, 15.0),
]


@pytest.fixture(scope="module")
def data() -> dict:
    return json.loads(DATA_JSON.read_text(encoding="utf-8"))


# --- item 1: the JSON equals the library and points.csv --------------------------------------------------


def test_version_coefficients_and_domain_equal_the_library(data):
    """The widget draws the maps the library ships."""
    assert data["schema"] == 3
    assert data["coefficient_version"] == COEFFICIENT_VERSION
    assert data["N_ref_rps"] == N_REF_RPS
    assert data["terms"] == {name: list(terms) for name, terms in MAP_TERMS.items()}
    assert data["coefficients"] == {name: list(values) for name, values in MAP_COEFFICIENTS.items()}
    assert data["domain"]["N_rps"] == list(DOMAIN.rps_range)
    assert data["domain"]["hull_PR_Te"] == [list(v) for v in DOMAIN.hull_PR_Te.vertices]


def test_measured_points_equal_points_csv(data):
    """The points the widget shows are the 134 the maps were fitted to, with the states they were fitted at."""
    with POINTS_CSV.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 134
    keys = ("T_evap_C", "T_cond_C", "N_rps", "PR", "p_cond_bar", "w_bar", "eta_v", "eta_ov", "f_loss")
    assert data["measured_points"] == [
        {"id": row["point_id"], **{key: float(row[key]) for key in keys}} for row in rows
    ]


def test_every_pressure_ratio_of_the_data_has_a_state(data):
    """Inside the data domain no refrigerant reaches its critical pressure, so its overall efficiency is drawn."""
    for refrigerant, states in data["states"]["refrigerants"].items():
        for T, top in zip(data["states"]["T_evap_C"], states["PR_max"], strict=True):
            assert not DOMAIN.contains(top, 70.0, float(T)), (refrigerant, T, top)


def test_the_peak_is_the_highest_overall_efficiency(data):
    """No pressure ratio and speed beside the diamond of the map has a higher overall efficiency."""
    for refrigerant, states in data["states"]["refrigerants"].items():
        for T, peak in zip(data["states"]["T_evap_C"][::5], states["peak_eta_ov"][::5], strict=True):

            def at(d_pr: float, d_n: float, gas=refrigerant, T=float(T), peak=peak) -> float:
                P_discharge, work = compression_state(gas, T, peak["PR"] + d_pr)
                return map_eta_ov(work, P_discharge, peak["N_rps"] + d_n)

            around = [at(d_pr, d_n) for d_pr in (-0.05, 0.0, 0.05) for d_n in (-1.0, 0.0, 1.0) if d_pr or d_n]
            assert at(0.0, 0.0) > max(around), (refrigerant, T, peak)


def test_check_points_cover_the_contract_cases_and_equal_the_library(data):
    """The points the JavaScript is checked at are the contract's, with the values the library gives now."""
    points = data["check_points"]
    by_case = {(p["refrigerant"], p["PR"], p["N_rps"], p["T_evap_C"]): p for p in points}
    for case in REQUIRED_NAMED_POINTS:
        assert case in by_case, case
    vertices = {(pr, t) for pr, t in DOMAIN.hull_PR_Te.vertices}
    assert any((p["PR"], p["T_evap_C"]) in vertices and p["in_domain"] for p in points), "a hull vertex, inside"
    for refrigerant in data["states"]["refrigerants"]:
        assert sum(p["refrigerant"] == refrigerant for p in points) >= 20 + 1
    for case, p in by_case.items():
        assert p == gen_compressor_map_data.check_point(*case)
    r290, r32 = by_case[("R290", 3.0, 70.0, 0.0)], by_case[("R32", 3.0, 70.0, 0.0)]
    assert (r290["eta_v"], r290["f_loss"]) == (r32["eta_v"], r32["f_loss"])
    assert r290["eta_ov"] != r32["eta_ov"]
    assert by_case[("R290", 1.0, 70.0, 0.0)]["eta_ov"] is None
    assert by_case[("R290", 1.2, 70.0, 0.0)]["in_domain"] is False
    assert by_case[("R290", 3.0, 15.0, 0.0)]["in_domain"] is False
    assert by_case[("R290", 3.0, 120.0, 0.0)]["in_domain"] is False
    assert r290["in_domain"] is True


# --- item 2: regeneration is byte-identical --------------------------------------------------------------


def test_regenerating_reproduces_the_tracked_file_byte_for_byte(tmp_path, monkeypatch):
    monkeypatch.setattr(_common, "DATA_DIR", tmp_path)
    gen_compressor_map_data.main()
    assert (tmp_path / "compressor-maps.json").read_bytes() == DATA_JSON.read_bytes()


# --- item 3: the JS evaluator reproduces the check points ------------------------------------------------

_NUMERIC = ("eta_v", "eta_ov", "f_loss")


def _run_js(folder: Path, body: str) -> Any:
    """What ``body``, a script that can use ``data`` and the modules ``model`` and ``widget``, hands to ``print``."""
    for name in ("compressor-map-model.js", "compressor-map.js"):
        assert (WIDGETS / name).exists(), f"{name} is missing: the widget cannot evaluate the maps"
        shutil.copyfile(WIDGETS / name, folder / name)
    (folder / "package.json").write_text('{"type": "module"}', encoding="utf-8")
    shutil.copyfile(DATA_JSON, folder / "data.json")
    (folder / "run.js").write_text(
        'import { readFileSync } from "node:fs";\n'
        'import * as model from "./compressor-map-model.js";\n'
        'import * as widget from "./compressor-map.js";\n'
        'const data = JSON.parse(readFileSync(new URL("data.json", import.meta.url), "utf8"));\n'
        "const print = (value) => process.stdout.write(JSON.stringify(value));\n" + body,
        encoding="utf-8",
    )
    node = shutil.which("node")
    if node is None:
        message = "node not found (needed to run the modules of the compressor-map widget)"
        if os.environ.get("CI"):
            pytest.fail(message)
        pytest.skip(message)
    run = subprocess.run([node, "run.js"], cwd=folder, capture_output=True, text=True, timeout=60, check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


#: Largest relative difference allowed: ``eta_ov`` reads the compression work from a table.
_RTOL = {"eta_v": 1e-9, "eta_ov": 1e-6, "f_loss": 1e-9}


def _close(got, want, rtol: float) -> bool:
    """Whether two values agree; a missing value agrees with a missing value only."""
    if want is None or got is None:
        return want is None and got is None
    return math.isfinite(got) and abs(got - want) <= 1e-12 + rtol * abs(want)


def test_js_evaluator_reproduces_the_check_points(data, tmp_path):
    """Every value the widget shows is the library's."""
    results = _run_js(
        tmp_path,
        "print(data.check_points.map((p) => model.evaluate(data, p.PR, p.N_rps, p.T_evap_C,"
        " model.stateAt(data, p.refrigerant, p.PR, p.T_evap_C))));",
    )
    assert len(results) == len(data["check_points"])

    problems = []
    for point, got in zip(data["check_points"], results, strict=True):
        label = (point["refrigerant"], point["PR"], point["N_rps"], point["T_evap_C"])
        if got.get("in_domain") != point["in_domain"]:
            problems.append(f"{label}: in_domain {got.get('in_domain')!r} != {point['in_domain']!r}")
        problems += [
            f"{label}: {key} {got.get(key)!r} != {point[key]!r}"
            for key in _NUMERIC
            if not _close(got.get(key), point[key], _RTOL[key])
        ]
    assert not problems, "\n".join(problems)


def test_the_edges_of_the_data_domain_lie_in_it(tmp_path):
    """The table of the widget lists both edges at the slider's temperature: they are the boundary, so inside."""
    temperatures = [t / 2 for t in range(-60, 51)]  # the slider goes in whole degrees from -30 to 25
    edges = _run_js(tmp_path, f"print({temperatures}.map((T) => model.rpRangeAt(data, T)));")
    outside = [
        (t, pr) for t, pair in zip(temperatures, edges, strict=True) for pr in pair if not DOMAIN.contains(pr, 70.0, t)
    ]
    assert not outside, f"{len(outside)} edges outside the domain: {outside[:5]}"
    for t, (low, high) in zip(temperatures, edges, strict=True):
        assert not DOMAIN.contains(low * (1 - 1e-9), 70.0, t), (t, low)
        assert not DOMAIN.contains(high * (1 + 1e-9), 70.0, t), (t, high)


def test_a_tick_is_written_with_all_its_digits(tmp_path):
    """0.125, a contour of the heat-loss share, is not written 0.13."""
    steps = (0.001, 0.002, 0.0025, 0.005, 0.01, 0.02, 0.025, 0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5, 10)
    ticks = [round(step * k, 6) for step in steps for k in range(1, 12)]
    decimals = _run_js(tmp_path, f"print({ticks}.map(widget.decimalsOf));")
    wrong = [
        (tick, d) for tick, d in zip(ticks, decimals, strict=True) if d != len(f"{tick:.6f}".rstrip("0").split(".")[1])
    ]
    assert not wrong, wrong
