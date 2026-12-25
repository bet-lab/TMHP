"""The ASHPB theory page and the failure-reason page quote the default boilers: these tests keep the figures the model's.

``docs/source/concepts/models/ashpb.rst`` quotes, from bare or nearly bare
``AirSourceHeatPumpBoiler`` models: the least floor delivery and the turned-down coil just
above it, the discharge limit at a large lift, the discharge control at the
A-7/W55 and A-15/W55 rating rows, and the tank heat exchanger.
``docs/source/results/failure-reasons.rst`` quotes the same
discharge cases and the speed-ceiling point of an 8 kW boiler. Each figure is
read off the page and compared with what the model returns
(:mod:`tests._docs_figures`), and so is the machine and the condition a
sentence names: its refrigerant, capacity, set points, coil, outdoor air and
step.
"""

from __future__ import annotations

import inspect
import json
import re
import warnings
from pathlib import Path

import numpy as np
import pytest

import tmhp
import tmhp.compressor_envelope as envelope
import tmhp.hx_fan
from tests._docs_figures import NUMBER
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import states as _states
from tests._docs_figures import value as _value
from tmhp import air_properties, heat_exchanger
from tmhp.compressor_envelope import (
    X_SUCTION_MIN,
    X_SUCTION_MIN_DEFAULT,
    condensing_tank_cutout,
)
from tmhp.constants import c_a, c_w
from tmhp.hx_fan import SINGLE_ZONE_VAV_COEFFICIENTS
from tmhp.standard_conditions import AIR_TO_WATER

DOCS = Path(__file__).resolve().parents[1] / "docs" / "source"
#: The coil a page names, and the count it writes as a word.
COILS = {"dry": False, "wet": True}
COUNTS = {"one": 1, "two": 2, "three": 3, "four": 4}

#: A figure that is not the tail of a longer one, and a whole word (a refrigerant, a coil, a name).
FIGURE = r"(?<![\d.,−-])" + NUMBER
WORD = r"(?<![\w-])([A-Za-z][\w-]*)(?![\w-])"


def _pattern(template: str) -> str:
    parts = re.split(r"(\{w?\})", _flat(template))
    return "".join(FIGURE if part == "{}" else WORD if part == "{w}" else re.escape(part) for part in parts)


def _read(text: str, template: str) -> list[str]:
    """The figures at the ``{}`` and the words at the ``{w}`` of ``template``, which ``text`` has exactly once."""
    found = re.findall(_pattern(template), _flat(text))
    assert len(found) == 1, f"on the page {len(found)} times, not once: {template!r}"
    return [found[0]] if isinstance(found[0], str) else list(found[0])


def _cell(cell: str, template: str) -> list[str]:
    """The figures and words of a table cell that is ``template`` and nothing else."""
    match = re.fullmatch(_pattern(template), _flat(cell).strip())
    assert match, f"{cell!r} is not {template!r}"
    return list(match.groups())


def _is_unit(unit: dict, ref: str, capacity: str, lower: str | None = None, upper: str | None = None, coil=None):
    """The machine a sentence names, as the page writes it, is ``unit``."""
    quoted = dict(ref=ref, hp_capacity=1000.0 * _value(capacity))
    if lower is not None:
        quoted |= dict(T_tank_w_lower_bound=_value(lower), T_tank_w_upper_bound=_value(upper))
    if coil is not None:
        quoted["outdoor_wet_coil"] = COILS[coil]
    assert quoted == {key: unit[key] for key in quoted}, (quoted, unit)


def _default(model) -> dict:
    return dict(ref=model.ref, hp_capacity=model.hp_capacity)


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _boiler(**kwargs) -> tmhp.AirSourceHeatPumpBoiler:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return tmhp.AirSourceHeatPumpBoiler(**kwargs)


