"""The numbers of the compressor and the discharge-limit pages are those of the library and of their charts.

``docs/source/concepts/shared/compressor.rst`` sizes the default machines,
``docs/source/concepts/shared/discharge-limit.rst`` follows an ASHPB whose tank warms and
``docs/source/concepts/compressor-efficiency.rst`` explains the default compressor maps (its COP biases are
held by ``tests/test_validation_docs_alignment.py``). A quoted
figure passes if it is a rounding of the value (:mod:`tests._docs_figures`). The charts' own files are
kept current by ``tests/test_docs_figures.py``; a few of their points are solved again here.
"""

from __future__ import annotations

import json
import re
import warnings
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import tmhp
from tests._docs_figures import flat, quotes, sentence, value

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"
RESULTS = DOCS.parents[1] / "validation" / "results"


def _page(name: str) -> str:
    return (DOCS / "concepts" / "shared" / f"{name}.rst").read_text(encoding="utf-8")


def _figure(name: str) -> dict[str, Any]:
    return json.loads((DOCS / "_static" / "data" / "figures" / f"{name}.json").read_text(encoding="utf-8"))


def _boiler(**inputs: Any) -> tmhp.AirSourceHeatPumpBoiler:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)
        return tmhp.AirSourceHeatPumpBoiler(**inputs)


def _steady(model: tmhp.AirSourceHeatPumpBoiler, outdoor: float, tank: float, duty: float) -> dict[str, Any]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)
        return model.analyze_steady(T_tank_w=tank, T0=outdoor, Q_ref_tank=duty)


def _printed(page: str, expression: str) -> str:
    """The value a comment beside ``print(expression)`` gives."""
    found = re.search(rf"print\({re.escape(expression)}\)\s+# (\S+)", page)
    assert found, expression
    return found.group(1)


def test_the_printed_values_of_a_sized_machine() -> None:
    page, hp = _page("compressor"), tmhp.GroundSourceHeatPump(hp_capacity=8000)
    for expression, number in {
        "hp.V_cmp_ref * 1e6": hp.V_cmp_ref * 1e6,
        "hp.rps_rated": hp.rps_rated,
        "hp.m_dot_ref_rated": hp.m_dot_ref_rated,
        "hp.reference_state.cop": hp.reference_state.cop,
    }.items():
        quotes(_printed(page, expression).rstrip(","), number, expression)


def test_the_sizing_chart_is_described_with_its_own_numbers() -> None:
    page, chart = flat(_page("compressor")), _figure("compressor-sizing")
    duty = {s["name"]: dict(zip(s["x"], s["y"], strict=True)) for s in chart["series"] if s["panel"] == 0}
    cop = {s["name"]: dict(zip(s["x"], s["y"], strict=True)) for s in chart["series"] if s["panel"] == 1}
    rated = duty.pop("Rated speed")
    cop.pop("Rated speed")
    small, own, large = duty
    own_speed, least, most, small_speed, large_speed = sentence(
        page,
        f"for displacements of {small.split()[0]}, {own.split()[0]} and {large.split()[0]} cm³ per revolution. The default "
        f"{own} delivers 15 kW at {{}} rev/s, {{}} kW at 15 rev/s and {{}} kW at 120 rev/s. The smaller compressor needs "
        "{} rev/s for 15 kW and the larger one {} rev/s.",
    )
    speeds = sorted(rated, reverse=True)
    for cell, speed in zip((small_speed, own_speed, large_speed), speeds, strict=True):
        quotes(cell, speed, "rated speed")
    quotes(least, duty[own][15.0], "duty at the speed floor")
    quotes(most, duty[own][120.0], "duty at the speed ceiling")
    cells = sentence(page, "With the default displacement the machine of the chart runs from {} to {} kW.")
    assert cells == [least, most]
    cops = sentence(
        page,
        "the three of the chart deliver their 15 kW with a COP of {}, {} and {}, the smallest one with the highest.",
    )
    for cell, name, speed in zip(cops, duty, speeds, strict=True):
        quotes(cell, cop[name][speed], f"COP of {name} at its rated speed")
    assert value(cops[0]) > value(cops[1]) > value(cops[2])
    # The default machine is the one of the library.
    machine = _boiler()
    quotes(own.split()[0], machine.V_cmp_ref * 1e6, "default displacement")
    quotes(own_speed, machine.rps_rated, "default rated speed")


