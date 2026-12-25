"""The fan-flow section of the air-to-air model page states what the least-power search is worth.

The model has no fan controller: it runs each fan at the flow of least total
power. The page (``docs/source/concepts/models/ashp.rst``, "Fan flows") and the scope
table quote the COP with the fans held instead; these tests keep those
figures the model's.
"""

from __future__ import annotations

import re
import warnings
from pathlib import Path

import pytest

from tmhp import AirSourceHeatPump

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"
#: (label on the page, load [W] (cooling positive), outdoor [degC], room [degC])
CASES = (
    ("Cooling 2 kW", 2000.0, 35.0, 27.0),
    ("Heating 2 kW", -2000.0, 7.0, 20.0),
    ("Cooling 4 kW", 4000.0, 35.0, 27.0),
    ("Heating 4 kW", -4000.0, 7.0, 20.0),
)


HALF = "Indoor fan held at 50 %"
DELIVERED = "delivered at nameplate request, indoor fan at 50 % [kW]"


def _build(**kwargs) -> AirSourceHeatPump:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return AirSourceHeatPump(**kwargs)


@pytest.fixture(scope="module")
def cop() -> dict[str, list[float]]:
    base = _build()
    indoor, outdoor = base.dV_iu_fan_a_max, base.dV_ou_fan_a_max
    models = {
        "Least power (the model)": base,
        "Indoor fan held at 70 % of its largest flow": _build(
            dV_iu_fan_a_min=0.7 * indoor, dV_iu_fan_a_max=0.7 * indoor
        ),
        "Indoor fan held at 50 %": _build(dV_iu_fan_a_min=0.5 * indoor, dV_iu_fan_a_max=0.5 * indoor),
        "Both fans held at their largest flow": _build(
            dV_iu_fan_a_min=indoor, dV_iu_fan_a_max=indoor, dV_ou_fan_a_min=outdoor, dV_ou_fan_a_max=outdoor
        ),
    }
    table: dict[str, list[float]] = {}
    for name, model in models.items():
        rows = [
            model.analyze_steady(Q_r_iu=load, T0=T0, T_a_room=room, return_dict=True, verbose=False)
            for _, load, T0, room in CASES
        ]
        assert all(row["failure_reason"] == "none" for row in rows)
        if name == HALF:
            # Half the indoor flow does not carry the nameplate in heating: the page says what it delivers instead.
            assert [row["Q_unmet [W]"] > 0.0 for row in rows] == [False, False, False, True]
            table[DELIVERED] = [abs(float(rows[3]["Q_ref_iu [W]"])) / 1000.0]
        else:
            assert all(row["Q_unmet [W]"] == 0.0 for row in rows), name
        table[name] = [float(row["cop_sys [-]"]) for row in rows]
    return table


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def test_the_table_is_what_the_model_gives(cop) -> None:
    page = (DOCS / "concepts" / "models" / "ashp.rst").read_text()
    header = "".join(f"     - {label}\n" for label, *_ in CASES)
    assert "   * - Fan flows\n" + header in page.replace("\u00a0", " ")
    (delivered,) = cop.pop(DELIVERED)
    for name, values in cop.items():
        row = f"   * - {name}\n" + "".join(f"     - {value:.2f}\n" for value in values)
        assert row in page, f"ashp.rst, 'System COP by fan flow': {name} should read {[f'{v:.2f}' for v in values]}"
    assert (
        "the unit no longer carries its nameplate in heating: its coil gives "
        f"{delivered:.2f} kW (refrigerant side), and the figure in that row is at that duty"
    ) in _flat(page)
    scope = _flat((DOCS / "concepts" / "scope-and-limits.rst").read_text())
    assert f"which the unit then falls {(1.0 - delivered / 4.0) * 100.0:.1f} % short of in heating" in scope
    cop[DELIVERED] = [delivered]