def _boiler_warned(**kwargs) -> tuple[tmhp.AirSourceHeatPumpBoiler, bool]:
    """The boiler, and whether its constructor warned of an operating limit (a capped band)."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        model = tmhp.AirSourceHeatPumpBoiler(**kwargs)
    return model, any(issubclass(w.category, tmhp.OperatingLimitWarning) for w in caught)


@pytest.fixture(scope="module")
def page() -> str:
    return (DOCS / "concepts" / "models" / "ashpb.rst").read_text()


@pytest.fixture(scope="module")
def reasons_page() -> str:
    return (DOCS / "results" / "failure-reasons.rst").read_text()


# ---------------------------------------------------------------------------
# Steady state below the minimum capacity
# ---------------------------------------------------------------------------


def test_just_above_the_least_floor_delivery_the_coil_is_turned_down(page: str) -> None:
    capacity, ref, T0, RH, tank, floor, low, low_cop, low_flow, high_cop, high, high_flow = _read(
        page,
        "The default {} kW unit ({w}) at {} °C outdoor air and {} % relative humidity against a {} °C tank: the "
        "least floor delivery is {} kW, and {} kW runs at a COP of {} with the outdoor fan at {} m³/s, against {} at "
        "{} kW with the fan at {} m³/s.",
    )
    model = _boiler()
    _is_unit(_default(model), ref, capacity)
    conditions = dict(T_tank_w=_value(tank), T0=_value(T0), RH_out=_value(RH) / 100.0)
    off = model.analyze_steady(Q_ref_tank=1000.0, **conditions)
    assert off["failure_reason"] == "compressor_min_speed"
    _quotes(floor, off["Q_min [W]"] / 1000.0, "ashpb.rst, least floor delivery")
    assert low != high
    rows = {}
    for cell in (low, high):
        row = model.analyze_steady(Q_ref_tank=1000.0 * _value(cell), **conditions)
        assert row["failure_reason"] == "none" and row["capacity_clamped"] is None, cell
        rows[cell] = row
    # The smaller request runs on the speed floor with the coil turned down, at a lower COP.
    assert rows[low]["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_min, abs=1e-6)
    assert rows[low]["dV_ou_a [m3/s]"] < rows[high]["dV_ou_a [m3/s]"]
    _quotes(low_cop, rows[low]["cop_sys [-]"], "ashpb.rst, COP just above the floor")
    _quotes(low_flow, rows[low]["dV_ou_a [m3/s]"], "ashpb.rst, outdoor airflow just above the floor")
    _quotes(high_cop, rows[high]["cop_sys [-]"], "ashpb.rst, COP of the larger request")
    _quotes(high_flow, rows[high]["dV_ou_a [m3/s]"], "ashpb.rst, outdoor airflow of the larger request")


#: The ASHPB page's case of the discharge limit at a large lift, and where no duty runs.
LOW_END = (
    "The default {} kW unit with {w} against a {} °C tank at {} °C outdoors runs down to about {} kW ({} rev/s, "
    "suction quality {} at the {} °C limit) and no further; the pressure-ratio ceiling caps it at about {} kW. A request "
    'refused from below has no operating point and is off with ``failure_reason == "{w}"``; no larger duty is run in '
    "its place."
)
NO_DUTY = (
    "Where the limits that refuse the duty from above (the pressure ratio, the outdoor coil, the condensing "
    "temperature, the discharge temperature itself at a larger lift) meet the one from below, no duty runs, and each "
    "request is off with the reason of the limit that refused it. "
    'The same unit at {} °C: requests of {} and {} kW are off with ``"discharge_temp_above_max"``, and requests '
    'from {} kW with ``"pr_above_max"``; at {} °C every request from {} to {} kW is off with ``"pr_above_max"``.'
)
#: The failure-reason page: the W55 rows of a default boiler, then the same boiler at a large lift.
FRS_W55 = (
    "With the default maps the default {} kW {w} boiler runs at pressure ratios {} and {} in the A−7/W55 and "
    "A−15/W55 rows of ``operating_range()`` (the EN 14511 water boundary: water entering at {} °C and leaving at {} °C "
    "at the nameplate duty), and without the control (``T_dis_max=None``) it discharges at {} and {} °C there; the "
    "control holds {} °C with a suction quality of {} and {}."
)
FRS_LOW_END = (
    "with a suction quality of {} and {}. At low speed the efficiency falls and the discharge runs hotter: the same "
    "boiler against a {} °C tank at {} °C holds the limit at suction quality {} down to about {} kW ({} rev/s) and "
    "not below, and the pressure ratio caps it at about {} kW. At {} °C no duty runs: requests of {} and {} kW are "
    "refused for the discharge temperature and those from {} kW for the pressure ratio."
)
#: The requests tried where no duty runs [W].
COLD_REQUESTS = (500.0, 1000.0, 1500.0, 2000.0, 3000.0, 4500.0, 6000.0)


@pytest.fixture(scope="module")
def low_end(page: str) -> dict:
    """The unit, tank and outdoor air of the ASHPB page's case: where the discharge limit refuses from below."""
    capacity, ref, tank, T0, *figures = _read(page, LOW_END)
    no_duty = _read(page, NO_DUTY)
    meet, cold = no_duty[0], no_duty[4]  # the outdoor air of each case
    assert _value(meet) != _value(cold) != _value(T0)
    model = _boiler(ref=ref)
    _is_unit(_default(model), ref, capacity)
    conditions = dict(T_tank_w=_value(tank), T0=_value(T0))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        below, above = 1500.0, 1800.0
        assert not model.analyze_steady(Q_ref_tank=below, **conditions)["hp_is_on"]
        assert model.analyze_steady(Q_ref_tank=above, **conditions)["hp_is_on"]
        while above - below > 2.0:
            middle = 0.5 * (below + above)
            if model.analyze_steady(Q_ref_tank=middle, **conditions)["hp_is_on"]:
                above = middle
            else:
                below = middle
        refused = model.analyze_steady(Q_ref_tank=below, **conditions)
        least = model.analyze_steady(Q_ref_tank=above, **conditions)
        top = model.analyze_steady(Q_ref_tank=6000.0, **conditions)
        colder = {
            _value(outdoor): {
                q: model.analyze_steady(Q_ref_tank=q, T_tank_w=_value(tank), T0=_value(outdoor))["failure_reason"]
                for q in COLD_REQUESTS
            }
            for outdoor in (meet, cold)
        }
    return dict(
        model=model, conditions=conditions, refused=refused, least=least, top=top, colder=colder, figures=figures
    )


