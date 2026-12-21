"""Frost on a unit held at its capacity ceiling is that of the operating point it runs at (#207, #280).

The frost correction is evaluated at the evaporating temperature of each
candidate operating point (:mod:`tmhp.defrost`). A request above what the
unit can deliver runs at the ceiling's operating point -- the compressor at
its speed ceiling or on an envelope limit -- so its frost is that of the
ceiling, whatever was asked, and ``AirSourceHeatPump.max_capacity`` reports
the same state. (Before #207 the frost was that of the request: asking a
unit limited to 2.48 kW for 2.5, 2.8 and 3.2 kW returned 2,480, 2,464 and
2,370 W from one and the same frost-free operating point.)
"""

from __future__ import annotations

import math
import os
import warnings

import numpy as np
import pytest

from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler
from tmhp.compressor_envelope import _REDUCTION_REL_TOL
from tmhp.defrost import DefrostModel, FrostState

os.environ.setdefault("TQDM_DISABLE", "1")

MODEL = DefrostModel()  # the default: EnergyPlus at the evaporating temperature


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def _state_of(row: dict, T_out: float, RH_out: float | None = None) -> FrostState:
    """Frost state of a row's own operating point: the default model at its evaporating temperature."""
    assert row["T_frost_coil [°C]"] == row["T_ref_evap_sat [°C]"]
    return MODEL.frost_state(T_out, RH_out, T_coil_C=float(row["T_ref_evap_sat [°C]"]))


def _same_row(a: dict, b: dict, skip: tuple[str, ...], rel: float = 0.0) -> None:
    assert a.keys() == b.keys()
    for key, value in a.items():
        if key in skip:
            continue
        other = b[key]
        if isinstance(value, float) and isinstance(other, float):
            if math.isnan(value) or math.isnan(other):
                assert math.isnan(value) and math.isnan(other), key
            elif rel > 0.0:
                assert other == pytest.approx(value, rel=rel, abs=1e-12), key
            else:
                assert other == value, key
        else:
            assert other == value, key


# ---------------------------------------------------------------------------
# AirSourceHeatPump: analyze_steady above the ceiling and max_capacity
# ---------------------------------------------------------------------------

POINT = {"T0": -5.0, "T_a_room": 20.0}
NOT_THE_REQUEST = ("Q_request [W]", "Q_unmet [W]")


