"""The room humidity ``AirSourceHeatPump`` cools at where none is given: 47 %, relative humidity (#248).

``RH_room=None`` (the default of ``analyze_steady`` and ``max_capacity``, and
``RH_room_schedule=None`` of ``analyze_dynamic``) is the indoor air of the
EN 14511-2 standard rating condition, 27 °C dry bulb and 19 °C wet bulb, kept
as a relative humidity at any room temperature. Checked here:

- the value is that indoor air's, by CoolProp;
- every entry point gives with the default what it gives with
  ``RH_room=0.47``, key for key;
- a row and a ceiling carry the humidity and where it came from;
- what must not have moved: heating, cooling with a given humidity, the dry
  coil (``RH_room=0``, the default before) and the rated state.

The wet coil itself is tested in ``tests/test_ashp_wet_indoor_coil.py``, the
room humidity of the catalogue rows in ``tests/test_catalogue_cop_reporting.py``.
"""

from __future__ import annotations

import math
import warnings

import pytest
from CoolProp.HumidAirProp import HAPropsSI

from tmhp import AirSourceHeatPump
from tmhp.defrost import humidity_ratio
from tmhp.standard_conditions import AIR_TO_AIR, RH_ROOM_COOLING_DEFAULT

SOURCE = "RH_room_source"


@pytest.fixture(scope="module")
def hp() -> AirSourceHeatPump:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return AirSourceHeatPump()


def _steady(model: AirSourceHeatPump, Q: float, T0: float, T_a_room: float, **kwargs) -> dict:
    row = model.analyze_steady(Q, T0, T_a_room, verbose=False, **kwargs)
    assert isinstance(row, dict)
    return row


def _differing(a: dict, b: dict) -> list[str]:
    """Keys whose value is not the same to the last bit (NaN equals NaN), the humidity's source apart."""
    assert list(a) == list(b)
    return [
        key
        for key in a
        if key != SOURCE
        and a[key] != b[key]
        and not (isinstance(a[key], float) and math.isnan(a[key]) and math.isnan(b[key]))
    ]


def test_the_value_is_the_indoor_air_of_the_standard_rating_condition() -> None:
    # EN 14511-2:2022, Table 4: 27 °C dry bulb, 19 °C wet bulb, at one standard atmosphere.
    rating = HAPropsSI("R", "T", 27.0 + 273.15, "B", 19.0 + 273.15, "P", 101325.0)
    assert rating == pytest.approx(0.4697, abs=5e-5)
    assert RH_ROOM_COOLING_DEFAULT == 0.47 == round(rating, 2)
    # Rounded to a whole per cent: 6 mg of water per kg of dry air off.
    assert humidity_ratio(27.0, RH_ROOM_COOLING_DEFAULT) == pytest.approx(humidity_ratio(27.0, rating), abs=1e-5)


#: (request [W], T0, T_a_room): at the rating condition, in a cooler and in a warmer room, at a part load whose
#: coil is above the dew point, above the ceiling, and below the smallest continuous duty.
COOLING = {
    "rating": (4000.0, 35.0, 27.0),
    "cooler room": (3500.0, 32.0, 24.0),
    "warmer room": (3500.0, 30.0, 30.0),
    "part load": (1700.0, 35.0, 27.0),
    "above the ceiling": (12000.0, 35.0, 27.0),
    "below the range": (300.0, 35.0, 27.0),
}


@pytest.mark.parametrize("basis", ["total", "sensible"])
@pytest.mark.parametrize("case", list(COOLING))
def test_a_steady_cooling_row_is_the_row_at_that_humidity(hp: AirSourceHeatPump, case: str, basis: str) -> None:
    default = _steady(hp, *COOLING[case], request_basis=basis)
    given = _steady(hp, *COOLING[case], request_basis=basis, RH_room=0.47)
    assert _differing(default, given) == []
    assert (default[SOURCE], given[SOURCE]) == ("default", "given")
    # The relative humidity is what is held: the humidity ratio is that of 47 % at the room's temperature.
    assert default["RH_room [-]"] == 0.47
    assert default["w_iu_a_in [kg/kg]"] == pytest.approx(humidity_ratio(COOLING[case][2], 0.47), rel=1e-12)


