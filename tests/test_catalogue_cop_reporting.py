"""How the parity harness runs and scores a row: its room humidity, its electrical input, the rows not scored."""

import math
from dataclasses import replace
from types import SimpleNamespace

import pytest
from validation.parity import run
from validation.parity.spec import Catalog, OperatingPoint

from ._expected_warnings import ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF, STEADY_DUTY_CLAMPED

pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF, STEADY_DUTY_CLAMPED)

COOLING_POINT = OperatingPoint(1, 30, 26, 3, cop=5, mode="cooling", note="WB 18 C, SHR 0.80, wet coil")
#: Relative humidity of room air at 26 degC dry bulb and 18 degC wet bulb, 101325 Pa.
COOLING_ROOM_RH = 0.4585


def _air_to_air(*points: OperatingPoint) -> Catalog:
    return Catalog("fixture", "fixture", "fixture", "ASHP", "R32", 3.0, points)


@pytest.fixture
def capacity_model(monkeypatch):
    """A ceiling probe at the cooling condition shared by these scoring tests."""

    def max_capacity(*, T0, T_a_room, mode, RH_room):
        """Return a ceiling above the published 3 kW cooling duty."""
        assert (T0, T_a_room, mode) == (30, 26, "cooling")
        assert RH_room == pytest.approx(COOLING_ROOM_RH, abs=5e-4)
        return {"Q_max [W]": 4_500.0}

    monkeypatch.setattr(run, "_build_model", lambda *args: SimpleNamespace(max_capacity=max_capacity))


def test_catalogue_power_uses_actual_electrical_input(monkeypatch, capacity_model):
    """Use the model's electrical input at the catalogue duty for the COP score."""
    catalog = _air_to_air(COOLING_POINT)
    monkeypatch.setattr(
        run, "_run_point", lambda *args: {"failure_reason": "none", "cop_sys [-]": 4.9, "E_tot [W]": 600}
    )
    row = run.run_catalog(catalog).iloc[0]
    assert row["power_pred_kW"] == pytest.approx(0.6)
    assert row["power_pred_kW"] != pytest.approx(3 / 4.9)
    assert row["cop_basis"] == "final_indoor_air_total"
    assert row["q_max_pred_kW"] == 4.5
    assert row["capacity_headroom"] == 1.5


@pytest.mark.parametrize(
    ("clamped", "delivered_W", "reason", "scored"),
    [
        (None, 3000.0, "none", True),
        ("max", 2990.0, "none", True),  # within 1 % of the published duty
        ("max", 2900.0, "capacity_short", False),
    ],
)
def test_a_row_that_is_not_the_catalogue_operating_point_is_not_scored(
    monkeypatch, capacity_model, clamped, delivered_W, reason, scored
):
    """Keep the COP scoring decision based on the solve at the catalogue duty."""
    catalog = _air_to_air(COOLING_POINT)
    row = {
        "failure_reason": "none",
        "cop_sys [-]": 4.9,
        "E_tot [W]": 600,
        "Q_ref_iu [W]": delivered_W,
        "capacity_clamped": clamped,
    }
    monkeypatch.setattr(run, "_run_point", lambda *args: row)
    out = run.run_catalog(catalog).iloc[0]
    assert out["failure_reason"] == reason and bool(out["usable"]) is scored
    assert out["cop_pred"] == pytest.approx(4.9) if scored else math.isnan(out["cop_pred"])


@pytest.mark.parametrize("model_class", ["ASHP", "ASHPB"])
@pytest.mark.parametrize(
    ("duty", "cop", "power_kW"),
    [(0.0, 3.0, None), (0.0, None, 1.0), (math.nan, 3.0, None), (math.inf, 3.0, None), (-math.inf, 3.0, None)],
)
def test_invalid_capacity_denominator_keeps_the_catalogue_running(model_class, duty, cop, power_kW):
    """Keep the unusable point and solve the following rated point."""
    (catalog,) = run.load_all("daikin_rxm20a" if model_class == "ASHP" else "panasonic_wh_uq09he8")
    valid = catalog.points[0]
    invalid = replace(valid, id=0, q_kW=duty, cop=cop, power_kW=power_kW)
    frame = run.run_catalog(replace(catalog, points=(invalid, valid)))
    row = frame.iloc[0]
    assert list(frame.point_id) == [0, valid.id]
    assert not row.usable
    assert math.isnan(row.cop_pred)
    assert math.isnan(row.capacity_ratio)
    assert math.isnan(row.capacity_headroom)
    if power_kW is not None:
        assert row.power_target_kW == power_kW
    if model_class == "ASHP" and duty == 0.0:
        assert row.failure_reason == "none"
        assert row.q_pred_kW == 0.0