@pytest.fixture(scope="module")
def limited() -> AirSourceHeatPump:
    """The default 4 kW unit with a pressure-ratio ceiling that holds it to 2.5 kW at -5 degC."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return AirSourceHeatPump(PR_cycle_max=3.2)


@pytest.mark.parametrize("RH_out", [0.55, 0.84])
def test_air_to_air_rows_above_the_ceiling_do_not_depend_on_the_request(limited, RH_out):
    rows = {
        request: limited.analyze_steady(Q_r_iu=-request, RH_out=RH_out, return_dict=True, **POINT)
        for request in (2500.0, 2800.0, 3200.0, 4000.0, 8000.0)
    }
    first = rows[2500.0]
    assert first["capacity_clamped"] == "max" and first["capacity_binding"] == "pressure_ratio"
    q_frost_free = first["Q_ref_iu_frost_free [W]"]
    running = _state_of(first, POINT["T0"], RH_out)
    assert running.active
    for request, row in rows.items():
        _same_row(first, row, skip=NOT_THE_REQUEST)
        assert row["Q_request [W]"] == -request
        assert row["Q_unmet [W]"] == pytest.approx(request - row["Q_ref_iu [W]"], rel=1e-12)
        assert row["defrost_fraction [-]"] == pytest.approx(running.defrost_fraction, rel=1e-12, abs=0.0)
        assert row["frost_capacity_factor [-]"] == pytest.approx(running.capacity_multiplier, rel=1e-12)
        assert row["frost_power_factor [-]"] == pytest.approx(running.power_multiplier, rel=1e-12)
        delivered = running.capacity_multiplier * q_frost_free - row["Q_defrost [W]"]
        assert row["Q_ref_iu [W]"] == pytest.approx(delivered, rel=1e-12)
        assert row["Q_max [W]"] == pytest.approx(row["Q_ref_iu [W]"], rel=1e-12)


@pytest.mark.parametrize("RH_out", [0.55, 0.84])
def test_max_capacity_is_the_row_analyze_steady_returns_above_it(limited, RH_out):
    ceiling = limited.max_capacity(mode="heating", RH_out=RH_out, **POINT)
    row = limited.analyze_steady(Q_r_iu=-8000.0, RH_out=RH_out, return_dict=True, **POINT)
    assert ceiling["binding"] == "pressure_ratio"
    assert ceiling["Q_max_frost_free [W]"] == pytest.approx(row["Q_ref_iu_frost_free [W]"], rel=1e-12)
    assert ceiling["Q_max [W]"] == pytest.approx(row["Q_ref_iu [W]"], rel=1e-12)
    assert ceiling["E_tot [W]"] == pytest.approx(row["E_tot [W]"], rel=1e-12)
    assert ceiling["cop_sys [-]"] == pytest.approx(row["cop_sys [-]"], rel=1e-12)
    assert ceiling["defrost_fraction [-]"] == pytest.approx(row["defrost_fraction [-]"], rel=1e-12, abs=0.0)
    # A request for exactly that is not held short by more than the search's own tolerance (#234).
    met = limited.analyze_steady(Q_r_iu=-0.999 * ceiling["Q_max [W]"], RH_out=RH_out, return_dict=True, **POINT)
    assert met["capacity_clamped"] is None and met["Q_unmet [W]"] == 0.0
    assert met["Q_ref_iu [W]"] == pytest.approx(0.999 * ceiling["Q_max [W]"], rel=1e-9)


#: Relative width of the band at the ceiling inside which the frost-free search of ``AirSourceHeatPump``
#: answers a request with either the request or the ceiling: a request up to 0.06 % above ``max_capacity``
#: is delivered in full (measured here; 0.03 % on the ln PR maps of ossorio-r290-te-2026-11-21, #247). The
#: band is the ceiling search's own relative tolerance; the search is not part of this change, see #234.
SEARCH_BAND = 1.0e-3


@pytest.mark.parametrize("RH_out", [0.55, 0.84])
def test_delivered_heat_does_not_fall_as_the_request_grows_past_the_ceiling(limited, RH_out):
    """One operating point, one delivered heat: no request is answered with less than a smaller one.

    Coarsely across the ceiling, and in steps of 0.01 % around it: what is
    left there is the band of the frost-free search (:data:`SEARCH_BAND`),
    not the 4 % the frost of the request used to take.
    """
    ceiling = limited.max_capacity(mode="heating", RH_out=RH_out, **POINT)["Q_max [W]"]
    for requests in (np.linspace(0.93, 1.4, 12) * ceiling, (1.0 + np.arange(-6, 13) * 1.0e-4) * ceiling):
        delivered = [
            limited.analyze_steady(Q_r_iu=-float(q), RH_out=RH_out, return_dict=True, **POINT)["Q_ref_iu [W]"]
            for q in requests
        ]
        assert all(b >= a * (1.0 - SEARCH_BAND) for a, b in zip(delivered, delivered[1:], strict=False))
        assert delivered[-1] == pytest.approx(ceiling, rel=1e-12)
        assert max(delivered) <= ceiling * (1.0 + SEARCH_BAND)


def test_max_capacity_reports_the_coil_temperature_of_its_operating_point(limited):
    """The ceiling's frost is evaluated at the evaporating temperature ``max_capacity`` reports with it."""
    ceiling = limited.max_capacity(mode="heating", RH_out=0.84, **POINT)
    assert ceiling["T_frost_coil [°C]"] == ceiling["T_ref_evap_sat [°C]"]
    assert ceiling["T_ref_evap_sat [°C]"] < POINT["T0"]
    frost = MODEL.frost_state(POINT["T0"], 0.84, T_coil_C=ceiling["T_ref_evap_sat [°C]"])
    assert ceiling["defrost_fraction [-]"] == pytest.approx(frost.defrost_fraction, rel=1e-12)
    cooling = limited.max_capacity(T0=35.0, T_a_room=27.0, mode="cooling")
    assert math.isnan(cooling["T_frost_coil [°C]"]) and cooling["defrost_fraction [-]"] == 0.0