def test_the_discharge_limit_refuses_from_below_at_a_large_lift(page: str, reasons_page: str, low_end: dict) -> None:
    model, refused, least, top = (low_end[k] for k in ("model", "refused", "least", "top"))
    q_least, q_rps, x, T_dis, q_top, reason = low_end["figures"]
    # Refused from below: off, with no larger duty run in its place.
    assert refused["failure_reason"] == reason and not refused["hp_is_on"] and refused["Q_ref_tank [W]"] == 0.0
    assert least["failure_reason"] == "none" and least["discharge_control"]
    rps = least["cmp_rpm [rpm]"] / 60.0
    assert model.rps_min < rps  # refused before the speed floor is reached
    assert top["capacity_clamped"] == "max" and top["capacity_binding"] == "pressure_ratio"
    # The failure-reason page: the same boiler as its W55 rows, at the same tank and outdoor air.
    frs_capacity, frs_ref, *_ = _read(reasons_page, FRS_W55)
    _is_unit(_default(model), frs_ref, frs_capacity)
    _, _, tank_frs, T0_frs, x_frs, q_least_frs, q_rps_frs, q_top_frs, *_ = _read(reasons_page, FRS_LOW_END)
    assert dict(T_tank_w=_value(tank_frs), T0=_value(T0_frs)) == low_end["conditions"]
    for where, (q_cell, rps_cell, x_cell, top_cell) in {
        "ashpb.rst": (q_least, q_rps, x, q_top),
        "failure-reasons.rst": (q_least_frs, q_rps_frs, x_frs, q_top_frs),
    }.items():
        _quotes(q_cell, least["Q_ref_tank [W]"] / 1000.0, f"{where}, least duty at the large lift")
        _quotes(rps_cell, rps, f"{where}, speed of the least duty at the large lift")
        _quotes(x_cell, least["x_ref_cmp_in [-]"], f"{where}, suction quality of the least duty at the large lift")
        _quotes(top_cell, top["Q_ref_tank [W]"] / 1000.0, f"{where}, pressure-ratio ceiling at the large lift")
    _quotes(T_dis, least["T_ref_cmp_out [°C]"], "ashpb.rst, discharge of the least duty")
    assert _value(T_dis) == model.T_dis_max


def test_where_no_duty_runs_each_request_names_its_own_limit(page: str, reasons_page: str, low_end: dict) -> None:
    T_meet, small_a, small_b, larger, T_cold, cold_lo, cold_hi = _read(page, NO_DUTY)
    T_meet_frs, small_a_frs, small_b_frs, larger_frs = _read(reasons_page, FRS_LOW_END)[8:]
    assert [T_meet, small_a, small_b, larger] == [T_meet_frs, small_a_frs, small_b_frs, larger_frs]
    meet, cold = low_end["colder"][_value(T_meet)], low_end["colder"][_value(T_cold)]
    # Exactly the two small requests are refused for the discharge, every larger one for the pressure ratio.
    assert set(meet.values()) == {"discharge_temp_above_max", "pr_above_max"}, meet
    discharge = sorted(q for q, reason in meet.items() if reason == "discharge_temp_above_max")
    pressure = sorted(q for q, reason in meet.items() if reason == "pr_above_max")
    assert discharge == [1000.0 * _value(small_a), 1000.0 * _value(small_b)], meet
    assert pressure[0] == 1000.0 * _value(larger) and discharge[-1] < pressure[0], meet
    assert set(cold.values()) == {"pr_above_max"}
    assert min(cold) == 1000.0 * _value(cold_lo) and max(cold) == 1000.0 * _value(cold_hi)


ASHPB_W55 = (
    "With {w} the default {} kW unit runs at pressure ratios {} and {} in the A−7/W55 and A−15/W55 rows of "
    "``operating_range()`` (the EN 14511 water boundary: water entering at {} °C and leaving at {} °C at the nameplate "
    "duty), and without the control (``T_dis_max=None``) it discharges at {} and {} °C there. The "
    "discharge-temperature control holds ``T_dis_max`` ({} °C) by lowering the suction superheat and then letting "
    "the suction go wet down to ``x_suction_min`` (by default {} for every refrigerant): at those two rows with a "
    "suction quality of {} and {}."
)