@pytest.mark.parametrize(("T0", "T_a_room"), [(35.0, 27.0), (32.0, 24.0), (43.0, 30.0)])
def test_the_cooling_ceiling_is_the_ceiling_at_that_humidity(hp: AirSourceHeatPump, T0: float, T_a_room: float) -> None:
    default = hp.max_capacity(T0, T_a_room, mode="cooling")
    given = hp.max_capacity(T0, T_a_room, mode="cooling", RH_room=0.47)
    assert _differing(default, given) == []
    assert (default["RH_room [-]"], default[SOURCE], given[SOURCE]) == (0.47, "default", "given")
    assert 0.5 < default["SHR_iu [-]"] < 1.0


def test_a_dynamic_run_without_a_schedule_is_the_run_at_that_humidity(hp: AirSourceHeatPump) -> None:
    loads, outdoor, room = [4000.0, 2500.0, 0.0, -3000.0], [35.0, 30.0, 25.0, 2.0], [27.0, 24.0, 25.0, 20.0]
    default = hp.analyze_dynamic(4 * 3600, 3600, loads, outdoor, room)
    given = hp.analyze_dynamic(4 * 3600, 3600, loads, outdoor, room, RH_room_schedule=[0.47] * 4)
    assert list(default.columns) == list(given.columns)
    for n in range(len(loads)):
        assert _differing(default.iloc[n].to_dict(), given.iloc[n].to_dict()) == [], n
    assert list(default["RH_room [-]"].iloc[:2]) == [0.47, 0.47] and default["RH_room [-]"].iloc[2:].isna().all()
    for frame, source in ((default, "default"), (given, "given")):
        assert list(frame[SOURCE].iloc[:2]) == [source] * 2 and frame[SOURCE].iloc[2:].isna().all()
    assert default["Q_iu_latent [W]"].iloc[0] > 0.0


def test_the_standard_conditions_are_solved_at_that_humidity(hp: AirSourceHeatPump) -> None:
    (rating,) = [condition for condition in AIR_TO_AIR if condition.mode == "cooling"]
    table = hp.operating_range([rating])
    row = _steady(hp, hp.hp_capacity, rating.source_side_C, rating.load_side_C, RH_room=0.47)
    ceiling = hp.max_capacity(rating.source_side_C, rating.load_side_C, mode="cooling", RH_room=0.47)
    assert table["RH_room [-]"].iloc[0] == 0.47
    assert table["cop_sys [-]"].iloc[0] == row["cop_sys [-]"] and table["meets_request"].iloc[0]
    assert ceiling["Q_max [W]"] > hp.hp_capacity


def test_the_rating_point_condenses_water(hp: AirSourceHeatPump) -> None:
    """Default 4 kW unit, 35/27 °C, 4 kW: the example the documentation carries."""
    row = _steady(hp, 4000.0, 35.0, 27.0)
    assert row["failure_reason"] == "none" and row["capacity_clamped"] is None
    assert row["SHR_iu [-]"] == pytest.approx(0.8504, abs=1e-4)
    assert row["Q_iu_latent [W]"] == pytest.approx(598.4, abs=0.1)
    assert row["T_ref_evap_sat [°C]"] == pytest.approx(13.249, abs=1e-3)
    assert row["cop_sys [-]"] == pytest.approx(4.2901, abs=1e-4)
    # No moist-air exergy: the balance of a coil that removes water is not reported; the dry coil's is.
    dry = _steady(hp, 4000.0, 35.0, 27.0, RH_room=0.0)
    for key in ("Xc_iu_hx [W]", "X_eff_iu_hx [-]", "X_eff_sys [-]"):
        assert math.isnan(row[key]) and math.isfinite(dry[key]), key