def test_the_search_runs_the_indoor_fan_flat_out_and_the_losses_quoted_are_the_models(cop) -> None:
    base = _build()
    largest = base.dV_iu_fan_a_max
    at_largest = _build(dV_iu_fan_a_min=largest, dV_iu_fan_a_max=largest)
    page = _flat((DOCS / "concepts" / "models" / "ashp.rst").read_text())
    outdoor, indoor = {}, {}
    for label, load, T0, room in CASES:
        row = base.analyze_steady(Q_r_iu=load, T0=T0, T_a_room=room, return_dict=True, verbose=False)
        indoor[label] = float(row["dV_iu_a [m3/s]"])
        outdoor[label] = float(row["dV_ou_a [m3/s]"])
        # Below the largest flow only where the input there is the same, to the tolerance of the search.
        held = at_largest.analyze_steady(Q_r_iu=load, T0=T0, T_a_room=room, return_dict=True, verbose=False)
        assert abs(held["E_tot [W]"] - row["E_tot [W]"]) < SEARCH_TOLERANCE_W, label
    # 'at its largest flow, 0.232 m3/s, in three of the four cases. In heating at 2 kW it stops at 0.229 m3/s'
    below = [label for label, flow in indoor.items() if flow != pytest.approx(largest, rel=1e-4)]
    assert below == ["Heating 2 kW"], indoor
    assert f"indoor fan at its largest flow, {largest:.3f} m³/s, in three of the four cases" in page
    assert f"In heating at 2 kW it stops at {indoor['Heating 2 kW']:.3f} m³/s" in page
    # 'the search slows it with the load ... (0.61 to 0.43 m3/s from nameplate to half load in cooling)'
    assert outdoor["Cooling 2 kW"] < outdoor["Cooling 4 kW"] and outdoor["Heating 2 kW"] < outdoor["Heating 4 kW"]
    assert (
        f"({outdoor['Cooling 4 kW']:.2f} to {outdoor['Cooling 2 kW']:.2f} m³/s from nameplate to half load in cooling)"
    ) in page
    # 'Below that, in heating, ... to 86 % of its largest airflow at 1.5 kW' (Indoor airflow), and it is a saving.
    low = base.analyze_steady(Q_r_iu=-1500.0, T0=7.0, T_a_room=20.0, return_dict=True, verbose=False)
    held = at_largest.analyze_steady(Q_r_iu=-1500.0, T0=7.0, T_a_room=20.0, return_dict=True, verbose=False)
    assert low["capacity_clamped"] is None and held["E_tot [W]"] > low["E_tot [W]"] + SEARCH_TOLERANCE_W
    assert f"to {100.0 * low['dV_iu_a [m3/s]'] / largest:.0f} % of its largest airflow at 1.5 kW" in page
    least, half, full = (cop[k] for k in ("Least power (the model)", HALF, "Both fans held at their largest flow"))
    lower_half = [round((1.0 - b / a) * 100.0) for a, b in zip(least, half, strict=True)]
    lower_full = [round((1.0 - b / a) * 100.0) for a, b in zip(least, full, strict=True)]
    assert (
        f"the COP is {lower_half[0]} % and {lower_half[1]} % lower at half load and "
        f"{lower_half[2]} % and {lower_half[3]} % lower at nameplate load"
    ) in page
    assert f"costs {lower_full[0]} % and {lower_full[1]} % at half load" in page
    # ... "and at most 0.4 % at nameplate load" (in heating; in cooling the search is at full flow itself).
    worst = max(abs(1.0 - b / a) for a, b in zip(least[2:], full[2:], strict=True))
    assert f"and at most {100.0 * worst:.1f} % at nameplate load" in page
    scope = _flat((DOCS / "concepts" / "scope-and-limits.rst").read_text())
    assert (
        f"the COP is {min(lower_half[:2])} to {max(lower_half[:2])} % lower at half load and "
        f"{min(lower_half[2:])} to {max(lower_half[2:])} % lower at nameplate load"
    ) in scope


#: Tolerance of the operating-point search on the total input [W] (``fatol`` of its refinement).
SEARCH_TOLERANCE_W = 0.1


def test_holding_a_fan_does_not_beat_the_search_beyond_its_tolerance() -> None:
    """'The search stops within 0.1 W of that input.' At the same coil duty a held fan never draws less than that."""
    assert "The search stops within 0.1 W of that input" in _flat(
        (DOCS / "concepts" / "models" / "ashp.rst").read_text()
    )
    base = _build()
    indoor, outdoor = base.dV_iu_fan_a_max, base.dV_ou_fan_a_max
    held = {
        "indoor 70 %": _build(dV_iu_fan_a_min=0.7 * indoor, dV_iu_fan_a_max=0.7 * indoor),
        "indoor 50 %": _build(dV_iu_fan_a_min=0.5 * indoor, dV_iu_fan_a_max=0.5 * indoor),
        "outdoor largest": _build(dV_ou_fan_a_min=outdoor, dV_ou_fan_a_max=outdoor),
        "outdoor 60 %": _build(dV_ou_fan_a_min=0.6 * outdoor, dV_ou_fan_a_max=0.6 * outdoor),
        "both largest": _build(
            dV_iu_fan_a_min=indoor, dV_iu_fan_a_max=indoor, dV_ou_fan_a_min=outdoor, dV_ou_fan_a_max=outdoor
        ),
    }
    compared = 0
    for _, load, T0, room in CASES:
        searched = base.analyze_steady(Q_r_iu=load, T0=T0, T_a_room=room, return_dict=True, verbose=False)
        assert searched["Q_unmet [W]"] == 0.0
        for name, model in held.items():
            row = model.analyze_steady(Q_r_iu=load, T0=T0, T_a_room=room, return_dict=True, verbose=False)
            if row["failure_reason"] != "none" or row["Q_unmet [W]"] > 0.0:
                continue  # a held fan that does not carry the duty is not a cheaper way to carry it
            assert row["Q_ref_iu [W]"] == pytest.approx(searched["Q_ref_iu [W]"], rel=1e-9)
            assert row["E_tot [W]"] >= searched["E_tot [W]"] - SEARCH_TOLERANCE_W, (name, load)
            compared += 1
    assert compared >= 19  # every held setting but half the indoor flow at nameplate load in heating