def test_the_discharge_control_at_the_w55_rating_rows(page: str, reasons_page: str) -> None:
    ref, capacity, *ashpb = _read(page, ASHPB_W55)
    frs_capacity, frs_ref, *reasons = _read(reasons_page, FRS_W55)
    model = _boiler(ref=ref)
    free = _boiler(ref=ref, T_dis_max=None)
    _is_unit(_default(model), ref, capacity)
    _is_unit(_default(model), frs_ref, frs_capacity)
    conditions = [c for c in AIR_TO_WATER if c.name in ("A-7/W55", "A-15/W55")]
    table = model.operating_range(conditions)
    assert list(table["condition"]) == ["A-7/W55", "A-15/W55"]
    controlled, uncontrolled = [], []
    for _, row in table.iterrows():
        assert row["runs"] and row["meets_request"]
        assert row["Q_delivered [W]"] == pytest.approx(model.hp_capacity, rel=1e-9)
        controlled.append(model.analyze_steady(**row["inputs"]))
        uncontrolled.append(free.analyze_steady(**row["inputs"]))
    assert all(
        r["discharge_control"] and r["T_ref_cmp_out [°C]"] == pytest.approx(model.T_dis_max, abs=0.01)
        for r in controlled
    )
    # ashpb.rst: ratios, water, uncontrolled discharge, T_dis_max, x_suction_min, qualities.
    # failure-reasons.rst: ratios, water, uncontrolled discharge, the temperature held, qualities.
    for where, figures, held, x in (
        ("ashpb.rst", ashpb[:6], ashpb[6], ashpb[8:]),
        ("failure-reasons.rst", reasons[:6], reasons[6], reasons[7:]),
    ):
        for i, (_, row) in enumerate(table.iterrows()):
            condition = row["condition"]
            _quotes(figures[i], controlled[i]["pr_cmp [-]"], f"{where}, pressure ratio of {condition}")
            _quotes(figures[4 + i], uncontrolled[i]["T_ref_cmp_out [°C]"], f"{where}, uncontrolled, {condition}")
            _quotes(x[i], controlled[i]["x_ref_cmp_in [-]"], f"{where}, suction quality, {condition}")
            assert (_value(figures[2]), _value(figures[3])) == (row["T_tank_w [°C]"], row["T_load_side [°C]"])
        assert _value(held) == model.T_dis_max, where
    # The lowest suction quality is the same default for every refrigerant.
    assert _value(ashpb[7]) == model.x_suction_min == X_SUCTION_MIN_DEFAULT
    assert set(X_SUCTION_MIN.values()) == {X_SUCTION_MIN_DEFAULT}


# ---------------------------------------------------------------------------
# Source and sink side
# ---------------------------------------------------------------------------


#: The fan paragraph, sentence by sentence: the curve, the coil's UA, and the rated fan power.
FAN = (
    "Fan electrical power follows the single-zone VAV part-load curve of PNNL-26917 (PRM Reference Manual, Table {}): "
    "a {w} in the ratio of the airflow to the rated airflow, with an electrical floor of {} % of the rated fan power. "
    "The rated fan power ``E_fan_rated`` is the rated flow times ``dP_fan_rated`` over ``eta_fan_rated`` ({} Pa and {}), "
    "or a catalogue fan power given as ``E_fan_rated`` itself (the two ways together are refused). At the rated flow "
    "the default curve draws {} of it."
)
COIL = (
    "The conductance of the coil at its rated airflow is ``UA_ou_rated = hp_capacity / LMTD_ou_rated``, from the "
    "rating-point LMTD of the coil (``LMTD_ou_rated``, {} K by default). It follows the airflow as "
    "``(dV_ou_a / dV_fan_a_ref) ** n_ou`` with ``n_ou`` {}, and the ε of the coil follows from it and the heat "
    "capacity rate of the airflow the operating-point search chooses."
)
#: The degree of a polynomial as the page names it.
DEGREES = {"quadratic": 2, "cubic": 3, "quartic": 4}


