"""Execute the first-run and model-picker snippets as a reader would copy them."""

import json
import re
import textwrap
import warnings
from pathlib import Path

import pytest

from tmhp import OperatingLimitWarning

DOCS = Path(__file__).resolve().parents[1] / "docs/source"


def _examples(text: str, language: str = "python") -> list[str]:
    """Extract code and transcripts, including nested RST containers."""
    return [
        textwrap.dedent(code).rstrip()
        for code in re.findall(
            rf"^ *\.\. code-block:: {language}\n(?: +:[^\n]*\n)*\n((?: +[^\n]*\n|\n)+)", text, re.MULTILINE
        )
    ]


def _first_point() -> dict:
    """Run the shared example, which uses the default refrigerant and warns of nothing, and keep its namespace."""
    (code,) = _examples((DOCS / "getting-started/first-point.inc").read_text(encoding="utf-8"))
    scope: dict = {}
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        exec(code, scope)
    return scope


def test_first_run_output_matches_the_text_the_drawing_and_the_transcript(capsys):
    """The home page, the quick start and the drawing on both describe the point the code solves."""
    home = (DOCS / "index.rst").read_text(encoding="utf-8")
    guide = (DOCS / "getting-started/quickstart.rst").read_text(encoding="utf-8")
    assert "first-point.inc" in home and "first-point.inc" in guide
    scope = _first_point()
    row = scope["result"]
    assert scope["model"].ref == "R290" and "ref=" not in (DOCS / "getting-started/first-point.inc").read_text()
    assert "R290 enters the compressor" in home and "R290 leaves the compressor" in guide
    assert "warning" not in home.lower()
    assert row["failure_reason"] == "none"
    assert row["capacity_clamped"] is None
    assert row["T_tank_w [°C]"] == 55 and row["T0 [°C]"] == 5
    assert row["Q_ref_tank [W]"] == pytest.approx(8000)
    assert row["cop_sys [-]"] == pytest.approx(2.48, abs=0.005)
    assert row["cop_ref [-]"] == pytest.approx(row["Q_ref_tank [W]"] / row["E_cmp [W]"])
    assert row["defrost_fraction [-]"] > 0
    output = capsys.readouterr().out.strip()
    assert output == _examples(guide, "text")[0]
    suction = f"{row['T_ref_cmp_in [°C]']:.2f} °C"
    discharge = f"{row['T_ref_cmp_out [°C]']:.2f} °C"
    assert output.splitlines() == [
        f"Suction {suction}",
        f"Discharge {discharge}",
        f"System COP {row['cop_sys [-]']:.2f}",
        f"Heat to tank {row['Q_ref_tank [W]'] / 1000:.2f} kW",
    ]
    assert suction in home and discharge in home
    electricity = f"{row['E_tot [W]'] / 1000:.2f} kW"
    assert electricity in home and electricity in guide
    text = re.sub(r"\s+", " ", home)
    assert f"delivers {row['Q_ref_tank [W]'] / 1000:.2f} kW of heat for {electricity} of electricity" in text
    assert f"a system COP of {row['cop_sys [-]']:.2f}" in text
    assert ".. system-diagram:: first-point\n" in home and ".. system-diagram:: first-point\n" in guide
    examples = json.loads((DOCS / "_static/data/figures/system-examples.json").read_text(encoding="utf-8"))
    drawn = examples["first-point"]
    assert drawn["given"] == {"T0": 5, "T_tank_w": 55, "Q_ref_tank": 8000}
    for key, value in drawn["results"].items():
        assert row[key] == (pytest.approx(value, rel=1e-3) if isinstance(value, float) else value), key