def test_the_source_is_named_where_a_room_humidity_is_used_and_nowhere_else(hp: AirSourceHeatPump) -> None:
    # An off row that was asked to cool carries both, whatever refused it.
    refused = _steady(hp, 300.0, 35.0, 27.0)
    assert not refused["hp_is_on"] and (refused["RH_room [-]"], refused[SOURCE]) == (0.47, "default")
    # Heating has no use for the humidity, given or not; an off request neither.
    for request, T0, T_a_room in ((-3000.0, 7.0, 20.0), (-3000.0, 0.0, 20.0), (0.0, 35.0, 27.0)):
        for kwargs in ({}, {"RH_room": 0.5}):
            row = _steady(hp, request, T0, T_a_room, **kwargs)
            assert math.isnan(row["RH_room [-]"]) and row[SOURCE] is None, (request, kwargs)
    ceiling = hp.max_capacity(7.0, 20.0, mode="heating", RH_room=0.5)
    assert math.isnan(ceiling["RH_room [-]"]) and ceiling[SOURCE] is None


#: ``E_tot [W]`` and ``cop_sys [-]`` of the default unit on main 95aaef69, where no humidity given was the dry coil.
BEFORE = (
    ((-4000.0, 7.0, 20.0), {}, 851.984588195272, 4.722065463835142),
    ((-3000.0, 0.0, 20.0), {"RH_out": 0.85}, 838.5410179207079, 3.6006036778631754),
    ((-3000.0, -7.0, 20.0), {}, 980.2847674257129, 3.080313802296686),
    ((4000.0, 35.0, 27.0), {"RH_room": 0.6}, 853.8425644685218, 4.657621249591107),
    ((2000.0, 30.0, 24.0), {"RH_room": 0.5}, 351.49038950883437, 5.624259060175859),
    # The default before, now asked for with dry room air.
    ((4000.0, 35.0, 27.0), {"RH_room": 0.0}, 996.8128717130858, 3.989588388166549),
)


@pytest.mark.parametrize(("point", "kwargs", "power", "cop"), BEFORE)
def test_heating_given_humidities_and_the_dry_coil_are_where_they_were(
    hp: AirSourceHeatPump, point: tuple[float, float, float], kwargs: dict, power: float, cop: float
) -> None:
    row = _steady(hp, *point, **kwargs)
    assert row["E_tot [W]"] == pytest.approx(power, rel=1e-6) and row["cop_sys [-]"] == pytest.approx(cop, rel=1e-6)


def test_the_dry_ceiling_is_where_it_was(hp: AirSourceHeatPump) -> None:
    dry = hp.max_capacity(35.0, 27.0, mode="cooling", RH_room=0.0)
    assert dry["Q_max [W]"] == pytest.approx(6617.768, rel=1e-6) and dry["SHR_iu [-]"] == 1.0
    assert hp.max_capacity(35.0, 27.0, mode="cooling")["Q_max [W]"] == pytest.approx(7901.526, rel=1e-4)
    assert hp.max_capacity(7.0, 20.0, mode="heating")["Q_max [W]"] == pytest.approx(7552.719, rel=1e-6)


def test_the_rated_state_is_the_dry_coils() -> None:
    """The reference state and the inputs derived from it take no room humidity: the rated speed is the dry row's."""
    hp = AirSourceHeatPump()
    assert hp.rps_rated == pytest.approx(46.48247179599104, rel=1e-9)
    dry, default = (_steady(hp, hp.hp_capacity, 35.0, 27.0, **kwargs) for kwargs in ({"RH_room": 0.0}, {}))
    assert dry["cmp_rpm [rpm]"] / 60.0 == pytest.approx(hp.rps_rated, rel=1e-3)
    assert default["cmp_rpm [rpm]"] / 60.0 < 0.95 * hp.rps_rated
    # A solve leaves no humidity behind on the model.
    assert hp._RH_room is None and hp._w_room is None and hp._RH_room_source is None