def test_the_outdoor_fan_curve_and_coil(page: str) -> None:
    model = _boiler()
    assert model.vsd_coeffs == SINGLE_ZONE_VAV_COEFFICIENTS
    source_table, shape, floor, pressure, efficiency, at_rated = _read(page, FAN)
    # The coefficients' source as hx_fan gives it, and the curve's degree (c1 + c2 x + ... + c5 x**4).
    assert f"PNNL-26917, PRM Reference Manual, Eq. (11) / Table {source_table}" in _flat(inspect.getsource(tmhp.hx_fan))
    terms = [SINGLE_ZONE_VAV_COEFFICIENTS[f"c{i}"] for i in range(1, 6)]
    assert max(i for i, c in enumerate(terms) if c != 0.0) == DEGREES[shape]
    assert _value(floor) / 100.0 == SINGLE_ZONE_VAV_COEFFICIENTS["power_min_ratio"]
    lmtd, exponent = _read(page, COIL)
    _states(lmtd, model.LMTD_ou_rated, "ashpb.rst, default LMTD_ou_rated")
    assert model.UA_ou_rated == pytest.approx(model.hp_capacity / model.LMTD_ou_rated, rel=1e-12)
    assert _value(exponent) == model.n_ou
    assert (_value(pressure), _value(efficiency)) == (model.dP_fan_rated, model.eta_fan_rated)
    assert model.E_fan_rated == pytest.approx(model.dV_fan_a_rated * model.dP_fan_rated / model.eta_fan_rated)
    # "At the rated flow the default curve draws 0.998 of it": the model's fan at its rated flow.
    drawn = tmhp.hx_fan.calc_fan_power_from_dV_fan(model.dV_fan_a_rated, model.fan_params, model.vsd_coeffs)
    _quotes(at_rated, drawn / model.E_fan_rated, "fan power at the rated flow over E_fan_rated")
    assert drawn != model.E_fan_rated and _value(at_rated) < 1.0
    # "the two ways together are refused"
    with pytest.raises(ValueError):
        tmhp.AirSourceHeatPumpBoiler(E_fan_rated=100.0, dP_fan_rated=model.dP_fan_rated)


def test_the_heat_the_outdoor_air_gives(page: str) -> None:
    """The latent heat of a wet coil is in the heat of the refrigerant and not in the cooling of the air."""
    assert _flat(page).count("``c_a * rho(T0) * dV_ou_a * (T_ou_a_out - T0) = E_ou_fan - Q_ou_sensible``") == 1
    for T0 in (7.0, 20.0):
        row = _boiler().analyze_steady(T_tank_w=50.0, T0=T0, Q_ref_tank=8000.0, RH_out=0.87)
        assert row["defrost_fraction [-]"] == 0.0 and row["Q_ou_latent [W]"] > 1000.0
        gain = c_a * air_properties.air_density(T0) * row["dV_ou_a [m3/s]"] * (row["T_ou_a_out [°C]"] - T0)
        assert gain == pytest.approx(row["E_ou_fan [W]"] - row["Q_ou_sensible [W]"])