def test_quick_start_reports_seven_states_and_checks_tank_heat(capsys):
    """Reproduce the displayed SI conversions, valve expansion and tank duty from one result."""
    guide = (DOCS / "getting-started/quickstart.rst").read_text(encoding="utf-8")
    states, heat, *_ = _examples(guide)
    scope = _first_point()
    capsys.readouterr()
    row = scope["result"]
    exec(states, scope)
    table = capsys.readouterr().out.strip()
    assert table == _examples(guide, "text")[1]
    for name, unit in zip("TPhs", ("°C", "MPa", "kJ/kg", "kJ/(kg·K)"), strict=True):
        assert f"**{name}** ({unit})" in guide
    locations = {
        "Suction": "cmp_in",
        "Discharge": "cmp_out",
        "Cond. vap": "cond_sat_v",
        "Cond. liq": "cond_sat_l",
        "Valve in": "exp_in",
        "Valve out": "exp_out",
        "Evap. vap": "evap_sat",
    }
    header, *lines = table.splitlines()
    assert header.split() == ["Point", "T", "P", "h", "s"]
    for line, (name, key) in zip(lines, locations.items(), strict=True):
        label, t, p, h, s = line.rsplit(maxsplit=4)
        assert label == name
        assert float(t) == pytest.approx(row[f"T_ref_{key} [°C]"], abs=0.005)
        assert float(p) * 1e6 == pytest.approx(row[f"P_ref_{key} [Pa]"], abs=500)
        assert float(h) * 1000 == pytest.approx(row[f"h_ref_{key} [J/kg]"], abs=5)
        assert float(s) * 1000 == pytest.approx(row[f"s_ref_{key} [J/(kg·K)]"], abs=0.5)
    assert row["h_ref_exp_in [J/kg]"] == pytest.approx(row["h_ref_exp_out [J/kg]"])
    assert row["P_ref_exp_in [Pa]"] > row["P_ref_exp_out [Pa]"]
    exec(heat, scope)
    assert capsys.readouterr().out.splitlines() == ["8000 W", "8000 W"]
    assert row["m_dot_ref [kg/s]"] * (row["h_ref_cmp_out [J/kg]"] - row["h_ref_exp_in [J/kg]"]) == pytest.approx(
        row["Q_ref_tank [W]"]
    )


def test_quick_start_reduces_exchanger_conductance_at_fixed_duty(capsys):
    """The smaller exchanger changes discharge temperature, COP and warning at the same load."""
    guide = (DOCS / "getting-started/quickstart.rst").read_text(encoding="utf-8")
    scope = _first_point()
    capsys.readouterr()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        exec(_examples(guide)[2], scope)
    trial = scope["trial"]
    assert trial["failure_reason"] == "none" and trial["capacity_clamped"] is None
    assert round(scope["result"]["UA_tank_hx [W/K]"]) == 3749
    assert trial["UA_tank_hx [W/K]"] == 3000
    for key in ("T0 [°C]", "T_tank_w [°C]", "Q_request [W]", "Q_ref_tank [W]"):
        assert trial[key] == pytest.approx(scope["result"][key])
    temp = f"{trial['T_ref_cmp_out [°C]']:.2f} °C"
    cop = f"{trial['cop_sys [-]']:.2f}"
    assert capsys.readouterr().out.splitlines() == [f"Discharge {temp}", f"System COP {cop}"]
    assert temp in guide and cop in guide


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


def test_quick_start_explains_which_refrigerants_shift_the_thermostat():
    """The swap block warns for R32 and R410A only; the shifted range is the one the page states."""
    guide = (DOCS / "getting-started/quickstart.rst").read_text(encoding="utf-8")
    swap = _examples(guide)[3]
    refs = re.findall(r'AirSourceHeatPumpBoiler\(ref="([^"]+)"\)', swap)
    assert refs == ["R32", "R410A", "R134a"]
    section = guide.split("Why R32 and R410A warn\n")[1].split("\n====")[0]
    low, high = (int(t) for t in re.search(r"to about \*\*(\d+)–(\d+) °C\*\*", section).groups())
    from tmhp import AirSourceHeatPumpBoiler

    for ref in refs:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            model = AirSourceHeatPumpBoiler(ref=ref)
        limits = [w for w in caught if issubclass(w.category, OperatingLimitWarning)]
        if ref == "R134a":
            assert not limits
            assert (model.T_tank_w_lower_bound, model.T_tank_w_upper_bound) == (60, 65)
            continue
        assert len(limits) == 1 and ref in str(limits[0].message)
        assert round(model.T_tank_w_lower_bound) == low and round(model.T_tank_w_upper_bound) == high
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", OperatingLimitWarning)
            row = model.analyze_steady(T0=5, T_tank_w=55, Q_ref_tank=8_000)
        assert row["failure_reason"] == "none" and row["capacity_clamped"] is None
        assert row["Q_ref_tank [W]"] == pytest.approx(8000)
    default = AirSourceHeatPumpBoiler()
    assert (default.T_tank_w_lower_bound, default.T_tank_w_upper_bound) == (60, 65)
    assert "R290 and\nR134a keep the 60–65 °C range." in section