# ---------------------------------------------------------------------------
# AirSourceHeatPumpBoiler: analyze_steady and the cycle of a dynamic step
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def boiler() -> AirSourceHeatPumpBoiler:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return AirSourceHeatPumpBoiler()


@pytest.mark.parametrize("RH_out", [0.84, 0.70])
def test_boiler_row_on_the_pressure_ratio_ceiling_frosts_as_the_duty_it_runs(boiler, RH_out):
    """-20 degC, 65 degC tank: the pressure-ratio ceiling holds the unit at about 6.3 kW frost-free."""
    T0, T_tank = -20.0, 65.0
    requests = (7000.0, 9000.0, 15000.0, 40000.0)
    delivered = []
    for request in requests:
        row = boiler.analyze_steady(T_tank_w=T_tank, T0=T0, Q_ref_tank=request, RH_out=RH_out)
        assert row["capacity_clamped"] == "max" and row["capacity_binding"] == "pressure_ratio"
        q_frost_free = row["Q_ref_tank_frost_free [W]"]
        assert q_frost_free == pytest.approx(6300.0, abs=300.0)
        running = _state_of(row, T0, RH_out)
        assert running.active
        assert row["frost_capacity_factor [-]"] == pytest.approx(running.capacity_multiplier, rel=1e-12)
        assert row["frost_power_factor [-]"] == pytest.approx(running.power_multiplier, rel=1e-12)
        assert row["defrost_fraction [-]"] == pytest.approx(running.defrost_fraction, rel=1e-12)
        assert row["Q_ref_tank [W]"] == pytest.approx(
            running.capacity_multiplier * q_frost_free - row["Q_defrost [W]"], rel=1e-12
        )
        assert row["Q_max [W]"] == pytest.approx(row["Q_ref_tank [W]"], rel=1e-12) and row["Q_request [W]"] == request
        delivered.append(row["Q_ref_tank [W]"])
    # What is left between the rows is the tolerance of the envelope search on the duty, not the
    # frost: it starts from the request and stops within _REDUCTION_REL_TOL (1 %) of the request
    # under the largest duty that runs. The bound was max / min < 1.03, which is under that
    # tolerance for the 40 kW request (400 W, 7 % of the duty); it held while the duties lay within
    # 2.3 % of each other, and they lie within 4.0 % with the rating-point LMTD defaults (#311:
    # 5718.75 W at 15 kW, 5500 W at 40 kW, the same 40 kW rung as before).
    for request, q in zip(requests, delivered, strict=True):
        assert max(delivered) - q <= _REDUCTION_REL_TOL * request


def test_dynamic_step_at_the_ceiling_frosts_as_the_duty_it_runs(boiler):
    """The thermostat asks for the nameplate; at -22 degC the envelope holds the cycle below it."""
    n, T0 = 4, -22.0
    frame = boiler.analyze_dynamic(
        simulation_period_sec=n * 600,
        dt_s=600,
        T_tank_w_init_C=50.0,
        dhw_usage_schedule=np.zeros(n),
        T0_schedule=np.full(n, T0),
    )
    full = frame[frame["hp_is_on"] & (frame["runtime_fraction [-]"] == 1.0)]
    assert len(full) >= 2
    for _, row in full.iterrows():
        assert row["capacity_clamped"] == "max" and row["Q_request [W]"] == boiler.hp_capacity
        q_frost_free = row["Q_ref_tank_frost_free [W]"]
        running = _state_of(dict(row), T0)
        assert row["frost_capacity_factor [-]"] == pytest.approx(running.capacity_multiplier, rel=1e-12)
        assert row["defrost_fraction [-]"] == pytest.approx(running.defrost_fraction, rel=1e-12)
        assert row["Q_ref_tank [W]"] == pytest.approx(
            running.capacity_multiplier * q_frost_free - row["Q_defrost [W]"], rel=1e-9
        )