def test_what_the_density_of_the_outdoor_air_is_worth(page: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The default boiler against the same boiler with standard air of 15 degC on its outdoor coil."""
    standard, density, coldest_tank, warmest_tank, least, most, cold = _read(
        page,
        "Against standard air at {} °C ({} kg/m³), the COP at nameplate capacity with the tank at {} to {} °C is {} to "
        "{} % higher at {} °C outdoors.",
    )
    mild_most, mild, warm_most, *warm = _read(
        page, "The difference is within {} % at {} °C and within {} % from {} to {} °C."
    )
    _quotes(density, air_properties.air_density(_value(standard)), "ashpb.rst, the density of standard air")
    model = _boiler()
    # The warm days differ most, by 0.403 %, at 43 °C with the tank at 49.4 °C: a step of the airflow lies there.
    tanks = np.append(np.linspace(_value(coldest_tank), _value(warmest_tank), 6), 49.4)
    outdoor = {"cold": [_value(cold)], "mild": [_value(mild)], "warm": [*map(_value, warm), 35.0, 43.0]}

    def cops() -> dict[str, np.ndarray]:
        found = {}
        for season, temperatures in outdoor.items():
            rows = [
                model.analyze_steady(T_tank_w=tank, T0=T0, Q_ref_tank=model.hp_capacity)
                for T0 in temperatures
                for tank in tanks
            ]
            assert all(row["capacity_clamped"] is None and row["failure_reason"] == "none" for row in rows)
            found[season] = np.array([row["cop_sys [-]"] for row in rows])
        return found

    own = cops()
    with monkeypatch.context() as patch:
        for module in (air_properties, heat_exchanger):
            patch.setattr(module, "air_density", lambda *_: _value(density))
        change = {season: 100.0 * (own[season] / cop - 1.0) for season, cop in cops().items()}
    _quotes(least, change["cold"].min(), "ashpb.rst, density, least the cold gains")
    _quotes(most, change["cold"].max(), "ashpb.rst, density, most the cold gains")
    assert np.abs(change["mild"]).max() < _value(mild_most)
    assert np.abs(change["warm"]).max() < _value(warm_most)


#: The tank heat-exchanger table whole: its header, and each row's argument, default and rule.
TANK_HX = (
    "* - Argument - Default - Rule "
    "* - ``m_dot_w_rated`` - ``hp_capacity / (c_w · dT_w_rated)``, ``dT_w_rated`` {} K - Circulation flow through the "
    "plate [kg/s], ``c_w`` {} J/(kg·K): {} kg/s for the {} kW default. ``analyze_steady(..., m_dot_w=...)`` solves one "
    "call at another flow. ``0`` selects a coil without circulating water, working against the tank temperature, "
    "whose ``LMTD_tank_hx_rated`` you give. "
    "* - ``LMTD_tank_hx_rated`` - {} K - Rating-point LMTD of the plate at the rated circulation flow, where it "
    "carries the nameplate (:doc:`/validation/defaults`). Its conductance is ``UA_tank_hx = hp_capacity / "
    "LMTD_tank_hx_rated``, {} W/K for the {} kW default. A smaller LMTD is a larger plate. "
    "* - ``K_tank_hx`` (property) - ``C_w (1 − exp(−UA_tank_hx / C_w))``, ``C_w = m_dot_w_rated · c_w`` - Heat the "
    "plate carries per kelvin of condensing temperature above the entering tank water [W/K]; ``UA_tank_hx`` itself "
    "without circulating water. {} W/K for the {} kW default, so its nameplate duty condenses {} K above the tank "
    "water."
)


def test_the_tank_heat_exchanger(page: str) -> None:
    model = _boiler()
    rise, specific_heat, flow, flow_capacity, lmtd, ua, ua_capacity, k_hx, k_capacity, lift = _read(page, TANK_HX)
    for capacity in (flow_capacity, ua_capacity, k_capacity):
        assert 1000.0 * _value(capacity) == model.hp_capacity, capacity
    assert _value(specific_heat) == c_w
    assert _value(rise) == model.dT_w_rated
    assert model.m_dot_w_rated == pytest.approx(model.hp_capacity / (c_w * model.dT_w_rated))
    _quotes(flow, model.m_dot_w_rated, "ashpb.rst, rated circulation flow")
    _states(lmtd, model.LMTD_tank_hx_rated, "ashpb.rst, default LMTD_tank_hx_rated")
    assert model.UA_tank_hx == pytest.approx(model.hp_capacity / model.LMTD_tank_hx_rated, rel=1e-12)
    _quotes(ua, model.UA_tank_hx, "ashpb.rst, UA_tank_hx")
    capacity_rate = model.m_dot_w_rated * c_w
    assert model.K_tank_hx == pytest.approx(capacity_rate * (1.0 - np.exp(-model.UA_tank_hx / capacity_rate)))
    _quotes(k_hx, model.K_tank_hx, "ashpb.rst, K_tank_hx")
    _quotes(lift, model.hp_capacity / model.K_tank_hx, "ashpb.rst, nameplate approach to the tank water")
    # Without circulating water the plate carries UA_tank_hx itself.
    assert _boiler(m_dot_w_rated=0.0, LMTD_tank_hx_rated=7.5).K_tank_hx == pytest.approx(2000.0, rel=1e-12)
    # Where nothing frosts the cycle condenses the delivered heat.
    rated = model.analyze_steady(T_tank_w=45.0, T0=7.0, Q_ref_tank=8000.0)
    assert rated["T_tank_w [°C]"] == 45.0
    assert rated["Q_ref_tank_frost_free [W]"] == pytest.approx(8000.0, rel=1e-9)
    assert rated["dT_ref_tank [K]"] == pytest.approx(8000.0 / model.K_tank_hx, rel=1e-6)
    # No circulation pump: the input is the compressor and the outdoor fan.
    assert rated["E_tot [W]"] == pytest.approx(rated["E_cmp [W]"] + rated["E_ou_fan [W]"], rel=1e-12)


#: The approach to the tank water: what it is, and the default unit's example at two flows.
TANK_APPROACH = (
    "``T_tank_w`` is the temperature of the water entering the plate; the refrigerant condenses above it by "
    "``dT_ref_tank [K]``, the heat the cycle condenses over the plate's conductance at the call's circulation flow. "
    "That heat is the frost-free cycle's, ``Q_ref_tank_frost_free [W]``, which is ``Q_ref_tank`` where nothing "
    "frosts; the conductance is ``K_tank_hx`` at ``m_dot_w_rated`` and is recomputed for a call that gives "
    "``m_dot_w``. The default unit delivering {} kW to a {} °C tank at {} °C and {} % outdoor air condenses {} W, {} "
    "K above the tank water over {} W/K ({} kW alone would give {} K); with ``m_dot_w={}`` kg/s it condenses {} W "
    "over {} W/K, {} K above."
)


def test_the_tank_approach_is_the_frost_free_heat_over_the_conductance_of_the_call(page: str) -> None:
    (request, tank, T0, RH, heat, approach, k_hx, request_again, alone, flow, slow_heat, slow_k, slow_approach) = _read(
        page, TANK_APPROACH
    )
    assert request_again == request
    model = _boiler()
    point = dict(T_tank_w=_value(tank), T0=_value(T0), Q_ref_tank=1000.0 * _value(request), RH_out=_value(RH) / 100.0)
    rated = model.analyze_steady(**point)
    slow = model.analyze_steady(**point, m_dot_w=_value(flow))
    for row in (rated, slow):
        assert row["failure_reason"] == "none" and row["Q_ref_tank [W]"] == pytest.approx(point["Q_ref_tank"])
    # The rated flow: the frost-free heat over K_tank_hx, not the delivered heat.
    assert rated["Q_ref_tank_frost_free [W]"] > rated["Q_ref_tank [W]"]
    assert rated["dT_ref_tank [K]"] == pytest.approx(rated["Q_ref_tank_frost_free [W]"] / model.K_tank_hx, rel=1e-9)
    _quotes(heat, rated["Q_ref_tank_frost_free [W]"], "ashpb.rst, frost-free heat at the rated flow")
    _quotes(k_hx, model.K_tank_hx, "ashpb.rst, conductance at the rated flow")
    _quotes(approach, rated["dT_ref_tank [K]"], "ashpb.rst, approach at the rated flow")
    _quotes(alone, point["Q_ref_tank"] / model.K_tank_hx, "ashpb.rst, the delivered heat over K_tank_hx")
    # Another flow: the conductance of that flow.
    capacity_rate = _value(flow) * c_w
    k_slow = capacity_rate * (1.0 - np.exp(-model.UA_tank_hx / capacity_rate))
    assert slow["C_w_tank [W/K]"] == pytest.approx(capacity_rate)
    assert slow["dT_ref_tank [K]"] == pytest.approx(slow["Q_ref_tank_frost_free [W]"] / k_slow, rel=1e-9)
    _quotes(slow_heat, slow["Q_ref_tank_frost_free [W]"], "ashpb.rst, frost-free heat at the other flow")
    _quotes(slow_k, k_slow, "ashpb.rst, conductance at the other flow")
    _quotes(slow_approach, slow["dT_ref_tank [K]"], "ashpb.rst, approach at the other flow")


# ---------------------------------------------------------------------------
# failure-reasons.rst: the point at the speed ceiling
# ---------------------------------------------------------------------------

SPEED_CEILING = (
    "An {} kW ASHPB with {w} against a {} °C tank at {} °C outdoor air. It delivers {} W at ``rps_max`` ({} rev/s) for "
    'a request of {}, {} or {} kW alike, with ``capacity_binding == "{w}"``.'
)
REFUSED_FIRST = (
    '``"{w}"``: the point runs at the speed ceiling ``rps_max``. In the case above the {} kW request was first refused '
    'by the pressure-ratio ceiling, and the row still reports ``"{w}"``.'
)


def test_every_request_above_the_speed_ceiling_point_reports_the_compressor(
    reasons_page: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    capacity, ref, tank, T0, delivered, rps, *requests, binding = _read(reasons_page, SPEED_CEILING)
    item, refused_first, reported = _read(reasons_page, REFUSED_FIRST)
    requests = [1000.0 * _value(cell) for cell in requests]
    assert len(set(requests)) == 3 and item == reported == binding  # the list item is the value reported
    model = _boiler(hp_capacity=1000.0 * _value(capacity), ref=ref)
    assert _value(rps) == model.rps_max
    first_refusal = {}
    reduction = envelope.duty_reduction_binding

    def spy(result, bindings=None):
        first_refusal.setdefault(request, result.get("failure_reason"))
        return reduction(result, bindings)

    monkeypatch.setattr(envelope, "duty_reduction_binding", spy)
    for request in requests:
        row = model.analyze_steady(T_tank_w=_value(tank), T0=_value(T0), Q_ref_tank=request)
        assert row["capacity_clamped"] == "max" and row["capacity_binding"] == binding, request
        _quotes(delivered, row["Q_ref_tank [W]"], f"failure-reasons.rst, delivered at {request} W")
        assert row["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_max)
    # The one request the page names was first refused by the pressure-ratio ceiling; the others were not refused.
    refused = 1000.0 * _value(refused_first)
    assert first_refusal == {q: "pr_above_max" if q == refused else "none" for q in requests}


# ---------------------------------------------------------------------------
# The plate, the cut-out and the reach of the compressor maps
# ---------------------------------------------------------------------------


def test_the_chart_of_the_plate(page: str) -> None:
    """The alt text against the chart's own table, and the table against a steady solve."""
    rows = json.loads((DOCS / "_static" / "data" / "figures" / "tank-plate.json").read_text())["table"]["rows"]
    part, full, tank, *half, asked, condensing, above, back = _read(
        page,
        "Temperatures along the plate at {} and {} kW with a {} °C tank. At {} kW the refrigerant condenses at {} °C, {} "
        "K above the tank, and the water returns at {} °C. At {} kW it condenses at {} °C, {} K above the tank, and the "
        "water returns at {} °C.",
    )
    assert (half[0], asked) == (part, full)
    model = _boiler()
    for quoted, row in zip(((part, *half[1:]), (full, condensing, above, back)), rows, strict=True):
        for cell, number in zip(quoted, row, strict=False):
            _quotes(cell, number, f"the plate at {row[0]} kW")
        cycle = model.analyze_steady(T_tank_w=_value(tank), T0=15.0, Q_ref_tank=1000.0 * row[0], RH_out=0.5)
        assert cycle["dT_ref_tank [K]"] == pytest.approx(row[2], abs=1e-3)
        assert cycle["T_ref_cond_sat_v [°C]"] == pytest.approx(row[1], abs=0.05)
    (per_kelvin,) = _read(page, "the plate carries {} W for each kelvin between the two")
    _quotes(per_kelvin, model.K_tank_hx, "ashpb.rst, watts per kelvin")


def test_the_cut_out_and_the_lowered_set_points(page: str) -> None:
    below, r290, lower, upper, r32, low, high = _read(
        page,
        "The plate puts it {} K below that limit: at {} °C for the default R290 unit, which keeps its {}–{} °C, and at {} "
        "°C with R32, where the constructor lowers the set points to {}–{} °C and warns.",
    )
    default, warned = _boiler_warned()
    assert not warned and default.ref == "R290"
    assert (default.T_tank_w_lower_bound, default.T_tank_w_upper_bound) == (_value(lower), _value(upper))
    _quotes(r290, condensing_tank_cutout(default), "ashpb.rst, cut-out of the default unit")
    _quotes(below, default.T_cond_max - condensing_tank_cutout(default), "ashpb.rst, cut-out below the limit")
    other, warned = _boiler_warned(ref="R32")
    assert warned
    _quotes(r32, condensing_tank_cutout(other), "ashpb.rst, cut-out with R32")
    _quotes(low, other.T_tank_w_lower_bound, "ashpb.rst, lower set point with R32")
    _quotes(high, other.T_tank_w_upper_bound, "ashpb.rst, upper set point with R32")


def test_where_the_default_unit_leaves_the_data_of_its_maps(page: str) -> None:
    tank, small, mild, slow, nameplate, cold, fast = _read(
        page,
        "Heating a tank at {} °C, the default unit is outside it at {} kW in {} °C air ({} rev/s) and at its nameplate {} "
        "kW in {} °C air ({} rev/s).",
    )
    model = _boiler()
    assert model.hp_capacity == 1000.0 * _value(nameplate)
    for duty, T0, speed in ((small, mild, slow), (nameplate, cold, fast)):
        row = model.analyze_steady(T_tank_w=_value(tank), T0=_value(T0), Q_ref_tank=1000.0 * _value(duty))
        assert row["efficiency_extrapolated"], T0
        _quotes(speed, row["cmp_rpm [rpm]"] / 60.0, f"ashpb.rst, speed at {T0} degC")
    row = model.analyze_steady(T_tank_w=_value(tank), T0=_value(mild), Q_ref_tank=model.hp_capacity)
    assert not row["efficiency_extrapolated"]


def test_the_step_of_the_map_is_the_frost_correction() -> None:
    """The caption of the operating map, on the guide of the boiler."""
    guide = (DOCS / "models/ashpb.rst").read_text(encoding="utf-8")
    (edge,) = _read(guide, "The step at {} °C is the frost correction, which applies from there down.")
    model, plain = _boiler(), _boiler(defrost=False)

    def cop(machine, T0: float) -> float:
        return machine.analyze_steady(T_tank_w=50.0, T0=T0, Q_ref_tank=10_000.0)["cop_sys [-]"]

    at = _value(edge)
    assert cop(model, at) < 0.95 * cop(plain, at)
    assert cop(model, at + 0.1) == pytest.approx(cop(plain, at + 0.1), rel=1e-6)


def test_the_wet_coil_example(page: str) -> None:
    latent, wet_cop, none, dry_cop = _read(page, "Wet coil: {} W latent, COP {} Dry coil: {} W latent, COP {}")
    (saved,) = _read(page, "Here that is worth {} % of the electricity:")
    wet, dry = (
        _boiler(outdoor_wet_coil=coil).analyze_steady(T_tank_w=45.0, T0=2.0, Q_ref_tank=6000.0, RH_out=0.84)
        for coil in (True, False)
    )
    _quotes(latent, wet["Q_ou_latent [W]"], "ashpb.rst, latent heat of the example")
    assert _value(none) == dry["Q_ou_latent [W]"] == 0.0
    _quotes(wet_cop, wet["cop_sys [-]"], "ashpb.rst, COP with the wet coil")
    _quotes(dry_cop, dry["cop_sys [-]"], "ashpb.rst, COP with the dry coil")
    _quotes(saved, 100.0 * (1.0 - wet["E_tot [W]"] / dry["E_tot [W]"]), "ashpb.rst, electricity saved")