def test_a_small_condenser_is_refused_at_the_rating_point() -> None:
    capacity, lmtd, conductance, reached, limit = sentence(
        _page("compressor"),
        "An {} kW R410A boiler with a rating-point LMTD of {} K in the condenser (``LMTD_tank_hx_rated``, {} W/K) "
        "condenses at {} °C at W55, above the {} °C limit of R410A.",
    )
    quotes(conductance, 1000 * value(capacity) / value(lmtd), "conductance of the small condenser")
    with pytest.raises(tmhp.reference_state.ReferenceStateError) as refused, warnings.catch_warnings():
        warnings.simplefilter("ignore", tmhp.OperatingLimitWarning)
        tmhp.AirSourceHeatPumpBoiler(ref="R410A", hp_capacity=1000 * value(capacity), LMTD_tank_hx_rated=value(lmtd))
    message = str(refused.value)
    assert reached in message and limit in message and message.startswith("reference_capacity_inconsistent")


# ---------------------------------------------------------------------------
# Discharge limit
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def r32() -> tmhp.AirSourceHeatPumpBoiler:
    return _boiler(ref="R32")


def test_the_steps_are_described_with_the_numbers_of_the_chart() -> None:
    page, chart = _page("discharge-limit"), _figure("discharge-steps")
    rows = {(row[0], row[1]): row[2:] for row in chart["table"]["rows"]}
    limit, first, second, third, off = sentence(
        page,
        "With R717 at 0 °C outdoor air the discharge gas stays at {} °C: the superheat falls to zero between {} and {} °C, "
        "the suction quality falls to 0.9 up to {} °C, then the duty falls, and above {} °C the unit is off.",
    )
    superheat, wet, smaller, held, off_above = rows["R717", "0"]
    for cell, number in ((first, superheat), (second, wet), (third, smaller), (off, off_above)):
        quotes(cell, number, "tank temperature of a step")
    assert held == "discharge temperature"
    machine = _boiler(ref="R717")
    assert value(limit) == machine.T_dis_max
    # Between the edges the chart names, the library is in the step the page describes.
    drier, wetter, less = (
        _steady(machine, 0.0, t, 15000.0) for t in (value(first) + 1, value(second) + 9, value(third) + 4)
    )
    assert drier["discharge_control"] and drier["x_ref_cmp_in [-]"] == 1.0
    assert wetter["x_ref_cmp_in [-]"] < 1.0 and wetter["capacity_clamped"] is None
    assert less["x_ref_cmp_in [-]"] == pytest.approx(machine.x_suction_min, abs=1e-3)
    assert less["capacity_clamped"] == "max" and less["capacity_binding"] == "discharge_temperature"
    assert less["T_ref_cmp_out [°C]"] == pytest.approx(machine.T_dis_max, abs=0.05)
    assert not _steady(machine, 0.0, value(off) + 1, 15000.0)["hp_is_on"]
    # R32 needs the suction steps in cold air, and R290 does not reach its limit.
    assert rows["R32", "−15"][1] is not None
    assert all(row[0] is None and row[1] is None for (name, _), row in rows.items() if name == "R290")
    for name in ("R290", "R32"):
        limit_name = _boiler(ref=name).T_dis_max
        assert limit_name == (150.0 if name == "R32" else value(limit))


