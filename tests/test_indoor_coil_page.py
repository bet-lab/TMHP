"""The charts of docs/source/validation/indoor-coil.rst, and what their alternative texts and the text beside them say.

``test_wet_coil_shr_study.py`` and ``test_indoor_ua_wet_coil_study.py`` hold the folded text and the tables to
the two studies; this file holds the charts and the open text to the same results.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "source" / "validation" / "indoor-coil.rst"
RESULTS = ROOT / "validation" / "results"
SIZES = [2.0, 2.5, 3.5, 4.2, 5.0]


def _figure(name: str) -> dict:
    return json.loads((ROOT / f"docs/source/_static/data/figures/{name}.json").read_text(encoding="utf-8"))


def _lines(name: str) -> dict[tuple[str, int, int], dict[float, float]]:
    """(series name, panel, option of the switch) -> x -> y."""
    return {
        (s["name"], s.get("panel", 0), s.get("when", [0])[0]): dict(zip(s["x"], s["y"], strict=True))
        for s in _figure(name)["series"]
    }


def _flat() -> str:
    return " ".join(PAGE.read_text(encoding="utf-8").split())


def _alt(chart: str) -> str:
    match = re.search(rf"^    :name: {chart}\n    :alt: (.*)$", PAGE.read_text(encoding="utf-8"), flags=re.M)
    assert match, chart
    return match.group(1)


def _signed(value: float) -> str:
    return f"{value:+.1f}".replace("-", "−")


@pytest.fixture(scope="module")
def units() -> pd.DataFrame:
    rows = pd.read_csv(RESULTS / "wet_coil_shr_once" / "shr_by_unit.csv")
    sizes = pd.read_csv(RESULTS / "summary.csv")[["slug", "nominal_kW"]]
    rows = rows.merge(sizes, on="slug").set_index("nominal_kW").sort_index()
    assert list(rows.index) == SIZES
    return rows


def test_ratio_chart_draws_the_study_and_the_text_quotes_it(units: pd.DataFrame) -> None:
    lines = _lines("indoor-coil-shr")
    dry, wet = lines["Dry coil", 1, 0], lines["Wet coil", 1, 0]
    catalogue, model = lines["Catalogue", 0, 0], lines["Wet coil", 0, 0]
    assert dry == pytest.approx(units.cop_bias_pct_dry.to_dict(), abs=1e-3)
    assert wet == pytest.approx(units.cop_bias_pct_wet.to_dict(), abs=1e-3)
    assert catalogue == pytest.approx(units.shr_catalog.to_dict(), abs=1e-3)
    assert model == pytest.approx(units.shr_model_wet.to_dict(), abs=1e-3)
    assert (
        f"The catalogue falls from {catalogue[2.0]:.2f} at 2.0 kW to {catalogue[5.0]:.2f} at 5.0 kW and the wet coil "
        f"from {model[2.0]:.2f} to {model[5.0]:.2f}. Lower plot, COP bias. The dry coil runs from {_signed(dry[2.0])} "
        f"to {_signed(dry[5.0])} % and the wet coil from {_signed(wet[2.0])} to {_signed(wet[5.0])} %."
    ) in _alt("indoor-coil-shr-chart")
    # "it dries the air too much in the smallest unit and too little in the largest"
    assert model[2.0] < catalogue[2.0] and model[5.0] > catalogue[5.0]
    # "The COP bias rises with the size of the unit for either coil, and more with the wet one."
    for line in (dry, wet):
        assert list(line.values()) == sorted(line.values())
    assert wet[5.0] - wet[2.0] > dry[5.0] - dry[2.0]
    points = units.points
    assert set(points) == {36}
    mean = lambda column: float((units[column] * points).sum() / points.sum())  # noqa: E731
    flat = _flat()
    assert f"and lie {-mean('cop_bias_pct_wet'):.1f} % below the Daikin catalogues on average" in flat
    assert f"A dry coil lies {-mean('cop_bias_pct_dry'):.1f} % below the catalogues." in flat
    assert (
        f"the bias is {_signed(mean('cop_bias_pct_wet'))} %, from {_signed(wet[2.0])} % for the smallest unit to "
        f"{_signed(wet[5.0])} % for the largest"
    ) in flat


def test_conductance_chart_draws_the_study_and_the_text_quotes_it() -> None:
    lines = _lines("indoor-coil-conductance")
    default, implied = lines["Default", 0, 0], lines["Catalogue", 0, 0]
    study = pd.read_csv(RESULTS / "indoor_ua_wet_coil_once" / "ua_by_unit.csv").set_index("nominal_kW")
    assert default == pytest.approx(study.UA_shipped_W_K.to_dict(), abs=0.1)
    assert implied == pytest.approx(study.UA_W_K.to_dict(), abs=0.1)
    assert (
        f"The default rises from {default[2.0]:.0f} to {default[5.0]:.0f} W/K. The conductance that the catalogue "
        f"implies stays between {min(implied.values()):.0f} and {max(implied.values()):.0f} W/K."
    ) in _alt("indoor-coil-conductance-chart")
    short = sorted(100.0 * (1.0 - default[size] / implied[size]) for size in (2.0, 2.5))
    assert (
        f"For the two smallest units the default is {short[0]:.0f} to {short[1]:.0f} % below the implied value; for "
        f"the 5.0 kW unit it is {default[5.0] / implied[5.0]:.1f} times the implied value."
    ) in _flat()


def test_scan_chart_supports_what_the_text_says() -> None:
    lines = _lines("indoor-coil-scan")
    wet, dry, heat = (lines[name, 0, 0] for name in ("Cooling, wet coil", "Cooling, dry coil", "Heating"))
    assert (
        f"the wet-coil cooling bias goes from {_signed(wet[0.5])} % at half the default to {_signed(wet[10.0])} % at ten "
        f"times it, the dry-coil bias from {_signed(dry[0.5])} to {_signed(dry[10.0])} % and the heating bias from "
        f"{_signed(heat[0.5])} to {_signed(heat[10.0])} %"
    ) in _alt("indoor-coil-scan-chart")
    for (name, _, option), line in lines.items():
        # "A larger coil raises the COP, but above about three times the default it adds almost nothing."
        values = list(line.values())
        assert values[0] < values[-1] and abs(line[10.0] - line[3.0]) < 0.5, (name, option)
    # "At every multiple the smallest unit stays low and the largest, with the wet coil, stays high."
    for name in ("Cooling, wet coil", "Cooling, dry coil", "Heating"):
        assert max(lines[name, 0, 1].values()) < 0.0
    assert min(lines["Cooling, wet coil", 0, 5].values()) > 0.0
