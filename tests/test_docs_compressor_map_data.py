"""Agreement tests for the compressor-map widget's data (#253).

Contract: ``docs/notes/compressor-map-widget-contract.md`` ("Agreement test").

1. The tracked JSON's version, coefficients, domain and measured points equal the library and ``points.csv``.
2. Regenerating the JSON reproduces the tracked file byte for byte.
3. ``node`` evaluates every check point through the widget's pure evaluator and matches the JSON. The edges the
   evaluator gives for the data domain lie in it, and a tick of the widget is written with all its digits.

Item 3 uses these exports of the widget's ES modules in ``docs/source/_static/js/widgets/``::

    compressor-map-model.js   evaluate(data, PR, N_rps, T_evap_C)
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

from tmhp.compressor_efficiency import COEFFICIENT_VERSION, DOMAIN, MAP_COEFFICIENTS, MAP_TERMS

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_JSON = REPO_ROOT / "docs" / "source" / "_static" / "data" / "compressor-maps.json"
WIDGETS = REPO_ROOT / "docs" / "source" / "_static" / "js" / "widgets"
POINTS_CSV = REPO_ROOT / "validation" / "coefficients" / COEFFICIENT_VERSION / "points.csv"

REQUIRED_NAMED_POINTS = [
    (3.785, 70.0, 0.0),
    (1.5, 70.0, 25.0),
    (1.0, 70.0, 0.0),
    (1.2, 70.0, 0.0),
    (3.0, 15.0, 0.0),
    (3.0, 120.0, 0.0),
    (12.0, 70.0, -30.0),
    (3.0, 70.0, -10.0),
    (3.0, 70.0, 15.0),
]


@pytest.fixture(scope="module")
def data() -> dict:
    return json.loads(DATA_JSON.read_text(encoding="utf-8"))


# --- item 1: the JSON equals the library and points.csv --------------------------------------------------


def test_version_coefficients_and_domain_equal_the_library(data):
    assert data["schema"] == 2
    assert data["coefficient_version"] == COEFFICIENT_VERSION
    assert data["terms"] == gen_compressor_map_data.widget_terms()
    assert {name: len(terms) for name, terms in data["terms"].items()} == {
        name: len(terms) for name, terms in MAP_TERMS.items()
    }
    assert data["coefficients"] == {name: list(values) for name, values in MAP_COEFFICIENTS.items()}
    assert {name: len(values) for name, values in data["coefficients"].items()} == {
        name: len(terms) for name, terms in data["terms"].items()
    }
    assert data["domain"]["N_rps"] == list(DOMAIN.rps_range)
    assert data["domain"]["hull_PR_Te"] == [list(v) for v in DOMAIN.hull_PR_Te.vertices]


def test_measured_points_equal_points_csv(data):
    with POINTS_CSV.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 134
    expected = [
        {
            "id": row["point_id"],
            **{key: float(row[key]) for key in ("T_evap_C", "T_cond_C", "N_rps", "PR", "eta_v", "eta_ov", "f_loss")},
        }
        for row in rows
    ]
    assert data["measured_points"] == expected


def test_peak_is_the_interior_eta_ov_maximum_of_the_data_domain(data):
    from tmhp.compressor_efficiency import map_eta_ov

    peak = data["peak_eta_ov"]
    n_lo, n_hi = DOMAIN.rps_range
    prs = [pr for pr, _ in DOMAIN.hull_PR_Te.vertices]
    assert min(prs) < peak["PR"] < max(prs)
    assert n_lo < peak["N_rps"] < n_hi
    best = map_eta_ov(peak["PR"], peak["N_rps"], 0.0)
    # No neighbouring point on a coarse ring is higher (it is a maximum, not just a stationary point).
    for dpr in (-0.05, 0.0, 0.05):
        for dn in (-0.5, 0.0, 0.5):
            assert map_eta_ov(peak["PR"] + dpr, peak["N_rps"] + dn, 0.0) <= best + 1e-12


def test_check_points_cover_the_contract_cases_and_equal_the_library(data):
    points = data["check_points"]
    keys = {(p["PR"], p["N_rps"], p["T_evap_C"]) for p in points}
    for case in REQUIRED_NAMED_POINTS:
        assert case in keys, case
    vertices = {(pr, t) for pr, t in DOMAIN.hull_PR_Te.vertices}
    assert any((p["PR"], p["T_evap_C"]) in vertices and p["in_domain"] for p in points), "a hull vertex, inside"
    grid = [p for p in points if 1.3 <= p["PR"] <= 12 and 15 <= p["N_rps"] <= 120 and -30 <= p["T_evap_C"] <= 25]
    assert len(grid) - len(REQUIRED_NAMED_POINTS) >= 20
    for p in points:
        assert p == gen_compressor_map_data.check_point(p["PR"], p["N_rps"], p["T_evap_C"])
    by_case = {(p["PR"], p["N_rps"], p["T_evap_C"]): p for p in points}
    assert by_case[(1.5, 70.0, 25.0)]["eta_v"] > 1.0
    assert by_case[(1.2, 70.0, 0.0)]["in_domain"] is False
    assert by_case[(3.0, 15.0, 0.0)]["in_domain"] is False
    assert by_case[(3.0, 120.0, 0.0)]["in_domain"] is False
    assert by_case[(3.785, 70.0, 0.0)]["in_domain"] is True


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


def _close(got, want) -> bool:
    if want is None or got is None:
        return want is None and got is None
    return math.isfinite(got) and abs(got - want) <= 1e-12 + 1e-9 * abs(want)


def test_js_evaluator_reproduces_the_check_points(data, tmp_path):
    results = _run_js(tmp_path, "print(data.check_points.map((p) => model.evaluate(data, p.PR, p.N_rps, p.T_evap_C)));")
    assert len(results) == len(data["check_points"])

    problems = []
    for point, got in zip(data["check_points"], results, strict=True):
        label = (point["PR"], point["N_rps"], point["T_evap_C"])
        if got.get("in_domain") != point["in_domain"]:
            problems.append(f"{label}: in_domain {got.get('in_domain')!r} != {point['in_domain']!r}")
        problems += [
            f"{label}: {key} {got.get(key)!r} != {point[key]!r}"
            for key in _NUMERIC
            if not _close(got.get(key), point[key])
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