def test_the_printed_values_of_the_controlled_point(r32: tmhp.AirSourceHeatPumpBoiler) -> None:
    page = _page("discharge-limit")
    row = _steady(r32, -7.0, 55.0, 15000.0)
    assert _printed(page, 'row["discharge_control"]') == str(row["discharge_control"]) == "True"
    for key in ("T_ref_cmp_out [°C]", "dT_ref_superheat [K]", "x_ref_cmp_in [-]", "Q_ref_tank [W]"):
        quotes(_printed(page, f'row["{key}"]'), row[key], key)
    cut, free = sentence(
        page,
        "Without the two suction steps (``x_suction_min=None``) the limit would cut the duty of this point to {} kW. "
        "Without the limit (``T_dis_max=None``) its gas would leave the compressor at {} °C.",
    )
    short = _steady(_boiler(ref="R32", x_suction_min=None), -7.0, 55.0, 15000.0)
    assert short["capacity_binding"] == "discharge_temperature"
    quotes(cut, short["Q_ref_tank [W]"] / 1000.0, "duty without the suction steps")
    quotes(
        free, _steady(_boiler(ref="R32", T_dis_max=None), -7.0, 55.0, 15000.0)["T_ref_cmp_out [°C]"], "free discharge"
    )


def test_the_wettest_point_of_a_unit_has_its_highest_bias() -> None:
    cells = sentence(
        _page("discharge-limit"),
        "The wettest point of each, at −15 °C outdoors and 60 °C leaving water, also has the highest COP bias of its "
        "controlled points: {} %, +{} % and +{} %.",
    )
    for cell, unit in zip(cells, ("09j3e8", "12j9e8", "16j9e8"), strict=True):
        points = pd.read_csv(RESULTS / f"panasonic_wh_mxc{unit}.csv")
        points = points[points.usable & points.discharge_control.eq(True)]
        wettest = points.loc[points.x_suction.idxmin()]
        assert (wettest.t_source_C, wettest.t_sink_C) == (-15, 60)
        assert wettest.pr_cmp == points.pr_cmp.max()
        assert wettest.name == (points.cop_pred / points.cop_target).idxmax()
        quotes(cell, 100.0 * (wettest.cop_pred / wettest.cop_target - 1.0), f"bias of {unit}")


def test_the_maps_page_quotes_the_library_and_its_archive() -> None:
    from tmhp.compressor_efficiency import COEFFICIENT_VERSION, DOMAIN, map_eta_ov, map_eta_v

    page = (DOCS / "concepts" / "compressor-efficiency.rst").read_text(encoding="utf-8")
    assert set(re.findall(r"ossorio-r290-[\w-]*\d", page)) == {COEFFICIENT_VERSION}
    archive = DOCS.parents[1] / "validation" / "coefficients" / COEFFICIENT_VERSION
    maps = json.loads((archive / "coefficients.json").read_text(encoding="utf-8"))["maps"]
    scores = sentence(
        page,
        "the 10-fold cross-validated RMSE is {} for :math:`\\eta_v`, {} for :math:`\\eta_{ov}` and {} for :math:`f_{loss}`",
    )
    for cell, name in zip(scores, ("eta_v", "eta_ov", "f_loss"), strict=True):
        quotes(cell, maps[name]["cv_rmse"], name)

    slow, fast, *hull = sentence(
        page,
        "The measured points span {} to {} rev/s and a convex hull in pressure ratio and evaporating temperature that "
        "reaches :math:`r_p` {} to {} and :math:`T_\\mathrm{evap}` {} to {} °C.",
    )
    ratios, temperatures = zip(*DOMAIN.hull_PR_Te.vertices, strict=True)
    limits = (*DOMAIN.rps_range, min(ratios), max(ratios), min(temperatures), max(temperatures))
    for cell, limit in zip((slow, fast, *hull), limits, strict=True):
        quotes(cell, limit, "data domain")

    cold, warm = sentence(
        page,
        "at :math:`r_p` = 3 and 70 rev/s the map's :math:`\\eta_{ov}` rises from {} to {} between "
        ":math:`T_\\mathrm{evap}` = −10 and 15 °C",
    )
    quotes(cold, map_eta_ov(3.0, 70.0, -10.0), "eta_ov at -10 °C")
    quotes(warm, map_eta_ov(3.0, 70.0, 15.0), "eta_ov at 15 °C")
    (above_one,) = sentence(page, "({} at :math:`r_p` = 1.5, :math:`T_\\mathrm{evap}` = 20 °C and 70 rev/s)")
    quotes(above_one, map_eta_v(1.5, 70.0, 20.0), "eta_v above one")
