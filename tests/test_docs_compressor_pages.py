"""The numbers of the compressor and the discharge-limit pages are those of the library and of their charts.

``docs/source/concepts/shared/compressor.rst`` sizes the default machines,
``docs/source/concepts/shared/discharge-limit.rst`` follows an ASHPB whose tank warms (its counts of
catalogue points and its example of a cooled suction are in ``tests/test_discharge_limit_page.py``) and
``docs/source/concepts/compressor-efficiency.rst`` explains the default compressor maps (its COP biases are
held by ``tests/test_validation_docs_alignment.py``). A quoted
figure passes if it is a rounding of the value (:mod:`tests._docs_figures`). The charts' own files are
kept current by ``tests/test_docs_figures.py``; a few of their points are solved again here.
"""

from __future__ import annotations

import csv
import json
import re
import warnings
from pathlib import Path
from typing import Any

import pytest

import tmhp
from tests._docs_figures import flat, quotes, sentence, value

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"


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


def test_the_steps_are_described_with_the_numbers_of_the_chart() -> None:
    page, chart = _page("discharge-limit"), _figure("discharge-steps")
    rows = {tuple(row[:3]): row[3:] for row in chart["table"]["rows"]}
    limit, reached, off, first, dry_gone, second, off_cooled = sentence(
        page,
        "With R32 at −15 °C outdoor air and a dry suction, the default, the discharge gas reaches {} °C at a tank of {} °C. "
        "From there the duty falls, and above {} °C the unit is off. With a cooled suction the superheat falls to zero "
        "between {} and {} °C, the suction quality falls up to {} °C, then the duty falls, and above {} °C the unit is off.",
    )
    superheat, wet, smaller, held, off_above = rows["R32", "−15", "Dry"]
    assert superheat is None and wet is None and held == "discharge temperature"
    quotes(reached, smaller, "tank at which the duty starts to fall")
    quotes(off, off_above, "tank above which the unit is off")
    *starts, _, off_above = rows["R32", "−15", "Cooled"]
    for cell, number in zip((first, dry_gone, second, off_cooled), (*starts, off_above), strict=True):
        quotes(cell, number, "tank temperature of a step with a cooled suction")
    # Between the edges the chart names, the library is in the step the page describes.
    machine, cooling = _boiler(ref="R32"), _boiler(ref="R32", x_suction_min=0.9)
    assert value(limit) == machine.T_dis_max
    less = _steady(machine, -15.0, value(reached) + 4, 15000.0)
    assert less["capacity_binding"] == "discharge_temperature" and less["quality_ref_cmp_in [-]"] == 1.0
    assert not less["discharge_control"] and not _steady(machine, -15.0, value(off) + 1, 15000.0)["hp_is_on"]
    drier = _steady(cooling, -15.0, (value(first) + value(dry_gone)) / 2, 15000.0)
    wetter = _steady(cooling, -15.0, value(second) - 5, 15000.0)
    assert drier["discharge_control"] and drier["quality_ref_cmp_in [-]"] == 1.0 and drier["capacity_clamped"] is None
    assert wetter["quality_ref_cmp_in [-]"] < 1.0 and wetter["capacity_clamped"] is None
    assert wetter["T_ref_cmp_out [°C]"] == pytest.approx(value(limit), abs=0.05)


def test_the_table_of_the_steps_agrees_with_the_curves() -> None:
    """A step is in the table wherever its curve takes it, also where another limit holds the duty from the start."""
    chart = _figure("discharge-steps")
    rows = iter(chart["table"]["rows"])
    quality = {tuple(item["when"]): item["y"] for item in chart["series"] if item["name"] == "2 Suction quality"}
    for when in ((i, j, k) for i in range(3) for j in range(2) for k in range(2)):
        name, *_, less, wet, smaller, held, _ = next(rows)
        assert (wet is not None) == (min(quality[when]) < 0.9995), (name, when)
        assert wet is None or less <= wet, (name, when)
        assert (smaller is None) == (held is None), (name, when)


