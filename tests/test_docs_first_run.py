"""Execute the first-run and model-picker snippets as a reader would copy them."""

import re
import textwrap
from pathlib import Path

import pytest

from tmhp import OperatingLimitWarning

DOCS = Path(__file__).resolve().parents[1] / "docs/source"


def _examples(text: str) -> list[str]:
    """Extract independently runnable Python blocks, including nested RST containers."""
    return [
        textwrap.dedent(code)
        for code in re.findall(r"^ *\.\. code-block:: python\n\n((?: +[^\n]*\n|\n)+)", text, re.MULTILINE)
    ]


def test_first_run_output_matches_both_the_plot_and_the_transcript(capsys):
    """The printed values, chart and thermostat warning describe the same solved point."""
    home = (DOCS / "index.rst").read_text(encoding="utf-8")
    guide = (DOCS / "getting-started/quickstart.rst").read_text(encoding="utf-8")
    assert "first-point.inc" in home and "first-point.inc" in guide
    (code,) = _examples((DOCS / "getting-started/first-point.inc").read_text(encoding="utf-8"))
    scope = {}
    with pytest.warns(OperatingLimitWarning, match=r"R32.*58\.0 °C.*53\.0 °C"):
        exec(code, scope)
    row = scope["result"]
    assert row["failure_reason"] == "none"
    assert row["capacity_clamped"] is None
    assert row["T_tank_w [°C]"] == 55 and row["T0 [°C]"] == 5
    assert row["Q_ref_tank [W]"] == pytest.approx(8000)
    assert row["cop_sys [-]"] == pytest.approx(2.41, abs=0.005)
    expected = capsys.readouterr().out.splitlines()
    assert len(expected) == 2
    for line in expected:
        assert line in guide and line in re.sub(r"<[^>]+>", "", home)
    assert f"{row['E_tot [W]'] / 1000:.2f} kW" in home
    assert f"{row['E_tot [W]'] / row['Q_ref_tank [W]']:.1%}" in home


def test_model_picker_covers_each_released_source_and_load():
    """All seven supported choices run without clipping and use the documented load sign."""
    pages = (DOCS / "models/index.rst").read_text(encoding="utf-8")
    examples = _examples(pages)
    assert len(examples) == 7
    expected = {
        ("AirSourceHeatPumpBoiler", "heating"),
        ("GroundSourceHeatPumpBoiler", "heating"),
        ("WaterSourceHeatPumpBoiler", "heating"),
        ("AirSourceHeatPump", "heating"),
        ("GroundSourceHeatPump", "heating"),
        ("AirSourceHeatPump", "cooling"),
        ("GroundSourceHeatPump", "cooling"),
    }
    for example in examples:
        scope = {}
        exec(example, scope)
        model = type(scope["model"]).__name__
        row = scope["result"]
        assert row["failure_reason"] == "none" and row["capacity_clamped"] is None
        assert row["cop_sys [-]"] > 0
        expected.remove((model, row["mode"]))
    assert not expected
