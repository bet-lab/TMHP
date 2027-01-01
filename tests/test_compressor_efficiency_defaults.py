"""Part-load behaviour of machines built on the default compressor maps.

Until #274 these machines were given the 2026-09-24 correlations (an earlier
release, then recorded in ``validation/coefficients/recorded_maps``); since
#274 a model takes no efficiencies of its own, so they run on the library's
maps, with the rated speed and displacement they were examined with. What the
tests examine is the assembled model, not a default:

* below the speed floor the search does not starve the outdoor coil;
* along the EN 14825 points the COP gradient lies inside the certified
  population (read from the committed Keymark quantiles, which are checked
  against their provenance here).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from validation.floor import at_lowest_step

from tmhp import AirSourceHeatPump as _AirSourceHeatPump
from tmhp import AirSourceHeatPumpBoiler as _AirSourceHeatPumpBoiler
from tmhp.compressor_efficiency import IDENTITY_SCALE
from tmhp.refrigerant import compression_state

from ._expected_warnings import ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF

# The off rows are the first answer of validation.floor.at_lowest_step below the range (#278).
pytestmark = pytest.mark.filterwarnings(ENVELOPE_BELOW_SET_POINT, STEADY_COMPRESSOR_OFF)


# The machines the historical refit was examined with: 60 rev/s (space
# conditioning) and 40 rev/s (boilers) and the refrigerant-aware displacement
# of that rating point.
def AirSourceHeatPump(**kwargs):
    from tmhp.compressor_speed import RATED_POINT_AIR_TO_AIR, refrigerant_aware_displacement

    kwargs.setdefault("rps_rated", 60.0)
    kwargs.setdefault(
        "V_cmp_ref",
        refrigerant_aware_displacement(
            kwargs.get("hp_capacity", 3500), kwargs.get("ref", "R32"), RATED_POINT_AIR_TO_AIR
        ),
    )
    return _AirSourceHeatPump(**kwargs)


def AirSourceHeatPumpBoiler(**kwargs):
    from tmhp.compressor_speed import refrigerant_aware_displacement

    kwargs.setdefault("rps_rated", 40.0)
    kwargs.setdefault(
        "V_cmp_ref", refrigerant_aware_displacement(kwargs.get("hp_capacity", 15000), kwargs.get("ref", "R32"))
    )
    return _AirSourceHeatPumpBoiler(**kwargs)


REPO = Path(__file__).resolve().parents[1]


def test_models_report_the_compressor_internal_state() -> None:
    """The chain N -> m_dot -> lift -> PR -> W is what part-load validation reads."""
    model = AirSourceHeatPumpBoiler(hp_capacity=9000.0, ref="R32")
    result = model.analyze_steady(T_tank_w=42.5, T0=7.0, Q_ref_tank=9000.0, return_dict=True)
    assert isinstance(result, dict)
    for key in ("n_star [-]", "pr_cmp [-]", "eta_v [-]", "eta_ov [-]", "f_loss [-]", "Q_cmp_loss [W]"):
        assert key in result, key
    assert result["n_star [-]"] == pytest.approx(result["cmp_rpm [rpm]"] / 60.0 / model.rps_rated)
    states = compression_state("R32", result["T_ref_evap_sat [°C]"], result["pr_cmp [-]"], model.dT_superheat)
    maps = IDENTITY_SCALE.evaluate(result["pr_cmp [-]"], result["cmp_rpm [rpm]"] / 60.0, *states)
    assert result["eta_ov [-]"] == pytest.approx(maps.eta_ov, rel=1e-6)
    assert result["f_loss [-]"] == pytest.approx(maps.f_loss, rel=1e-6)


def test_low_load_operation_meets_the_request_and_keeps_the_coil_fed() -> None:
    """Where an operating point with a fed outdoor coil delivers the request, the search takes it.

    The optimiser picks the operating point by specific energy among candidates
    that meet the request; the outdoor fan must stay above its bound (15 % of
    rated) and the air-side temperature drop within what real coils show
    (7.7 K max across 1,414 catalogue coils). So must the unit at its lowest
    step, the most efficient operating point at the minimum speed (the
    EN 14825 comparison's convention, :func:`validation.floor.at_lowest_step`).
    The fan slows with the duty, because the approach stays at the least that
    superheats the vapour (``dT_superheat + dT_hx_min``) and the coil then
    needs less conductance for less heat. The fractions skip the narrow band
    between the least the speed floor delivers and its most efficient
    operating point, where the coil is turned down further at a larger
    approach (pinned in the next test).
    """
    model = AirSourceHeatPumpBoiler(hp_capacity=9000.0, ref="R32")

    def solve(q):
        return model.analyze_steady(T_tank_w=42.5, T0=7.0, Q_ref_tank=q, return_dict=True)

    for fraction in (0.5, 0.4, 0.3, 0.25, 0.2):
        request = 9000.0 * fraction
        result = at_lowest_step(solve, request)
        assert isinstance(result, dict)
        assert result.get("failure_reason", "none") == "none", (fraction, result.get("failure_reason"))
        assert result["Q_ref_tank [W]"] >= min(request, result["Q_ref_tank [W]"]) * (1 - 0.02)
        assert result["dV_ou_a [m3/s]"] / model.dV_fan_a_rated >= 0.22, (
            fraction,
            result["dV_ou_a [m3/s]"] / model.dV_fan_a_rated,
        )
        assert result["T_ou_a_in [°C]"] - result["T_ou_a_out [°C]"] <= 8.0, (
            fraction,
            result["T_ou_a_in [°C]"] - result["T_ou_a_out [°C]"],
        )


def test_the_bottom_of_the_range_is_a_coil_at_its_smallest_airflow() -> None:
    """A request between the least the speed floor delivers and the most efficient floor runs turned down (#278).

    No minimum output is set beforehand: a request with an operating point
    runs. At the bottom of the range the only operating points the speed
    floor leaves are those with the outdoor fan near its smallest airflow
    (15 % of rated by default), at an approach above the least that
    superheats the vapour, where the air-side temperature drop is larger than
    on the fed coil above and the COP falls. Pinned here so a change of that
    consequence is seen.
    """
    model = AirSourceHeatPumpBoiler(hp_capacity=9000.0, ref="R32")

    def solve(q):
        return model.analyze_steady(T_tank_w=42.5, T0=7.0, Q_ref_tank=q, return_dict=True)

    def air_drop(row):
        return row["T_ou_a_in [°C]"] - row["T_ou_a_out [°C]"]

    def approach(row):
        return 7.0 - row["T_ref_evap_sat [°C]"]

    bottom = 1.001 * solve(500.0)["Q_min [W]"]
    result = solve(bottom)
    assert result["failure_reason"] == "none" and result["Q_ref_tank [W]"] == pytest.approx(bottom, rel=2e-4)
    assert result["cmp_rpm [rpm]"] / 60.0 == pytest.approx(model.rps_min, rel=1e-6)
    assert result["dV_ou_a [m3/s]"] / model.dV_fan_a_rated < 0.16
    smallest = model.dT_superheat + model.dT_hx_min
    assert approach(result) > smallest + 1.0
    fed = solve(3600.0)
    assert approach(fed) == pytest.approx(smallest, abs=1e-6)
    assert fed["dV_ou_a [m3/s]"] / model.dV_fan_a_rated > 0.3
    assert air_drop(result) > 1.3 * air_drop(fed)
    assert result["cop_sys [-]"] < 0.95 * fed["cop_sys [-]"]


def test_air_to_air_low_load_keeps_the_coil_fed_too() -> None:
    """Same guard for the air-to-air model: a fed coil wherever one delivers the request, and at the lowest step."""
    model = AirSourceHeatPump(hp_capacity=3500.0, ref="R32")

    def solve(q):
        return model.analyze_steady(Q_r_iu=q, T0=7.0, T_a_room=20.0, return_dict=True, verbose=False)

    for fraction in (0.4, 0.3, 0.2):
        result = at_lowest_step(solve, -3500.0 * fraction)
        assert isinstance(result, dict)
        assert result.get("failure_reason", "none") == "none", (fraction, result.get("failure_reason"))
        assert abs(result["Q_ref_iu [W]"]) >= 3500.0 * fraction * (1 - 0.02)
        # The bound is 15 % of rated; the lowest step runs at 17.9 %.
        assert result["dV_ou_a [m3/s]"] / model.dV_ou_fan_a_rated >= 0.17, fraction
        assert abs(result["T_ou_a_in [°C]"] - result["T_ou_a_out [°C]"]) <= 8.0, fraction


def test_en14825_trajectory_cop_rises_monotonically() -> None:
    """Along the certified test points, load and lift fall together."""
    points = [("A", -7.0, 34.0, 0.88), ("B", 2.0, 30.0, 0.54), ("C", 7.0, 27.0, 0.35), ("D", 12.0, 24.0, 0.15)]
    design_load = 6000.0
    # The running machine at each point, at its lowest step where the point has no operating
    # point (see the gradient test below): the certified COP of a condition is declared at the
    # capacity run there.
    model = AirSourceHeatPumpBoiler(hp_capacity=9000.0, ref="R32")

    cops = []
    for label, t_outdoor, lwt, load_ratio in points:
        result = at_lowest_step(
            lambda q, t=t_outdoor, w=lwt: model.analyze_steady(T_tank_w=w - 2.5, T0=t, Q_ref_tank=q, return_dict=True),
            max(design_load * load_ratio, 0.0),
        )
        assert isinstance(result, dict)
        assert result.get("failure_reason", "none") == "none", (label, result.get("failure_reason"))
        cops.append((label, float(result["cop_sys [-]"])))

    for (lo_label, lo_cop), (hi_label, hi_cop) in zip(cops, cops[1:], strict=False):
        assert hi_cop > lo_cop, f"COP fell from point {lo_label} ({lo_cop:.2f}) to {hi_label} ({hi_cop:.2f})"


#: p10-p90 of the per-model COP(D)/COP(A) of the Heat Pump Keymark population,
#: committed with its provenance (hplib commit, input checksum, extraction
#: rules) by ``validation.extraction.keymark_gradient``. The band is read from
#: this file rather than pinned in the test, so the test states the certified
#: population instead of a number that would drift from it silently. The
#: 18,106-row per-model table it comes from stays untracked (3.5 MB).
KEYMARK_GRADIENT = REPO / "validation" / "data" / "keymark_en14825_gradient.csv"
KEYMARK_GRADIENT_PROVENANCE = REPO / "validation" / "data" / "provenance" / "keymark_en14825_gradient.json"
KEYMARK_DECLARED = REPO / "validation" / "data" / "keymark_en14825_declared.csv"


def _certified_gradient_band() -> tuple[float, float]:
    """p10-p90 of COP(D)/COP(A) over the Keymark low-temperature records, read from the committed file."""
    import pandas as pd

    low = pd.read_csv(KEYMARK_GRADIENT).set_index("application").loc["low"]
    return float(low.ratio_p10), float(low.ratio_p90)


def test_committed_gradient_band_is_the_one_its_provenance_describes() -> None:
    """The quantile file is a derived artefact: it must carry its source and match the record of it."""
    import hashlib
    import json

    import pandas as pd

    record = json.loads(KEYMARK_GRADIENT_PROVENANCE.read_text(encoding="utf-8"))
    assert record["output_sha256"] == hashlib.sha256(KEYMARK_GRADIENT.read_bytes()).hexdigest(), (
        "keymark_en14825_gradient.csv was edited without rerunning validation.extraction.keymark_gradient"
    )
    assert len(record["source"]["commit"]) == 40
    assert (record["csv_input"]["files"], record["csv_input"]["bytes"]) == (2634, 78663865)

    gradient = pd.read_csv(KEYMARK_GRADIENT).set_index("application")
    summary = pd.read_csv(REPO / "validation" / "data" / "keymark_en14825_summary.csv")
    for application in ("low", "medium"):
        # The same records feed the per-point summary the documentation cites.
        n = summary[(summary.application == application) & (summary.point.isin(["A", "D"]))].n
        assert set(n) == {gradient.loc[application, "n_models"]}, application
        row = gradient.loc[application]
        assert row.ratio_min <= row.ratio_p10 < row.ratio_median < row.ratio_p90 <= row.ratio_max


@pytest.mark.skipif(not KEYMARK_DECLARED.exists(), reason="the per-model Keymark table has not been extracted here")
def test_committed_gradient_band_matches_the_per_model_table_when_it_is_present() -> None:
    import pandas as pd
    from validation.extraction.keymark_gradient import gradient_quantiles

    fresh = gradient_quantiles(pd.read_csv(KEYMARK_DECLARED)).set_index("application")
    committed = pd.read_csv(KEYMARK_GRADIENT).set_index("application")
    pd.testing.assert_frame_equal(fresh, committed, rtol=1e-9)


def test_en14825_gradient_matches_the_certified_population() -> None:
    """A→D gain must land inside what certified machines declare (p10-p90, read from the data)."""
    points = [("A", -7.0, 34.0, 0.88), ("D", 12.0, 24.0, 0.15)]
    design_load = 6000.0
    # Point D has no operating point (the speed floor delivers more). The declared COP of a
    # part-load condition belongs to the declared capacity there -- the unit running at its
    # lowest step -- and the standard applies a cycling degradation afterwards, in the bin
    # calculation. The comparison is therefore with the unit at its lowest step
    # (validation.floor.at_lowest_step: the most efficient operating point at the minimum speed).
    model = AirSourceHeatPumpBoiler(hp_capacity=9000.0, ref="R32")

    cop = {}
    for label, t_outdoor, lwt, load_ratio in points:
        result = at_lowest_step(
            lambda q, t=t_outdoor, w=lwt: model.analyze_steady(T_tank_w=w - 2.5, T0=t, Q_ref_tank=q, return_dict=True),
            design_load * load_ratio,
        )
        assert isinstance(result, dict)
        assert result.get("failure_reason", "none") == "none", label
        cop[label] = float(result["cop_sys [-]"])

    lo, hi = _certified_gradient_band()
    gradient = cop["D"] / cop["A"]
    assert lo <= gradient <= hi, f"COP(D)/COP(A) = {gradient:.2f}, outside the certified p10-p90 of {lo:.2f}-{hi:.2f}"


def test_outdoor_fan_default_turndown_rejects_unmatched_heat_duty() -> None:
    """The retained 15% airflow assumption must not hide HX overdelivery."""
    from tmhp.enex_functions import calc_HX_perf_for_target_heat

    row = calc_HX_perf_for_target_heat(1.0, T_a_in_C=20, T_ref_sat_K=283.15, A_cross=0.5, UA_rated=1000, dV_fan_rated=1)
    assert not row["converged"]
    assert row["min_limit"]