def test_the_band_in_which_the_cooled_suction_delivers_less() -> None:
    """The page says where the search with the option misses the better state, and the chart leaves the band out."""
    outdoor, tank, cooled, dry, width = sentence(
        _page("discharge-limit"),
        "In outdoor air of {} °C and against a tank of {} °C, the same boiler delivers {} kW at its highest speed. With a "
        "dry suction it delivers {} kW. This happens in a band of {} K of the tank temperature, which the chart above "
        "leaves out.",
    )
    wet, plain = (
        _steady(_boiler(ref="R32", x_suction_min=floor), value(outdoor), value(tank), 15000.0) for floor in (0.9, 1.0)
    )
    quotes(cooled, wet["Q_ref_tank [W]"] / 1000, "heat with the cooled suction")
    quotes(dry, plain["Q_ref_tank [W]"] / 1000, "heat with the dry suction")
    assert wet["capacity_binding"] == "compressor" and plain["capacity_binding"] == "condensing_temperature"
    for beside in (value(tank) - value(width), value(tank) + value(width)):
        assert not _steady(_boiler(ref="R32", x_suction_min=0.9), value(outdoor), beside, 15000.0)["discharge_control"]
    rows = {tuple(row[:3]): row[3:] for row in _figure("discharge-steps")["table"]["rows"]}
    assert rows["R32", "0", "Cooled"][0] > value(tank) + 1


def test_the_refrigerants_that_reach_their_limit() -> None:
    page, chart = _page("discharge-limit"), _figure("discharge-steps")
    rows = {tuple(row[:3]): row[3:] for row in chart["table"]["rows"]}
    cold, mild = sentence(
        page,
        "R32 reaches its limit at a tank of {} °C in air of −15 °C. In air of 0 °C its condensing limit lowers the duty "
        "from a tank of {} °C. R290, the default of the boilers, does not reach its limit here.",
    )
    for cell, outdoor, held in ((cold, "−15", "discharge temperature"), (mild, "0", "condensing temperature")):
        assert rows["R32", outdoor, "Dry"][3] == held, outdoor
        quotes(cell, rows["R32", outdoor, "Dry"][2], f"tank at which the duty of R32 starts to fall at {outdoor} °C")
    assert all("discharge" not in (row[3] or "") for (name, *_), row in rows.items() if name == "R290")
    assert all(
        row[0] is None and row[1] is None
        for (name, _, suction), row in rows.items()
        if suction == "Dry" or name == "R290"
    )
    limits = sentence(page, "``T_dis_max``, which is {} °C for R32 and {} °C for the other refrigerants.")
    assert [value(cell) for cell in limits] == [_boiler(ref=name).T_dis_max for name in ("R32", "R290")]
    assert _boiler(ref="R717").T_dis_max == value(limits[1])


def test_the_printed_values_of_the_point_held_by_the_limit() -> None:
    page, model = _page("discharge-limit"), _boiler(ref="R32")
    ((tank, outdoor, request),) = re.findall(r"T_tank_w=(\d+), T0=(-?\d+), Q_ref_tank=(\d+)\n    \)\n    print", page)
    row = _steady(model, float(outdoor), float(tank), float(request))
    for key in ("capacity_clamped", "capacity_binding"):
        assert _printed(page, f'row["{key}"]') == row[key]
    for key in ("Q_ref_tank [W]", "T_ref_cmp_out [°C]"):
        quotes(_printed(page, f'row["{key}"]'), row[key], key)
    (duty, gas) = sentence(
        page,
        "Without the limit (``T_dis_max=None``) the machine would deliver the {} kW, and its gas would leave the "
        "compressor at {} °C.",
    )
    free = _steady(_boiler(ref="R32", T_dis_max=None), float(outdoor), float(tank), float(request))
    assert free["Q_ref_tank [W]"] == pytest.approx(1000.0 * value(duty))
    quotes(gas, free["T_ref_cmp_out [°C]"], "discharge temperature without the limit")
    (superheat,) = sentence(page, "It leaves the evaporator with the superheat ``dT_superheat``, {} K, at every load")
    assert value(superheat) == model.dT_superheat