@pytest.mark.parametrize(
    ("ceiling_W", "expected_kW", "kind"),
    [(4_500.0, 4.5, "ceiling"), (2_999.999, 3.0, "ceiling"), (2_999.0, math.nan, None)],
)
def test_air_to_air_probe_never_reports_less_than_the_ordinary_duty(monkeypatch, ceiling_W, expected_kW, kind):
    """Keep numerical ties at the ordinary duty and discard larger inversions."""
    catalog = _air_to_air(COOLING_POINT)
    model = SimpleNamespace(
        analyze_steady=lambda **kw: {"Q_ref_iu [W]": 3000.0, "cop_sys [-]": 5.0, "E_tot [W]": 600.0},
        max_capacity=lambda **kw: {"Q_max [W]": ceiling_W},
    )
    monkeypatch.setattr(run, "_build_model", lambda *args: model)
    row = run.run_catalog(catalog).iloc[0]
    assert row.usable and row.cop_pred == 5.0
    assert row.capacity_probe == kind
    if kind is None:
        assert math.isnan(row.q_max_pred_kW) and math.isnan(row.capacity_headroom)
    else:
        assert row.q_max_pred_kW == expected_kW
        assert row.capacity_headroom == pytest.approx(expected_kW / 3.0)


def test_a_cooling_row_runs_at_the_room_humidity_of_its_own_wet_bulb(monkeypatch):
    """The request and the ceiling take the humidity of the row's dry and wet bulb; a heating row takes none."""
    heating = OperatingPoint(2, 7, 20, 4, cop=4, mode="heating", note="outdoor WB")
    asked = []

    def analyze_steady(**kwargs):
        asked.append(("steady", kwargs["RH_room"]))
        return {"Q_ref_iu [W]": abs(kwargs["Q_r_iu"]), "cop_sys [-]": 5.0, "E_tot [W]": 600.0}

    def max_capacity(**kwargs):
        asked.append(("ceiling", kwargs["RH_room"]))
        return {"Q_max [W]": 6000.0}

    model = SimpleNamespace(analyze_steady=analyze_steady, max_capacity=max_capacity)
    monkeypatch.setattr(run, "_build_model", lambda *args: model)
    frame = run.run_catalog(_air_to_air(COOLING_POINT, heating))
    cooled = pytest.approx(COOLING_ROOM_RH, abs=5e-4)
    assert [rh for call, rh in asked if call == "steady"] == [cooled, None]
    assert [rh for call, rh in asked if call == "ceiling"] == [cooled, None]
    assert frame["rh_room"].iloc[0] == cooled and math.isnan(frame["rh_room"].iloc[1])
    # What the table prints beside the point.
    assert (COOLING_POINT.indoor_wet_bulb_C, COOLING_POINT.published_shr) == (18.0, 0.80)
    assert heating.indoor_wet_bulb_C is None and heating.room_RH is None


def test_the_rows_of_an_adopted_unit_are_the_wet_coils(monkeypatch):
    """One published row end to end: the harness solves it at the catalogue's wet bulb, not at the default humidity."""
    (catalog,) = run.load_all("daikin_rxm35a")
    # 35 degC outdoor, 25 degC room at 18 degC wet bulb: 51 %, more humid than the default 47 %.
    point = next(p for p in catalog.points if (p.t_source_C, p.t_sink_C, p.mode) == (35.0, 25.0, "cooling"))
    assert point.indoor_wet_bulb_C == 18.0
    row = run._run_point(run._build_model(catalog, mode="cooling"), catalog, point)
    assert row["RH_room [-]"] == point.room_RH == pytest.approx(0.507, abs=1e-3)
    assert row["RH_room_source"] == "given" and row["Q_iu_latent [W]"] > 0.0


def test_an_air_to_air_cooling_point_without_a_wet_bulb_is_refused():
    """The library's default humidity never stands in for the humidity a row was published at."""
    with pytest.raises(ValueError, match=r"cooling points \[1\] state no indoor wet bulb"):
        _air_to_air(replace(COOLING_POINT, note="SHR 0.80"))
    # Heating points need none, and the water-heating units have no room air.
    _air_to_air(OperatingPoint(1, 7, 20, 3, cop=4, mode="heating"))