def test_the_maps_page_quotes_the_library_and_its_archive() -> None:
    from tmhp.compressor_efficiency import COEFFICIENT_VERSION, DOMAIN, map_eta_ov, map_eta_v
    from tmhp.refrigerant import compression_state

    page = (DOCS / "concepts" / "compressor-efficiency.rst").read_text(encoding="utf-8")
    assert set(re.findall(r"ossorio-r290-[\w-]*\d", page)) == {COEFFICIENT_VERSION}
    archive = DOCS.parents[1] / "validation" / "coefficients" / COEFFICIENT_VERSION
    maps = json.loads((archive / "coefficients.json").read_text(encoding="utf-8"))["maps"]
    scores = sentence(
        page,
        "At a test condition left out of the fit the RMSE is {} for :math:`\\eta_v`, {} for :math:`\\eta_{ov}` and {} "
        "for :math:`f_{loss}`",
    )
    for cell, name in zip(scores, ("eta_v", "eta_ov", "f_loss"), strict=True):
        quotes(cell, maps[name]["left_out_rmse"], name)

    slow, fast, *hull = sentence(
        page,
        "The measured points span {} to {} rev/s and a convex hull in pressure ratio and evaporating temperature that "
        "reaches :math:`r_p` {} to {} and :math:`T_\\mathrm{evap}` {} to {} °C.",
    )
    ratios, temperatures = zip(*DOMAIN.hull_PR_Te.vertices, strict=True)
    limits = (*DOMAIN.rps_range, min(ratios), max(ratios), min(temperatures), max(temperatures))
    for cell, limit in zip((slow, fast, *hull), limits, strict=True):
        quotes(cell, limit, "data domain")

    def eta_ov(rps: float, evaporating: float, ref: str = "R290") -> float:
        """The map at a pressure ratio of 3 and the default suction superheat."""
        discharge, work = compression_state(ref, evaporating, 3.0)
        return float(map_eta_ov(work, discharge, rps))

    cold, warm = sentence(
        page,
        "At :math:`r_p` = 3 and 70 rev/s the map's :math:`\\eta_{ov}` for R290 rises from {} to {} between "
        ":math:`T_\\mathrm{evap}` = −10 and 15 °C.",
    )
    quotes(cold, eta_ov(70.0, -10.0), "eta_ov at -10 °C")
    quotes(warm, eta_ov(70.0, 15.0), "eta_ov at 15 °C")
    propane, r32 = sentence(page, "At :math:`T_\\mathrm{evap}` = 0 °C the map gives R290 {} and R32 {}.")
    quotes(propane, eta_ov(70.0, 0.0), "eta_ov of R290 at 0 °C")
    quotes(r32, eta_ov(70.0, 0.0, "R32"), "eta_ov of R32 at 0 °C")
    slowest, floor = sentence(
        page,
        "at :math:`r_p` = 3 and :math:`T_\\mathrm{evap}` = 0 °C the map's :math:`\\eta_{ov}` for R290 is {} at 30 and {} "
        "at 15 rev/s.",
    )
    quotes(slowest, eta_ov(30.0, 0.0), "eta_ov at 30 rev/s")
    quotes(floor, eta_ov(15.0, 0.0), "eta_ov at 15 rev/s")

    with (archive / "points.csv").open(encoding="utf-8") as file:
        measured = [float(row["eta_v"]) for row in csv.DictReader(file)]
    assert len(measured) == 134 and sum(value > 1.0 for value in measured) == 8
    assert "eight of the 134 measured points lie above one. The default map stays below one" in flat(page)
    # Linear in the pressure ratio and falling with it: the value at a ratio of one and any speed bounds the map.
    assert max(map_eta_v(1.0, rps) for rps in (5.0, 15.0, 120.0, 1000.0)) < 1.0
    before, now = sentence(page, "doubles its error on this compressor, from {} to {}.")
    scores = json.loads((archive / "comparison.json").read_text(encoding="utf-8"))["scores"]["eta_v"]
    quotes(before, scores["before"]["left_out_rmse"], "eta_v of the earlier form")
    quotes(now, scores["adopted"]["left_out_rmse"], "eta_v")
